"""Seeded, deterministic generator of SYNTHETIC emergency-room visits.

Writes hospital feeds into ``<data>/landing/<hospital>/<ingest_date>.<ext>``
in three different reporting formats, plus ``ground_truth.csv`` (injected
outbreaks) and ``generation_manifest.json`` (what bad data was injected).

No real patient data is used anywhere.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import (CATEGORIES, DATA_DIR, DEFAULT_SEED, END_DATE, HOSPITALS,
                        OUTBREAKS, REGIONS, START_DATE)

# share of daily visits per category, and amplitude of winter seasonality
CATEGORY_SHARE = {"respiratory": 0.22, "gastrointestinal": 0.12, "fever": 0.10,
                  "injury": 0.20, "other": 0.30}
WINTER_AMPLITUDE = {"respiratory": 0.60, "gastrointestinal": 0.15, "fever": 0.20,
                    "injury": -0.10, "other": 0.0}
# Monday..Sunday
DOW_GENERAL = np.array([1.12, 1.03, 1.00, 0.98, 0.97, 0.92, 0.95])
DOW_INJURY = np.array([0.95, 0.92, 0.92, 0.95, 1.05, 1.30, 1.25])

# bad-data rates (fraction of visits)
RATES = {
    "late_arrival": 0.05,
    "missing_date": 0.010,
    "bad_date": 0.002,
    "invalid_age": 0.003,
    "unknown_complaint": 0.003,
    "missing_patient_id": 0.002,
    "exact_duplicate": 0.015,
    "resubmission": 0.010,
}

FMT_B_CODES = {"respiratory": "RESP", "gastrointestinal": "GI", "fever": "FEV",
               "injury": "INJ", "other": "OTH"}
FMT_C_TEXT = {"respiratory": "Respiratory illness", "gastrointestinal": "Gastro / vomiting",
              "fever": "Febrile", "injury": "Trauma", "other": "Other"}


def outbreak_extra(ob: dict, days: pd.DatetimeIndex) -> np.ndarray:
    """Expected extra cases per day for one outbreak (triangular curve)."""
    t = (days - pd.Timestamp(ob["start"])).days.to_numpy()
    peak, dur, h = ob["peak_day"], ob["duration_days"], ob["peak_extra"]
    rise = h * (t + 1) / (peak + 1)
    fall = h * (dur - t) / (dur - peak)
    extra = np.where(t <= peak, rise, fall)
    return np.where((t >= 0) & (t < dur), np.clip(extra, 0, None), 0.0)


def simulate_visits(rng: np.random.Generator) -> pd.DataFrame:
    """Return one clean row per true visit (before any data corruption)."""
    days = pd.date_range(START_DATE, END_DATE, freq="D")
    doy = days.day_of_year.to_numpy()
    dow = days.day_of_week.to_numpy()
    winter = np.cos(2 * np.pi * (doy - 15) / 365.25)  # peaks mid January

    region_base = {r: sum(h["base"] for h in HOSPITALS if h["region"] == r) for r in REGIONS}
    frames = []
    for h_idx, hosp in enumerate(HOSPITALS):
        # hospital-day noise (overdispersion: busy days, staffing, weather)
        day_noise = rng.gamma(shape=60.0, scale=1 / 60.0, size=len(days))
        # patient pool for this hospital
        pool = int(hosp["base"] * 150)
        own_zips = REGIONS[hosp["region"]]
        other_zips = [z for r, zs in REGIONS.items() if r != hosp["region"] for z in zs]
        from_own = rng.random(pool) < 0.95
        zip3 = np.where(from_own, rng.choice(own_zips, pool), rng.choice(other_zips, pool))
        zip5 = np.array([z3 + f"{s:02d}" for z3, s in zip(zip3, rng.integers(0, 100, pool))])
        age_band = rng.choice(5, size=pool, p=[0.10, 0.12, 0.38, 0.24, 0.16])
        lo = np.array([0, 5, 18, 45, 65])[age_band]
        hi = np.array([4, 17, 44, 64, 99])[age_band]
        ages = rng.integers(lo, hi + 1)

        for cat in CATEGORIES:
            dow_f = DOW_INJURY[dow] if cat == "injury" else DOW_GENERAL[dow]
            lam = (hosp["base"] * CATEGORY_SHARE[cat]
                   * (1 + WINTER_AMPLITUDE[cat] * winter) * dow_f * day_noise)
            for ob in OUTBREAKS:
                if ob["region"] == hosp["region"] and ob["category"] == cat:
                    lam = lam + outbreak_extra(ob, days) * hosp["base"] / region_base[hosp["region"]]
            counts = rng.poisson(lam)
            n = int(counts.sum())
            patient_idx = rng.integers(0, pool, n)
            frames.append(pd.DataFrame({
                "hospital_id": hosp["hospital_id"],
                "visit_date": np.repeat(days.to_numpy(), counts),
                "category": cat,
                "patient_idx": patient_idx,
                "zip5": zip5[patient_idx],
                "age": ages[patient_idx],
                "h_idx": h_idx,
            }))
    visits = pd.concat(frames, ignore_index=True)
    visits = visits.sort_values(["hospital_id", "visit_date", "category", "patient_idx"],
                                kind="stable").reset_index(drop=True)
    visits["seq"] = visits.groupby("hospital_id").cumcount() + 1
    visits["visit_id"] = visits["hospital_id"] + "-V" + visits["seq"].astype(str).str.zfill(7)
    hnum = visits["hospital_id"].str[1:]
    visits["patient_id"] = hnum + visits["patient_idx"].astype(str).str.zfill(6)
    return visits.drop(columns=["seq", "patient_idx"])


def format_rows(v: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Render each visit in its hospital's reporting format (all strings)."""
    fmt = v["hospital_id"].map({h["hospital_id"]: h["fmt"] for h in HOSPITALS})
    name = v["hospital_id"].map({h["hospital_id"]: h["name"] for h in HOSPITALS})
    d = pd.to_datetime(v["visit_date"])
    out = pd.DataFrame({"fmt": fmt, "hospital_id": v["hospital_id"],
                        "visit_id": v["visit_id"], "true_visit_date": d.dt.date})
    a, b, c = fmt == "a", fmt == "b", fmt == "c"

    out["patient_id"] = np.select([a, b, c], ["MRN" + v["patient_id"], v["patient_id"],
                                              "P-" + v["patient_id"]])
    out["hospital"] = np.select([a, b, c], [v["hospital_id"],
                                            "HOSP-" + v["hospital_id"].str[1:], name])
    plus4 = rng.integers(1000, 10000, len(v)).astype(str)
    use_plus4 = rng.random(len(v)) < 0.3
    out["zip"] = np.where(b & use_plus4, v["zip5"] + "-" + plus4, v["zip5"])
    out["age"] = np.where(c, v["age"].astype(str) + " yrs", v["age"].astype(str))
    out["visit_date"] = np.select(
        [a, b, c], [d.dt.strftime("%Y-%m-%d"), d.dt.strftime("%m/%d/%Y"), d.dt.strftime("%d-%b-%Y")])
    out["chief_complaint"] = np.select(
        [a, b, c], [v["category"], v["category"].map(FMT_B_CODES), v["category"].map(FMT_C_TEXT)])
    return out


def corrupt(rows: pd.DataFrame, rng: np.random.Generator) -> tuple[pd.DataFrame, dict]:
    """Inject late arrivals, missing/bad values and duplicates."""
    n = len(rows)
    manifest = {"true_visits": n}
    lag = np.ones(n, dtype=int)  # normal feed: next day
    late = rng.random(n) < RATES["late_arrival"]
    lag[late] = rng.integers(2, 11, late.sum())
    rows["ingest_date"] = pd.to_datetime(rows["true_visit_date"]) + pd.to_timedelta(lag, unit="D")
    manifest["late_arrival"] = int(late.sum())

    def pick(rate):
        return rng.random(n) < rate

    m = pick(RATES["missing_date"])
    rows.loc[m, "visit_date"] = ""
    manifest["missing_date"] = int(m.sum())

    m = pick(RATES["bad_date"]) & (rows["visit_date"] != "")
    bad = rows.loc[m, "fmt"].map({"a": "2025-02-30", "b": "13/45/2025", "c": "31-Foo-2025"})
    rows.loc[m, "visit_date"] = bad
    manifest["bad_date"] = int(m.sum())

    m = pick(RATES["invalid_age"])
    rows.loc[m, "age"] = rng.choice(["-4", "143", "", "unknown"], m.sum())
    manifest["invalid_age"] = int(m.sum())

    m = pick(RATES["unknown_complaint"])
    rows.loc[m, "chief_complaint"] = rng.choice(["", "N/A", "zz9"], m.sum())
    manifest["unknown_complaint"] = int(m.sum())

    m = pick(RATES["missing_patient_id"])
    rows.loc[m, "patient_id"] = ""
    manifest["missing_patient_id"] = int(m.sum())

    dup = rows[pick(RATES["exact_duplicate"])].copy()
    manifest["exact_duplicate"] = len(dup)
    resub = rows[pick(RATES["resubmission"])].copy()
    resub["ingest_date"] = resub["ingest_date"] + pd.to_timedelta(
        rng.integers(1, 6, len(resub)), unit="D")
    manifest["resubmission"] = len(resub)

    allrows = pd.concat([rows, dup, resub], ignore_index=True)
    allrows = allrows.sort_values(["ingest_date", "hospital_id", "visit_id"], kind="stable")
    manifest["rows_written"] = len(allrows)
    return allrows.reset_index(drop=True), manifest


def write_landing(rows: pd.DataFrame, landing: Path) -> int:
    files = 0
    for (hosp, ingest), grp in rows.groupby(["hospital_id", "ingest_date"], sort=True):
        fmt = grp["fmt"].iat[0]
        folder = landing / hosp
        folder.mkdir(parents=True, exist_ok=True)
        stamp = pd.Timestamp(ingest).strftime("%Y-%m-%d")
        cols = ["visit_id", "patient_id", "hospital", "zip", "age", "visit_date", "chief_complaint"]
        if fmt == "a":
            with open(folder / f"{stamp}.csv", "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(cols)
                w.writerows(grp[cols].itertuples(index=False))
        elif fmt == "b":
            with open(folder / f"{stamp}.psv", "w", newline="") as f:
                w = csv.writer(f, delimiter="|")
                w.writerow(["VISIT_ID", "PATIENT_ID", "HOSPITAL", "ZIP", "AGE", "VISIT_DATE", "CC_CODE"])
                w.writerows(grp[cols].itertuples(index=False))
        else:
            keys = ["VisitID", "PatientID", "Facility", "PostalCode", "PatientAge", "VisitDate", "Complaint"]
            with open(folder / f"{stamp}.jsonl", "w") as f:
                for rec in grp[cols].itertuples(index=False):
                    f.write(json.dumps(dict(zip(keys, rec))) + "\n")
        files += 1
    return files


def ground_truth() -> pd.DataFrame:
    days = pd.date_range(START_DATE, END_DATE, freq="D")
    recs = []
    for ob in OUTBREAKS:
        recs.append({
            "outbreak_id": ob["outbreak_id"], "region": ob["region"], "category": ob["category"],
            "start_date": ob["start"],
            "peak_date": ob["start"] + timedelta(days=ob["peak_day"]),
            "end_date": ob["start"] + timedelta(days=ob["duration_days"] - 1),
            "peak_extra_per_day": ob["peak_extra"],
            "expected_extra_cases": round(float(outbreak_extra(ob, days).sum()), 1),
        })
    return pd.DataFrame(recs)


def generate(out_dir: Path = DATA_DIR, seed: int = DEFAULT_SEED) -> dict:
    out_dir = Path(out_dir)
    rng = np.random.default_rng(seed)
    landing = out_dir / "landing"
    if landing.exists():
        shutil.rmtree(landing)
    visits = simulate_visits(rng)
    rows, manifest = corrupt(format_rows(visits, rng), rng)
    manifest["landing_files"] = write_landing(rows, landing)
    manifest["seed"] = seed
    ground_truth().to_csv(out_dir / "ground_truth.csv", index=False)
    (out_dir / "generation_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=DATA_DIR)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    m = generate(args.out, args.seed)
    print(json.dumps(m, indent=2))
    print((args.out / "ground_truth.csv").read_text())


if __name__ == "__main__":
    main()
