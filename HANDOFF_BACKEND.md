# 掌柜智元后端实施交接

## 1. 当前总目标与验收标准
本轮按用户确认完成 B7–B9，并将工作区源码推送至 master、部署现用生产后端。履约单步推进，售后按明细版本和实收量结算，切轮保留原审计，旧请求不能写入新轮。

## 2. 已完成改动清单
- 提交 46f39a4，后续 a736263 仅含前端改动。backend/src/zhanggui/commerce/fulfillment.py 统一节点与额度判定，postsales.py 实现审核、验收、库存与分摊，operations.py 的 submit_claim、reset 在轮次保护下处理单笔写入与原键重放。
- 同目录 schemas.py、service.py 与 backend/src/zhanggui/api/routes/commerce.py 接入版本、权限、包裹及售后。scripts/public-access/routes.mjs 已同步至 Cloudflare 和本机 Origin。
- 通过云助手恢复已有的 MySQL、etcd、MinIO、Milvus、Elasticsearch 容器。仅在平台库执行 backend/migrations/0023_platform_commerce.sql、0024_commerce_dictionary.sql，新建单一轮次、366 个库存余额、地区与承运商字典，未重跑旧迁移。

## 3. 当前状态与已运行检查结果
已部署，待业务验收。git diff --stat、git diff --cached --check、Python ast.parse（204 文件）、node --check 均已执行。旧增量构建脚本离线安装可选 mcp==2.3.0 失败，改用标准 backend/Dockerfile 构建成功。现用本机 production API 与 Worker 的 265 个源码、资源及迁移文件摘要相同且与工作区一致。Docker 健康，healthz 为 ready，Worker 空闲、心跳新鲜，日志未见扫描和队列重试错误。Origin 指纹一致，Cloudflare 路由回读一致，隧道 healthy，4 个连接。未运行测试或执行交易与重置验收。

## 4. 未完成事项与下一步第一条指令
C 阶段另做。若获授权进行业务验收，先在受控环境核对基于版本的并发重放、部分验收库存和轮次切换，勿直接重置生产轮次。

## 5. 关键约束与已排雷结论
保留已有 production-cache-override.yml，新增本地发布覆盖 .deploy/release-46f39a4ed697ec0711c63dbb7039caa10bdcfe8f/backend.yml。镜像版本按完整提交号固定，回退镜像 zhanggui-backend:rollback-558539ccb37d。旧镜像不含新版交易保护，回退前必须停写。本机 Docker、Origin、Cloudflare 隧道与 ECS 数据容器都需在线。未更改旧 ECS 应用版本或切换回源。

---

## 历史记录（B5、B6，状态以上方为准）

### 1. 当前总目标与验收标准
完成第五轮 B5、B6 后端交易链路，使创建、支付、取消和到期在平台事务内按原键只执行一次，缺货整单拒绝、变价整单重新确认、到期库存只释放一次，并在轮次、归属、版本和字典保护完整后开放交易写入。

### 2. 已完成改动清单

以下路径均相对 `backend/src/zhanggui/`，保留工作区中其他既有修改。

- `api/routes/commerce.py` 开放新协议 `POST /commerce/orders`、`/pay` 和 `/cancel`，统一通过 `OperationService` 进入原键事务。物流、售后和重置旧写入仍保持拒绝。
- `commerce/checkout.py` 延续创建、支付和取消领域命令。创建先受理原键，再在平台事务内核字典、逐行确认价、整单库存和虚拟收货。支付与取消先裁决到期，再核版本和状态，分别处理待支付释放与已付待发货回补。已取消且原因是 `expired` 的新命令优先返回 `ORDER_EXPIRED`。
- `commerce/expiry.py` 增加带批量上限的 `lock_due_orders` 和 `scan_due_orders`。扫描按当前轮次锁待支付订单及明细，再锁 SKU 余额，调用同一整单释放逻辑。系统到期回执使用独立键，订单行锁和唯一流水约束防止重复释放。
- `commerce/service.py` 的订单详情能力按本人当前沙箱状态返回 `can_pay`、`can_cancel`，列表、详情、报价和创建继续在读路径中按需清算相关到期订单。
- `worker.py` 启动独立到期扫描循环，扫描异常只记录并等待下一轮，退出时与任务 worker 一起取消。`core/config.py` 增加 `COMMERCE_EXPIRY_SCAN_INTERVAL_SECONDS`，默认 30 秒。
- `commerce/schemas.py`、`commerce/operations.py`、`migrate.py`、`migrations/0023_platform_commerce.sql` 和 `migrations/0024_commerce_dictionary.sql` 沿用本轮已落盘的 1–50 SKU、1–999 数量、平台字典和原键模型。0024 仅在地区或承运商表为空时写入演示字典。

### 3. 当前状态与已运行检查结果

当前为「代码已接入，未实际业务验收」。已执行 `Get-Content`、`rg`、`git status --short`、`git diff --stat`、`git diff --check`，并用 Python `ast.parse` 对本轮涉及的后端 Python 文件做语法诊断，均无报错。未生成、修改或运行测试，未构建，未执行数据库迁移，未查询或改动业务数据，未提交或部署。未产生并发、库存或到期数据验收结论。

### 4. 未完成事项与下一步第一条指令

1. 先读取 `HANDOFF_BACKEND.md`、`HANDOFF_FRONTEND.md` 及本轮涉及的 checkout、expiry、operations、service、commerce 路由、worker、0023 和 0024，再核对前后端协议字段。
2. 在获得明确授权后，针对真实部署环境分别核对迁移状态、运行日志和受控业务场景，重点确认同键重放、两人争库存、到期与支付并发、版本冲突及轮次变化。当前不得自行迁移或操作业务数据。
3. 后续 B7–B9 仍未实施，履约、明细售后和后台重置入口继续保持关闭。

### 5. 关键约束与已排雷结论

- 交易写入必须经过 `OperationService.submit`，禁止路由先查后写、静默换键或按 SKU 删除清单。
- 缺货或变价在同一次锁定判定中一次返回，整单不创建、不新增库存占用。报价不预留库存。
- 到期释放必须先提交订单状态、库存流水和系统回执，再向支付或取消返回 `ORDER_EXPIRED`。到期释放与后台扫描、详情、列表、报价共享同一规则。
- 旧轮、归档、真实订单和后台读取权限继续隔离。0023、0024 只登记迁移文件，尚未应用到数据库。
- 本轮没有运行测试、构建或数据库操作，不能将静态语法诊断表述为业务验收通过。

## C 阶段联合实施记录

### 1. 当前总目标与验收标准
按 03 计划、第三轮 API §6–7 和第四轮交互 §10 实施 C1–C9。只恢复指定任务，补充按原交互处理，普通资料、历史引用、图件和原件均按当前授权读取，管理、上传和恢复各自核权。以下是本轮结束时的状态，优先于早期检查点。

### 2. 已完成改动清单
路径相对 backend/src/zhanggui/。
- C1–C3　storage/repository.py、api/routes/{platform,workspace_intelligence}.py、unified/repository.py、mcp/tools.py 完成任务 SQL 投影、授权统计、指定快照、连续事件批次、等待目标及客服问题核对。SSE 不缓存，按批复查父会话与资料依据。
- C4–C7　catalog/{application,comparison,quality,repository,service,context,capability,validation,evidence}.py、api/routes/catalog.py 将当前账号带入商品读取、规格来源、商品快照和预览。移除含资料授权的商品结果缓存。knowledge/{capability,governance,media_resolver,originals,visual_evidence}.py、knowledge/ingestion/repository.py、api/routes/knowledge.py、api/media_router.py、unified/{capability,repository}.py、orchestration/delivery.py、storage/repository.py 复核当前修订、补充两端、订单授权、手册适用关系、历史回答、SSE 和媒体资源。MCP 文档列表按本人范围筛选后分页，原件元数据核对发布版。
- C8　backend/migrations/0025_knowledge_visibility.sql、migrate.py、knowledge/ingestion/models.py、knowledge/visibility.py、api/routes/{knowledge,knowledge_uploads}.py 接入独立版本、旧授权初始化和治理过滤。0025 依赖 0019_catalog_evidence_preview.sql，单独迁移入口已登记依赖。未操作数据库。
- C9　api/routes/{knowledge_uploads,knowledge_recovery}.py、knowledge/ingestion/{repository,upload_worker}.py、knowledge/recovery.py 按本人取回执和确认目标。RecoveryService.execute 分两次事务提交索引回读和发布，原命令已索引时只继续发布。

### 3. 当前状态与已运行检查结果
进行中。C1–C9 已完成本轮代码实施及静态核对，行为验收未运行。npm.cmd --prefix frontend run type-check（vue-tsc --noEmit）最终退出码 0，旧 Composer.vue 两处类型错误未复现。Python 3.12 内存 compile 和 symtable 静态检查覆盖 40 个改动或新增源码，未报语法错误或未解析全局符号。git diff --stat 与 git diff --check 已核对，后者退出码 0。PowerShell 管道捕获外部输出时出现 Access to the path ... is denied，改用 Select-String 和 Python subprocess 读取成功。统计含并行修改。新增文件不计入 git diff --stat。

### 4. 未完成事项与下一步第一条指令
1. 先完整读取两份 HANDOFF 的 C 阶段、docs/superpowers/plans/2027-01-01-zhanggui-frontend-03-history-knowledge-p1.md、第三轮 §6–7、第四轮 §10，并对照 git status --short 核实并行变化。
2. 优先在明确获准的隔离环境验证 0019 和 0025 的首次及重复执行、MySQL 任务投影、交互并发、撤权后 SSE 与旧签名、恢复索引成功但发布失败后的原命令续办。没有测试或迁移执行授权时仅做静态核对，不能把计划复选框改为已验收。

### 5. 关键约束与已排雷结论
不覆盖并行工作，不丢弃已有修改。未运行自动测试、浏览器验收、迁移、真实上传、恢复、AI 请求或部署，未提交。可见性不替代商品确认与客户授权。不得以最新任务、同名文件、相同页码或旧签名替代原凭据。新文件 backend/migrations/0025_knowledge_visibility.sql、frontend/src/services/run-recovery.ts、frontend/src/composables/useRunHistory.ts 及两份交接当前均未跟踪。

### C 阶段最终复核（静态已完成，行为待验收）

- 已按 03 计划、第三轮 §6–7、第四轮 §10 复核任务、交互、客服授权、媒体、可见性与恢复。未改业务代码和迁移，未勾选验收项。
- C1–C3　`api/routes/platform.py` 的 `submit_interaction_input` 在 `create_input_run` 事务提交后检查执行器，可能已交接仍返回 503。`unified/repository.py` 的 `CaseRepository._command` 关闭与原键重放未沿用详情的客户核验。独立 service 与 auto 分支的历史客户依据需复核。
- C5–C8　`knowledge/visibility.py` 独立版本与发布指针分离。`migrate.py` 已登记 0025 并先运行 0019，0019 动态 DDL 含双引号字面量，需核对 MySQL sql_mode。未做首次或重复执行。
- C9　`knowledge/recovery.py` 的 `execute` 分事务持久化 indexed_pending_publication 和 published，已保存检查点时同键跳过索引。向量写入成功但检查点提交前中断仍有重放窗口。
- C3/C7　`validate_customer_access` 只从 service_case 和 service_context 提取客户。独立 `service/flow_executor.py` 保存 service.slots，`unified/capability.py` 的 execute_direct 移除内部上下文，`orchestration/auto_router.py` 的 _combine 主要保留结果块。上述路径无法统一证明历史任务、消息及 SSE 的当前客户授权。
- C7　`orchestration/suggestions.py` 读取回答摘录生成建议，缓存键仅含模式、问题与标题，缺账号和授权范围。`api/routes/workspace_intelligence.py` 的 get_run_suggestions 只查本人任务与未删父会话，不复核回答依据。`knowledge/visual_evidence.py` 的无 run_id 分支只核验原件权限和当前发布版，须与历史引用区分。
- C9　`knowledge/recovery_writer.py` 的 finish 校验集合、数量、切片和内容。原键续办依据关系库已保存的索引回执，不重新回读向量库。不同批准键没有针对同一修订的共同索引检查点。上传回执仅返回结果文档，无法由该字段单独证实原 job 的修订。
- 对账　`api/schemas.py`、`storage/models.py`、`core/cache_invalidation.py`、`backend/migrations/0019_catalog_evidence_preview.sql` 沿用现状。`backend/migrations/0025_knowledge_visibility.sql` 仍未跟踪。复核仅修改本交接的 C 阶段记录，未重跑 Python 静态检查或测试。
- 下一步优先核对客服授权、衍生建议和命令回放，随后处理交互受理与索引中断窗口。未经授权不测试、迁移或写入业务数据。保留其他窗口改动。

### C 阶段第 4 项后续实施（优先于上方同项复核结论）

- 目标与状态　管理列表展示独立可见性，恢复中断与不同命令重试时跳过已匹配的切片，发布前重新核验实际索引。代码已完成，行为待验收。
- `backend/src/zhanggui/knowledge/ingestion/repository.py` 的 list_documents 仅给管理列表增加 visibility 投影。沿用独立可见性表缺记录按私有的规则。`backend/src/zhanggui/mcp/resources.py` 的 read_resource 传入 principal.owner_id，与工具入口一样先授权再分页。
- `backend/src/zhanggui/knowledge/recovery_writer.py` 的 expect、_read、_matches、upsert、finish 核对批准缓存和实际切片。按启用的集合分别强一致读取，跳过匹配行，拒绝跨文档或跨修订冲突。只刷新本次写过的集合。
- `backend/src/zhanggui/knowledge/recovery.py` 的 replay_cache、_index、execute 在修订锁和原命令检查点基础上，发布事务再次只读核验索引。回读不一致返回冲突，依赖暂不可用时保留原命令。GET 回执不执行恢复。此方案复用实际索引，不新增数据库字段或跨账号命令引用。
- 已执行 4 个 Python 文件的内存 compile 和 symtable、前端类型检查、git diff --stat 与 git diff --check，静态检查通过。未运行测试、迁移、真实恢复或部署。无须变更真实记录，未启动云资源。
- 下一步在获准的隔离环境核对中断、同修订不同批准键、索引缺失或失配、暂时不可用再续办。不同存储系统之间仍无分布式事务，不能承诺外部写入恰好一次。保留其他专项未完成项。若后续需要改真实业务数据，按用户要求先通过阿里云 MCP 启动并核实对应数据库和容器。

## AI 工作台专项目录
### 1. 当前总目标与验收标准
AI 工作台问数、证据与文档增量更新优化。精确搜索优先，避免跨修订引用、降级重引被过滤段与无效模型调用。详见 WORKSPACE_DESIGN.md。
### 2. 已完成改动清单
路径相对 backend/src/zhanggui/。analytics/deterministic.py、orchestration/auto_router.py 扩展已批准聚合的分组排序与识别。api/routes/workspace_intelligence.py 的商品搜索和 knowledge/ingestion/repository.py 的 list_documents 增加分页前相关度。knowledge/retrieval.py、knowledge/capability.py 限制技术词提升、降级候选、勘误顺序和正文预算。knowledge/ingestion/embedding_reuse.py、pipeline.py、upload_worker.py 按同来源相同正文复用历史向量，vector_writer.py 核对正文和页码。knowledge/recovery.py、knowledge/recovery_writer.py 允许定位框留在已审批缓存，重放不携带额外集合字段。
### 3. 当前状态与已运行检查结果
源码已接入，未业务验收。已执行 git diff --stat、git status --short、git diff --check 及 12 个相关文件的 Python ast.parse。Docker 只读查看后确认既有本机 API /healthz 返回 ready，POST /api/v1/sessions 返回 401 AUTHENTICATION_REQUIRED「请通过受邀入口访问。」未创建客服任务，未收到 AI 回复。未执行自动测试、业务写入、迁移、索引重建、提交或部署。
### 4. 未完成事项与下一步第一条指令
先核对当前分支与 WORKSPACE_DESIGN.md 所列 12 个后端目标。后续仅在有正常受邀登录上下文与验收授权时检验实际接口、排序和增量复用。精度、延迟与节省比例均未测量。
### 5. 关键约束与已排雷结论
共同开发的权限模型、迁移及任务恢复由其他改动维护。本轮不绕过认证，不切生产源。恢复重放传 chunk_id 列表，常规入库额外传预期元数据。复用只省向量计算，发布前仍需写入新修订并核对。
<!-- end-workspace-focus -->
