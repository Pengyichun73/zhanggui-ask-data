# RQ1—RQ3 正式实验状态

## RQ1

继续复用现有 722/722 条检索人工评分和 A—E 消融统计。共同可比题为 21 道，39 道没有正相关候选，未纳入 MRR、nDCG、Precision 和 Recall 分母。该结果可作为 RQ1 主实验材料。范围审计已落盘到 .deploy/rq1-rq3/rq1-scope-audit-20261228.json。范围约束组 E 的 40 个检索终态全部通过运行报告的整体范围检查，20 个短路终态没有候选越界。原始报告没有分别输出商品、文档和修订三级错误计数，因此不把整体布尔结果解释为三级独立零错误。A-D 属于未启用范围约束的基线，不计算范围错误率。

## RQ2

在 API 容器真实数据库和当前模型配置下，60 道冻结题分别执行关闭和开启证据判断，共 120 个策略单元。

| 策略 | 生成回答 | 短路 | 失败 | 平均耗时 | P95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 关闭证据判断 | 40/60 | 20 | 0 | 8117ms | 12280ms |
| 开启证据判断 | 21/60 | 37 | 2 | 7339ms | 8792ms |

运行报告位于 .deploy/rq2-formal-v1/rq2-sufficiency-toggle.json，统计位于 .deploy/rq2-formal-v1/rq2-formal-metrics.json。这些是运行指标，不是回答质量指标。正式质量统计必须等待独立四维回答评分和短路边界评分。

旧盲评包 .deploy/rq2-formal-v1/review-v1/ 已停用。修订包位于 .deploy/rq2-formal-v1/review-v2/。其中 blind-review.json 仅包含 61 条有正文记录，boundary-blind.json 包含 57 条短路记录，excluded-failures.json 单独保留 2 条无正文失败。private-mapping.json 仅供受控回读，不应提供给评分员。短路和失败保留真实说明，不能补写成模型回答。

回答四维评分和短路边界评分尚未回收，因此不计算事实正确率、证据支持率、合理拒答率或过度拒答率。

## RQ3

已在 API 容器当前运行数据库上生成 24 道题，覆盖路由器、显示器与笔记本、运动用品、服装与美妆四类商品。最新报告位于 `.deploy/rq1-rq3/rq3-formal-v4-report.json`，盲评包位于 `.deploy/rq1-rq3/rq3-human-ranking-v4-blind.json`。其中 16 道为常规题，8 道为未知属性或无候选边界题。盲评包的每个候选均包含结构化属性快照、证据状态、来源标题和页码，系统排序、分数和算法名称没有放入盲评包。

当前只有 1 道常规题出现三种算法排序差异，说明题集规模已满足计划，但算法区分度有限。报告中的 `reference_utility_ndcg5` 仍是开发诊断值，不能替代人工排序后的正式 NDCG。三算法正式指标仍等待 24 道题的完整人工候选排序。

当前盲评包仅用于人工回收，不能从系统参考排序推导正式指标。

## P33—P34 公开资料

通过已配置的 Firecrawl 只读连接发现三类公开 PDF 候选。

1. ASUS RT-AC68U V4 用户手册，可作为设备结构或操作图示样本。
2. HP LaserJet 规格书，可作为结构化规格表样本。
3. ITU Global Connectivity Report 2025，可作为公开趋势表或图示样本。

当前仍只完成公开来源发现，没有下载、解析、媒体登记、发布或绑定，因此不能称为正式商品证据已接入。Firecrawl 已返回 ASUS RT-AC68U 官方支持页，但该页的 PDF 下载链接由页面脚本动态生成，当前结果不足以直接形成可上传的 PDF 文件。

本轮已读取 ASUS RT-AC68U V4 公开手册并记录为 .deploy/rq1-rq3/public-source-asus-rt-ac68u-v4-20261228.json。该记录是公开资料候选，不是已发布知识证据。

## 脚本修复

scripts/run-rq2-sufficiency-toggle.py 现在支持冻结题目缺少 evidence 字段时按 no_evidence 处理，并在每个策略单元完成后原子保存检查点。新增 scripts/build-rq2-formal-blind.py 生成回答与边界分离的盲评包。历史实验报告没有被覆盖。

## 当前人工处理项

- 对 RQ2 盲评包完成有正文记录的四维评分。
- 对短路和失败记录完成 appropriate、over_refusal 或 uncertain 边界评分。
- 对 `.deploy/rq1-rq3/rq3-human-ranking-v5-blind.json` 完成 24 道题的完整候选排序。
- 对公开资料执行管理员确认、上传、解析、发布和商品绑定，再进行媒体访问验收。

## 2026-12-28 人工评分收口

原始桌面评分文件未修改，私有映射仅用于本地对账。

### RQ2

- 映射共 120 个策略单元，评分覆盖 61 条有正文回答、57 条短路记录，另有 2 条无正文失败保留在排除清单。
- baseline 的事实正确 pass 率为 38/40=0.9500，证据支持 pass 率为 30/40=0.7500，型号范围 pass 率为 40/40=1.0000。
- controlled 的事实正确 pass 率为 20/21=0.9524，证据支持 pass 率为 20/21=0.9524，型号范围 pass 率为 21/21=1.0000。
- 短路边界评分为 baseline 20/20、controlled 37/37 pass。
- **2026-12-29 细粒度三分类收口（`scripts/experiments/classify-rq2-boundary-refusals.py`）**：在不修改原始人工边界文件前提下，结合 60 题冻结基准分组（`ambiguous_model` / `unbound_material` / `insufficient_evidence`）与配对 `baseline` 人工回答复核（`rq2-answers-reviewed.json`），对全部 57 条短路记录完成 `appropriate / over_refusal / uncertain` 细粒度三分类（输出至 `.deploy/rq2-formal-v1/review-v2/rq2-boundary-refusal-3way.json`）：
  - **baseline（20 条短路）**：合理拒答 `20/20 = 100.00%`（`10 ambiguous_model + 10 unbound_material`），过度拒答 `0/20 = 0.00%`（占全部 60 题 `0.00%`），待定 `0`。
  - **controlled（37 条短路）**：合理拒答 `33/37 = 89.19%`（`10 ambiguous_model + 10 unbound_material + 10 insufficient_evidence + 3 条配对 baseline evidence_support=fail`），过度拒答 `4/37 = 10.81%`（`FTC-12/16/17/52`，均为多型号对比题且配对 baseline 人工复核 `factual=pass & evidence=pass`，占全部 60 题 `6.67%`），待定 `0`。
- 运行覆盖率为 baseline 40/60=0.6667、controlled 21/60=0.3500。controlled 另有 2 条失败，不能把更低的回答覆盖率解释成回答质量提升。
- 运行延迟均值/P95 为 baseline 5411.2/12205.9 ms，controlled 2568.667/8536.95 ms。该项是运行指标，不是质量指标。

指标文件：.deploy/rq1-rq3/rq2-formal-reviewed-metrics-v2.json。

### RQ3

- 24/24 道题的人工排序已回读，每题候选全部出现且只出现一次。
- 常规可评价集合为 15 道，另有 9 道无合格候选或边界题单独保留。
- 常规题 NDCG@5 为 equal 0.654467、weighted 0.658447、TOPSIS 0.658447。
- 常规题 Top-3 满意度三种方法均为 0.466667。硬条件违反率为 0，解释覆盖率为 1，未知属性误判总数为 0。
- 边界题不纳入排序质量均值，单独记录无合格候选行为。

指标文件：.deploy/rq1-rq3/rq3-formal-reviewed-metrics-v2.json。reference_utility_ndcg5 没有用于正式 NDCG。

### 对账产物

.deploy/rq1-rq3/review-readback-v2.json 记录了 120 个 RQ2 映射单元、61 条回答评分、57 条边界评分、2 条排除失败和 24 道 RQ3 题的完整覆盖校验。
