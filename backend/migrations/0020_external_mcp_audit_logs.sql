CREATE TABLE IF NOT EXISTS external_mcp_audit_logs (
  id CHAR(36) PRIMARY KEY,
  run_id CHAR(36) NULL,
  user_id VARCHAR(128) NOT NULL,
  server_id CHAR(36) NOT NULL,
  server_slug VARCHAR(48) NOT NULL,
  tool_name VARCHAR(128) NOT NULL,
  namespaced_tool VARCHAR(192) NOT NULL,
  outcome VARCHAR(24) NOT NULL,
  duration_ms INT NOT NULL DEFAULT 0,
  error_code VARCHAR(64) NULL,
  args_digest CHAR(64) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_external_mcp_audit_user_time (user_id, created_at),
  KEY ix_external_mcp_audit_server_time (server_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
