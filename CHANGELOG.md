# Changelog

## 1.0.0

First release.

- Live demo on GitHub Pages, built from a static snapshot of the API (`python -m app.export_demo`).
- Dockerfile, tests for the trip and GPS ingest endpoints and API key, and full documentation.
- Corridor map with live truck positions and rest stops, and a 24-hour alerts panel linked to the truck detail.
- Bilingual (EN/ID) dashboard: fleet summary, truck table with corridor filter, trip detail with 24-hour speed chart.
- REST API: trucks, trips, GPS history, summary, alerts and ingest endpoints for trips and GPS pings (`/docs` for details).
- Trip analytics: progress, ETA, delay, fuel, driver hours (UU 22/2009) and axle-load (ODOL) checks with alerts.
- Trip simulator (congestion, climbs, rest breaks and co-driver swaps, breakdowns, overloading) and SQLite storage
  (`python -m app.simulator --hours 72`).
- Project scaffold, 4 freight corridors (Trans-Java, Jakarta–Bandung, Trans-Sumatra, Lintas Timur), 20 trucks and the telemetry and trip data model.
