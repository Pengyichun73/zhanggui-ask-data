# M2 · 独立商品目录实现与待执行事项

日期：2026-12-08。状态：代码与静态校验完成；数据库迁移、导入、真实API及浏览器验收未执行。未提交、推送或部署；M3未开始。

## 1. 本轮契约冻结

新增独立 `catalog/`，不修改既有ProductModel、交易SKU、客户授权、ServiceCase、任务、SSE或取消协议。商品浏览不使用模型／向量库／OCR。

| 模型 | 表 | 关键约束 |
|---|---|---|
| Category | catalog_categories | 父级无环；slug唯一 |
| Product | catalog_products | 归属类目、品牌和名称，非订单商品快照 |
| Sku | catalog_skus | 独立标识、型号、正整数目录版本、出处和可选有许可图片 |
| SpecAttribute | catalog_spec_attributes | number/text/boolean；每类目key唯一，最多50属性 |
| SpecValue | catalog_spec_values | 每SKU／属性唯一；known须有唯一类型值和来源；unknown／not_applicable无确定值 |
| DocumentLink | catalog_document_links | 文档／修订成对；不授予原件访问；每SKU最多50项 |
| LegacySkuLink | catalog_legacy_sku_links | 来源系统＋旧SKU唯一，首版导入仅接受演示映射 |
| ImportBatch | catalog_import_batches | 批次指纹，拒绝同批次不同内容 |

建表文件为 `backend/migrations/0009_catalog.sql`，现有显式migrate命令已追加该文件。表使用MySQL 8的utf8mb4_0900_bin避免目录标识大小写碰撞；关键词搜索对品牌、名称和型号做显式小写匹配。规格文本等值匹配是精确值，不隐含模糊搜索。

没有新增更新／删除／支付／库存接口。首版导入工具是事务内create-only登记，同指纹批次重复调用跳过；已有标识不覆盖，同批次改变内容409。后续维护既有SKU须另外设计有版本控制的更新流程，不能宣称当前已经自动更新catalog_version。

## 2. 只读接口

以下路径以 `/api/v1` 为前缀，均依赖当前身份。公网经 `/backend/api/v1` 和现有Access／受限源站；只在共用routes.mjs中增加四条GET白名单，未开放其余内部接口。

| 路径 | 返回 |
|---|---|
| GET /catalog/categories | items：类目及筛选属性 |
| GET /catalog/skus | items,total,limit,offset；每项含型号、规格摘要、出处、目录版本和资料项数 |
| GET /catalog/skus/{sku_id} | 详情、完整类目规格、来源与历史映射说明 |
| GET /catalog/skus/{sku_id}/documents | 资料元信息，original_available恒为false，不返回文件字节 |

查询参数：q≤200字符，category_id精确匹配一个类目（不自动扩展子类目），limit默认20、1–100，offset为0–1000000；sort仅name_asc/model_asc。未知Query字段被拒绝。

filters为JSON数组，最多10项，无同属性／操作重复。浏览器同时限制完整URL编码查询串不超过8000字符，避免长条件在网关请求行限制前失败：

```json
[{"attribute_id":"monitor-diagonal","operator":"gte","value":"27","unit":"in"}]
```

number支持eq/gte/lte、十进制字符串及完全一致的规范单位；不做不明单位换算。text／boolean只接受同类型eq。带规格筛选必须选择所属类目。所有值使用SQLAlchemy绑定参数和EXISTS，未知规格不匹配为0，字段及排序不接受用户SQL。

缺表明确503 CATALOG_SCHEMA_UNAVAILABLE，连接异常503，数据不符合来源／类型契约时503，不返回伪造空目录；非法条件422，未知商品404。读取不启动任务，不自行建表、导入、重建索引或重试模型。

当前保持API／Worker既有private no-store策略，未引入额外目录缓存，避免把权限拒绝或受限来源投影变成共享缓存。MySQL目录读取在自身事务中显式使用REPEATABLE READ，保证设计上列表、总数和投影共用读取快照；连接归还后由SQLAlchemy恢复其隔离配置，不改全局数据库设置。实际连接行为和分页并发一致性仍需后续运行验收，不能用静态解析代替验证。

## 3. 前端数据路径

App Hash → CatalogView → PlatformApi只读方法 → catalog响应校验 → 卡片／规格／资料组件。保留现有认证重定向、GET超时、同源凭据与错误语义。

- 列表：`#/catalog`；详情：`#/catalog/sku/:id`；M1纯布局：`#/catalog-preview`。
- 类目与列表并行读取；详情与资料元信息并行且分别显示失败，不用资料读取失败遮掉已有详情。
- URL Hash Query是真源；应用筛选重置页码，详情带回列表条件；超出结果范围可主动返回第一页。
- 请求变化或卸载中止旧控制器；迟到响应不覆盖新筛选。没有后台轮询、假成功、演示回退或自动LLM调用。
- 图片仅允许受控 `/catalog-media/` 静态路径并要求许可；当前三份候选均无图片，不冒用商标图／AI生成图。厂商外链只允许审核过的HTTPS域名。
- 原文只有可折叠规格摘录；目录元信息不绕过本人已完成Run及引用授权，不添加PDF iframe。

## 4. 首批候选清单

`backend/resources/catalog/seed-v1.json` 包含3类目、3产品／SKU、9属性／规格项、3资料关联和3旧SKU演示桥接。

| 候选 | 已整理事实 | 保留的未知／边界 |
|---|---|---|
| Tenda AC10 V4.0 | PDF封面的AC1200、Dual Band、MU-MIMO和Gigabit WiFi Router产品标注 | 不由标题推导具体端口数、单终端实际速率；官网链接是厂商首页而非PDF直链 |
| ThinkVision T27i-30 | PDF第27页标称27in、水平1920及垂直1080最大像素 | 不推导刷新率、兼容性或实际配置 |
| ASUS FA507NU | 用户指定型号及厂商支持页、C25276系列资料 | 内存和CPU保持unknown，系列可选接口不归给每个SKU |

七项known、两项unknown。已知规格保存原值、来源标题、PDF内容SHA-256、物理页码和少量对应原文。没有把原始PDF或绝对本机路径加入资源清单。

资料修订来自既有2026-12-05登记记录，只是候选引用。真正执行apply时须重新查询当前发布修订，变化则整批回滚；不能把静态JSON中的confirmed=true当作本轮已核验数据库成功。

历史SKU仍为sku123466／sku123515／sku123529，名称和订单不修改。新目录标识独立，映射继续标为人工演示，不当作真实订单实物证据或客户授权。

## 5. 后续经授权才可执行

默认结构校验命令不会连接数据库；本轮已执行的是此模式：

```powershell
backend\.venv\Scripts\python.exe -m zhanggui.catalog.importing --file backend/resources/catalog/seed-v1.json
```

只有得到后续数据库／发布授权、更新本机镜像且服务器数据隧道就绪后，才考虑以下命令。本轮未执行：

```powershell
$compose = @('compose', '--project-name', 'zhanggui-offline', '--env-file', '.env', '--env-file', '.deploy/public-access/runtime.env', '-f', 'docker-compose.local.yml', '-f', 'docker-compose.public.yml', '--profile', 'ops')
docker @compose run --rm --no-deps migrate
docker @compose run --rm --no-deps migrate python -m zhanggui.catalog.importing --file /app/backend/resources/catalog/seed-v1.json --apply
```

需使用当前项目既有迁移身份，不打印环境值，不沿用其他项目凭据。导入使用专用MySQL命名锁及事务；首次错误停止，不写旧交易表。MySQL DDL可能部分提交，修正失败原因后重跑幂等建表，不通过DROP或删除卷“回滚”。

数据库准备后再授权真实GET、URL恢复、分页、断连、跨身份和浏览器四视口验收；再进入M3。新白名单与前端源码未部署到公网，本机重启旧容器不会更新代码。

## 6. 本轮验证与设计边界

已执行前端类型／构建、Python AST、Node语法及候选清单结构验证；未执行测试、数据库迁移／导入、HTTP接口测验、真实模型／检索、容器启动或部署。

静态证据：9份Python文件AST解析通过；8条MySQL建表语句解析后列集合与ORM完全对应；3个SKU的9项规格通过导入schema校验，7项known摘录逐一匹配本机PDF物理页及文件指纹，2项保持unknown。SQL可解析不代表MySQL已执行成功，历史文档修订仍须apply时重新核对。

新Stitch list/detail各一次请求超时，未重复提交、未换认证。只读恢复接口没有返回新屏幕标识；已知M1屏幕仍可读取。M2沿用M1已经复核的Stitch空间，完成Figma独立增量稿和原生渲染；新M2 Stitch结果未恢复，详见 `design/m2-catalog/README.md`，不能写成全新提案生成成功。

回滚：停用新入口及四条catalog白名单，保留M1预览和旧业务；新增表及资料保留，禁止删旧订单、知识索引或平台任务。本阶段完成的是可准备部署的代码，不是已经在线运行的商品闭环。
