"""Write Tableau .hyper extracts from the MySQL views (Tableau Hyper API).

Open them in Tableau Desktop / Tableau Public, or publish to Server; docs/tableau_build_guide.md lists the sheets.
For a live connection instead, point Tableau's MySQL connector at the same views.
"""
from pathlib import Path

import pandas as pd
from tableauhyperapi import (Connection, CreateMode, HyperProcess, Inserter, SqlType, TableDefinition, TableName,
                             Telemetry)

from fleet.db import query

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs" / "tableau"
EXTRACTS = {
    "licence_position": "SELECT contract_id, product_code, name, metric, entitled, consumed, shortfall, exposure_eur, reclaimable, "
                        "recommended_qty, unit_cost_eur, renewal_date, days_to_renewal, renewal_delta_eur, active_on_eos_version FROM v_licence_position",
    "reclaim_candidates": "SELECT * FROM v_reclaim_candidates",
    "change_request": "SELECT change_id, service, team, change_type, size, peer_reviewed, planned_start, outcome, "
                      "outcome <> 'successful' AS failed FROM change_request",
    "incident": "SELECT i.*, TIMESTAMPDIFF(MINUTE, i.opened_at, i.resolved_at) / 60 AS hours_to_resolve, r.is_repeat "
                "FROM incident i LEFT JOIN v_repeat_incidents r USING (incident_id)",
    "kpi_monthly": "SELECT month, kpi, value FROM kpi_monthly",
}


def _sqltype(s: pd.Series):
    if pd.api.types.is_bool_dtype(s):
        return SqlType.bool()
    if pd.api.types.is_integer_dtype(s):
        return SqlType.big_int()
    if pd.api.types.is_float_dtype(s):
        return SqlType.double()
    if pd.api.types.is_datetime64_any_dtype(s):
        return SqlType.timestamp()
    return SqlType.text()


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    for c in df.columns:
        if df[c].dtype == object:
            sample = df[c].dropna().head(50)
            if len(sample) and all(isinstance(v, (int, float)) or v.__class__.__name__ == "Decimal" for v in sample):
                df[c] = pd.to_numeric(df[c])
            elif len(sample) and all(v.__class__.__name__ == "date" for v in sample):
                df[c] = pd.to_datetime(df[c])
    return df


def build() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    counts = {}
    with HyperProcess(telemetry=Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU) as hp:
        for name, sql in EXTRACTS.items():
            df = _clean(query(sql))
            path = OUT / f"{name}.hyper"
            with Connection(hp.endpoint, str(path), CreateMode.CREATE_AND_REPLACE) as conn:
                conn.catalog.create_schema("Extract")
                table = TableDefinition(TableName("Extract", "Extract"),
                                        [TableDefinition.Column(c, _sqltype(df[c])) for c in df.columns])
                conn.catalog.create_table(table)
                rows = [[None if pd.isna(v) else (v.to_pydatetime() if isinstance(v, pd.Timestamp) else v) for v in r]
                        for r in df.itertuples(index=False)]
                with Inserter(conn, table) as ins:
                    ins.add_rows(rows)
                    ins.execute()
                counts[name] = conn.execute_scalar_query('SELECT COUNT(*) FROM "Extract"."Extract"')
    return counts


if __name__ == "__main__":
    print(build())
