# 掌柜智元 · 项目进度与剩余任务计划书

2027-01-01 · 第五轮联合开发 · `master` · 源码基线 `8634cf1`

**第 3 节五项已完成源码调整，下一步是隔离环境验收。** 24 项均有实现。运行证据按实际部署版本单独记录，不能据此计算上线完成率。

| 任务书 | 代码已接入 | 本轮重点复核 | 近期重点 |
| --- | --- | --- | --- |
| 01 基础功能可靠性 P0 | A1–A6，共 6 项 | 无单列项 | 旧链接、删除、权限变化与 C 组联验 |
| 02 交易业务一致性 P0 | B1–B9，共 9 项 | 无单列项 | 核对旧数据来源、并发库存、到期、售后与切轮 |
| 03 历史记录与知识管理 P1 | C1–C9，共 9 项 | C1、C3、C4、C7、C9 | 优先验收交接、当前授权、商品咨询与上传修订边界 |

**判断方法**　按任务书编号归类，跨项问题只计入主责项。“已接入”表示已核对代码路径。静态检查不能证明跨端、并发、撤权或业务操作已通过验收。

## 1. 依据与版本变化

三册原件位于本地 `docs/superpowers/plans/`。文件名沿用 `frontend`，内容覆盖两端。`.gitignore` 忽略整个 `docs/`，下列矩阵保留了远端接手所需的编号、范围、代码入口与验收条件。

| 本地文件 | 对应内容 |
| --- | --- |
| `2027-01-01-zhanggui-frontend-01-reliability-p0.md` | A1–A6 |
| `2027-01-01-zhanggui-frontend-02-commerce-p0.md` | B1–B9 |
| `2027-01-01-zhanggui-frontend-03-history-knowledge-p1.md` | C1–C9 |

业务规则、API 契约和页面动作分别见本地 `docs/superpowers/specs/` 中的 `2026-12-31-zhanggui-round-2-design.md`、`2026-12-31-zhanggui-round-3-api-design.md` 和 `2026-12-31-zhanggui-round-4-interaction-design.md` 第 10 节。另见 [AI 工作台专项](WORKSPACE_DESIGN.md)。本地交接文件不随代码发布。

- `c2b2c10` 时的联合交接将 24 项全列为未来工作。`46f39a4` 已包含履约、售后和切轮。`8634cf1` 在 `a736263` 上提交了 115 个前端文件、42 个后端文件及 4 份工作区文档。本次变更文件数不代表任务完成数量。
- 以当前代码为准。`0019_workspace_intelligence.sql` 已登记。管理队列已有可见范围，恢复发布前已有索引回读。旧交接中的“未登记”“尚未显示”“仅凭索引回执发布”均已过时。
- 发布前核对 `0025` 所需可见性表与运行版本。历史部署记录不能替代本次环境核对。

## 2. 前后端逐项核对

前端路径以 [frontend/src](frontend/src) 为根，后端路径以 [backend/src/zhanggui](backend/src/zhanggui) 为根。表内最后一列是后续验收依据，未在本轮执行。

### A · 基础功能可靠性

| 编号与状态 | 前端已接入 | 后端已接入 | 还需确认的结果 |
| --- | --- | --- | --- |
| A1 请求与身份 · 已接入 | `App.vue`、`services/api.ts` 和 `access-context.ts` 区分登录失效、错误详情、空成功响应与提交结果未知 | `api/app.py` 的 `platform_error_handler` 和字段校验处理公开错误详情 | 204 不解析 JSON，401 收起旧视图。切号后迟到结果不回填，未知写入不自动重发 |
| A2 服务端历史 · 已接入 | `useSessionHistory.ts`、`session-references.ts`、`session-drafts.ts` 管理游标、旧地址候选和账号草稿 | `storage/repository.py` 的 `list_sessions`、`list_messages` 提供置顶排序和消息分页 | 置顶跨页不重不漏。候选不全先重读，零条回历史，多条可选。历史失败不清草稿 |
| A3 会话生命周期 · 已接入 | `WorkspaceApp.vue`、`platform.ts`、`ChatView.vue` 按指定会话恢复，保留创建待核对标记和上翻位置 | `api/routes/platform.py` 处理会话和任务，`unified/repository.py` 关联本人服务问题 | 首次创建回执未知先核历史。切换、返回、刷新不串草稿。独立客服与商品分支见 C3、C4 |
| A4 修改与删除 · 已接入 | `WorkspaceApp.vue` 携版本更新、删除，处理 `SESSION_BUSY`、冲突回读与清理 | `soft_delete_session` 锁父会话，检查版本与全部活动及等待任务。`storage/models.py` 的 `visible_run` 过滤已删父会话 | 补充与删除只有一方生效。待补充关流后仍阻止删除，删除成功后详情、搜索、建议和后续事件均不可读 |
| A5 六组搜索 · 已接入 | `useWorkspaceSearch.ts`、`search-targets.ts` 识别组状态、单组重查和内部目标 | `workspace_global_search` 聚合商品、资料、会话、任务、订单、功能，订单两来源可部分返回 | 单组超时不清空其他组。全失败保留本地导航。任务、资料、订单分别定位原 ID、原修订、原来源和轮次 |
| A6 最近访问与导航 · 已接入 | `workspace-hub.ts` 重读商品和资料，`useNavigationAccess.ts`、顶栏和命令面板按权限展示 | `admin/authorization.py`、`api/routes/knowledge_uploads.py` 分开判断角色与各项能力 | 桌面、移动和直达一致。撤权后不展示旧标题。只读运营不能执行管理写入 |

### B · 交易业务一致性

| 编号与状态 | 前端已接入 | 后端已接入 | 还需确认的结果 |
| --- | --- | --- | --- |
| B1 隔离与读取 · 已接入 | `order-reading.ts`、`commerce-access.ts` 区分当前沙箱、归档、真实单和可用动作 | `commerce/service.py`、`provenance.py` 与迁移 `0023/0024` 分离平台库存、旧来源复核和交易字典 | 旧单逐项核对来源与授权，缺依据保持隔离。真实库暂不可读时，平台记录仍可读 |
| B2 原操作恢复 · 已接入 | `commerce-operations.ts`、`OperationRecovery.vue` 按账号、轮次和原键保存引用，支持跨标签核对 | `OperationService.read/close/_resolve` 负责原意图、条件关闭与结果重放 | 无单号时也能核对。查询无结果不等于未受理。关闭与提交只有一方生效，重放无重复副作用 |
| B3 整单与直达 · 已接入 | `WorkbenchRecords.vue`、`SandboxOrdersPanel.vue`、`order-targets.ts` 和 `OrderLocator.vue` 分来源定位整单 | `list_orders`、`api/routes/admin_reading.py` 的 `/me/orders` 和 `_search_orders` 分别读取、合并搜索 | 同号不同来源不覆盖，多明细不拆页。来源未查全时旧链接不误跳。后台全量结果不混入本人搜索 |
| B4 四入口与报价 · 已接入 | 商品详情、快速预览、选型清单和方案详情复用 `SandboxOrderModal.vue`、`useCheckout.ts` | `commerce/schemas.py` 限制 1–50 款并拒绝重复 SKU，`locked_quote` 计算报价及缺口 | 勾选不改变咨询范围，返回保持原位置。缺货给完整报价，依赖故障不补假库存，旧轮回包不得启用提交 |
| B5 变价与创建 · 已接入 | `useCheckout.submit` 提交逐行确认价，接收最新报价，重放时抑制重复移除清单 | `commerce/checkout.py` 的 `_confirm/create_order` 与 `OperationService` 在平台事务内判定 | 两行一涨一降、总额不变且有缺货时仍整单拒绝。两人争最后一件最多一单成功，重新报价需明确确认 |
| B6 支付、取消与到期 · 已接入 | `SandboxOrderDetail.vue`、`WorkbenchRecords.vue` 提供原单、状态与后续入口 | `checkout._change_order`、`expiry.release_expired` 与 `worker.py` 的扫描共用到期处理 | 30 分钟待支付截止由服务端裁决。到期释放一次。旧取消遇到已支付先重读，退款需重新确认，客服入口不发交易命令 |
| B7 正向履约与申请 · 已接入 | `OrderFulfillment.vue`、`PostsaleApplication.vue`、`ParcelTimeline.vue` 分明细操作 | `commerce/fulfillment.py` 单步推进，`postsales._apply` 校验明细与可申请量 | 解除异常不跳步。签收和完成独立，按首次签收确定窗口。同一行并发申请不重复受理，其他行表单保留 |
| B8 验收与退款换货 · 已接入 | `PostsaleDetail.vue` 区分实收、释放差额、退款和补发，`useFulfillment.ts` 提交版本 | `postsales._process/_refund_amount` 处理实收、库存、预留及分摊 | 买 5 换 3 实收 2 时释放 1、补发 2。实收 0 不回补。100 元分 3 件先退 1 再退 2 应为 33.34 和 66.66 元 |
| B9 切轮 · 已接入 | `AdminFulfillmentPanel.vue` 保存原轮与原键，`retireRound` 使旧操作失效 | `OperationService.reset` 锁当前轮、复核权限与原回执，网关透传两个请求头 | 重复核对只开一轮。旧轮请求、计时器和补发不得作用于新轮，真实单和归档不变。禁止用生产重置作验收 |

### C · 历史记录与知识管理

| 编号与状态 | 前端已接入 | 后端已接入 | 剩余工作 |
| --- | --- | --- | --- |
| C1 快照、事件与终态 · 已接入 | `run-recovery.ts`、`run-events.ts` 按任务、代次及连续序号恢复，空内容不当成完整基线 | `get_run_and_events` 校验批次，`stream_run_events` 逐批重查身份与父会话 | 补充交接后清理旧选项，统一空快照和事件重放的显示结果。见第 3 节第 3 项 |
| C2 列表与指定任务 · 已接入 | `useRunHistory.ts`、`TasksView.vue` 独立读取指定任务，区分本地记录和服务端来源 | `list_runs` 按本人、父会话、来源、状态、模式与关键字过滤后计数和分页 | 搜索打开非当前页任务时保持原 ID，离页停订阅不取消任务。权限变化后清除旧结果。补充入口见 C3 |
| C3 补充与客服 · 已接入 | 工作台已有 `answerInput`、`abandonInput`、`cancelRun`，统一服务有原键与问题版本处理 | `create_input_run` 锁会话、核对交互、记录衔接，`CaseRepository` 处理客服命令 | 核对受理顺序、旧客服续办、命令重放与当前授权复核。见第 3 节第 1–3 项 |
| C4 商品会话 · 已接入 | `copilot-store.ts` 明确目标、草稿隔离、指定任务恢复及原请求重试 | `catalog/context.py`、`catalog/quality.py` 和任务仓储核对商品上下文与资料依据 | 建会话回执不明与已有任务未决需分开。切会话后不得接收旧取消回包。见第 3 节第 4 项 |
| C5 资料双视角 · 已接入 | `useKnowledge.ts`、`services/knowledge.ts` 区分普通与管理数据，管理队列先等授权 | `api/routes/knowledge.py` 和 `knowledge/ingestion/repository.py` 按视角选择已发布或最新修订，先过滤再计数 | 新修订处理中仍可读获准的旧发布版。无发布版时普通列表隐藏且直达不可读。无管理权不预取管理队列 |
| C6 资料检索与队列 · 已接入 | `#/knowledge/library`、`KnowledgeView.vue` 与 `KnowledgeAdminView.vue` 支持检索、分页、八状态及版本分列 | 普通搜索返回命中修订，管理列表另投影发布状态与可见性 | 同一文档 v3 分块、v2 已发布时普通入口只见 v2，管理区区分两版。分块与待 OCR 分开，筛选变化回首页 |
| C7 引用、图件与原件 · 已接入 | `citations.ts`、`OriginalAccess.vue`、`VisualEvidenceViewer.vue` 与商品预览绑定修订和任务 | `knowledge/originals.py`、`visual_evidence.py`、`catalog/evidence.py` 分开处理原引用、当前文档和商品证据 | 统一历史客服依据与回答衍生建议的授权范围。还需确认撤权后的图片、旧签名及链接均失效。见第 3 节第 2 项 |
| C8 可见性与治理 · 已接入 | `DocumentView.vue` 带可见性版本，`KnowledgeManagement.vue` 区分管理、恢复和治理读取 | `knowledge/visibility.py`、`0025` 与治理路由独立维护可见性、权限和版本 | 旧版本 409，同版本同值不推进。无商品关联也能按权限修改。治理关系两端均可见，发布与可见性不互相覆盖 |
| C9 回执与恢复 · 已接入 | `KnowledgeUploadRecords.vue` 明示结果文档的最新修订，`KnowledgeManagement.vue` 分开审批、查询和执行 | 本人回执、预检、发布保护、分事务索引检查点及发布前只读复核已接入 | 回执未单独证明原上传对应的修订。按现有证明范围，验证原命令中断续办。见第 3 节第 5 项 |

## 3. 本轮实现与待验收条件

五项按影响范围排列。验收应覆盖正常路径、过期响应、权限变化和恢复路径。

### 1 · P0 · 让补充操作的返回值与实际受理结果一致（C3）

**受理顺序**　[补充路由](backend/src/zhanggui/api/routes/platform.py) 将注册表传给 [任务仓储](backend/src/zhanggui/storage/repository.py)。在原会话锁内先判定同键重放，再校验原待办、客户范围、组合分支和能力。

**执行边界**　办理动作使用同一套受理条件。存在原回执时不重复消费，首次受理失败则保留待办。独立 MCP 负责转发，实际 Worker 的数据源和运行状态需另行核对。

**前端**　[统一服务](frontend/src/services/unified.ts) 与 [请求恢复](frontend/src/services/run-recovery.ts) 在当前页面保留未确认意图的原键。刷新后核对原会话，禁止把旧答案自动发给新交互。

**完成条件**　未受理时原待办仍在。已受理时同键返回同一后续任务。另一设备处理后不重复消费，后续任务处于活动状态时 A4 仍阻止删除。

### 2 · P0 · 让客服历史、命令和建议沿用当前授权（C3、C7）

**客户依据**　[客户核验](backend/src/zhanggui/unified/repository.py) 覆盖问题上下文、独立客服、候选和保留分支。原问题读取与命令处理先锁定父会话。缺少原客户依据的历史业务回答不能按当前唯一客户推断。

**建议**　[建议生成](backend/src/zhanggui/orchestration/suggestions.py)、[建议读取](backend/src/zhanggui/api/routes/workspace_intelligence.py) 和历史输入补全复核任务授权及可读正文，移除跨任务共享建议缓存。

**后端**　任务详情、历史消息、SSE、问题命令和原件引用按各自的原始依据复核，当前发布资料和原任务引用分开处理。

**前端验收**　核对输入建议、历史气泡、侧栏、灯箱和商品证据的失效处理。仅原件被拒时保留仍获准的正文。不能核对原修订时提示已失效，不切到同名新版。

**完成条件**　授权收窄、身份变化或父会话删除后，关联内容与后续事件遵守相同的可读范围。旧建议和临时链接不能代替当前授权。原键核对不得重复执行命令。

### 3 · P0 · 统一历史客服续办和已交接任务显示（C1、C3）

**续办**　[任务中心](frontend/src/composables/useRunHistory.ts) 与 [工作台](frontend/src/platform.ts) 共同核对原会话、任务、模式、交互和版本。独立客服只在待办可信时允许继续。

**交接**　[事件处理](frontend/src/services/run-events.ts) 清除已消费或放弃的选项。后续任务入口只使用已核实的衔接事件。空快照仅在同代事件已读至末尾时保留重放正文。

**前端验收**　缺少依据时退回只读入口。验证不同设备切换、过期操作、明确拒绝和未知回执下的草稿与原键。

**完成条件**　入口文案与实际能力一致。等待、补充、放弃、取消、已交接和已关闭各有明确结果。断线、刷新和跨设备接手不产生第二次提交，也不误开会话最新任务。

### 4 · P1 · 隔离商品助手的未决请求与迟到回包（C4）

**实现**　[商品咨询](frontend/src/features/catalog/copilot-store.ts) 在建会话前保留原意图，结果未知时仅核对本人历史。恢复、取消和后续读取核对当前账号、目标和恢复次序。

**验收重点**　创建会话前保留草稿与待核对状态。创建结果未知时先查本人历史，禁止盲目再建。已取得会话 ID 的任务提交保留原键与原内容。取消返回、失败和再次读详情都核对当前账号、会话、任务与恢复次序。旧任务不可读只影响旧目标，身份失效仍需清理私有内容。

**完成条件**　换到另一商品会话后，旧请求不改变新会话的内容、错误或忙碌状态。回原会话仍可核对原意图。原商品上下文失效时保留获准的只读快照。

### 5 · P1 · 明确上传修订的证明范围并核对恢复结果（C9）

**现状**　[上传回执](backend/src/zhanggui/api/routes/knowledge_uploads.py#L304) 返回 `job_id` 和 `result_doc_id` 等信息。[上传记录](frontend/src/components/KnowledgeUploadRecords.vue#L150) 明示“结果文档的最新修订”。文档后续再发布时，最新修订不能独立证明最初上传产生的修订。

**当前范围**　回执与结果文档分列，无法证明原修订时明确标记。若以后要求逐次追溯，另行评审契约和迁移。禁止用文件名、摘要或当前版本猜配。

**已有能力直接验收**　[恢复服务](backend/src/zhanggui/knowledge/recovery.py#L334) 已分事务保存 `indexed_pending_publication`，发布前使用 `verify_only=True` 再核对。[索引写入器](backend/src/zhanggui/knowledge/recovery_writer.py#L118) 已跳过匹配切片。保留既有实现。

**完成条件**　回执状态、结果文档和可证实的修订不混淆。中断、同修订不同批准键、索引缺失或暂不可用时保留可解释的状态。查询回执不触发执行，失配不发布，已核实的匹配切片不重复写入。

## 4. 集成、验收与发布安排

下表是后续工作清单。运行验收、业务写入、迁移和部署需要各自的明确授权。未取得运行证据的项保留“待验收”，不要照旧交接批量打勾。

| 顺序与责任 | 依赖及动作 | 放行依据 |
| --- | --- | --- |
| ① 后端与运维 · 环境基线 | 先只读核对目标环境、迁移实际入口、已执行记录和备份。对照 [迁移清单](backend/src/zhanggui/migrate.py)、[证据字段迁移](backend/migrations/0019_catalog_evidence_preview.sql) 与 [可见性迁移](backend/migrations/0025_knowledge_visibility.sql)。核实 MySQL `sql_mode` 对动态 DDL 的影响 | 明确三个同号 `0019` 脚本各自用途。`0025` 依赖 `0019_catalog_evidence_preview.sql` 的 `access_scope`。获准后在隔离环境确认首次和重复执行、旧可见性及缺记录处理。不得据清单盲跑 `0022` 或重放全量迁移 |
| ② 双端 · A1–A6 与 C1–C4 | 完成第 3 节第 1–4 项。联查会话版本、旧链接候选、指定任务、六组搜索和断线后的事件序号 | 列表、搜索、详情与原会话指向相同对象。等待与终态分清，删除和撤权后不再回填。保留原任务和衔接结果的脱敏记录 |
| ③ 双端 · B1–B9 | 核实 `0023_platform_commerce.sql`、`0024_commerce_dictionary.sql` 和旧记录复核依据。用获准的隔离沙箱按 B1–B3、B4–B6、B7–B8、B9 顺序收集证据，可与②并行 | 对照订单、明细、操作回执和库存变动。原键与并发、到期与支付、部分验收与补发分别可追溯。最后核对切轮。不得按单号前缀迁移、删除或补库存 |
| ④ 双端 · C5–C9 | 依赖①和第 3 节第 2、5 项。核对用户与管理视角、同文档多修订、商品绑定、原件与图件、治理两端、本人回执及恢复 | 普通入口只见授权发布版，管理队列区分最新、发布和可见性。旧引用不指向新版，恢复回执和真实索引一致，失败后原发布版仍可用 |
| ⑤ 前端 · 全站体验 | 对照本地 `docs/redesign-v2/23-porcelain-teal-frontend-plan.md` 第 8 节与前端交接第 19 阶段。沿用已有方案，重点看目录与助手同屏、预览返回、来源停靠、提案直达、报表导出和敏感区域转场 | [五套主题](frontend/src/services/theme.ts) 下，桌面 1024–1920 px、手机 320–430 px、768 px 边界和短横屏均可操作。键盘、200% 放大、减少动态效果、焦点恢复及长内容滚动有页面证据 |
| ⑥ 算法与业务 · AI 工作台 | 对照 [工作台专项](WORKSPACE_DESIGN.md) 的 5 批改动。本人最近任务、示例草稿、确定性问数、表图排序、RRF 检索与增量向量复用已有实现 | 在同一标注集、发布修订和预算下记录排序、空值、证据支持、拒答、MRR、nDCG@5 与处理成本。批内 `reused_texts` 和 `embedded_texts` 不直接折算全库节省率。旧论文指标不作为本版成绩 |
| ⑦ 运维与双端 · 版本验收 | 依据 [公网与业务支线计划](deploy/p0-p2-followup-plan.md) 对齐前端产物、API、Worker、实际回源及 [网关路由](scripts/public-access/routes.mjs)。核对授权后的 schema-context、健康信息、未知 Hash、缓存失效和真实错误页 | 保留各端版本与时间证据。P1 手册范围横幅和 [MCP 调用前确认](frontend/src/components/mcp/ExternalMcpPanel.vue#L379) 需核实页面表现。P2-08 取消仍缺专用受控运行的证据，单账号历史结论不能替代跨账号核验 |

### 版本归档与回退

- **论文交付单列**　[阶段记录](deploy/thesis/p42-p47-progress-20261229.md) 后文已有 P46 部分媒体的历史回读证据。P47 仍需固定最终源码 SHA、题集、评分文件和系统图版本，并说明与历史实验的差异。本次 Git 推送不构成论文版本冻结。
- **证据记录**　每个任务保留编号、负责人角色、源码版本、环境、授权范围、预期与实际结果、脱敏证据位置和剩余风险。结果分为“待开发、待确认、待验收、已验收、阻塞”。无对应版本证据时不标已验收。先解决影响业务状态和权限的问题，再决定是否发布。
- **停止与回退**　会话或权限无法核实时停相关继续与展示入口。交易异常先停受影响写入，保留原键、订单、库存和审核记录。索引异常暂停发布，保留可读旧版。回退到旧交易代码前必须停写，不清库、不重置轮次、不恢复旧授权。发布后按实际回源复核同一版本。

## 5. 下一步

先核对实际部署版本、Worker 心跳和数据依赖，再按第 3 节逐项记录隔离验收结果。没有单独授权时不运行测试、迁移、上传、恢复或真实业务操作。
