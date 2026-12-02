CREATE TABLE IF NOT EXISTS knowledge_ingest_documents (
    id VARCHAR(64) NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    title VARCHAR(512) NOT NULL,
    size_bytes BIGINT NOT NULL,
    latest_revision_id VARCHAR(64) NULL,
    published_revision_id VARCHAR(64) NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_knowledge_document_sha256 (sha256),
    KEY ix_knowledge_document_updated (updated_at, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS knowledge_ingest_revisions (
    id VARCHAR(64) NOT NULL,
    document_id VARCHAR(64) NOT NULL,
    pipeline_version VARCHAR(128) NOT NULL,
    collection_name VARCHAR(255) NOT NULL,
    embedding_model VARCHAR(255) NOT NULL,
    vector_mode VARCHAR(32) NOT NULL DEFAULT 'dense-only',
    status VARCHAR(24) NOT NULL DEFAULT 'queued',
    attempts INT NOT NULL DEFAULT 0,
    lease_token BIGINT NOT NULL DEFAULT 0,
    lease_owner VARCHAR(64) NULL,
    lease_expires_at DATETIME NULL,
    next_attempt_at DATETIME NULL,
    error_code VARCHAR(64) NULL,
    page_count INT NOT NULL DEFAULT 0,
    chunk_count INT NOT NULL DEFAULT 0,
    embedded_chunks INT NOT NULL DEFAULT 0,
    indexed_chunks INT NOT NULL DEFAULT 0,
    published_at DATETIME NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    KEY ix_knowledge_revision_queue (status, next_attempt_at, created_at),
    KEY ix_knowledge_revision_lease (status, lease_expires_at),
    KEY ix_knowledge_revision_document (document_id, created_at),
    CONSTRAINT fk_knowledge_revision_document FOREIGN KEY (document_id) REFERENCES knowledge_ingest_documents (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS knowledge_ingest_sources (
    id VARCHAR(64) NOT NULL,
    relative_path TEXT NOT NULL,
    sha256 VARCHAR(64) NULL,
    published_sha256 VARCHAR(64) NULL,
    size_bytes BIGINT NOT NULL,
    mtime_ns BIGINT NOT NULL,
    seen BIGINT NOT NULL,
    stable_since DATETIME NOT NULL,
    first_seen_at DATETIME NOT NULL,
    last_seen_at DATETIME NOT NULL,
    missing_since DATETIME NULL,
    ready BOOLEAN NOT NULL DEFAULT FALSE,
    error_code VARCHAR(64) NULL,
    PRIMARY KEY (id),
    KEY ix_knowledge_source_document (sha256, missing_since),
    KEY ix_knowledge_source_published (published_sha256),
    KEY ix_knowledge_source_seen (seen),
    CONSTRAINT fk_knowledge_source_document FOREIGN KEY (sha256) REFERENCES knowledge_ingest_documents (id),
    CONSTRAINT fk_knowledge_source_published FOREIGN KEY (published_sha256) REFERENCES knowledge_ingest_documents (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS knowledge_ingest_scans (
    id INT NOT NULL,
    generation BIGINT NOT NULL DEFAULT 0,
    lease_owner VARCHAR(64) NULL,
    lease_expires_at DATETIME NULL,
    started_at DATETIME NULL,
    completed_at DATETIME NULL,
    scanned_files INT NOT NULL DEFAULT 0,
    failed_files INT NOT NULL DEFAULT 0,
    error_code VARCHAR(64) NULL,
    worker_heartbeat_at DATETIME NULL,
    actual_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
