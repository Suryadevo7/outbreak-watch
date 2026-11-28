"""Shared configuration for the synthetic outbreak-watch world.

Everything here describes *synthetic* hospitals, regions and outbreaks.
"""
from datetime import date
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("OUTBREAK_DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.environ.get("OUTBREAK_DB", DATA_DIR / "outbreak.duckdb"))

DEFAULT_SEED = 42

# One year of visits. Starts in December so that the January outbreak has a
# full 28-day history for its baseline.
START_DATE = date(2024, 12, 1)
END_DATE = date(2025, 11, 30)

CATEGORIES = ["respiratory", "gastrointestinal", "fever", "injury", "other"]

REGIONS = {
    "region_1": ["100", "101"],
    "region_2": ["112"],
    "region_3": ["117", "118"],
    "region_4": ["104"],
    "region_5": ["106"],
}

# fmt: how the hospital reports its feed
#   a = CSV (,)  ISO dates, lowercase categories, hospital id "H01"
#   b = CSV (|)  MM/DD/YYYY, upper-case codes (RESP/GI/...), "HOSP-05", ZIP+4
#   c = JSON lines, different keys, DD-Mon-YYYY, ages like "34 yrs",
#       free-text complaints, full facility name
HOSPITALS = [
    {"hospital_id": "H01", "name": "Northgate General Hospital", "region": "region_1", "fmt": "a", "base": 85},
    {"hospital_id": "H02", "name": "Riverside Medical Center",   "region": "region_1", "fmt": "b", "base": 70},
    {"hospital_id": "H03", "name": "Lakeside Community Hospital","region": "region_2", "fmt": "a", "base": 75},
    {"hospital_id": "H04", "name": "Harbor View Hospital",       "region": "region_2", "fmt": "c", "base": 65},
    {"hospital_id": "H05", "name": "Pinecrest Regional",         "region": "region_3", "fmt": "b", "base": 90},
    {"hospital_id": "H06", "name": "Summit Health",              "region": "region_4", "fmt": "a", "base": 80},
    {"hospital_id": "H07", "name": "Valley Memorial Hospital",   "region": "region_4", "fmt": "c", "base": 60},
    {"hospital_id": "H08", "name": "Eastfield Hospital",         "region": "region_5", "fmt": "b", "base": 95},
]

# Injected outbreaks (the ground truth). Extra cases follow a triangular
# curve: rising from start to peak_day, then falling until the end.
OUTBREAKS = [
    {"outbreak_id": "OB1", "region": "region_4", "category": "respiratory",
     "start": date(2025, 1, 14), "duration_days": 16, "peak_day": 6, "peak_extra": 60},
    {"outbreak_id": "OB2", "region": "region_2", "category": "gastrointestinal",
     "start": date(2025, 6, 9), "duration_days": 12, "peak_day": 5, "peak_extra": 30},
    {"outbreak_id": "OB3", "region": "region_5", "category": "fever",
     "start": date(2025, 9, 8), "duration_days": 14, "peak_day": 6, "peak_extra": 22},
]
