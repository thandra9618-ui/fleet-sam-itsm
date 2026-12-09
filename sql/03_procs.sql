-- Rebuild the per-subject usage summary after each usage_daily load
DROP PROCEDURE IF EXISTS sp_refresh_usage_summary;
DELIMITER //
CREATE PROCEDURE sp_refresh_usage_summary()
BEGIN
  START TRANSACTION;
  DELETE FROM subject_last_used;
  INSERT INTO subject_last_used (subject_type, subject_id, product_code, last_used, events_total)
  SELECT subject_type, subject_id, product_code, MAX(usage_date), SUM(events)
  FROM usage_daily GROUP BY subject_type, subject_id, product_code;
  COMMIT;
END //
DELIMITER ;

-- Idempotent month-end KPI snapshot; called by bin/nightly_refresh.sh
DROP PROCEDURE IF EXISTS sp_refresh_kpis;
DELIMITER //
CREATE PROCEDURE sp_refresh_kpis(IN p_month CHAR(7))
BEGIN
  DECLARE v_start DATETIME;
  DECLARE v_end   DATETIME;
  SET v_start = STR_TO_DATE(CONCAT(p_month, '-01'), '%Y-%m-%d');
  SET v_end   = DATE_ADD(v_start, INTERVAL 1 MONTH);

  START TRANSACTION;
  DELETE FROM kpi_monthly WHERE month = p_month;

  INSERT INTO kpi_monthly (month, kpi, value, refreshed_at)
  SELECT p_month, 'change_failure_rate_pct', COALESCE(ROUND(100 * SUM(outcome <> 'successful') / NULLIF(COUNT(*), 0), 2), 0), NOW()
  FROM change_request WHERE planned_start >= v_start AND planned_start < v_end
  UNION ALL
  SELECT p_month, 'changes', COUNT(*), NOW() FROM change_request WHERE planned_start >= v_start AND planned_start < v_end
  UNION ALL
  SELECT p_month, 'emergency_change_share_pct', COALESCE(ROUND(100 * AVG(change_type = 'emergency'), 2), 0), NOW()
  FROM change_request WHERE planned_start >= v_start AND planned_start < v_end
  UNION ALL
  SELECT p_month, 'incidents', COUNT(*), NOW() FROM incident WHERE opened_at >= v_start AND opened_at < v_end
  UNION ALL
  SELECT p_month, CONCAT('mttr_hours_', priority), ROUND(AVG(TIMESTAMPDIFF(MINUTE, opened_at, resolved_at)) / 60, 2), NOW()
  FROM incident WHERE opened_at >= v_start AND opened_at < v_end AND resolved_at IS NOT NULL GROUP BY priority
  UNION ALL
  SELECT p_month, 'repeat_p1p2_incidents', COALESCE(SUM(is_repeat), 0), NOW()
  FROM v_repeat_incidents WHERE opened_at >= v_start AND opened_at < v_end
  UNION ALL
  SELECT p_month, 'change_caused_incidents', COUNT(*), NOW()
  FROM incident WHERE opened_at >= v_start AND opened_at < v_end AND caused_by_change IS NOT NULL;
  COMMIT;
END //
DELIMITER ;
