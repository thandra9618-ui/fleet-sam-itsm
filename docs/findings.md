# Fleet software and service management review: November 2026

*Prepared for the fleet engineering leadership team. Synthetic data for a fictional company.*

## Summary

1. **Vectra DB: €674.5k licence exposure; decide before the 28 Feb 2027 renewal.** Production consumption is 1,066 licensed cores against 995 entitled.
   The gap opened in July, when 12 × 32-core payments database hosts went live (+192 licensed cores). Decommissions since then have closed only 24 cores.
   Options: (a) disclose and negotiate the true-up into the renewal, usually cheaper than an audit finding; (b) resize the 12 hosts to 16 cores, which removes 96 licensed cores and clears the gap if the payments team confirms capacity.
2. **€394k a year in renewal savings** by reclaiming 968 seats and agents, then renewing at the right size:

| Contract | Renewal | Reclaim | Renew at (was) | Saving a year |
|---|---|---|---|---|
| Helix Linux Support | 31 Dec 2026 | 227 subscriptions on decommissioned hosts | 2,295 (2,500) | €71,750 |
| Orbit Monitoring | 31 Jan 2027 | 227 agents on decommissioned hosts | 2,295 (2,600) | €54,900 |
| Quill IDE Pro | 31 Mar 2027 | 291 users idle 90+ days, 63 leavers | 672 (1,000) | €163,672 |
| Conflux Wiki | 30 Apr 2027 | 112 leavers | 1,773 (1,850) | €5,544 |
| Atlas Analytics | 31 May 2027 | 29 on decommissioned hosts, 19 unused | 251 (292) | €98,400 |

   Helix renews in 31 days, so deregistering decommissioned hosts there comes first.
   The root cause of the decommissioned-host items is a process gap. Host decommissioning does not trigger agent or subscription deregistration (see process notes).

3. **Emergency changes without peer review are the main source of failed changes.** Change failure rate was 7.5% overall: 2.8% standard, 9.5% normal, 35.2% emergency.
   Holding the other factors fixed (logistic regression on 5,201 changes), the odds of failure are:
   - 14.7× higher for emergency changes and 3.4× for large changes;
   - 1.8× higher for changes starting Friday after 15:00;
   - 0.38× (lower) with peer review.

   159 emergency changes went in unreviewed. The model estimates about 33 fewer failed changes a year if they had been reviewed.
4. **Problem management worked on checkout-api.** The PRB0001 memory-leak fix (15 Sep) cut P2 application incidents from 2.31 to 0.73 a week.
   That is a rate ratio of 0.31 (95% CI 0.15–0.66, p = 0.002), about 21 fewer P2s a quarter. The pre-fix trend was flat (p = 0.70).
   With 11 post-fix weeks, a model that also estimates a slope change is not yet conclusive. Re-run in Q1.
   The 126 days between known error (12 May) and fix are worth reviewing: 47 linked P2s landed in that window.
5. **End-of-support software costs incidents.** The 93 active hosts on Atlas 4.x averaged 2.55 incidents a year, against 1.23 on 5.x.
   That is a rate ratio of 2.07 (95% CI 1.72–2.50), about 123 excess incidents a year. The data is observational, so prioritise these upgrades, but measure the effect after each wave.
   555 hosts also run Helix 7 OS, which is out of support, and 27 Vectra DB installs are on version 11, which has reached end of support.
6. **P1/P2 SLA attainment is low:** 70.8% of P1s are resolved within 4h and 68.5% of P2s within 8h. P1 MTTR is 3.4h, but the tail breaches.

## Recommendations and owners

| # | Action | Owner | When | Measure |
|---|---|---|---|---|
| 1 | Vectra DB: choose true-up or resize; brief procurement | Platform + Procurement | before 31 Jan 2027 | shortfall = 0 at renewal |
| 2 | Deregister agents and subscriptions on 227 decommissioned hosts; add deregistration to the decommission runbook | Infrastructure | before 31 Dec 2026 | decommissioned-host consumption = 0 |
| 3 | Quill IDE: notify 291 idle users, reclaim after 14 days; leaver feed to remove seats automatically | IT Asset Mgmt | Jan 2027 | idle seats < 5% |
| 4 | CAB policy: peer review is mandatory for emergency changes; no large changes Friday after 15:00 | Change Manager | Q1 2027 | emergency CFR < 20% |
| 5 | Upgrade Atlas 4.x hosts in waves; compare incident rates of upgraded vs not-yet-upgraded hosts | Data Platform | Q1–Q2 2027 | rate ratio → 1 |
| 6 | Time-box known errors: a fix plan within 30 days of known-error status | Problem Manager | ongoing | median known-error-to-fix days |

## Method notes

- Licence position comes from MySQL views (`v_licence_position`, `v_reclaim_candidates`), applying each vendor's metric; policy values live in `fleet_param`.
- Change failure model: logit, failed ~ type + size + peer_reviewed + friday_late. Pseudo R² is 0.17, so most change-level variation is unexplained, as expected.
- Problem fix: Poisson GLM on weekly counts, level shift at 15 Sep. Dispersion is 0.89, so the Poisson fit is adequate.
- End of support: incidents per host-year, rate ratio with a log-normal CI and an exact conditional binomial test. Change-caused incidents are excluded.
