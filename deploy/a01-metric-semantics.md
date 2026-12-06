# A01：真实指标口径与数据域基线

日期：2026-12-06。状态：代码完成待运行验证。

本阶段只读取工作区 Schema、资源、迁移及代码；未启动容器或服务，没有查询真实数据库、调用模型、运行测试、修正线上 meta 或重建 Milvus/ES 索引。以下“支持”指字段和源码能支撑的本地公式，不表示已执行或已经形成可展示 KPI。

## 1. 唯一口径入口

`backend/resources/analytics/meta_config.yaml` 保留原 5 张表、24 列与 GMV/AOV 两个指标标识，增加 `semantic_policy`，作为本地批准公式、粒度、单位、时间及空值语义的唯一入口。没有新增数据表或业务字段。

`analytics/metric_policy.py` 懒加载并缓存本地配置，通过现有 Pydantic 校验结构、列引用和本地指标定义一致性。导入模块不读配置、不建客户端。部署修改配置后需要正常重启 API/Worker 以刷新进程缓存，不新增热更新器。

Worker 的 `nodes.render_schema` 和只读 `/analytics/schema-context` 共用该口径。已选中的已知指标如果 relevant_columns 与本地定义不同，或 AOV 仍带“平均单价”歧义别名，返回 `METRIC_DEFINITION_CONFLICT`，不悄悄覆盖数据库。未选中的召回候选不因为该检查提前阻断查询；未知指标仍按原元数据展示，不自动映射成批准指标。

生成与纠错都使用同一口径；纠错补上日期信息，避免修 SQL 时丢掉“去年”等时间条件。仓储现有 today 查询保留原字段，追加数据库 session_time_zone/system_time_zone，仅用作日期推算上下文，不把主机或用户时区默认为数据库时区。

这是元数据冲突检查与提示词约束，**不是完整 SQL 语义证明器**；没有修改 SQL 守卫、执行预算、数据库账号权限或用户授权逻辑。模型是否始终选择正确公式、分母和 JOIN，仍需后续运行验收。A02 才处理结果列类型、可选 metric/chart 契约及展示适配，本阶段没有将模型生成表格自动认定为 KPI。

## 2. DW 粒度、字段和关联

证据为归档 `backend/docs/db-schema/mysql/dw.sql` 与迁移 `backend/migrations/0005_analytics_dw_data.sql`，不是线上 SHOW CREATE TABLE。

| 表 | 主键 | 现有字段与用途 |
| --- | --- | --- |
| fact_order | order_id：varchar(30)，非空 | customer_id/product_id/region_id：varchar(20)，date_id/order_quantity：int，order_amount：float；主键外均可空 |
| dim_customer | customer_id：varchar(20) | customer_name、gender、member_level；只作为客户维度，不等于新增客户或活跃用户事实 |
| dim_product | product_id：varchar(20) | product_name、category、brand；没有采购成本或毛利字段 |
| dim_region | region_id：varchar(20) | province、region_name、country；不是客服收货地址表 |
| dim_date | date_id：int | year、quarter、month、day；date_id 格式 yyyyMMdd，quarter 是 Q1 等字符串 |

事实粒度是一条主键订单记录，最多一个商品标识（可空），**不是通用商城的多商品订单行表**。同一 order_id 不能重复，但没有完整事实外键约束或非空保障，不据此宣称数据质量完整。

四条逻辑多对一关联分别为 fact_order.customer_id/product_id/region_id/date_id → 对应维表同名主键。维表主键可防止正常关联复制事实行；事实外键可空或缺对应维度，保留总体时不能无条件 INNER JOIN 后丢行。按用户明确的时间/维度筛选可以收窄范围，但不能额外猜测状态、默认维度值或映射。

## 3. 本轮锁定的 5 项公式

所有定义均作用于用户明确筛选后的 fact_order 全范围，不能先截取明细前 N 行再聚合。不足 6 项也不补造指标。

| 标识 | 可读名称 | 公式 | 单位与缺失语义 | 登记边界 |
| --- | --- | --- | --- | --- |
| GMV | 订单金额合计（数仓口径） | SUM(fact_order.order_amount) | 币种未声明；忽略 NULL，空集合或全部缺失为 NULL | 归档 meta 已有标识；本地 description 本轮澄清，线上状态未查 |
| AOV | 有效金额订单均额（数仓口径） | AVG(fact_order.order_amount) | 币种未声明；只按非 NULL 金额订单平均，无有效金额为 NULL | 归档 meta 有已知错误，已有独立修正 SQL；本轮没有执行 |
| ORDER_COUNT | 订单记录数 | COUNT(*) | 笔；无匹配记录为 0，不等于已支付订单数 | 仅本地候选公式，未登记 meta/索引 |
| ORDER_QUANTITY | 购买数量合计（原始计数） | SUM(fact_order.order_quantity) | 原始计数单位未声明；忽略 NULL，空集合/全缺失为 NULL | 仅本地候选公式，不能换算包装规格或统一实物件数 |
| ORDER_CUSTOMERS | 下单客户标识数 | COUNT(DISTINCT fact_order.customer_id) | 个客户标识；忽略 NULL，空集合为 0 | 仅本地候选公式，不是客户维表总人数/新增客户数 |

AOV 等价于 `SUM(order_amount) / NULLIF(COUNT(order_amount), 0)`。不能使用 order_quantity，不能把“平均单价”当 AOV，也不能在金额缺失时用 COUNT(*) 作分母或先补零再平均。该定义服从当前可空列的 SQL 语义；如果未来业务要“包含缺失金额的全部订单均额”，需单独确认缺失处理，不静默变更。

order_amount 是 FLOAT，不能对计算结果宣称精确到分。没有为显示统一做 DECIMAL 转换、四舍五入或固定货币符号，也没有修改原始 DDL。将来 A02/A03 需要保留精度与单位未知提示，不能靠前端格式化把近似值包装成财务真值。

## 4. 时间口径

- DW 日期仅来自 fact_order.date_id 与 dim_date，不是 payment_time/delivered_time/refund_time。不同时间轴不能互换。
- 跨年按月/季度分组需要 year；明确限定单一年份时可只按 month 或 quarter。不能把 2024 年 1 月与 2025 年 1 月混成同一个月。
- “去年”等相对时间依据数据库日期与时区；不写死当前年或当前机器日期，不擅自改成归档样例年份。
- 归档事实 INSERT 记录为 115 条，date_id 范围 20250101–20250331；这只是归档样例覆盖，不代表线上当前数据量，也不是运行时间筛选的默认回退范围。没有计算并发布这些样例的金额 KPI。
- 维度时间属性可空且没有一致性 CHECK；date_id 与 year/month/day 的一致性仍待真实数据质量验收，不能把 DDL 推断成已完成验收。

## 5. ECS 与 DW 严格分域

客服域依据 `backend/docs/db-schema/mysql/customer_ecs_schema.sql`；`0003_customer_schema.sql` 的历史目标名是 zg_business，现行客服代码通过独立 customer_dsn 连接。这里只把该业务域称为 ECS，不通过本轮静态盘点断言线上 schema 名或迁移状态。

| ECS 对象 | 粒度、字段及关联 | 本期为什么不纳入 DW 指标 |
| --- | --- | --- |
| order_info | order_id 主键；user_id、order_status；create_time/payment_time/delivered_time/complete_time 为不同时间轴 | 不与 fact_order.order_id/customer_id 建立同一身份假设 |
| order_detail | order_detail_id 主键；order_id → order_info、sku_id → sku_info；sku_count、total_amount/discount_amount/final_amount | 一单多行；final_amount 为 decimal(10,2)，不能与 DW FLOAT 金额合计；字段注释“实付”不能替代支付状态核验 |
| postsale | postsale_id 主键；order_detail_id → order_detail；refund_amount、postsale_type/status、create_time/complete_time | 同订单/订单行可能有多个售后记录；无批准的成功退款状态与结算时间规则，不直接求和成退款金额或退款率 |
| order_logistics / logistics | 订单与物流关联表及物流记录，另有 postsale_logistics | 一对多关联会复制订单行，不能 JOIN 后 COUNT(*) 当订单数或把退换货物流当发货完成率 |
| 当前客服仓储 | owner 对应授权客户/订单读取；list_orders 排除已取消、含状态条件并有限制条数 | 是业务查询结果，不是全量经营分析。不能拿最多最近 10 单作“全站订单总量” |

ECS 字段可供将来专门设计授权范围内的经营指标，但必须先确认状态、时间、去重粒度、退款结算、币种与授权规则，再单独实现只读查询；本轮不新增 ECS 聚合接口。

本期不支持：已支付 GMV、净收入、利润/毛利率、退款率、售后率、保修率、新客数或跨 DW/ECS 的统一经营指标。不是这些字段永远不能建设，而是现有 DW 无字段或缺已确认业务口径。

## 6. 本地资源、归档 meta 与线上状态差异

| 项目 | 归档/迁移中的状态 | 本地资源/代码 | 本轮实际动作 |
| --- | --- | --- | --- |
| 表/列 | 5 表、24 列 | 本地 YAML 的表列名与 DW DDL 一致 | 仅静态比较，未核对线上类型/完整性 |
| GMV | amount 列正确；描述称所有订单成交金额总和 | 公式仍 SUM(amount)，描述明确无支付/退款/币种承诺 | 只改本地描述与提示词，没更新数据库或索引 |
| AOV | metric_info.relevant_columns 与 column_metric 原关联 order_quantity；别名含平均单价 | 本地关联 amount 且无平均单价；批准公式 AVG(amount) | 保留现有 `analytics_meta/0002_correct_aov.sql`，没有执行、改写或假定其已应用 |
| 新候选 3 项 | 原归档无相应 metric_info / column_metric | 仅本地 semantic_policy 定义 | 没有新增 INSERT、迁移、索引点或对外 KPI |
| 检索索引 | 可能仍有旧描述/别名，在线状态未知 | indexing.py 从数据库 meta 读取，**不读取该 YAML 来自动修库或同步** | 未调用 indexing，不做隐性向量化；YAML 修改不等于 Milvus/ES 更新 |

实际运行仍以 meta 仓储读取为元数据来源。`/analytics/metrics` 保留原响应，不伪装成本地候选清单；`/analytics/schema-context` 和 Worker 在使用已知冲突口径时会明确拒绝。字段“收入”等历史别名只可作为检索线索，不能证明净收入或币种。

已有修正 SQL 仅处理已知 AOV 列/别名关系，没有替新候选登记，也没有同步本轮新增的保守描述。如果后续要实施数据对齐，需另行授权备份、读取实际 meta、审阅差异、执行必要修正，随后再决定是否显式重建向量/ES；不能为本次静态验收直接运行旧建库 SQL（其中存在 DROP TABLE）。

## 2026-12-07 个人测试项目指标审定

用户已将本项目指标审定交由实现方处理。依据现有 DW 一行一订单粒度，保留 GMV=SUM(order_amount)、AOV=AVG(order_amount)，批准并显式登记 ORDER_COUNT=COUNT(*)、ORDER_QUANTITY=SUM(order_quantity)、ORDER_CUSTOMERS=COUNT(DISTINCT customer_id)。保留 NULL、FLOAT 近似、未知币种、无支付/退款口径的边界，不擅自认定人民币、净收入、利润或退款率。

已备份旧 meta 指标记录，维护操作通过专用服务器管理通道更新 metric_info；应用 meta 只读账号不扩权。仅重建指标向量集合（18 检索点），字段集合和 ES 值索引未重建。新增 `python -m zhanggui.analytics.indexing --only metric` 作为有界维护入口，默认完整重建命令保持兼容；指标配置声明不代替部署端实际登记。

真实问数返回地区金额与订单数的 SQL/五行表格，SUM 与 COUNT 口径可读；不把它宣传为真实经营数据或全部 KPI 图表验收。前面“候选未登记”的说明是本轮授权前的历史状态，不作为当前登记结论。执行证据见 `deploy/acceptance-20261207.md`。

## 7. 静态证据与剩余边界

已执行：5 个修改 Python 文件 AST、不导入应用的 YAML/列引用/归档字段静态比较、SQL 归档元数据读取、JSON 解析、提示词占位符与调用点核对、git diff --check。没有执行 SQL 或业务函数，没有写或运行测试；AST 不等于 Python 类型检查或指标正确率验收。来源与差异摘要归档在 `a01-metric-audit.json`。

没有前端改动，不重复构建前端或新增 Stitch/Figma 画板。SQL/table 输出不变，没有 chart/metric Block 或模型结论生成；A02/A03 尚未推进。

后续经授权再验收：旧 AOV meta 拒绝、修正后可用；金额/数量 NULL 与空集合；跨年按月/季度；维表缺失时保留粒度；COUNT 与订单去重；相对日期和纠错时间范围；FLOAT/未知单位提示；候选未登记时不伪装为在线指标；真实 SQL 结果与批准口径的对应关系。
