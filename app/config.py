"""Corridors, trucks, drivers and the thresholds used for alerts.

The fleet belongs to a FICTIONAL logistics company, "PT Lintas Nusa Logistik". Plates,
drivers and every number the simulator produces are made up. The corridors are real
roads; their waypoints are approximate (a handful of towns per corridor, not a
surveyed polyline).

Legal references for the thresholds (check the current text before official use):
  * Driving hours: UU No. 22/2009 (Lalu Lintas dan Angkutan Jalan) Article 90: at most
    8 hours of driving per day, and a break of at least 30 minutes after 4 hours of
    continuous driving.
  * Axle load: UU No. 22/2009 Article 19 road classes. Class I roads allow a heaviest
    axle load (muatan sumbu terberat, MST) of 10 tonnes, Class II and III roads 8 tonnes.
  * Gross weight: the permitted gross weight (jumlah berat yang diizinkan, JBI) is set per
    vehicle by its type approval and KIR test; the values below are typical figures for each
    truck type, used as an ASSUMPTION.
  * Weighing tolerance: a 5 % tolerance before a truck counts as overloaded is an ASSUMPTION
    based on common weighbridge (UPPKB) practice; set TF_OVERLOAD_TOLERANCE_PCT to change it.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("TF_DB", ROOT / "data" / "fleet.db"))

COMPANY = "PT Lintas Nusa Logistik (fictional)"


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


# ---- thresholds ----------------------------------------------------------
LATE_MINUTES = _env_float("TF_LATE_MINUTES", 60)                  # alert when ETA is this late
MAX_CONTINUOUS_DRIVE_MIN = _env_float("TF_MAX_DRIVE_MINUTES", 240)  # UU 22/2009 Art. 90: 4 h
MIN_REST_MIN = _env_float("TF_MIN_REST_MINUTES", 30)              # UU 22/2009 Art. 90: 30 min
MAX_DAILY_DRIVE_MIN = _env_float("TF_MAX_DAILY_DRIVE_MINUTES", 480)  # UU 22/2009 Art. 90: 8 h
STOP_MINUTES = _env_float("TF_STOP_MINUTES", 30)                  # unexpected stop (assumption)
REST_RADIUS_KM = 3.0                                               # a stop this close to a rest stop is a rest
OVERLOAD_TOLERANCE_PCT = _env_float("TF_OVERLOAD_TOLERANCE_PCT", 5)  # assumption, see above
MOVING_KMH = 3.0                                                   # slower than this counts as stopped

# Heaviest permitted axle load per road class (UU 22/2009 Art. 19), tonnes.
# TF_MST_TONNES overrides it for every corridor.
MST_BY_CLASS = {"I": 10.0, "II": 8.0, "III": 8.0}
MST_OVERRIDE = os.environ.get("TF_MST_TONNES")

# ---- corridors -----------------------------------------------------------
# Each corridor is a polyline of real towns. `km` is the road distance used for
# progress and ETA (the straight lines between waypoints are scaled up to it).
# A waypoint with rest=True has a rest area or a truck stop nearby. `seg` describes
# the stretch from this waypoint to the next one:
#   urban  congested around cities at peak hours (06-09 and 16-20 WIB)
#   grade  long climbs where loaded trucks slow down
#   rough  narrow or damaged national road
CORRIDORS = [
    {"id": "jkt-sby", "plan_factor": 0.80, "name": "Jakarta–Surabaya", "road": "toll", "road_class": "I",
     "label": {"en": "Trans-Java toll road", "id": "Jalan tol Trans-Jawa"}, "km": 780,
     "color": "#c2620c", "waypoints": [
         {"name": "Jakarta (Cakung)", "lat": -6.185, "lon": 106.945, "seg": "urban"},
         {"name": "Cikarang", "lat": -6.305, "lon": 107.150, "rest": True, "seg": "urban"},
         {"name": "Cikampek", "lat": -6.420, "lon": 107.455, "rest": True},
         {"name": "Subang (Cipali)", "lat": -6.470, "lon": 107.850, "rest": True},
         {"name": "Palimanan (Cirebon)", "lat": -6.705, "lon": 108.440, "rest": True},
         {"name": "Brebes", "lat": -6.880, "lon": 109.050, "rest": True},
         {"name": "Pemalang", "lat": -6.900, "lon": 109.390, "rest": True},
         {"name": "Batang", "lat": -6.950, "lon": 109.760, "rest": True},
         {"name": "Semarang", "lat": -7.010, "lon": 110.330, "rest": True, "seg": "grade"},
         {"name": "Salatiga", "lat": -7.330, "lon": 110.500, "seg": "grade"},
         {"name": "Boyolali", "lat": -7.510, "lon": 110.620, "rest": True},
         {"name": "Solo (Kartasura)", "lat": -7.540, "lon": 110.760},
         {"name": "Sragen", "lat": -7.420, "lon": 111.010, "rest": True},
         {"name": "Ngawi", "lat": -7.420, "lon": 111.440, "rest": True},
         {"name": "Caruban (Madiun)", "lat": -7.550, "lon": 111.650},
         {"name": "Nganjuk", "lat": -7.600, "lon": 111.900, "rest": True},
         {"name": "Jombang", "lat": -7.540, "lon": 112.230, "rest": True},
         {"name": "Mojokerto", "lat": -7.470, "lon": 112.430, "seg": "urban"},
         {"name": "Surabaya (Waru)", "lat": -7.350, "lon": 112.730},
     ]},
    {"id": "jkt-bdg", "plan_factor": 0.62, "name": "Jakarta–Bandung", "road": "toll", "road_class": "I",
     "label": {"en": "Jakarta–Cikampek and Cipularang toll roads", "id": "Tol Jakarta–Cikampek dan Cipularang"},
     "km": 150, "color": "#7a4dd8", "waypoints": [
         {"name": "Jakarta (Cawang)", "lat": -6.245, "lon": 106.870, "seg": "urban"},
         {"name": "Bekasi", "lat": -6.255, "lon": 107.000, "seg": "urban"},
         {"name": "Cikarang", "lat": -6.305, "lon": 107.150, "rest": True, "seg": "urban"},
         {"name": "Karawang", "lat": -6.335, "lon": 107.300},
         {"name": "Cikampek", "lat": -6.420, "lon": 107.455, "rest": True},
         {"name": "Sadang (Purwakarta)", "lat": -6.530, "lon": 107.470, "seg": "grade"},
         {"name": "Jatiluhur", "lat": -6.610, "lon": 107.420, "rest": True, "seg": "grade"},
         {"name": "Cikalong Wetan", "lat": -6.730, "lon": 107.450, "rest": True, "seg": "grade"},
         {"name": "Padalarang", "lat": -6.840, "lon": 107.480, "seg": "urban"},
         {"name": "Bandung (Pasteur)", "lat": -6.890, "lon": 107.590, "seg": "urban"},
         {"name": "Bandung (Buah Batu)", "lat": -6.950, "lon": 107.640},
     ]},
    {"id": "bkh-plg", "plan_factor": 0.80, "name": "Bakauheni–Palembang", "road": "toll", "road_class": "I",
     "label": {"en": "Trans-Sumatra toll road", "id": "Jalan Tol Trans-Sumatra"}, "km": 355,
     "color": "#0e8f6e", "waypoints": [
         {"name": "Bakauheni", "lat": -5.870, "lon": 105.750, "rest": True},
         {"name": "Kalianda", "lat": -5.720, "lon": 105.620},
         {"name": "Natar (Bandar Lampung)", "lat": -5.320, "lon": 105.200, "rest": True},
         {"name": "Terbanggi Besar", "lat": -4.880, "lon": 105.220, "rest": True},
         {"name": "Menggala", "lat": -4.480, "lon": 105.230},
         {"name": "Pematang Panggang", "lat": -4.080, "lon": 105.060, "rest": True},
         {"name": "Kayu Agung", "lat": -3.400, "lon": 104.830, "rest": True, "seg": "urban"},
         {"name": "Palembang (Jakabaring)", "lat": -3.030, "lon": 104.790},
     ]},
    {"id": "mdn-pku", "plan_factor": 0.83, "name": "Medan–Pekanbaru", "road": "national", "road_class": "I",
     "label": {"en": "East Sumatra highway (Jalan Lintas Timur)", "id": "Jalan Lintas Timur Sumatra"},
     "km": 640, "color": "#1f6fb2", "waypoints": [
         {"name": "Medan (Amplas)", "lat": 3.540, "lon": 98.720, "seg": "urban"},
         {"name": "Lubuk Pakam", "lat": 3.550, "lon": 98.870},
         {"name": "Tebing Tinggi", "lat": 3.330, "lon": 99.160, "rest": True},
         {"name": "Indrapura", "lat": 3.180, "lon": 99.430},
         {"name": "Kisaran", "lat": 2.980, "lon": 99.620, "rest": True},
         {"name": "Aek Kanopan", "lat": 2.570, "lon": 99.640, "rest": True, "seg": "rough"},
         {"name": "Rantau Prapat", "lat": 2.100, "lon": 99.830, "rest": True},
         {"name": "Kota Pinang", "lat": 1.900, "lon": 100.080, "rest": True, "seg": "rough"},
         {"name": "Bagan Batu", "lat": 1.640, "lon": 100.700, "rest": True},
         {"name": "Duri", "lat": 1.290, "lon": 101.230, "rest": True},
         {"name": "Kandis", "lat": 0.840, "lon": 101.250, "rest": True},
         {"name": "Minas", "lat": 0.750, "lon": 101.450, "seg": "urban"},
         {"name": "Pekanbaru", "lat": 0.510, "lon": 101.450},
     ]},
]
CORRIDOR_BY_ID = {c["id"]: c for c in CORRIDORS}

# The timetable assumes each truck averages `plan_factor` of its cruising speed on the
# corridor (city traffic, toll gates, climbs) and adds PLAN_REST_MIN of rest for every
# 4 hours of driving.
PLAN_REST_MIN = 40


def mst_tonnes(corridor_id: str) -> float:
    """Heaviest permitted axle load on a corridor, tonnes."""
    if MST_OVERRIDE:
        return float(MST_OVERRIDE)
    return MST_BY_CLASS[CORRIDOR_BY_ID[corridor_id]["road_class"]]


# ---- trucks --------------------------------------------------------------
# axle_groups: (name, number of axles, share of gross weight carried by the group).
# JBI and tare weights are typical values for the type (assumptions, see above).
# fuel: litres per 100 km empty, plus litres per 100 km for each tonne of payload.
TRUCK_TYPES = {
    "cdd": {"en": "Light truck (CDD, 1.2)", "id": "Truk engkel (CDD, 1.2)", "tare_t": 3.4,
            "rated_payload_t": 4.85, "jbi_t": 8.25, "cruise": {"toll": 78, "national": 58},
            "fuel": (14.0, 0.9),
            "axle_groups": [("front", 1, 0.33), ("rear", 1, 0.67)]},
    "tronton": {"en": "Rigid truck (tronton, 1.22)", "id": "Truk tronton (1.22)", "tare_t": 8.5,
                "rated_payload_t": 15.5, "jbi_t": 24.0, "cruise": {"toll": 68, "national": 50},
                "fuel": (22.0, 0.55),
                "axle_groups": [("front", 1, 0.24), ("rear tandem", 2, 0.76)]},
    "trailer": {"en": "Tractor-trailer (1.22-222)", "id": "Truk gandeng/trailer (1.22-222)", "tare_t": 15.0,
                "rated_payload_t": 25.0, "jbi_t": 40.0, "cruise": {"toll": 62, "national": 46},
                "fuel": (28.0, 0.45),
                "axle_groups": [("front", 1, 0.14), ("drive tandem", 2, 0.43), ("trailer tridem", 3, 0.43)]},
}

# odol_risk marks trucks whose loads are often over the limit (for the simulator).
TRUCKS = [
    {"id": "T01", "plate": "B 9041 TLN", "type": "tronton", "corridor": "jkt-sby", "cargo": "Packaged food"},
    {"id": "T02", "plate": "B 9127 TLN", "type": "trailer", "corridor": "jkt-sby", "cargo": "Steel coil"},
    {"id": "T03", "plate": "B 9203 TLN", "type": "tronton", "corridor": "jkt-sby", "cargo": "Bottled drinks"},
    {"id": "T04", "plate": "B 9318 TLN", "type": "tronton", "corridor": "jkt-sby", "cargo": "Cement bags", "odol_risk": True},
    {"id": "T05", "plate": "B 9452 TLN", "type": "trailer", "corridor": "jkt-sby", "cargo": "Paper rolls"},
    {"id": "T06", "plate": "B 9566 TLN", "type": "tronton", "corridor": "jkt-sby", "cargo": "Household goods"},
    {"id": "T07", "plate": "B 9612 TLN", "type": "trailer", "corridor": "jkt-sby", "cargo": "Auto parts"},
    {"id": "T08", "plate": "B 9785 TLN", "type": "tronton", "corridor": "jkt-sby", "cargo": "Textiles"},
    {"id": "T09", "plate": "B 9822 TLN", "type": "cdd", "corridor": "jkt-bdg", "cargo": "Retail goods"},
    {"id": "T10", "plate": "B 9867 TLN", "type": "cdd", "corridor": "jkt-bdg", "cargo": "Garments"},
    {"id": "T11", "plate": "D 9104 TLN", "type": "cdd", "corridor": "jkt-bdg", "cargo": "Packaged food"},
    {"id": "T12", "plate": "D 9236 TLN", "type": "tronton", "corridor": "jkt-bdg", "cargo": "Building materials", "odol_risk": True},
    {"id": "T13", "plate": "D 9351 TLN", "type": "tronton", "corridor": "jkt-bdg", "cargo": "Textile rolls"},
    {"id": "T14", "plate": "BE 9077 TL", "type": "tronton", "corridor": "bkh-plg", "cargo": "Fertiliser"},
    {"id": "T15", "plate": "BE 9182 TL", "type": "tronton", "corridor": "bkh-plg", "cargo": "Cement bags", "odol_risk": True},
    {"id": "T16", "plate": "BE 9240 TL", "type": "trailer", "corridor": "bkh-plg", "cargo": "Consumer goods"},
    {"id": "T17", "plate": "BG 9315 TL", "type": "trailer", "corridor": "bkh-plg", "cargo": "Rubber bales"},
    {"id": "T18", "plate": "BK 9088 TL", "type": "tronton", "corridor": "mdn-pku", "cargo": "Fertiliser"},
    {"id": "T19", "plate": "BK 9164 TL", "type": "tronton", "corridor": "mdn-pku", "cargo": "Palm kernel", "odol_risk": True},
    {"id": "T20", "plate": "BM 9279 TL", "type": "trailer", "corridor": "mdn-pku", "cargo": "Building materials"},
]
TRUCK_BY_ID = {t["id"]: t for t in TRUCKS}
TRUCK_IDS = set(TRUCK_BY_ID)

# Two drivers per truck on the long corridors (they take turns at rest stops),
# one on the short ones. Names are fictional.
_FIRST = ["Agus", "Bambang", "Dedi", "Eko", "Hendra", "Imam", "Joko", "Kurniawan", "Lukman", "Made",
          "Nanang", "Rahmat", "Slamet", "Sutrisno", "Teguh", "Udin", "Wahyu", "Yusuf", "Zainal", "Asep",
          "Bayu", "Cahyo", "Darmin", "Fajar", "Gunawan", "Heru", "Iwan", "Juned"]
_LAST = "SPRHWNTKMAD"
DRIVERS = {}
for _i, _t in enumerate(TRUCKS):
    _crew = 2 if _t["corridor"] in ("jkt-sby", "mdn-pku") else 1
    _t["drivers"] = []
    for _j in range(_crew):
        _did = f"D{_i + 1:02d}{'ab'[_j]}"
        _n = (_i * 2 + _j) % len(_FIRST)
        DRIVERS[_did] = {"id": _did, "name": f"{_FIRST[_n]} {_LAST[(_i + _j) % len(_LAST)]}.", "truck_id": _t["id"]}
        _t["drivers"].append(_did)

# How the schedule cycles: each truck runs its corridor back and forth, one trip per
# `period_h` hours (driving plus loading and unloading at each end).
PERIOD_H = {"jkt-sby": 32, "jkt-bdg": 12, "bkh-plg": 18, "mdn-pku": 32}

TRUCK_STATES = {
    "driving": {"en": "Driving", "id": "Berjalan", "color": "#1f9d6b"},
    "resting": {"en": "Resting", "id": "Istirahat", "color": "#2f7de1"},
    "stopped": {"en": "Stopped", "id": "Berhenti", "color": "#c8102e"},
    "depot": {"en": "At depot", "id": "Di depo", "color": "#7b8794"},
}
