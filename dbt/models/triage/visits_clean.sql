-- Clean, standardized, de-duplicated visits.
select
    intake_row_id,
    visit_id,
    patient_id_raw,
    hospital_id,
    region,
    zip5,
    age_years,
    visit_date,
    ingest_date,
    datediff('day', visit_date, ingest_date) as reporting_delay_days,
    category,
    source_format
from {{ ref('visits_validated') }}
where validation_reason is null
