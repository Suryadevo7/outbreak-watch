-- Every intake row must land in exactly one of visits_clean or quarantine.
with landed as (
    select intake_row_id from {{ ref('visits_clean') }}
    union all
    select intake_row_id from {{ ref('quarantine') }}
),
per_row as (
    select i.intake_row_id, count(l.intake_row_id) as n
    from {{ ref('er_visits_raw') }} i
    left join landed l using (intake_row_id)
    group by 1
)
select * from per_row where n <> 1
union all
select null, (select count(*) from landed) - (select count(*) from {{ ref('er_visits_raw') }})
where (select count(*) from landed) <> (select count(*) from {{ ref('er_visits_raw') }})
