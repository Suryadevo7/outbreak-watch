-- Daily visit counts per region and complaint category (zero-filled).
with spine as (
    select d::date as visit_date
    from range(date '{{ var("period_start") }}', date '{{ var("period_end") }}' + interval 1 day,
               interval 1 day) t(d)
),
regions as (select distinct region from {{ ref('hospitals') }}),
categories as (select distinct category from {{ ref('complaint_map') }}),
grid as (
    select s.visit_date, r.region, c.category
    from spine s cross join regions r cross join categories c
),
counts as (
    select
        visit_date, region, category,
        count(*)                                     as visit_count,
        count(*) filter (where reporting_delay_days > 1) as late_reported_count,
        count(distinct hospital_id)                  as hospitals_reporting
    from {{ ref('visits_deidentified') }}
    group by all
)
select
    g.visit_date,
    g.region,
    g.category,
    coalesce(c.visit_count, 0)         as visit_count,
    coalesce(c.late_reported_count, 0) as late_reported_count,
    coalesce(c.hospitals_reporting, 0) as hospitals_reporting
from grid g
left join counts c using (visit_date, region, category)
