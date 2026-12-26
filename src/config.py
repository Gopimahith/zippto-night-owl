"""Paths and business definitions. Costs are NOT here: they are read from the cost sheet files."""

from pathlib import Path
import io
import urllib.request
import zipfile

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
OUTPUTS = ROOT / "outputs"
REPORTS = ROOT / "reports"
SQL = ROOT / "sql"

DATASET_URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip"
RAW_FILES = [
    "orders.csv",
    "customers.csv",
    "stores.csv",
    "riders.csv",
    "experiment_assignment.csv",
    "cost_sheet.json",
    "cost_rider_by_hour.csv",
]

DATA_START = pd.Timestamp("2026-08-03")  # Monday of week 1
LAUNCH = pd.Timestamp("2026-09-28")  # 00:00 IST, Monday of week 9
NIGHT_END_HOUR = 4  # night = 00:00 <= t < 04:00 IST
IST_OFFSET = pd.Timedelta(hours=5, minutes=30)
SEED = 42

CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}
CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
HOUR_BANDS = [
    "00-04 Night",
    "04-08 Early morning",
    "08-12 Morning",
    "12-16 Afternoon",
    "16-20 Evening",
    "20-24 Late evening",
]


def ensure_raw() -> Path:
    """Download the official dataset if the raw files are missing (reproducibility for judges)."""
    if all((RAW / f).exists() for f in RAW_FILES):
        return RAW
    RAW.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(DATASET_URL, timeout=120) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))
    for member in z.namelist():  # flatten; only known names, never arbitrary paths
        name = Path(member).name
        if name in RAW_FILES + ["questions.md"]:
            (RAW / name).write_bytes(z.read(member))
    missing = [f for f in RAW_FILES if not (RAW / f).exists()]
    if missing:
        raise FileNotFoundError(f"Dataset zip lacks {missing}")
    return RAW
