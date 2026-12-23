CREATE TABLE IF NOT EXISTS catalog_requirement_rate_limits (
 bucket VARCHAR(128) PRIMARY KEY,
 attempts INT NOT NULL,
 expires_at DATETIME NOT NULL,
 INDEX ix_catalog_requirement_rate_limits_expires_at(expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
