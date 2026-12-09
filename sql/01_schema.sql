-- Fleet SAM + ITSM schema. Written for MySQL 8.0 (InnoDB, utf8mb4); also runs on MariaDB 10.11.
SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS kpi_monthly, subject_last_used, usage_daily, incident, change_request, problem, entitlement, user_assignment, person,
                     software_install, product, host, fleet_param;
SET FOREIGN_KEY_CHECKS = 1;

CREATE TABLE fleet_param (
  name  VARCHAR(40) PRIMARY KEY,
  value VARCHAR(80) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE host (
  host_id           CHAR(7)      PRIMARY KEY,
  hostname          VARCHAR(40)  NOT NULL UNIQUE,
  service           VARCHAR(30)  NOT NULL,
  environment       ENUM('prod','nonprod') NOT NULL,
  datacenter        CHAR(4)      NOT NULL,
  os                VARCHAR(12)  NOT NULL,
  cores             SMALLINT     NOT NULL,
  created_at        DATETIME     NOT NULL,
  decommissioned_at DATETIME     NULL,
  status            ENUM('active','decommissioned') NOT NULL,
  KEY ix_host_service (service, environment, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE product (
  product_code   VARCHAR(6)  PRIMARY KEY,
  name           VARCHAR(60) NOT NULL,
  vendor         VARCHAR(40) NOT NULL,
  metric         ENUM('per_core','per_host','named_user') NOT NULL,
  core_factor    DECIMAL(4,2) NOT NULL DEFAULT 1.00,
  unit_cost_eur  DECIMAL(10,2) NOT NULL,
  free_nonprod   BOOLEAN NOT NULL DEFAULT FALSE,
  eos_versions   VARCHAR(40) NOT NULL DEFAULT ''          -- comma list, used with FIND_IN_SET
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE software_install (
  install_id    CHAR(7)    PRIMARY KEY,
  host_id       CHAR(7)    NOT NULL,
  product_code  VARCHAR(6) NOT NULL,
  version       VARCHAR(8) NOT NULL,
  installed_at  DATETIME   NOT NULL,
  CONSTRAINT fk_inst_host FOREIGN KEY (host_id) REFERENCES host(host_id),
  CONSTRAINT fk_inst_prod FOREIGN KEY (product_code) REFERENCES product(product_code),
  KEY ix_inst_prod (product_code, version)
) ENGINE=InnoDB;

CREATE TABLE person (
  user_id CHAR(6) PRIMARY KEY,
  team    VARCHAR(20) NOT NULL,
  status  ENUM('active','left') NOT NULL
) ENGINE=InnoDB;

CREATE TABLE user_assignment (
  assignment_id CHAR(7)    PRIMARY KEY,
  user_id       CHAR(6)    NOT NULL,
  product_code  VARCHAR(6) NOT NULL,
  assigned_at   DATETIME   NOT NULL,
  CONSTRAINT fk_asg_user FOREIGN KEY (user_id) REFERENCES person(user_id),
  CONSTRAINT fk_asg_prod FOREIGN KEY (product_code) REFERENCES product(product_code),
  UNIQUE KEY uq_asg (user_id, product_code)
) ENGINE=InnoDB;

CREATE TABLE entitlement (
  contract_id    VARCHAR(12) PRIMARY KEY,
  product_code   VARCHAR(6)  NOT NULL,
  quantity       INT         NOT NULL,
  metric         VARCHAR(12) NOT NULL,
  unit_cost_eur  DECIMAL(10,2) NOT NULL,
  renewal_date   DATE        NOT NULL,
  cost_centre    VARCHAR(12) NOT NULL,
  CONSTRAINT fk_ent_prod FOREIGN KEY (product_code) REFERENCES product(product_code)
) ENGINE=InnoDB;

-- Daily usage, aggregated from raw Hive-partitioned telemetry by spark/usage_rollup.py
CREATE TABLE usage_daily (
  subject_type ENUM('user','host') NOT NULL,
  subject_id   CHAR(7)    NOT NULL,      -- user_id for named-user products, install_id for server products
  product_code VARCHAR(6) NOT NULL,
  usage_date   DATE       NOT NULL,
  events       INT        NOT NULL,
  units        BIGINT     NOT NULL,
  PRIMARY KEY (subject_type, subject_id, product_code, usage_date),
  KEY ix_usage_prod_date (product_code, usage_date)
) ENGINE=InnoDB;

-- Summary of usage_daily per subject, rebuilt by sp_refresh_usage_summary (keyed, so reclaim joins are indexed)
CREATE TABLE subject_last_used (
  subject_type ENUM('user','host') NOT NULL,
  subject_id   CHAR(7)    NOT NULL,
  product_code VARCHAR(6) NOT NULL,
  last_used    DATE       NOT NULL,
  events_total INT        NOT NULL,
  PRIMARY KEY (subject_type, subject_id, product_code)
) ENGINE=InnoDB;

CREATE TABLE problem (
  problem_id     CHAR(7)     PRIMARY KEY,
  service        VARCHAR(30) NOT NULL,
  title          VARCHAR(80) NOT NULL,
  root_cause     VARCHAR(30) NOT NULL,
  opened_at      DATETIME    NOT NULL,
  known_error_at DATETIME    NULL,
  fix_change_id  VARCHAR(14) NULL,
  resolved_at    DATETIME    NULL
) ENGINE=InnoDB;

CREATE TABLE change_request (
  change_id      VARCHAR(14) PRIMARY KEY,
  service        VARCHAR(30) NOT NULL,
  team           VARCHAR(20) NOT NULL,
  change_type    ENUM('standard','normal','emergency') NOT NULL,
  size           ENUM('small','medium','large') NOT NULL,
  peer_reviewed  BOOLEAN     NOT NULL,
  planned_start  DATETIME    NOT NULL,
  actual_end     DATETIME    NOT NULL,
  outcome        ENUM('successful','failed','rolled back') NOT NULL,
  KEY ix_chg_start (planned_start),
  KEY ix_chg_service (service, planned_start)
) ENGINE=InnoDB;

CREATE TABLE incident (
  incident_id      CHAR(9)     PRIMARY KEY,
  service          VARCHAR(30) NOT NULL,
  team             VARCHAR(20) NOT NULL,
  priority         ENUM('P1','P2','P3','P4') NOT NULL,
  category         VARCHAR(20) NOT NULL,
  host_id          CHAR(7)     NULL,
  opened_at        DATETIME    NOT NULL,
  resolved_at      DATETIME    NULL,
  caused_by_change VARCHAR(14) NULL,
  problem_id       CHAR(7)     NULL,
  reopened         BOOLEAN     NOT NULL,
  CONSTRAINT fk_inc_host FOREIGN KEY (host_id) REFERENCES host(host_id),
  CONSTRAINT fk_inc_chg  FOREIGN KEY (caused_by_change) REFERENCES change_request(change_id),
  CONSTRAINT fk_inc_prb  FOREIGN KEY (problem_id) REFERENCES problem(problem_id),
  KEY ix_inc_service (service, category, opened_at),
  KEY ix_inc_opened (opened_at)
) ENGINE=InnoDB;

-- Month-end KPI snapshot written by sp_refresh_kpis (nightly via cron, idempotent per month)
CREATE TABLE kpi_monthly (
  month            CHAR(7)  NOT NULL,
  kpi              VARCHAR(40) NOT NULL,
  value            DECIMAL(14,2) NOT NULL,
  refreshed_at     DATETIME NOT NULL,
  PRIMARY KEY (month, kpi)
) ENGINE=InnoDB;
