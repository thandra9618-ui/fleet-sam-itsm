"""Fleet SAM & service management reporting app (Flask).

Pages read live from MySQL views; model outputs (regressions, ITS) come from outputs/analysis.json, which
the nightly job regenerates. JSON endpoints under /api/ feed other tools; /export/*.csv for Excel users.
Run:  flask --app webapp.app run    (or: python -m webapp.app)
"""
import io
import json
from pathlib import Path

from flask import Flask, Response, abort, jsonify, render_template, request

from fleet.db import query
from webapp import charts

ROOT = Path(__file__).resolve().parent.parent
ANALYSIS = ROOT / "outputs" / "analysis.json"
EXPORTS = {
    "licence_position": "SELECT * FROM v_licence_position ORDER BY renewal_date",
    "reclaim_candidates": "SELECT * FROM v_reclaim_candidates ORDER BY product_code, reason, subject_id",
    "change_kpis": "SELECT * FROM v_change_kpis ORDER BY month, change_type",
    "incident_mttr": "SELECT * FROM v_incident_mttr ORDER BY month, priority",
    "kpi_monthly": "SELECT * FROM kpi_monthly ORDER BY month, kpi",
}


def analysis() -> dict:
    return json.loads(ANALYSIS.read_text())


def mlabel(m: str) -> str:
    import calendar
    y, mo = m.split("-")
    return f"{calendar.month_abbr[int(mo)]} {y[2:]}"


def eur(v) -> str:
    v = float(v)
    return f"€{v / 1e6:.2f}m" if abs(v) >= 1e6 else f"€{v / 1e3:,.0f}k" if abs(v) >= 1e4 else f"€{v:,.0f}"


def create_app() -> Flask:
    app = Flask(__name__)
    app.jinja_env.filters["eur"] = eur
    app.jinja_env.filters["pct"] = lambda v, d=1: f"{100 * float(v):.{d}f}%"

    @app.route("/")
    def overview():
        a = analysis()
        k = a["kpis"]
        months = [mlabel(r["month"]) for r in k]
        cfr = charts.line(months, [("CFR %", [r["change_failure_rate_pct"] for r in k], "--s1")], "Change failure rate")
        rep = charts.line(months, [("Repeats", [r["repeat_p1p2_incidents"] for r in k], "--s2")], "Repeat incidents")
        return render_template("overview.html", a=a, h=a["headline"], cfr_chart=cfr, repeat_chart=rep, page="overview")

    @app.route("/licences")
    def licences():
        a = analysis()
        pos = query("SELECT * FROM v_licence_position ORDER BY renewal_date").to_dict("records")
        t = a["vdb_trend"]
        trend = charts.line([mlabel(r["month"]) for r in t], [("Consumed", [r["licensed_cores"] for r in t], "--s1")],
                            "Vectra DB licensed cores vs entitlement", ref=(t[0]["entitled"], "Entitled"))
        rc = a["reclaim"]
        bars = charts.hbar([(f'{r["product_code"]} · {r["reason"]}', r["annual_value_eur"]) for r in rc], "Reclaim value", value_fmt=eur)
        return render_template("licences.html", pos=pos, trend_chart=trend, reclaim_chart=bars, a=a, page="licences")

    @app.route("/reclaim")
    def reclaim():
        product = request.args.get("product", "")
        sql = "SELECT * FROM v_reclaim_candidates"
        params = None
        if product:
            sql += " WHERE product_code = %s"
            params = (product,)
        rows = query(sql + " ORDER BY days_since_use DESC LIMIT 500", params).to_dict("records")
        prods = query("SELECT DISTINCT product_code FROM v_reclaim_candidates ORDER BY 1").product_code.tolist()
        return render_template("reclaim.html", rows=rows, prods=prods, product=product, page="reclaim")

    @app.route("/service")
    def service():
        a = analysis()
        cm, pf, eos = a["change_model"], a["problem_fix"], a["eos"]
        w = pf["weekly"]
        its = charts.line([r["week"][5:] for r in w], [("Weekly P2 incidents", [r["n"] for r in w], "--s2"),
                                                       ("Poisson ITS fit", [r["fitted"] for r in w], "--s1", False)],
                          "checkout-api P2 application incidents per week", width=1040, height=260)
        ors = charts.hbar([(t["factor"], t["odds_ratio"]) for t in sorted(cm["terms"], key=lambda t: -t["odds_ratio"])],
                          "Change failure odds ratios", value_fmt=lambda v: f"{v:.2f}×")
        cfr_by = query("SELECT change_type, SUM(changes) AS changes, ROUND(100 * SUM(failed) / SUM(changes), 1) AS cfr "
                       "FROM v_change_kpis GROUP BY change_type ORDER BY cfr DESC").to_dict("records")
        return render_template("service.html", a=a, cm=cm, pf=pf, eos=eos, its_chart=its, or_chart=ors, cfr_by=cfr_by,
                               mttr=a["mttr"], page="service")

    @app.route("/api/<name>")
    def api(name):
        if name == "analysis":
            return jsonify(analysis())
        if name not in EXPORTS:
            abort(404)
        return Response(query(EXPORTS[name]).to_json(orient="records", date_format="iso"), mimetype="application/json")

    @app.route("/export/<name>.csv")
    def export(name):
        if name not in EXPORTS:
            abort(404)
        buf = io.StringIO()
        query(EXPORTS[name]).to_csv(buf, index=False)
        return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}.csv"})

    @app.route("/healthz")
    def healthz():
        n = query("SELECT COUNT(*) AS n FROM kpi_monthly").n[0]
        return jsonify({"status": "ok", "kpi_rows": int(n)})

    return app


app = create_app()

if __name__ == "__main__":
    app.run(port=5050, debug=False)
