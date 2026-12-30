-- 沙箱演示订单与模拟物流轨迹表（平台库）
-- 真实交易/物流/售后记录同步写入 zg_business 原生表，此表仅保存来源方案、RQ2 依据指纹与结构化 5 阶段节点。
CREATE TABLE IF NOT EXISTS commerce_sandbox_orders (
    order_id VARCHAR(50) NOT NULL PRIMARY KEY,
    owner_id VARCHAR(191) NOT NULL,
    customer_id VARCHAR(50) NOT NULL,
    source_type VARCHAR(32) NOT NULL DEFAULT 'sku_detail',
    source_plan_id VARCHAR(64) NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    carrier_name VARCHAR(32) NULL,
    logistics_id VARCHAR(50) NULL,
    stage_index INT NOT NULL DEFAULT 0,
    anomaly_code VARCHAR(32) NULL,
    anomaly_note VARCHAR(255) NULL,
    receiver_summary VARCHAR(255) NOT NULL,
    destination_city VARCHAR(64) NOT NULL,
    nodes_json JSON NOT NULL,
    items_json JSON NOT NULL,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    UNIQUE KEY uq_commerce_sandbox_idem (owner_id, idempotency_key),
    KEY ix_commerce_sandbox_owner_time (owner_id, created_at),
    KEY ix_commerce_sandbox_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
