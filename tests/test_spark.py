"""Spark rollup on a tiny Hive-partitioned fixture."""
import pandas as pd
import pytest

pyspark = pytest.importorskip("pyspark")


def test_rollup_partition_discovery_and_rejects(tmp_path):
    from spark.usage_rollup import rollup, spark_session
    for dt, rows in {"2026-11-01": [("user", "U1", "QIDE", 10), ("user", "U1", "QIDE", 5), ("host", "I1", "VDB", 100)],
                     "2026-11-02": [("user", "U1", "QIDE", 7), ("user", None, "QIDE", 3), ("user", "U2", "QIDE", -1)]}.items():
        p = tmp_path / f"dt={dt}"
        p.mkdir()
        pd.DataFrame(rows, columns=["subject_type", "subject_id", "product_code", "units"]).to_parquet(p / "part-0.parquet")
    spark = spark_session("test")
    daily, rejected = rollup(spark, str(tmp_path))
    got = {(r.subject_id, str(r.usage_date)): (r.events, r.units) for r in daily.collect()}
    assert rejected == 2
    assert got[("U1", "2026-11-01")] == (2, 15) and got[("U1", "2026-11-02")] == (1, 7) and got[("I1", "2026-11-01")] == (1, 100)
    d2, _ = rollup(spark, str(tmp_path), since="2026-11-02")
    assert {str(r.usage_date) for r in d2.collect()} == {"2026-11-02"}
