# 当前架构与可复用资产

基线与证据边界见 [00](00-project-scope.md)。以下是本地代码静态事实，不是在线运行验收结果。

## 1. 技术与工程事实

- `frontend/package-lock.json` 记录 Vue **3.5.46**、TypeScript **5.9.3**、Vite **7.3.8**、ECharts **6.1.0**。`package.json` 中部分是版本范围，不能把范围下限当作安装版本。
- `backend/pyproject.toml` 要求 Python `>=3.12.8,<3.13`，LangChain `>=1.5.2,<2`、LangGraph `>=1.2.24,<2`；这是依赖声明，不是本轮安装版本证明。本轮未发现被 Git 跟踪的 `backend/uv.lock`，不据此开展依赖升级。
- API 入口为 `backend/src/zhanggui/main.py` → `api/app.py:create_app`；API 与 Worker 复用 `capabilities/bootstrap.py`。
- 业务能力注册为 `orchestration.auto`、`knowledge.query`、`analytics.query`、`customer_service.turn`。现有注册表只接受其声明的能力，不能仅增加一个 `catalog/capability.py` 就声称新能力已注册。
- 业务排队、事件、会话、消息和取消信息在平台数据库中持久化。`RunWorker` 使用异步循环；配置默认并发为 3，并发大于 1 时第 0 路领取问数，其余路领取非问数任务。不是旧的单 Worker 串行版本。

## 2. 当前调用链

```mermaid
flowchart LR
    Browser[Vue 页面与 Platform 状态] --> Client[PlatformApi 与模式客户端]
    Client --> Gate[现有公网 Access 与受限代理]
    Gate --> API[FastAPI 会话和 Run API]
    API --> Store[(MySQL 平台任务和事件)]
    Worker[RunWorker 与能力注册表] --> Store
    Worker --> Knowledge[知识查询]
    Worker --> Analytics[问数]
    Worker --> Service[客服 Flow 与统一订单服务]
    Knowledge --> Search[(Milvus 和 ES)]
    Analytics --> DW[(meta 与 dw)]
    Service --> ECS[(客服交易库)]
    Store --> SSE[SSE 与快照]
    SSE --> Reduce[事件归约与取消冻结]
    Reduce --> Blocks[独立结果块与引用预览]
```

这是源码支持的关系示意，不表示本轮访问了任一远程组件。部署分离见 `docker-compose.local.yml`、`docker-compose.public.yml`、`docker-compose.server.yml`；本机负责应用及按需离线处理，服务器承担数据服务。原件不应因 V2 目录建设自动上传服务器。

## 3. 前端路由和状态

`frontend/src/App.vue` 使用 URL Hash 和手工路由判断，没有 Vue Router 依赖。一级导航为 `/workspace`、`/knowledge`、`/analytics`、`/service`、`/tasks`；另有 `/knowledge/documents/:documentId`、`/tasks/:runId` 和 `/sessions/:localId`。

- `/sessions/:localId` 是前端本地标识，不等于后端会话 UUID；`session-references.ts` 保存两者及模式、Run、Case 的对应引用，存储键为 `zhanggui.session-references.v1`。
- `platform.ts` 管理当前会话、Run、服务问题、交互和恢复；包含演示记录，不能把本地列表包装成全量服务端审计台。
- `App.vue` 当前左导航、顶栏、主区域和共享右栏已具备焦点归还、覆层和 Esc 处理。右栏共用来源预览与服务上下文；并非一个空闲的商品 Copilot 容器。
- 当前引用在 `>1280px` 停靠，其余覆层；移动导航阈值为 760px。不能直接全局替换这些规则来实现 V2。

## 4. 接口资产

下列路径均以 `/api/v1` 为前缀；公网客户端使用 `/backend/api/v1`，由现有入口转换。表中“现有”只表示路由实现存在。

| 组 | 现有接口 |
|---|---|
| 能力 | `GET /capabilities` |
| 会话 | `GET/POST /sessions`，`GET /sessions/{id}`，`GET /sessions/{id}/messages` |
| 任务 | `POST /sessions/{id}/runs`，`GET /runs`，`GET /runs/{id}`，`POST /runs/{id}/cancel`，`GET /runs/{id}/events` |
| 交互 | `POST /sessions/{id}/actions`、`/inputs`、`/inputs/{interaction_id}/abandon` |
| 服务问题 | `POST /service-cases`，`GET /service-cases/{id}`，`POST /service-cases/{id}/confirm-resolution`、`/close` |
| 知识 | `GET /knowledge/documents`、`/documents/{id}`、`/ingestion`，`GET/HEAD /documents/{id}/original` |
| 问数 | `GET /analytics/tables`、`/tables/{id}/columns`、`/metrics`、`/schema-context`，`POST /analytics/sql/explain`、`/preview` |

`scripts/public-access/routes.mjs` 是公网白名单，未放行商品接口，也未放行内部的 schema-context 和手写 SQL 诊断接口。后端有路由不等于公网可以访问。`api/schemas.py` 请求模型使用 `extra="forbid"`，当前 CreateRunRequest 不接受商品上下文字段。

## 5. 事件、呈现和取消

现有 `Block` 包含 `text/table/sql/citation/artifact/options/metric/chart/unsupported`；交付元信息为 `id/order/deliveryVersion/deliveryState`。尚无 `product_cards` 或 `ui_action`。

- 后端 `orchestration/delivery.py` 交付 `content.delta`、`content.completed`、`block.upsert`、失效与重置等事件；版本、执行轮次和结果归并机制必须保留。
- API SSE 在建立响应前核对 owner 和 Run，使用 `id/event/data`；前端 `run-events.ts` 解码、去重、重放游标及快照恢复继续复用。
- `result-contract.ts` 对未知类型返回 `unsupported`，不会自动展示新增块的 fallbackText。M3 必须先落地明确降级，不能只扩展 TS 联合类型。
- `text-reveal.ts` 只平滑已经收到的流式正文；隐藏页面、减少动效、取消、失效和卸载有独立处理。已有时序验证脚本仍有上轮固定节奏假设，需另行授权更新，不声称本轮测试通过。
- Run 的 `completed` 不等于服务问题解决。ServiceCase 的 `answered/needs_review/resolved/closed` 等状态须保持原语义，不能用商品推荐结束触发 `resolved`。

## 6. 已有商品相关实体并不是商品目录

`unified/models.py` 已有：

| 实体／表 | 现有职责与字段边界 |
|---|---|
| ProductModel／`service_product_models` | `id/model_code/display_name`，用于服务型号识别 |
| SkuModelMapping／`service_sku_models` | `source_system + sku_id` → `product_id`，含 `basis/confirmed` |
| KnowledgeApplicability／`service_knowledge_applicability` | 产品、文档、修订关联及依据、确认状态 |
| CustomerGrant／`service_customer_grants` | owner 对客户数据的授权 |
| ServiceCase／`service_cases` | 会话内服务问题、版本和上下文，不是选型清单 |

缺少独立类目、结构化规格、货架分页、商品版本、图片来源及选型清单。不得往现有 ProductModel 静默添加这些字段。

`UnifiedServiceExecutor.resolve` 先读取 ServiceCase 并解析客户／订单范围，再处理知识等目标，因此**现有 auto 执行器不能直接承担不带订单的商品咨询**。这需要明确分流，而不是编造默认订单。

## 7. 原件与权限

`knowledge/originals.py:authorize_original` 要求功能开关和身份许可、本人已完成的知识／统一服务 Run、实际引用、当前发布修订，并对统一服务检查关联范围。原件响应限制嵌入，不能把该接口当作无需 Run 的商品资料 iframe。

## 8. 复用与增量矩阵

| 资产 | 策略 |
|---|---|
| App、Hash 导航、会话恢复 | 隔离新布局，保留旧路径和引用格式 |
| PlatformApi、模式客户端、SSE reducer | 复用，不再建另一条聊天协议 |
| RunSteps、TextBlock、SqlBlock、AnalyticsResult、CitationBlock | 增加窄栏展示配置，默认行为保持兼容 |
| platform.ts | 暂不整体拆除；新目录／上下文／布局状态放独立模块 |
| storage、delivery、worker、checkpoint | 复用持久化和安全边界，不为商品建立新 MQ |
| 既有 service 型号映射 | 通过显式桥接复用，不推断真实订单关系 |
| catalog API、规格、商品块、UI 动作 | 当前缺失，按 M2／M3 新增 |

本轮参考的既有记录包括 `deploy/progressive-roadmap.md`、`deploy/demo-manual-import-20261205.md`、`deploy/k02-evidence-scope.md`、`design/implementation-status.json`、`design/chat-response-polish/review.json` 及 Round 2/K01/K03 manifests。记录中的历史成功不构成本轮运行证明。
