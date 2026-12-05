CREATE TABLE IF NOT EXISTS service_cases (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    session_id CHAR(36) NOT NULL,
    owner_id VARCHAR(191) NOT NULL,
    status VARCHAR(24) NOT NULL,
    version BIGINT NOT NULL,
    context_json JSON NOT NULL,
    answer_run_id VARCHAR(36) NULL,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    UNIQUE KEY uq_service_case_session (session_id),
    KEY ix_service_cases_owner_updated (owner_id, updated_at, id),
    CONSTRAINT fk_service_cases_session FOREIGN KEY (session_id) REFERENCES platform_sessions(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS service_case_events (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    case_id VARCHAR(36) NOT NULL,
    version BIGINT NOT NULL,
    status VARCHAR(24) NOT NULL,
    reason VARCHAR(96) NOT NULL,
    run_id VARCHAR(36) NULL,
    created_at DATETIME(6) NOT NULL,
    UNIQUE KEY uq_service_case_event_version (case_id, version),
    CONSTRAINT fk_service_case_events_case FOREIGN KEY (case_id) REFERENCES service_cases(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS service_case_commands (
    owner_id VARCHAR(191) NOT NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    request_hash CHAR(64) NOT NULL,
    result_json JSON NOT NULL,
    PRIMARY KEY (owner_id, idempotency_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS service_customer_grants (
    owner_id VARCHAR(191) NOT NULL,
    source_system VARCHAR(32) NOT NULL,
    customer_id VARCHAR(50) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    demo BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (owner_id, source_system, customer_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS service_product_models (
    id VARCHAR(64) NOT NULL PRIMARY KEY,
    model_code VARCHAR(191) NOT NULL UNIQUE,
    display_name VARCHAR(255) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS service_sku_models (
    source_system VARCHAR(32) NOT NULL,
    sku_id VARCHAR(50) NOT NULL,
    product_id VARCHAR(64) NOT NULL,
    basis VARCHAR(512) NOT NULL,
    confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (source_system, sku_id),
    CONSTRAINT fk_service_sku_models_product FOREIGN KEY (product_id) REFERENCES service_product_models(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS service_knowledge_applicability (
    product_id VARCHAR(64) NOT NULL,
    document_id VARCHAR(64) NOT NULL,
    revision_id VARCHAR(64) NOT NULL,
    basis VARCHAR(512) NOT NULL,
    confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (product_id, document_id, revision_id),
    CONSTRAINT fk_service_knowledge_product FOREIGN KEY (product_id) REFERENCES service_product_models(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
