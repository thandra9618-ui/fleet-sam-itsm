"""Integration tests against a real MySQL (CI uses a mysql:8.0 service container)."""
import pytest

from tests.conftest import needs_mysql

pytestmark = needs_mysql


def q(sql):
    from fleet.db import query
    return query(sql)


def test_row_counts(built_db):
    n = q("SELECT (SELECT COUNT(*) FROM host) h, (SELECT COUNT(*) FROM usage_daily) u, (SELECT COUNT(*) FROM kpi_monthly) k")
    assert int(n.h[0]) > 2000 and int(n.u[0]) > 100_000 and int(n.k[0]) >= 12 * 9


def test_vdb_under_licensed(built_db):
    r = q("SELECT * FROM v_licence_position WHERE product_code = 'VDB'").iloc[0]
    assert float(r.shortfall) > 0 and float(r.exposure_eur) == float(r.shortfall) * float(r.unit_cost_eur)


def test_reclaim_rules(built_db):
    rc = q("SELECT product_code, reason, COUNT(*) n FROM v_reclaim_candidates GROUP BY 1, 2")
    d = {(r.product_code, r.reason): int(r.n) for r in rc.itertuples()}
    decom = int(q("SELECT COUNT(*) n FROM host WHERE status = 'decommissioned'").n[0])
    assert d[("ORB", "decommissioned host")] == decom          # every decommissioned host still has a registered agent
    assert d[("QIDE", "inactive")] > 200 and ("VDB", "decommissioned host") not in d   # per-core products not in per-host rule


def test_licence_position_arithmetic(built_db):
    lp = q("SELECT * FROM v_licence_position")
    for r in lp.itertuples():
        expect = -(-(float(r.consumed) - float(r.reclaimable)) * 1.05 // 1)
        assert abs(float(r.recommended_qty) - expect) <= 1
        assert float(r.renewal_delta_eur) == pytest.approx((float(r.entitled) - float(r.recommended_qty)) * float(r.unit_cost_eur))


def test_kpi_proc_matches_view(built_db):
    k = q("SELECT value FROM kpi_monthly WHERE month = '2026-10' AND kpi = 'change_failure_rate_pct'").value[0]
    v = q("SELECT ROUND(100 * SUM(failed) / SUM(changes), 2) v FROM v_change_kpis WHERE month = '2026-10'").v[0]
    assert float(k) == float(v)


def test_proc_idempotent(built_db):
    from fleet.db import connect
    c = connect()
    with c.cursor() as cur:
        cur.execute("CALL sp_refresh_kpis('2026-10')")
        cur.execute("CALL sp_refresh_kpis('2026-10')")
    c.close()
    assert int(q("SELECT COUNT(*) n FROM kpi_monthly WHERE month = '2026-10' AND kpi = 'changes'").n[0]) == 1


def test_repeat_incidents_drop_after_fix(built_db):
    r = q("""SELECT SUM(i.opened_at < c.actual_end) pre, SUM(i.opened_at >= c.actual_end) post
             FROM incident i JOIN problem p ON p.problem_id = i.problem_id JOIN change_request c ON c.change_id = p.fix_change_id
             WHERE i.problem_id = 'PRB0001'""").iloc[0]
    assert int(r.pre) > 50 and int(r.post) == 0


def test_models_recover_planted_effects(built_db):
    a = built_db
    terms = {t["factor"]: t for t in a["change_model"]["terms"]}
    assert terms["type=emergency"]["ci_low"] > 5
    assert terms["peer_reviewed"]["ci_high"] < 1
    assert a["problem_fix"]["rr_ci"][1] < 1 and a["problem_fix"]["pre_trend_p"] > 0.05
    assert 1.5 < a["eos"]["rate_ratio"] < 3.5 and a["eos"]["ci"][0] > 1


def test_flask_routes(built_db):
    from webapp.app import app
    c = app.test_client()
    for url in ["/", "/licences", "/reclaim", "/reclaim?product=QIDE", "/service", "/healthz"]:
        assert c.get(url).status_code == 200, url
    assert c.get("/api/nope").status_code == 404
    js = c.get("/api/licence_position").get_json()
    assert {r["product_code"] for r in js} == {"VDB", "ORB", "QIDE", "ATL", "HLX", "CNF"}
    csv = c.get("/export/reclaim_candidates.csv")
    assert csv.mimetype == "text/csv" and csv.data.count(b"\n") > 900
    page = c.get("/reclaim?product=QIDE").get_data(as_text=True)
    assert "CNF" not in page.split("<table>")[1]


def test_reclaim_filter_is_parameterised(built_db):
    from webapp.app import app
    r = app.test_client().get("/reclaim?product=' OR '1'='1")
    assert r.status_code == 200 and "<td>QIDE</td>" not in r.get_data(as_text=True)
