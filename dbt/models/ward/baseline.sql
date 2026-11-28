-- Rolling baselines from the PRIOR days only (today is excluded so a spike
-- cannot inflate its own baseline).
select
    visit_date,
    region,
    category,
    visit_count,
    avg(visit_count)          over w7  as avg_7d,
    avg(visit_count)          over w28 as avg_28d,
    stddev_samp(visit_count)  over w28 as std_28d,
    count(visit_count)        over w28 as history_days
from {{ ref('daily_counts') }}
window
    w7  as (partition by region, category order by visit_date rows between 7 preceding and 1 preceding),
    w28 as (partition by region, category order by visit_date rows between 28 preceding and 1 preceding)
