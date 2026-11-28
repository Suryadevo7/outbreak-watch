-- The zero-filled grid must not lose or invent visits.
select 1
where (select sum(visit_count) from {{ ref('daily_counts') }})
   <> (select count(*) from {{ ref('visits_deidentified') }})
