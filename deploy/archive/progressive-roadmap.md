# 掌柜智元渐进式演进实施计划

日期：2026-12-06。

目标：面向设备销售与售后服务，增量完善轻量级 AI 服务运营工作台；复用已有代码、数据、部署和模型服务。

架构：维持模块化 Python 单体、独立 Worker、MySQL 持久化任务与事件、Vue 原生组件。服务器提供私有数据服务，本机提供应用与按需 OCR，不新增必须常驻的中间件。

技术栈：Vue 3、TypeScript、Vite、原生 CSS；FastAPI、LangGraph、SQLAlchemy Async、MySQL、Milvus、Elasticsearch、Docker Compose。

需求来源：用户提供的《掌柜智元：个人项目渐进式演进计划》。本文件将其中 7 个阶段转为可逐项执行的增量任务；现状基线见 [能力与接口清单](progressive-baseline.md)。原文的 0/39 是建议任务表，不能当作当前源码完成度。

## 执行规则

- 本轮只交付计划与阶段 0 源码盘点；后续用户指定任务编号后，实施该任务并停止，不自动推进整个路线图。
- 每项功能先检查工作区和调用方，再修改最小范围；不覆盖已有未提交的性能优化、公网配置及设计记录。
- 默认只允许静态验证：类型检查、构建、Python AST、脚本语法、JSON/YAML 解析与 diff 检查。它们不等于运行验收。
- 不生成、修改、执行测试；不启动容器、浏览器或后台服务；不连接真实数据库、云 API、模型服务；不执行入库、迁移、索引重建或付费调用。用户后续明确授权时再单独安排。
- 每项记录“代码完成、静态检查结果、运行未验证”，不得直接标为“真实可用”或“已验收”。
- 不自动提交、推送或部署。每项保持可单独审阅的变更范围。
- 保留现有实体字段、身份、权限、Hash 导航、API 和事件兼容性。新增可选字段必须明确生产方与消费方，不凭空填数据。
- 不开放交易库退款、订单取消、改址、售后提交。平台服务问题的确认解决和归档沿用已有鉴权、版本检查与幂等。
- 页面级布局和新增业务卡片先沿既有 Stitch → Figma → Vue 流程；纯逻辑、Token 或原组件拆分不重复建设画板。设计连接或字体问题不得用手写页面冒充设计完成。
- 继续使用 Vue 与原生 CSS，不引入 UI 库、Tailwind、Pinia、独立事件总线、Redis、消息队列、GraphRAG 或额外数据库。
- ECharts、PDF.js、Markdown 解析器属于对应任务的有条件依赖，不批量提前安装；新增前核对官方兼容性、锁文件和实际收益。
- 不将建议中的并发、Token、SQL 行数、Top-K 或费用估算直接替换当前配置；资源与费用需另行授权实测。

## 状态与推进方式

状态只有：已盘点、待实施、待设计、受前置条件限制、代码完成待运行验证、运行验收完成。静态检查失败则先修复，不以跳过检查完成任务。

用户可直接发出：

> 执行 E01，仅静态验证，不启动容器、不做真实调用、不提交推送。

每项交付包含：变更文件、功能行为、静态证据、兼容性影响、后续运行验收清单，以及本计划状态更新。

## 任务顺序与依赖

| 原阶段 | 编号 | 本次任务 | 前置条件 | 初始状态 |
| --- | --- | --- | --- | --- |
| 0 | B00 | 能力、契约和限制基线 | 当前源码 | 已盘点 |
| 1 | V01 | 已有工作台差距收口 | B00 | 代码完成待运行验证；不重做已完成三轮视觉 |
| 2 | E01 | 拆分现有 6 类 Block | B00 | 代码完成待运行验证 |
| 2 | E02 | SSE 解码与轻量事件归约 | E01 | 代码完成待运行验证 |
| 2 | E03 | 会话隔离与刷新恢复 | E02 | 代码完成待运行验证 |
| 2 | E04 | 真实流式更新的渲染节流 | E02、E03 | 代码完成待运行验证 |
| 3 | K01 | 行内引用与悬浮证据 | E01、E02 | 代码完成待运行验证 |
| 3 | K02 | 型号、版本和引用一致性 | B00 | 代码完成待运行验证 |
| 3 | K03 | 受控 PDF 按页预览 | K01、K02 | 代码完成待运行验证；默认关闭 |
| 4 | A01 | 真实指标口径整理 | B00 | 代码完成待运行验证 |
| 4 | A02 | 可选指标和图表契约 | E01、A01 | 代码完成待运行验证 |
| 4 | A03 | 轻量 BI 展示 | A02 | 代码完成待运行验证 |
| 5 | S01 | 统一服务上下文面板 | E03、K02 | 代码完成待运行验证 |
| 5 | S02 | 澄清、解决与归档收口 | S01 | 代码完成待运行验证 |
| 6 | P01 | 按页面动态加载 | E01 | 代码完成待运行验证 |
| 6 | P02 | 现有性能改动复核与文档 | 当前未提交改动 | 代码完成待运行验证 |

V01 可以后置到 E01 之后；不因原计划“先做外观”而再次改写已有三栏和响应式骨架。每个任务完成后都由用户决定下一项，不强制同时完成整个阶段。

## 阶段 0：现状基线 B00

- [x] 核对 `types.ts` 的 6 类 Block、4 种工作模式和任务状态。
- [x] 核对 `capabilities/bootstrap.py` 的问数、知识、客服与统一服务注册入口。
- [x] 核对现有 SSE 数据包、快照、客服交互、服务问题确认及关闭接口。
- [x] 识别演示产物、文件登记、只读限制及尚未实现的图表/PDF/行内引用。
- [x] 记录现有性能改动尚未测试、构建或发布，避免把代码变化当作运行结果。

产物：[progressive-baseline.md](progressive-baseline.md)。本轮未重新进行历史功能验收。

## 阶段 1：工作台差距收口 V01

主要文件：`frontend/src/App.vue`、`components/Composer.vue`、`components/RunSteps.vue`、`views/ChatView.vue`、`design-tokens.css`、`styles.css`，以及 `design/implementation-status.json`。

- [x] 对照现有 Round 2/3 设计与源码列差距，只修缺失部分；已存在的停靠抽屉、覆层、焦点恢复和智能吸底不重做。
- [x] 明确是否确需新增专注模式或快捷指令。没有实际操作契约的按钮不进入界面。
- [x] 页面级变更先记录 Stitch/Figma 节点；布局不变的局部细节可直接修改。
- [x] 时间轴只显示真实 Step 信息，不补造单步耗时、Token 或工具入参。
- [x] 完成类型和构建静态检查，记录各视口、键盘与减少动效仍待浏览器验收。

交付：既有工作台的一次差距修补，不重置设计系统、不修改业务行为。

2026-12-07：按用户要求在 P01 完成后收口此前未完成的 V01。来源误标、输入法 Enter、空/历史步骤、长文与窄屏导航键盘/背景行为已局部修正；不新增专注模式、快捷指令或布局画板，不改平台业务契约。设计基准与差距表见 `deploy/v01-workbench-polish.md`、`design/v01-workbench/review.json`。

最终仅通过类型/构建、静态分包依赖、JSON 与差异检查；四档视口、真实输入法、Tab/Esc、智能吸底与减少动效仍待授权浏览器验收。历史 Round 2/3 合成报告不作为本版本运行证据。未启动容器或浏览器、运行测试、执行真实调用、提交推送或部署。

## 阶段 2：消息与状态

### E01：先拆分已有 Block，不扩充业务

主要文件：`frontend/src/components/ResultBlocks.vue`、`frontend/src/types.ts`。
已新增：`frontend/src/components/blocks/{TextBlock,TableBlock,SqlBlock,CitationBlock,ArtifactBlock,OptionsBlock}.vue`。`types.ts` 保持原定义，无需修改。

- [x] 保留 `ResultBlocks` 的 `blocks`、`selectedCitationId` Props 和 `citation` Emit。
- [x] 将 6 类渲染和局部复制/选择行为迁入对应组件；`options` 继续校验 interaction ID/version，过期组禁用。
- [x] 保留表格 rowCount/truncated、SQL 原生 details、归档引用入口和 artifact 演示标识。
- [x] 文本仍按纯文本输出，不顺带开启 `v-html`、Markdown 或新增 chart/metric/diff。
- [x] 对照所有调用方、样式选择器检查语义与布局兼容，完成 Vue/TS 构建检查。

2026-12-06 静态结果：`npm --prefix frontend run build` 通过，包含 vue-tsc --noEmit 与 Vite 构建，无类型错误或构建告警；`git diff --check` 通过。构建产物为本机忽略目录 frontend/dist，不提交。未新增依赖、未改 API/SSE/状态管理和 CSS；子组件保持单个原始 DOM 根节点，不额外增加包装元素。引用编号仍使用原 Block 索引，编号治理留给 K01。

待后续单独授权运行验收：四个调用视图（ChatView、KnowledgeView、ServiceView、TasksView）的渲染、引用点击事件和选中态、SQL/完整回答复制、演示下载、过期选项禁用、表格横滑与键盘焦点。当前仅源码核对及编译，不能将其记为浏览器行为已通过。没有生成或执行测试，没有启动容器、服务、浏览器或真实模型调用，也没有提交推送。E02 尚未开始。

### E02：解码和归约职责分离

主要文件：`frontend/src/services/api.ts`、`services/{analytics,service,unified}.ts`、`platform.ts`。
已新增：`frontend/src/services/run-events.ts`。

- [x] 核对后端 `storage/repository.py` 的 sequence 分配与 `api/routes/platform.py` 的 SSE 输出；只有确认序号保证后才判定缺口。
- [x] SSE 解码保留原公开 `readEvents` 签名，补齐跨读取边界 CRLF、UTF-8、结束数据包及协议异常处理，限制未完成包缓存大小。
- [x] 明确 `reduceRunEvent(current: Run, event: StreamEvent): Run`，以真实后端 run ID 校验归属，终态不被迟到进度覆盖。
- [x] 序号去重或缺口触发同一任务的快照/重连，不重复创建任务，不把传输错误改成业务成功。
- [x] 三类客户端逐一迁入共享规则，保留客服 waiting_input 与失败结果不确定分支。
- [x] 静态检查所有事件类型、终态和调用路径；历史事件仍能消费，不改变后端事件结构来迎合前端。

实现记录（2026-12-06）：

- 后端 `_append_event` 在任务事务中递增 `last_event_sequence`，新任务从 0 开始；事件表有 run_id/sequence 唯一约束，读取按 sequence 升序，SSE 不按类型筛除记录。此前提支持当前版本的连续序号检查；未改后端存储、事件或 REST 接口。
- `RunEventDecoder` 分离传输解码和协议检查，支持 CR/LF/跨 chunk CRLF、严格 UTF-8、多行 data、注释心跳及正常 EOF 的尾包处理。单个未完成包限制为 2,097,152 个 JavaScript 字符单位（不是固定 UTF-8 字节数），防止无限积累。
- data 的 run_id/sequence/type/payload 需有效；若 SSE 自带 id/event，须与 data 一致。错误任务 ID、无效 JSON/UTF-8、序号缺口或超限抛出有 code 的 RunEventError。重复及已接收序号不重复分发；未知但结构有效的事件仍推进游标，不凭空生成业务状态。
- `reduceRunEvent` 与 `reduceRunSnapshot` 被问数/知识、客服、统一服务使用。平台实时 Run 同步也复用归约；保留本地消息关联 ID，真实 backendRunId 用于归属校验。Run 只新增可选 lastEventSequence，Step 只新增可选 id；老数据无新字段仍可消费，RunSteps 优先使用真实 step_id。
- completed/failed/cancelled/interrupted 不被迟到 progress/started 覆盖；waiting_input 拦住迟到进度，但保留后端 input.consumed/input.abandoned 将旧任务转为 completed 的实际语义。
- 流异常先读取同一任务快照，仍活跃时从最后已接受序号续订，最多 3 轮。HTTP 4xx、用户中断读取、业务回调异常不会被当作网络故障静默重试；客服继续保留 SUBMISSION_UNKNOWN、幂等键和 outcomeUnknown。没有任何恢复路径会重新 POST 提交任务。
- 取消订阅或无法确认结果时显示读取中断/待核对，不直接宣称服务端执行失败或取消成功；已收到终态不因后续读取异常退回活跃状态。问数不再虚构默认的“已完成一步”。

静态结果（2026-12-06）：`npm --prefix frontend run build` 通过，包含 `vue-tsc --noEmit` 与 Vite 构建，无类型错误或构建告警；`git diff --check` 通过。当前合并入口 JS 为 184.90 kB / gzip 64.88 kB，仅记录构建体积，不代表加载性能实测。未新增依赖；未生成或运行测试、启动容器或浏览器、连接数据库或模型、提交推送。编译通过不等于 SSE 真实验收。

后续运行验收单独授权：跨字节/换行分片、尾包与截断 JSON、重复/缺口序号、跨 run 包、大小限制、progress 与终态乱序、waiting_input→消费/放弃、取消、403 与 5xx、回调异常、客服结果不确定，以及三类客户端断线后同任务恢复。刷新持久化与完整多会话生命周期治理归 E03，不在本项提前建设。

### E03：多会话隔离和刷新恢复

主要文件：`platform.ts`、`services/{analytics,service,unified}.ts`、`App.vue`。
已新增：`frontend/src/services/session-references.ts`。本项增量修改现有平台状态和客户端，不重写全局状态，也不新增状态管理依赖。

- [x] 浏览器仅持久化 session/run/case 引用及恢复版本，不存 JWT、Turnstile token、订单正文或完整回答。
- [x] 恢复以现有 `getSession/getRun/getCase` 为真源，明确不等于恢复全量任务审计台。
- [x] 按 Session ID 隔离 controller、sequence、pending input 和恢复过程；切会话后旧请求不能改写当前会话。
- [x] 取消订阅不等于取消后端任务；后台任务沿用显式取消接口，重载只订阅不重提。
- [x] 清理失效引用，区分 403、404、断连和运行中；不绕过身份或 owner 过滤。
- [x] 增量提取状态，避免一次重写整个 `platform.ts`。

实现记录（2026-12-06）：

- `session-references.ts` 使用 localStorage 键 `zhanggui.session-references.v1`，格式为 `{version:1,references:[{localId,mode,sessionId,runId?,caseId?}]}`。读取和写入均按字段白名单与 ID 格式校验，不保存标题、问题、正文、槽位、token 或凭据；最多保留最近 100 个会话/模式绑定，读取原始 JSON 限 128KiB。存储不可用时仅保留当前页面的内存引用，不能保证刷新恢复。
- 只迁入本项目 `zhanggui.service.session:` 前缀的旧 sessionStorage 引用，成功恢复后删除对应旧键。旧统一服务 case 引用通过原有恢复入口读取，成功后迁入新格式；不搜索其他项目的存储或凭据。
- 问数与知识客户端改为按本地 Session ID 和模式分别绑定后端 session，修正问数单例被多个本地会话共用的问题。统一服务按 localId 绑定 session/case；客服客户端按 localId 缓存并等待前一个操作结束，避免读取时复用其他会话槽位。
- session/run/case 响应到达后立即保存引用；浏览器刷新只使用已有 GET 与 SSE，不重新发送创建任务、交互选择或取消请求。后台任务引用以 `getSession.latest_run` 和真实 pending input 为准，校验快照的 session_id/mode 及服务问题的 session_id，不盲信浏览器保存的 runId。
- App 首次挂载和切回待恢复会话时读取后端，重建各绑定最新 50 条以内的消息与最新任务（受现有 getSession 返回范围限制），按服务端消息时间排序并去重；不自动分页拉取全量历史，也不是服务端任务审计台。恢复的任务时间使用后端 created_at，缺失时显示“已恢复记录”。
- 每个本地会话有独立读取 controller。切换会话同步中断旧 SSE/GET，并通过 controller 身份、所选 localId、客服 generation 三重归属检查防止旧回调落入新会话。sequence 保留在本次读取/Run 内，刷新从事件起点重放并由 E02 去重，不持久化消息副本。
- 已发起的提交等待回执后保存引用；切换不追加任务、不重放 POST，也不把中断读取视为业务取消。切回时等待旧操作收尾后再 GET，减少提交未返回就恢复导致的覆盖。没有任何可读取引用且结果无法确认时提示新建独立会话，不声称旧请求未执行。
- 恢复中或结果待核对时阻止继续提交；403 保留引用并提示核对身份；404 移除对应引用和客户端绑定（后端也可能用 404 隐藏不可见对象，不能据此断言数据已删除）；断连保留引用并提供重新读取入口。错误时不继续展示部分恢复的正文。
- 客服仍由原 ServiceView 恢复并展示真实 waiting_input、选项版本和服务状态；切换立即清空未提交的槽位输入与选中选项。只读订单、写操作禁用、ServiceCase 幂等/版本检查保持原规则。
- `SessionDetail.title/case_id`、`RunSnapshot.created_at/mode` 只补充前端对后端已有响应字段的类型描述，没有增加后端实体或 REST 路径。未新增依赖、UI 库或持久化业务正文。

静态结果（2026-12-06）：`npm --prefix frontend run build` 通过，包含 vue-tsc --noEmit 与 Vite 构建，无类型错误或构建告警；`git diff --check` 通过。最终入口 JS 195.33 kB / gzip 68.04 kB，仅为本机构建统计。未启动容器、浏览器或服务，未生成或执行测试、真实 API/数据库/模型调用，未提交推送。

后续运行验收单独授权：两段问数会话的 backend session 隔离；知识 waiting_input 刷新续接；统一服务 case 与 run 恢复；客服快速切换/旧回执返回；页面刷新后活动任务只订阅；取消/放弃与切换并发；403/404/断连恢复；损坏引用、禁用浏览器存储、旧键迁入和引用达到上限。多标签页同步、账号切换主动清理及全量历史分页未建设，服务端身份/owner 检查始终是授权边界。E04 尚未开始。

### E04：渲染更新与稳定标识

主要文件：`platform.ts`、`services/run-events.ts`、`components/RunSteps.vue`、`views/ChatView.vue`。

- [x] 核实后端推送的是步骤/结果还是文本增量；无增量事件时不伪造逐字输出。
- [x] 对高频的真实进度更新使用 requestAnimationFrame 合并；终态必须立即排空待更新事件。
- [x] ID 优先使用后端 step/citation/interaction 等现有标识；没有 Block ID 时沿用单次结果内稳定位置，不凭空要求全库加字段。
- [x] 合并更新不丢序号、交互或错误，组件销毁时清理帧请求，保留智能吸底行为。

实现记录（2026-12-06）：

- 从 `workers/runner.py`、`orchestration/harness.py`、平台事件存储与 SSE 路由核对：当前 progress 包只含 step/status，step_id 在事件顶层；最终结果通过完成事件/快照提供，没有对话 token 增量。本项不制造流式文字、不添加延迟、不更改后端事件协议。
- `services/run-events.ts` 新增 `createProgressRenderer<Value>`，只合并视图发布。事件解码、序号检查和 reducer 仍同步处理每个事件；帧层只保留最新累计状态，不保存不断增长的原始事件队列。
- `platform.ts` 按 Run 与读取 controller 管理非响应式累计 Run。progress 在下一帧发布一次；queued/started、交互、消费/放弃、失败、取消和完成等非 progress 事件立即发布，包含此前尚未显示的累计步骤与游标，不等待下一帧。
- 返回最终结果/快照及显示错误前显式 flush，避免迟到的进度视图覆盖刚取得的最终状态；取消中的状态不被旧 running 视图恢复，已确认终态不被非终态视图覆盖。
- 客服客户端持续立即归约内部状态，新增可选前端 `steps` 字段提供真实步骤；ServiceView 只合并 progress 的界面发布，其他事件立即显示。任务记录不再用默认“读取业务结果”等步骤替代真实执行；快照没有历史步骤时保持空数组，不推造步骤。
- 页面隐藏时立即冲刷已有进度，避免后台标签页暂停 requestAnimationFrame 后无休止挂起；隐藏期间新进度直接发布。正常读取结束 flush 并 dispose；AbortSignal、切会话、客服重新初始化或组件卸载取消帧与 visibility 监听，并丢弃已失去归属的旧视图。清理读取不调用业务取消接口。
- 平台帧发布属于应用级订阅生命周期，可在切到任务页后继续更新同一会话的任务记录；不会随 ChatView 卸载误停后端任务。ChatView 自身的滚动帧仍在卸载时清理，新增所选 Session ID 校验，切会话清理旧滚动帧和偏移；用户上滑停止吸底、回到底部与减少动效行为保持原逻辑。
- RunSteps 使用带命名空间的 step_id，缺少 ID 时回退原步骤标题。ResultBlocks 中唯一 citation ID、interaction ID/version、action ID/version 用作组件 key；标识重复或其他无 ID Block 回退 type/index 的位置键。未改 Block 数据、引用编号、Props/Emits 或原生 details 语义，不新增后端 Block ID。

静态结果（2026-12-06）：`npm --prefix frontend run build` 通过，包含 vue-tsc --noEmit 与 Vite 构建，无类型错误或构建告警；`git diff --check` 通过。当前入口 JS 197.52 kB / gzip 68.81 kB，仅记录包体，不将帧率或性能提升描述为实测结果。没有新增依赖，未生成或执行测试、启动容器/浏览器、连接真实服务或提交推送。

后续运行验收单独授权：连续 progress 在一帧内归约后单次发布；末帧未绘制即失败/完成/waiting_input；同帧取消与进度竞争；隐藏/显示标签页；事件缺口及快照回退；快速切会话/卸载后无旧帧回写；相同标题不同 step_id、重复 citation ID、交互版本更新和无 ID Block；上滑不吸底与减少动效。E04 的代码交付不等于以上运行行为已验证；K01 当前状态见下节。

## 阶段 3：知识与证据

### K01：可追溯行内引用

主要文件：`knowledge/capability.py`、`knowledge/prompts.py`、`frontend/src/types.ts`、`components/blocks/{TextBlock,CitationBlock}.vue`、`App.vue`。

- [x] 以实际返回的 Citation ID、revisionId、pageStart/pageEnd 建立引用映射，不用所有 Block 的索引充当来源编号。
- [x] 只将能解析到本次证据的引用标记转换为可点击角标；不存在的标记保持普通文字，不附会其他证据。
- [x] 复用现有抽屉，增加键盘可访问的证据摘要，不把整段回答猜测映射到来源。
- [x] 保持纯文本安全渲染，不引入 Markdown 依赖，不渲染模型原始 HTML，代码、链接和转义标记不转换。
- [x] 新增交互先完成 Stitch/Figma，仍保留未归档引用和无页码降级。

2026-12-06 K01 代码完成待运行验证：Stitch 提案 `c2898de4206a4828bc07e8dd6d401e1d` → Figma 独立页 `63:24`、画板 `63:34` → Vue 角标、悬浮/键盘摘要与原抽屉。后端共用 `to_blocks` 生成正文级引用表，避免统一服务合并多个答案时编号串用；冲突和无绑定历史数据保留普通文字。来源选中身份包含文档、处理版本及页码，缺失信息不推测。设计映射、契约与待验收项见 `design/k01-citations/`。

静态检查：vue-tsc、Vite 构建、Python AST、git diff --check 通过，未添加依赖。未启动容器/浏览器/服务，未生成或执行测试，未调用真实数据库/模型、入库、提交、推送或部署。K01 不含引用语义准确率验收；K02 当前状态见下节，K03 尚未推进。

### K02：型号、版本、证据范围

主要文件：`unified/{capability,repository,contracts}.py`、`knowledge/{scope,repository,capability}.py`、现有业务配置与演示映射资源。

- [x] 沿现有 SKU → Product → 文档发布版本链路查漏，不新造 Asset/CRM 实体。
- [x] 演示型号映射沿既有依据标记返回 demo 提示；缺映射、映射变化、手册不适用或版本未发布时返回证据不足。
- [x] 核对检索范围和回答引用的文档/版本配对；生成后及组合返回前复核完整映射快照，不用全库同名片段替代适用性。
- [x] 不重新导入文档或生成向量；未执行数据配置登记、迁移或线上读取。

2026-12-06 K02 代码完成待运行验证：新增短事务适用范围快照，修复“有交集即可”的校验漏洞并按显式手册收窄检索；已批准型号辅助范围匹配，硬件版本冲突不自动替代；检索与答复检查文档/发布版本配对；映射或订单行变化撤下旧知识结果，其他只读目标保留。演示标识使用已登记依据中的“演示映射”约定，不新增实体字段或推测未标注数据。详见 `deploy/k02-evidence-scope.md`。

本轮只做 Python AST、JSON 与差异静态检查；未运行测试或启动服务，未调用真实模型/数据库，未重新入库、提交、推送或部署。既有分离读取 mock 和缺文档标识 fixture 留待后续获授权的测试阶段适配，不宣称测试通过。K03 尚未开始。

### K03：受控 PDF 预览

主要文件：知识 API 路由、入库 artifacts 与来源读取代码；拟新增独立的受控原件读取模块和 PDF 预览组件。公网还涉及 `scripts/public-access/routes.mjs` 路由白名单。

- [x] 只读盘点本机三份来源 PDF 的存在性；缺容器原件时明确不可用，不迁原件上服务器。容器内可读取性留待授权启动后验收。
- [x] 定稿文档/版本/任务参数、额外 owner 白名单、固定缓存路径、单 Range 与响应预算，不接受任意本机路径。
- [x] 校验任务归属、真实 owner/业务授权与当前发布关系；哈希 ID 不作为权限凭据。
- [x] 实现可选 GET/HEAD 原件接口，默认关闭；指定 revision_id 与 run_id，每次重新鉴权。
- [x] 本机 API 只读挂载产物卷并受控流式读取；缺原件可读降级，成功/失败均 no-store，公网 Range 透传。
- [x] 本轮采用新标签页浏览器原生 PDF 预览，不引入 PDF.js 或内嵌阅读器，不把全文 Base64 放入 Block。
- [x] 页码 fragment 尝试定位；文本匹配、坐标高亮、重新 OCR 继续延后。

2026-12-06 K03 代码完成待运行验证：Stitch 提案 `082ee6df4c2045b4bccc1859ef61ef33` → Figma 独立页 `64:24`、画板 `64:25` → 原引用栏内主动检查/互斥打开链接。新增独立原件模块与固定根目录、哈希/签名校验、单 Range、文件/并发预算及取消清理；保留原件本机，不开放历史缺关联引用。文档见 `deploy/k03-controlled-originals.md`，设计记录见 `design/k03-originals/`。

静态检查通过：vue-tsc、Vite 构建、5 个 Python 文件 AST、3 个网关脚本语法及 JSON/YAML/差异检查。没有执行测试、启动服务、读取原件接口、入库、提交推送或部署。真实 .env 未修改，原件开关保持默认关闭；白名单、实际缓存挂载、浏览器原生 PDF 与权限/Range 行为均需后续授权配置和运行验收。

## 阶段 4：轻量 BI

### A01：先锁定真实指标口径

主要文件：`backend/resources/analytics/meta_config.yaml`、`analytics/{repository,nodes,prompts}.py`、现有归档 Schema。

- [x] 静态盘点 5 表 24 列、事实粒度、NULL、FLOAT 精度、未知币种、日期和四条逻辑关联键；锁定 5 项可支撑公式。
- [x] 分别说明 DW 与 ECS 的订单/明细/售后/物流粒度，不凭同名字段建立跨库关联，不新增 ECS 聚合接口。
- [x] 单独记录归档 meta 的 AOV 数量列/歧义别名与本地差异；线上修正状态未知，未更新数据或索引。
- [x] 仅保留 GMV/AOV 已有标识及 3 项本地候选公式，不补足 6–10 项，不新增 KPI 或 chart Block。

2026-12-06 A01 代码完成待运行验证：meta_config.yaml 新增统一 semantic_policy；生成/纠错和 schema-context 共用口径；已知指标的选中 meta 与批准列/别名冲突时明确拒绝，不自动修库。纠错补齐日期上下文，today 读取追加数据库会话/系统时区。金额合计不是已支付/扣退款净收入，币种及计量单位缺失保持未知，FLOAT 不包装成精确财务数值。详见 `deploy/a01-metric-semantics.md` 与 `a01-metric-audit.json`。

本轮仅静态 AST、YAML/Schema/列引用、JSON 与差异检查；未启动服务、运行测试、调用数据库/模型、执行修正 SQL、重建索引、提交推送或部署。前端/API Block 契约未改，A02/A03 尚未开始。

### A02：可选图表与指标协议

主要文件：`analytics/capability.py`、问数结果转换代码、`frontend/src/types.ts`、`services/analytics.ts`。

- [x] 保留 SQL/table，增加严格后端契约与前端联合类型；扩展 dataset 标注值类型、未知单位、来源精度、实际 SQL 范围、LIMIT/截断与返回行数。
- [x] chart/metric 只引用同结果内唯一的 tableId/列；执行节点记录 SQL，保守匹配 A01 公式与实际别名，不调用模型造值或在前端求 KPI。
- [x] 空结果、未匹配公式、字符串数字、复杂未支持 SQL、精度或扩展预算不足时保持基础结果；不为展示补零或截取新的图表子集。
- [x] 锁定 analytics-result.v1 / analytics-blocks.v1、自描述版本、未知结果安全回退和字符串数值精度；不新增 diff/conclusion 或提前绘图。

2026-12-06 A02 代码完成待运行验证：新增 `result_contract.py` 与 `presentation.py`，只对已执行且可追溯的聚合附加可选数据集及指标/单系列柱状图引用；前端共享解码覆盖 SSE、快照、历史恢复和渲染入口，未知或无效扩展不影响基础结果。没有 A03 图表组件、ECharts 或新布局。契约及预算详见 `deploy/a02-result-contract.md`，状态见 `a02-contract-status.json`。

本轮仅 Vue 类型/构建、6 文件 Python AST、JSON 与差异静态检查；未执行 SQL AST 匹配或数值分支测试，未启动服务、调用模型/数据库、修库、重建索引、提交推送或部署。实际聚合对应关系与前后端降级行为仍待授权运行验收，A03 当前状态见下节。

### A03：BI 卡片和图表

主要文件：`components/ResultBlocks.vue`、拟新增 `blocks/{ChartBlock,MetricBlock}.vue`、`views/ChatView.vue`。

- [x] 基于 A02 契约完成 Stitch 主态/辅助态复核 → Figma 独立可编辑组件与桌面/窄屏 → Vue，不重排应用骨架。
- [x] 引入 echarts 6.1.0，只注册 Bar/Grid/Tooltip/Aria/Canvas；点击图表才加载独立分包，保留表格入口、等高加载/失败与主动重载。
- [x] 默认明细表，同结果单系列图表切换与展示指标选择；SQL 和实际口径可折叠查看。无 conclusion 字段，不新增结论。
- [x] 原字符串指标、单位未知/近似提示、NULL、SQL LIMIT 与仓储截断保真；CSV 仅导出已返回行，非空单元格和表头安全文本转义。

2026-12-06 A03 代码完成待运行验证：Stitch 主屏 `989c04558e0b4275b306ff714e68efe8` 与辅助屏 `918afc75803b4a95bf2baa7390567c21` → Figma 页面 `66:24`、桌面 `66:64`、图表 `66:194`、窄屏 `66:233` → AnalyticsResult/MetricBlock/ChartBlock。修正设计工具虚构表名、LIMIT 过度声明与大数精度混用。文档见 `deploy/a03-bi-cards.md`，设计证据见 `design/a03-bi/`。

本轮只执行类型/生产构建、锁文件/动态分包和 JSON/差异静态检查；未运行测试或浏览器，未启动服务、调用模型/数据库、入库、提交推送或部署。真实 Canvas、导出、焦点及异步资源状态仍待授权验收；后端/数据源本轮未改，S01/S02 尚未开始。

## 阶段 5：服务运营闭环

### S01：围绕一个问题展示上下文

主要文件：`unified/{contracts,capability,repository}.py`、`frontend/src/services/unified.ts`、`platform.ts`、`App.vue`。

- [x] 复用 ServiceCase、现有能力 facts/evidence 和订单明细，整理客户授权范围、订单、产品、适用手册、物流及资格理由的最小响应。
- [x] 后端没有返回的姓名、型号、保修时间或判断依据不展示为已确认事实。
- [x] 先设计新增上下文面板，明确与引用抽屉互斥或切换，不再新增占满屏幕的第四列。
- [x] 以真实版本、选中订单和本次问题更新面板；不把模型诊断当作维修结论。

2026-12-07 S01 代码完成待运行验证：Stitch 屏 `97d2bc4deeb14521a8c2733898f6ea79` → Figma 独立页面 `69:123`、桌面 `69:150`、窄屏 `69:244` → Vue 同一右侧栏。后端新增可选 `service-context.v1` 投影，同事务绑定真实问题/会话/任务/最终版本；前端只在最新完成任务且版本匹配时展示。查询中、断连、状态版本变化或旧结果缺字段时不回填旧快照。详见 `deploy/s01-service-context.md` 和 `design/s01-context/`。

本轮仅完成 AST、类型检查、Vite 构建、设计/JSON 与差异静态复核；未运行测试、启动服务/浏览器、连接业务数据、入库、提交推送或部署。真实 SSE、恢复、焦点及响应式仍待授权验收；S02 未开始。

### S02：澄清、解决和归档

主要文件：`api/routes/platform.py`、`storage/repository.py`、`unified/`、`services/unified.ts`、`platform.ts`、对应服务卡片。

- [x] 复用已有 ServiceCase 状态和 confirm-resolution/close 接口，不新建重复工单系统。
- [x] 区分运行 completed、回答 answered、用户确认 resolved 与归档 closed。
- [x] 澄清只提交当前 interaction ID/version；解决确认绑定 answer_run_id；重复提交沿既有幂等规则。
- [x] 问题未解决也可结束跟进，但不能显示“已解决”；订单写操作始终禁用。
- [x] ServiceCase 历史恢复与 E03 共用引用，不在前端维护第二份权威业务状态。

2026-12-07 S02 代码完成待运行验证：Stitch 屏 `403f15be667c44718f59905175a05ec0` → Figma 独立页面 `72:138`、桌面 `72:143`、窄屏 `73:184` 和八类边界态 → Vue ServiceCaseCard。本地核对、提交锁、同语义命令幂等键及当前状态读回；从既有事件投影 close_reason 区分未解决结束与已解决归档。澄清核对当前持久化指针，resolved/closed 锁定后续提交，completed 不等于已解决。无新表/路径/依赖。详见 `deploy/s02-case-lifecycle.md` 与 `design/s02-lifecycle/`。

只执行 AST、类型/生产构建、JSON/设计哈希及差异静态检查；未生成或运行测试、未启动容器/服务/浏览器、未连接业务数据、未入库、提交推送或部署。真实幂等/并发、断线恢复与焦点仍待授权验收；P01/P02 未开始。

## 阶段 6：性能和工程收尾

### P01：按页面动态加载

主要文件：`frontend/src/App.vue`、后续 PDF/图表入口。

- [x] 保留 Hash 导航，使用 Vue defineAsyncComponent 按页面拆包，保留核心布局与通用组件。
- [x] 提供局部加载/失败重试状态；重试仅重载组件，不重提业务任务。
- [x] 图表/PDF 重依赖只在功能使用时加载；不自动引入虚拟列表或动画库。
- [x] 构建检查只记录包体与 chunk 信息，不将其称作首屏速度实测。

2026-12-07 P01 代码完成待运行验证：五个视图经 AsyncPage + defineAsyncComponent 动态加载；loading/error 仅作用于主内容区域，手动重载不重新提交任务。保留 Hash、原 Props/引用事件与页面生命周期，无新依赖或页面骨架重排；图表按需边界和受控原件策略不变。初次构建入口 JS 168.30kB（gzip 60.70kB），选中页面及共享依赖仍需加载，非首屏速度实测。记录见 `deploy/p01-page-loading.md`、`deploy/p01-bundle-audit.json`。

只完成类型、构建/manifest 与差异静态检查；未运行测试、启动服务/浏览器、执行真实调用或提交部署。资源失败、慢网切页、焦点及各页恢复待授权验收。按用户本轮顺序，完成 P01 后继续 V01；P02 未开始。

### P02：已有优化复核和文档同步

主要文件：`deploy/loading-performance.md`、本轮已有性能修改、根 `README.md` 及部署说明。

- [x] 单独复核统一服务版本读取/SSE 收尾、10/60/30 秒轮询、知识摘要 7→3 查询改动。
- [x] 核对 Worker/Vercel/Nginx 的静态资源私有缓存和 HTML/API no-store 边界，不取消 Access、不开放公共业务缓存。
- [x] 记录现有 AI Harness、并发、SQL 行数和上下文预算，维持显式配置，不直接套用建议数值。
- [x] 仅修复静态可确认的问题；SQL 执行计划、接口延迟、浏览器瀑布图和资源峰值另列为未运行项。
- [x] 文档说明 Git push、Vercel 发布、本机容器更新是不同操作；不自动执行任何一种。

2026-12-07 P02 代码完成待运行验证：复核既有链路与预算，仅补齐普通 API/HTML 缓存边界、静态资源失败响应 no-store、浏览器业务 fetch no-store。保留 Access、私有资源缓存、原件 no-transform、SSE/版本一致性读取、10/60/30 秒轮询、摘要三次顺序查询及原预算。记录见 `deploy/loading-performance.md`、`deploy/p02-performance-review.json`，根 README 与部署说明已同步。

类型/构建、9 文件 Python AST、3 脚本 Node 语法、JSON/静态分包及差异检查通过。Nginx 仅文本审阅，未执行 nginx -t；未启动容器或浏览器、运行测试、执行真实调用、读真实 .env 或云配置、提交推送/部署。全部路线图实施项现在均只有代码与静态证据，不代表整体业务运行验收完成。

## 静态检查与后续运行验收

单项实施时按变更选择以下命令，不执行整套与任务无关的检查：

```powershell
# 前端类型与构建；不启动开发服务器
npm --prefix frontend run build

# 对选定 .py 文件使用 ast.parse；不 import 应用、不连接服务
# PowerShell 脚本使用 Parser.ParseFile 检查语法
# JSON 仅解析选定无凭据配置；YAML 只做离线语法解析

git diff --check
```

没有真实服务时不能验证 MySQL 查询结果、数据库权限、SSE 时序、浏览器焦点/滚动、Cloudflare/Vercel 配置生效、PDF Range、GPU 推理或模型回答质量。后续由用户明确启动独立运行验收任务；不把这些检查改名为“静态验证”后偷偷执行。

## 重点审阅风险

1. SSE 迟到事件、缺口、waiting_input 与取消并存时，不能覆盖正确终态或重复提交。
2. 同会话旧引用版本和其他会话回调不能进入当前回答；演示记录不能标成后端任务。
3. 型号演示映射、未发布版本、无原件与无页码均须可读降级，不猜测适用性。
4. Markdown 链接、模型 HTML、图表参数和 PDF 路径均属于不可信输入，禁止扩大执行能力。
5. 私有静态缓存与 Access 撤销、业务数据 no-store 必须分开考虑；浏览器已缓存代码不代表有权限读取 API。

这些是后续运行验收的重点，不在当前阶段承诺已覆盖或通过。
