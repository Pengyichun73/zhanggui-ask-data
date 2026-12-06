# 渐进演进：源码能力与接口基线

盘点日期：2026-12-06。依据本机工作区源码与现有项目记录；本轮没有启动服务、测试或真实调用。

“已接入”仅指代码链路存在。历史通过的运行验收不自动适用于当前源码；文档不能用“运行正常”替代本次未进行的检查。

## 能力分类

| 分类 | 能力 | 源码证据与限制 |
| --- | --- | --- |
| 已接入，当前运行未验证 | 知识问答 | `knowledge/capability.py`、`scope.py`、`repository.py`；检索、重排、发布版本过滤及 citation |
| 已接入，当前运行未验证 | 智能问数 | `analytics/graph.py`、`nodes.py`、`sql_guard.py`；Schema 召回、生成、校验、纠错和只读执行 |
| 已接入，当前运行未验证 | 只读客服 Flow | `service/flows/`、`flow_executor.py`；校验、LangGraph 中断、交互版本与持久化恢复 |
| 已接入，当前运行未验证 | 统一服务 | `unified/` 与 `capabilities/bootstrap.py`；复用订单、物流、资格、产品手册与 ServiceCase |
| 已接入，历史有单份证据 | 文档入库与辅助 OCR | `knowledge/ingestion/`；当前主分支有低分过滤、原文保留和单文档发布记录，不等于全库质量验收 |
| 已接入，仍有边缘待治理 | SSE 与快照恢复 | `services/api.ts` 支持 run_id、sequence、Last-Event-ID 和 AbortSignal；客户端各自处理状态，尚无统一 reducer |
| 已有三轮视觉基线 | 停靠/覆层引用抽屉、响应式、焦点与滚动 | `App.vue`、`ChatView.vue`、Token 和 Round 2/3 记录；本轮不重做浏览器验收 |
| 代码完成，运行未验证 | 多会话刷新恢复（E03 增量） | `session-references.ts` 保存标识引用；`platform.ts` 与三类客户端按本地会话隔离并从 GET/SSE 恢复，详见路线图。当前仅通过类型/构建静态检查，不能认为运行时隔离已验收 |
| 部分接入 | SKU—型号—手册关联 | 统一服务已有映射和范围检索；演示映射不是历史订单真实型号的核验结果 |
| 演示或仅登记 | 附件、artifact 下载、部分历史任务 | `Composer.vue` 明确“登记附件不等于上传”；artifact 为本地内容下载且显示演示标识 |
| 尚未实现 | 行内引用、通用 Markdown、PDF 预览 | 当前 text 为 Vue 文字插值，citation 是独立卡片；无原件读取路由 |
| 尚未实现 | chart、metric、diff Block | `types.ts` 当前仅 6 种 Block；问数没有通用图表/KPI 契约 |
| 不开放 | 交易库订单/售后写入 | 继续 ACTION_NOT_IMPLEMENTED；平台服务问题确认/关闭不是交易操作 |
| 尚未运行验证 | 最新读取性能优化 | 复用首次 ServiceCase 返回值、SSE 收尾、轮询、统计聚合与缓存改动仍在工作区 |

## 当前消息契约

源文件：`frontend/src/types.ts`。

- 工作模式：`auto`、`knowledge`、`analytics`、`service`。
- 任务状态：`queued/running/waiting_input/completed/failed/cancelling/cancelled/interrupted`。
- `text`：`text`。
- `table`：`columns[{key,label}]`、`rows`、`truncated`、可选 `rowCount`；当前行值类型为字符串，后续数字图表必须明确后端类型与精度。
- `sql`：`sql`。
- `citation`：`id/title/section/text/documentId`，可选 `revisionId/pageStart/pageEnd`。
- `artifact`：`name/content`；没有真实文件产物 ID、鉴权下载 URL 或通用下载 API。
- `options`：`prompt/options[{id,label}]/target`；target 为 service action/version 或 input interaction/version。
- `Step` 只有 title/status；不存在可直接展示的每步耗时与 token 字段。
- `Run.source` 可为 demo/backend，也可缺失，不能把缺失推断为真实任务。

## 当前 API 与状态归属

| 对象/能力 | 现有入口 | 权威来源 |
| --- | --- | --- |
| 能力 | `GET /api/v1/capabilities` | 能力注册，不代表外部依赖健康 |
| 会话 | `GET/POST /api/v1/sessions`、`GET /sessions/{id}`、`GET /sessions/{id}/messages` | MySQL + owner 过滤 |
| 任务 | `POST /sessions/{id}/runs`、`GET /runs`、`GET /runs/{id}`、`POST /runs/{id}/cancel` | MySQL 持久队列、租约和任务快照 |
| 实时事件 | `GET /runs/{id}/events` | `id/event/data`；data 为 run_id/sequence/type/step_id/payload，Last-Event-ID 用于续读 |
| 多轮输入 | `POST /sessions/{id}/actions`、`POST /sessions/{id}/inputs`、`POST /sessions/{id}/inputs/{interaction_id}/abandon` | interaction/action 版本检查；waiting_input 是可恢复状态 |
| 服务问题 | `POST /service-cases`、`GET /service-cases/{id}`、`POST /service-cases/{id}/confirm-resolution`、`POST /service-cases/{id}/close` | ServiceCase + 版本/幂等；执行完成不代表问题已解决 |
| 文档 | `GET /knowledge/documents`、`GET /knowledge/documents/{id}`、`GET /knowledge/ingestion` | 发布指针、版本、来源与 Worker 心跳 |
| 问数元数据 | `/analytics/tables`、`/analytics/tables/{id}/columns`、`/analytics/metrics`、`/analytics/schema-context` | 已导入 meta/业务定义，不是自动生成的业务事实 |
| SQL 诊断/预览 | `POST /analytics/sql/explain`、`POST /analytics/sql/preview` | 只读守卫 + 数据库最小权限 |

除首行会话/能力示例外，表内简写路径均位于 `/api/v1`。公网 Worker 有独立路径白名单，内部路由存在不代表公网自动开放。

`unified/contracts.py` 还定义 `CapabilityResult`：schema_version/capability_id/step_id/status/data/facts/evidence/interaction/warnings/error。该内部结果不是可以直接放到 UI 的完整业务实体；新面板需显式确认字段与授权范围。

## 对原计划的修正

1. 不从 0 重做 Token、三栏、抽屉、智能滚动和管理页，先处理已有实现的差距。
2. 先拆已有 6 类 Block，再治理事件与恢复；chart/metric/diff 不提前加入空组件。
3. pypdf 与辅助 OCR 是两种文字来源的合并，不包含图片语义、表格结构或 PDF 坐标级高亮。
4. 原件只在本机，受控预览是新增能力，必须设计身份、路径和流式读取边界；不能简单公开源目录。
5. 不将问数数仓与客服交易库当作同一套订单事实；指标分别确认数据域和口径。
6. 不新增完整 CRM/ERP、多租户管理中心或分布式基础设施；已有身份控制持续保留。
7. 费用、工期和并发建议不是实测结论，不按原文整体估计倒推当前完成率。

## 工作区保护

开始每项任务前执行只读 Git 状态检查。当前已有性能相关修改，以及独立的 `scripts/public-access/configure.mjs` 改动；设计草稿和 README 也可能尚未提交。不得执行全量暂存、回退、清理或替换这些文件。

规划文件放在 `deploy/`，因为根 `.gitignore` 忽略 `docs/`；没有为规划而修改忽略规则，也没有提交或推送。执行入口见 [progressive-roadmap.md](progressive-roadmap.md)。
