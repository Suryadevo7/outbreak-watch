-- Analysis-ready, de-identified visit records. No visit_id, raw patient id,
-- full ZIP or exact age; no lineage key back to intake.
select
    patient_key,
    hospital_id,
    region,
    zip3,
    age_group,
    visit_date,
    ingest_date,
    reporting_delay_days,
    category
from {{ ref('visits_clean') }}
