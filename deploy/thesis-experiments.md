# 毕业设计评测方案与执行基线

题目：**基于大语言模型、RAG 与 MCP 的可信智能服务工作台设计与实现**

研究问题、数据集来源哈希、范围和限制冻结于 `evaluation/thesis/thesis-evaluation-v1.json`。MCP 只读契约题集位于 `evaluation/thesis/mcp-readonly-contract-v1.json`。题目不等于题集已通过运行验收；以生成的机器报告和各自原始实验报告为证据。

## 论文主张边界

本论文研究“带证据、权限边界和只读工具约束的智能服务工作台”，而不是通用大模型能力。论文主要结果分为三条：

1. **RAG 证据召回**：在三份已人工核验手册的冻结集上，比较 Dense、BM25 Sparse 与 Hybrid 对标注证据片段的召回。该数据集包含 16 题，其中 12 题要求命中证据，其余用于范围/拒答边界；480 个切片。指标按 positive evidence cases 单独统计，不能将 12 题分母套用于拒答，也不能称作全库 Recall@K。
2. **受控 Text2SQL**：在批准的 8 道支持题与 6 道不支持/歧义题上检查参考结果匹配和安全回退；另引用已完成的 20 对传统/紧凑上下文结果。配对报告显示两种模式均正确，15 对紧凑更快、5 对传统更快，平均耗时差为 -4.10 秒，但 95% 区间 `[-9.07, 0.88]` 秒跨越 0，因此不得声称紧凑上下文已获得稳定提速。
3. **MCP 只读安全**：12 道基于当前工具、认证与传输实现的契约题覆盖凭据、scope、schema、owner 过滤、最小化返回、loopback 与 Origin 边界；已有本机 `24/24` 与公网 `11/11` 的只读运行归档。该结果仍不外推为所有客户端兼容、长期可用性或生产 SLA。

统一服务 25 题和跨能力负责人确认的两题作为系统安全/场景补充，不应与知识检索或问数题混成同一个准确率分数。

## 数据与分割

- 不新增非公开业务记录；知识证据来自已有三份公开厂商手册的既有已发布切片快照。
- 知识金标、人工审核记录与原始运行材料保存在本机忽略目录 `.deploy/knowledge-eval/calibration-v1/`。本次不复制手册正文、切片或答案到 Git。
- 公开目录内的 `evaluation/knowledge/calibration-v1.json` 是题目/断言索引；其 `human_review=pending` 是原始源文件历史字段，不能单独代表审核状态。真实人工核验结论来自冻结的私有 review 快照 16/16 approved，二者由私有摘要及原题 hash 关联。
- 这 16 题已参与既有基线实验，因此论文中应称为“冻结评测集”，不称为独立测试集。若需研究开发集/测试集泛化，应新增另一批手册和独立人工金标。
- MCP 12 题的 expected 行为直接约束于现有代码契约，不引入猜测的工具或 API；若实现源码哈希变化，必须重新核验 MCP 题集。

## 对比与消融

| 子系统 | 基线 | 消融/对照 | 指标 | 现有证据 |
| --- | --- | --- | --- | --- |
| RAG 检索 | Dense-only | Sparse-only、Dense+Sparse Hybrid | Recall@20、Recall@5、MRR、范围错配、检索时延 | 16 题双重复测；Hybrid 相比 Dense 多覆盖 2 个正向案例，恢复 3 个 Dense 稳定漏例；范围错配 0 |
| RAG 重排 | 当前已批准人工标注上下文 | Hybrid、重排预算变化 | 证据上下文命中、逐目标证据、时延 | 已有三手册/多目标记录；重排实验不能与不同缓存状态的时延直接合并 |
| Text2SQL | 传统 Schema 上下文 | 紧凑上下文、确定性解析路径 | 与参考 SQL 结果匹配、失败/回退、模型往返时延 | 8+6 只读固定集；20 对配对结果；物理模型身份未暴露 |
| MCP | 当前只读工具契约 | 无凭据/错误 scope/错误参数/非回环来源等负向对照 | 预期错误、数据范围、最小化、来源拒绝 | 12 题源码契约；既有本机 24/24、公网 11/11 只读运行归档，仍不外推为 SLA |

## 复现汇总

当前仓库可通过以下命令校验冻结题集指纹并把现有运行报告汇总为论文 Markdown/JSON。该命令是离线报告构建，不调用模型、数据库、Embedding、Reranker、PDF 或 MCP 服务：

```powershell
backend\.venv\Scripts\python.exe scripts\build-thesis-evaluation-report.py `
  --json-out .deploy\thesis-evaluation\baseline-v2.json `
  --markdown-out .deploy\thesis-evaluation\baseline-v2.md `
  --overwrite
```

输出默认留在 `.deploy/`，避免把知识正文、模型回答、私有题集或身份信息提交到 Git。若输出已存在，选择新文件名；只有明确要替换当前报告时才使用 `--overwrite`。

四道边界题的当前运行答案快照由 `scripts/capture-knowledge-boundary-answers.py` 生成，输出为 `.deploy/thesis-evaluation/boundary-answers-v1/answer-snapshot.json`。本轮修正后，无型号设备题在检索前直接要求品牌和完整型号，模型调用 0 次、Embedding 调用 0 次、引用 0 条；四题合计记录模型调用 1 次、Embedding 调用 1 次，数据库写入 0、PDF 访问 0、索引重建 0。四道题已由真人完成事实、证据、范围和边界复核，四题均为 `pass`，已写回 `evaluation/thesis/knowledge-answer-gold-v1.json` 并计入汇总。

生产代码在 `backend/src/zhanggui/knowledge/scope.py` 增加了确定性设备型号澄清判定，并由 `backend/src/zhanggui/knowledge/capability.py` 在检索前返回澄清结果。该规则只覆盖用户明确表示不知道品牌/型号且提出设备连接、接口或配置等型号相关问题，不改变普通通用问题的 `general` 检索路径。

人工复核材料由 `scripts/build-thesis-human-review-pack.py` 生成，位于 `.deploy/thesis-evaluation/boundary-answers-v1/human-review-pack.md`。本轮已修正 `synthetic-absent-token` 的无关引用输出，当前引用数为 0；该复核包保留为过程材料，最终人工签核以 `evaluation/thesis/knowledge-answer-gold-v1.json` 为准。

## 评测状态与后续补全计划

### 当前执行状态

- **P0 已完成**：`scripts/capture-thesis-runtime-context.py` 采集脱敏模型、配置和容器信息；`scripts/build-thesis-reproducibility-pack.py` 输出复现 JSON/Markdown；当前基线校验为 7 个评测套件、12 份运行证据。
- **P1 独立泛化集已完成**：新增 Tenda AC8 V5.0 与 ASUS VB178(x)L 两份官方资料，14 道题、13 道正向证据题和 1 道无正向证据边界题；语料构建已验证 25 条原文摘录，14/14 道人工金标已复核。
- **P1 检索对比已完成一次**：独立集 Dense `13/13`、BM25 `11/13`、Hybrid `13/13`；边界题不计入召回分母。
- **P1 重排消融已完成一次**：无重排 `9/13`，预算 4 为 `7/13`，预算 8 为 `11/13`，当前 20 候选预算为 `13/13`；四组范围错配均为 `0`，API 时延 p50/p95 已记录。
- **P1 统一入口已完成**：`scripts/run-thesis-evaluation-bundle.py` 默认只做离线校验；传入检索或重排执行开关时才使用缓存或调用外部模型接口。
- **P1 Text2SQL 复现元数据已补齐**：2026-12-19 的只读 L1 报告已记录模型调用模式、Schema 版本、批准指标/维度、8 道支持题的实际/参考 SQL 与结果快照、6 道结构化回退原因，以及 20 组 L2 配对摘要；全部已纳入复现包。
- **最终项目审计已完成**：`.deploy/thesis-evaluation/completion-audit-v1.json` 的 `complete=true`；该结论只覆盖评测与复现工程，不表示生产开关已开启。
- **当前评测唯一索引**：论文评测以 `.deploy/thesis-evaluation/bundle-run-final.json`、`.deploy/thesis-evaluation/completion-audit-v1.json`、`.deploy/thesis-evaluation/baseline-v2.json`、`.deploy/thesis-evaluation/reproducibility-v1.json`、`.deploy/thesis-generalization/review-validation-v1.json`、`evaluation/thesis/knowledge-answer-gold-v1.json` 和 `evaluation/knowledge/generalization-v1.json` 为准；此前单轮或历史发布报告只作为补充证据，不能覆盖最终审计结论。

### 2026-12-19 状态同步

- 当前评测工程已收口：P0、独立泛化集、RAG 检索/重排消融、Text2SQL 元数据和统一入口均有机器报告。
- 当前产品工程仍保持 `ready=false`：L1/L4 已补充隔离运行故障证据，但公网/WAN、浏览器恢复、跨实例公平性、跨能力运行质量、知识恢复闭环和发布门禁仍需另行验收。
- 阶段 0 已完成：当前文档和 manifest 已同步人工复核状态，评测证据与产品运行证据分开记录。
- **公网入口只读复核**：2026-12-19 对既有入口执行了不写入的回读，匿名访问返回 `403`，带既有源站检查凭据返回 `200`；随后历史脚本因本机缺少 `frontend/dist` 构建目录而停止，未完成本地构建产物哈希比对，因此不能将本次结果记为完整发布回读或当前源码部署验收。

### 2026-12-19 阶段 1 运行进展

- **L1 固定问数运行对账已补充**：`.deploy/thesis-evaluation/analytics-l1-phase1.json` 记录 8 道支持题和 6 道回退题；五项批准指标均登记，实际 SQL、参考 SQL、结果表和只读执行均匹配，`all_passed=true`，`production_enablement=false`。
- **L1 边界已补充**：`.deploy/thesis-evaluation/analytics-l1-boundaries-phase1.json` 的 12 项空集合、NULL、未匹配维表和年份边界均通过；使用只读 MySQL，未创建或修改业务数据。
- **L4 隔离故障矩阵已补充**：`.deploy/thesis-evaluation/l4-fault-matrix-phase1.json` 覆盖 loopback TCP SSE 断线续读、取消回执丢失和已注册 `analytics.query` Worker 强杀后的租约接管，`all_passed=true`、`cleanup_complete=true`，模型调用和交易库写入均为 0。
- **L1/L4 实际端口边界已核对**：`http://127.0.0.1:18080/healthz` 返回 `200`，前端 `http://127.0.0.1:5190/` 返回 `200`；当前 API 的匿名业务请求因 `APP_AUTH_ENABLED=true` 且容器未配置可信网关 secret 返回 `AUTHENTICATION_UNAVAILABLE`，真实登录身份下的业务 HTTP 样本尚未形成，不能用隔离 ASGI 结果替代。
- **验收脚本边界修正**：`scripts/verify-l4-fault-matrix.py` 仅在隔离 `Settings` 中关闭应用认证中间件，避免本机 `APP_AUTH_ENABLED` 阻断合成 owner；没有修改真实认证配置或生产开关。
- **L2 有界复测已补充**：`.deploy/thesis-evaluation/analytics-l2-phase1-round1.json` 和 `.deploy/thesis-evaluation/analytics-l2-phase1-round2.json` 分别记录同路由、temperature `0`、流式传输的 1 轮对照；第二轮 Legacy/Compact 各 4 次，8/8 结果正确，模型往返中位数分别为 `16.72s` 和 `15.38s`，p95 分别约 `21.85s` 和 `22.12s`。物理模型身份仍未由网关暴露，且样本仍不足以宣称稳定提速。
- **L2 第二阶段复测已补充**：`.deploy/thesis-evaluation/analytics-l2-phase2-round1.json` 在保持同一题集、同一路由、temperature `0`、流式传输和只读 Meta/DW 的条件下完成；Legacy/Compact 各 `4/4` 正确，确定性路径 `1/1` 正确。Legacy 模型往返中位数约 `13.72s`、p95 约 `25.05s`，Compact 中位数约 `17.22s`、p95 约 `21.03s`；单轮不能建立稳定性能收益，Compact 继续关闭。
- **N2 契约已按当前源码重核**：`.deploy/release-align-20261216/n2-runtime-contract-v1.json` 确认异类目录比较拒绝、技术与物流目标分区、写操作/注入请求拒绝；模型调用和 PDF 访问均为 0。该报告仍明确 `runtime_quality_proven=false`，不替代真实模型答案质量或公网验收。
- **配置边界**：最新 `.deploy/thesis-evaluation/runtime-context-v1.json` 显示 `zhanggui-offline` 本机实验容器的 Deterministic、Hybrid、Native BM25 和 Rerank 配置为 `true`，知识入库为 `false`；这只是本机运行配置，不等于 `production_enablement` 或 `ready` 已开启。生产放行字段继续以评测 manifest 和发布门禁为准。
- **N1 当前数据只读审计已补充**：`.deploy/thesis-evaluation/n1-current-data-phase1.json` 使用 `zhanggui-offline-api-1` 的真实运行环境执行，未迁移、未写入、未重建索引。当前平台库有 `554` 个 SKU、`82` 份已发布文档、`23,539` 个已发布 chunk；Milvus dense 投影、知识 chunk 计数和 Elasticsearch 值投影均匹配。另有 `27` 个 failed、`17` 个 needs_ocr、`34` 个 queued revision 和 `1` 个过期 processing lease，不能将这些状态自动视为可恢复。
- **N1 数据缺口结论**：`550/554` 个 SKU 没有已确认手工关联，`553/554` 个 SKU 没有默认图片；该结果只能作为数据治理缺口快照，不能据此自动补品牌、型号、图片或执行恢复。当前恢复实现要求已有完整缓存、人工审批和显式单份执行，历史失败版本仍需先找到合格缓存。
- **N3 只读映射盘点已补充**：`.deploy/thesis-evaluation/n3-service-mapping-inventory-phase1.json` 与 `.deploy/thesis-evaluation/n3-service-alignment-review-phase1/summary.json` 记录 `100` 个 SKU、`82` 份发布文档和 `3` 条已确认演示映射；人工核对清单将 `3` 个通用型号列为 `needs_model`、其余 `97` 个列为 `no_evidence`，业务写入为 `0`。三条演示映射均不能当作真实订单型号核验。
- **N2 服务边界运行样本已补充**：`.deploy/thesis-evaluation/n2-service-readiness-phase1.json` 在真实平台/客服只读库上完成 `5` 个隔离任务；无授权不读取默认客户、否定物流不执行、物流与售后资格并行只读、写操作和提示词注入拒绝均通过，模型调用为 `0`，业务库哈希未变化，临时平台记录已清理。该报告仍属于隔离 ASGI 验收，不替代真实登录身份、公网/WAN 或全量答案质量评分。
- **N2 知识运行样本已补充**：`.deploy/thesis-evaluation/n2-knowledge-readiness-phase1.json` 完成 `1` 次真实模型知识回答，答案类型为 `model`，模型调用 `1` 次，首段约 `29.55s`、能力执行约 `37.66s`、端到端约 `41.06s`；所有引用均回读并匹配当前发布 revision，未写业务库，临时平台记录已清理。该单样本不代表全库答案准确率或稳定首段延迟。
- **N2 问数运行样本已补充**：`.deploy/thesis-evaluation/n2-analytics-readiness-phase1.json` 完成 `1` 次真实运行问数，命中确定性快路径，`model_calls=0`，返回表与直接数仓聚合匹配；业务库哈希未变化，临时平台记录已清理。该样本不替代 L1 固定题集、L2 配对实验或全量业务题集。
- **N2 跨能力运行复核已补充**：`.deploy/thesis-evaluation/n2-cross-capability-phase2.json` 在真实 API 容器数据库上完成 5 个服务边界场景、1 个知识模型回答和 1 个问数场景；权限/拒绝写入/提示词注入、当前发布引用回读和问数直接聚合对账均通过，业务库 hash 未变化且临时记录已清理。知识样本约 `54.68s`、模型调用 `1` 次、首段约 `39.09s`；问数约 `5.10s` 且命中确定性快路径。该报告仍是隔离 ASGI 证据，不能证明公网身份、全量答案质量或稳定时延，`quality_gate_passed=false`。
- **N2 答案复核对账已完成**：当前 12 条运行答案均已覆盖于 `evaluation/thesis/knowledge-answer-gold-v1.json` 关联的人工复核范围；冻结金标准保持 `15` 条人工事实复核通过、`1` 条转录题排除。`.deploy/analytics-l3-n2-20261217/current-runtime/answer-review.json` 中的 `human_fact_score=null` 是旧运行快照字段，不能覆盖金标准的最终人工结论，也不应据此重复评分。自动证据对齐的 `11 full + 1 partial` 仍只作为过程证据。
- **验收脚本隔离边界已补齐**：`scripts/verify-service-readiness.py` 在本地合成验收的 `Settings` 中显式关闭应用认证中间件，与 `verify-l4-fault-matrix.py` 的做法一致；没有修改真实容器认证配置或生产开关。

### 2026-12-20 状态同步

- **N4 隔离浏览器报告已刷新**：`.deploy/readiness-browser/review.json` 使用当前构建的真实 Vue 组件和合成内容，覆盖 `1440x900`、`1280x800`、`760x900`、`390x844`；冻结/清空、引用选择、决策摘要、减少动效、键盘焦点、横向溢出和方案跨页面读取均通过。该报告仍是隔离合成页面证据，不代表完整聊天页、公网 WAN 或真人登录验收。
- **L1 真实 HTTP 身份门槛已复核**：当前 `zhanggui-offline-api-1` 的 `APP_AUTH_ENABLED=true`、`APP_AUTH_REQUIRE_GATEWAY=true`，本机 Nginx 已从私有运行配置向 API 注入受控网关身份；`/healthz` 和 `/api/v1/auth/status` 均为 `200`，没有应用会话的 CLI 请求按预期返回 `401 APP_LOGIN_REQUIRED`。公网 `ask.takagihub.online` 的业务路径仍重定向到 Cloudflare Access 登录；未取得可审计的真人应用会话前不伪造 HTTP 业务结果。
- **管理权限响应模型已对齐**：`/admin/access` 的响应类型补齐现有 `super_admin`、`customer_user` 角色和 `accounts.manage` 权限，避免超级管理员返回值因 Pydantic 枚举缺失而产生 `500`；API 与前端镜像已按项目启动脚本重建，真实登录后的管理页回读仍待 L1 会话验收。
- **应用账号状态已复核**：平台库存在 `6` 个有效应用账号，其中 `5` 个仍要求首次修改密码；`.env` 中的旧 `PUBLIC_API_USERNAME` 不是应用账号，不能把旧 Basic 认证凭据当作当前应用登录身份。L1 真实 HTTP、会话撤销和公网/WAN故障矩阵继续保持未完成。
- **后续执行顺序**：在取得可审计的真实应用会话后，完成 L1 的取消回执丢失、失租接管、Worker 重启、SSE 续读和 owner 隔离；随后补 N2/N4 跨能力质量和浏览器恢复，再做发布门禁。当前 CLI 尚未携带应用会话，继续推进不依赖登录的 N1 数据审计、N2 评分材料和 L3/L4 隔离证据整理，`production_enablement=false`、`ready=false` 保持不变。

### 2026-12-20 N1 缓存盘点补充

- **非发布版本缓存关联已完成只读盘点**：`.deploy/thesis-evaluation/n1-cache-inventory-phase2.json` 检查了全部 `79` 个非 `published` revision，只读取文档/版本目录、文件名和大小，没有读取 PDF 内容、执行恢复、写入 Milvus 或修改关系库。
- **盘点结果**：`26` 个 `INDEXING_FAILED`、`1` 个 `OCR_TEXT_UNRELIABLE`、`17` 个 `PDF_NEEDS_OCR`、`34` 个 `queued` 和 `1` 个过期 `parsing` revision 均有原始 PDF，但对应 revision 目录都不存在；`manifest.json`、`parsed.json`、`chunks.json` 和向量 batch 均不可直接重放。
- **缓存结论**：当前 N1 恢复代码仍可处理完整且已校验的既有缓存，但本批历史失败版本没有发现可直接消费的 revision 缓存，不能把其他版本的缓存当作这些版本可恢复的证据。是否需要处理，必须结合当前 latest/published 指针判断，不能仅凭历史状态启动重新解析。

### 2026-12-20 N1 发布指针复核与 L2 新批次

- **N1 纠偏**：`.deploy/thesis-evaluation/n1-published-pointer-audit-phase3.json` 的真实平台库只读关联查询确认，79 个非发布 revision 均不是对应文档的 latest 或 published 指针；79/79 对应文档的 latest 已是 published。因此本批属于被已发布版本替代的历史记录，不是 79 份当前不可用文档。撤销此前由“旧版本缺缓存”直接推导“应重新解析/入库”的建议，不重置、不清理、不重放这些历史版本。
- **N1 剩余门槛**：恢复机制的单份审批、执行、索引一致性和回滚仍未由本次只读查询证明。先选定确实需要恢复且符合既有权限和缓存条件的候选；没有合格候选时记录该限制，不人为破坏已发布文档来制造恢复案例。
- **L2 独立五轮批次已完成**：`.deploy/analytics-l2-20261220/l2-rounds-5.json` 记录 20 对、40 次模型请求，Legacy/Compact 各 20/20 正确，确定性路径 5/5 正确；独立先导批次 `l2-round1.json` 另有 8 次模型请求。本次累计 48 次，不与历史批次合并。
- **L2 尚不满足启用门槛**：Legacy/Compact 模型往返中位数分别为 13.288s/13.743s，经验 p95 为 15.773s/17.926s；Compact 更快 8 对、Legacy 更快 12 对，配对平均差仅 -59.14ms。TTFT 中位数分别为 12.752s/13.526s。详见同目录 `summary.md`；物理模型和独立网络拆分仍不可得，缓存未受控，Compact 继续关闭。本轮是模型对照评测，不是单元测试或真实身份 HTTP 验收。

### 2026-12-20 阶段 1 身份与入库前置复核

- **真实 HTTP 入口的网关层已恢复**：`/healthz`、`/openapi.json` 和 `/api/v1/auth/status` 可访问；匿名 CLI 请求的 `/api/v1/auth/me`、`/api/v1/catalog/skus` 和 `/api/v1/analytics/tables` 均返回 `401 APP_LOGIN_REQUIRED`，说明请求已通过网关校验但仍缺少应用会话。本轮没有伪造 Cookie、owner 或可信网关 Header。
- **账号状态已按当前表结构只读核对**：`app_accounts` 有 `6` 个 active 账号；`admin` 的 `must_change_password=0`，其余 `5` 个演示账号的 `must_change_password=1`。没有读取或输出密码哈希，账号存在不等于当前拥有可用登录凭据。
- **N1 处理容器状态**：`zhanggui-offline-ocr-1` 为 `Exited (137)`，`zhanggui-offline-knowledge-ingest-1` 为 `Exited (0)`；当前 `KNOWLEDGE_INGEST_ENABLED=false`。本轮没有启动 OCR、没有解析 PDF、没有向量化、没有写入索引或修改发布指针。
- **阶段 1 阻塞条件**：受控可信网关已经配置，但真实应用会话尚未进入当前 CLI 验收上下文；需要有效的应用登录会话或可审计的 Cloudflare Access 受邀会话，才能继续真实 HTTP L1 矩阵。身份条件具备前，只推进不依赖登录的证据整理和 N1 受控预演准备。
- **2026-12-20 认证回读**：`scripts/capture-l1-http-preflight.py` 生成 `.deploy/thesis-evaluation/l1-http-preflight-20261220.json`；只读访问 `http://127.0.0.1:5190/api/v1/auth/status` 返回 `200`，匿名业务请求返回 `401 APP_LOGIN_REQUIRED`；公网入口预检在 TLS 校验阶段失败，报告为证书已过期，未绕过证书校验。当前证据只确认本机网关层可用，尚未形成真实应用会话或公网业务 HTTP 验收。
- **2026-12-20 发布门禁审计**：`scripts/audit-thesis-release-gate.py` 生成 `.deploy/thesis-evaluation/release-gate-audit-20261220.json` 和同名 Markdown；评测复现工程为通过，产品门禁 `10` 项中 `2` 项具备证据、`8` 项仍阻塞。该报告只读取现有材料，不改变 `production_enablement=false` 或 `ready=false`。

### 后续补全计划（按门槛执行）

| 阶段 | 目标 | 需要补全的工作 | 完成判据 |
| --- | --- | --- | --- |
| 1. N1 数据闭环 | 区分历史失败与当前资料缺口 | 79 个历史版本已确认被发布版本替代，保留审计、不批量重试；另选确需恢复且具备合格缓存、来源和权限的单份候选，安排审批、执行、索引对账和回滚证据 | 不修改历史状态或破坏现有发布指针；真实恢复须有合格候选、明确授权和单份可回滚证据 |
| 2. L1 真实 HTTP | 形成真实身份下的运行证据 | 使用有效 Cloudflare Access 会话，或由受控网关注入已配置的可信身份；完成取消回执丢失、失租接管、Worker 重启、SSE 续读、owner 隔离和 WAN 失败矩阵 | 真实 HTTP 报告能关联身份、源码/镜像和请求结果；不使用伪造 Cookie、owner 或可信网关 Header |
| 3. N2/L2 质量 | 把有限样本扩展为可答辩的质量证据 | 补充知识答案逐题评分和跨能力样本；保持 Legacy/Compact 分开，继续记录 TTFT、模型往返、数据库执行和参数指纹；Compact 无稳定收益前保持关闭 | 报告按题型、分母和错误类型出具；答案事实评分、证据支持和范围正确性分开统计；不能用检索命中率替代答案准确率 |
| 4. N3/N4 产品闭环 | 补齐数据授权与真实页面恢复 | 对 `550/554` 个缺少确认手工关联、`553/554` 个缺少默认图片的 SKU 建立来源和人工确认流程；在真实登录页面补做浏览器恢复、引用操作、跨页面状态和权限边界 | 每条映射有证据和确认记录；真实登录验收与隔离合成验收分开出报告 |
| 5. 发布门禁 | 判断是否具备可发布条件 | 固定当前源码 SHA、镜像 ID、配置哈希和部署来源；完成认证、回滚、故障关闭和关键入口回读；确认工作树改动已纳入目标构建 | 只有认证、故障矩阵、回滚和回读全部满足门槛时，才单独评估 `production_enablement`；在此之前保持 `ready=false` |
| 6. 论文与答辩 | 将工程证据转换为可复核结论 | 绘制 RAG、Text2SQL、MCP 三张主结果图和一张系统边界图；为每张图标出分母、样本来源、指标和限制；准备固定快照演示 | 论文每个结论都能回链到报告和源码；演示不依赖临时生产写入或未记录的模型结果 |

当前优先解除真实 HTTP 身份条件并准备跨能力质量材料；N1 不再以这 79 个历史版本作为批量恢复对象。未经单份范围批准，不启动 OCR/入库批处理；生产算法开关仍关闭，隔离 ASGI 或合成浏览器结果不能写成真实 HTTP/生产结论。

### 后续工程执行顺序

1. **L1/L4 运行故障矩阵**：隔离 HTTP/API、取消回执、失租接管、Worker 强杀和 TCP SSE 恢复已有新证据；继续补公网/WAN、浏览器恢复、多副本公平性和生产开关回滚证据。
2. **L2 可比延迟实验**：当前轮已记录 TTFT、模型往返、数据库执行和参数指纹；继续保持“同路由对照”标识，不把 20 组论文配对和其他历史样本合并，未证明稳定收益前保持 Compact 关闭。
3. **L4/N2 运行质量**：契约和有限跨能力流程已有证据；继续补 SSE/WAN/浏览器恢复、完整跨能力运行样本、无证据拒答和答案质量人工评分。
4. **L3/N1/N3/N4**：在不改生产索引的前提下评估检索重排收益；N1 先寻找可审计的历史缓存来源，N3 先补充真实品牌型号和授权依据，再推进知识缓存恢复、选型授权衔接和前端状态闭环。
5. **发布门禁**：固定源码 SHA、镜像、配置和部署来源，完成认证、回滚和故障证据后，独立评估是否开启功能开关。

### P0：固化可复现证据

1. 新增复现清单，记录模型 alias、运行配置非敏感哈希、源码哈希、容器镜像标识、题集哈希、答案快照哈希和人工复核人/日期。
2. 新增离线打包脚本，自动生成论文附录所需的 JSON/Markdown 摘要；禁止写入 API Key、业务数据正文和完整模型回答。
3. 对现有 7 个评测套件执行一次清单校验，固定报告生成时间、输入哈希和已知限制。

### 已完成：独立泛化集

1. 新增至少 2 份未参与当前冻结集的厂商手册，按手册和型号划分开发集与评测集。
2. 形成 12–16 道新的人工金标题，其中包含正向证据题、跨型号边界题和无证据拒答题；不把当前 16 题改写后当作新样本。
3. 在 Dense、BM25、Hybrid 三种检索设置下重复同一评测，并报告证据召回、范围错配和延迟；只有独立集结果稳定时才讨论泛化。

### 已完成：RAG 重排消融

1. 固定同一题集、模型、缓存状态和 Top-K，比较无重排、当前重排和不同重排预算。
2. 记录逐题证据命中、目标覆盖、范围错配和时延分布；不把不同缓存状态的时延合并比较。
3. 若重排没有稳定收益，论文如实保留负结果，并说明成本变化。

### 已完成：统一受控实验入口

1. 将题集校验、只读运行、结果提取、哈希记录和报告构建统一到一个可重复入口；现有报告脚本继续作为离线汇总层。
2. 对 Text2SQL 已记录模型身份、Schema 版本、逐题 SQL、结果快照和结构化回退字段，保留 Compact/Legacy 配对数据；回退类别是固定题集定义，不等同于模型链路错误堆栈。
3. 对 MCP 保留源码契约、本机验收、公网验收三类证据的独立边界，不合并成单一准确率。

### P2：论文与答辩交付

1. 根据三条研究问题制作 3 张主结果图和 1 张系统边界图，正文同时列出分母、数据范围和限制。
2. 编写“方法—对照—结果—限制”四段式答辩讲稿，重点解释为什么 Hybrid、受控 Text2SQL 和 MCP 边界分别需要不同指标。
3. 准备一次只读演示流程：知识问答证据引用、无型号澄清、问数安全回退和 MCP 权限拒绝；演示数据使用固定快照。

本阶段未修改或执行测试；Text2SQL 新报告使用后端虚拟环境执行只读 Meta/DW 对账，不调用模型且未写入数据库；manifest 和复现包构建为离线整理。此前四道边界题快照使用了当前 API 容器的只读数据库目录查询、Embedding 和模型调用；未写入数据库、未访问 PDF、未重建索引、未调用 MCP 协议。
