"""Spike detection on ward.baseline -> ward.alerts.

Rule: a day *exceeds* when
    visit_count > avg_28d + SIGMA * max(std_28d, MIN_STD)
using only the 28 days before it. An alert is raised on a day that exceeds
and whose previous CONSECUTIVE-1 days also exceeded (default: 2 days in a row).
Consecutive alert days for one region/category form one alert episode.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src.config import DB_PATH

SIGMA = 3.0
CONSECUTIVE = 2
MIN_STD = 1.0       # floor so near-constant series do not alert on +1 case
MIN_HISTORY = 28    # days of history required before a day can be judged


def detect(baseline: pd.DataFrame, sigma: float = SIGMA, consecutive: int = CONSECUTIVE,
           min_std: float = MIN_STD, min_history: int = MIN_HISTORY) -> pd.DataFrame:
    df = baseline.sort_values(["region", "category", "visit_date"]).reset_index(drop=True)
    df["threshold"] = df["avg_28d"] + sigma * np.maximum(df["std_28d"].fillna(0), min_std)
    df["exceeds"] = (df["history_days"] >= min_history) & (df["visit_count"] > df["threshold"])

    grp = df.groupby(["region", "category"], sort=False)["exceeds"]
    run = grp.transform(lambda s: s.groupby((~s).cumsum()).cumsum())  # length of current run
    df["is_alert"] = run >= consecutive

    alerts = df[df["is_alert"]].copy()
    if alerts.empty:
        return alerts.assign(alert_id=[], episode_id=[], z_score=[], exceed_streak=[])
    alerts["exceed_streak"] = run[alerts.index].astype(int)
    alerts["z_score"] = (alerts["visit_count"] - alerts["avg_28d"]) / np.maximum(
        alerts["std_28d"], min_std)
    # new episode whenever the gap to the previous alert in the series is > 1 day
    gap = alerts.groupby(["region", "category"])["visit_date"].diff().dt.days
    new_ep = gap.isna() | (gap > 1)
    ep_key = new_ep.cumsum()
    # number episodes in chronological order of their first alert day
    first_day = alerts.groupby(ep_key)["visit_date"].transform("min")
    order = first_day.rank(method="dense").astype(int)
    alerts["episode_id"] = "EP" + order.astype(str).str.zfill(3)
    alerts = alerts.sort_values(["visit_date", "region", "category"])
    alerts["alert_id"] = ("AL-" + alerts["region"].str[-1] + "-" + alerts["category"].str[:4]
                          + "-" + alerts["visit_date"].dt.strftime("%Y%m%d"))
    cols = ["alert_id", "episode_id", "visit_date", "region", "category", "visit_count",
            "avg_28d", "std_28d", "threshold", "z_score", "exceed_streak"]
    out = alerts[cols].rename(columns={"visit_date": "alert_date"})
    out["rule"] = f"count > mean28 + {sigma:g}*sd28 for {consecutive} consecutive days"
    return out.reset_index(drop=True)


def run_detection(db: Path = DB_PATH, **kwargs) -> pd.DataFrame:
    con = duckdb.connect(str(db))
    baseline = con.execute("select * from ward.baseline").df()
    baseline["visit_date"] = pd.to_datetime(baseline["visit_date"])
    alerts = detect(baseline, **kwargs)
    alerts["alert_date"] = pd.to_datetime(alerts["alert_date"]).dt.date
    con.register("alerts_df", alerts)
    con.execute("create or replace table ward.alerts as select * from alerts_df").fetchall()
    con.close()
    return alerts


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, default=DB_PATH)
    p.add_argument("--sigma", type=float, default=SIGMA)
    p.add_argument("--consecutive", type=int, default=CONSECUTIVE)
    a = p.parse_args()
    alerts = run_detection(a.db, sigma=a.sigma, consecutive=a.consecutive)
    print(f"wrote {len(alerts)} alert days in {alerts['episode_id'].nunique()} episodes to ward.alerts")
    with pd.option_context("display.width", 160, "display.max_rows", 100):
        print(alerts.drop(columns=["rule"]).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
