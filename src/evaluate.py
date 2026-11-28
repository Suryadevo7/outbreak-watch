"""Evaluate ward.alerts against the injected ground truth.

Matching: an alert episode is a TRUE POSITIVE when its first alert day falls
inside an outbreak window [start_date, end_date] for the same region and
category; any other episode is a FALSE ALARM.

Writes:
  ward.ground_truth         the injected outbreaks
  ward.detection_outbreaks  one row per outbreak (detected?, timing)
  ward.detection_report     one summary row: precision, recall, lead time,
                            false alarms per month

Timing definitions:
  days_to_detect  = first alert date - outbreak start date
  lead_time_days  = outbreak peak date - first alert date
                    (positive = warning before the peak; negative = after)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

from src.config import DATA_DIR, DB_PATH
from src.detect import MIN_HISTORY


def evaluate(alerts: pd.DataFrame, truth: pd.DataFrame, eval_days: int,
             eval_from, eval_to) -> tuple[pd.DataFrame, pd.DataFrame]:
    for c in ["start_date", "peak_date", "end_date"]:
        truth[c] = pd.to_datetime(truth[c])
    alerts = alerts.copy()
    alerts["alert_date"] = pd.to_datetime(alerts["alert_date"])
    episodes = (alerts.groupby(["episode_id", "region", "category"], as_index=False)
                .agg(first_alert=("alert_date", "min"), alert_days=("alert_date", "count")))

    def match(ep):
        hit = truth[(truth.region == ep.region) & (truth.category == ep.category)
                    & (truth.start_date <= ep.first_alert) & (ep.first_alert <= truth.end_date)]
        return hit.outbreak_id.iloc[0] if len(hit) else None

    episodes["outbreak_id"] = [match(ep) for ep in episodes.itertuples()]

    rows = []
    for ob in truth.itertuples():
        eps = episodes[episodes.outbreak_id == ob.outbreak_id]
        first = eps.first_alert.min() if len(eps) else pd.NaT
        rows.append({
            "outbreak_id": ob.outbreak_id, "region": ob.region, "category": ob.category,
            "start_date": ob.start_date.date(), "peak_date": ob.peak_date.date(),
            "end_date": ob.end_date.date(), "detected": bool(len(eps)),
            "first_alert_date": None if pd.isna(first) else first.date(),
            "days_to_detect": None if pd.isna(first) else int((first - ob.start_date).days),
            "lead_time_days": None if pd.isna(first) else int((ob.peak_date - first).days),
            "alert_days": int(eps.alert_days.sum()),
        })
    per_outbreak = pd.DataFrame(rows)

    tp = int(episodes.outbreak_id.notna().sum())
    fp = int(episodes.outbreak_id.isna().sum())
    n_eps = len(episodes)
    months = eval_days / 30.4375
    detected = per_outbreak[per_outbreak.detected]
    report = pd.DataFrame([{
        "evaluated_from": eval_from, "evaluated_to": eval_to,
        "months_evaluated": round(months, 2),
        "outbreaks": len(truth), "outbreaks_detected": int(per_outbreak.detected.sum()),
        "recall": round(per_outbreak.detected.mean(), 3),
        "alert_episodes": n_eps, "true_positive_episodes": tp, "false_alarm_episodes": fp,
        "precision": round(tp / n_eps, 3) if n_eps else None,
        "false_alarms_per_month": round(fp / months, 3),
        "mean_days_to_detect": round(detected.days_to_detect.mean(), 2) if len(detected) else None,
        "mean_lead_time_days": round(detected.lead_time_days.mean(), 2) if len(detected) else None,
    }])
    return per_outbreak, report


def run_evaluation(db: Path = DB_PATH, truth_csv: Path = DATA_DIR / "ground_truth.csv"):
    truth = pd.read_csv(truth_csv)
    con = duckdb.connect(str(db))
    alerts = con.execute("select * from ward.alerts").df()
    eval_from, eval_to, eval_days = con.execute(
        f"select min(visit_date), max(visit_date), count(distinct visit_date) "
        f"from ward.baseline where history_days >= {MIN_HISTORY}").fetchall()[0]
    per_outbreak, report = evaluate(alerts, truth.copy(), eval_days, eval_from, eval_to)
    truth_tbl = truth.copy()
    for c in ["start_date", "peak_date", "end_date"]:
        truth_tbl[c] = pd.to_datetime(truth_tbl[c]).dt.date
    for name, df in [("ground_truth", truth_tbl), ("detection_outbreaks", per_outbreak),
                     ("detection_report", report)]:
        con.register("tmp_df", df)
        con.execute(f"create or replace table ward.{name} as select * from tmp_df").fetchall()
        con.unregister("tmp_df")
    con.close()
    return per_outbreak, report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=DB_PATH)
    p.add_argument("--truth", type=Path, default=DATA_DIR / "ground_truth.csv")
    a = p.parse_args()
    per_outbreak, report = run_evaluation(a.db, a.truth)
    print("ward.detection_outbreaks")
    print(per_outbreak.to_string(index=False))
    print("\nward.detection_report")
    print(json.dumps(report.iloc[0].to_dict(), indent=2, default=str))


if __name__ == "__main__":
    main()
