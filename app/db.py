"""SQLite storage for trips and GPS pings (standard library only)."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config

PING_COLUMNS = ["truck_id", "trip_id", "timestamp", "lat", "lon", "speed_kmh", "trip_km", "fuel_l",
                "ignition", "driver_id"]
TRIP_COLUMNS = ["id", "truck_id", "corridor_id", "direction", "origin", "destination", "cargo", "payload_t",
                "departure_planned", "arrival_planned", "drivers"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS trips (
    id TEXT PRIMARY KEY,
    truck_id TEXT NOT NULL,
    corridor_id TEXT NOT NULL,
    direction TEXT NOT NULL,
    origin TEXT, destination TEXT, cargo TEXT,
    payload_t REAL NOT NULL,
    departure_planned TEXT NOT NULL,
    arrival_planned TEXT NOT NULL,
    drivers TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_trips_truck ON trips (truck_id, departure_planned);
CREATE TABLE IF NOT EXISTS pings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    truck_id TEXT NOT NULL,
    trip_id TEXT,
    timestamp TEXT NOT NULL,
    lat REAL NOT NULL, lon REAL NOT NULL,
    speed_kmh REAL NOT NULL,
    trip_km REAL, fuel_l REAL,
    ignition INTEGER NOT NULL DEFAULT 1,
    driver_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_pings_truck_time ON pings (truck_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_pings_trip ON pings (trip_id, timestamp);
"""


def db_path() -> Path:
    return config.DB_PATH


@contextmanager
def connect():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


def to_iso(ts: datetime) -> str:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).isoformat(timespec="seconds")


def _ping_row(p: dict) -> dict:
    p = dict(p)
    p["ignition"] = bool(p["ignition"])
    return p


def _trip_row(t: dict) -> dict:
    t = dict(t)
    t["drivers"] = [d for d in (t.get("drivers") or "").split(",") if d]
    return t


def insert_pings(rows: list[dict]) -> int:
    def value(r: dict, c: str):
        v = r.get(c)
        if c == "timestamp":
            return to_iso(v) if isinstance(v, datetime) else v
        if c == "ignition":
            return int(bool(v))
        return v

    data = [tuple(value(r, c) for c in PING_COLUMNS) for r in rows]
    with connect() as conn:
        conn.executemany(
            f"INSERT INTO pings ({', '.join(PING_COLUMNS)}) VALUES ({', '.join('?' * len(PING_COLUMNS))})", data)
    return len(data)


def insert_trips(rows: list[dict], replace: bool = False) -> int:
    """Store trips. Existing ids are kept unless `replace` is set. Returns rows written."""
    def value(r: dict, c: str):
        v = r.get(c)
        if c in ("departure_planned", "arrival_planned"):
            return to_iso(v) if isinstance(v, datetime) else v
        if c == "drivers":
            return ",".join(v or [])
        return v

    verb = "INSERT OR REPLACE" if replace else "INSERT OR IGNORE"
    data = [tuple(value(r, c) for c in TRIP_COLUMNS) for r in rows]
    with connect() as conn:
        before = conn.total_changes
        conn.executemany(
            f"{verb} INTO trips ({', '.join(TRIP_COLUMNS)}) VALUES ({', '.join('?' * len(TRIP_COLUMNS))})", data)
        return conn.total_changes - before


def count() -> int:
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM pings").fetchone()[0]


def trip_count() -> int:
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM trips").fetchone()[0]


def latest_by_truck() -> dict[str, dict]:
    sql = """
        SELECT p.* FROM pings p
        JOIN (SELECT truck_id, MAX(timestamp) AS ts FROM pings GROUP BY truck_id) m
          ON p.truck_id = m.truck_id AND p.timestamp = m.ts
        ORDER BY p.id
    """
    with connect() as conn:
        return {row["truck_id"]: _ping_row(row) for row in conn.execute(sql)}


def pings(truck_id: str | None = None, trip_id: str | None = None, hours: float | None = 72) -> list[dict]:
    sql = "SELECT * FROM pings WHERE 1 = 1"
    args: list = []
    if hours is not None:
        sql += " AND timestamp >= ?"
        args.append(to_iso(datetime.now(timezone.utc) - timedelta(hours=hours)))
    if truck_id:
        sql += " AND truck_id = ?"
        args.append(truck_id)
    if trip_id:
        sql += " AND trip_id = ?"
        args.append(trip_id)
    with connect() as conn:
        return [_ping_row(r) for r in conn.execute(sql + " ORDER BY timestamp, id", args)]


def pings_for_trips(trip_ids: list[str]) -> dict[str, list[dict]]:
    """All pings of the given trips, grouped by trip id."""
    out: dict[str, list[dict]] = {t: [] for t in trip_ids}
    if not trip_ids:
        return out
    with connect() as conn:
        for i in range(0, len(trip_ids), 500):
            chunk = trip_ids[i:i + 500]
            sql = f"SELECT * FROM pings WHERE trip_id IN ({', '.join('?' * len(chunk))}) ORDER BY timestamp, id"
            for r in conn.execute(sql, chunk):
                out[r["trip_id"]].append(_ping_row(r))
    return out


def trips(truck_id: str | None = None, hours: float | None = 72, until: datetime | None = None) -> list[dict]:
    """Trips planned to arrive in the last `hours` or later (and to depart before `until`)."""
    sql = "SELECT * FROM trips WHERE 1 = 1"
    args: list = []
    if hours is not None:
        sql += " AND arrival_planned >= ?"
        args.append(to_iso(datetime.now(timezone.utc) - timedelta(hours=hours)))
    if until is not None:
        sql += " AND departure_planned <= ?"
        args.append(to_iso(until))
    if truck_id:
        sql += " AND truck_id = ?"
        args.append(truck_id)
    with connect() as conn:
        return [_trip_row(r) for r in conn.execute(sql + " ORDER BY departure_planned", args)]


def get_trip(trip_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
    return _trip_row(row) if row else None
