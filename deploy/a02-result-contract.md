# A02：可选指标与图表结果契约

日期：2026-12-06。状态：代码完成待运行验证。

本阶段实现数据契约与保守的派生条件，不实现 KPI/图表界面。没有启动容器或服务、调用模型/数据库、运行测试、改库、重建索引、提交推送或部署。A03 的 Stitch → Figma → Vue 卡片及图表仍独立推进，本轮没有引入 ECharts、Markdown 或其他依赖。

## 1. 基础结果保持兼容

问数结果新增外层 `schema_version: analytics-result.v1`，仍保留 `blocks`。原 `sql` 与 `table` 的字段、行顺序、字符串单元格、`truncated` 和返回行数语义不变。空查询结果继续按原逻辑返回 SQL 与提示，不伪造零值或 KPI。

只有可选派生条件全部满足时，才在该 table 上增加 `id` 与 `dataset`，随后追加 `metric` 或 `chart`。不调用模型生成数字、结论或图表配置，也不重新查询数据库。派生失败不改变任务状态或删除原 SQL/table。

后端真源：

- `analytics/result_contract.py`：版本常量与严格 Pydantic 契约。
- `analytics/presentation.py`：已执行 SQL、A01 公式、实际返回列与原始数值的对应检查。
- `analytics/capability.py`：继续生成原基础 Block，再附加可选结果。
- `analytics/nodes.execute_sql`：成功执行只读查询后记录 `executed_sql`，必须与最终 SQL 完全一致。仅有 EXPLAIN、模型文本、旧历史 Block 或外部传入 SQL/rows 不满足该节点来源条件。

`executed_sql` 是当前受控图内的执行来源记录，不是可供客户端提交的凭据，也不是独立的密码学执行证明。客户端 Run 输入没有增加 SQL/指标配置字段。

## 2. 内层版本与字段

内层 `dataset/metric/chart` 均使用 `schemaVersion: analytics-blocks.v1`；规则来源为 `policyVersion: analytics-semantics.v1`。

### Table 的可选 dataset

| 字段 | 含义与约束 |
| --- | --- |
| table.id | `analytics-` 加本次 SQL 的 SHA256 前 16 位；只在当前 blocks 集合中解析，不是跨任务凭据或全局数据集身份 |
| dataset.columns | 1～6 列；key 对应实际 SQL 输出别名；label 为真实别名或 A01 指标可读名称 |
| column.dataType | category / integer / decimal / float，来自实际返回值类型，不按表格字符串猜测 |
| column.precision | not_applicable / exact / approximate；金额来源仍是 FLOAT 时，即使驱动返回 Decimal 也保持 approximate |
| column.unit | A01 真实单位或 null；不补货币符号、元、件或包装换算 |
| column.metricId | 对应 A01 公式标识；分类列为 null，不拿维度值当指标 |
| dataset.rows | 与原 table 同行、同列、同序；每格为 string 或 null，数值也使用字符串，避免 JSON/JavaScript 精度丢失 |
| dataset.scope | 实际 SQL 的 WHERE、JOIN、GROUP BY、ORDER BY、LIMIT；数据域、归档事实粒度、时间口径及已取得的数据库日期/时区；缺信息保持 null |
| dataset.truncated | 只表示仓储行数上限触发的截断，不表示 SQL LIMIT，也不是总体样本覆盖率 |
| dataset.returnedRows | 实际已返回行数，必须等于 dataset.rows.length 与 table.rowCount；不是数据总行数 |

`scope.limitSql` 单独保留 SQL LIMIT，包括本来就要求 Top-N 的查询。不能因为仓储 `truncated=false` 就声称覆盖全部分组；A03 必须说明 LIMIT 或截断。scope 记录的是**已执行 SQL 的统计范围**，不承诺该 SQL 已完全理解用户意图。

传统 table 中 NULL 仍按既有逻辑展示为空字符串；附加 dataset 具有类型信息时保留 null，未来图表不得把缺失补成零。本轮不改变旧表格空值的兼容行为。

### Metric Block

固定字段：`type=metric`、schemaVersion、tableId、columnKey、`rowIndex=0`、metricId。

指标不重复携带 value。消费者必须通过 tableId → 已校验 dataset → rowIndex/columnKey 获取真实值，再读取该列的名称、单位和精度。只支持无分组、实际返回一行、未被仓储截断的批准聚合。多项真实全局聚合可以各自引用对应列；不根据多个分组或返回表格前 N 行再算“总计”。

### Chart Block

固定字段：`type=chart`、schemaVersion、tableId、`kind=bar`、xKey、series（本版本恰好一项，每项 columnKey/metricId）。

只支持一个真实分类分组与批准聚合列；数据直接引用 dataset，顺序沿用 SQL 返回，不再求和、排序、插值或推断趋势。多个聚合可以各自产生单系列定义，不把金额、数量和客户数放入同一坐标轴。没有时间序列/折线/饼图等未实现协议分支，也没有 diff 或模型 conclusion 字段。

## 3. 何时可以附加扩展

满足以下条件才构建可选结果：

1. 当前图的 execute_sql 已记录与最终 SQL 相同的 executed_sql，且有真实返回行。
2. SQL 是单层 SELECT，以本地批准的 fact_order 为事实源；没有 CTE、UNION、子查询、窗口、DISTINCT、HAVING、OFFSET、分区采样等未支持结构。
3. 可选维表 JOIN 只能是已知四个维表，各一次，通过对应事实外键与维表主键的单等式 INNER/LEFT 关联；不接受任意 JOIN、跨 schema 或未知列。允许 INNER JOIN 只表示按该 SQL 的维表匹配范围聚合，不宣称保留了所有缺维度事实。
4. 每个投影具有唯一显式别名，且对应结果真实列；聚合表达式经 sqlglot 解析并解析表别名后，匹配 A01 已批准公式。不同批准指标若出现同一个规范表达式则拒绝歧义。
5. 无分组时不能含裸维度，必须返回一行；分组时仅支持一个选出的分类列，且 GROUP BY 与该列一致，可识别其输出别名。不拼接多维标签，也不猜测分组列。
6. 聚合原始值只能是实际 int/Decimal/有限 float；布尔、字符串数字、NaN/Infinity、全 NULL 列均不作为可靠指标。部分分组的缺失值可保留 null，但不能补零。

本轮按规范 AST 形状识别公式，不做代数等价推导。比如 AOV 的 AVG(amount) 可匹配，而同义的 SUM(amount)/COUNT(amount)、COALESCE 包装、CASE 聚合或 CAST 后聚合先回退 SQL/table。没有为“多出图”放宽证据条件。

显式库名前缀（即使是同一 zg_dw）、多维 GROUP BY、重复维表关联、未能消歧的裸列也先回退；这不等于原 SQL 一定错误，只表示当前可选展示不宣称已证明其来源。

SQL 关联检查依赖当前归档 Schema 的主键/粒度假设，**不是线上主键和外键完整性验收**。没有新增信息库或完整性查询；实际数据库结构漂移仍需另行授权核验。该检查也不替代 SQL 守卫、只读账号或客户授权，更不证明金额等同于财务实收。

## 4. 精度与资源预算

- 数字在传输与普通表格中保持原始文本，不先转 JavaScript Number；Decimal 和大整数的精度不会为了 JSON 传输主动截短。
- 空数据、缺批准口径、未匹配列、解析失败或不支持的 SQL，只保留基础结果。
- 可选数据集最多 5000 行、6 列，数字文本最多 128 字符，单元格 UTF-8 文本合计最多 512 KiB；超预算不删原表格、不截取新的图表子集，而是取消整个可选扩展。该预算不是整个 HTTP 响应大小上限。
- 图表额外要求分类标签非空且唯一；数值转浮点必须有限、绝对值不超过 JavaScript 安全整数范围、不下溢为错误的零，有效数字最多 15 位。否则不提供该系列的图表定义，保持原表格。这个保守限制可能让一部分合法 FLOAT 结果暂时不出图。
- 指标卡未来仍可按字符串展示超出绘图精度的大数；exact/approximate 反映来源精度，不意味着所有数都能无损绘制。
- 图表只是可选的近似视觉编码，不能改写真实数值；单位未知和 FLOAT 近似标记必须在 A03 呈现，不得加假币种或伪精确财务格式。

## 5. 前端接收与版本降级

`types.ts` 增加联合类型，`services/result-contract.ts` 集中校验。SSE completed、GET 快照、客服/统一客户端、会话恢复和 ResultBlocks 渲染入口共用解码，不改变事件消费时序、状态迁移或请求参数。

- 保留原六类有效 Block；新 chart/metric 只能引用当前 blocks 中**唯一的** tableId 与有效 dataset，不从另一条消息或任务寻找同名表。
- dataset 必须与原 table 的行数、列序、字符串值及空值表示一致；坏类型、未知内层版本、缺列、歧义 ID 或跨表引用不激活扩展。
- 未知外层 schema_version 仍保留六类基础结果，并拒绝该结果的扩展；历史没有外层版本的基础消息继续兼容。
- 消息历史原有契约只保存 blocks，没有独立保存外层版本。恢复时依据各 Block/dataset 的自描述版本校验；未来破坏性修改必须升级内层版本，不能仅改外层后仍用旧内层标签传不兼容内容。
- 未知类型、未知版本、坏 Block 统一变为本地 unsupported 标识，不渲染原始对象、JSON、HTML、工具输入或工程字段；使用现有文字样式提供一次降级提示，其余 SQL/table 保留。
- 本轮没有 ChartBlock/MetricBlock 视觉组件。即使收到有效定义，界面也只保留原表格/SQL及未开放扩展展示的提示，不能假装已经画图。

`AnalyticsRunResult.schemaVersion` 仅回传服务端已有版本字符串，不把未知标签冒充支持版本。没有前端自行求和、平均、编造结论或图表数据副本。

## 6. 当前验证范围与 A03 输入

已通过 Vue 类型检查、Vite 构建、6 个 Python 文件 AST 与差异静态检查；首轮 TypeScript 检查发现原始 Record 与已知联合类型重叠导致收窄不充分，已改为先校验原始扩展记录后再认定 Block。没有导入应用、运行 SQL AST 匹配函数、执行测试或调用真实服务，因此不声称任何样例或真实聚合扩展已运行通过。

没有新增依赖、修改实体/DDL、同步在线指标或索引。不能用 A01/A02 代码完成状态替代实际 meta 对齐、SQL 准确性或数据质量验收。

A03 可以使用本契约设计实际可接线的单系列柱状图、字符串指标值、明细替代、NULL、单位未知/近似、SQL LIMIT/截断、未知版本及绘图精度不足状态。先 Stitch/Figma 再 Vue，不提前制造 KPI、diff 或模型结论。

后续经授权再运行：批准全局聚合/单维分组；AST 等价及不支持结构回退；重复别名/歧义表 ID；JOIN 不放大事实的实际数据核对；NULL/空集合/字符串数值/非有限值；Decimal、大整数、FLOAT 和下溢边界；SQL LIMIT 与仓储截断；新旧/未知版本 SSE、快照、历史恢复；客服/知识引用/选项与复制功能回归。
