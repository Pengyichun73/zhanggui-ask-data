CREATE TABLE IF NOT EXISTS platform_sessions (
    id CHAR(36) NOT NULL,
    owner_id VARCHAR(191) NOT NULL,
    title VARCHAR(255) NOT NULL,
    mode VARCHAR(32) NOT NULL,
    version BIGINT NOT NULL DEFAULT 1,
    state_json JSON NOT NULL,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    KEY ix_platform_sessions_owner_created (owner_id, created_at, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS platform_runs (
    id CHAR(36) NOT NULL,
    owner_id VARCHAR(191) NOT NULL,
    session_id CHAR(36) NOT NULL,
    mode VARCHAR(32) NOT NULL,
    capability_id VARCHAR(96) NOT NULL,
    status VARCHAR(24) NOT NULL,
    input_json JSON NOT NULL,
    result_json JSON NULL,
    error_json JSON NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    attempt INT NOT NULL DEFAULT 0,
    last_event_sequence BIGINT NOT NULL DEFAULT 0,
    lease_owner VARCHAR(128) NULL,
    lease_expires_at DATETIME(6) NULL,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_platform_runs_owner_idempotency (owner_id, idempotency_key),
    KEY ix_platform_runs_owner_created (owner_id, created_at, id),
    KEY ix_platform_runs_queue (status, created_at, id),
    KEY ix_platform_runs_lease (status, lease_expires_at),
    CONSTRAINT fk_platform_runs_session FOREIGN KEY (session_id)
        REFERENCES platform_sessions (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS platform_run_events (
    id BIGINT NOT NULL AUTO_INCREMENT,
    run_id CHAR(36) NOT NULL,
    sequence BIGINT NOT NULL,
    event_type VARCHAR(96) NOT NULL,
    step_id VARCHAR(96) NULL,
    payload_json JSON NOT NULL,
    created_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_platform_run_events_sequence (run_id, sequence),
    KEY ix_platform_run_events_created (run_id, created_at, sequence),
    CONSTRAINT fk_platform_run_events_run FOREIGN KEY (run_id)
        REFERENCES platform_runs (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS platform_messages (
    id CHAR(36) NOT NULL,
    session_id CHAR(36) NOT NULL,
    run_id CHAR(36) NULL,
    role VARCHAR(16) NOT NULL,
    blocks_json JSON NOT NULL,
    created_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    KEY ix_platform_messages_session_created (session_id, created_at, id),
    CONSTRAINT fk_platform_messages_session FOREIGN KEY (session_id)
        REFERENCES platform_sessions (id),
    CONSTRAINT fk_platform_messages_run FOREIGN KEY (run_id)
        REFERENCES platform_runs (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
