# Tableau build guide

`python -m tableau.build_extracts` writes five extracts to `outputs/tableau/`. Each has a single table, `Extract.Extract`.
Open them in Tableau Desktop or Tableau Public (Connect → More → Tableau extract), or use the MySQL connector against the same views for a live connection.

| Extract | Grain | Use |
|---|---|---|
| licence_position.hyper | contract | position table, exposure and savings KPIs |
| reclaim_candidates.hyper | seat / install | reclaim drill-down by product, reason, team |
| change_request.hyper | change | CFR by type, size, review, weekday/hour |
| incident.hyper | incident | MTTR, SLA, repeats, service heatmap |
| kpi_monthly.hyper | month × KPI (long) | trend sheets |

## Sheets for the "Fleet savings & risk" dashboard

1. **KPI tiles**: SUM(renewal_delta_eur) filtered to > 0; SUM(exposure_eur); CFR = SUM(failed) / COUNT(change_id).
2. **Licence position**: product on rows; entitled vs consumed as a bullet chart (entitled = reference line); colour shortfall > 0.
3. **Renewal calendar**: renewal_date (continuous month) × product, size = |renewal_delta_eur|; tooltip with recommended_qty.
4. **Reclaim drill-down**: product → reason → team, with a parameter for `unused_days` (90 by default) applied to days_since_use.
5. **Change failure heatmap**: WEEKDAY(planned_start) × HOUR(planned_start), colour = CFR, filter change_type.
6. **MTTR trend**: MONTH(opened_at) × AVG(hours_to_resolve) by priority, with an SLA reference line per priority.
7. **Repeat incidents**: service × month, SUM(is_repeat), annotated with the PRB0001 fix on 15 Sep 2026.

Dashboard actions: clicking a product on (2) filters (3) and (4). Clicking a service on (7) filters (6).
Publish with an extract refresh scheduled after `bin/nightly_refresh.sh`, or republish from the script's output folder.
