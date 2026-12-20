# Truck Fleet Tracking System

**Sistem Pelacakan Armada Truk** for Indonesian freight corridors.

Tracks trucks on Java and Sumatra corridors: live position, trip progress, ETA and delay against
the timetable, fuel use, driver hours (UU 22/2009) and overloading checks against the permitted
axle load and gross weight (the *ODOL*, over-dimension over-load, problem).

> Week 8 of Nusantara Intel: one new open-source
> information system for Indonesia every week, built in public one step per day.

**Live demo:** https://m4m4d1.github.io/truck-fleet-tracker/ (simulated data)

## Features

- **4 real corridors** drawn as polylines of real towns: Jakarta–Surabaya (Trans-Java toll road),
  Jakarta–Bandung (Jakarta–Cikampek and Cipularang), Bakauheni–Palembang (Trans-Sumatra toll road)
  and Medan–Pekanbaru (Jalan Lintas Timur), with their rest stops.
- **20 trucks** of a fictional company (*PT Lintas Nusa Logistik*): light CDD trucks, tronton rigid
  trucks and tractor-trailers, with one or two drivers each.
- **Trip analytics**: progress, distance left, ETA, delay against the timetable, fuel used and
  litres per 100 km, average speed, stops and driving time per driver.
- **Alerts** for overloaded trucks, trips running late, driving too long without a break, and
  unexpected stops away from a rest stop.
- **Bilingual dashboard** (English / Bahasa Indonesia): fleet table, trip detail with a 24-hour
  speed chart, corridor map with live truck positions, and alerts.
- **REST API** with interactive docs at `/docs`, including endpoints for GPS trackers and for
  registering trips.
- **Simulator** that produces realistic trips (rush-hour congestion, traffic jams, climbs, rest
  breaks and co-driver swaps, breakdowns, overloading) so the system runs out of the box.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://localhost:8000 for the dashboard and http://localhost:8000/docs for the API.
On first start the database is filled with 72 hours of simulated trips (a ping every 10 minutes
per truck), and a new ping per truck is added every minute.

With Docker:

```bash
docker build -t truck-fleet-tracker .
docker run -p 8000:8000 -v tf-data:/data truck-fleet-tracker
```

## Configuration

| Variable | Default | Meaning |
|----------|---------|---------|
| `TF_DB` | `data/fleet.db` | SQLite database file |
| `TF_SIMULATE` | `1` | `0` turns the simulator off (use with real trackers) |
| `TF_SIM_INTERVAL` | `60` | Seconds between simulated pings |
| `TF_API_KEY` | not set | If set, `POST /api/pings` and `POST /api/trips` need the header `X-API-Key` |
| `TF_LATE_MINUTES` | `60` | Delay against the timetable that counts as late |
| `TF_MAX_DRIVE_MINUTES` | `240` | Continuous driving limit per driver |
| `TF_MIN_REST_MINUTES` | `30` | Break that resets continuous driving |
| `TF_MAX_DAILY_DRIVE_MINUTES` | `480` | Driving limit per driver per calendar day (WIB) |
| `TF_STOP_MINUTES` | `30` | Stop away from a rest stop that raises an alert |
| `TF_OVERLOAD_TOLERANCE_PCT` | `5` | Tolerance over JBI and MST before a truck counts as overloaded |
| `TF_MST_TONNES` | by road class | Heaviest permitted axle load for every corridor |

## API

| Method | Path | Returns |
|--------|------|---------|
| GET | `/api/trucks` | All trucks with their latest ping, state and current (or next) trip |
| GET | `/api/trucks/{id}` | One truck with its recent trips |
| GET | `/api/trucks/{id}/pings?hours=24` | GPS history for one truck |
| GET | `/api/trips?hours=72&status=en_route` | Trips with progress, ETA, delay, fuel, driver hours and load check |
| GET | `/api/trips/{id}` | One trip with its stops and alerts |
| GET | `/api/summary` | Trucks on the road, on-time share, late and overloaded trips, fuel, alert count |
| GET | `/api/alerts?hours=24&kind=late` | Alerts, newest first |
| GET | `/api/corridors` | Corridor polylines, rest stops and axle-load limits, for maps |
| GET | `/api/meta` | Thresholds, truck types, states and alert kinds |
| POST | `/api/trips` | Register a planned trip (dispatch system or weighbridge ticket) |
| POST | `/api/pings` | Store a position report from a GPS tracker; returns the trip's state and alerts |

Register a trip and send a ping from a tracker:

```bash
curl -X POST http://localhost:8000/api/trips \
  -H "Content-Type: application/json" \
  -d '{"id": "JB-0001", "truck_id": "T13", "corridor_id": "jkt-bdg", "direction": "forward",
       "cargo": "Textile rolls", "payload_t": 12.0, "departure_planned": "2026-11-01T01:00:00Z"}'

curl -X POST http://localhost:8000/api/pings \
  -H "Content-Type: application/json" \
  -d '{"truck_id": "T13", "trip_id": "JB-0001", "lat": -6.42, "lon": 107.455, "speed_kmh": 62,
       "fuel_l": 21.5, "driver_id": "D13a"}'
```

A tracker without an odometer can leave out `trip_km`: the position is placed on the corridor.

## How trips are checked

| Check | Rule | Source |
|-------|------|--------|
| Late | ETA (or arrival) more than 60 min after the timetable | configurable |
| Continuous driving | more than 4 h without at least 30 min off the wheel | UU 22/2009 Art. 90 |
| Daily driving | more than 8 h per driver in one calendar day (WIB) | UU 22/2009 Art. 90 |
| Heaviest axle load (MST) | 10 t on Class I roads, 8 t on Class II/III | UU 22/2009 Art. 19 |
| Gross weight | above the permitted weight (JBI) of the truck type + 5 % | assumption |
| Unexpected stop | stopped 30 min or more, more than 3 km from a rest stop and away from both ends | configurable |

- **ETA**: distance left divided by a blend of the truck's moving speed over the last 3 hours and
  its timetable speed, plus 40 minutes of rest for every 4 hours of driving still ahead.
- **Timetable**: corridor distance divided by a planned share of the truck's cruising speed
  (62-83 % depending on the corridor's traffic), plus 40 minutes of rest per 4 hours.
- **Driver hours**: a co-driver taking the wheel counts as a break for the other driver.
- **Axle loads**: gross weight (tare + payload from the weighbridge ticket) is split over the axle
  groups with typical shares for each truck type (front 24 % and rear tandem 76 % on a 1.22
  tronton, for example).

| Truck type | Axles | Tare | JBI (assumed) |
|------------|-------|------|---------------|
| Light truck (CDD) | 1.2 | 3.4 t | 8.25 t |
| Tronton rigid truck | 1.22 | 8.5 t | 24 t |
| Tractor-trailer | 1.22-222 | 15 t | 40 t |

## Tests

```bash
pytest -q
```

## Notes

The fleet, plates, drivers and all numbers are simulated; the corridors and towns are real but
the waypoints are approximate. The JBI values and the 5 % tolerance are assumptions, and the
road classes of the corridors (all treated as Class I) should be checked against the current
road class decisions. Check UU 22/2009 and its implementing regulations before using these
limits for enforcement or other official purposes.

## Built this week

- [x] Mon: scaffold, corridors and data model
- [x] Tue: truck simulator and storage
- [x] Wed: REST API, trip analytics and alerts
- [x] Thu: dashboard
- [x] Fri: map and alerts panel
- [x] Sat: Docker, tests and documentation
- [x] Sun: live demo and v1.0 release

## License

MIT
