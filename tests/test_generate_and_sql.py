"""Generator signals and SQL helpers (no database needed)."""
import pandas as pd

from fleet import generate
from fleet.db import split_sql

T = generate.build()


def test_tables_and_keys():
    assert T["host"].host_id.is_unique and T["software_install"].install_id.is_unique
    assert set(T["software_install"].host_id) <= set(T["host"].host_id)
    inc_hosts = set(T["incident"].host_id.dropna())
    assert inc_hosts <= set(T["host"].host_id)
    caused = set(T["incident"].caused_by_change.dropna())
    assert caused <= set(T["change_request"].change_id)


def test_vdb_expansion_planted():
    h = T["host"]
    exp = h[h.hostname.str.startswith("paydb")]
    assert len(exp) == 12 and (exp.cores == 32).all() and (exp.created_at >= pd.Timestamp("2026-07-01")).all()


def test_quill_inactive_share():
    ev = T["usage_event_raw"]
    a = T["user_assignment"].merge(T["person"], on="user_id")
    q = a[(a.product_code == "QIDE") & (a.status == "active")]
    last = ev[ev.product_code == "QIDE"].groupby("subject_id").event_date.max()
    stale = (pd.Timestamp("2026-11-30") - q.user_id.map(last)).dt.days > 90
    assert 0.25 < stale.mean() < 0.40


def test_problem_fix_change_exists():
    pr = T["problem"].set_index("problem_id")
    assert pr.loc["PRB0001", "fix_change_id"] in set(T["change_request"].change_id)


def test_split_sql_handles_delimiter():
    text = "CREATE TABLE a (x INT);\n-- comment\nDELIMITER //\nCREATE PROCEDURE p()\nBEGIN\n  SELECT 1;\n  SELECT 2;\nEND //\nDELIMITER ;\nSELECT 3;"
    stmts = split_sql(text)
    assert len(stmts) == 3
    assert stmts[1].startswith("CREATE PROCEDURE") and "SELECT 2;" in stmts[1]


def test_schema_files_parse():
    from pathlib import Path
    for f in sorted((Path(__file__).resolve().parent.parent / "sql").glob("*.sql")):
        assert split_sql(f.read_text()), f
