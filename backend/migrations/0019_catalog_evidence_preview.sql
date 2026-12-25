-- 0019_catalog_evidence_preview.sql
-- Dual-track catalog evidence preview: document access_scope + normalized bbox anchors

SET @has_access_scope := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'catalog_document_links'
      AND COLUMN_NAME = 'access_scope'
);
SET @sql_add_access_scope := IF(
    @has_access_scope = 0,
    "ALTER TABLE catalog_document_links ADD COLUMN access_scope VARCHAR(24) NOT NULL DEFAULT 'owner_scoped' COMMENT 'public_catalog | owner_scoped | restricted' AFTER confirmed",
    'SELECT 1'
);
PREPARE stmt FROM @sql_add_access_scope;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @has_sha_idx := (
    SELECT COUNT(*) FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'catalog_document_links'
      AND INDEX_NAME = 'ix_catalog_doc_links_sha256'
);
SET @sql_add_sha_idx := IF(
    @has_sha_idx = 0,
    'ALTER TABLE catalog_document_links ADD INDEX ix_catalog_doc_links_sha256 (source_document_sha256)',
    'SELECT 1'
);
PREPARE stmt FROM @sql_add_sha_idx;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS catalog_spec_evidence_anchors (
    id VARCHAR(64) NOT NULL,
    sku_id VARCHAR(64) NOT NULL,
    attribute_id VARCHAR(64) NOT NULL,
    document_sha256 VARCHAR(64) NOT NULL,
    revision_id VARCHAR(64) NULL,
    page_number INT NOT NULL,
    anchor_mode VARCHAR(16) NOT NULL DEFAULT 'bbox' COMMENT 'bbox | page_text',
    bbox_x1 DECIMAL(7, 6) NULL,
    bbox_y1 DECIMAL(7, 6) NULL,
    bbox_x2 DECIMAL(7, 6) NULL,
    bbox_y2 DECIMAL(7, 6) NULL,
    matched_text VARCHAR(1024) NULL,
    confidence DECIMAL(4, 3) NULL,
    extractor_version VARCHAR(64) NOT NULL DEFAULT 'manual-v1',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY ix_spec_anchor_sku_attr (sku_id, attribute_id, page_number),
    KEY ix_spec_anchor_doc_page (document_sha256, page_number),
    CONSTRAINT fk_spec_anchor_value
        FOREIGN KEY (sku_id, attribute_id)
        REFERENCES catalog_spec_values (sku_id, attribute_id)
        ON DELETE CASCADE,
    CONSTRAINT chk_spec_anchor_page CHECK (page_number >= 1),
    CONSTRAINT chk_spec_anchor_bbox CHECK (
        anchor_mode <> 'bbox' OR (
            bbox_x1 IS NOT NULL AND bbox_y1 IS NOT NULL
            AND bbox_x2 IS NOT NULL AND bbox_y2 IS NOT NULL
            AND bbox_x1 >= 0 AND bbox_y1 >= 0
            AND bbox_x2 <= 1 AND bbox_y2 <= 1
            AND bbox_x1 < bbox_x2 AND bbox_y1 < bbox_y2
        )
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
