# 第 19 阶段前端静态收口

## 1. 当前总目标与验收标准
在第 01–18 批与并行实现上统一直达路由、本人会话恢复、快照保护、五套主题和移动端布局，保持权限、版本、修订、原键和交易语义。

## 2. 已完成改动清单
本轮按 19A–19H 八个检查点推进，以下路径相对 frontend/src/，共 43 个不同源码文件。AppShell.vue 在 F、H 两批分别收口。
- 19A　`services/navigation.ts`、`views/CatalogView.vue`、`views/AdminProposals.vue`、`views/DocumentView.vue`。提案链接由 documentProposalHref 生成，parseProposalTarget 仅接受普通入口、tab=label 或 tab=document-bind，后者可带一个 64 位小写十六进制 doc。拒绝未知、重复和不匹配参数。AdminProposals 通过 target 接收地址，以 reconcileSelection 和 canDraftBinding 核对当前获准的未绑定列表。保留原请求追踪、人工复核、超管确认、版本及修订。文档管理页收拢定位复制、治理与上传队列入口，目录预览回收复核原图。
- 19B　`WorkspaceApp.vue`、`platform.ts`、`services/session-references.ts`、`services/search-targets.ts`、`services/view-transition.ts`、`services/motion.ts`。统一 sessionPath 和 legacySessionId。实时工作树已有旧路由与本人历史恢复，沿用 legacyCandidates、getSession、openServerSession 和 restoreSession。校验旧本机路径、候选 ID 和模式，身份或路由变化取消读取，零条打开历史，唯一匹配替换为正式地址，多条供选择，未核实可重试。保留商品会话和指定 run_id。navigate 仅写 Hash，runSnapshot 统一路由与商品共享图，跳过 MCP、登录、账号、已挂载及异步加载中的导入区。普通同页查询不截图，方案、订单及新上传按层次切换。导出反馈遵循复制回执。
- 19C　`features/catalog/components/EvidencePreviewModal.vue`、`components/workspace/VisualEvidenceViewer.vue`、`features/catalog/components/CompareOverflowModal.vue`、`features/catalog/components/SpecificationTable.vue`、`components/blocks/RerankedSourceDeck.vue`、`components/DecisionSummary.vue`。证据、对比、引用和决策状态使用主题变量，灯箱放大可向两侧滚动，短屏限制工具栏与检查器高度。
- 19D　`views/KnowledgeAdminView.vue`、`components/KnowledgeUploadRecords.vue`、`features/catalog/components/CatalogGovernance.vue`、`features/catalog/components/ManagedDocuments.vue`、`features/catalog/components/ManagedProductList.vue`、`features/catalog/components/RequirementDraft.vue`。资料管理、回执与商品维护沿用现有读取、筛选和业务状态。处理记录按 jobId 与 skuId 隔离，移除空态重复上传入口。治理卡片按 maintenance 实际宽度换列，统一按钮、骨架和阴影。
- 19E　`components/ui/BorderBeam.vue`、`components/ui/AnimatedBeam.vue`、`components/workspace/OrchestrationBeamCard.vue`、`features/catalog/components/SelectionRanking.vue`、`components/blocks/ChartBlock.vue`、`services/chart-engine.ts`。图表和导出读取主题表面色，光束使用语义色及减少动态效果偏好，排序移除常驻装饰。保留现有编排卡，未重新挂载。
- 19F　`components/PageLoadState.vue`、`components/mcp/KeyList.vue`、`views/LoginView.vue`、`layouts/AppShell.vue`、`styles/atelier.css`。加载状态适配所在滚动区，清理登录页未使用的背景、密钥页硬编码阴影以及强制覆盖会话、来源、选型组件的旧规则。目录主列归 AppShell。
- 19G　`styles/v2-polish.css`、`styles/v2-workbench.css`、`styles.css`、`workspace.css`、`features/catalog/copilot.css`。删除旧顶栏、旧商品网格、旧工作台覆盖、悬浮对比栏占位和移动表单强制单列。目录编辑器布局限定在 catalog-live-copilot 内。保留真实组件仍使用的基础样式和开发预览。
- 19H　`layouts/AppShell.vue`、`components/commerce/OrderLocator.vue`、`components/commerce/SandboxOrderDetail.vue`、`features/catalog/components/ProductDetail.vue`、`features/catalog/components/SelectionPlanDetail.vue`、`features/catalog/components/SelectionList.vue`。AppShell 的 reference-docked 恢复双列网格，订单定位与详情去除嵌套 main。详情、选型清单和历史方案使用 catalog-canvas 容器断点，长字段可换行，窄屏操作区保留原动作。

## 3. 当前状态与已运行检查结果
静态实施已完成可验收，功能和视觉尚未验证。已完整读取交接、23 号计划与第 19 阶段指定的六个源文件，并对照历史计划 A2、A3 和实际权限、会话、转场、样式入口。分批执行 Get-Content、rg、Select-String、git status --short、git diff --stat、git diff --check 和 git rev-parse --short HEAD。HEAD 为 a736263，43 个目标文件合计 +1566/−2154，含此前和并行差异。目标 git diff --check 最终退出码 0。交接文件仍未跟踪。全站源码回读只见一处实际 startViewTransition 调用。
中途 rg 重定向遇到 “Program 'rg.exe' failed to run: Access to the path ... is denied.”，改为直接检索。motion.ts 曾提示 “new blank line at EOF.”，已修正。编辑辅助脚本曾报 “Unexpected token ','” 和 “components/PageLoadState.vue overlap 187”，已按实际文件分开处理并核对。Git 提示部分文件 LF 将转 CRLF，未批量格式化。

## 4. 未完成事项与下一步第一条指令
1. 如继续验收，先完整读取本文件、docs/redesign-v2/23-porcelain-teal-frontend-plan.md 及对应批次关键文件，再核对最新工作区差异。三项决策已落地，勿重复实现。
2. 仅在获得明确授权后按计划第 8 节核验提案直达、撤权、旧会话零条与多条、快速切页以及 MCP 导入与商品共享图之间的快照边界。核对真实浏览器下的五套主题、短屏、键盘、滚动与来源停靠。
3. 未执行测试、构建、类型检查、浏览器验收、业务请求、提交、推送或部署。未对并行成果作运行时无回退保证。

## 5. 关键约束与已排雷结论
仅维护本前端交接。保留原权限及用户作用域、授权修订、版本与原键恢复。现有会话恢复已由并行窗口接入，旧地址只能经当前账号核实，不按本机 ID 猜测服务端会话。保留商品会话分流、服务端资料检索与既有功能开关。未改变后端、实体、接口或另行引入依赖。以下为第 01–18 批及早期历史记录，与本节冲突时以本节和实时工作树为准。

---

# 瓷白湖青前端设计实施（独立于下方交易接入记录）

## 1. 当前总目标与验收标准
依照 `docs/redesign-v2/23-porcelain-teal-frontend-plan.md` 逐批重构前端，五套主题、导航、目录与助手按可用宽度适配，保持权限及原有业务行为。第 01–18 批已有前端静态实现，本轮完成第 14–18 批代码改动，尚未进行功能或视觉验收。验收以第 8 节的可用宽度、五主题、键盘、数据权限与异常恢复标准为准。

## 2. 已完成改动清单
路径以 `frontend/src/` 为基准，保留共享工作区与并行开发成果。
- 01–05 批沿用交接中已完成的主题、基础样式、导航、目录/助手和筛选实现，未重复改造。
- 第 06 批已完成 `features/catalog/components/ProductCard.vue`、`ProductGallery.vue`、`ProductVisual.vue`、`ProductQuickPreview.vue`、`components/ui/MotionModal.vue`、`views/CatalogView.vue` 和 `services/motion.ts` 的预览收口。源图只有在同 SKU、同 URL、已加载且仍可见时才参与 shared-element 展开与回收，缺图、换款、起点不可见或减少动态效果时直接呈现。预览桌面次操作已移到固定底栏，移动端保持 `100dvh`、安全区一次补齐和正文单滚动区，图库左右键和型号左右键分工隔离。
- `MotionModal.vue` 增加打开时焦点进入、Tab 循环、关闭后回到触发器，保留 busy 和叠层语义。`MotionDrawer.vue` 对齐 `closed` 与 `busy` 透传。
- 第 07 批已更新 `services/view-transition.ts`、`services/motion.ts`、`components/ui/MotionPopover.vue`、`components/ui/AnimatedGraphic.vue`、`WorkspaceApp.vue`。路由转场可跳过旧过渡并接续最新路径，Modal/Drawer/Popover 在 reduced-motion 下即时完成，Popover 保留传入定位样式，通知和首屏商品错峰动画不依赖动画完成回调，装饰光效默认暂停且仅在卡片交互时运行。
- 首屏商品只对初次目录数据的前六项播放一次 340ms 入场和 50ms 错峰，计时器清理后筛选、翻页、密度切换和返回不会重播。
- 第 08 批已更新 `features/catalog/components/EvidencePreviewModal.vue`、`SpecificationTable.vue`、`CompareOverflowModal.vue`。证据灯箱具备独立 Esc/Tab 焦点边界和触发点恢复，证据按钮补充可读标签，对比超限读取在关闭或卸载时中止。
- 第 08 批补充 `features/catalog/components/ProductDetail.vue`、`ProductComparison.vue`、`RequirementComparison.vue`。无来源的单品速览按钮明确不可进入证据预览，单品证据统计只把已发布原件已核验计入原件项，矩阵窄屏给出横向滚动提示并收窄参数列，需求对比缺少摘录时保留可读占位。
- 第 09 批更新 `features/catalog/components/SelectionList.vue`、`SelectionConditionBuilder.vue`、`SelectionPlans.vue`、`SelectionRanking.vue`、`features/catalog/selection.css`。清单明确显示已保存、仅内存、跨标签冲突和读取中状态，手机操作区改为整宽顺序布局，条件权重滑块绑定条件文字，品类元数据失败可就地重读，排序摘要按真实未通过硬约束计数并标记所有待核对项，排序矩阵补充可聚焦的横向滚动区域。
- 第 10 批续接 `components/workspace/WorkspaceSessionRail.vue` 的 focusAction、renameKey 与焦点恢复，保留置顶版本目标，删除前回焦原行。 `components/Composer.vue` 的 dismissMenu 处理 MCP 与模板互斥、Esc 回焦和输入法边界。`components/workspace/WorkbenchContextPanel.vue` 增加分组键盘导航、减少动态效果及填入提问后的 focusComposer。`views/ChatView.vue` 收窄长答案，短屏限制编辑区高度，保留原消息跟随与空态。 `composables/useDualWorkspaceRails.ts`、`WorkspaceApp.vue` 使用工作台实际宽度和 visualViewport，正文不足 600px 时检查器临时收起，浮层互斥并回焦，清理重复的会话栏样式。复用已有的 `components/workspace/OrchestrationBeamCard.vue` 交互动效，现首页未挂载此组件，未重新引入。
- 第 11 批更新 `views/TasksView.vue` 的 resultLabel、筛选空态、来源、手机摘要和步骤顺序，`WorkspaceApp.vue` 接通任务页已有预览事件。`components/RunSteps.vue` 的等待时间按任务重新起算，状态与计时播报分离。`components/ResultBlocks.vue` 的 copyAnswer 等待真实回执，移除逐条消息重复播报。`components/blocks/TableBlock.vue` 处理吸顶表头、滚动与行高亮清理，选行定位沿用 AnalyticsResult。 `components/RunDecisionSummary.vue`、`components/blocks/TextBlock.vue` 沿用原冻结、渐显和减少动态效果实现。RunSummary 仅含执行状态，未从列表行推断目标达成情况。
- 第 12 批 `services/chart-engine.ts` 的 createChart 从主题取色并按动态偏好控制延迟，`components/blocks/ChartBlock.vue` 补上占比条件和明细入口，沿用数据集与原数值排序。`components/ui/CountUpNumber.vue` 响应动态偏好变化，读屏只提供目标值。`components/ServiceCaseCard.vue` 移除无回执支撑的推测步骤，核对默认聚焦返回，按原操作回焦。`components/ServiceContextPanel.vue` 与 `WorkspaceApp.vue` 的 showContextCitation、closeSource 支持在同栏切换快照与来源，保留上下文滚动和回焦。当前快照失效时退出该来源。
- 第 13 批更新 `views/LoginView.vue`，登录框按目录开关选择双栏或单栏，保留原身份读取、验证与首次改密分支。缩小表单列至 380–440px，去掉入场等待，新增配色保存失败提示、规则关联和手机配色布局。`components/LoginPreview.vue` 将原三场景轮播改为不含模拟业务数据的静态规格对比与原文核验示意。`views/AccountAdminView.vue` 移除嵌套 main，改密字段支持自动填充与一致性提示，管理弹窗就近显示错误，窄屏头像和操作重排。沿用 `App.vue` 与 `components/AsyncPage.vue` 现有身份和懒加载、失败重读逻辑。
- 第 14 批更新 `views/WorkbenchRecords.vue` 的 ledger、demonstration 分区和 exportRows，真实订单概览按筛选前本页统计，CSV 与按钮共用本页筛选行，台账手机只留关键列和明细入口。`components/records/OrderFulfillmentTimeline.vue` 改纵向节点，详情保留源库时间与缺失值。`components/commerce/SandboxOrdersPanel.vue`、`AdminFulfillmentPanel.vue` 识别演示与归档，切轮保留原键、权限和确认。`features/catalog/components/SandboxOrderModal.vue` 按已创建订单展示回执金额，窄屏单滚动。
- 第 15 批 `layouts/AppShell.vue` 提供 administrationSidebarVisible，`components/workspace/AdminModuleNavigation.vue` 仅在无侧栏时展示同源入口，`AdministrationSidebar.vue` 小屏使用原生 dialog，`views/AdminOverview.vue` 优先角色权限，审计小屏按字段排列。`views/AdminProposals.vue` 区分推荐、确认、拒绝、核对与未返回统计，逐项保留修订和版本。`components/ui/MetricRibbon.vue` 更新数字、选中与焦点样式。未放宽带参路由。
- 第 16 批沿用 `views/CatalogAdminView.vue` 的真实挂载。`features/catalog/components/CatalogManagement.vue` 的 section、dirtyBasic、dirtyGallery 和 reviewBox 处理四区横向选择、未保存提示和确认聚焦。`ManagedProductList.vue`、`SpecReview.vue`、`ManagedGallery.vue`、`ManagedDocuments.vue` 适配长标识、核验表单、图片来源与关联资料，保留 no-store 和原有请求。`features/catalog/management.css` 去除与订单页重叠的旧规则。
- 第 17 批 `views/KnowledgeAdminView.vue` 沿用服务端检索和授权分支，区分无匹配和分页空态。`components/KnowledgeManagement.vue`、`KnowledgeUploadRecords.vue` 区分预检、提交、本人回执与结果文档最新修订。`views/DocumentView.vue` 的 copyCitationLink 支持复制当前管理页定位和重读，`components/workspace/VisualEvidenceViewer.vue` 翻页时清除旧页并保留灯箱，撤权关闭，`components/OriginalAccess.vue` 显示物理页与失败路径。
- 第 18 批 `views/McpView.vue` 的 activeKeyCount 采用已读取的服务端统计，一次性凭据仅在接入区渲染，状态播报与明文分开。`components/mcp/KeyList.vue` 显示授权范围，`ExternalMcpPanel.vue` 区分本页与全量，displayEndpoint 仅显示来源域，保留本页 URL 检索，试调参数变化后返回确认前，使用已有只读条件。`ImportDialog.vue` 限制导入错误回显，`AuditTable.vue` 窄屏逐字段展示。`services/view-transition.ts` 的 runViewTransition 跳过 MCP 路由与已挂载私密区的转场快照。
- 本轮按第 14–18 批修改 29 个前端源码文件及本交接文件。清单中沿用 `views/CatalogAdminView.vue`，另涉及 `layouts/AppShell.vue`、`features/catalog/components/SpecReview.vue`、`services/view-transition.ts`。并行窗口持续更改知识组件、上传状态、图件权限及关联资料入口，按实时文件保留。第 14 批详情有 openingOrderId 读取反馈，第 17 批灯箱有 restoreViewerFocus 回焦。
- 上轮从共享工作树已有第 10 批部分改动继续，实际修改 17 个前端源码文件和本交接文件。已按第 10–13 批回读关键符号。工作区另有并行变更，包含 `WorkspaceApp.vue` 中按真实任务和修订处理预览的 openEvidencePreview、`WorkbenchContextPanel.vue` 等。继续沿用实时工作区内容，禁止用旧快照覆盖。

## 3. 当前状态与已运行检查结果
已完成第 14–18 批源码实施，待授权验收。已执行 Get-Content、rg、git status --short、git rev-parse --short HEAD、git diff --stat 和 git diff --check，并逐批回读关键模板和脚本。最近 HEAD 为 a736263。共享前端目录在核对时有 94 个已跟踪文件的变更，指定范围 29 个文件的 git diff --check 退出码为 0。统计包含并行改动，交接文件仍未跟踪。一次 rg 管道报 “Program 'rg.exe' failed to run: Access to the path ... is denied.”，改用直接读取。中途检查点匹配旧段落未命中，已按实际正文更新。未生成、修改或运行测试，未构建、类型检查、浏览器验收、请求业务接口、提交、推送或部署。

## 4. 未完成事项与下一步第一条指令
1. 先完整读取本文件、`docs/redesign-v2/23-porcelain-teal-frontend-plan.md` 和待核对批次的关键文件，再查看最新工作区差异。第 14–18 批不用重新实施。
2. 待明确授权后按计划第 8 节验收。优先核对真实与演示分区、归档、CSV 本页行数、移动端履约与原键恢复，再检查提案回执、四区草稿、受控修订、原件翻页与焦点、MCP 敏感区域和窄屏。保留服务端资料检索，未改为本页过滤。保持提案带参直达限制，未改只读对照文件 platform.ts 的 navigate，仍需核对独立转场入口。
3. 未获授权前不运行测试、构建、类型检查、浏览器验收、业务请求、提交、推送或部署。五主题、缩放、手机键盘、读屏和真实业务行为留待另行授权核验。

## 5. 关键约束与已排雷结论
前端窗口只维护本文件，不读取或修改 `HANDOFF_BACKEND.md`。保留既有权限、交易接入、选型、原键恢复、Hash 路由、SKU 详情读取和接口契约，不添加模拟数据、字段、默认值或业务规则。预览切换不触发模拟下单、咨询或写清单，换款时详情、选择状态和下单草稿按 SKU 隔离。共享图片过渡只使用已就绪且匹配的真实图片，任何异常直接淡入。减少动态效果时不依赖动画回调，焦点和业务状态独立完成。当前没有运行自动测试或页面验收，不能将静态差异检查表述为编译或功能通过。
---

# 掌柜智元前端实施交接

## 1. 当前总目标与验收标准
完成 B7–B9 的本人履约、逐行售后、后台处理与受保护的演示切轮。GitHub 推送触发 Vercel 自动生产部署。

## 2. 已完成改动清单
- 46f39a4 包含 frontend/src/components/commerce 下的 OrderFulfillment、ParcelTimeline、PostsaleApplication、PostsaleDetail、SandboxOrderDetail、SandboxOrdersPanel 和 AdminFulfillmentPanel。按服务端权限与版本开放对应动作。
- frontend/src/composables/useFulfillment.ts、useCheckout.ts 与 services/commerce.ts、commerce-operations.ts、order-reading.ts 处理原键、对象互斥、草稿与轮次失效。components/workspace/CommandPalette.vue 收起旧轮结果，features/catalog/components/SandboxOrderModal.vue 在提交时固定清单快照。
- a736263 单独提交了后续工作区内商品预览、弹窗尺寸与焦点恢复改动。后端相对上次提交无变化。

## 3. 当前状态与已运行检查结果
已部署，待业务验收。npm.cmd --prefix frontend run type-check 最终通过，git diff --cached --check 未见问题。GitHub master 指向 a736263，Vercel 两次自动生产部署均已回读 READY。未主动部署前端，未运行测试和浏览器验收。

## 4. 未完成事项与下一步第一条指令
用户将 C 阶段留到后续。若开始 C，先阅读 docs/superpowers/plans/2027-01-01-zhanggui-frontend-03-history-knowledge-p1.md 和 C1 对应代码，按授权范围继续。B7–B9 尚无真实业务验收结论。

## 5. 关键约束与已排雷结论
后台查阅不等同于有履约权限，切轮仅超级管理员可操作。未知结果复用原操作，不自动换键。不得以部署成功代替业务验收。

---

## 历史记录（B5、B6，状态以上方为准）

### 1. 当前总目标与验收标准
依照 `docs/redesign-v2/23-porcelain-teal-frontend-plan.md` 逐批重构前端，五套主题、导航、目录与助手按可用宽度适配，保持权限及原有业务行为。

### 2. 已完成改动清单
路径以 `frontend/src/` 为基准，原工作区已有部分瓷白湖青主题修改。
- 01 主题　`../index.html` 预读原配色偏好，`services/theme.ts` 的 initializeTheme 恢复后交接底色，`components/workspace/WorkbenchThemeMenu.vue` 从 themes 读取各项描述。 `design-tokens.css` 补手机字阶、栏高与边距，`themes.css` 调整四套主题控件边界和表头，午夜青黛独立使用媒体遮罩。
- 02 基础　`styles.css` 与 `styles/v2-workbench.css` 统一标题、正文、控件、表格和焦点。 `styles/v2-polish.css` 取消目录标题装饰与画布光晕，`styles/atelier.css` 去除全局衬线、根层重复动画和目录卡片无条件动画，`styles/button-feedback.css` 限定忙碌反馈到实际按钮。 `styles/tailwind.css` 只读沿用现有变量映射。

- 03 导航　`components/workspace/TopNavigation.vue` 使用现有 workbenchNavigation、useAdministrationLinks 和两组独立计数，补 AI 触发按钮、手机菜单配色与退出。 `components/workspace/CommandPalette.vue` 对齐主题名称，缩小窄屏入口。原未跟踪的 `components/workspace/GlobalSelectionDock.vue` 改为顶栏选型管理和目录行内对比栏，保留各自移出与清空语义。 `WorkspaceApp.vue` 移除跨页悬浮挂载，`layouts/AppShell.vue` 将栏放入目录主列并提供跳到主内容入口。沿用 `services/navigation.ts` 和 `workspace.css`，未改其文件内容。
- 04a 分栏　`layouts/AppShell.vue` 修复实际父子分栏、遮罩层级和焦点回退，`styles/v2-polish.css`、`styles/v2-workbench.css` 删除重复网格、底部占位和旧视口判定。 `composables/useResizablePanel.ts` 按可用宽度给出 380/400/440px 默认值，保留已存 380–620px 和折叠偏好。 `components/workspace/ResizeHandle.vue` 补充键盘提示。 `views/CatalogView.vue` 中真实结果与骨架共用 catalog-results 容器断点，标题收纳结果数、密度和刷新，目录相关页面保留助手，订单和个人资料不挂载旧咨询占位。

- 04b 助手　`features/catalog/components/CatalogCopilot.vue` 的 showSource、hideSource 保留消息区 DOM、滚动位置和来源焦点，范围可展开，保留真实功能开关与草稿禁用条件。`features/catalog/copilot.css` 处理短屏与输入区，`features/catalog/catalog.css` 更新状态和表格字阶。`views/CatalogView.vue` 的 listKey 变化回到结果顶部，加载期间限制旧结果交互。
- 05 筛选　以下 P 表示 `frontend/src/features/catalog/components/`。`P/ProductFilters.vue` 单一搜索框、ResizeObserver、Teleport 和原生 dialog 复用筛选表单。closeSheet 保留草稿，resetDraft 撤销，submit 校验后改地址并归零偏移，filterIssue 保留现行单位、类型与数值校验。`P/RequirementDraft.vue` 成功应用后发出 applied 关闭抽屉，适配主题与窄屏。`P/DomainStrip.vue` 标注全库范围，`P/CatalogPagination.vue` 调整分页换行和触区。`components/AppSelect.vue` 仅在菜单打开时消费 Esc，按 visualViewport 调整可用高度。
- 06a 卡片　`P/ProductCard.vue` 重新组织 4:3 展台、紧凑图、型号、标题、语义标签、规格换行、来源冲突、归档数、已核验比例和咨询入口，沿用 summary 的真实排序。`P/SelectionButtons.vue` 对比为主操作，保持加入清单的读取和冲突语义。`P/ProductVisual.vue` 调整示意文字和图片入场，`P/ProductGallery.vue` 的 galleryKey 独占图轨区域左右键，单图隐藏多余控件。
- 06b 预览　`views/CatalogView.vue` 通过 showPreview、restorePreviewFocus 记住 `P/ProductCard.vue` 传入的真实触发器，去掉预览根节点的 SKU key。`P/ProductQuickPreview.vue` 的 step、switchModel 仅在预览内部处理换款，按 SKU 隔离内容、结算入口与 SandboxOrderModal，保留交易回执和状态逻辑。`components/ui/MotionModal.vue` 仅调整 preview 尺寸与安全区。小屏固定选型和对比，详情、咨询及结算入口放在参数区末尾，桌面目前也采用这一位置。

### 3. 当前状态与已运行检查结果
进行中，01–05 已有实施代码，06 部分完成，07–18 未系统实施。接近 75% 上下文红线，停止开发。逐批执行 Get-Content、rg、git status --short、git diff --stat 和静态源码对照。未生成或运行测试，未构建、类型检查、浏览器验收、调用业务接口或部署。未确认编译或页面效果。Git 提示部分文件 LF 将在后续操作转 CRLF，未批量改写换行符。

重要：工作期间共享工作区 HEAD 从 c2b2c10622 变为 46f39a4，master 比 origin/master 领先 1，当前窗口没有执行暂存、提交或推送。最后 git diff --stat 仅余 MotionModal.vue、ProductCard.vue、ProductQuickPreview.vue、CatalogView.vue 共 4 个已跟踪文件（+123/-85）和未跟踪的 HANDOFF_FRONTEND.md。git diff --stat c2b2c10622 -- frontend 共 95 文件，混有并行任务，不代表本窗口的改动量。下一轮以实际文件和 Git 历史为准，避免重复实现或回退其他窗口成果。

### 4. 未完成事项与下一步第一条指令
1. 先完整读取本文件前端设计段、计划第 4.2、6、7、8 节、上述 06a/06b 组件、CatalogView.vue、MotionModal.vue 和 services/motion.ts。核对 46f39a4 以来差异、SKU 变化时的详情读取与结算隔离、移动端单滚动区和焦点回退，先收尾第 06 批。不要将下方交易任务作为本窗口下一步。
2. 按计划第 6.2 节实现同一张就绪图片的展开回收，缺图、换款后不匹配、起点不可见、减少动态效果时回退。补齐桌面底栏次操作、对比反馈和手机全屏短横屏处理，核对弹层叠加与焦点。第 07 批继续首屏一次性编排、最多六张可见卡片错峰、页面路径级动效与中断清理。
3. 08–18 对比详情、清单方案、会话、任务、图表、登录、订单、管理、维护、知识与 MCP 仍待按清单逐批推进。五主题实测、缩放、键盘、手机与业务验收待另行授权。

### 5. 关键约束与已排雷结论
前端窗口只维护本文件，不读取另一端交接文件。按每批 4–6 个文件核对工作区。保留并行开发的权限、交易接入、选型和原键恢复代码，不修改后端、实体及接口，不擅自运行测试、提交、推送或部署。下方历史记录的跨端读取步骤不适用于本窗口。

---

# 掌柜智元前端实施交接

### 1. 当前总目标与验收标准
完成第五轮 B5、B6 前端联合接入，使四个商品入口共用一次报价与显式价格确认，创建沿用同一账号和轮次的原键，订单详情按服务端版本开放支付和两类取消，未知结果先恢复原操作，清单只在首次成功且本机快照仍一致时移除。

### 2. 已完成改动清单

以下路径均相对 `frontend/src/`，保留工作区中其他既有修改。

- `composables/useCheckout.ts` 增加报价指纹、显式确认最新单价、同轮字典与完整报价检查、创建原键提交、`CHECKOUT_CONFLICT` 的 `latest_quote` 接收和成功订单状态保存。报价或选择变化会撤销旧确认，缺货仍阻止整单提交。
- `services/commerce.ts` 增加创建、支付和取消回执类型及原始请求发送函数，订单详情补充虚拟收货与承运商字段。
- `features/catalog/components/SandboxOrderModal.vue` 接入创建按钮、立即模拟支付与待支付选项、提交中防重复点击、成功摘要、带来源和轮次的详情链接，并保留结算弹窗不因创建回执自动关闭。
- `features/catalog/components/SelectionList.vue` 在显式选择移除时核对清单 `revision`、持久化状态、数量、备注、行版本、依据指纹和成交数量。任一条件不一致就保留本机清单行并提示核对。
- `services/commerce-operations.ts` 保持原操作正文仅在当前页内存中，另购许可在成功前不被业务拒绝提前消耗，重放、关闭和跨标签核对沿用原键。
- 新增 `components/commerce/SandboxOrderDetail.vue`，按来源和轮次读取详情，待支付只显示截止时间，归零后禁用动作并重读。支付、待支付取消和已付待发货取消均发送原版本和新原键，版本冲突、到期及未知结果回到核对路径。
- `components/commerce/OrderLocator.vue` 将明确的沙箱目标交给订单详情，旧链接和真实、归档来源仍保持原有独立定位。`SandboxOrdersPanel.vue` 更新当前沙箱订单可进入详情的说明。

### 3. 当前状态与已运行检查结果

当前为「代码已接入，未实际页面验收」。已执行 `Get-Content`、`rg`、`git status --short`、`git diff --stat` 和 `git diff --check`，并静态回读四个入口、报价服务、原操作恢复、订单定位和详情组件。未生成、修改或运行测试，未运行浏览器、构建或类型检查，未执行数据库迁移，未请求业务接口，未提交或部署。未产生真实下单、支付、取消、库存或清单验收结论。

### 4. 未完成事项与下一步第一条指令

1. 先读取 `HANDOFF_FRONTEND.md`、`HANDOFF_BACKEND.md` 及本轮涉及的 `useCheckout.ts`、`commerce.ts`、`SandboxOrderModal.vue`、`SandboxOrderDetail.vue`、`OrderLocator.vue`、`SelectionList.vue` 和原操作服务，核对字段与错误详情。
2. 在获得明确授权后，针对受控环境核对报价冲突、创建响应不明、支付与取消版本竞争、到期回读、跨标签恢复和清单快照保护。当前不得自行运行测试、构建或业务请求。
3. B7–B9 尚未实施，履约、明细售后、后台重置和清单之外的副作用继续保持关闭。

### 5. 关键约束与已排雷结论

- 选择范围与咨询、对比范围分开。四个入口只传当前选择，数量或范围变化必须重新报价，价格确认按 SKU 对齐且以分核对。
- 缺货不能自动减量、拆单或部分成交。变价即使降价或总额不变也必须显式确认，创建冲突后使用同次完整报价重新确认。
- 原操作查询 404 不能解释为失败。收起弹窗、Esc 或离开页面不关闭请求。原文可恢复时只能按原键、原轮次、原目标和完整业务输入重试。
- 清单默认保留。移除只处理首次明确成功、仍与提交快照一致且成交数量完全匹配的行，重放、跨页找回、本地冲突或持久化失败均不重复移除。
- 详情动作以服务端返回的权限、状态、版本和轮次为准。前台倒计时只做提示，归零不宣告取消、退款或释放库存。

## C 阶段联合实施记录

### 1. 当前总目标与验收标准
按 03 计划、第三轮 API §6–7 和第四轮交互 §10 实施 C1–C9。只恢复指定任务，补充按原交互处理，普通资料、历史引用、图件和原件均按当前授权读取，管理、上传和恢复各自核权。以下是本轮结束时的状态，优先于早期检查点。

### 2. 已完成改动清单
路径相对 frontend/src/。
- C1–C3　services/{api,run-events,run-recovery,analytics,unified,service,search-targets}.ts、composables/useRunHistory.ts、views/{TasksView,ChatView}.vue、WorkspaceApp.vue、platform.ts 接入指定任务、事件续读、筛选分页、按账号保留查询位置、原交互交接与同键重试。hasRunBaseline 排除空块，restoreSession 优先核对 pending_input.target_run_id、交互 ID 和版本。
- C4　features/catalog/copilot-store.ts、features/catalog/components/CatalogCopilot.vue、views/CatalogView.vue 按目标停止旧观察，只展示指定任务的消息。草稿按会话隔离，另一个会话的待确认请求保留返回入口，缺历史商品绑定时只读。
- C5–C6　services/{knowledge,workspace-hub,navigation}.ts、composables/{useKnowledge,useWorkspaceSearch,useNavigationAccess}.ts、views/{KnowledgeView,KnowledgeAdminView}.vue、components/workspace/{TopNavigation,WorkbenchContextPanel}.vue 分视角查询、八状态队列、授权后取运行记录、六组搜索及最近访问修订重核。
- C7　services/{citations,catalog}.ts、components/OriginalAccess.vue、components/blocks/{FigureGalleryBlock,FigureLightboxModal}.vue、components/workspace/VisualEvidenceViewer.vue、features/catalog/{useCatalogRead,types}.ts、features/catalog/components/{ProductDetail,RelatedDocuments,ManagedDocuments,EvidencePreviewModal}.vue 绑定原任务与修订。手册关联 ID 不再用作文档 ID。撤权和错误时清理预览，只有类目字典保留结果缓存。
- C8–C9　views/DocumentView.vue、components/{KnowledgeManagement,KnowledgeUploadRecords}.vue、features/catalog/components/CatalogGovernance.vue 实施版本写入、授权后治理、上传预检失效、本人回执、恢复原键和原修订核对、批准与继续发布分离。沿用 services/knowledge-management.ts 回执类型。

### 3. 当前状态与已运行检查结果
进行中。C1–C9 已完成本轮代码实施及静态核对，行为验收未运行。npm.cmd --prefix frontend run type-check（vue-tsc --noEmit）最终退出码 0，旧 Composer.vue 两处类型错误未复现。Python 3.12 内存 compile 和 symtable 静态检查覆盖 40 个改动或新增源码，未报语法错误或未解析全局符号。git diff --stat 与 git diff --check 已核对，后者退出码 0。PowerShell 管道捕获外部输出时出现 Access to the path ... is denied，改用 Select-String 和 Python subprocess 读取成功。统计含并行修改。新增文件不计入 git diff --stat。

### 4. 未完成事项与下一步第一条指令
1. 先完整读取两份 HANDOFF 的 C 阶段、docs/superpowers/plans/2027-01-01-zhanggui-frontend-03-history-knowledge-p1.md、第三轮 §6–7、第四轮 §10，并对照 git status --short 核实并行变化。
2. 优先核对跨设备旧任务、断线及换代、商品待确认请求返回、前台恢复、文档撤权后的历史与图件清理、审批响应丢失及同键继续发布。没有测试或迁移执行授权时仅做静态核对，不能把计划复选框改为已验收。

### 5. 关键约束与已排雷结论
不覆盖并行工作，不丢弃已有修改。未运行自动测试、浏览器验收、迁移、真实上传、恢复、AI 请求或部署，未提交。可见性不替代商品确认与客户授权。不得以最新任务、同名文件、相同页码或旧签名替代原凭据。新文件 backend/migrations/0025_knowledge_visibility.sql、frontend/src/services/run-recovery.ts、frontend/src/composables/useRunHistory.ts 及两份交接当前均未跟踪。

### C 阶段最终复核（静态已完成，行为待验收）

- 已按 03 计划、第三轮 §6–7、第四轮 §10 复核指定任务、补充、商品助手、资料和恢复入口。未改业务代码，未勾选验收项。
- C1/C3　`services/run-events.ts` 处理 `input.consumed` 只改状态，空块快照重放后可能保留旧选项。`platform.ts` 的 `restoreSession` 跳过独立 `service` 交互与跟随，需核对旧客服会话入口。`services/service.ts` 的 `submit` 每次生成新键。
- C4　`features/catalog/copilot-store.ts` 的 `cancelCatalogRun` 仅核对 generation，切换明确目标时只递增 restoreVersion。旧取消回包可能污染新会话。`deny` 会清空当前 pending，需区分旧任务读取被拒和原提交结果。
- C5–C9　管理列表已区分最新与发布，未展示可见性。引用直达核对原任务、修订和匹配项。上传回执只能定位结果文档的最新修订。恢复回执按原键、文档、修订、快照核对，查询和执行分离。
- 补充结论　`views/TasksView.vue` 对等待任务显示“前往补充”，但 `platform.ts` 的 `restoreSession` 对 service 不写入待办且不跟随活动任务，`components/blocks/OptionsBlock.vue` 将非 input 目标设为不可操作。尚未找到工作台调用 `serviceClientFor` 的入口。已交接后旧选项可能显示，失效选项有禁用保护，未发现可据此重复消费的证据。
- 商品咨询新建会话发生响应丢失时，`sendCatalogQuestion` 尚未保存 pending，原会话核对入口不完整。切换目标后须隔离旧取消的成功、失败和回读，不能因读取旧任务 404 清除未决提交。
- 对账　计划提及的 `features/catalog/context-store.ts`、`services/figures.ts`、`services/knowledge-management.ts` 沿用现状。`services/run-recovery.ts` 与 `composables/useRunHistory.ts` 仍未跟踪。复核仅修改本交接的 C 阶段记录，未重跑类型检查或测试。
- 下一步优先对齐 service 恢复和同键重试、商品未决请求与迟到回调，再核对已交接任务展示。未经授权不测试、迁移或写入业务数据。保留其他窗口改动。

### C 阶段第 4 项后续实施（优先于上方同项复核结论）

- 目标与状态　管理列表同时显示最新修订、当前发布版和可见范围。代码已完成，行为待验收。
- 本轮修改 `frontend/src/views/KnowledgeAdminView.vue` 的管理列表，读取已解析的 visibility，公开、私有、未知分开显示。沿用现有管理授权和版本写入流程，无普通列表扩权。
- 已执行 `npm.cmd --prefix frontend run type-check`，退出码 0。已对照 `git diff --stat` 和 `git diff --check`，后者退出码 0。未运行测试或浏览器验收。
- 后续有明确验收授权后，核对同一资料的旧发布版、新处理版和不同可见范围。保留 C1/C3/C4 等其他专项未完成项及其他窗口改动。

## AI 工作台专项目录
### 1. 当前总目标与验收标准
让工作台只展示可核实的任务和数据，支持精确排序、检索及可恢复输入。本节独立于已有主题、会话与 C 阶段交接，完整计划位于 WORKSPACE_DESIGN.md。
### 2. 已完成改动清单
路径相对 frontend/src/。platform.ts 清理初始会话、文档和任务样例，限制 latestCompletedBackendRun，copy 返回实际结果。views/ChatView.vue 和 components/Composer.vue 收紧提问、补充、键盘和补全状态，重排首页及输入区。services/workspace-prompts.ts 统一示例。components/workspace/RecentWorkspaceRuns.vue 读取本人工作台任务，WorkbenchContextPanel.vue 分页检索已发布资料并限定会话任务。services/analytics-order.ts、services/chart-engine.ts、components/blocks/TableBlock.vue、components/blocks/ChartBlock.vue 统一数字排序、当前行导出和图表占比条件。
### 3. 当前状态与已运行检查结果
源码已接入，未运行验收。首次 vue-tsc --noEmit 报 Mode 名称缺失及并行资料类型差异，已补回 Mode，资料端随并行实现更新。复核时完整前端 vue-tsc --noEmit --pretty false 退出码 0。已执行 git diff --stat、git status --short、git diff --check。未运行测试、浏览器、生产构建或部署。
### 4. 未完成事项与下一步第一条指令
复核并行改动保留上述 10 个文件的符号，特别是新增组件与两个服务。仅在获得验收授权且具备受邀会话后检查真实提问、补充、分页与查询空值。未验证线上视觉效果。
### 5. 关键约束与已排雷结论
本轮不处理歌曲模块或独立目录排序。禁止用演示数据填空。使用已有 listRuns、任务详情与知识库发布修订接口。不得将整个工作区差异归入本轮。
<!-- end-workspace-focus -->
