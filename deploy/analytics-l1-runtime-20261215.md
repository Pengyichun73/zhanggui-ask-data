# L1 确定性问数运行验收记录

日期：2026-12-15
状态：本次补齐三个新增指标，八个支持案例的 SQL 结果与返回表格全部对账通过；六个不支持问法的解析回退通过。生产开关仍关闭。下方历史段落仅记录先前验收过程。

## 最新结果：五项指标完整覆盖

验收入口：`scripts/evaluate-analytics-l1.py --execute`。实际读取服务器 Meta/DW，进程内启用确定性分支；没有模型或向量调用，没有任何数据库写入。

| 新增指标 | 实际结果 | 批准参考公式 | SQL 与返回表格对账 | 耗时 |
| --- | ---: | --- | --- | ---: |
| `ORDER_COUNT` | 115 | `COUNT(*)` | 一致 | 7.12ms |
| `ORDER_QUANTITY` | 622 | `SUM(fact_order.order_quantity)` | 一致 | 8.54ms |
| `ORDER_CUSTOMERS` | 20 | `COUNT(DISTINCT fact_order.customer_id)` | 一致 | 9.27ms |

另五个 GMV/AOV 案例再次通过：总计、地区分组、2025 年和数据库相对去年口径。八例单例耗时为 7.12–31.84ms，包含执行器、重复执行实际 SQL、参考 SQL 与守卫，不代表公网任务端到端时间。

修正后的评估器明确要求三个新增案例也执行结果对账，同时核对执行器实际返回的表格、截断标识及五个指标覆盖集合。`ready_to_enable=true` 现在依据完整八例与六个解析回退均通过，不再仅判断指标登记是否存在。不支持案例只验证解析器拒绝命中，未触发模型回退。

私有原始记录：`.deploy/analytics-l1-20261215/report.json`。本次读取没有出现未匹配地区的 NULL 分组，故不能将它作为 NULL 地区数据边界的运行覆盖；SQL 保留 LEFT JOIN，但 NULL、空集合和全部 NULL 金额仍需独立数据集验收。真实 `.env` 未修改，也未启用生产确定性开关。

## 运行环境

- 代码分支：工作区未提交改动（基线 `4005d35`），运行的是当前源码，不是容器镜像。
- 数据库：实际 Meta 与 DW（服务器容器），只读连接，无模型、Embedding、Milvus 或 ES 调用。
- 验收入口：`scripts/evaluate-analytics-l1.py --execute`；进程内启用 `ANALYTICS_DETERMINISTIC_ENABLED=true`，真实 `.env` 未修改。
- 交易数据库与业务表：本轮未访问、未写入。

## 历史结果（补登记前）

### 结果对账通过（5 案例）

| 案例 | 行数 | 耗时（含两次聚合与守卫） |
| --- | ---: | ---: |
| `gmv_total`（总计 GMV） | 1 | 37.7ms |
| `aov_total`（总计 AOV） | 1 | 11.2ms |
| `region_gmv_and_aov`（按地区 GMV+AOV） | 5 | 18.0ms |
| `year_2025_gmv`（2025 GMV） | 1 | 11.1ms |
| `previous_year_gmv`（去年 GMV） | 1 | 13.6ms |

每个案例的确定性 SQL 结果与按批准公式直接执行的只读参考查询逐行一致（Decimal 归一化比较），且经过 EXPLAIN 与只读守卫。地区分组保留了 NULL 行。

### 历史未登记指标守卫通过（3 案例）

`ORDER_COUNT`、`ORDER_QUANTITY`、`ORDER_CUSTOMERS` 在当前 Meta 中只有 GMV 和 AOV 登记。三个未登记指标对应问法均被 `METRIC_DEFINITION_CONFLICT` 安全拒绝，未执行查询、未降级模型或改用未批准公式。

### 不支持问法回退通过（6 案例）

支付状态、具体地区取值、冲突时间、否定、未知指标、重复指标全部未命中确定性分支，符合设计回退到原图路径。本脚本只检查解析回退判定；原图回退后的模型行为不在 L1 范围内。

## 补登记前阻塞项（已解除）

**Meta 中缺少 ORDER_COUNT、ORDER_QUANTITY、ORDER_CUSTOMERS 的登记记录。** `ready_to_enable=false`；在补齐登记并通过对账前，不应在生产启用 `ANALYTICS_DETERMINISTIC_ENABLED=true`，否则部分常见问法（订单数、购买数量、下单客户数）会在 L1 分支被拒绝而非正常路由。

这不是代码缺陷：守卫按设计拒绝了未批准资源。后续需要维护者按 A01 已批准口径将三个指标写入 Meta（本地配置中的 `registration: existing_meta` 说明）并重跑本脚本确认 `ready_to_enable=true`。

## 未覆盖事项

- 未运行 30–40 题完整评估题集（见 AI 优化计划阶段 0）。
- 未对比原 LangGraph 路径的端到端延迟（复用 `verify-service-readiness.py` 的方案因平台库缺少 `catalog_skus`、`service_case_events` 表被阻塞，本轮改用独立 Meta/DW 通道）。
- 未覆盖并发取消、SSE 续读和 Worker 租约。

## Meta 补登记与复验（2026-12-15）

按 A01 已批准口径，在服务器 `zg_meta` 的 `metric_info` 与 `column_metric` 中补登记：

| 指标 | 公式 | 关联列 | 别名 |
| --- | --- | --- | --- |
| `ORDER_COUNT` | `COUNT(*)` | `fact_order.order_id` | 订单记录数、订单数 |
| `ORDER_QUANTITY` | `SUM(fact_order.order_quantity)` | `fact_order.order_quantity` | 购买数量合计 |
| `ORDER_CUSTOMERS` | `COUNT(DISTINCT fact_order.customer_id)` | `fact_order.customer_id` | 下单客户数、下单客户标识数 |

写入前查询确认目标指标及关联不存在，仅有既存 GMV/AOV；本次执行为单事务新增，没有覆盖或删除旧行。写入后逐项回读确认描述、JSON 关联列、别名及 `column_metric` 记录一致，并以字段字节值确认既存 GMV/AOV 未变。操作脚本报告的私有快照文件未能在结束后回读确认存在，因此不将其作为备份证据；没有修改 DW 交易数据、向量索引或真实 `.env`。

随后重新运行 `scripts/evaluate-analytics-l1.py --execute`：五个已支持案例均与批准公式参考查询一致，六个不支持案例继续回退，未登记指标阻断项为零。报告为 `runtime_checks_passed`，`ready_to_enable=true`。该字段仅依据五个指标标识是否登记计算；脚本在三个指标已登记时跳过原缺失登记案例，未执行这三个新增指标的结果对账，因此不能用该字段作为完整启用结论。该验收进程临时启用确定性分支进行只读对账；真实 `.env` 中 `ANALYTICS_DETERMINISTIC_ENABLED` 仍为 `false`，生产功能尚未开启。
- 上述补登记复验时，L2/L3/L4 均未开始运行验收；L2 当前对照情况见 `analytics-context-l2.md`。
