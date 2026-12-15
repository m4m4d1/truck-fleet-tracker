"""Corridor geometry: distances, positions along a corridor and rest stops.

A corridor is a polyline of waypoints. Straight-line distances between waypoints are
scaled up to the corridor's road distance, so "km 390" means 390 km of road from the
first waypoint, and its position is found by walking along the polyline.
"""
import math
from functools import lru_cache

from .config import CORRIDOR_BY_ID

EARTH_KM = 6371.0


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_KM * math.asin(math.sqrt(a))


@lru_cache(maxsize=None)
def waypoint_km(corridor_id: str) -> tuple[float, ...]:
    """Road km of every waypoint, from the start of the corridor."""
    c = CORRIDOR_BY_ID[corridor_id]
    pts = c["waypoints"]
    straight = [0.0]
    for a, b in zip(pts, pts[1:]):
        straight.append(straight[-1] + haversine(a["lat"], a["lon"], b["lat"], b["lon"]))
    scale = c["km"] / straight[-1]
    return tuple(round(s * scale, 3) for s in straight)


def _segment(corridor_id: str, km: float) -> int:
    kms = waypoint_km(corridor_id)
    for i in range(len(kms) - 1):
        if km < kms[i + 1]:
            return i
    return len(kms) - 2


def point_at(corridor_id: str, km: float) -> tuple[float, float]:
    """Latitude and longitude at `km` from the start of the corridor."""
    c = CORRIDOR_BY_ID[corridor_id]
    km = min(max(km, 0.0), c["km"])
    kms = waypoint_km(corridor_id)
    i = _segment(corridor_id, km)
    a, b = c["waypoints"][i], c["waypoints"][i + 1]
    f = (km - kms[i]) / (kms[i + 1] - kms[i])
    return round(a["lat"] + f * (b["lat"] - a["lat"]), 5), round(a["lon"] + f * (b["lon"] - a["lon"]), 5)


def segment_kind(corridor_id: str, km: float) -> str | None:
    """'urban', 'grade', 'rough' or None for the stretch of road at `km`."""
    c = CORRIDOR_BY_ID[corridor_id]
    return c["waypoints"][_segment(corridor_id, km)].get("seg")


def corridor_km(corridor_id: str, direction: str, trip_km: float) -> float:
    """Convert distance driven on a trip into km from the corridor's start."""
    total = CORRIDOR_BY_ID[corridor_id]["km"]
    return trip_km if direction == "forward" else total - trip_km


def rest_stops(corridor_id: str) -> list[dict]:
    c = CORRIDOR_BY_ID[corridor_id]
    kms = waypoint_km(corridor_id)
    return [{"name": w["name"], "km": round(k, 1), "lat": w["lat"], "lon": w["lon"]}
            for w, k in zip(c["waypoints"], kms) if w.get("rest")]


def path(corridor_id: str) -> list[list[float]]:
    return [[w["lat"], w["lon"]] for w in CORRIDOR_BY_ID[corridor_id]["waypoints"]]


def ends(corridor_id: str, direction: str) -> tuple[str, str]:
    """Origin and destination names for a trip in `direction`."""
    pts = CORRIDOR_BY_ID[corridor_id]["waypoints"]
    first, last = pts[0]["name"], pts[-1]["name"]
    return (first, last) if direction == "forward" else (last, first)


def nearest_km(corridor_id: str, lat: float, lon: float) -> tuple[float, float]:
    """Closest corridor km to a position, and how far off the corridor it is (km)."""
    c = CORRIDOR_BY_ID[corridor_id]
    kms = waypoint_km(corridor_id)
    k = math.cos(math.radians(lat))
    best = (0.0, float("inf"))
    for i, (a, b) in enumerate(zip(c["waypoints"], c["waypoints"][1:])):
        # Project onto the segment in a local flat (equirectangular) frame.
        ax, ay, bx, by = a["lon"] * k, a["lat"], b["lon"] * k, b["lat"]
        dx, dy = bx - ax, by - ay
        f = ((lon * k - ax) * dx + (lat - ay) * dy) / (dx * dx + dy * dy)
        f = min(1.0, max(0.0, f))
        d = haversine(lat, lon, a["lat"] + f * (b["lat"] - a["lat"]), a["lon"] + f * (b["lon"] - a["lon"]))
        if d < best[1]:
            best = (kms[i] + f * (kms[i + 1] - kms[i]), d)
    return round(best[0], 2), round(best[1], 3)
