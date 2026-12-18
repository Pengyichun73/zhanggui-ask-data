CREATE TABLE IF NOT EXISTS app_accounts (
 id VARCHAR(32) PRIMARY KEY,
 username VARCHAR(64) NOT NULL UNIQUE,
 display_name VARCHAR(80) NOT NULL,
 owner_id VARCHAR(128) NOT NULL UNIQUE,
 password_hash VARCHAR(255) NOT NULL,
 active BOOLEAN NOT NULL,
 must_change_password BOOLEAN NOT NULL,
 failed_attempts INT NOT NULL DEFAULT 0,
 locked_until DATETIME NULL,
 created_at DATETIME NOT NULL,
 updated_at DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS app_login_sessions (
 token_digest VARCHAR(64) PRIMARY KEY,
 account_id VARCHAR(32) NOT NULL,
 created_at DATETIME NOT NULL,
 expires_at DATETIME NOT NULL,
 INDEX ix_app_login_sessions_account_id(account_id),
 INDEX ix_app_login_sessions_expires_at(expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS app_auth_locks (id INT PRIMARY KEY) ENGINE=InnoDB;
INSERT IGNORE INTO app_auth_locks(id) VALUES(1);
CREATE TABLE IF NOT EXISTS app_login_throttles (
 bucket VARCHAR(64) PRIMARY KEY,
 window_start DATETIME NOT NULL,
 attempts INT NOT NULL
) ENGINE=InnoDB;
