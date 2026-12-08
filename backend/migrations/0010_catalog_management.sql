CREATE TABLE IF NOT EXISTS catalog_images (
 id VARCHAR(32) PRIMARY KEY, sku_id VARCHAR(64) NOT NULL, sort_order INT NOT NULL,
 object_key VARCHAR(64) NOT NULL UNIQUE, sha256 CHAR(64) NOT NULL, size_bytes INT NOT NULL,
 width INT NOT NULL, height INT NOT NULL, alt VARCHAR(255) NOT NULL,
 source_url VARCHAR(2048) NULL, source_note VARCHAR(1024) NOT NULL, license VARCHAR(512) NOT NULL,
 created_by VARCHAR(128) NOT NULL, created_at DATETIME NOT NULL,
 UNIQUE KEY uq_catalog_image_sku_id(sku_id,id), INDEX ix_catalog_image_order(sku_id,sort_order,id),
 CONSTRAINT fk_catalog_image_sku FOREIGN KEY(sku_id) REFERENCES catalog_skus(id),
 CONSTRAINT ck_catalog_image_dimensions CHECK(width > 0 AND height > 0 AND size_bytes > 0 AND sort_order >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS catalog_galleries (
 sku_id VARCHAR(64) PRIMARY KEY, default_image_id VARCHAR(32) NOT NULL,
 CONSTRAINT fk_catalog_gallery_sku FOREIGN KEY(sku_id) REFERENCES catalog_skus(id),
 CONSTRAINT fk_catalog_gallery_default FOREIGN KEY(sku_id,default_image_id) REFERENCES catalog_images(sku_id,id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS catalog_admin_commands (
 owner_id VARCHAR(128) NOT NULL, idempotency_key VARCHAR(128) NOT NULL,
 operation VARCHAR(64) NOT NULL, request_hash CHAR(64) NOT NULL, result_json JSON NOT NULL,
 created_at DATETIME NOT NULL, PRIMARY KEY(owner_id,idempotency_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
