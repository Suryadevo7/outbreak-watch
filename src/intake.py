"""intake layer: land hospital feeds as raw Parquet, partitioned by ingest date.

Values are kept exactly as received (all strings). Only the column *names* of
the three hospital formats are mapped onto one shared raw schema so that the
files can be stacked. Lineage columns are added: source_file, source_format,
source_line, ingest_date and a stable intake_row_id.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path

import duckdb
import pandas as pd

from src.config import DATA_DIR

RAW_COLUMNS = ["visit_id", "patient_id", "hospital", "zip", "age", "visit_date", "chief_complaint"]
HEADER_MAP = {
    "a": dict(zip(RAW_COLUMNS, RAW_COLUMNS)),
    "b": dict(zip(["VISIT_ID", "PATIENT_ID", "HOSPITAL", "ZIP", "AGE", "VISIT_DATE", "CC_CODE"],
                  RAW_COLUMNS)),
    "c": dict(zip(["VisitID", "PatientID", "Facility", "PostalCode", "PatientAge", "VisitDate",
                   "Complaint"], RAW_COLUMNS)),
}
EXT_FORMAT = {".csv": "a", ".psv": "b", ".jsonl": "c"}


def read_feed(path: Path) -> list[dict]:
    fmt = EXT_FORMAT[path.suffix]
    mapping = HEADER_MAP[fmt]
    if fmt == "c":
        records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    else:
        with open(path, newline="") as f:
            records = list(csv.DictReader(f, delimiter="," if fmt == "a" else "|"))
    rel = f"{path.parent.name}/{path.name}"
    out = []
    for i, rec in enumerate(records, start=1):
        row = {mapping[k]: (None if v is None else str(v)) for k, v in rec.items()}
        row.update(source_file=rel, source_format=fmt, source_line=i, ingest_date=path.stem,
                   intake_row_id=hashlib.md5(f"{rel}:{i}".encode()).hexdigest())
        out.append(row)
    return out


def run_intake(data_dir: Path = DATA_DIR) -> dict:
    landing, target = data_dir / "landing", data_dir / "intake" / "er_visits"
    files = sorted(p for p in landing.glob("*/*") if p.suffix in EXT_FORMAT)
    if not files:
        raise SystemExit(f"no landing files under {landing}; run `make generate` first")
    rows = [r for p in files for r in read_feed(p)]
    df = pd.DataFrame(rows, columns=["intake_row_id", *RAW_COLUMNS, "source_format",
                                     "source_file", "source_line", "ingest_date"])
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    con = duckdb.connect()
    con.register("df", df)
    con.execute(f"COPY df TO '{target}' (FORMAT parquet, PARTITION_BY (ingest_date))")
    partitions = len(list(target.glob("ingest_date=*")))
    stats = {"files_read": len(files), "rows": len(df), "partitions": partitions}
    by_fmt = df.groupby("source_format").size().to_dict()
    stats["rows_by_format"] = {k: int(v) for k, v in by_fmt.items()}
    return stats


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=DATA_DIR)
    print(json.dumps(run_intake(p.parse_args().data), indent=2))


if __name__ == "__main__":
    main()
