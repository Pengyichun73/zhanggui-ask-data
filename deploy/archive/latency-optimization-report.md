# 全链路低延迟源码实施报告

后续状态：本文件记录静态实施阶段；运行修复、真实验收及正式配置启用见 `latency-completion-20261207.md`，不要将下述历史“尚未执行”误当作最新状态。

## 本轮结论与边界

本轮已实施问数批量召回、保守快路径、数据库上下文预取、真实模型流适配、渐进事件持久化与前端归并，以及轻量耗时观测。它是**未经过运行验收的代码版本**，不是已上线的低延迟成果。

严格遵守本轮限制：没有编写或修改测试，没有运行 pytest、真实模型、检索、压测或前端构建；没有启动/停止服务、构建镜像、导入数据、重建索引、提交、推送或部署。上一轮未提交的代码、测试修改和设计资产均保留，本轮不把它们再次当作已验收成果。

32.25s、15.67s、23.08s 等均为历史样本；本轮没有新的 ACK、TTFT、TTFR、E2E、P50/P95 数值，全部新目标**待验证**。

## 1. 依赖与连接链核对

依据当前 `backend/pyproject.toml`、本机已安装包的 METADATA 和客户端实现核对：

| 本机包 | 静态读取版本 |
| --- | --- |
| LangChain / Core / OpenAI | 1.5.2 / 1.8.5 / 1.8.5 |
| LangGraph | 1.2.25 |
| PyMilvus | 3.0.4 |
| Elasticsearch Python | 8.19.3 |
| HTTPX | 0.29.0 |
| SQLAlchemy | 2.1.9 |

这不是容器实际安装版本或远端服务版本的验证。本机源码确认 `BaseChatModel.astream`、Milvus 多向量 `search(data=[...])`、ES `msearch(searches=[...])` 和 LangGraph 多起点 `add_edge([...], end)` 存在；没有据此宣称模型网关的 `stream=true` 已验证。

官方流式参考：[LangChain Streaming](https://docs.langchain.com/oss/python/langchain/streaming)。实现使用普通 `astream()`，未采用文档中较新的、未经当前网关核实的 Agent Stream v3 协议。

部署源码已核对：Nginx 已关闭代理缓冲并保留长读超时；本机 origin 使用 `incoming.pipe(response)`；Cloudflare Worker 使用 `new Response(response.body, ...)` 透传。没有发现必须修改的整包响应读取，因此本轮未修改这些代理配置，未调整 DNS、Access 或 Vercel。真实链路的压缩、分块与首字节仍需后续验收。

## 2. 优化前后的关键路径

### 智能问数

原路径：关键词模型 → 批量向量化 → 每词字段/指标 RPC + ES 请求 → 合并 → 独立筛表/指标模型 → 日期和版本两次读取 → SQL 模型 → 安全校验/EXPLAIN → 执行。

新快路径：当前元数据上的确定性识别 → 批量向量化 → 字段、指标、取值三路批量召回 → 确定性范围裁剪 → SQL 模型 → 原安全校验/EXPLAIN → 执行。

数据库日期/版本现在合为一条 SELECT，并从图开始独立预取。`generate_sql` 使用明确的 AND 汇合边，等待表、指标与数据库上下文三者完成，不能因上下文先返回就提前生成 SQL。DW 会话不与其他 DW 查询并行共享。

快路径目前只覆盖受限的已登记指标汇总、明确地区分组和单一年份/今年/去年。它要求当前 meta 与批准口径一致、整段问题被语法/词典消耗；未知词、多年份、复杂筛选、状态要求、同比环比、陌生维度及歧义回退原模型路径。它不是通用确定性语义解析器。

快路径从当前元数据补入必要表列与指标，避免单纯依赖向量命中；保留主外键和 LEFT JOIN/NULL/币种等原有规则。没有生成新的业务口径、线上指标或 SQL 模板。

### 知识问答

范围/版本确认 → Embedding → Milvus → 有界并发 Rerank → 真实 `astream` 消费 → 最终发布复核。单次检索复用本请求已经读取的文档目录，最终复核仍重新读取，不将该目录当成跨请求永久缓存。

Rerank 每批大小、返回评分、父片段取最高窗口分及排序规则保持；并发数默认 2，同一重排生命周期复用 HTTP Client。供应方明确错误仍沿用向量顺序回退，不默认跳过 Rerank。

模型对象按 executor 生命周期复用，减少重复 SDK Client 创建。只转发 text/text_delta，不转发结构化 reasoning 或工具参数；没有更换低能力模型、设置未经评估的推理模式或截短关键证据。输出超过正文预算会显式报错，不静默裁切成成功答案。

### 统一服务

确定客户、订单和商品 → 独立并行业务目标 → 每个目标重新核对授权/订单归属，知识目标另核对 SKU/资料关联 → 可选独立块交付 → 全部分支结束 → 保留原最终复核、服务状态与终态结果。

不会额外调用总结模型。服务问题仍保持运行中，不能把某个分支返回误显示为整个问题已解决。

## 3. 调用次数变化（源码推导，非实测）

| 项目 | 原逻辑 | 本轮新逻辑 |
| --- | --- | --- |
| 口径明确的普通问数对话模型 | 2～4 次 | 快路径满足条件且启用时 1 次；纠错另加 1 次 |
| 复杂问数模型 | 2～4 次，必要时纠错 | 保留原慢路径，不承诺减少 |
| 字段向量 RPC，K 个词 | K 次 | 1 次，返回 K 组 Top-K；原逐词顺序合并去重 |
| 指标向量 RPC | K 次 | 1 次；同上 |
| ES 取值 RPC | K 次、有限并发 | 1 次 `_msearch`；任一子查询失败明确报错 |
| 数据库日期/版本读取 | 2 次且在筛选后 | 1 次，并与召回/模型阶段重叠 |
| 单次 RAG 目录读取 | 执行与检索重复读取，再最终复核 | 检索可复用本次目录，最终复核不删 |
| Checkpoint writes | 同事务逐条 INSERT/upsert | 按负索引覆盖/普通索引不覆盖分组，每组最多 32 行一条 upsert |
| 空闲队列检查 | 每轮先 reaper，再 claim | claim 同时处理过期/无租约任务及取消；不再每轮先额外扫一次 reaper |
| 事件写入 | 每次进度独立事务 | 开启渐进交付后最多 32 事件同事务，保留逐事件序号 |

Checkpoint 主键、负索引覆盖与普通索引“已存在不覆盖”的语义、事务与租约 fence 都保留。没有为了减少查询绕过授权、checkpoint 或 EXPLAIN。

默认轮询源码从 0.5s 调整为 0.1s，但真实 `.env` 未读取或修改，已有显式配置仍优先。更频繁轮询可能增加空闲 SELECT；跨云 RTT 仍可能使调度超过 200ms。后续需同时测调度分布与数据库开销，不能将 100ms sleep 当作 100ms 调度承诺。

## 4. 主要文件与函数

| 路径 | 主要变更 |
| --- | --- |
| `analytics/fast_path.py` | `identify_query`，保守确定性识别 |
| `analytics/nodes.py`、`state.py`、`graph.py` | 快/慢路径状态、批量召回、明确汇合、上下文预取 |
| `analytics/milvus_repository.py`、`es_repository.py` | `search_many`，原单项接口保留 |
| `analytics/repository.py` | `context_info` 合并日期/版本读取、元数据/SQL 耗时 |
| `analytics/providers.py` | Rerank HTTP Client 生命周期复用及耗时 |
| `knowledge/capability.py`、`prompts.py` | SDK 流消费、目录复用、Rerank 并发、紧凑回答要求、发布门禁 |
| `orchestration/delivery.py` | `EventBuffer`、`TextDelivery`、`apply_delivery`、稳定块标识 |
| `workers/runner.py` | 每任务有界缓冲、终态前 flush、租约范围内绑定事件 sink |
| `storage/repository.py` | 批量持久化、运行中快照、重认领/失败/取消重置 |
| `unified/capability.py` | 独立分支发布、分支授权/订单/资料复核 |
| `service/checkpoints.py` | 保留 fence 的分组多行 upsert |
| `core/performance.py`、`logging.py`、`orchestration/harness.py` | 轻量分段日志及白名单 |
| `api/dependencies.py`、`api/routes/platform.py`、`api/schemas.py` | 授权观测、事件交付观测、快照游标/尝试号 |
| 前端 `content-events.ts`、`run-events.ts`、`types.ts` | 增量、版本、尝试号、重放与快照归并 |
| 前端 `result-contract.ts`、`ResultBlocks.vue` | 保存稳定键，按不可变交付版本复用解析结果，减少无关表格重复解析 |
| 前端 `platform.ts` | rAF 合并，恢复时立即展示已批准快照块 |
| 前端 `performance.ts`、`api.ts` | 可选 ACK、首结构化结果及下一帧渲染观测 |

表内后端路径以 `backend/src/zhanggui/` 为根，前端以 `frontend/src/services/` 为根（组件、types、platform 路径见源码）。

## 5. SSE/快照协议与兼容性

保留 `id/event/data`、已有 `progress`、任务生命周期事件及 `Last-Event-ID`。新增：

- `content.delta`：`block_id`、单调 `version`、`order`、`attempt`、`offset`、`offset_unit=codepoint`、真实正文增量。
- `content.completed` / `block.upsert`：同一稳定标识的完整块替换。
- `block.invalidated`：接收端与存储端支持按版本删除；失败/取消当前使用整组 `blocks.reset`。
- `blocks.reset`：重认领、失败、取消时清除本尝试的未定稿视图。

正文 offset 按 Unicode 码点计数，前端没有使用 UTF-16 length 冒充码点位置，避免中文/emoji 导致增量错位。

每任务缓冲最多 64 项；持久写批最多 32 项；初始合并窗口 100ms，正文结合长度合并，短增量可等待最多约 400ms 后尝试刷新，另受授权/数据库时间影响；正文最多 64000 码点，单次增量最多 4096 码点。不是每 Token 执行 INSERT。超大独立块不走早期事件，保留最终快照，不通过截断假装成功。

只有 MySQL 中已提交的事件和快照被 API 读取，本地缓冲只用于同一 Worker 内合并，不充当 API/Worker 之间的传输队列。终态前等待缓冲提交；租约/attempt 不匹配拒绝写入；失败/取消清空未定稿快照。事件按序消费，重复序号忽略，增量 offset 不匹配触发恢复；最终仍读取权威快照。

`GET /runs/{id}` 新增可选兼容字段 `attempt`、`last_event_sequence`。运行中 `result` 可有已批准的 `blocks` 和 `delivery` 版本索引；终态保留原结果结构。现有业务实体、表字段、主键和 REST 路径未改变，无 SQL DDL 迁移。旧客户端仍能等待原终态结果；要获得增量体验，必须升级前后端并进行协议验收，不应只更新 Worker。

引用正文及原件访问规则没有放宽：引用卡片仍随最终结果交付；PDF 原件仍要求本人已完成任务的真实引用。旧版无处理版本的知识片段不参与提前 Token 发布。

## 6. 公开 Token 的安全阻断点

**现有默认语义仍是最终复核通过再公开正文。** `astream` 消费能力与公开 Token 交付是两回事。

代码提供逐批发布前文档/版本校验；统一服务还提供当前客户授权、订单归属与 SKU/资料关联检查，最终复核仍保留。但逐批查询并不等于跨库原子锁定的、不可撤销授权：不能把发布后的 invalidation 当成泄露修复。因此 `KNOWLEDGE_TOKEN_DELIVERY_ENABLED=false`，不会默认改变原产品安全语义。

若将来选择“每批发布时授权有效即可交付”的产品策略，需明确历史事件读权限、撤权/版本变更时已经交付内容的处理规则，并实测竞争窗口后再开启。若仍要求“完整生成后的最终复核决定整段是否可见”，则不能提前公开 Token；需另行设计可接受的不可变发布/授权快照边界。本轮没有为了达标长时间锁住订单或授权行，没有新增未经验证的跨库事务/发布租约。

这项安全语义仍是人工审定/后续实施事项，不宣称公开知识首正文已达 3 秒。

## 7. 开关与回退

| 设置 | 源码/模板默认 | 含义 |
| --- | --- | --- |
| `ANALYTICS_BATCH_RETRIEVAL_ENABLED` | true | 关闭后恢复逐词接口 |
| `ANALYTICS_FAST_PATH_ENABLED` | false | 需普通/歧义样本质量对比后启用；关闭走原模型链 |
| `PROGRESSIVE_DELIVERY_ENABLED` | false | 需前后端、恢复、租约验收后启用独立块与事件合并 |
| `KNOWLEDGE_MODEL_STREAMING_ENABLED` | true | 使用 SDK astream 消费，公开交付另受门禁；网关不兼容时关闭，保留 ainvoke |
| `KNOWLEDGE_TOKEN_DELIVERY_ENABLED` | false | 不能在未解决上节安全语义前直接开启 |
| `KNOWLEDGE_RERANK_CONCURRENCY` | 2 | 可设 1 降回串行 |
| `APP_WORKER_POLL_INTERVAL_SECONDS` | 0.1 | 真实环境覆盖优先；数据库开销过高可恢复 0.5 |
| 前端 `VITE_PERFORMANCE_LOGS` | 未设置即关闭 | 仅记录 ID 与数值，不含问题/答案；属于构建时变量，本轮未构建 |

未修改真实 `.env`，未启用新增高风险开关；上述代码和默认值均未在容器运行中验证。回退不删除既有事件或业务数据，关闭开关并升级到匹配的前端/后端；已经写入的完整终态结果仍是权威记录。

## 8. 观测口径

- `authorization_ms`：身份校验与授权仓储读取分别记录；ACK 前还没有 run_id 的日志通过 request_id 关联任务回执。
- `metadata_ms`、`embedding_ms`、`milvus_ms`、`elasticsearch_ms`、`rerank_ms`、`sql_validation_ms`、`sql_execution_ms`、`persistence_ms`：各自进程内单调时钟。
- `llm_ttft_ms`：astream 首个可见 text 片段，不等于首条有用业务结论；非流式模型不伪造 TTFT。
- `llm_total_ms`：实际模型调用/流消费阶段；不把它当成用户 E2E。
- `queue_wait_ms`：首次认领用 UTC 创建/认领时间作估计；重认领或时钟倒挂记缺失原因，不伪造为零。
- `sse_delivery_ms`：发布墙钟到 API 发出事件的估计，包含写库与轮询，不代表公网和浏览器已收到；时钟倒挂记缺失。
- 前端 ACK 从实际 fetch 开始，不包括用户验证码输入；`frontend_render_ms` 是更新到下一帧的近似值。自动 TTFR 仅以真实结构化表格/SQL 为依据，知识正文有效性需后续人工/浏览器判定，不把占位或首个字当作 TTFR。
- 前端 `total_ms` 从实际任务 POST 到终态渲染；Worker `total_ms` 仅为执行阶段。两种作用域不可混算；并行阶段耗时也不能简单相加成 E2E。

复用现有日志脱敏白名单；不记录 Prompt、问题、答案、模型 Token 文本、认证 Token、密钥或完整配置。P50/P95 要按业务模式、快/慢路径、冷/暖连接、并发和是否用户选择分组，不能混成一个全站数值。

## 9. 本轮静态检查

- Python：91 份源码 AST 解析，无语法错误；没有导入或执行应用。
- 前端：45 份 TS/Vue 文件中的脚本通过 TypeScript parser 语法解析；没有模板编译、vue-tsc、vite build 或浏览器验收。
- `git diff --check` 通过。
- 已静态核对生产者/消费者、快照字段、尝试号、Unicode offset、终态 flush、取消/重认领清理、公共路由透传及旧接口保留。

静态检查不能证明类型正确、SDK 运行兼容、MySQL upsert、LangGraph 汇合、网络流式或竞争窗口已通过。

## 10. 尚未实施/仍待验证

1. 公开 Token 的强发布语义如第 6 节；默认不开启，不宣称该安全边界已解决。
2. 零 LLM 参数化 SQL 模板暂不实施。当前问题范围尚不足以证明所有筛选和指标语义完全可模板化。
3. 不增加跨请求 RAG/Embedding 结果缓存；在版本、模型、索引和授权隔离尚无验收前，不用缓存换正确性。
4. 不切换低能力模型或自动推理模式；真实 `group/auto` 路由的模型与流式能力尚未测量。
5. 现有历史记录主要按 owner 隔离，本轮未增加“撤销客户授权即禁读全部历史记录”的新语义。
6. 事件保留、模型连接生命周期、闲时轮询负载、慢客户端以及真实公网缓存/压缩还需运行验证；没有引入新清理服务。

## 11. 后续获授权的验收方案（本轮未执行）

1. 先做新增协议与快路径的单元/契约验证，并按新图拓扑及 SDK streaming 更新需要调整的旧测试替身；覆盖多起点汇合、NULL/时间/金额口径、批量前后召回、emoji offset、attempt 重置、取消/租约丢失、空输出、供应方部分失败和缓冲关闭。
2. 后端+前端同时以渐进开关关闭启动，确认原链路及原件权限无回归；再单独开启批量与快路径，逐题与慢路径对账，不能只比行数。
3. 开启独立业务块，制造慢 RAG 分支，检查订单/物流先到、全部目标后才终态；断线、重复事件、终态快照与旧客户端行为要分别验证。
4. 在审定正文发布策略后验证真正 stream=true：首文本、首有效答案与完整答案分别计时；生成中撤权/改版本必须验证，不依赖事后删除 UI 作为权限证明。
5. 每路径先小量样本，再经明确授权扩展 P50/P95；同时观察连接数、SQL/事件写入、空闲轮询、模型调用/Token、内存及慢客户端。未授权前不执行这些步骤。
