-- depends_on: {{ ref("daily_counts") }} {{ ref("baseline") }}
-- depends_on: {{ ref("visits_deidentified") }}
-- Fails if any ward table exposes a column that is a direct identifier.
select table_name, column_name
from information_schema.columns
where table_schema = 'ward'
  and lower(column_name) in ('patient_id', 'patient_id_raw', 'visit_id', 'intake_row_id',
                             'zip', 'zip5', 'postal_code', 'age', 'age_years', 'name', 'dob')
