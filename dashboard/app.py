"""outbreak-watch dashboard (Streamlit). All data shown is SYNTHETIC."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import altair as alt
import duckdb
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import DB_PATH  # noqa: E402

SERIES = "#257de0"     # categorical slot 1
THRESHOLD = "#666666"  # secondary text ink
CRITICAL = "#dc3c3d"   # status: critical (alerts)
SURFACE = "#ffffff"
WINDOW = "#e9e9e9"

st.set_page_config(page_title="outbreak-watch", layout="wide")


@st.cache_data
def load(db: str) -> dict[str, pd.DataFrame]:
    con = duckdb.connect(db, read_only=True)
    q = {
        # threshold only where the detector can judge a day (28 days of history)
        "baseline": "select b.*, case when b.history_days >= 28 then "
                    "b.avg_28d + 3 * greatest(coalesce(b.std_28d, 0), 1) end as threshold "
                    "from ward.baseline b",
        "alerts": "select * from ward.alerts order by alert_date",
        "truth": "select * from ward.ground_truth",
        "outbreaks": "select * from ward.detection_outbreaks",
        "report": "select * from ward.detection_report",
        "quarantine": "select reason, count(*) as rows from triage.quarantine group by 1 order by 2 desc",
        "volume": "select (select count(*) from intake.er_visits_raw) as intake_rows, "
                  "(select count(*) from triage.visits_clean) as clean_rows, "
                  "(select count(*) from triage.quarantine) as quarantined_rows",
    }
    out = {k: con.execute(v).df() for k, v in q.items()}
    for k in ["alerts", "truth", "outbreaks", "report"]:  # show dates without times
        for c in out[k].columns:
            if c.endswith("_date") or c.startswith("evaluated_"):
                out[k][c] = pd.to_datetime(out[k][c]).dt.date
    con.close()
    return out


db = os.environ.get("OUTBREAK_DB", str(DB_PATH))
if not Path(db).exists():
    st.error(f"Database not found at {db}. Run `make all` first.")
    st.stop()
d = load(db)

st.title("outbreak-watch")
st.caption("Early detection of unusual ER illness spikes · **all data is synthetic**")

rep = d["report"].iloc[0]
tiles = [
    ("Recall", f"{rep.recall:.0%}", f"{rep.outbreaks_detected} of {rep.outbreaks} outbreaks detected"),
    ("Precision", f"{rep.precision:.0%}",
     f"{rep.true_positive_episodes} of {rep.alert_episodes} alert episodes were real"),
    ("False alarms / month", f"{rep.false_alarms_per_month:.2f}",
     f"{rep.false_alarm_episodes} false alarm(s) in {rep.months_evaluated:.1f} months"),
    ("Mean days to detect", f"{rep.mean_days_to_detect:.1f}", "days after outbreak start"),
    ("Mean lead time", f"{rep.mean_lead_time_days:+.1f} d", "days before outbreak peak"),
]
for col, (label, value, note) in zip(st.columns(len(tiles)), tiles):
    col.metric(label, value)
    col.caption(note)

c1, c2, c3 = st.columns([2, 3, 1])
categories = sorted(d["baseline"].category.unique())
category = c1.selectbox("Complaint category", categories, index=categories.index("respiratory"))
lo, hi = d["baseline"].visit_date.min(), d["baseline"].visit_date.max()
date_range = c2.slider("Date range", min_value=lo.to_pydatetime(), max_value=hi.to_pydatetime(),
                       value=(lo.to_pydatetime(), hi.to_pydatetime()), format="YYYY-MM-DD")
show_truth = c3.toggle("Show injected outbreaks", value=True)

st.subheader(f"Daily {category} visits by region")
st.caption("Line: daily visits · dashed: alert threshold (28-day mean + 3 SD) · "
           "▲ red: alert (2 days in a row over threshold) · grey band: injected outbreak window")

base = d["baseline"]
start, end = pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1])
sel = base[(base.category == category) & base.visit_date.between(start, end)]
alerts = d["alerts"].assign(alert_date=lambda x: pd.to_datetime(x.alert_date))
alerts = alerts[(alerts.category == category) & alerts.alert_date.between(start, end)]
truth = d["truth"].assign(start_date=lambda x: pd.to_datetime(x.start_date),
                          end_date=lambda x: pd.to_datetime(x.end_date))
truth = truth[truth.category == category]


def region_chart(region: str) -> alt.LayerChart:
    s = sel[sel.region == region]
    x = alt.X("visit_date:T", title=None, axis=alt.Axis(format="%b", grid=False, tickCount="month"))
    y_max = max(float(s[["visit_count", "threshold"]].max().max()), 1.0) * 1.1
    y = alt.Y("visit_count:Q", title="visits / day", scale=alt.Scale(domain=[0, y_max]),
              axis=alt.Axis(gridColor="#eeeeee", tickCount=4))
    layers = []
    t = truth[truth.region == region]
    if show_truth and len(t):
        layers.append(alt.Chart(t).mark_rect(color=WINDOW).encode(
            x="start_date:T", x2="end_date:T",
            tooltip=[alt.Tooltip("outbreak_id:N", title="injected outbreak"),
                     alt.Tooltip("start_date:T", title="start"),
                     alt.Tooltip("end_date:T", title="end")]))
    layers.append(alt.Chart(s).mark_line(color=THRESHOLD, strokeWidth=1.5, strokeDash=[4, 3])
                  .encode(x=x, y="threshold:Q"))
    layers.append(alt.Chart(s).mark_line(color=SERIES, strokeWidth=2).encode(x=x, y=y))
    hover = alt.selection_point(fields=["visit_date"], nearest=True, on="pointerover",
                                empty=False, clear="pointerout")
    layers.append(alt.Chart(s).mark_rule(color="#999999").encode(
        x=x, opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip("visit_date:T", title="date"),
                 alt.Tooltip("visit_count:Q", title="visits"),
                 alt.Tooltip("avg_28d:Q", title="28-day mean", format=".1f"),
                 alt.Tooltip("avg_7d:Q", title="7-day mean", format=".1f"),
                 alt.Tooltip("threshold:Q", title="threshold", format=".1f")],
    ).add_params(hover))
    a = alerts[alerts.region == region]
    if len(a):
        layers.append(alt.Chart(a).mark_point(shape="triangle-up", filled=True, size=110,
                                              color=CRITICAL, stroke=SURFACE, strokeWidth=2,
                                              opacity=1)
                      .encode(x="alert_date:T", y="visit_count:Q",
                              tooltip=[alt.Tooltip("alert_id:N", title="alert"),
                                       alt.Tooltip("alert_date:T", title="date"),
                                       alt.Tooltip("visit_count:Q", title="visits"),
                                       alt.Tooltip("threshold:Q", format=".1f"),
                                       alt.Tooltip("z_score:Q", title="z", format=".2f")]))
    n = len(a)
    title = f"{region.replace('_', ' ').title()}  ·  {n} alert{'s' if n != 1 else ''}"
    return alt.layer(*layers).properties(height=200, title=alt.TitleParams(
        title, anchor="start", fontSize=13, fontWeight=600, color="#191919"))


regions = sorted(sel.region.unique())
cols = st.columns(2)
for i, region in enumerate(regions):
    cols[i % 2].altair_chart(region_chart(region).configure_view(stroke=None), use_container_width=True)

st.subheader("Alerts (all categories)")
st.dataframe(d["alerts"].drop(columns=["rule"]).round(2), hide_index=True, use_container_width=True)
st.caption(f"Rule: {d['alerts']['rule'].iloc[0] if len(d['alerts']) else 'n/a'}")

st.subheader("Detection report")
st.dataframe(d["outbreaks"], hide_index=True, use_container_width=True)
left, right = st.columns([3, 2])
with left:
    st.markdown("**Summary** (`ward.detection_report`)")
    st.dataframe(d["report"].T.rename(columns={0: "value"}).astype(str), use_container_width=True,
                 height=36 * (len(d["report"].columns) + 1) + 3)
with right:
    st.markdown("**Data quality**")
    v = d["volume"].iloc[0]
    st.write(f"{v.intake_rows:,} intake rows → {v.clean_rows:,} clean + "
             f"{v.quarantined_rows:,} quarantined")
    st.dataframe(d["quarantine"], hide_index=True, use_container_width=True)
