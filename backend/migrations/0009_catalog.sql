CREATE TABLE IF NOT EXISTS catalog_categories (
 id VARCHAR(64) PRIMARY KEY, parent_id VARCHAR(64) NULL, name VARCHAR(128) NOT NULL, slug VARCHAR(64) NOT NULL UNIQUE,
 CONSTRAINT fk_catalog_category_parent FOREIGN KEY (parent_id) REFERENCES catalog_categories(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS catalog_products (
 id VARCHAR(64) PRIMARY KEY, category_id VARCHAR(64) NOT NULL, brand VARCHAR(128) NOT NULL, name VARCHAR(255) NOT NULL,
 series VARCHAR(128) NULL, description TEXT NOT NULL, INDEX ix_catalog_product_category(category_id),
 CONSTRAINT fk_catalog_product_category FOREIGN KEY(category_id) REFERENCES catalog_categories(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS catalog_skus (
 id VARCHAR(64) PRIMARY KEY, product_id VARCHAR(64) NOT NULL, model_code VARCHAR(191) NOT NULL,
 variant_label VARCHAR(128) NULL, catalog_version INT NOT NULL DEFAULT 1,
 source_title VARCHAR(255) NOT NULL, source_url VARCHAR(2048) NULL, source_note TEXT NOT NULL,
 image_path VARCHAR(255) NULL, image_source_url VARCHAR(2048) NULL, image_license VARCHAR(512) NULL,
 INDEX ix_catalog_sku_product(product_id), INDEX ix_catalog_sku_model(model_code),
 CONSTRAINT ck_catalog_version CHECK(catalog_version >= 1),
 CONSTRAINT fk_catalog_sku_product FOREIGN KEY(product_id) REFERENCES catalog_products(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS catalog_spec_attributes (
 id VARCHAR(64) PRIMARY KEY, category_id VARCHAR(64) NOT NULL, `key` VARCHAR(64) NOT NULL, label VARCHAR(128) NOT NULL,
 value_type VARCHAR(16) NOT NULL, canonical_unit VARCHAR(32) NULL, filterable BOOLEAN NOT NULL DEFAULT TRUE,
 comparable BOOLEAN NOT NULL DEFAULT TRUE, display_order INT NOT NULL DEFAULT 0,
 UNIQUE KEY uq_catalog_attribute_key(category_id, `key`),
 CONSTRAINT ck_catalog_attribute_type CHECK(value_type IN ('number','text','boolean')),
 CONSTRAINT fk_catalog_attribute_category FOREIGN KEY(category_id) REFERENCES catalog_categories(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS catalog_spec_values (
 sku_id VARCHAR(64) NOT NULL, attribute_id VARCHAR(64) NOT NULL, quality VARCHAR(20) NOT NULL,
 numeric_value DECIMAL(24,8) NULL, text_value VARCHAR(255) NULL, boolean_value BOOLEAN NULL,
 raw_value VARCHAR(512) NULL, raw_unit VARCHAR(32) NULL, source_title VARCHAR(255) NULL, source_url VARCHAR(2048) NULL,
 source_document_sha256 VARCHAR(64) NULL, source_excerpt VARCHAR(2048) NULL, page_start INT NULL, page_end INT NULL,
 PRIMARY KEY(sku_id,attribute_id),
 CONSTRAINT ck_catalog_value_quality CHECK(quality IN ('known','unknown','not_applicable')),
 CONSTRAINT ck_catalog_value_presence CHECK(
  (quality='known' AND ((numeric_value IS NOT NULL)+(text_value IS NOT NULL)+(boolean_value IS NOT NULL))=1)
  OR (quality<>'known' AND numeric_value IS NULL AND text_value IS NULL AND boolean_value IS NULL)),
 CONSTRAINT fk_catalog_value_sku FOREIGN KEY(sku_id) REFERENCES catalog_skus(id),
 CONSTRAINT fk_catalog_value_attribute FOREIGN KEY(attribute_id) REFERENCES catalog_spec_attributes(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS catalog_document_links (
 id VARCHAR(64) PRIMARY KEY, sku_id VARCHAR(64) NOT NULL, title VARCHAR(255) NOT NULL,
 document_id VARCHAR(64) NULL, revision_id VARCHAR(64) NULL, source_url VARCHAR(2048) NULL,
 source_document_sha256 VARCHAR(64) NULL, basis VARCHAR(1024) NOT NULL, confirmed BOOLEAN NOT NULL DEFAULT FALSE,
 INDEX ix_catalog_document_sku(sku_id),
 CONSTRAINT ck_catalog_document_pair CHECK((document_id IS NULL AND revision_id IS NULL) OR (document_id IS NOT NULL AND revision_id IS NOT NULL)),
 CONSTRAINT fk_catalog_document_sku FOREIGN KEY(sku_id) REFERENCES catalog_skus(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS catalog_legacy_sku_links (
 source_system VARCHAR(32) NOT NULL, source_sku_id VARCHAR(50) NOT NULL, sku_id VARCHAR(64) NOT NULL,
 basis VARCHAR(1024) NOT NULL, demo_mapping BOOLEAN NOT NULL DEFAULT TRUE,
 PRIMARY KEY(source_system,source_sku_id), INDEX ix_catalog_legacy_sku(sku_id),
 CONSTRAINT fk_catalog_legacy_sku FOREIGN KEY(sku_id) REFERENCES catalog_skus(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS catalog_import_batches (
 id VARCHAR(64) PRIMARY KEY, fingerprint VARCHAR(64) NOT NULL, imported_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
