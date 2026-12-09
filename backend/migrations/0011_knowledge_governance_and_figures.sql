CREATE TABLE IF NOT EXISTS knowledge_document_relations (
    id VARCHAR(64) PRIMARY KEY,
    source_doc_id VARCHAR(64) NOT NULL,
    target_doc_id VARCHAR(64) NOT NULL,
    relation_type VARCHAR(24) NOT NULL,
    priority INT NOT NULL,
    effective_scope VARCHAR(255) NULL,
    summary VARCHAR(512) NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    created_by VARCHAR(64) NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    UNIQUE KEY uq_kb_rel_pair (source_doc_id, target_doc_id, relation_type),
    KEY ix_kb_rel_target_active (target_doc_id, status, relation_type, priority),
    KEY ix_kb_rel_source_active (source_doc_id, status),
    CONSTRAINT fk_kb_rel_source FOREIGN KEY (source_doc_id) REFERENCES knowledge_ingest_documents(id),
    CONSTRAINT fk_kb_rel_target FOREIGN KEY (target_doc_id) REFERENCES knowledge_ingest_documents(id),
    CONSTRAINT chk_kb_rel_no_self CHECK (source_doc_id <> target_doc_id),
    CONSTRAINT chk_kb_rel_type CHECK (relation_type IN ('supplements','errata','supersedes')),
    CONSTRAINT chk_kb_rel_status CHECK (status IN ('active','revoked'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS knowledge_figure_assets (
    id VARCHAR(64) PRIMARY KEY,
    document_id VARCHAR(64) NOT NULL,
    revision_id VARCHAR(64) NOT NULL,
    page_number INT NOT NULL,
    figure_index INT NOT NULL DEFAULT 1,
    caption VARCHAR(512) NOT NULL,
    minio_bucket VARCHAR(128) NOT NULL,
    minio_object_key VARCHAR(512) NOT NULL,
    mime_type VARCHAR(64) NOT NULL DEFAULT 'image/png',
    width INT NULL,
    height INT NULL,
    sha256 VARCHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    created_at DATETIME NOT NULL,
    UNIQUE KEY uq_kb_fig_rev_page_idx (revision_id, page_number, figure_index),
    KEY ix_kb_fig_doc_page (document_id, revision_id, page_number, status),
    CONSTRAINT fk_kb_fig_doc FOREIGN KEY (document_id) REFERENCES knowledge_ingest_documents(id),
    CONSTRAINT fk_kb_fig_rev FOREIGN KEY (revision_id) REFERENCES knowledge_ingest_revisions(id),
    CONSTRAINT chk_kb_fig_page CHECK (page_number >= 1 AND figure_index >= 1),
    CONSTRAINT chk_kb_fig_status CHECK (status IN ('active','archived'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS knowledge_upload_jobs (
    id VARCHAR(64) PRIMARY KEY,
    upload_mode VARCHAR(16) NOT NULL,
    filename VARCHAR(512) NOT NULL,
    content_sha256 VARCHAR(64) NOT NULL,
    size_bytes BIGINT NOT NULL,
    local_raw_key VARCHAR(512) NULL,
    target_source_id VARCHAR(64) NULL,
    target_doc_id VARCHAR(64) NULL,
    relation_type VARCHAR(24) NULL,
    effective_scope VARCHAR(255) NULL,
    summary VARCHAR(512) NULL,
    linked_sku_id VARCHAR(64) NULL,
    deduplicated BOOLEAN NOT NULL DEFAULT FALSE,
    result_doc_id VARCHAR(64) NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'accepted',
    error_code VARCHAR(64) NULL,
    created_by VARCHAR(64) NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    KEY ix_kb_upload_sha256 (content_sha256),
    KEY ix_kb_upload_status (status, created_at),
    CONSTRAINT fk_kb_upload_target FOREIGN KEY (target_doc_id) REFERENCES knowledge_ingest_documents(id),
    CONSTRAINT fk_kb_upload_source FOREIGN KEY (target_source_id) REFERENCES knowledge_ingest_sources(id),
    CONSTRAINT fk_kb_upload_result FOREIGN KEY (result_doc_id) REFERENCES knowledge_ingest_documents(id),
    CONSTRAINT fk_kb_upload_sku FOREIGN KEY (linked_sku_id) REFERENCES catalog_skus(id),
    CONSTRAINT chk_kb_upload_status CHECK (status IN ('accepted','deduplicated','queued','published','failed')),
    CONSTRAINT chk_kb_upload_mode CHECK (
        (upload_mode = 'new' AND target_doc_id IS NULL AND target_source_id IS NULL AND relation_type IS NULL) OR
        (upload_mode = 'supplement' AND target_source_id IS NULL AND target_doc_id IS NOT NULL AND relation_type IS NOT NULL AND relation_type IN ('supplements','errata')) OR
        (upload_mode = 'supersede' AND target_source_id IS NOT NULL AND target_doc_id IS NOT NULL AND relation_type IS NOT NULL AND relation_type = 'supersedes')
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
