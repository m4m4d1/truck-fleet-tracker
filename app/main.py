"""REST API (and, once the web/ folder exists, the dashboard).

    uvicorn app.main:app --reload      # then open http://localhost:8000 and /docs

Environment variables:
    TF_DB                       SQLite file (default data/fleet.db)
    TF_SIMULATE                 1 (default) to add simulated pings every TF_SIM_INTERVAL seconds
    TF_SIM_INTERVAL             seconds between simulated pings (default 60)
    TF_API_KEY                  if set, POST /api/pings and /api/trips require the header X-API-Key
    TF_LATE_MINUTES             delay that raises a "late" alert (default 60)
    TF_MAX_DRIVE_MINUTES        continuous driving limit (default 240, UU 22/2009)
    TF_MAX_DAILY_DRIVE_MINUTES  driving limit per driver per trip/day (default 480, UU 22/2009)
    TF_MIN_REST_MINUTES         break that resets continuous driving (default 30)
    TF_STOP_MINUTES             stop away from a rest stop that raises an alert (default 30)
    TF_OVERLOAD_TOLERANCE_PCT   tolerance over JBI and MST before "overloaded" (default 5)
    TF_MST_TONNES               heaviest axle load for every corridor (default by road class)
"""
import asyncio
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from . import __version__, config, db, fleet, geo, simulator
from .config import CORRIDORS, CORRIDOR_BY_ID, TRUCK_BY_ID, TRUCK_IDS, TRUCK_STATES, TRUCK_TYPES, TRUCKS
from .models import PingIn, TripIn

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


async def simulate_forever(interval: int) -> None:
    while True:
        await asyncio.sleep(interval)
        now = datetime.now(timezone.utc).replace(microsecond=0)
        db.insert_trips(simulator.trips_between(now - timedelta(hours=1), now))
        db.insert_pings([simulator.state_at(t["id"], now) for t in TRUCKS])


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    task = None
    if os.environ.get("TF_SIMULATE", "1") == "1":
        if db.count() == 0:
            simulator.backfill(hours=72)
        task = asyncio.create_task(simulate_forever(int(os.environ.get("TF_SIM_INTERVAL", "60"))))
    yield
    if task:
        task.cancel()


app = FastAPI(
    title="Truck Fleet Tracking System",
    description="Trucks on Indonesian freight corridors: live position, trip progress, ETA and delay, "
                "fuel, driver hours and overloading (ODOL) checks.",
    version=__version__,
    lifespan=lifespan,
)


def require_key(x_api_key: str | None) -> None:
    key = os.environ.get("TF_API_KEY")
    if key and x_api_key != key:
        raise HTTPException(401, "invalid or missing X-API-Key")


def load_views(hours: float = 72, truck_id: str | None = None, detail: bool = True) -> list[dict]:
    """Trip views for trips planned to arrive in the last `hours` or later."""
    now = datetime.now(timezone.utc)
    trips = db.trips(truck_id=truck_id, hours=hours)
    pings = db.pings_for_trips([t["id"] for t in trips])
    return [fleet.trip_view(t, pings[t["id"]], now, detail=detail) for t in trips]


def truck_view(truck: dict, latest: dict | None, views: list[dict]) -> dict:
    """A truck with its latest ping and its current (or next) trip."""
    mine = [v for v in views if v["truck_id"] == truck["id"]]
    current = None
    if latest and latest.get("trip_id"):
        current = next((v for v in mine if v["id"] == latest["trip_id"]), None)
    if current is None:
        current = next((v for v in mine if v["status"] == "planned"), None)
    ttype = TRUCK_TYPES[truck["type"]]
    state = current["state"] if current and current["status"] == "en_route" else "depot"
    alerts = fleet.trip_alerts(current) if current and current["status"] == "en_route" else []
    trip = None
    if current:
        trip = {k: v for k, v in current.items() if k not in ("stops",)}
    return {
        **{k: truck[k] for k in ("id", "plate", "type", "corridor", "cargo", "drivers")},
        "type_label": {"en": ttype["en"], "id": ttype["id"]},
        "corridor_name": CORRIDOR_BY_ID[truck["corridor"]]["name"],
        "state": state, "state_label": {k: TRUCK_STATES[state][k] for k in ("en", "id")},
        "latest": latest, "trip": trip,
        "alert_kinds": sorted({a["kind"] for a in alerts}),
    }


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": __version__, "pings": db.count(), "trips": db.trip_count()}


@app.get("/api/meta")
def meta() -> dict:
    """Thresholds, truck types, states and alert kinds, for building a UI."""
    return {
        "company": config.COMPANY,
        "thresholds": {
            "late_minutes": config.LATE_MINUTES, "max_continuous_drive_min": config.MAX_CONTINUOUS_DRIVE_MIN,
            "min_rest_min": config.MIN_REST_MIN, "max_daily_drive_min": config.MAX_DAILY_DRIVE_MIN,
            "stop_minutes": config.STOP_MINUTES, "overload_tolerance_pct": config.OVERLOAD_TOLERANCE_PCT,
            "mst_by_class": config.MST_BY_CLASS,
        },
        "truck_types": {k: {f: v[f] for f in ("en", "id", "tare_t", "rated_payload_t", "jbi_t")}
                        for k, v in TRUCK_TYPES.items()},
        "states": TRUCK_STATES,
        "alert_kinds": fleet.ALERT_KINDS,
    }


@app.get("/api/corridors")
def corridors() -> list[dict]:
    """Corridors with their polyline and rest stops, for the map."""
    return [{"id": c["id"], "name": c["name"], "label": c["label"], "road": c["road"],
             "road_class": c["road_class"], "km": c["km"], "color": c["color"],
             "mst_t": config.mst_tonnes(c["id"]), "path": geo.path(c["id"]),
             "rest_stops": geo.rest_stops(c["id"]),
             "trucks": [t["id"] for t in TRUCKS if t["corridor"] == c["id"]]} for c in CORRIDORS]


@app.get("/api/trucks")
def trucks() -> list[dict]:
    views = load_views(hours=48)
    latest = db.latest_by_truck()
    return [truck_view(t, latest.get(t["id"]), views) for t in TRUCKS]


@app.get("/api/trucks/{truck_id}")
def truck(truck_id: str) -> dict:
    if truck_id not in TRUCK_IDS:
        raise HTTPException(404, f"unknown truck '{truck_id}'")
    views = load_views(hours=72, truck_id=truck_id)
    body = truck_view(TRUCK_BY_ID[truck_id], db.latest_by_truck().get(truck_id), views)
    body["recent_trips"] = [{k: v[k] for k in ("id", "origin", "destination", "status", "departure_planned",
                                               "arrival_planned", "arrived_at", "delay_min", "late", "km_done",
                                               "fuel_l", "l_per_100km", "payload_t")}
                            | {"overloaded": v["load"]["overloaded"]}
                            for v in reversed(views) if v["status"] != "planned"]
    return body


@app.get("/api/trucks/{truck_id}/pings")
def truck_pings(truck_id: str, hours: int = Query(24, ge=1, le=24 * 14)) -> list[dict]:
    if truck_id not in TRUCK_IDS:
        raise HTTPException(404, f"unknown truck '{truck_id}'")
    return db.pings(truck_id=truck_id, hours=hours)


@app.get("/api/trips")
def trips(hours: int = Query(72, ge=1, le=24 * 30), truck_id: str | None = None,
          status: str | None = Query(None, pattern="^(planned|en_route|arrived)$")) -> list[dict]:
    if truck_id and truck_id not in TRUCK_IDS:
        raise HTTPException(404, f"unknown truck '{truck_id}'")
    views = load_views(hours=hours, truck_id=truck_id, detail=False)
    return [v for v in views if not status or v["status"] == status]


@app.get("/api/trips/{trip_id}")
def trip(trip_id: str) -> dict:
    t = db.get_trip(trip_id)
    if not t:
        raise HTTPException(404, f"unknown trip '{trip_id}'")
    view = fleet.trip_view(t, db.pings_for_trips([trip_id])[trip_id], detail=True)
    view["alerts"] = fleet.trip_alerts(view)
    return view


@app.get("/api/summary")
def summary() -> dict:
    now = datetime.now(timezone.utc)
    views = load_views(hours=72)
    latest = db.latest_by_truck()
    fleet_now = [truck_view(t, latest.get(t["id"]), views) for t in TRUCKS]
    states = {s: 0 for s in TRUCK_STATES}
    for t in fleet_now:
        states[t["state"]] += 1
    day = now - timedelta(hours=24)
    recent = [v for v in views if v["status"] == "en_route"
              or (v["status"] == "arrived" and fleet.parse(v["arrived_at"]) >= day)]
    on_time = [v for v in recent if not v["late"]]
    arrived = [v for v in views if v["status"] == "arrived" and v["fuel_l"]]
    km = sum(v["km_done"] for v in arrived)
    en_route = [t for t in fleet_now if t["trip"] and t["trip"]["status"] == "en_route"]
    worst = max(en_route, key=lambda t: t["trip"]["delay_min"], default=None)
    return {
        "trucks": len(TRUCKS),
        "en_route": len(en_route),
        "states": states,
        "trips_24h": len(recent),
        "on_time_pct": round(len(on_time) / len(recent) * 100, 1) if recent else None,
        "late_trips": len(recent) - len(on_time),
        "overloaded_en_route": sum(1 for t in en_route if t["trip"]["load"]["overloaded"]),
        "unexpected_stops": sum(1 for t in en_route if (t["trip"]["current_stop"] or {}).get("unexpected")),
        "fuel_l_per_100km": round(sum(v["fuel_l"] for v in arrived) / km * 100, 1) if km else None,
        "km_72h": round(sum(v["km_done"] for v in views)),
        "alerts_24h": len(fleet.alerts(views, since=day)),
        "worst": {"truck_id": worst["id"], "delay_min": worst["trip"]["delay_min"]} if worst else None,
    }


@app.get("/api/alerts")
def alerts(hours: int = Query(24, ge=1, le=24 * 30),
           kind: str | None = Query(None, pattern="^(overloaded|late|driving_hours|unexpected_stop)$")) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    return fleet.alerts(load_views(hours=hours + 24), since=since, kind=kind)[:200]


@app.post("/api/pings", status_code=201)
def ingest_ping(ping: PingIn, x_api_key: str | None = Header(None)) -> dict:
    """Store a position report from a truck's GPS tracker; returns the trip's updated state."""
    require_key(x_api_key)
    row = ping.model_dump()
    row["timestamp"] = row["timestamp"] or datetime.now(timezone.utc)
    trip = None
    if row["trip_id"]:
        trip = db.get_trip(row["trip_id"])
        if not trip or trip["truck_id"] != row["truck_id"]:
            raise HTTPException(422, f"trip '{row['trip_id']}' does not exist for truck {row['truck_id']}")
        if row["trip_km"] is None:  # trackers without an odometer: place the truck on the corridor
            ckm, _ = geo.nearest_km(trip["corridor_id"], row["lat"], row["lon"])
            row["trip_km"] = geo.corridor_km(trip["corridor_id"], trip["direction"], ckm)
    db.insert_pings([row])
    body = {"stored": 1, "truck_id": row["truck_id"], "trip": None}
    if trip:
        view = fleet.trip_view(trip, db.pings_for_trips([trip["id"]])[trip["id"]], detail=True)
        body["trip"] = {k: view[k] for k in ("id", "status", "state", "progress_pct", "km_left", "eta",
                                             "delay_min", "late")}
        body["alerts"] = fleet.trip_alerts(view)
    return body


@app.post("/api/trips", status_code=201)
def create_trip(trip: TripIn, x_api_key: str | None = Header(None)) -> dict:
    """Register a planned trip (from the dispatch system or a weighbridge ticket)."""
    require_key(x_api_key)
    if db.get_trip(trip.id):
        raise HTTPException(409, f"trip '{trip.id}' already exists")
    row = trip.model_dump()
    if TRUCK_BY_ID[row["truck_id"]]["corridor"] != row["corridor_id"]:
        raise HTTPException(422, f"truck {row['truck_id']} does not run the {row['corridor_id']} corridor")
    if row["arrival_planned"] is None:
        minutes = simulator.schedule_minutes(TRUCK_BY_ID[row["truck_id"]]["type"], row["corridor_id"])
        row["arrival_planned"] = row["departure_planned"] + timedelta(minutes=minutes)
    row["origin"], row["destination"] = geo.ends(row["corridor_id"], row["direction"])
    db.insert_trips([row])
    return fleet.trip_view(db.get_trip(trip.id), [])


if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
