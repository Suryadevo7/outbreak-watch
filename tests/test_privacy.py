"""No direct identifiers may reach the ward layer."""
import re

import pytest

FORBIDDEN_COLUMNS = {"patient_id", "patient_id_raw", "visit_id", "intake_row_id", "zip", "zip5",
                     "postal_code", "age", "age_years", "name", "dob"}


def ward_tables(con):
    return [t for (t,) in con.execute(
        "select table_name from information_schema.tables where table_schema = 'ward'").fetchall()]


def text_columns(con, table):
    return [c for c, t in con.execute(
        "select column_name, data_type from information_schema.columns "
        "where table_schema='ward' and table_name=?", [table]).fetchall() if t == "VARCHAR"]


def test_ward_has_no_identifier_columns(con):
    cols = {c.lower() for (c,) in con.execute(
        "select column_name from information_schema.columns where table_schema='ward'").fetchall()}
    assert cols.isdisjoint(FORBIDDEN_COLUMNS), cols & FORBIDDEN_COLUMNS


def test_no_raw_patient_id_values_in_ward(con):
    raw_ids = {r for (r,) in con.execute(
        "select distinct trim(patient_id) from intake.er_visits_raw where trim(patient_id) <> ''"
    ).fetchall()}
    assert len(raw_ids) > 1000
    for table in ward_tables(con):
        for col in text_columns(con, table):
            values = {v for (v,) in con.execute(f'select distinct "{col}" from ward."{table}"').fetchall()}
            leaked = values & raw_ids
            assert not leaked, f"ward.{table}.{col} contains raw patient ids, e.g. {list(leaked)[:3]}"


def test_no_five_digit_zip_values_in_ward(con):
    zip5 = re.compile(r"\b\d{5}\b")
    for table in ward_tables(con):
        for col in text_columns(con, table):
            values = [v for (v,) in con.execute(f'select distinct "{col}" from ward."{table}"').fetchall()]
            assert not any(v and zip5.search(v) for v in values if len(v) < 20), f"ward.{table}.{col}"


def test_patient_key_is_sha256_hex(con):
    bad = con.execute("select count(*) from ward.visits_deidentified "
                      "where not regexp_full_match(patient_key, '[0-9a-f]{64}')").fetchall()[0][0]
    assert bad == 0


def test_zip3_and_age_groups(con):
    zips = {z for (z,) in con.execute("select distinct zip3 from ward.visits_deidentified").fetchall()}
    assert zips and all(re.fullmatch(r"\d{3}", z) for z in zips)
    groups = {g for (g,) in con.execute("select distinct age_group from ward.visits_deidentified").fetchall()}
    assert groups == {"00-04", "05-17", "18-44", "45-64", "65+"}


@pytest.mark.parametrize("table", ["daily_counts", "baseline", "alerts"])
def test_aggregate_tables_have_no_patient_level_fields(con, table):
    cols = {c for (c,) in con.execute(
        "select column_name from information_schema.columns where table_schema='ward' "
        "and table_name=?", [table]).fetchall()}
    assert cols and not cols & {"patient_key", "zip3", "age_group"}
