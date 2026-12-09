-- Hive external tables over the same layout, for a Hadoop cluster (HDFS paths illustrative).
CREATE EXTERNAL TABLE IF NOT EXISTS fleet_raw.usage_event (
  subject_type STRING,
  subject_id   STRING,
  product_code STRING,
  units        BIGINT
)
PARTITIONED BY (dt STRING)
STORED AS PARQUET
LOCATION 'hdfs:///data/fleet/raw/usage';

MSCK REPAIR TABLE fleet_raw.usage_event;          -- register new dt= partitions after each landing

CREATE EXTERNAL TABLE IF NOT EXISTS fleet_curated.usage_daily (
  subject_type STRING, subject_id STRING, product_code STRING,
  usage_date DATE, events BIGINT, units BIGINT
)
PARTITIONED BY (month STRING)
STORED AS PARQUET
LOCATION 'hdfs:///data/fleet/curated/usage_daily';

-- Same rollup in HiveQL, for teams without Spark:
-- INSERT OVERWRITE TABLE fleet_curated.usage_daily PARTITION (month)
-- SELECT subject_type, subject_id, product_code, CAST(dt AS DATE), COUNT(*), SUM(units), SUBSTR(dt, 1, 7)
-- FROM fleet_raw.usage_event WHERE subject_id IS NOT NULL AND units >= 0
-- GROUP BY subject_type, subject_id, product_code, dt;
