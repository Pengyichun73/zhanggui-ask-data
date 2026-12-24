-- 0020_dynamic_spec_normalization.sql
-- Dynamic product specification extraction & canonical semantic normalization tables.

CREATE TABLE IF NOT EXISTS catalog_canonical_attributes (
    id VARCHAR(64) NOT NULL PRIMARY KEY,
    canonical_key VARCHAR(64) NOT NULL,
    display_label VARCHAR(128) NOT NULL,
    domain VARCHAR(64) NOT NULL,
    value_type VARCHAR(16) NOT NULL DEFAULT 'text',
    canonical_unit VARCHAR(32) NULL,
    display_order INT NOT NULL DEFAULT 100,
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_catalog_canonical_key (canonical_key),
    KEY idx_catalog_canonical_domain (domain, display_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS catalog_attribute_aliases (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    alias_text VARCHAR(128) NOT NULL,
    normalized_alias VARCHAR(128) NOT NULL,
    canonical_key VARCHAR(64) NOT NULL,
    domain VARCHAR(64) NOT NULL,
    source VARCHAR(32) NOT NULL DEFAULT 'builtin',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_catalog_alias_domain (domain, normalized_alias),
    KEY idx_catalog_alias_norm (normalized_alias),
    KEY idx_catalog_alias_canonical (canonical_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Extend catalog_spec_values with canonical normalization provenance columns (idempotent).
SET @col_exists := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catalog_spec_values' AND COLUMN_NAME = 'canonical_key');
SET @sql := IF(@col_exists = 0, 'ALTER TABLE catalog_spec_values ADD COLUMN canonical_key VARCHAR(64) NULL AFTER attribute_id', 'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_exists := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catalog_spec_values' AND COLUMN_NAME = 'raw_key');
SET @sql := IF(@col_exists = 0, 'ALTER TABLE catalog_spec_values ADD COLUMN raw_key VARCHAR(128) NULL AFTER canonical_key', 'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_exists := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catalog_spec_values' AND COLUMN_NAME = 'match_method');
SET @sql := IF(@col_exists = 0, 'ALTER TABLE catalog_spec_values ADD COLUMN match_method VARCHAR(32) NULL AFTER raw_key', 'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_exists := (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'catalog_spec_values' AND COLUMN_NAME = 'confidence');
SET @sql := IF(@col_exists = 0, 'ALTER TABLE catalog_spec_values ADD COLUMN confidence DECIMAL(4,3) NULL AFTER match_method', 'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
