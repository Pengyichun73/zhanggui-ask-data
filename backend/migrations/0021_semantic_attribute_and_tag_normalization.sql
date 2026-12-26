-- 0021_semantic_attribute_and_tag_normalization.sql
-- Value synonym normalization & controlled semantic tag taxonomy for dynamic SKU extraction.

CREATE TABLE IF NOT EXISTS catalog_value_synonyms (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    canonical_key VARCHAR(64) NOT NULL,
    raw_value_norm VARCHAR(128) NOT NULL,
    canonical_value VARCHAR(128) NOT NULL,
    source VARCHAR(32) NOT NULL DEFAULT 'builtin',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_catalog_val_syn (canonical_key, raw_value_norm),
    KEY idx_catalog_val_syn_key (canonical_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS catalog_semantic_tags (
    tag_key VARCHAR(64) NOT NULL PRIMARY KEY,
    tag_group VARCHAR(32) NOT NULL,
    display_label VARCHAR(64) NOT NULL,
    synonyms_json JSON NOT NULL,
    domain VARCHAR(64) NOT NULL DEFAULT 'general',
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    KEY idx_catalog_sem_tag_group (tag_group, domain)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS catalog_sku_tags (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    sku_id VARCHAR(64) NOT NULL,
    tag_key VARCHAR(64) NOT NULL,
    source_excerpt VARCHAR(255) NULL,
    match_method VARCHAR(32) NOT NULL DEFAULT 'llm_extract',
    confidence DECIMAL(4,3) NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_catalog_sku_tag (sku_id, tag_key),
    KEY idx_catalog_sku_tags_sku (sku_id),
    KEY idx_catalog_sku_tags_tag (tag_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Seed common material / value synonyms (idempotent)
INSERT IGNORE INTO catalog_value_synonyms (canonical_key, raw_value_norm, canonical_value, source) VALUES
('gear_material', 'nbr', 'NBR（丁腈橡胶）', 'builtin'),
('gear_material', '丁腈橡胶', 'NBR（丁腈橡胶）', 'builtin'),
('gear_material', 'nbr丁腈橡胶', 'NBR（丁腈橡胶）', 'builtin'),
('gear_material', '高密度nbr', 'NBR（丁腈橡胶）', 'builtin'),
('gear_material', '高密度nbr丁腈橡胶', 'NBR（丁腈橡胶）', 'builtin'),
('gear_material', 'tpe', 'TPE（热塑性弹性体）', 'builtin'),
('gear_material', '热塑性弹性体', 'TPE（热塑性弹性体）', 'builtin'),
('gear_material', '天然橡胶', '天然橡胶', 'builtin'),
('gear_material', 'pu天然橡胶', 'PU + 天然橡胶', 'builtin'),
('gear_material', 'eva', 'EVA', 'builtin'),
('gear_material', 'goretex', 'GORE-TEX', 'builtin'),
('gear_material', 'gtx', 'GORE-TEX', 'builtin'),
('midsole_tech', '碳板', '碳纤维推进板', 'builtin'),
('midsole_tech', '全掌碳板', '碳纤维推进板', 'builtin'),
('midsole_tech', '碳纤维板', '碳纤维推进板', 'builtin');

-- Seed controlled semantic tags (idempotent)
INSERT IGNORE INTO catalog_semantic_tags (tag_key, tag_group, display_label, synonyms_json, domain, status) VALUES
('feature:anti_slip', 'feature', '防滑', JSON_ARRAY('防滑', '防滑纹理', '抓地稳固', '止滑', '抓地力强', '耐磨防滑'), 'general', 'active'),
('feature:high_cushion', 'feature', '加厚缓震', JSON_ARRAY('加厚', '回弹缓冲', '缓震出色', '呵护关节', '高弹减震', '护膝护肘', '缓震'), 'general', 'active'),
('feature:portable', 'feature', '轻便易携', JSON_ARRAY('轻便易携', '便携', '方便携带', '随身携带', '轻巧便携', '易于收纳'), 'general', 'active'),
('feature:waterproof', 'feature', '防水防泼', JSON_ARRAY('防水', '防泼水', '拒水', '防雨', '防水透气'), 'general', 'active'),
('feature:breathable', 'feature', '透气排汗', JSON_ARRAY('透气', '排汗', '速干', '吸湿排汗', '清爽透气'), 'general', 'active'),
('feature:lightweight', 'feature', '轻量化', JSON_ARRAY('轻量化', '超轻', '轻盈', '轻量设计', '极轻'), 'general', 'active'),
('feature:wear_resistant', 'feature', '耐磨耐用', JSON_ARRAY('耐磨', '抗撕裂', '经久耐用', '高密度耐磨'), 'general', 'active'),
('feature:ergonomic', 'feature', '人体工学', JSON_ARRAY('人体工学', '护腰', '护颈', '贴合曲线', '久坐不累'), 'general', 'active'),
('scene:yoga', 'scene', '瑜伽', JSON_ARRAY('瑜伽', '普拉提', '冥想', '瑜伽练习'), 'sports', 'active'),
('scene:home_fitness', 'scene', '居家健身', JSON_ARRAY('居家健身', '家用健身', '室内健身', '徒手训练', '核心训练', '平板支撑'), 'sports', 'active'),
('scene:stretching', 'scene', '拉伸恢复', JSON_ARRAY('拉伸', '热身拉伸', '运动恢复', '柔韧训练'), 'sports', 'active'),
('scene:marathon', 'scene', '马拉松竞速', JSON_ARRAY('马拉松', '竞速', '长跑', '路跑', '半马', '全马'), 'sports', 'active'),
('scene:outdoor_hiking', 'scene', '户外徒步', JSON_ARRAY('户外', '徒步', '登山', '露营', '越野'), 'sports', 'active'),
('scene:office', 'scene', '商务办公', JSON_ARRAY('办公', '商务办公', '会议', '政采办公', '文档处理'), 'digital_pc', 'active'),
('scene:gaming', 'scene', '电竞游戏', JSON_ARRAY('电竞', '游戏', '高帧率游戏', '3A大作'), 'digital_pc', 'active'),
('audience:beginner', 'audience', '入门新手', JSON_ARRAY('入门', '新手友好', '初学者', '零基础'), 'general', 'active'),
('audience:professional', 'audience', '专业进阶', JSON_ARRAY('专业级', '进阶训练', '赛事级', '竞赛级'), 'general', 'active'),
('accessory:carry_strap', 'accessory', '含背带', JSON_ARRAY('背带', '绑带', '捆绑带', '含背带', '送背带'), 'general', 'active'),
('accessory:storage_bag', 'accessory', '含收纳网袋', JSON_ARRAY('收纳网袋', '收纳袋', '网袋', '便携袋', '手提袋'), 'general', 'active'),
('accessory:power_adapter', 'accessory', '含电源适配器', JSON_ARRAY('电源适配器', '充电器', '原装适配器', '快充头'), 'digital_pc', 'active');
