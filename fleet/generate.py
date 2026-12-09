"""Synthetic tech fleet: hosts, software installs, licence entitlements, named users, raw usage telemetry,
changes, incidents and problems (Dec 2025 - Nov 2026).

Built-in signals the analytics must find:
- Vectra DB cluster expansion in July pushes core consumption above entitlement (compliance exposure)
- ~30% of Quill IDE named users inactive for 90+ days (reclaim before renewal)
- Orbit agents still licensed on decommissioned hosts
- Atlas 4.x (end of support) hosts have a higher incident rate
- checkout-api memory-leak problem: repeat P2 incidents until the fix ships on 15 Sep 2026
- emergency changes and changes without peer review fail more often
"""
import random
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CFG = yaml.safe_load((ROOT / "config" / "fleet.yaml").read_text())
START, END = datetime(2025, 12, 1), datetime(2026, 11, 30, 23, 59)
SERVICES = ["checkout-api", "search", "payments", "listings", "messaging", "seller-hub", "identity", "images", "notifications", "analytics"]
TEAMS = {"checkout-api": "Checkout", "payments": "Payments", "search": "Search", "listings": "Listings", "messaging": "Comms",
         "seller-hub": "Seller", "identity": "Identity", "images": "Media", "notifications": "Comms", "analytics": "Data Platform"}


def build(seed: int = 11) -> dict:
    rng = random.Random(seed)
    nr = np.random.default_rng(seed)
    # ---------------- hosts ----------------
    hosts = []
    for i in range(2400):
        svc = rng.choice(SERVICES)
        env = rng.choices(["prod", "nonprod"], [0.62, 0.38])[0]
        created = START - timedelta(days=rng.randint(30, 900))
        decom = None
        if rng.random() < 0.09:
            decom = START + timedelta(days=rng.randint(10, 340))
        hosts.append({"host_id": f"H{100000 + i}", "hostname": f"{svc[:6]}-{env[:4]}-{i:04d}", "service": svc, "environment": env,
                      "datacenter": rng.choice(["DUB1", "AMS2", "IAD1"]), "os": rng.choice(["helix-8", "helix-8", "helix-9", "helix-7"]),
                      "cores": int(rng.choice([4, 8, 16, 16, 32])), "created_at": created, "decommissioned_at": decom})
    # Vectra DB cluster expansion: 12 new 32-core prod hosts for payments in July 2026
    for j in range(12):
        hosts.append({"host_id": f"H{103000 + j}", "hostname": f"paydb-prod-{j:03d}", "service": "payments", "environment": "prod",
                      "datacenter": rng.choice(["DUB1", "AMS2"]), "os": "helix-9", "cores": 32,
                      "created_at": datetime(2026, 7, 6) + timedelta(days=j // 4), "decommissioned_at": None})
    H = pd.DataFrame(hosts)
    H["status"] = np.where(H.decommissioned_at.notna(), "decommissioned", "active")

    # ---------------- installs ----------------
    inst = []
    def add_install(h, prod, version, installed):
        inst.append({"install_id": f"I{len(inst) + 1:06d}", "host_id": h.host_id, "product_code": prod, "version": version,
                     "installed_at": installed})
    for h in H.itertuples():
        add_install(h, "ORB", "6.2", max(h.created_at, START - timedelta(days=200)))             # monitoring agent everywhere
        add_install(h, "HLX", h.os.split("-")[1], h.created_at)                                     # OS support subscription
        if h.service in ("payments", "checkout-api", "listings") and (rng.random() < 0.25 or h.hostname.startswith("paydb")):
            add_install(h, "VDB", "12" if rng.random() > 0.15 else "11", h.created_at)
        if h.service in ("analytics", "seller-hub", "search") and rng.random() < 0.35:
            add_install(h, "ATL", "4" if rng.random() < 0.35 else "5", h.created_at)
    I = pd.DataFrame(inst)

    # ---------------- people and named-user assignments ----------------
    people = pd.DataFrame([{"user_id": f"U{20000 + k}", "team": rng.choice(list(set(TEAMS.values()))),
                            "status": "active" if rng.random() > 0.06 else "left"} for k in range(1800)])
    assign = []
    for p in people.itertuples():
        if rng.random() < 0.55:
            assign.append({"assignment_id": f"A{len(assign) + 1:06d}", "user_id": p.user_id, "product_code": "QIDE",
                           "assigned_at": START - timedelta(days=rng.randint(30, 700))})
        assign.append({"assignment_id": f"A{len(assign) + 1:06d}", "user_id": p.user_id, "product_code": "CNF",
                       "assigned_at": START - timedelta(days=rng.randint(30, 700))})
    A = pd.DataFrame(assign).merge(people, on="user_id")

    # ---------------- entitlements (contracts) ----------------
    prods = CFG["products"]
    vdb_cores_pre = I[(I.product_code == "VDB")].merge(H, on="host_id")
    vdb_cores_pre = vdb_cores_pre[vdb_cores_pre.created_at < datetime(2026, 7, 1)]
    ent = [
        ("C-VDB-2025", "VDB", int(np.ceil(vdb_cores_pre[vdb_cores_pre.environment == "prod"].cores.sum() * 0.5 * 1.04 + 0)), "2027-02-28"),
        ("C-ORB-2026", "ORB", 2600, "2027-01-31"),
        ("C-QIDE-2026", "QIDE", 1000, "2027-03-31"),
        ("C-ATL-2025", "ATL", int((I.product_code == "ATL").sum() * 1.02), "2027-05-31"),
        ("C-HLX-2026", "HLX", 2500, "2026-12-31"),
        ("C-CNF-2026", "CNF", 1850, "2027-04-30"),
    ]
    E = pd.DataFrame([{"contract_id": c, "product_code": p, "quantity": q, "metric": prods[p]["metric"],
                       "unit_cost_eur": prods[p]["unit_cost_eur"], "renewal_date": pd.Timestamp(r), "cost_centre": "CC-ENG-PLAT"} for c, p, q, r in ent])

    # ---------------- raw usage telemetry (the "Hadoop" side): daily events per install / user ----------------
    days = pd.date_range(START.date(), END.date(), freq="D")
    ev = []
    ide_inactive = set(A[(A.product_code == "QIDE")].sample(frac=0.31, random_state=4).user_id)
    for a in A.itertuples():
        last_active = END if a.user_id not in ide_inactive or a.product_code != "QIDE" else END - timedelta(days=rng.randint(95, 300))
        if a.status == "left":
            last_active = min(last_active, END - timedelta(days=rng.randint(100, 330)))
        p_use = 0.55 if a.product_code == "QIDE" else 0.35
        use_days = days[(days <= last_active) & (nr.random(len(days)) < p_use) & (days.weekday < 5)]
        for d in use_days[-40:]:                                           # keep the tail: enough for last-used and trend
            ev.append(("user", a.user_id, a.product_code, d, int(nr.integers(5, 240))))
    for r in I.merge(H[["host_id", "status", "decommissioned_at", "environment"]], on="host_id").itertuples():
        if r.product_code not in ("VDB", "ATL"):
            continue
        stop = r.decommissioned_at if r.decommissioned_at is not None and not pd.isna(r.decommissioned_at) else END
        if rng.random() < 0.08:                                              # idle installs nobody uses
            stop = min(stop, END - timedelta(days=rng.randint(100, 300)))
        use_days = days[(days <= stop) & (days >= pd.Timestamp(r.installed_at).normalize())]
        for d in use_days[-30:]:
            ev.append(("host", r.install_id, r.product_code, d, int(nr.integers(100, 5000))))
    U = pd.DataFrame(ev, columns=["subject_type", "subject_id", "product_code", "event_date", "units"])

    # ---------------- problems, changes, incidents ----------------
    problems = [{"problem_id": "PRB0001", "service": "checkout-api", "title": "Memory leak in checkout-api session cache",
                 "root_cause": "Software defect", "opened_at": datetime(2026, 3, 2, 10), "known_error_at": datetime(2026, 5, 12, 9),
                 "fix_change_id": None, "resolved_at": datetime(2026, 9, 15, 18)}]
    for k in range(2, 19):
        o = START + timedelta(days=rng.randint(0, 330))
        problems.append({"problem_id": f"PRB{k:04d}", "service": rng.choice(SERVICES), "title": rng.choice(["Intermittent DNS timeouts", "Certificate rotation gaps",
                         "Queue backlog under peak load", "Disk saturation on log volumes", "Config drift between regions", "Third-party API rate limits"]),
                         "root_cause": rng.choice(["Software defect", "Capacity", "Configuration", "Vendor"]), "opened_at": o,
                         "known_error_at": o + timedelta(days=rng.randint(5, 40)), "fix_change_id": None,
                         "resolved_at": (o + timedelta(days=rng.randint(20, 160))) if rng.random() < 0.7 else None})
    PR = pd.DataFrame(problems)
    PR.loc[PR.resolved_at > END, "resolved_at"] = None

    changes = []
    for k in range(5200):
        t = START + timedelta(minutes=rng.randint(0, int((END - START).total_seconds() // 60)))
        ctype = rng.choices(["standard", "normal", "emergency"], [0.55, 0.37, 0.08])[0]
        svc = rng.choice(SERVICES)
        reviewed = rng.random() < (0.92 if ctype != "emergency" else 0.55)
        size = rng.choices(["small", "medium", "large"], [0.6, 0.3, 0.1])[0]
        p_fail = {"standard": 0.03, "normal": 0.09, "emergency": 0.24}[ctype] * (1.0 if reviewed else 1.9) * {"small": 0.8, "medium": 1.1, "large": 1.8}[size]
        if t.weekday() == 4 and t.hour >= 15:
            p_fail *= 1.5
        failed = rng.random() < min(p_fail, 0.8)
        changes.append({"change_id": f"CHG{100000 + k}", "service": svc, "team": TEAMS[svc], "change_type": ctype, "size": size,
                        "peer_reviewed": reviewed, "planned_start": t, "actual_end": t + timedelta(minutes=rng.randint(10, 240)),
                        "outcome": ("rolled back" if rng.random() < 0.5 else "failed") if failed else "successful"})
    CH = pd.DataFrame(changes)
    PR.loc[PR.problem_id == "PRB0001", "fix_change_id"] = "CHG-FIX-0915"
    CH = pd.concat([CH, pd.DataFrame([{"change_id": "CHG-FIX-0915", "service": "checkout-api", "team": "Checkout", "change_type": "normal",
                                        "size": "medium", "peer_reviewed": True, "planned_start": datetime(2026, 9, 15, 14),
                                        "actual_end": datetime(2026, 9, 15, 16), "outcome": "successful"}])], ignore_index=True)

    inc = []
    def incident(t, svc, prio, host=None, change=None, problem=None, category=None):
        mttr_h = {"P1": 3, "P2": 6, "P3": 40, "P4": 110}[prio] * nr.lognormal(0, 0.6)
        inc.append({"incident_id": f"INC{300000 + len(inc)}", "service": svc, "team": TEAMS[svc], "priority": prio,
                    "category": category or rng.choice(["Application", "Infrastructure", "Database", "Network", "Access"]),
                    "host_id": host, "opened_at": t, "resolved_at": t + timedelta(hours=float(mttr_h)),
                    "caused_by_change": change, "problem_id": problem, "reopened": rng.random() < 0.05})
    # change-caused incidents
    for c in CH[CH.outcome != "successful"].itertuples():
        if rng.random() < 0.55:
            incident(c.actual_end + timedelta(minutes=rng.randint(5, 180)), c.service, rng.choices(["P1", "P2", "P3"], [0.1, 0.4, 0.5])[0],
                     change=c.change_id, category="Change-related")
    # background incidents on hosts; Atlas 4.x (EOS) hosts get extra
    eos_hosts = set(I[(I.product_code == "ATL") & (I.version == "4")].host_id)
    hl = H[H.status == "active"]
    for h in hl.itertuples():
        rate = 1.1 * (2.4 if h.host_id in eos_hosts else 1.0)            # incidents per host-year
        for _ in range(nr.poisson(rate)):
            t = START + timedelta(minutes=rng.randint(0, int((END - START).total_seconds() // 60)))
            incident(t, h.service, rng.choices(["P1", "P2", "P3", "P4"], [0.03, 0.17, 0.5, 0.3])[0], host=h.host_id)
    # checkout-api memory leak: ~2.5 repeat P2s a week from March until the fix
    t = datetime(2026, 3, 2)
    while t < END:
        weekly = 2.5 if t < datetime(2026, 9, 15) else 0.25
        for _ in range(nr.poisson(weekly)):
            ts = t + timedelta(hours=rng.randint(0, 167))
            incident(ts, "checkout-api", "P2", problem="PRB0001" if ts < datetime(2026, 9, 15, 16) else None, category="Application")
        t += timedelta(days=7)
    IN = pd.DataFrame(inc)
    IN = IN[IN.opened_at <= END]
    IN.loc[IN.resolved_at > END, "resolved_at"] = None
    return {"host": H, "software_install": I, "person": people, "user_assignment": A[["assignment_id", "user_id", "product_code", "assigned_at"]],
            "entitlement": E, "usage_event_raw": U, "problem": PR, "change_request": CH, "incident": IN}


def main() -> dict:
    t = build()
    DATA.mkdir(exist_ok=True)
    for k, v in t.items():
        if k == "usage_event_raw":
            continue
        v.to_csv(DATA / f"{k}.csv", index=False, date_format="%Y-%m-%d %H:%M:%S")
    # raw telemetry lands Hive-style: data/raw/usage/dt=YYYY-MM-DD/part-0.parquet
    raw = DATA / "raw" / "usage"
    u = t["usage_event_raw"]
    for d, g in u.groupby(u.event_date.dt.strftime("%Y-%m-%d")):
        p = raw / f"dt={d}"
        p.mkdir(parents=True, exist_ok=True)
        g.drop(columns="event_date").to_parquet(p / "part-0.parquet", index=False)
    print({k: len(v) for k, v in t.items()})
    return t


if __name__ == "__main__":
    main()
