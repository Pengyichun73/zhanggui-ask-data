-- 0019_workspace_intelligence.sql
-- Workspace intelligence: session governance (pin/soft-delete), run feedback,
-- follow-up suggestions + ghost prompt, and implicit workspace telemetry.

SET @col_is_pinned := (
  SELECT COUNT(*) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'platform_sessions' AND COLUMN_NAME = 'is_pinned'
);
SET @sql_is_pinned := IF(@col_is_pinned = 0,
  'ALTER TABLE platform_sessions ADD COLUMN is_pinned TINYINT(1) NOT NULL DEFAULT 0 AFTER state_json',
  'SELECT 1');
PREPARE stmt FROM @sql_is_pinned; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_pinned_at := (
  SELECT COUNT(*) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'platform_sessions' AND COLUMN_NAME = 'pinned_at'
);
SET @sql_pinned_at := IF(@col_pinned_at = 0,
  'ALTER TABLE platform_sessions ADD COLUMN pinned_at DATETIME(6) NULL AFTER is_pinned',
  'SELECT 1');
PREPARE stmt FROM @sql_pinned_at; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_deleted_at := (
  SELECT COUNT(*) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'platform_sessions' AND COLUMN_NAME = 'deleted_at'
);
SET @sql_deleted_at := IF(@col_deleted_at = 0,
  'ALTER TABLE platform_sessions ADD COLUMN deleted_at DATETIME(6) NULL AFTER pinned_at',
  'SELECT 1');
PREPARE stmt FROM @sql_deleted_at; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @idx_pin := (
  SELECT COUNT(*) FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'platform_sessions' AND INDEX_NAME = 'ix_platform_sessions_owner_active_pin'
);
SET @sql_idx_pin := IF(@idx_pin = 0,
  'CREATE INDEX ix_platform_sessions_owner_active_pin ON platform_sessions (owner_id, deleted_at, is_pinned, updated_at, id)',
  'SELECT 1');
PREPARE stmt FROM @sql_idx_pin; EXECUTE stmt; DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS platform_run_feedback (
  id BIGINT NOT NULL AUTO_INCREMENT,
  run_id CHAR(36) NOT NULL,
  session_id CHAR(36) NOT NULL,
  owner_id VARCHAR(191) NOT NULL,
  rating VARCHAR(16) NOT NULL,
  reason_code VARCHAR(48) NULL,
  comment TEXT NULL,
  capability_id VARCHAR(96) NOT NULL,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_run_feedback_run_owner (run_id, owner_id),
  KEY ix_run_feedback_stats (capability_id, rating, created_at),
  CONSTRAINT fk_run_feedback_run FOREIGN KEY (run_id) REFERENCES platform_runs (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS platform_run_suggestions (
  run_id CHAR(36) NOT NULL,
  session_id CHAR(36) NOT NULL,
  owner_id VARCHAR(191) NOT NULL,
  status VARCHAR(24) NOT NULL,
  ghost_prompt VARCHAR(255) NULL,
  follow_ups_json JSON NOT NULL,
  model_name VARCHAR(96) NULL,
  latency_ms INT NULL,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  PRIMARY KEY (run_id),
  KEY ix_run_suggestions_session_created (session_id, created_at),
  CONSTRAINT fk_run_suggestions_run FOREIGN KEY (run_id) REFERENCES platform_runs (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS platform_workspace_telemetry (
  id BIGINT NOT NULL AUTO_INCREMENT,
  owner_id VARCHAR(191) NOT NULL,
  session_id CHAR(36) NULL,
  run_id CHAR(36) NULL,
  event_type VARCHAR(48) NOT NULL,
  payload_json JSON NULL,
  created_at DATETIME(6) NOT NULL,
  PRIMARY KEY (id),
  KEY ix_ws_telemetry_type_created (event_type, created_at),
  KEY ix_ws_telemetry_run (run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
