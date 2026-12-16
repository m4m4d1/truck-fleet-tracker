from datetime import datetime, timedelta, timezone

import pytest

from app import config, fleet, geo

T0 = datetime(2026, 10, 26, 1, 0, tzinfo=timezone.utc)  # 08:00 WIB


def make_trip(**kw) -> dict:
    trip = {"id": "T09-test", "truck_id": "T09", "corridor_id": "jkt-bdg", "direction": "forward",
            "origin": "Jakarta (Cawang)", "destination": "Bandung (Buah Batu)", "cargo": "Retail goods",
            "payload_t": 4.0, "departure_planned": T0.isoformat(),
            "arrival_planned": (T0 + timedelta(minutes=190)).isoformat(), "drivers": ["D09a"]}
    trip.update(kw)
    return trip


def make_pings(trip: dict, legs: list[tuple], start_km: float = 0.0, step: int = 10) -> list[dict]:
    """legs: (minutes, speed_kmh, driver_id); one ping every `step` minutes."""
    pings, km, ts = [], start_km, T0
    for minutes, speed, driver in legs:
        for _ in range(0, minutes, step):
            ckm = geo.corridor_km(trip["corridor_id"], trip["direction"], km)
            lat, lon = geo.point_at(trip["corridor_id"], ckm)
            pings.append({"truck_id": trip["truck_id"], "trip_id": trip["id"], "timestamp": ts.isoformat(),
                          "lat": lat, "lon": lon, "speed_kmh": speed, "trip_km": round(km, 2),
                          "fuel_l": round(km * 0.18, 2), "ignition": speed > 0, "driver_id": driver})
            km += speed * step / 60
            ts += timedelta(minutes=step)
    return pings


def test_axle_check_within_limits():
    check = fleet.axle_check("tronton", 15.0, "jkt-sby")
    assert check["gross_t"] == 23.5
    assert check["mst_t"] == 10.0
    assert not check["overloaded"]
    assert check["max_axle_t"] == pytest.approx(23.5 * 0.76 / 2, abs=0.01)


def test_axle_check_flags_odol():
    check = fleet.axle_check("tronton", 23.0, "jkt-sby")  # 31.5 t on a 24 t truck
    assert check["overloaded"]
    assert check["gross_over_pct"] > 30
    assert check["max_axle_t"] > check["mst_t"]


def test_tolerance_and_mst_override(monkeypatch):
    assert not fleet.axle_check("cdd", 5.1, "jkt-bdg")["overloaded"]  # 8.5 t vs 8.25 t: within 5 %
    monkeypatch.setattr(config, "OVERLOAD_TOLERANCE_PCT", 0)
    assert fleet.axle_check("cdd", 5.1, "jkt-bdg")["overloaded"]
    monkeypatch.setattr(config, "OVERLOAD_TOLERANCE_PCT", 5)
    monkeypatch.setattr(config, "MST_OVERRIDE", "8")
    check = fleet.axle_check("tronton", 15.5, "jkt-sby")  # 9.1 t per rear axle on an 8 t road
    assert check["mst_t"] == 8.0 and check["overloaded"]


def test_continuous_driving_without_break_is_flagged():
    trip = make_trip()
    out = fleet.driving(trip, make_pings(trip, [(300, 60, "D09a"), (10, 0, "D09a")]))
    assert out["drivers"][0]["max_continuous_min"] == 300
    assert len(out["continuous_over"]) == 1
    assert out["continuous_over"][0]["minutes"] == 300


def test_a_30_minute_break_resets_continuous_driving():
    trip = make_trip()
    pings = make_pings(trip, [(150, 60, "D09a"), (30, 0, "D09a"), (150, 60, "D09a"), (10, 0, None)])
    out = fleet.driving(trip, pings)
    assert out["continuous_over"] == []
    assert out["drivers"][0]["driving_min"] == 300
    assert out["drivers"][0]["max_continuous_min"] == 150


def test_co_driver_taking_over_counts_as_rest():
    trip = make_trip(drivers=["D01a", "D01b"], truck_id="T01", corridor_id="jkt-sby")
    pings = make_pings(trip, [(180, 70, "D01a"), (180, 70, "D01b"), (180, 70, "D01a"), (10, 0, None)])
    out = fleet.driving(trip, pings)
    assert out["continuous_over"] == []
    assert {d["id"]: d["driving_min"] for d in out["drivers"]} == {"D01a": 360, "D01b": 180}


def test_daily_driving_limit():
    trip = make_trip(truck_id="T01", corridor_id="jkt-sby", drivers=["D01a"])
    legs = [(200, 60, "D01a"), (40, 0, "D01a")] * 3  # 10 h of driving between 08:00 and 20:00 WIB
    out = fleet.driving(trip, make_pings(trip, legs))
    assert out["continuous_over"] == []
    assert len(out["daily_over"]) == 1 and out["daily_over"][0]["minutes"] > 480


def test_stops_at_rest_area_versus_roadside():
    trip = make_trip()
    rest = next(r for r in geo.rest_stops("jkt-bdg") if 40 < r["km"] < 120)
    pings = make_pings(trip, [(60, rest["km"], "D09a"), (50, 0, "D09a"), (20, 60, "D09a"), (60, 0, "D09a")])
    found = fleet.stops(trip, pings)
    assert len(found) == 2
    assert found[0]["rest_stop"] == rest["name"] and not found[0]["unexpected"]
    assert found[1]["rest_stop"] is None and found[1]["unexpected"] and found[1]["ongoing"]


def test_waiting_at_the_origin_is_not_a_stop():
    trip = make_trip()
    pings = make_pings(trip, [(60, 0, "D09a"), (60, 50, "D09a")])
    assert fleet.stops(trip, pings) == []


def test_trip_view_progress_eta_and_delay():
    trip = make_trip()
    pings = make_pings(trip, [(90, 50, "D09a")])  # pings at 0..80 min, 66.7 km at the last one
    now = T0 + timedelta(minutes=90)
    view = fleet.trip_view(trip, pings, now)
    assert view["status"] == "en_route" and view["state"] == "driving"
    assert view["progress_pct"] == pytest.approx(44.4, abs=0.2)
    assert fleet.parse(view["eta"]) > now
    assert view["delay_min"] == round(fleet.minutes_between(trip["arrival_planned"], view["eta"]))
    assert view["l_per_100km"] == pytest.approx(18.0, abs=0.5)


def test_trip_view_arrived_and_late():
    trip = make_trip()
    pings = make_pings(trip, [(310, 30, "D09a"), (20, 0, "D09a")])
    view = fleet.trip_view(trip, pings)
    assert view["status"] == "arrived" and view["state"] == "depot"
    assert view["delay_min"] > config.LATE_MINUTES and view["late"]
    kinds = {a["kind"] for a in fleet.trip_alerts(view)}
    assert "late" in kinds and "driving_hours" in kinds


def test_planned_trip_has_timetable_eta():
    trip = make_trip()
    view = fleet.trip_view(trip, [], now=T0 - timedelta(hours=2))
    assert view["status"] == "planned" and view["delay_min"] == 0
    assert view["eta"] == fleet.iso(fleet.parse(trip["arrival_planned"]))


def test_alerts_are_sorted_and_filtered():
    good = make_trip(id="T09-a")
    heavy = make_trip(id="T12-b", truck_id="T12", payload_t=24.0, drivers=["D12a"],
                      arrival_planned=(T0 + timedelta(hours=8)).isoformat())
    views = [fleet.trip_view(good, make_pings(good, [(60, 50, "D09a")]), detail=True),
             fleet.trip_view(heavy, make_pings(heavy, [(60, 50, "D12a"), (60, 0, "D12a")]), detail=True)]
    hits = fleet.alerts(views)
    assert [a["truck_id"] for a in hits] == ["T12", "T12"]
    assert hits[0]["timestamp"] >= hits[1]["timestamp"]
    assert {a["kind"] for a in hits} == {"overloaded", "unexpected_stop"}
    assert [a["kind"] for a in fleet.alerts(views, kind="overloaded")] == ["overloaded"]
