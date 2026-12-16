from fastapi.testclient import TestClient

from app import simulator
from app.config import CORRIDORS, TRUCKS
from app.main import app

KINDS = {"overloaded", "late", "driving_hours", "unexpected_stop"}


def client() -> TestClient:
    simulator.backfill(hours=24)
    return TestClient(app)


def test_health():
    with client() as c:
        body = c.get("/api/health").json()
        assert body["status"] == "ok"
        assert body["pings"] == 145 * len(TRUCKS)
        assert body["trips"] >= len(TRUCKS)


def test_trucks_have_position_and_current_trip():
    with client() as c:
        trucks = c.get("/api/trucks").json()
        assert len(trucks) == len(TRUCKS)
        for t in trucks:
            assert t["state"] in {"driving", "resting", "stopped", "depot"}
            assert t["latest"]["lat"] and t["latest"]["lon"]
            assert t["trip"] is not None
            assert 0 <= t["trip"]["progress_pct"] <= 100
        assert any(t["trip"]["status"] == "en_route" for t in trucks)


def test_truck_detail_history_and_unknown_truck():
    with client() as c:
        body = c.get("/api/trucks/T01").json()
        assert body["plate"] == "B 9041 TLN"
        assert all(t["status"] != "planned" for t in body["recent_trips"])
        rows = c.get("/api/trucks/T01/pings?hours=6").json()
        assert 36 <= len(rows) <= 37
        assert all(r["truck_id"] == "T01" for r in rows)
        assert c.get("/api/trucks/T99").status_code == 404
        assert c.get("/api/trucks/T99/pings").status_code == 404


def test_trips_and_trip_detail():
    with client() as c:
        trips = c.get("/api/trips?hours=24").json()
        assert {t["status"] for t in trips} <= {"planned", "en_route", "arrived"}
        done = c.get("/api/trips?hours=24&status=arrived").json()
        assert all(t["status"] == "arrived" and t["progress_pct"] == 100 for t in done)
        one = c.get("/api/trips/" + trips[0]["id"]).json()
        assert "stops" in one and "alerts" in one and one["load"]["jbi_t"] > 0
        assert c.get("/api/trips/nope").status_code == 404
        assert c.get("/api/trips?status=lost").status_code == 422


def test_summary_counts_every_truck():
    with client() as c:
        body = c.get("/api/summary").json()
        assert body["trucks"] == len(TRUCKS)
        assert sum(body["states"].values()) == len(TRUCKS)
        assert body["en_route"] == len(TRUCKS) - body["states"]["depot"]
        assert 0 <= body["on_time_pct"] <= 100
        assert 15 < body["fuel_l_per_100km"] < 50


def test_alerts_endpoint():
    with client() as c:
        alerts = c.get("/api/alerts?hours=24").json()
        assert all(a["kind"] in KINDS for a in alerts)
        assert alerts == sorted(alerts, key=lambda a: a["timestamp"], reverse=True)
        late = c.get("/api/alerts?hours=24&kind=late").json()
        assert all(a["kind"] == "late" and a["value"] > a["limit"] for a in late)
        assert c.get("/api/alerts?kind=bogus").status_code == 422


def test_corridors_and_meta():
    with client() as c:
        corridors = c.get("/api/corridors").json()
        assert [x["id"] for x in corridors] == [x["id"] for x in CORRIDORS]
        assert all(len(x["path"]) >= 5 and x["rest_stops"] for x in corridors)
        meta = c.get("/api/meta").json()
        assert meta["thresholds"]["max_continuous_drive_min"] == 240
        assert set(meta["alert_kinds"]) == KINDS
