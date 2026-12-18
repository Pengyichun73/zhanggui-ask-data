CREATE TABLE IF NOT EXISTS mcp_api_keys (
    id VARCHAR(32) NOT NULL PRIMARY KEY,
    owner_id VARCHAR(64) NOT NULL,
    label VARCHAR(80) NOT NULL,
    key_prefix VARCHAR(20) NOT NULL,
    key_digest VARCHAR(64) NOT NULL,
    scopes JSON NOT NULL,
    created_at DATETIME NOT NULL,
    expires_at DATETIME NOT NULL,
    revoked_at DATETIME NULL,
    last_used_at DATETIME NULL,
    UNIQUE KEY uq_mcp_key_digest (key_digest),
    KEY ix_mcp_key_owner_validity (owner_id, revoked_at, expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
