# Truck Fleet Tracking System

**Sistem Pelacakan Armada Truk** for Indonesian freight corridors.

Tracks trucks on Java and Sumatra corridors: live position, trip progress, ETA and delay against
the timetable, fuel use, driver hours (UU 22/2009) and overloading checks against the permitted
axle load and gross weight (the *ODOL*, over-dimension over-load, problem).

> Week 8 of Nusantara Intel: one new open-source
> information system for Indonesia every week, built in public one step per day.

## Corridors

| Corridor | Road | Distance |
|----------|------|----------|
| Jakarta–Surabaya | Trans-Java toll road | ~780 km |
| Jakarta–Bandung | Jakarta–Cikampek and Cipularang toll roads | ~150 km |
| Bakauheni–Palembang | Trans-Sumatra toll road | ~355 km |
| Medan–Pekanbaru | East Sumatra highway (Jalan Lintas Timur) | ~640 km |

The fleet (20 trucks of a fictional company, *PT Lintas Nusa Logistik*) runs these corridors back
and forth: light CDD trucks, tronton rigid trucks and tractor-trailers.

## What is checked

| Check | Default | Source |
|-------|---------|--------|
| Late | ETA more than 60 min after the timetable | configurable |
| Continuous driving | more than 4 h without a 30 min break | UU 22/2009 Art. 90 |
| Daily driving | more than 8 h per driver | UU 22/2009 Art. 90 |
| Heaviest axle load (MST) | 10 t on Class I roads, 8 t on Class II/III | UU 22/2009 Art. 19 |
| Gross weight | above the permitted weight (JBI) of the truck type + 5 % | assumption, configurable |
| Unexpected stop | stopped 30 min or more away from a rest stop | configurable |

## Roadmap this week

- [x] Mon: scaffold, corridors and data model
- [x] Tue: truck simulator and storage
- [x] Wed: REST API, trip analytics and alerts
- [x] Thu: dashboard
- [ ] Fri: map and alerts panel
- [ ] Sat: Docker, tests and documentation
- [ ] Sun: live demo and v1.0 release

## License

MIT
