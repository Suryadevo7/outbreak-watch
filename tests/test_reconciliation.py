def test_intake_equals_triage_plus_quarantine(con):
    intake, clean, quarantine = con.execute("""
        select (select count(*) from intake.er_visits_raw),
               (select count(*) from triage.visits_clean),
               (select count(*) from triage.quarantine)""").fetchall()[0]
    assert intake == clean + quarantine
    assert quarantine > 0


def test_every_intake_row_lands_exactly_once(con):
    bad = con.execute("""
        with landed as (
            select intake_row_id from triage.visits_clean
            union all select intake_row_id from triage.quarantine)
        select count(*) from intake.er_visits_raw i
        left join (select intake_row_id, count(*) n from landed group by 1) l using (intake_row_id)
        where coalesce(l.n, 0) <> 1""").fetchall()[0][0]
    assert bad == 0


def test_every_quarantined_row_has_a_reason(con):
    assert con.execute("select count(*) from triage.quarantine where reason is null").fetchall()[0][0] == 0


def test_each_injected_problem_is_caught(con):
    reasons = {r for (r,) in con.execute("select distinct reason from triage.quarantine").fetchall()}
    for expected in ["duplicate_exact", "duplicate_resubmitted", "missing_visit_date",
                     "unparseable_visit_date", "invalid_age", "unknown_complaint",
                     "missing_patient_id"]:
        assert expected in reasons


def test_clean_visit_ids_are_unique(con):
    n, distinct = con.execute(
        "select count(*), count(distinct visit_id) from triage.visits_clean").fetchall()[0]
    assert n == distinct


def test_late_arrivals_are_kept(con):
    late = con.execute(
        "select count(*) from triage.visits_clean where reporting_delay_days > 1").fetchall()[0][0]
    assert late > 1000
