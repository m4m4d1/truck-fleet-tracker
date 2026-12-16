"""Trip analytics: progress, ETA, delay, fuel, driver hours, axle load and alerts.

Everything here works on plain dicts (a trip and its GPS pings, oldest first), so the
same functions serve the API, the tests and the demo export.

  * Progress and ETA: distance left divided by a blend of the truck's recent moving
    speed and its timetable speed, plus a rest allowance for every 4 hours of driving.
  * Delay: ETA (or actual arrival) minus the timetabled arrival.
  * Driver hours (UU 22/2009 Art. 90): a driver's continuous driving resets after at
    least MIN_REST_MIN off the wheel; alerts above MAX_CONTINUOUS_DRIVE_MIN in one
    stretch or MAX_DAILY_DRIVE_MIN in one calendar day (WIB).
  * Overloading (ODOL): gross weight against the truck's JBI and the heaviest axle
    against the road's MST, each with OVERLOAD_TOLERANCE_PCT.
  * Unexpected stops: standing still for STOP_MINUTES or more away from a rest stop
    and away from both ends of the trip.
"""
from datetime import datetime, timedelta, timezone

from . import config, geo
from .config import CORRIDOR_BY_ID, DRIVERS, TRUCK_BY_ID, TRUCK_TYPES

ALERT_KINDS = {
    "overloaded": {"en": "Overloaded", "id": "Muatan berlebih"},
    "late": {"en": "Running late", "id": "Terlambat"},
    "driving_hours": {"en": "Driving too long", "id": "Mengemudi terlalu lama"},
    "unexpected_stop": {"en": "Unexpected stop", "id": "Berhenti di luar jadwal"},
}
END_KM = 2.0  # stops this close to the origin or destination are loading / unloading
WIB = timedelta(hours=7)  # driving days are counted in Western Indonesian Time


def parse(ts) -> datetime:
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def iso(ts: datetime | None) -> str | None:
    return ts.astimezone(timezone.utc).isoformat(timespec="seconds") if ts else None


def minutes_between(a, b) -> float:
    return (parse(b) - parse(a)).total_seconds() / 60


# ---- load ----------------------------------------------------------------
def axle_check(truck_type: str, payload_t: float, corridor_id: str) -> dict:
    """Gross weight against JBI and axle loads against MST for a loaded truck."""
    t = TRUCK_TYPES[truck_type]
    gross = t["tare_t"] + payload_t
    mst = config.mst_tonnes(corridor_id)
    tol = 1 + config.OVERLOAD_TOLERANCE_PCT / 100
    axles = [{"group": name, "axles": n, "load_t": round(gross * share / n, 2)}
             for name, n, share in t["axle_groups"]]
    max_axle = max(a["load_t"] for a in axles)
    gross_over = (gross / t["jbi_t"] - 1) * 100
    axle_over = (max_axle / mst - 1) * 100
    return {
        "gross_t": round(gross, 2), "jbi_t": t["jbi_t"], "gross_over_pct": round(gross_over, 1),
        "max_axle_t": max_axle, "mst_t": mst, "axle_over_pct": round(axle_over, 1),
        "tolerance_pct": config.OVERLOAD_TOLERANCE_PCT, "axles": axles,
        "overloaded": gross > t["jbi_t"] * tol or max_axle > mst * tol,
    }


# ---- stops and driving -----------------------------------------------------
def _moving(p: dict) -> bool:
    return p["speed_kmh"] >= config.MOVING_KMH


def _rest_stop_near(corridor_id: str, lat: float, lon: float) -> str | None:
    for r in geo.rest_stops(corridor_id):
        if geo.haversine(lat, lon, r["lat"], r["lon"]) <= config.REST_RADIUS_KM:
            return r["name"]
    return None


def stops(trip: dict, pings: list[dict]) -> list[dict]:
    """Every stop on the way (not at either end), with where and how long."""
    total = CORRIDOR_BY_ID[trip["corridor_id"]]["km"]
    out, run = [], []

    def close(run: list[dict], end: dict | None) -> None:
        first = run[0]
        km = first.get("trip_km")
        if km is not None and (km < END_KM or km > total - END_KM):
            return
        last_ts = end["timestamp"] if end else run[-1]["timestamp"]
        minutes = minutes_between(first["timestamp"], last_ts)
        rest = _rest_stop_near(trip["corridor_id"], first["lat"], first["lon"])
        out.append({"start": first["timestamp"], "minutes": round(minutes), "ongoing": end is None,
                    "lat": first["lat"], "lon": first["lon"], "trip_km": km, "rest_stop": rest,
                    "unexpected": rest is None and minutes >= config.STOP_MINUTES})

    for p in pings:
        if _moving(p):
            if run:
                close(run, p)
                run = []
        else:
            run.append(p)
    if run:
        close(run, None)
    return out


def driving(trip: dict, pings: list[dict]) -> dict:
    """Driving time per driver and stretches that broke the limits.

    A ping's speed is taken to hold until the next ping (gaps longer than 30 minutes
    count as 30). A driver's continuous driving starts again after MIN_REST_MIN off the
    wheel, whether the truck stood still or a co-driver drove.
    """
    drivers = list(dict.fromkeys(list(trip.get("drivers") or []) +
                                 [p["driver_id"] for p in pings if p.get("driver_id")]))
    cont = {d: 0.0 for d in drivers}
    off = {d: float("inf") for d in drivers}
    total = {d: 0.0 for d in drivers}
    peak = {d: 0.0 for d in drivers}
    stretch_start: dict[str, str] = {}
    per_day: dict[tuple, float] = {}
    episodes, daily_hits = [], {}

    def end_stretch(d: str) -> None:
        if cont[d] > config.MAX_CONTINUOUS_DRIVE_MIN:
            start = parse(stretch_start[d])
            episodes.append({"driver_id": d, "start": stretch_start[d], "minutes": round(cont[d]),
                             "timestamp": iso(start + timedelta(minutes=config.MAX_CONTINUOUS_DRIVE_MIN))})
        cont[d] = 0.0

    for p, q in zip(pings, pings[1:]):
        dt = min(30.0, minutes_between(p["timestamp"], q["timestamp"]))
        d = p.get("driver_id") if _moving(p) else None
        for o in drivers:
            if o != d:
                off[o] += dt
        if d is None:
            continue
        if off[d] >= config.MIN_REST_MIN:
            end_stretch(d)
            stretch_start[d] = p["timestamp"]
        off[d] = 0.0
        cont[d] += dt
        total[d] += dt
        peak[d] = max(peak[d], cont[d])
        day = (parse(p["timestamp"]) + WIB).date().isoformat()
        per_day[(d, day)] = per_day.get((d, day), 0.0) + dt
        if per_day[(d, day)] > config.MAX_DAILY_DRIVE_MIN and (d, day) not in daily_hits:
            daily_hits[(d, day)] = q["timestamp"]
    current = {d: (cont[d] if off[d] < config.MIN_REST_MIN else 0.0) for d in drivers}
    for d in drivers:
        if d in stretch_start:
            end_stretch(d)
    return {
        "drivers": [{"id": d, "name": DRIVERS.get(d, {}).get("name", d), "driving_min": round(total[d]),
                     "max_continuous_min": round(peak[d]), "continuous_min": round(current[d])}
                    for d in drivers],
        "continuous_over": episodes,
        "daily_over": [{"driver_id": d, "day": day, "timestamp": ts, "minutes": round(per_day[(d, day)])}
                       for (d, day), ts in daily_hits.items()],
    }


# ---- trip view -----------------------------------------------------------
def planned_minutes(trip: dict) -> float:
    return minutes_between(trip["departure_planned"], trip["arrival_planned"])


def trip_view(trip: dict, pings: list[dict], now: datetime | None = None, detail: bool = False) -> dict:
    """A trip with its progress, ETA, delay, fuel, driver hours and load check."""
    now = now or datetime.now(timezone.utc)
    corridor = CORRIDOR_BY_ID[trip["corridor_id"]]
    truck = TRUCK_BY_ID[trip["truck_id"]]
    total = corridor["km"]
    load = axle_check(truck["type"], trip["payload_t"], trip["corridor_id"])
    view = {k: trip[k] for k in ("id", "truck_id", "corridor_id", "direction", "origin", "destination",
                                 "cargo", "payload_t")}
    view["departure_planned"] = iso(parse(trip["departure_planned"]))
    view["arrival_planned"] = iso(parse(trip["arrival_planned"]))
    view["drivers"] = [{"id": d, "name": DRIVERS.get(d, {}).get("name", d)} for d in trip.get("drivers") or []]
    view["load"] = load
    view["km_total"] = total

    if not pings:
        start = max(now, parse(trip["departure_planned"]))
        eta = start + timedelta(minutes=planned_minutes(trip))
        view.update(status="planned", state="depot", departed_at=None, arrived_at=None, km_done=0.0,
                    km_left=float(total), progress_pct=0.0, eta=iso(eta),
                    delay_min=round(minutes_between(trip["arrival_planned"], eta)), fuel_l=None,
                    l_per_100km=None, avg_speed_kmh=None, position=None, current_stop=None,
                    driving={"drivers": [], "continuous_over": [], "daily_over": []})
        view["late"] = view["delay_min"] > config.LATE_MINUTES
        return view

    last = pings[-1]
    km_done = max((p["trip_km"] for p in pings if p.get("trip_km") is not None), default=0.0)
    km_done = min(km_done, float(total))
    fuel = max((p["fuel_l"] for p in pings if p.get("fuel_l") is not None), default=None)
    first_move = next((p for p in pings if _moving(p)), pings[0])
    arrived = next((p for p in pings if p.get("trip_km") is not None and p["trip_km"] >= total - 0.5), None)
    stop_list = stops(trip, pings)
    drive = driving(trip, pings)
    driving_h = sum(d["driving_min"] for d in drive["drivers"]) / 60

    if arrived:
        status, eta = "arrived", parse(arrived["timestamp"])
    else:
        status = "en_route"
        recent = [p["speed_kmh"] for p in pings if _moving(p)
                  and minutes_between(p["timestamp"], last["timestamp"]) <= 180]
        plan = TRUCK_TYPES[truck["type"]]["cruise"][corridor["road"]] * corridor["plan_factor"]
        speed = 0.5 * plan + 0.5 * (sum(recent) / len(recent)) if len(recent) >= 3 else plan
        drive_min = (total - km_done) / speed * 60
        rest_min = drive_min / 240 * config.PLAN_REST_MIN
        eta = parse(last["timestamp"]) + timedelta(minutes=drive_min + rest_min)

    current_stop = stop_list[-1] if stop_list and stop_list[-1]["ongoing"] and status == "en_route" else None
    if status == "arrived":
        state = "depot"
    elif _moving(last):
        state = "driving"
    elif current_stop and current_stop["unexpected"]:
        state = "stopped"
    elif current_stop and current_stop["rest_stop"]:
        state = "resting"
    else:
        state = "stopped"

    delay = round(minutes_between(trip["arrival_planned"], eta))
    view.update(
        status=status, state=state, departed_at=first_move["timestamp"],
        arrived_at=arrived["timestamp"] if arrived else None,
        km_done=round(km_done, 1), km_left=round(total - km_done, 1),
        progress_pct=round(km_done / total * 100, 1), eta=iso(eta), delay_min=delay,
        late=delay > config.LATE_MINUTES,
        fuel_l=round(fuel, 1) if fuel is not None else None,
        l_per_100km=round(fuel / km_done * 100, 1) if fuel is not None and km_done >= 20 else None,
        avg_speed_kmh=round(km_done / driving_h, 1) if driving_h > 0.25 else None,
        position={"lat": last["lat"], "lon": last["lon"], "speed_kmh": last["speed_kmh"],
                  "timestamp": last["timestamp"], "driver_id": last.get("driver_id")},
        current_stop=current_stop,
        driving=drive,
    )
    if detail:
        view["stops"] = stop_list
    return view


# ---- alerts --------------------------------------------------------------
def _alert(kind: str, severity: str, view: dict, ts: str, value, limit, unit: str,
           detail_en: str, detail_id: str, lat=None, lon=None) -> dict:
    pos = view.get("position") or {}
    return {"kind": kind, "severity": severity, "title": ALERT_KINDS[kind], "truck_id": view["truck_id"],
            "plate": TRUCK_BY_ID[view["truck_id"]]["plate"], "trip_id": view["id"], "timestamp": iso(parse(ts)),
            "value": value, "limit": limit, "unit": unit, "lat": lat if lat is not None else pos.get("lat"),
            "lon": lon if lon is not None else pos.get("lon"), "detail": {"en": detail_en, "id": detail_id}}


def trip_alerts(view: dict) -> list[dict]:
    """Alerts raised by one trip (a trip view with status other than planned)."""
    if view["status"] == "planned":
        return []
    out = []
    load = view["load"]
    if load["overloaded"]:
        over = max(load["gross_over_pct"], load["axle_over_pct"])
        out.append(_alert(
            "overloaded", "critical" if over > 20 else "warning", view, view["departed_at"],
            load["gross_t"], load["jbi_t"], "t",
            f"Gross {load['gross_t']} t vs JBI {load['jbi_t']} t ({load['gross_over_pct']:+.0f}%), "
            f"heaviest axle {load['max_axle_t']} t vs MST {load['mst_t']} t",
            f"Berat total {load['gross_t']} t vs JBI {load['jbi_t']} t ({load['gross_over_pct']:+.0f}%), "
            f"sumbu terberat {load['max_axle_t']} t vs MST {load['mst_t']} t"))
    if view["late"]:
        ts = view["arrived_at"] or view["position"]["timestamp"]
        word = ("arrived", "tiba") if view["arrived_at"] else ("ETA", "perkiraan tiba")
        out.append(_alert(
            "late", "critical" if view["delay_min"] > 3 * config.LATE_MINUTES else "warning", view, ts,
            view["delay_min"], config.LATE_MINUTES, "min",
            f"{word[0]} {view['delay_min']} min behind the timetable ({view['origin']} → {view['destination']})",
            f"{word[1]} {view['delay_min']} menit di belakang jadwal ({view['origin']} → {view['destination']})"))
    names = {d["id"]: d["name"] for d in view["driving"]["drivers"]}
    for e in view["driving"]["continuous_over"]:
        name = names.get(e["driver_id"], e["driver_id"])
        out.append(_alert(
            "driving_hours", "critical" if e["minutes"] > 1.25 * config.MAX_CONTINUOUS_DRIVE_MIN else "warning",
            view, e["timestamp"], e["minutes"], config.MAX_CONTINUOUS_DRIVE_MIN, "min",
            f"{name} drove {e['minutes']} min without a {config.MIN_REST_MIN:.0f}-minute break",
            f"{name} mengemudi {e['minutes']} menit tanpa istirahat {config.MIN_REST_MIN:.0f} menit"))
    for e in view["driving"]["daily_over"]:
        name = names.get(e["driver_id"], e["driver_id"])
        out.append(_alert(
            "driving_hours", "warning", view, e["timestamp"], e["minutes"], config.MAX_DAILY_DRIVE_MIN, "min",
            f"{name} drove {e['minutes'] / 60:.1f} h on {e['day']} (limit {config.MAX_DAILY_DRIVE_MIN / 60:.0f} h a day)",
            f"{name} mengemudi {e['minutes'] / 60:.1f} jam pada {e['day']} (batas {config.MAX_DAILY_DRIVE_MIN / 60:.0f} jam sehari)"))
    for s in view.get("stops") or []:
        if s["unexpected"]:
            still = (" and still standing", ", masih berhenti") if s["ongoing"] else ("", "")
            out.append(_alert(
                "unexpected_stop", "critical" if s["minutes"] >= 3 * config.STOP_MINUTES else "warning", view,
                s["start"], s["minutes"], config.STOP_MINUTES, "min",
                f"Stopped {s['minutes']} min away from any rest stop{still[0]}",
                f"Berhenti {s['minutes']} menit jauh dari tempat istirahat{still[1]}", s["lat"], s["lon"]))
    return out


def alerts(views: list[dict], since: datetime | None = None, kind: str | None = None) -> list[dict]:
    """Alerts from trip views (built with detail=True), newest first."""
    out = [a for v in views for a in trip_alerts(v)]
    if since is not None:
        out = [a for a in out if parse(a["timestamp"]) >= since]
    if kind:
        out = [a for a in out if a["kind"] == kind]
    return sorted(out, key=lambda a: a["timestamp"], reverse=True)
