import pandas as pd

from src.detect import detect


def series(counts, start="2025-01-01"):
    """Build a baseline frame for one series the same way ward.baseline does."""
    df = pd.DataFrame({"visit_date": pd.date_range(start, periods=len(counts)),
                       "region": "region_x", "category": "fever", "visit_count": counts})
    prior = df["visit_count"].shift(1)
    df["avg_7d"] = prior.rolling(7, min_periods=1).mean()
    df["avg_28d"] = prior.rolling(28, min_periods=1).mean()
    df["std_28d"] = prior.rolling(28, min_periods=2).std()
    df["history_days"] = prior.rolling(28, min_periods=0).count()
    return df


FLAT = [10, 12, 9, 11, 10, 13, 8] * 6  # 42 days of normal noise


def test_single_day_spike_does_not_alert():
    assert detect(series(FLAT + [60] + [10] * 5)).empty


def test_two_day_spike_alerts_on_second_day():
    alerts = detect(series(FLAT + [60, 60] + [10] * 5))
    assert len(alerts) == 1
    assert alerts.alert_date.iloc[0] == pd.Timestamp("2025-01-01") + pd.Timedelta(days=len(FLAT) + 1)


def test_no_alert_without_full_history():
    assert detect(series([10] * 5 + [60, 60, 60])).empty


def test_all_three_injected_outbreaks_detected(con):
    rows = con.execute("select outbreak_id, detected, first_alert_date, start_date, end_date "
                       "from ward.detection_outbreaks order by outbreak_id").fetchall()
    assert len(rows) == 3
    for outbreak_id, detected, first_alert, start, end in rows:
        assert detected, f"{outbreak_id} was not detected"
        assert start <= first_alert <= end


def test_detection_report_is_populated(con):
    r = con.execute("select recall, precision, false_alarms_per_month, mean_lead_time_days "
                    "from ward.detection_report").df().iloc[0]
    assert r.recall == 1.0
    assert 0 < r.precision <= 1
    assert r.false_alarms_per_month >= 0
