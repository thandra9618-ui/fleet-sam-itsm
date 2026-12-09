-- Analytical views. as_at comes from fleet_param so the whole model can be replayed at any date.

-- 1. Licence consumption per product, by the vendor's metric
CREATE OR REPLACE VIEW v_licence_consumption AS
SELECT p.product_code, p.name, p.metric,
       CASE p.metric
         WHEN 'per_core' THEN SUM(CASE WHEN h.status = 'active' AND (h.environment = 'prod' OR NOT p.free_nonprod)
                                       THEN h.cores * p.core_factor ELSE 0 END)
         WHEN 'per_host' THEN COUNT(*)                                      -- every registered agent / subscription counts
       END                                                    AS consumed,
       SUM(CASE WHEN h.status = 'decommissioned' THEN 1 ELSE 0 END) AS on_decommissioned_hosts,
       SUM(CASE WHEN FIND_IN_SET(i.version, p.eos_versions) > 0 AND h.status = 'active' THEN 1 ELSE 0 END) AS active_on_eos_version
FROM software_install i
JOIN host h    ON h.host_id = i.host_id
JOIN product p ON p.product_code = i.product_code
WHERE p.metric IN ('per_core','per_host')
GROUP BY p.product_code, p.name, p.metric
UNION ALL
SELECT p.product_code, p.name, p.metric, COUNT(*) AS consumed,
       SUM(CASE WHEN pe.status = 'left' THEN 1 ELSE 0 END) AS on_decommissioned_hosts,   -- leavers still holding a seat
       0
FROM user_assignment a
JOIN person pe ON pe.user_id = a.user_id
JOIN product p ON p.product_code = a.product_code
WHERE p.metric = 'named_user'
GROUP BY p.product_code, p.name, p.metric;

-- 2. Last use per subject (user or install)
CREATE OR REPLACE VIEW v_last_used AS
SELECT subject_type, subject_id, product_code, last_used, events_total FROM subject_last_used;

-- 3. Reclaim candidates: seats/agents that can be harvested without impacting anyone
CREATE OR REPLACE VIEW v_reclaim_candidates AS
WITH asat AS (SELECT CAST(value AS DATE) AS d FROM fleet_param WHERE name = 'as_at'),
     unused AS (SELECT CAST(value AS UNSIGNED) AS n FROM fleet_param WHERE name = 'unused_days')
SELECT a.product_code, 'named_user' AS kind, a.user_id AS subject_id, pe.team,
       CASE WHEN pe.status = 'left' THEN 'leaver' ELSE 'inactive' END AS reason,
       lu.last_used, DATEDIFF((SELECT d FROM asat), lu.last_used) AS days_since_use, p.unit_cost_eur
FROM user_assignment a
JOIN person pe ON pe.user_id = a.user_id
JOIN product p ON p.product_code = a.product_code
LEFT JOIN v_last_used lu ON lu.subject_type = 'user' AND lu.subject_id = a.user_id AND lu.product_code = a.product_code
WHERE p.metric = 'named_user'
  AND (pe.status = 'left' OR lu.last_used IS NULL OR DATEDIFF((SELECT d FROM asat), lu.last_used) > (SELECT n FROM unused))
UNION ALL
SELECT i.product_code, 'install', i.install_id, h.service,
       'decommissioned host', NULL, DATEDIFF((SELECT d FROM asat), h.decommissioned_at), p.unit_cost_eur
FROM software_install i JOIN host h ON h.host_id = i.host_id JOIN product p ON p.product_code = i.product_code
WHERE h.status = 'decommissioned' AND p.metric = 'per_host'
UNION ALL
SELECT i.product_code, 'install', i.install_id, h.service,
       'installed, unused', lu.last_used, DATEDIFF((SELECT d FROM asat), lu.last_used), p.unit_cost_eur
FROM software_install i JOIN host h ON h.host_id = i.host_id JOIN product p ON p.product_code = i.product_code
JOIN v_last_used lu ON lu.subject_type = 'host' AND lu.subject_id = i.install_id
WHERE h.status = 'active' AND p.metric = 'per_host'
  AND DATEDIFF((SELECT d FROM asat), lu.last_used) > (SELECT n FROM unused);

-- 4. Effective licence position: entitlement vs consumption, compliance gap and renewal right-size
CREATE OR REPLACE VIEW v_licence_position AS
WITH asat AS (SELECT CAST(value AS DATE) AS d FROM fleet_param WHERE name = 'as_at'),
     buf  AS (SELECT CAST(value AS DECIMAL(5,3)) AS b FROM fleet_param WHERE name = 'renewal_buffer'),
     rc   AS (SELECT product_code, COUNT(*) AS reclaimable FROM v_reclaim_candidates GROUP BY product_code)
SELECT e.contract_id, c.product_code, c.name, c.metric, e.quantity AS entitled, c.consumed,
       e.quantity - c.consumed                                          AS headroom,
       GREATEST(c.consumed - e.quantity, 0)                             AS shortfall,
       GREATEST(c.consumed - e.quantity, 0) * e.unit_cost_eur           AS exposure_eur,
       COALESCE(rc.reclaimable, 0)                                      AS reclaimable,
       CEILING((c.consumed - COALESCE(rc.reclaimable, 0)) * (1 + (SELECT b FROM buf))) AS recommended_qty,
       e.unit_cost_eur, e.renewal_date,
       DATEDIFF(e.renewal_date, (SELECT d FROM asat))                   AS days_to_renewal,
       (e.quantity - CEILING((c.consumed - COALESCE(rc.reclaimable, 0)) * (1 + (SELECT b FROM buf)))) * e.unit_cost_eur
                                                                        AS renewal_delta_eur,  -- +ve = saving, -ve = true-up cost
       c.active_on_eos_version
FROM v_licence_consumption c
JOIN entitlement e ON e.product_code = c.product_code
LEFT JOIN rc ON rc.product_code = c.product_code;

-- 5. Change KPIs per month and type (change failure rate)
CREATE OR REPLACE VIEW v_change_kpis AS
SELECT DATE_FORMAT(planned_start, '%Y-%m') AS month, change_type,
       COUNT(*) AS changes,
       SUM(outcome <> 'successful') AS failed,
       ROUND(100 * SUM(outcome <> 'successful') / COUNT(*), 2) AS change_failure_rate_pct
FROM change_request
GROUP BY DATE_FORMAT(planned_start, '%Y-%m'), change_type;

-- 6. Incident MTTR and SLA by month and priority
CREATE OR REPLACE VIEW v_incident_mttr AS
SELECT DATE_FORMAT(i.opened_at, '%Y-%m') AS month, i.priority,
       COUNT(*) AS incidents,
       ROUND(AVG(TIMESTAMPDIFF(MINUTE, i.opened_at, i.resolved_at)) / 60, 2) AS mttr_hours,
       ROUND(100 * AVG(TIMESTAMPDIFF(MINUTE, i.opened_at, i.resolved_at) / 60 <= s.sla_hours), 1) AS within_sla_pct
FROM incident i
JOIN (SELECT 'P1' AS priority, 4 AS sla_hours UNION ALL SELECT 'P2', 8 UNION ALL SELECT 'P3', 72 UNION ALL SELECT 'P4', 168) s
  ON s.priority = i.priority
WHERE i.resolved_at IS NOT NULL
GROUP BY DATE_FORMAT(i.opened_at, '%Y-%m'), i.priority;

-- 7. Repeat incidents: same service + category within N days of the previous one (LAG window function)
CREATE OR REPLACE VIEW v_repeat_incidents AS
WITH ordered AS (
  SELECT incident_id, service, category, priority, opened_at, problem_id,
         LAG(opened_at) OVER (PARTITION BY service, category ORDER BY opened_at) AS prev_opened_at
  FROM incident
  WHERE category <> 'Change-related'
)
SELECT o.*, TIMESTAMPDIFF(HOUR, prev_opened_at, opened_at) / 24 AS days_since_prev,
       (prev_opened_at IS NOT NULL
        AND TIMESTAMPDIFF(DAY, prev_opened_at, opened_at) <= (SELECT CAST(value AS UNSIGNED) FROM fleet_param WHERE name = 'repeat_incident_days')
        AND priority IN ('P1','P2')) AS is_repeat
FROM ordered o;
