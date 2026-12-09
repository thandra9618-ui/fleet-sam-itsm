# Metric definitions

| Metric | Definition | Source |
|---|---|---|
| Licence consumption | Per vendor metric (README "Licence logic") | `v_licence_consumption` |
| Shortfall / exposure | max(consumed − entitled, 0); × unit cost | `v_licence_position` |
| Reclaimable | Leavers; named users idle > `unused_days`; per-host installs on decommissioned hosts or idle > `unused_days` | `v_reclaim_candidates` |
| Recommended quantity | ceil((consumed − reclaimable) × (1 + `renewal_buffer`)) | `v_licence_position` |
| Renewal impact | (entitled − recommended) × unit cost; negative = true-up | `v_licence_position` |
| Change failure rate | changes with outcome failed or rolled back ÷ all changes, by start month | `v_change_kpis`, `kpi_monthly` |
| MTTR | mean(resolved − opened) in hours, resolved incidents, by open month and priority | `v_incident_mttr` |
| Within SLA | share resolved within P1 4h, P2 8h, P3 72h, P4 168h | `v_incident_mttr` |
| Repeat incident | P1/P2 on the same service + category within `repeat_incident_days` of the previous one (LAG over service, category) | `v_repeat_incidents` |
| Change-caused incidents | incidents with `caused_by_change` set | `kpi_monthly` |

`kpi_monthly` is written by `sp_refresh_kpis(month)`. It is idempotent: it deletes then inserts in one transaction.
