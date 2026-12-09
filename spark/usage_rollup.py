"""Raw usage telemetry -> daily usage per subject.

Raw events land Hive-style (data/raw/usage/dt=YYYY-MM-DD/part-*.parquet), the same layout a Hadoop/Hive
external table uses (see spark/hive_ddl.sql). Spark discovers the dt partition column, aggregates, and the
result goes to data/curated/usage_daily (partitioned by month) and then into MySQL via fleet/db.py.

Run:  python -m spark.usage_rollup            (local[*])
      spark-submit spark/usage_rollup.py      (cluster; set --raw/--out to HDFS paths)
"""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def spark_session(app: str = "fleet-usage-rollup"):
    from pyspark.sql import SparkSession
    return (SparkSession.builder.appName(app).master("local[*]")
            .config("spark.sql.shuffle.partitions", "8").config("spark.ui.enabled", "false")
            .config("spark.sql.session.timeZone", "UTC").config("spark.ui.showConsoleProgress", "false").getOrCreate())


def rollup(spark, raw: str, since: str | None = None):
    from pyspark.sql import functions as F
    df = spark.read.option("basePath", raw).parquet(raw)                 # dt discovered as a partition column
    if since:
        df = df.where(F.col("dt") >= since)                              # partition pruning on incremental runs
    bad = df.where(F.col("subject_id").isNull() | (F.col("units") < 0))
    good = df.subtract(bad)
    daily = (good.groupBy("subject_type", "subject_id", "product_code", F.col("dt").cast("date").alias("usage_date"))
                 .agg(F.count("*").alias("events"), F.sum("units").alias("units"))
                 .withColumn("month", F.date_format("usage_date", "yyyy-MM")))
    return daily, bad.count()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(ROOT / "data" / "raw" / "usage"))
    ap.add_argument("--out", default=str(ROOT / "data" / "curated" / "usage_daily"))
    ap.add_argument("--since", default=None, help="only process dt >= this date (incremental)")
    a = ap.parse_args(argv)
    spark = spark_session()
    spark.sparkContext.setLogLevel("ERROR")
    daily, rejected = rollup(spark, a.raw, a.since)
    daily.write.mode("overwrite").partitionBy("month").parquet(a.out)
    n = spark.read.parquet(a.out).count()
    print(f"usage_daily rows={n} rejected_raw={rejected}")
    spark.stop()
    return n


if __name__ == "__main__":
    main()
