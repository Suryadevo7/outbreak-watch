-- Clean, standardized, de-duplicated visits. Privacy is applied here:
--   patient_id -> salted SHA-256 patient_key
--   zip        -> first 3 digits (zip3)
--   age        -> age_group bucket
-- Raw patient_id, full ZIP and exact age do not leave this model.
select
    intake_row_id,
    visit_id,
    sha256('{{ env_var("OUTBREAK_SALT", "synthetic-demo-salt") }}' || '|' || patient_id_raw) as patient_key,
    hospital_id,
    region,
    left(zip5, 3) as zip3,
    case
        when age_years < 5  then '00-04'
        when age_years < 18 then '05-17'
        when age_years < 45 then '18-44'
        when age_years < 65 then '45-64'
        else '65+'
    end as age_group,
    visit_date,
    ingest_date,
    datediff('day', visit_date, ingest_date) as reporting_delay_days,
    category,
    source_format
from {{ ref('visits_validated') }}
where validation_reason is null
