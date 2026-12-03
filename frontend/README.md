# 掌柜智元前端原型

Vue 3 + TypeScript + Vite，页面来自本项目 Stitch 布局与 Figma 可编辑设计。原有四组 Python/Vue 项目保持独立且未被改写。

## 启动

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
