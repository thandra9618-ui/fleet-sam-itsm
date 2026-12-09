"""MySQL access: apply DDL, bulk-load the fleet tables, refresh KPIs."""
import os
import re
from pathlib import Path

import pandas as pd
import pymysql
import yaml

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "config" / "fleet.yaml").read_text())
LOAD_ORDER = ["host", "product", "software_install", "person", "user_assignment", "entitlement", "problem", "change_request", "incident"]


def connect(database: bool = True):
    m = CFG["mysql"]
    return pymysql.connect(host=os.getenv("MYSQL_HOST", m["host"]), port=int(os.getenv("MYSQL_PORT", m["port"])),
                           user=os.getenv("MYSQL_USER", m["user"]), password=os.getenv("MYSQL_PASSWORD", m["password"]),
                           database=os.getenv("MYSQL_DATABASE", m["database"]) if database else None,
                           autocommit=True, local_infile=False, charset="utf8mb4")


def split_sql(text: str) -> list[str]:
    """Split a script into statements, honouring DELIMITER blocks (the mysql client does this, PyMySQL doesn't)."""
    out, delim, buf = [], ";", []
    for line in text.splitlines():
        m = re.match(r"^\s*DELIMITER\s+(\S+)\s*$", line, re.I)
        if m:
            delim = m.group(1)
            continue
        if line.strip().startswith("--") and not buf:
            continue
        buf.append(line)
        if line.rstrip().endswith(delim):
            stmt = "\n".join(buf).rstrip()[: -len(delim)].strip()
            if stmt:
                out.append(stmt)
            buf = []
    if "".join(buf).strip():
        out.append("\n".join(buf).strip())
    return out


def run_sql_file(conn, path: Path):
    with conn.cursor() as cur:
        for stmt in split_sql(path.read_text()):
            cur.execute(stmt)


def _rows(df: pd.DataFrame):
    df = df.astype(object).where(pd.notna(df), None)
    return [tuple(r) for r in df.itertuples(index=False)]


def load_table(conn, table: str, df: pd.DataFrame, batch: int = 5000):
    cols = ", ".join(f"`{c}`" for c in df.columns)
    ph = ", ".join(["%s"] * len(df.columns))
    rows = _rows(df)
    with conn.cursor() as cur:
        for i in range(0, len(rows), batch):
            cur.executemany(f"INSERT INTO `{table}` ({cols}) VALUES ({ph})", rows[i:i + batch])
    return len(rows)


def product_frame() -> pd.DataFrame:
    return pd.DataFrame([{"product_code": k, "name": v["name"], "vendor": v["vendor"], "metric": v["metric"],
                          "core_factor": v.get("core_factor", 1.0), "unit_cost_eur": v["unit_cost_eur"],
                          "free_nonprod": bool(v.get("free_nonprod")), "eos_versions": ",".join(v.get("eos_versions", []))}
                         for k, v in CFG["products"].items()])


def build_database(tables: dict[str, pd.DataFrame], usage_daily: pd.DataFrame, as_at: str | None = None) -> dict:
    conn = connect()
    for f in sorted((ROOT / "sql").glob("*.sql")):
        run_sql_file(conn, f)
    pol = CFG["policy"]
    params = {"as_at": as_at or str(CFG["as_at"]), "unused_days": pol["unused_days"], "renewal_buffer": pol["renewal_buffer"],
              "repeat_incident_days": pol["repeat_incident_days"]}
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO fleet_param VALUES (%s, %s)", [(k, str(v)) for k, v in params.items()])
    counts = {}
    tables = dict(tables, product=product_frame())
    for t in LOAD_ORDER:
        counts[t] = load_table(conn, t, tables[t])
    cols = ["subject_type", "subject_id", "product_code", "usage_date", "events", "units"]
    counts["usage_daily"] = load_table(conn, "usage_daily", usage_daily[cols])
    months = pd.period_range("2025-12", params["as_at"][:7], freq="M").astype(str)
    with conn.cursor() as cur:
        cur.execute("CALL sp_refresh_usage_summary()")
        for m in months:
            cur.execute("CALL sp_refresh_kpis(%s)", (m,))
    conn.close()
    return counts


def query(sql: str, params=None) -> pd.DataFrame:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            cols = [d[0] for d in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)
    finally:
        conn.close()
