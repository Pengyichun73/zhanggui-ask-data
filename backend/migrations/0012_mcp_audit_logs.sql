-- MCP Stage 6: structured tool invocation audit logs (no raw keys or sensitive argument payloads)
CREATE TABLE IF NOT EXISTS mcp_audit_logs (
    id VARCHAR(32) NOT NULL,
    owner_id VARCHAR(64) NOT NULL,
    credential_id VARCHAR(32) NOT NULL,
    tool_name VARCHAR(80) NOT NULL,
    scope VARCHAR(48) NOT NULL,
    outcome VARCHAR(24) NOT NULL,
    error_code VARCHAR(64) NULL,
    duration_ms DOUBLE NOT NULL DEFAULT 0,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    INDEX ix_mcp_audit_owner_created (owner_id, created_at),
    INDEX ix_mcp_audit_credential_created (credential_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
