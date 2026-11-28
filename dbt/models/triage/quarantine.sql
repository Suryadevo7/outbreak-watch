-- Rows that failed validation, with the raw values as received and a reason.
select
    r.*,
    v.validation_reason as reason
from {{ ref('visits_validated') }} v
join {{ ref('er_visits_raw') }} r using (intake_row_id)
where v.validation_reason is not null
