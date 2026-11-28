-- Standardize the three hospital formats, validate, and flag duplicates.
-- Every intake row appears here exactly once with a validation_reason
-- (null = good row). Restricted: still holds raw identifiers.
with raw as (
    select * from {{ ref('er_visits_raw') }}
),

standardized as (
    select
        r.intake_row_id,
        r.ingest_date::date                                   as ingest_date,
        r.source_format,
        r.source_file,
        r.source_line,
        nullif(trim(r.visit_id), '')                          as visit_id,
        nullif(trim(r.patient_id), '')                        as patient_id_raw,
        a.hospital_id,
        h.region,
        case when regexp_full_match(trim(r.zip), '\d{5}(-\d{4})?')
             then left(trim(r.zip), 5) end                    as zip5,
        try_cast(regexp_extract(trim(r.age), '^(-?\d+)(\s*yrs)?$', 1) as integer) as age_years,
        nullif(trim(r.visit_date), '')                        as visit_date_raw,
        case r.source_format
            when 'a' then try_strptime(trim(r.visit_date), '%Y-%m-%d')
            when 'b' then try_strptime(trim(r.visit_date), '%m/%d/%Y')
            when 'c' then try_strptime(trim(r.visit_date), '%d-%b-%Y')
        end::date                                             as visit_date,
        c.category
    from raw r
    left join {{ ref('hospital_aliases') }} a on upper(trim(r.hospital)) = a.alias
    left join {{ ref('hospitals') }} h on a.hospital_id = h.hospital_id
    left join {{ ref('complaint_map') }} c on lower(trim(r.chief_complaint)) = c.raw_value
),

validated as (
    select
        *,
        case
            when visit_id is null                     then 'missing_visit_id'
            when visit_date_raw is null               then 'missing_visit_date'
            when visit_date is null                   then 'unparseable_visit_date'
            when visit_date > ingest_date             then 'visit_date_after_ingest'
            when visit_date not between date '{{ var("period_start") }}'
                                    and date '{{ var("period_end") }}'
                                                      then 'visit_date_out_of_period'
            when hospital_id is null                  then 'unknown_hospital'
            when patient_id_raw is null               then 'missing_patient_id'
            when category is null                     then 'unknown_complaint'
            when age_years is null
              or age_years not between 0 and 110      then 'invalid_age'
            when zip5 is null                         then 'invalid_zip'
        end as rule_reason
    from standardized
),

ranked as (
    -- among valid rows, keep the first received copy of each visit_id
    select
        *,
        row_number() over (partition by visit_id order by ingest_date, source_file, source_line) as copy_rank,
        first_value(ingest_date) over (partition by visit_id order by ingest_date, source_file, source_line) as first_ingest_date
    from validated
    where rule_reason is null
)

select
    v.* exclude (rule_reason),
    coalesce(
        v.rule_reason,
        case when k.copy_rank > 1 and k.ingest_date = k.first_ingest_date then 'duplicate_exact'
             when k.copy_rank > 1 then 'duplicate_resubmitted' end
    ) as validation_reason
from validated v
left join ranked k using (intake_row_id)
