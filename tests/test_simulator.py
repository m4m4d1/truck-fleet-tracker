from datetime import datetime, timedelta, timezone

from app import db, geo, simulator
from app.config import CORRIDORS, PERIOD_H, TRUCK_BY_ID, TRUCKS

NOW = datetime(2026, 10, 26, 3, 0, tzinfo=timezone.utc)


def test_corridor_geometry_matches_road_distance():
    for c in CORRIDORS:
        kms = geo.waypoint_km(c["id"])
        assert kms[0] == 0 and abs(kms[-1] - c["km"]) < 0.01
        assert geo.point_at(c["id"], 0) == (c["waypoints"][0]["lat"], c["waypoints"][0]["lon"])
        assert geo.point_at(c["id"], c["km"]) == (c["waypoints"][-1]["lat"], c["waypoints"][-1]["lon"])
        assert len(geo.rest_stops(c["id"])) >= 3


def test_generate_covers_every_truck_and_step():
    trips, pings = simulator.generate(NOW - timedelta(hours=6), NOW, step_minutes=10)
    assert len(pings) == 37 * len(TRUCKS)
    assert {p["truck_id"] for p in pings} == {t["id"] for t in TRUCKS}
    assert {t["truck_id"] for t in trips} == {t["id"] for t in TRUCKS}


def test_pings_stay_on_the_corridor_and_plausible():
    _, pings = simulator.generate(NOW - timedelta(hours=48), NOW, step_minutes=20)
    for p in pings:
        corridor = TRUCK_BY_ID[p["truck_id"]]["corridor"]
        assert geo.nearest_km(corridor, p["lat"], p["lon"])[1] < 1.0
        assert 0 <= p["speed_kmh"] <= 80
        if p["trip_id"]:
            assert p["trip_km"] is not None and p["fuel_l"] >= 0
        else:
            assert p["speed_kmh"] == 0 and not p["ignition"]


def test_trips_reach_their_destination_within_the_cycle():
    for t in TRUCKS:
        for k in range(250, 256):
            trip, departure, timeline = simulator.simulate_trip(t["id"], k)
            corridor = next(c for c in CORRIDORS if c["id"] == t["corridor"])
            assert timeline[-1][0] == corridor["km"]
            assert departure >= trip["departure_planned"]
            assert len(timeline) + simulator.UNLOAD_MIN < PERIOD_H[t["corridor"]] * 60 - 150


def test_progress_and_fuel_only_grow_during_a_trip():
    _, _, timeline = simulator.simulate_trip("T01", 240)
    kms = [s[0] for s in timeline]
    fuel = [s[2] for s in timeline]
    assert kms == sorted(kms) and fuel == sorted(fuel)
    litres_per_100km = fuel[-1] / kms[-1] * 100
    assert 20 < litres_per_100km < 45


def test_overload_prone_trucks_carry_more():
    def avg_payload(truck_id):
        trips = [simulator.plan_trip(truck_id, k) for k in range(0, 60, 2)]
        return sum(t["payload_t"] for t in trips) / len(trips)

    assert avg_payload("T04") > 1.2 * avg_payload("T01")  # both tronton on Jakarta-Surabaya


def test_backfill_stores_pings_and_trips():
    n = simulator.backfill(hours=6)
    assert n == 37 * len(TRUCKS)
    assert db.count() == n
    assert db.trip_count() >= len(TRUCKS)
    assert set(db.latest_by_truck()) == {t["id"] for t in TRUCKS}
