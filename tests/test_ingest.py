from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import geo
from app.main import app

DEP = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=2)
TRIP = {"id": "JB-0001", "truck_id": "T13", "corridor_id": "jkt-bdg", "direction": "forward",
        "cargo": "Textile rolls", "payload_t": 12.0, "departure_planned": DEP.isoformat()}


def ping(km: float, minutes: float, speed: float = 55.0, **kw) -> dict:
    lat, lon = geo.point_at("jkt-bdg", km)
    body = {"truck_id": "T13", "trip_id": "JB-0001", "timestamp": (DEP + timedelta(minutes=minutes)).isoformat(),
            "lat": lat, "lon": lon, "speed_kmh": speed, "trip_km": km, "fuel_l": km * 0.3, "driver_id": "D13a"}
    body.update(kw)
    return body


def test_register_trip_then_report_progress():
    with TestClient(app) as c:
        res = c.post("/api/trips", json=TRIP)
        assert res.status_code == 201
        body = res.json()
        assert body["status"] == "planned" and body["origin"] == "Jakarta (Cawang)"
        assert body["arrival_planned"] > body["departure_planned"]
        for i, km in enumerate([0, 20, 40, 60, 75]):
            res = c.post("/api/pings", json=ping(km, i * 20))
            assert res.status_code == 201
        trip = res.json()["trip"]
        assert trip["status"] == "en_route" and trip["progress_pct"] == 50.0
        assert c.get("/api/trucks/T13").json()["trip"]["id"] == "JB-0001"


def test_position_is_placed_on_the_corridor_without_odometer():
    with TestClient(app) as c:
        c.post("/api/trips", json=TRIP)
        body = ping(90, 100)
        body.pop("trip_km")
        trip = c.post("/api/pings", json=body).json()["trip"]
        assert abs(trip["progress_pct"] - 60.0) < 1.0


def test_overloaded_trip_raises_an_alert():
    with TestClient(app) as c:
        c.post("/api/trips", json={**TRIP, "id": "JB-0002", "payload_t": 24.0})
        c.post("/api/pings", json=ping(0, 0, trip_id="JB-0002"))
        res = c.post("/api/pings", json=ping(10, 15, trip_id="JB-0002"))
        kinds = {a["kind"] for a in res.json()["alerts"]}
        assert "overloaded" in kinds


def test_ingest_validates_input():
    with TestClient(app) as c:
        c.post("/api/trips", json=TRIP)
        assert c.post("/api/pings", json=ping(10, 5, truck_id="T99")).status_code == 422
        assert c.post("/api/pings", json=ping(10, 5, lat=40.0)).status_code == 422
        assert c.post("/api/pings", json=ping(10, 5, speed=300)).status_code == 422
        assert c.post("/api/pings", json=ping(10, 5, trip_id="nope")).status_code == 422
        assert c.post("/api/pings", json=ping(10, 5, truck_id="T12")).status_code == 422  # not this truck's trip
        assert c.post("/api/pings", json={"truck_id": "T13"}).status_code == 422


def test_parked_ping_without_trip():
    with TestClient(app) as c:
        res = c.post("/api/pings", json={"truck_id": "T13", "lat": -6.245, "lon": 106.87, "speed_kmh": 0,
                                         "ignition": False})
        assert res.status_code == 201 and res.json()["trip"] is None
        assert c.get("/api/trucks/T13").json()["state"] == "depot"


def test_trip_validation():
    with TestClient(app) as c:
        assert c.post("/api/trips", json=TRIP).status_code == 201
        assert c.post("/api/trips", json=TRIP).status_code == 409
        assert c.post("/api/trips", json={**TRIP, "id": "JB-0003", "corridor_id": "jkt-sby"}).status_code == 422
        assert c.post("/api/trips", json={**TRIP, "id": "JB-0004", "arrival_planned": DEP.isoformat()}).status_code == 422
        assert c.post("/api/trips", json={**TRIP, "id": "bad id!"}).status_code == 422


def test_api_key_is_enforced_when_set(monkeypatch):
    monkeypatch.setenv("TF_API_KEY", "secret")
    with TestClient(app) as c:
        assert c.post("/api/trips", json=TRIP).status_code == 401
        assert c.post("/api/trips", json=TRIP, headers={"X-API-Key": "secret"}).status_code == 201
        assert c.post("/api/pings", json=ping(5, 10)).status_code == 401
        assert c.post("/api/pings", json=ping(5, 10), headers={"X-API-Key": "secret"}).status_code == 201
