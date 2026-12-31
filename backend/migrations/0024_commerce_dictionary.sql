-- 沙箱初始字典沿用第三轮 §2.4 的虚拟地区与第四轮结算图的演示快递。
-- 只初始化空表。已配置的选项和默认项由平台维护，不从客户库读取或覆盖。
SET @commerce_empty_regions = NOT EXISTS (SELECT 1 FROM commerce_regions);

INSERT INTO commerce_regions (province, city, district)
SELECT '演示省', '演示市', '演示区' FROM DUAL
WHERE @commerce_empty_regions;

SET @commerce_empty_carriers = NOT EXISTS (SELECT 1 FROM commerce_carriers);

INSERT INTO commerce_carriers (carrier_name, default_slot)
SELECT '演示快递', 1 FROM DUAL
WHERE @commerce_empty_carriers;
