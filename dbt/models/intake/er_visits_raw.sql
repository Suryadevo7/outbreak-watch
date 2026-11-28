-- intake: raw hospital feeds exactly as received (all values are strings)
select *
from read_parquet(
    '{{ env_var("OUTBREAK_DATA_DIR", "../data") }}/intake/er_visits/*/*.parquet',
    hive_partitioning = true
)
