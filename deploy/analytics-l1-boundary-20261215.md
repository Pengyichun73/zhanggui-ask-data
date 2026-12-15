# L1 问数边界验收

日期：2026-12-15。本轮按授权执行专项测试和服务器 MySQL 只读查询，没有处理 PDF、改写业务表或启用生产算法开关。

## 实际结果

| 层级 | 本轮结果 | 覆盖与限制 |
| --- | --- | --- |
| 隔离 L1/L2 边界 | 33 项通过 | 其中 30 项 L1 新检查、3 项既有上下文边界；内存 SQLite 执行编译 SQL，并核查 meta 冲突、EXPLAIN 拒绝、开关与完整输入匹配。 |
| 云 MySQL 合成边界 | 12/12 通过 | MySQL 8.0.46；CTE 遮蔽订单、地区及日期表，EXPLAIN 后只读执行，未创建或补造持久数据。 |
| 当前真实数仓对账 | 8 个支持题、6 个不支持题通过 | 结果与独立批准公式查询及返回表格一致；不支持题仅检查不命中，不运行模型图。 |
| 知识校准工具 | 14 项通过 | 引文、修订、页码、指纹、签核完整性、禁止覆盖与范围检查；与检索算法质量分开报告。 |

MySQL 合成案例覆盖空集合、空分组、全 NULL、无匹配/空地区、混合聚合与客户去重、缺日期维表、无当年数据、1 月 1 日及 12 月 31 日的今年/去年。相对日期边界采用受控日期接口；另核对真实数据库日期为 2026-12-15。NULL 显示为空白，COUNT 的 0 保留为 `0`。FLOAT/AVG 按脚本声明容差比较。

当前真实数据：GMV=279159.5、AOV=2427.473913043478、ORDER_COUNT=115、ORDER_QUANTITY=622、ORDER_CUSTOMERS=20。8 题脚本耗时中位数 736.92ms，包含对账参考查询开销，不能视为公网任务响应 SLA。

## 可复跑入口

- `backend/tests/test_analytics_deterministic_boundaries.py`：内存数据与守卫边界。
- `scripts/evaluate-analytics-l1-boundaries.py --execute --output <报告路径>`：需已有 Meta/DW 配置，显式执行云 MySQL CTE 只读验收。
- `scripts/evaluate-analytics-l1.py --execute --output <报告路径>`：当前数仓固定八题与六个解析回退；报告将 `ready_to_enable` 保持 false，防止把题集通过当作生产放行。

本机忽略证据：`.deploy/l1-boundary-20261215/mysql-report.json`、`current-reconciliation.json`。

## 剩余边界

本轮不包含持久任务的取消/失租/重启完整矩阵、跨身份 HTTP/SSE 回归、生产 EXPLAIN 故障注入，也未运行全量测试。EXPLAIN 拒绝以隔离故障验证，不在生产制造错误。生产开关及既有 `ready=false` 未改变。

为读取服务器数据恢复了掌柜已有 SSH 数据隧道；收尾时遇远端关闭，恢复后发布指针复查通过。未启动 Worker、前端、OCR、入库或服务器数据库容器，没有提交、推送或部署。
