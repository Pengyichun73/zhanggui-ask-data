# P26—P32 验收进度

## P33—P40 后续增强进度

- P33：已形成免费优先的公开网页/PDF 资料接入方案，Firecrawl MCP 只作为可选只读连接器。未将外部资料自动写入正式知识库。
- P34：现有受控图示、页图、OCR 和表格摘要能力保留。运行库仍只有 1 个活跃图示，且与当前已确认商品规格匹配数为 0，真实媒体样本待补。
- P35：已增加通用商品×事实证据覆盖矩阵和加权覆盖率，回答摘要同时保留事实状态、引用编号和缺失原因。
- P36：现有 BM25、向量、RRF、Reranker 和范围硬过滤保持不变。自适应权重校准与独立新消融尚未完成。
- P37：已增加只读后端 `POST /api/v1/catalog/selection/rank`，支持已发布证据硬条件、偏好评分、证据覆盖率和稳定排序。正式人工选型排序实验待执行。
- P38：RQ2 已用冻结约束证据回放 22 题 × 2 组（44 单元）。关闭组 22 条有正文、0 短路；开启组 1 条有正文、17 短路、4 失败。这是定向样本，不能作为总体过度拒答率。旧包 `rq2-blind-v1` 因缺证据原文且泄露组别，已停用。现用 `.deploy/p38-rq2-rq3/rq2-blind-v2/`：44 条含摘录、`cited`、`current_revisions`，已去掉 arm/status/decision。4 条引用失败旧运行未保存模型正文，包内仅有校验失败说明。RQ3 已对 3 个场景、3 种算法跑通后端 `rank_selection`，NDCG 因用合格 SKU 当相关标签不可作为论文结果。人工排序包见 `.deploy/p38-rq2-rq3/rq3-human-ranking-v1.json`。Firecrawl 项目内只读调用已在安装 MCP 2.3.0 的新 API 镜像后通过 `firecrawl_credit_usage`，剩余额度 1000，日志未出现 Authorization。
- P39：未新增平行证据接口，继续复用商品详情和 `evidence-preview`。
- P40：本轮完成代码回归与前端构建，尚未冻结版本或部署公网。

基线 `8d8343f`，工作树未提交，未发布。运行证据位于 `.deploy/p26-p32/`。正式实验使用单独源码副本，早于最后的引用修复，不能作为最终工作树的复验。

P38 独立评分回读已通过：`.deploy/p38-rq2-rq3/review-readback-v1.json` 为 44/44、3/3。指标见 `.deploy/p38-rq2-rq3/reviewed-metrics-v1.json`。关闭组 22 条生成回答：事实正确率 95.45%（21/22 pass，1 partial）、证据支持率 68.18%（15 pass / 6 partial / 1 fail）、型号范围与边界 100%。开启组仅 FTC-02 进入生成回答分母；17 条 refusal 与 4 条无事实正文的 citation_unverified 为 `not_applicable`。RQ3 人工排序覆盖 6/5/8；按完整人工序重算后三算法 NDCG@5 均为 0.9953 且排序相同，只能作预实验。

| 阶段 | 结果与限制 |
|---|---|
| P26 | `audit-v3.json`：365 SKU、280 字典项，存储 3521 行（known 2202、unknown 1285、不适用 34）。按类目补齐 5678 行，适用 5644 行：发布关联 810、目录来源 273、简介摘录 487、未知 4074。810/5644=14.35% 是关联覆盖率，不是事实正确率。145 行有起始页，规格锚点为零。 |
| P27 | 模型生成简介只作为建议。`mysql-v2/mysql-isolated.json`：隔离 MySQL 6 类 10 项写入与回读通过，重复提交不增版本，附件总重、冲突值和无锚点提案未写入。打印机仅验证重量。首轮文本单位冲突已修正，临时库已清理。 |
| P28 | 混合召回、邻块补充、部分支持、引用校验及一次纠错已实现。旧批次只保存最终错误码，不能反推每次失败原因。新运行记录每次引用检查。 |
| P29 | 选型清单核对必需和排除条件，未知不能通过硬条件。保存和另存前验证最新详情。排除不改变目录分页查询。等权、加权和 TOPSIS 尚缺独立满意度标注。 |
| P30 | 详情分组、来源标识和受控媒体校验已实现。`targeted-v3.xml` 31 项通过，含模拟跨账号、跨商品、撤权和过期票据拒绝。运行库图示开关开启，1 个活跃图示与当前规格的已确认发布关联匹配数为 0，无可用规格图示样本。未验证真实图示交付或结构化表格。 |
| P31 | 保留任务接口，补充 next_action。`sse-v1/mysql-isolated.json`：隔离 MySQL、ASGI 与工作树仓储模块下，事件分页及注销断流 2/2 通过。临时库已清理，未验证公网连接或完整新版部署。 |
| P32 | `regression-final-v4.xml`：927 通过、2 跳过、31 警告，排除 MySQL 集成文件。含新增双商品回归，不累加此前定向测试。前端构建通过，选型脚本使用模拟存储。 |

## 双商品复验（独立于正式实验）

`comparison-replay-v1.json` 使用脱敏归档片段回放 20 道双商品题，未重新召回或生成。每款商品按文档与修订分别评估，归档缺少完整规格上下文，不能据此重判历史结果。新版约束组分别召回、判断和校验，合并展示时重新编号。回归覆盖双侧有据、任一侧缺证及双侧缺证。

`comparison-focus-v1.json`：FTC-59 两款均部分支持，引用分别归属各自商品；FTC-53 两次校验均为 `unsupported_claim`。`ftc53-diagnostic.json`：新一次生成首轮通过，ASUS V4 双频引用 [2]，H3C 证据不足，未补造。新增诊断记录句序、引用和校验类型，不记录正文。旧失败未保存候选正文，无法确定当时触发的具体条件。新结果不替换正式实验，也不代表人工评分通过。

## 正式实验

仅使用 `formal-verified.json`，其他 `formal-*` 为中间快照。题集及发布修订集合与 `ablation.json` 一致。通用组 60 条模型回答；约束组 10 条模型回答、20 条无当前商品范围短路、17 条证据不足短路、13 条引用校验失败（其中 7 条对比）。两组同时改变检索范围和回答校验，不能归因于单一因素。短路是否合理须逐题核对。

消融 300 单元：279 检索成功、20 短路、1 空结果。E 组可核对范围的 40 题全部命中范围，不代表答案正确。

## 独立评分

三份盲评包已逐条核对原始记录、题目、目标范围及证据，覆盖 60 题。三套汇总入口仅用临时合成评分检查，未写入正式评分。评分员应分别返回三个 JSON 数组，保留原始 `review_id`，不增加策略标签。回答只将 `cited=true` 的证据视为已引用；候选相关性按问题和目标范围独立判断。评分文件分别命名为 `answers-reviewed.json`、`retrieval-reviewed.json`、`boundary-reviewed.json`。未收到独立评分前不公布质量指标。

只发送 `review-v1/blind-review.json`（70 条）、`review-v1/retrieval-blind.json`（722 条）及 `review-v1/boundary-blind.json`（37 条），私有映射不外发。回答按四维评分，保留 review_id、四个评分字段及 remark；候选保留 review_id、grade（2 直接支持、1 部分支持、0 不相关）。空商品范围不能推定任意型号适用。独立评分后执行 `python scripts/summarize-formal-review.py --p32 answers-reviewed.json` 和 `python scripts/summarize-thesis-ablation.py .deploy/p26-p32/ablation.json retrieval-reviewed.json`。不继承历史评分。两组均有正文的题仅 10 道，各维度分母还须剔除不适用项。运行失败与短路独立报告。

评分接收状态：`[1.md` 已提供 70/70 条回答评分，已通过 ID 对账并生成回答评分摘要。`[.md` 已提供 37/37 条边界评分，已生成边界摘要，其中 `appropriate=36`、`over_refusal=1`。两批检索相关性评分现已合并为 722/722 条，ID 集合完整且无重复。

正式消融统计已保存至 `.deploy/p26-p32/ablation-reviewed-summary.json`。共审核 722 条评分，未完成题为 0，39 条题目没有正相关候选，实际可计算的配对题为 21 条。A—E 五组在 21 条共同适用题上的指标如下：A `MRR=0.105`、`nDCG=0.085`、`Precision=0.076`、`Recall=0.155`；B `0.121/0.119/0.114/0.201`；C `0.094/0.097/0.114/0.150`；D `0.283/0.243/0.190/0.295`；E `0.621/0.676/0.438/0.867`。39 条无正相关题目单独保留，不纳入这些指标分母。

短路复核只判断本次证据是否支持继续回答。保留 review_id、decision、remark。应澄清或拒答填 `appropriate`；有可用证据却未回答已支持部分填 `over_refusal`；无法判断填 `uncertain`。执行 `python scripts/summarize-p32-boundaries.py boundary-reviewed.json`。过度拒答比例仅针对可判断的短路样本，不代表全部问题的拒答率。

P38 审核包已批准外发（格式与隔离边界通过，不代表模型答案或评分结果通过）：只发送 `rq2-blind-v2/blind-review.json`、`rq3-human-ranking-v2.json` 和 `deploy/rq2-rq3-review-guide.md`。旧包继续停用。独立评分已收回并完成 44/44、3/3 回读；指标见 `.deploy/p38-rq2-rq3/reviewed-metrics-v1.json`。

P38 受控组补跑（不改已批准的 `rq2-blind-v2`）：`FTC-01/03/04/07` 已用冻结证据重跑并保留回答正文。FTC-01、FTC-03 引用校验通过；FTC-04、FTC-07 仍为 `missing_citation`，但回答已落盘。独立盲评包：`.deploy/p38-rq2-rq3/rq2-rerun-blind-v1/blind-review.json`（4 条，含摘录和 `cited`，无组别字段）。说明：`deploy/rq2-rerun-rq3-v3-review-guide.md`。补跑正文未纳入原 44 条分母。

P38 RQ3 v3：已用真实已发布规格重建 3 题，equal / weighted / TOPSIS 排序均不相同。外发 `.deploy/p38-rq2-rq3/rq3-human-ranking-v3.json`（候选 6/8/6，`human_ranking` 为空）。系统排序仅在 `rq3-v3-private-snapshot.json`，不要发给评分员。v1/v2 因三算法无差异停用作对照实验。

P38 补跑独立评分已收回并完成 4/4、3/3 回读：`.deploy/p38-rq2-rq3/review-readback-rerun-v3.json`。本批指标见 `.deploy/p38-rq2-rq3/reviewed-metrics-rerun-v3.json`，不并入原 44 条或 v2 三题。RQ2 补跑 4 条均有正文并计入生成回答分母：事实正确率 100%（4/4）、证据支持率 50%（2 pass / 2 partial）、型号范围与边界 100%。FTC-01/03 运行状态为 `model_answer`；FTC-04/07 仍为 `citation_unverified`/`missing_citation`，按正文评分而非自动 N/A。RQ3 v3 人工排序覆盖 6/8/6，三算法排序均不相同；按完整人工序构造 IDCG、系统预测只用合格候选后，NDCG@5 为 equal 0.9450、weighted 0.9610、TOPSIS 0.9104。这是拉开算法差异的 3 题预实验，不能作为论文正式 NDCG。

P38 FTC-04/07 引用校验：已保存正文回放显示 `missing_citation` 来自缺口说明和补资料请求被当成操作断言，以及 URL 中的 `.` 拆断引用。已调整边界判定、连接名词和 URL 分句。对已保存的 4 条补跑正文重新校验：FTC-01/03/04/07 均不再报 `missing_citation`。未重跑模型，未改 4/4 与 3/3 评分。运行记录里的旧 `citation_unverified` 状态仍保留。
