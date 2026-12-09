# Process notes (operational excellence)

## Host decommission → licence deregistration gap
**Observed:** all 227 decommissioned hosts still hold an Orbit agent registration and a Helix subscription; 29 also hold an Atlas licence.
**Cause:** the decommission runbook removes the host from DNS, monitoring dashboards and the CMDB status, but has no step for vendor portals.
**Fix:** add a "deregister software" step, with an API call where the vendor has one, and a nightly control. `v_reclaim_candidates` rows with reason "decommissioned host" older than 7 days alert the asset team.
**Control metric:** count of decommissioned-host registrations > 7 days (target 0).

## Leaver → named-user seat gap
**Observed:** 63 Quill IDE and 112 Conflux seats belong to people who have left.
**Fix:** subscribe the SAM process to the HR leaver feed and auto-revoke at the leaving date + 7 days.

## Emergency change policy
**Observed:** 44% of emergency changes (159 of 364) skip peer review; their failure odds are 2.6× those of reviewed changes (1 / 0.38).
**Fix:** require a second approver in the change tool for emergency changes (post-implementation review within 24h is allowed for genuine P1 fixes); report weekly.

## Known-error ageing
**Observed:** PRB0001 sat 126 days between known error and fix.
**Fix:** a known error needs a fix plan within 30 days; report ageing in the monthly problem review.

## Measuring the improvements
Each fix has a before/after metric already in `kpi_monthly` or the views.
For the policy changes, use the same ITS approach as the PRB0001 analysis: a weekly series with a level shift at the policy date.
