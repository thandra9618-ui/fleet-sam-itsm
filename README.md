# Software Asset & Service Management Analytics

MySQL backend, Spark usage pipeline, Tableau extracts and a Flask reporting app for a simulated tech fleet:
2,412 hosts, 6 software contracts, 1,800 users, 5,201 changes and 2,821 incidents (Dec 2025 – Nov 2026).
It answers two questions for a fleet engineering leadership team. **Where can we save money on software, and where are we exposed?**
**Which change and incident patterns are worth fixing?**

All data is synthetic, for a fictional company ("Northwind Commerce"), with known signals built in so every finding can be checked.

## Findings (as at 30 Nov 2026)

| | Finding | Value |
|---|---|---|
| Risk | Vectra DB is **71 cores over entitlement** since 12 × 32-core payments hosts went live in July | **€674.5k** exposure at €9,500/core |
| Savings | Reclaim **968 seats and agents** (291 idle Quill IDE users, 175 leavers, 227 agents on decommissioned hosts, 19 idle Atlas installs), then renew 5 contracts at the right size | **€394k a year** |
| Change | Overall change failure rate 7.5%; emergency 35.2% vs standard 2.8%. Logistic regression: emergency OR 14.7 (10.5–20.5), large change OR 3.4, Friday after 15:00 OR 1.8, peer review OR 0.38 | Peer review on the 159 unreviewed emergency changes ≈ **33 fewer failed changes a year** |
| Problem | checkout-api P2s fell from 2.31 to 0.73 a week after the PRB0001 memory-leak fix (Poisson ITS rate ratio 0.31, 95% CI 0.15–0.66) | ≈ **21 incidents avoided a quarter** |
| Lifecycle | Hosts on end-of-support Atlas 4.x have 2.07× the incident rate of 5.x (1.72–2.50); 555 hosts still on Helix 7 | ≈ **123 excess incidents a year** |
| SLA | P1 and P2 resolved within SLA only 70.8% and 68.5% of the time (MTTR 3.4h and 7.2h) | |

Full write-up for leadership: [docs/findings.md](docs/findings.md).

## Architecture

```
raw telemetry (Hive layout: data/raw/usage/dt=YYYY-MM-DD/*.parquet)
        │  spark/usage_rollup.py  (PySpark: partition discovery, reject bad rows, daily rollup)
        ▼
data/curated/usage_daily (partitioned by month) ──┐
CMDB / SAM / ITSM extracts (data/*.csv) ──────────┤ fleet/db.py (PyMySQL bulk load)
                                                  ▼
                        MySQL 8 `fleet` schema (sql/01_schema.sql)
                        views: licence consumption & position, reclaim candidates,
                               change KPIs, MTTR/SLA, repeat incidents (LAG)  (sql/02_views.sql)
                        procs: sp_refresh_usage_summary, sp_refresh_kpis(month)  (sql/03_procs.sql)
                                                  │
         ┌───────────────────────┬────────────────┼──────────────────────┐
fleet/analytics.py        tableau/build_extracts.py   webapp/ (Flask)      bin/nightly_refresh.sh
logit, Poisson ITS,       .hyper extracts for         pages, JSON API,     cron + flock, logged,
rate ratios → JSON        Tableau dashboards          CSV exports          idempotent steps
```

## Run it

```bash
pip install -r requirements.txt            # Java 11+ needed for PySpark
# MySQL 8 (or MariaDB 10.11) with:  CREATE DATABASE fleet; CREATE USER 'fleet'@'%' IDENTIFIED BY 'fleet'; GRANT ALL ON fleet.* TO 'fleet'@'%';
python -m fleet.pipeline                   # generate data, Spark rollup, load MySQL, KPI snapshots
python -m fleet.analytics                  # models -> outputs/analysis.json
python -m tableau.build_extracts           # outputs/tableau/*.hyper
flask --app webapp.app run --port 5050     # http://localhost:5050
python -m pytest -q                        # 17 tests: generator, SQL, Spark, MySQL integration, Flask
```

Connection settings come from `config/fleet.yaml`, overridable with `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE`.
Production scheduling: `bin/nightly_refresh.sh` via `bin/crontab.txt`. CI runs the full suite against a `mysql:8.0` service container.

## Licence logic

| Metric | Products | Consumption counted |
|---|---|---|
| per core | Vectra DB | active **prod** hosts × cores × 0.5 core factor (non-prod covered by developer licence) |
| per host | Orbit, Atlas, Helix | every registered install, including hosts decommissioned but never deregistered |
| named user | Quill IDE, Conflux | every assigned user, including leavers |

Reclaim candidates: leavers; named users with no use in 90 days; per-host installs on decommissioned hosts; per-host installs unused 90 days.
Recommended renewal quantity = (consumed − reclaimable) × 1.05, rounded up. Policy values live in `config/fleet.yaml` and `fleet_param`.

## Repository

```
config/fleet.yaml        products, licence metrics, prices, policy thresholds
fleet/generate.py        synthetic CMDB, SAM, telemetry and ITSM data with built-in signals
fleet/db.py              DDL runner (handles DELIMITER blocks), bulk loader, query helper
fleet/pipeline.py        end-to-end build
fleet/analytics.py       change-failure logit, problem-fix ITS, EOS rate ratio, licence position
spark/                   PySpark rollup + Hive external-table DDL for the same layout
sql/                     schema, views, stored procedures (MySQL 8 dialect)
webapp/                  Flask app, Jinja templates, server-side SVG charts
tableau/                 Hyper API extract builder
bin/                     nightly_refresh.sh, crontab.txt, export_static.py
docs/                    findings, metric definitions, Tableau build guide, process notes
tests/                   pytest suite
```

## Limits

- Data is simulated. Real SAM data needs normalisation first (publisher/product name matching, editions, licence bundles), which this skips.
- SQL is written for MySQL 8 and tested here on MariaDB 10.11; CI covers MySQL 8.0 proper.
- The Hadoop side is shown through Hive-partitioned parquet, Hive DDL and local-mode Spark, not a running cluster.
- Tableau: the extracts are real `.hyper` files, but the workbook must be built in Tableau Desktop/Public from `docs/tableau_build_guide.md`.
- Effects are associations from observational data (except the planted change-failure drivers). The EOS rate ratio may partly reflect host age or load.
