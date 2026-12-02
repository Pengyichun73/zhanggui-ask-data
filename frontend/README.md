# 掌柜智元前端原型

Vue 3 + TypeScript + Vite，页面来自本项目 Stitch 布局与 Figma 可编辑设计。原有四组 Python/Vue 项目保持独立且未被改写。

## 启动

在本目录执行：

```powershell
npm install --prefer-offline --no-audit --no-fund
npm run dev
```

默认本地地址为 `http://127.0.0.1:5190`。使用 URL hash 保留八类页面入口，避免原型依赖额外路由服务。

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

`src/platform.ts` 是本地原型状态。没有连接模型、数据库、订单服务、OCR 或向量库。上传仅登记文件名和大小，文档处理仅模拟状态，业务确认不修改真实数据。记录随页面刷新重置，避免将临时原型状态误认为后端归档。

`src/services/api.ts` 按合并设计提供后续接入的 HTTP/SSE 适配器，当前界面没有启用它。后端的 `/api/v1` 仍是拟议契约；不将旧项目各自的接口冒充已合并接口。

## 设计来源

- Stitch：<https://stitch.withgoogle.com/projects/820785472956709728>
- Figma：<https://www.figma.com/design/VRTfoMKCm4PTXssKDIlNlh/?node-id=6-56>
- 映射与当前阶段：`../design/implementation-status.json`

图标使用 Lucide 的 SVG 原件，许可随资源保存。未引入设计服务 SDK、MCP 客户端、服务凭据或部署凭据。
