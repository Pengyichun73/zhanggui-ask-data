# 掌柜智元前端原型

Vue 3 + TypeScript + Vite，页面来自本项目 Stitch 布局与 Figma 可编辑设计。原有四组 Python/Vue 项目保持独立且未被改写。

## 启动

`#/admin` 为权限与审计只读入口；`#/admin/express`、`#/admin/users`、`#/admin/products` 为独立授权台账，`#/orders` 为本人授权客户的订单行与订单关联物流。导航按权限显示，直接访问仍受后端授权；关闭、无角色、空结果或依赖失败时不使用原型数据。D2复用现有工作台，Figma连接要求重新授权，新侧栏骨架尚未同步；AI调数留待D3。详见[只读台账实施记录](../docs/redesign-v2/13-dual-workbench-d2-reading.md)，原商品/知识管理与旧工作台保留。

在本目录执行：

```powershell
npm install --prefer-offline --no-audit --no-fund
npm run dev
```

默认本地地址为 `http://127.0.0.1:5190`。Vite 将同源 `/api`、`/healthz` 代理到本机 `8000`，源码开发时需先启动 API 与数据隧道。使用 URL hash 保留八类页面入口。

## 本机容器部署

前后端统一通过仓库根目录 `docker-compose.local.yml` 部署，服务器仅提供 MySQL、Milvus、ES 及其依赖。配置步骤见 `../deploy/README.md`。在仓库根目录手动执行：

```powershell
.\scripts\start-platform.ps1 -Build
```

该命令启动本机 Nginx 前端、API、业务 Worker 和 SSH 隧道，不启动文档入库或本机数据库。访问 `http://127.0.0.1:5190`，前端以同源相对路径访问 API，Nginx 转发 SSE 时关闭缓冲。无需额外运行 npm/uvicorn 终端；Docker 重启后不会自动启动。以上容器入口与下方 Vite 源码启动方式二选一，避免端口冲突。

```powershell
npm run build
```

该命令执行 TypeScript/Vue 编译检查和 Vite 构建，不运行测试。

## 当前范围

- 工作台与同一会话的知识、数据、协作响应演示。
- 文件登记与明确加入知识库的分离；文档修订、标题结构与未就绪状态。
- 数据表、SQL 折叠、引用抽屉、正文复制和演示 Markdown 下载。
- 客服选订单、收货信息填写、确认、临时查询澄清与原任务恢复。
- 任务记录、步骤、取消请求、只读失败重试和业务结果核对提示。
- 桌面、平板和窄屏布局，以及减少动画的系统偏好。

问数、知识问答、只读客服及知识登记通过 `src/services/api.ts` 的 HTTP/SSE 客户端连接统一后端；演示记录仍由 `src/platform.ts` 管理，并有来源标识。上传登记、业务写入等未开放动作不能视为真实办理成功。

本机 Docker 构建固定使用相对 API 地址；浏览器只访问本机 Nginx，不依赖 `ask.takagihub.online` 或 `ask-api.takagihub.online`。源码开发时保留空的 `VITE_API_BASE_URL` 以使用 Vite 代理，不要填写受备案影响的公网源站。

## 设计来源

- Stitch：<https://stitch.withgoogle.com/projects/820785472956709728>
- Figma：<https://www.figma.com/design/VRTfoMKCm4PTXssKDIlNlh/?node-id=6-56>
- 映射与当前阶段：`../design/implementation-status.json`

图标使用 Lucide 的 SVG 原件，许可随资源保存。未引入设计服务 SDK、MCP 客户端、服务凭据或部署凭据。

## A03 问数结果展示

基于 A02 的已校验 dataset，默认保留明细表与 SQL；有效标量使用原始字符串指标卡，有效 chart 定义才提供单系列柱状图切换。ECharts 6.1.0 按需加载独立分包，不在初始页面载入绘图库。缺失值不补零，单位未知/近似、SQL LIMIT 与仓储截断分别提示；CSV 只导出已返回数据，并按安全文本处理单元格。没有自动经营结论。

设计链路、依赖与未验收边界见 [A03 卡片说明](../deploy/a03-bi-cards.md)。本阶段仅通过类型/构建静态检查，没有启动服务或浏览器验收。

## S01 统一服务上下文

绑定真实服务问题后，工作台顶栏可主动打开只读上下文。与引用共用一个停靠/覆层抽屉，保留证据来源和键盘关闭行为。仅展示当前任务、会话及问题版本匹配的快照；新查询、断连、版本变化或旧结果无字段时隐藏旧正文。“重新读取状态”不会重新提交任务。来源、契约与未验收项见 [S01 上下文说明](../deploy/s01-service-context.md)。

## S02 服务问题收口

状态卡区分问题状态与查询运行状态；确认解决、结束跟进和归档均先本地核对，再等待服务端回执与当前记录。仅 resolved/closed 锁定旧会话提交，completed 仍可继续只读追问。关闭原因来自服务端，缺失时不推断已解决；恢复仅启用与当前待输入指针一致的澄清。设计与运行未验收项见 [S02 生命周期说明](../deploy/s02-case-lifecycle.md)。

## P01 页面按需加载

五个页面通过 `AsyncPage` 动态加载，共用局部骨架与失败重载入口，保留原 Hash 与页面契约；重载页面模块不会重新提交任务，成功挂载仍执行原页面的只读初始化/恢复。图表引擎保持独立按需加载，不引入 PDF.js 或其他新依赖。构建包体和未验收边界见 [P01 说明](../deploy/p01-page-loading.md)。

## V01 工作台局部收口

沿用既有三栏/覆层布局，修正真实与演示来源标识、输入法 Enter 防误发、空/历史步骤说明、长文本与窄屏导航焦点/背景交互。没有新增专注模式、命令面板或虚构执行指标。设计基准与静态/运行边界见 [V01 差距记录](../deploy/v01-workbench-polish.md)；当前版本尚未进行浏览器或真实输入法验收。

## P02 读取与缓存复核

保留统一服务版本读取/SSE 收尾、知识页 10/60/30 秒轮询及只读恢复。共用业务 fetch 明确 no-store；本机 HTML/API 不存储，哈希资源和品牌图只私有缓存成功响应，原件保持 no-transform。没有改变 Access、模型/Worker 预算或自动部署。静态证据、实际配置与运行未验收边界见 [P02 性能记录](../deploy/loading-performance.md)。

## AI 回复中的原手册图示

D3管理入口 `#/admin/proposals` 复用工作台，按角色和独立开关显示本人商品标签提案。真实Diff、人工确认、到期/版本冲突及原确认键恢复均等待服务端回执；不提供任意AI写数。sessionStorage不保存标签或认证。源码与静态边界见 [D3提案说明](../docs/redesign-v2/14-dual-workbench-d3-proposals.md)，尚未进行本轮浏览器或真实事务验收。

新会话和历史回放使用已鉴权的同源 `/media/` 地址。回答正文不等待缩略图下载；查图超时只降级媒体块。商品卡片保留当时的名称、规格、版本，只刷新默认封面；图示归档后可定位原手册，不自动换成其他证据。下方签名及续签说明仅适用于旧客户端协议。

S4 已接入知识库首页的管理员上传面板和文档详情中的治理操作；普通用户只能查看已发布资料的关系与图示元信息。当前图示经任务绑定的同源接口读取，续签须携带 `run_id`。实际发布顺序、独立回滚开关及浏览器联调命令见[入库契约的 S4 章节](../backend/src/zhanggui/knowledge/ingestion/CONTRACT.md#s4-管理入口与发布准备)。下方 79 项验收记录属于早期前端组件快照。

共享 `ResultBlocks.vue` 支持 `figure_gallery`，使用该渲染器的 Copilot、会话及客服结果自动复用。字段使用 camelCase：

```json
{
  "type": "figure_gallery",
  "figures": [{
    "figureId": "figure-id",
    "documentId": "document-id",
    "page": 4,
    "caption": "接口接线图",
    "documentName": "设备手册.pdf",
    "url": "https://minio.example.invalid/bucket/figure.webp?temporary-signature=example",
    "expiresAt": "2026-12-09T16:00:00Z"
  }]
}
```

上例仅是历史格式。当前后端使用 `documentTitle`、`revisionId` 和 `/media/kb/figures/{figureId}?v={sha8}&run_id={runId}`。读取含图的会话时按当前发布版本重新生成链接，不从历史消息沿用旧签名。`ready` 图片有地址；`loading` 和 `fallback` 可以没有地址，不发空图片请求。启用渐进交付时独立知识和商品咨询可在回答完成前收到图集；涉及订单授权的统一服务在最终业务复核后交付。

仅旧签名图片最多自动续签一次：`POST /api/v1/knowledge/figures/{figureId}/presign?run_id={runId}`，公网 API 使用 `/backend` 前缀。新 `/media/` 路径不加该前缀，不续签，也不触发 AI 任务。读取失败保留手册定位；没有有效链接时不提供无效的原图操作。

定位手册使用 `#/knowledge/documents/{documentId}?page={page}`，文档详情保留物理页码提示；当前文档页不是 PDF 阅读器，因此不宣称已经定位到原 PDF 页面。来源文件名缺失时明确标注未提供，不从 MinIO 对象路径推测。

早期 79 项检查覆盖的是隔离的前端布局与交互，不是生产 MinIO 验收。当前源码已包含图集输出、续签/内容端点和公网 Worker/源站共用的精确路由白名单。真实链路的通过标准是：从本人任务的图集读取已发布页图，公网返回正确图片字节与 ETag，刷新历史仍可读取；仅页面 200、签发链接或桶可连接都不足以判定通过。

2026-12-09 已完成本机 API/Nginx、服务器 MySQL/MinIO 与浏览器的真实合成图联调，覆盖 10 项 HTTP 检查、Lightbox 和刷新历史。桶保持私有，临时验收入口及合成记录已清理；没有发布 Cloudflare/Vercel，因此不代表公网同版本已验收。详见[真实媒体联调记录](../deploy/knowledge-media-live-20261209.md)。
