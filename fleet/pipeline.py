"""End-to-end: generate (or read) fleet data -> Spark usage rollup -> MySQL load + KPI refresh."""
from pathlib import Path

import pandas as pd

from fleet import db, generate

ROOT = Path(__file__).resolve().parent.parent
DATE_COLS = {"host": ["created_at", "decommissioned_at"], "software_install": ["installed_at"], "user_assignment": ["assigned_at"],
             "entitlement": ["renewal_date"], "problem": ["opened_at", "known_error_at", "resolved_at"],
             "change_request": ["planned_start", "actual_end"], "incident": ["opened_at", "resolved_at"]}


def read_tables() -> dict:
    out = {}
    for t in ["host", "software_install", "person", "user_assignment", "entitlement", "problem", "change_request", "incident"]:
        out[t] = pd.read_csv(ROOT / "data" / f"{t}.csv", parse_dates=DATE_COLS.get(t, []))
    return out


def run(regenerate: bool = True, spark: bool = True) -> dict:
    if regenerate or not (ROOT / "data" / "host.csv").exists():
        generate.main()
    tables = read_tables()
    curated = ROOT / "data" / "curated" / "usage_daily"
    if spark:
        from spark import usage_rollup
        usage_rollup.main([])
    usage = pd.read_parquet(curated)
    usage["usage_date"] = pd.to_datetime(usage["usage_date"]).dt.date
    counts = db.build_database(tables, usage)
    print("loaded", counts)
    return counts


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-regenerate", action="store_true", help="reuse data/ instead of regenerating the synthetic fleet")
    ap.add_argument("--no-spark", action="store_true", help="reuse data/curated/usage_daily")
    a = ap.parse_args()
    run(regenerate=not a.no_regenerate, spark=not a.no_spark)
