"""Realistic simulated trips and GPS pings for the whole fleet.

Every truck runs its corridor back and forth on a fixed cycle (one departure every
PERIOD_H hours). Each trip is simulated minute by minute:

  * cruising speed depends on the truck type, the road (toll or national) and the load;
    overloaded trucks crawl up the climbs;
  * urban stretches are congested at peak hours (06-09 and 16-20 WIB), and a trip may
    run into a traffic jam (roadworks, an accident) somewhere along the way;
  * drivers take a 35-55 minute break at a rest stop after roughly 2.5-3 hours of driving;
    two-driver crews swap at the wheel in a short stop, with a meal break every other
    time; a few drivers push on for more than 4 hours;
  * some trips have a breakdown or an unplanned roadside stop;
  * some trucks (odol_risk) are often loaded beyond their permitted weight.

Fuel follows a litres-per-100-km figure for the truck type plus a share per tonne of
payload, more in stop-and-go traffic, plus idling. Everything is derived from a hash of
(seed, truck, trip number), so the same moment always gives the same answer.

    python -m app.simulator --hours 72      # fill the database with 3 days of pings
"""
import argparse
import math
import random
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from . import db, geo
from .config import CORRIDOR_BY_ID, PERIOD_H, PLAN_REST_MIN, TRUCK_BY_ID, TRUCK_TYPES, TRUCKS

SEED = 42
EPOCH = datetime(2026, 1, 5, tzinfo=timezone.utc)  # a Monday; trip numbers count from here
WIB = timedelta(hours=7)
UNLOAD_MIN = 60          # after arrival the truck stays on the trip while it is unloaded
MAX_TRIP_MIN = 28 * 60   # safety stop for the minute-by-minute loop
IDLE_L_PER_H = 2.5
RETURN_CARGO = ["Mixed retail goods", "Agricultural produce", "Packaged food", "Empty pallets", "Recycled paper"]


def _rng(*parts) -> random.Random:
    return random.Random(":".join(str(p) for p in parts))


def offset_minutes(truck_id: str, seed: int = SEED) -> int:
    """Where in its cycle a truck starts, so the fleet is spread over the day."""
    period = PERIOD_H[TRUCK_BY_ID[truck_id]["corridor"]] * 60
    return _rng(seed, truck_id, "offset").randrange(period)


def slot(truck_id: str, ts: datetime, seed: int = SEED) -> int:
    period = PERIOD_H[TRUCK_BY_ID[truck_id]["corridor"]] * 60
    minutes = (ts - EPOCH).total_seconds() / 60 - offset_minutes(truck_id, seed)
    return math.floor(minutes / period)


def schedule_minutes(truck_type: str, corridor_id: str) -> int:
    """Timetabled trip duration: planned driving time plus rest breaks."""
    c = CORRIDOR_BY_ID[corridor_id]
    drive = c["km"] / (TRUCK_TYPES[truck_type]["cruise"][c["road"]] * c["plan_factor"]) * 60
    return int(round(drive + math.floor(drive / 240) * PLAN_REST_MIN, -1))


def plan_trip(truck_id: str, k: int, seed: int = SEED) -> dict:
    """The trip a truck runs in cycle `k`: direction, load, timetable."""
    truck = TRUCK_BY_ID[truck_id]
    ttype = TRUCK_TYPES[truck["type"]]
    rng = _rng(seed, truck_id, k, "plan")
    direction = "forward" if k % 2 == 0 else "reverse"
    rated = ttype["rated_payload_t"]
    if direction == "forward":
        cargo = truck["cargo"]
        if truck.get("odol_risk") and rng.random() < 0.7:
            payload = rated * rng.uniform(1.15, 1.6)
        elif rng.random() < 0.08:
            payload = rated * rng.uniform(1.03, 1.2)
        else:
            payload = rated * rng.uniform(0.6, 1.0)
    else:
        cargo = rng.choice(RETURN_CARGO)
        payload = rated * (rng.uniform(0.05, 0.15) if cargo == "Empty pallets" else rng.uniform(0.3, 0.9))
        if truck.get("odol_risk") and rng.random() < 0.3:
            payload = rated * rng.uniform(1.1, 1.4)
    period = PERIOD_H[truck["corridor"]] * 60
    dep = EPOCH + timedelta(minutes=offset_minutes(truck_id, seed) + k * period)
    origin, destination = geo.ends(truck["corridor"], direction)
    return {
        "id": f"{truck_id}-{k:04d}", "truck_id": truck_id, "corridor_id": truck["corridor"],
        "direction": direction, "origin": origin, "destination": destination, "cargo": cargo,
        "payload_t": round(payload, 1), "departure_planned": dep,
        "arrival_planned": dep + timedelta(minutes=schedule_minutes(truck["type"], truck["corridor"])),
        "drivers": list(truck["drivers"]),
    }


def _traffic_factor(seg: str | None, ts: datetime, load_ratio: float, truck_type: str) -> float:
    local = ts + WIB
    hour, weekday = local.hour, local.weekday()
    f = 1.0
    if seg == "urban":
        if weekday < 5 and (6 <= hour < 9 or 16 <= hour < 20):
            f = 0.42
        elif 9 <= hour < 16 or (weekday >= 5 and 10 <= hour < 20):
            f = 0.75
        else:
            f = 0.95
    elif seg == "grade":
        f = 0.85 if truck_type == "cdd" else max(0.45, 0.95 - 0.4 * load_ratio)
    elif seg == "rough":
        f = 0.75
    if 0 <= hour < 5:
        f *= 0.95  # slower at night
    return f


@lru_cache(maxsize=512)
def simulate_trip(truck_id: str, k: int, seed: int = SEED) -> tuple[dict, datetime, tuple]:
    """Simulate trip `k` of a truck minute by minute.

    Returns (trip plan, actual departure, timeline), where timeline[m] is the state m
    minutes after departure: (trip_km, speed_kmh, fuel_l, driver index, ignition, mode).
    """
    trip = plan_trip(truck_id, k, seed)
    truck = TRUCK_BY_ID[truck_id]
    ttype = TRUCK_TYPES[truck["type"]]
    corridor = CORRIDOR_BY_ID[truck["corridor"]]
    road, total = corridor["road"], corridor["km"]
    rng = _rng(seed, truck_id, k, "drive")

    late = rng.random()
    delay_out = rng.uniform(0, 20) if late < 0.7 else rng.uniform(20, 60) if late < 0.95 else rng.uniform(60, 150)
    departure = trip["departure_planned"] + timedelta(minutes=round(delay_out))

    gross = ttype["tare_t"] + trip["payload_t"]
    load_ratio = gross / ttype["jbi_t"]
    cruise = ttype["cruise"][road] * (1 - 0.3 * max(0.0, load_ratio - 0.7)) * rng.uniform(0.94, 1.06)
    cap = 80 if road == "toll" else 60
    base, per_t = ttype["fuel"]
    l_per_km = (base + per_t * trip["payload_t"]) / 100 * (1.12 if road == "national" else 1.0)

    crew = len(trip["drivers"])
    risky = rng.random() < 0.08
    est_drive = total / (cruise * 0.85) * 60
    if risky:
        rest_after = rng.uniform(265, 320)
    elif crew == 2:
        n = math.ceil(est_drive / 170)
        n += n % 2  # an even number of turns keeps the two drivers' hours balanced
        rest_after = max(110.0, est_drive / n - 15)
    else:
        rest_after = rng.uniform(150, 180)

    events = []  # (trip_km, minutes, mode)
    if rng.random() < 0.08:
        events.append((rng.uniform(0.1, 0.9) * total, rng.randint(45, 180), "breakdown"))
    if rng.random() < 0.06:
        events.append((rng.uniform(0.15, 0.85) * total, rng.randint(35, 75), "unplanned"))
    jams = []
    for _ in range(rng.choice([0, 0, 1, 1, 2])):
        start = rng.uniform(0.05, 0.9) * total
        jams.append((start, start + rng.uniform(3, 10)))
    rest_kms = sorted(geo.corridor_km(corridor["id"], trip["direction"], r["km"])
                      for r in geo.rest_stops(corridor["id"]))

    km, fuel, cont, driver, turns = 0.0, 0.0, 0.0, 0, 0
    driven = [0, 0]
    hold, hold_mode = 0, None
    noise = 1.0
    timeline = []
    for m in range(MAX_TRIP_MIN):
        ts = departure + timedelta(minutes=m)
        if m % 10 == 0:
            noise = min(1.15, max(0.85, rng.gauss(1.0, 0.06)))
        if hold > 0:
            hold -= 1
            ignition = hold_mode == "breakdown"
            fuel += IDLE_L_PER_H / 60 if ignition else 0.0
            timeline.append((round(km, 2), 0.0, round(fuel, 2), driver, ignition, hold_mode))
            if hold == 0:
                if hold_mode == "rest" and crew == 2:
                    driver = 0 if driven[0] <= driven[1] else 1  # the less tired driver takes over
                cont, hold_mode = 0.0, None  # a new driver, or the same one after a break
            continue

        ckm = geo.corridor_km(corridor["id"], trip["direction"], km)
        seg = geo.segment_kind(corridor["id"], ckm)
        speed = cruise * _traffic_factor(seg, ts, load_ratio, truck["type"]) * noise
        if any(a <= km <= b for a, b in jams):
            speed = min(speed, rng.uniform(6, 14))
        speed = min(speed, cap)
        prev = km
        km = min(total, km + speed / 60)
        cont += 1
        driven[driver] += 1
        fuel += (km - prev) * l_per_km * (1.35 if speed < 25 else 1.0)
        timeline.append((round(km, 2), round(speed, 1), round(fuel, 2), driver, True, "drive"))
        if km >= total:
            break
        for ev in list(events):
            if prev < ev[0] <= km:
                events.remove(ev)
                hold, hold_mode = ev[1], ev[2]
        if hold_mode is None and cont >= rest_after and any(prev < r <= km for r in rest_kms):
            # Two-driver crews swap at the wheel in a short stop and take a meal break
            # every other time; a single driver needs the full break.
            turns += 1
            short = crew == 2 and turns % 2 == 1
            hold, hold_mode = (rng.randint(12, 20) if short else rng.randint(35, 55)), "rest"
    return trip, departure, tuple(timeline)


def state_at(truck_id: str, ts: datetime, seed: int = SEED) -> dict:
    """The GPS ping a truck's tracker would send at `ts`."""
    truck = TRUCK_BY_ID[truck_id]
    k = slot(truck_id, ts, seed)
    for kk in (k, k - 1):
        trip, departure, timeline = simulate_trip(truck_id, kk, seed)
        m = int((ts - departure).total_seconds() // 60)
        if 0 <= m < len(timeline) + UNLOAD_MIN:
            km, speed, fuel, driver, ignition, _ = timeline[min(m, len(timeline) - 1)]
            if m >= len(timeline):
                speed, ignition = 0.0, False
            ckm = geo.corridor_km(truck["corridor"], trip["direction"], km)
            lat, lon = geo.point_at(truck["corridor"], ckm)
            return {"truck_id": truck_id, "trip_id": trip["id"], "timestamp": ts, "lat": lat, "lon": lon,
                    "speed_kmh": speed, "trip_km": km, "fuel_l": fuel, "ignition": ignition,
                    "driver_id": trip["drivers"][driver]}
    # Parked at a depot between trips: at the origin of the next trip.
    trip, departure, _ = simulate_trip(truck_id, k, seed)
    if ts >= departure:
        trip = plan_trip(truck_id, k + 1, seed)
    first = CORRIDOR_BY_ID[truck["corridor"]]["waypoints"][0 if trip["direction"] == "forward" else -1]
    return {"truck_id": truck_id, "trip_id": None, "timestamp": ts, "lat": first["lat"], "lon": first["lon"],
            "speed_kmh": 0.0, "trip_km": None, "fuel_l": None, "ignition": False, "driver_id": None}


def trips_between(start: datetime, end: datetime, seed: int = SEED) -> list[dict]:
    """Every trip that runs between start and end, plus each truck's next planned trip."""
    out = []
    for t in TRUCKS:
        for k in range(slot(t["id"], start, seed) - 1, slot(t["id"], end, seed) + 2):
            trip, departure, timeline = simulate_trip(t["id"], k, seed)
            if departure + timedelta(minutes=len(timeline) + UNLOAD_MIN) >= start:
                out.append(trip)
    return out


def generate(start: datetime, end: datetime, step_minutes: int = 10, seed: int = SEED) -> tuple[list, list]:
    """Trips and pings for every truck from start to end."""
    pings = []
    ts = start.replace(second=0, microsecond=0)
    while ts <= end:
        pings.extend(state_at(t["id"], ts, seed) for t in TRUCKS)
        ts += timedelta(minutes=step_minutes)
    return trips_between(start, end, seed), pings


def backfill(hours: int = 72, step_minutes: int = 10, seed: int = SEED) -> int:
    """Store `hours` of trips and pings ending now. Returns the number of pings."""
    now = datetime.now(timezone.utc)
    end = now.replace(minute=now.minute - now.minute % step_minutes, second=0, microsecond=0)
    db.init_db()
    trips, pings = generate(end - timedelta(hours=hours), end, step_minutes, seed)
    db.insert_trips(trips)
    return db.insert_pings(pings)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill the database with simulated trips and pings.")
    parser.add_argument("--hours", type=int, default=72)
    parser.add_argument("--step", type=int, default=10, help="minutes between pings")
    args = parser.parse_args()
    n = backfill(args.hours, args.step)
    print(f"stored {n} pings and {db.trip_count()} trips in {db.db_path()}")


if __name__ == "__main__":
    main()
