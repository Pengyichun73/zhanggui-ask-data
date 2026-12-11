CREATE TABLE IF NOT EXISTS admin_role_bindings (
 owner_id VARCHAR(128) NOT NULL, role VARCHAR(32) NOT NULL,
 active BOOLEAN NOT NULL, version INT NOT NULL,
 granted_by VARCHAR(128) NOT NULL, reason VARCHAR(255) NOT NULL,
 created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL,
 PRIMARY KEY(owner_id, role),
 CONSTRAINT ck_admin_role_version CHECK(version >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS ai_mutation_proposals (
 id VARCHAR(32) PRIMARY KEY, owner_id VARCHAR(128) NOT NULL,
 idempotency_key VARCHAR(128) NOT NULL, request_hash VARCHAR(64) NOT NULL,
 command_type VARCHAR(64) NOT NULL, status VARCHAR(24) NOT NULL,
 target_count INT NOT NULL, command_json JSON NOT NULL, preview_json JSON NOT NULL,
 expected_versions_json JSON NOT NULL, result_json JSON NULL,
 version INT NOT NULL, created_at DATETIME NOT NULL, expires_at DATETIME NOT NULL, resolved_at DATETIME NULL,
 UNIQUE KEY uq_ai_proposal_owner_key(owner_id, idempotency_key),
 INDEX ix_ai_proposal_owner_page(owner_id, created_at, id),
 INDEX ix_ai_proposal_pending(status, expires_at, id),
 CONSTRAINT ck_ai_proposal_count CHECK(target_count BETWEEN 1 AND 50),
 CONSTRAINT ck_ai_proposal_version CHECK(version >= 1),
 CONSTRAINT ck_ai_proposal_status CHECK(status IN ('pending','confirmed','rejected','expired','conflicted')),
 CONSTRAINT ck_ai_proposal_expiry CHECK(expires_at > created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS admin_audit_logs (
 id VARCHAR(32) PRIMARY KEY, actor_owner_id VARCHAR(128) NOT NULL,
 action VARCHAR(64) NOT NULL, target_type VARCHAR(32) NOT NULL, target_id VARCHAR(128) NOT NULL,
 command_ref VARCHAR(128) NOT NULL, request_hash VARCHAR(64) NOT NULL,
 summary_json JSON NOT NULL, created_at DATETIME NOT NULL,
 INDEX ix_admin_audit_page(created_at, id),
 INDEX ix_admin_audit_actor_page(actor_owner_id, created_at, id),
 INDEX ix_admin_audit_target_page(target_type, target_id, created_at, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TRIGGER admin_audit_no_update BEFORE UPDATE ON admin_audit_logs FOR EACH ROW
 SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'admin_audit_logs is append only';
CREATE TRIGGER admin_audit_no_delete BEFORE DELETE ON admin_audit_logs FOR EACH ROW
 SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'admin_audit_logs is append only';
