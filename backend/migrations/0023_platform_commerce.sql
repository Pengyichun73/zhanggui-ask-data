-- 平台沙箱独立表。保留旧索引和客服库原状，历史归档仅收录人工核实后的脱敏快照。

CREATE TABLE IF NOT EXISTS commerce_rounds (
    round_id VARCHAR(36) NOT NULL,
    current_slot INT NULL,
    created_at DATETIME(6) NOT NULL,
    ended_at DATETIME(6) NULL,
    reset_by VARCHAR(191) NULL,
    PRIMARY KEY (round_id),
    UNIQUE KEY uq_commerce_current (current_slot),
    CONSTRAINT ck_commerce_current CHECK ((current_slot IS NOT NULL AND current_slot = 1 AND ended_at IS NULL) OR (current_slot IS NULL AND ended_at IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS commerce_inventory (
    round_id VARCHAR(36) NOT NULL,
    sku_id VARCHAR(64) NOT NULL,
    on_hand INT NOT NULL,
    locked INT NOT NULL,
    reserved INT NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    PRIMARY KEY (round_id, sku_id),
    CONSTRAINT ck_commerce_balance CHECK (locked >= 0 AND reserved >= 0 AND on_hand >= locked + reserved),
    FOREIGN KEY (round_id) REFERENCES commerce_rounds (round_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS commerce_orders (
    order_id VARCHAR(50) NOT NULL,
    round_id VARCHAR(36) NOT NULL,
    owner_id VARCHAR(191) NOT NULL,
    source_type VARCHAR(32) NOT NULL,
    source_plan_id VARCHAR(64) NULL,
    order_status VARCHAR(32) NOT NULL,
    version INT NOT NULL,
    total_amount DECIMAL(18,2) NOT NULL,
    receiver_summary VARCHAR(255) NOT NULL,
    destination_city VARCHAR(64) NOT NULL,
    carrier_name VARCHAR(32) NOT NULL,
    expires_at DATETIME(6) NULL,
    payment_time DATETIME(6) NULL,
    delivered_time DATETIME(6) NULL,
    complete_time DATETIME(6) NULL,
    cancelled_at DATETIME(6) NULL,
    cancel_reason VARCHAR(64) NULL,
    refund_amount DECIMAL(18,2) NULL,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    PRIMARY KEY (order_id),
    KEY ix_commerce_owner_page (round_id, owner_id, created_at, order_id),
    KEY ix_commerce_page (round_id, created_at, order_id),
    KEY ix_commerce_expiry (round_id, order_status, expires_at, order_id),
    FOREIGN KEY (round_id) REFERENCES commerce_rounds (round_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS commerce_order_lines (
    order_detail_id VARCHAR(50) NOT NULL,
    order_id VARCHAR(50) NOT NULL,
    sku_id VARCHAR(64) NOT NULL,
    snapshot_json JSON NOT NULL,
    quantity INT NOT NULL,
    unit_price DECIMAL(18,2) NOT NULL,
    line_amount DECIMAL(18,2) NOT NULL,
    line_version INT NOT NULL,
    consumed_quantity INT NOT NULL,
    PRIMARY KEY (order_detail_id),
    UNIQUE KEY uq_commerce_order_sku (order_id, sku_id),
    UNIQUE KEY uq_commerce_line_sku (order_detail_id, sku_id),
    CONSTRAINT ck_commerce_quantity CHECK (quantity BETWEEN 1 AND 999 AND consumed_quantity BETWEEN 0 AND quantity),
    FOREIGN KEY (order_id) REFERENCES commerce_orders (order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS commerce_postsales (
    postsale_id VARCHAR(50) NOT NULL,
    order_detail_id VARCHAR(50) NOT NULL,
    active_slot INT NULL,
    postsale_type VARCHAR(32) NOT NULL,
    status VARCHAR(32) NOT NULL,
    version INT NOT NULL,
    quantity INT NOT NULL,
    reason VARCHAR(255) NOT NULL,
    review_note VARCHAR(255) NULL,
    accepted_quantity INT NULL,
    refund_amount DECIMAL(18,2) NULL,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    PRIMARY KEY (postsale_id),
    UNIQUE KEY uq_commerce_active_claim (order_detail_id, active_slot),
    UNIQUE KEY uq_commerce_claim_line (postsale_id, order_detail_id),
    CONSTRAINT ck_commerce_active_claim CHECK (active_slot IS NULL OR active_slot = 1),
    CONSTRAINT ck_commerce_accepted CHECK (quantity > 0 AND (accepted_quantity IS NULL OR accepted_quantity BETWEEN 0 AND quantity)),
    FOREIGN KEY (order_detail_id) REFERENCES commerce_order_lines (order_detail_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS commerce_packages (
    logistics_id VARCHAR(50) NOT NULL,
    order_id VARCHAR(50) NOT NULL,
    postsale_id VARCHAR(50) NULL,
    leg VARCHAR(32) NOT NULL,
    carrier_name VARCHAR(32) NOT NULL,
    stage_index INT NOT NULL,
    anomaly_code VARCHAR(32) NULL,
    anomaly_note VARCHAR(255) NULL,
    nodes_json JSON NOT NULL,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    PRIMARY KEY (logistics_id),
    KEY ix_commerce_packages_order (order_id, leg),
    UNIQUE KEY uq_commerce_claim_leg (postsale_id, leg),
    CONSTRAINT ck_commerce_package_leg CHECK (
        (leg = 'forward' AND postsale_id IS NULL) OR (leg IN ('return', 'replacement') AND postsale_id IS NOT NULL)
    ),
    FOREIGN KEY (order_id) REFERENCES commerce_orders (order_id),
    FOREIGN KEY (postsale_id) REFERENCES commerce_postsales (postsale_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS commerce_operations (
    operation_id VARCHAR(36) NOT NULL,
    round_id VARCHAR(36) NOT NULL,
    actor_id VARCHAR(191) NOT NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    action VARCHAR(64) NOT NULL,
    request_hash VARCHAR(64) NULL,
    outcome VARCHAR(32) NOT NULL,
    order_id VARCHAR(50) NULL,
    order_detail_id VARCHAR(50) NULL,
    postsale_id VARCHAR(50) NULL,
    result_json JSON NULL,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    PRIMARY KEY (operation_id),
    UNIQUE KEY uq_commerce_operation_round (operation_id, round_id),
    CONSTRAINT ck_commerce_outcome CHECK (outcome IN ('in_progress', 'succeeded', 'rejected', 'closed')),
    UNIQUE KEY uq_commerce_operation (round_id, actor_id, idempotency_key),
    KEY ix_commerce_operation_order (round_id, order_id, created_at),
    FOREIGN KEY (round_id) REFERENCES commerce_rounds (round_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS commerce_stock_movements (
    movement_id VARCHAR(36) NOT NULL,
    operation_id VARCHAR(36) NOT NULL,
    round_id VARCHAR(36) NOT NULL,
    sku_id VARCHAR(64) NOT NULL,
    order_detail_id VARCHAR(50) NOT NULL,
    postsale_id VARCHAR(50) NULL,
    on_hand_delta INT NOT NULL,
    locked_delta INT NOT NULL,
    reserved_delta INT NOT NULL,
    created_at DATETIME(6) NOT NULL,
    PRIMARY KEY (movement_id),
    UNIQUE KEY uq_commerce_movement_line (operation_id, order_detail_id),
    KEY ix_commerce_stock_log (round_id, sku_id, created_at),
    KEY ix_commerce_line_log (order_detail_id, created_at),
    FOREIGN KEY (operation_id, round_id) REFERENCES commerce_operations (operation_id, round_id),
    FOREIGN KEY (round_id, sku_id) REFERENCES commerce_inventory (round_id, sku_id),
    FOREIGN KEY (order_detail_id, sku_id) REFERENCES commerce_order_lines (order_detail_id, sku_id),
    FOREIGN KEY (postsale_id, order_detail_id) REFERENCES commerce_postsales (postsale_id, order_detail_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS commerce_archives (
    order_id VARCHAR(50) NOT NULL,
    owner_id VARCHAR(191) NOT NULL,
    order_status VARCHAR(32) NULL,
    created_at DATETIME(6) NULL,
    snapshot_json JSON NOT NULL,
    verified_at DATETIME(6) NOT NULL,
    verified_by VARCHAR(191) NOT NULL,
    PRIMARY KEY (order_id),
    CONSTRAINT ck_commerce_verified_archive CHECK (CHAR_LENGTH(TRIM(verified_by)) > 0 AND CHAR_LENGTH(TRIM(owner_id)) > 0),
    KEY ix_commerce_archive_page (owner_id, created_at, order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS commerce_regions (
    province VARCHAR(64) NOT NULL,
    city VARCHAR(64) NOT NULL,
    district VARCHAR(64) NOT NULL,
    PRIMARY KEY (province, city, district)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS commerce_carriers (
    carrier_name VARCHAR(32) NOT NULL,
    default_slot INT NULL,
    PRIMARY KEY (carrier_name),
    UNIQUE KEY uq_commerce_default_carrier (default_slot),
    CONSTRAINT ck_commerce_default CHECK (default_slot IS NULL OR default_slot = 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- 仅保存独立核实凭据，不从旧索引、标记或客户归属推导、回填。
-- real_order 客户/订单，grant 账号/客户，sku 型号/SKU，manual 型号/文档/修订。
-- 均针对 ecs。复核不能替代原授权、有效映射或发布状态。
CREATE TABLE IF NOT EXISTS commerce_legacy_reviews (
    kind VARCHAR(16) NOT NULL,
    subject_id VARCHAR(191) NOT NULL,
    reference_id VARCHAR(64) NOT NULL,
    revision_id VARCHAR(64) NOT NULL,
    evidence_ref VARCHAR(255) NOT NULL,
    verified_by VARCHAR(191) NOT NULL,
    verified_at DATETIME(6) NOT NULL,
    PRIMARY KEY (kind, subject_id, reference_id, revision_id),
    KEY ix_commerce_review_reference (kind, reference_id),
    CONSTRAINT ck_commerce_review CHECK (
        kind IN ('real_order', 'grant', 'sku', 'manual')
        AND CHAR_LENGTH(TRIM(subject_id)) > 0 AND CHAR_LENGTH(TRIM(reference_id)) > 0
        AND CHAR_LENGTH(TRIM(evidence_ref)) > 0 AND CHAR_LENGTH(TRIM(verified_by)) > 0
        AND ((kind = 'manual' AND CHAR_LENGTH(TRIM(revision_id)) > 0) OR (kind <> 'manual' AND revision_id = ''))
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- 仅在首次建轮时初始化余额。重复运行不得为已有轮次补回丢失的库存。
SET @commerce_initial_round = IF(EXISTS (SELECT 1 FROM commerce_rounds), NULL, UUID());

INSERT INTO commerce_rounds (round_id, current_slot, created_at)
SELECT @commerce_initial_round, 1, UTC_TIMESTAMP(6) FROM DUAL
WHERE @commerce_initial_round IS NOT NULL;

INSERT INTO commerce_inventory (round_id, sku_id, on_hand, locked, reserved, updated_at)
SELECT @commerce_initial_round, s.id, 999, 0, 0, UTC_TIMESTAMP(6)
FROM catalog_skus s WHERE @commerce_initial_round IS NOT NULL;
