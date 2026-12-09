"""Statistics and modelling on top of the MySQL views: what drives change failure, did the problem fix work,
does running end-of-support software cost us incidents, and what is the savings / risk position."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy import stats

from fleet.db import query

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"


def licence_position() -> pd.DataFrame:
    df = query("SELECT * FROM v_licence_position ORDER BY renewal_date")
    num = ["entitled", "consumed", "headroom", "shortfall", "exposure_eur", "reclaimable", "recommended_qty",
           "unit_cost_eur", "renewal_delta_eur", "days_to_renewal", "active_on_eos_version"]
    df[num] = df[num].astype(float)
    df["action"] = np.select(
        [df.shortfall > 0, df.renewal_delta_eur > 0],
        ["True-up / negotiate before renewal (under-licensed)", "Reclaim, then renew at recommended quantity"],
        "Renew as is")
    return df


def reclaim_summary() -> pd.DataFrame:
    df = query("SELECT product_code, reason, COUNT(*) AS seats, SUM(unit_cost_eur) AS annual_value_eur "
               "FROM v_reclaim_candidates GROUP BY product_code, reason ORDER BY annual_value_eur DESC")
    df[["seats", "annual_value_eur"]] = df[["seats", "annual_value_eur"]].astype(float)
    return df


def vdb_consumption_trend() -> pd.DataFrame:
    """Month-end Vectra DB prod core consumption replayed from host history vs entitlement."""
    hosts = query("""SELECT h.created_at, h.decommissioned_at, h.cores * p.core_factor AS lic_cores
                     FROM software_install i JOIN host h ON h.host_id = i.host_id JOIN product p ON p.product_code = i.product_code
                     WHERE i.product_code = 'VDB' AND h.environment = 'prod'""")
    ent = float(query("SELECT quantity FROM entitlement WHERE product_code = 'VDB'").quantity[0])
    hosts["lic_cores"] = hosts.lic_cores.astype(float)
    rows = []
    for m in pd.period_range("2025-12", "2026-11", freq="M"):
        end = m.to_timestamp(how="end")
        live = hosts[(hosts.created_at <= end) & (hosts.decommissioned_at.isna() | (hosts.decommissioned_at > end))]
        rows.append({"month": str(m), "licensed_cores": live.lic_cores.sum(), "entitled": ent})
    return pd.DataFrame(rows)


def change_failure_model() -> dict:
    ch = query("SELECT change_type, size, peer_reviewed, planned_start, outcome FROM change_request")
    ch["failed"] = (ch.outcome != "successful").astype(int)
    ch["peer_reviewed"] = ch.peer_reviewed.astype(int)
    ch["friday_late"] = ((ch.planned_start.dt.weekday == 4) & (ch.planned_start.dt.hour >= 15)).astype(int)
    m = smf.logit("failed ~ C(change_type, Treatment('standard')) + C(size, Treatment('small')) + peer_reviewed + friday_late",
                  data=ch).fit(disp=False)
    ci = np.exp(m.conf_int())
    terms = []
    for name in m.params.index:
        if name == "Intercept":
            continue
        label = (name.replace("C(change_type, Treatment('standard'))[T.", "type=").replace("C(size, Treatment('small'))[T.", "size=")
                 .replace("]", ""))
        terms.append({"factor": label, "odds_ratio": round(float(np.exp(m.params[name])), 2),
                      "ci_low": round(float(ci.loc[name, 0]), 2), "ci_high": round(float(ci.loc[name, 1]), 2),
                      "p_value": float(m.pvalues[name])})
    by = (ch.groupby(["change_type", "peer_reviewed"]).failed.agg(["mean", "size"]).reset_index()
            .rename(columns={"mean": "cfr", "size": "changes"}))
    # what-if: emergency changes all peer-reviewed
    em = ch[(ch.change_type == "emergency") & (ch.peer_reviewed == 0)].copy()
    p_now = m.predict(em).sum()
    em2 = em.assign(peer_reviewed=1)
    p_if = m.predict(em2).sum()
    return {"n": int(len(ch)), "overall_cfr": float(ch.failed.mean()), "terms": terms, "by_type_review": by.to_dict("records"),
            "pseudo_r2": float(m.prsquared), "avoidable_failures_if_emergency_reviewed": float(p_now - p_if),
            "unreviewed_emergency_changes": int(len(em))}


def problem_fix_its() -> dict:
    """Interrupted time series on weekly checkout-api P2 application incidents around the PRB0001 fix (15 Sep 2026).
    Poisson GLM: level + trend + post-fix level change + post-fix slope change."""
    inc = query("SELECT opened_at FROM incident WHERE service = 'checkout-api' AND priority = 'P2' AND category = 'Application'")
    wk = inc.set_index("opened_at").resample("W-MON").size().rename("n").to_frame()
    wk = wk.loc["2026-03-02":"2026-11-30"]
    wk["t"] = np.arange(len(wk))
    fix = pd.Timestamp("2026-09-15")
    wk["post"] = (wk.index > fix).astype(int)
    wk["t_post"] = np.where(wk.post == 1, wk.t - wk.t[wk.post == 1].min(), 0)
    # primary: level shift, after checking the pre-period has no trend; segmented model kept as a sensitivity check
    pre_trend = smf.glm("n ~ t", data=wk[wk.post == 0], family=sm.families.Poisson()).fit()
    m = smf.glm("n ~ post", data=wk, family=sm.families.Poisson()).fit()
    seg = smf.glm("n ~ t + post + t_post", data=wk, family=sm.families.Poisson()).fit()
    disp = float(m.pearson_chi2 / m.df_resid)
    rr = float(np.exp(m.params["post"]))
    ci = np.exp(m.conf_int().loc["post"]).tolist()
    pre, post = wk[wk.post == 0].n.mean(), wk[wk.post == 1].n.mean()
    return {"weeks_pre": int((wk.post == 0).sum()), "weeks_post": int(wk.post.sum()), "mean_weekly_pre": float(pre),
            "mean_weekly_post": float(post), "level_rate_ratio": rr, "rr_ci": [float(c) for c in ci],
            "p_value": float(m.pvalues["post"]), "pre_trend_p": float(pre_trend.pvalues["t"]), "dispersion": disp,
            "segmented_level_rr": float(np.exp(seg.params["post"])), "segmented_p": float(seg.pvalues["post"]),
            "incidents_avoided_per_quarter": float((pre - post) * 13),
            "weekly": [{"week": d.strftime("%Y-%m-%d"), "n": int(r.n), "fitted": float(f)} for (d, r), f in zip(wk.iterrows(), m.fittedvalues)]}


def eos_incident_rate() -> dict:
    """Incident rate on active Atlas hosts: end-of-support 4.x vs supported 5.x (incidents per host-year)."""
    df = query("""SELECT i.host_id, i.version, COUNT(inc.incident_id) AS incidents
                  FROM software_install i JOIN host h ON h.host_id = i.host_id
                  LEFT JOIN incident inc ON inc.host_id = i.host_id AND inc.caused_by_change IS NULL
                  WHERE i.product_code = 'ATL' AND h.status = 'active' GROUP BY i.host_id, i.version""")
    df["incidents"] = df.incidents.astype(int)
    yrs = 1.0                                           # 12-month window, all hosts active the full year
    g = df.groupby("version").agg(hosts=("host_id", "size"), incidents=("incidents", "sum"))
    a, b = g.loc["4"], g.loc["5"]
    rr = (a.incidents / a.hosts) / (b.incidents / b.hosts)
    se = np.sqrt(1 / a.incidents + 1 / b.incidents)
    ci = [float(np.exp(np.log(rr) - 1.96 * se)), float(np.exp(np.log(rr) + 1.96 * se))]
    # exact conditional test: given total, incidents on v4 ~ Binomial(n, share of host-years)
    p = stats.binomtest(int(a.incidents), int(a.incidents + b.incidents), a.hosts / (a.hosts + b.hosts)).pvalue
    return {"hosts_eos": int(a.hosts), "hosts_supported": int(b.hosts), "rate_eos": float(a.incidents / a.hosts / yrs),
            "rate_supported": float(b.incidents / b.hosts / yrs), "rate_ratio": float(rr), "ci": ci, "p_value": float(p),
            "excess_incidents_per_year": float(a.incidents - a.hosts * b.incidents / b.hosts)}


def mttr_sla() -> pd.DataFrame:
    df = query("""SELECT priority, SUM(incidents) AS incidents, ROUND(SUM(mttr_hours * incidents) / SUM(incidents), 2) AS mttr_hours,
                         ROUND(SUM(within_sla_pct * incidents) / SUM(incidents), 1) AS within_sla_pct
                  FROM v_incident_mttr GROUP BY priority ORDER BY priority""")
    return df.astype({"incidents": int, "mttr_hours": float, "within_sla_pct": float})


def kpi_trend() -> pd.DataFrame:
    df = query("SELECT month, kpi, value FROM kpi_monthly ORDER BY month")
    return df.pivot(index="month", columns="kpi", values="value").astype(float).reset_index()


def run() -> dict:
    OUT.mkdir(exist_ok=True)
    lp, rc = licence_position(), reclaim_summary()
    res = {
        "licence_position": lp.to_dict("records"),
        "reclaim": rc.to_dict("records"),
        "vdb_trend": vdb_consumption_trend().to_dict("records"),
        "change_model": change_failure_model(),
        "problem_fix": problem_fix_its(),
        "eos": eos_incident_rate(),
        "mttr": mttr_sla().to_dict("records"),
        "kpis": kpi_trend().to_dict("records"),
    }
    res["headline"] = {
        "renewal_savings_eur": float(lp.loc[lp.renewal_delta_eur > 0, "renewal_delta_eur"].sum()),
        "compliance_exposure_eur": float(lp.exposure_eur.sum()),
        "reclaimable_seats": float(rc.seats.sum()),
        "overall_cfr": res["change_model"]["overall_cfr"],
    }
    for k in ("renewal_date",):
        for r in res["licence_position"]:
            r[k] = str(r[k])
    (OUT / "analysis.json").write_text(json.dumps(res, indent=2, default=str))
    return res


if __name__ == "__main__":
    r = run()
    print(json.dumps(r["headline"], indent=2))
    print(pd.DataFrame(r["change_model"]["terms"]).to_string())
    print({k: v for k, v in r["problem_fix"].items() if k != "weekly"})
    print(r["eos"])
    print(pd.DataFrame(r["mttr"]))
    print(pd.DataFrame(r["vdb_trend"]))
    print("avoidable", r["change_model"]["avoidable_failures_if_emergency_reviewed"], r["change_model"]["unreviewed_emergency_changes"])
