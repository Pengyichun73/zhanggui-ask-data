# 掌柜智元

掌柜智元是一个面向企业知识、业务数据和服务流程的 AI 服务运营工作台。项目将原本独立的知识库、智能问数、多轮客服和多智能体能力整合到统一的 Python 后端与 Vue 前端中，提供统一会话、任务、事件流和结果块协议。

项目定位不是单纯的聊天机器人，而是把以下三类信息放在同一条服务链路中：

- **企业知识**：检索产品手册、设备资料和业务文档，返回带来源和页码的回答。
- **业务数据**：通过自然语言查询销售、订单、地区和指标数据，展示 SQL 与结构化结果。
- **服务流程**：查询订单、物流和售后资格，并通过确定性的 Flow 管理多轮补充信息。

当前项目适合个人项目、内部演示和受控小范围使用。生产环境仍需要补齐正式身份认证、权限模型、数据库最小权限和更完整的业务验收。

**个人测试项目说明**：当前订单、客户、SKU—型号关系和经营数据均用于功能演示，不是真实商业经营或实物订单核验。演示映射标签会保留，不会因链路跑通而改成真实业务证明。受邀用户可查询其授权演示客户，并在本人回答底部核对来源、在线查看当前已发布 PDF 原件；原件仍只保留本机，公网访问继续经过 Access。

## 项目结构

```text
掌柜智元/
├─ backend/                         # 新统一 Python 后端
│  ├─ src/zhanggui/                 # FastAPI、LangGraph、Worker 和业务能力
│  ├─ resources/                    # 客服 Flow、领域定义和业务配置
│  ├─ migrations/                   # 平台、问数和客服库迁移脚本
│  └─ tests/                        # 后端单元与集成测试
├─ frontend/                        # Vue 3 + TypeScript + Vite 前端
├─ deploy/                          # Docker、SSH、OCR、部署和验收文档
├─ scripts/                         # 本地启动、批次预检和 OCR 设备选择脚本
├─ docs/                            # 架构、设计和服务流程文档
├─ knowledge-source/                # 本机知识源目录，不提交 PDF 原件
├─ docker-compose.local.yml         # 本机前端、API、Worker、隧道和入库服务
├─ docker-compose.server.yml        # 服务器数据服务入口
├─ .env.example                     # 无密钥配置模板
├─ 掌柜问数/                         # 原问数项目，历史源码保留
├─ 掌柜智库/                         # 原知识库项目，历史源码保留
├─ 智能客服/                         # 原客服项目，历史源码保留
└─ 多智能体项目_DeepAgents(深度搜索)/ # 原 DeepAgents 项目，历史源码保留
```

四个旧项目用于保留历史实现、数据和迁移参考。新功能应优先在 `backend/` 和 `frontend/` 中实现，不能把旧项目重新作为四个独立服务启动来代替统一后端。

## 核心能力

### 知识问答

知识问答使用已发布的知识切片进行检索，不在聊天请求中解析 PDF。当前链路包括：

```text
问题
  → BGE-M3 向量召回
  → 已发布版本过滤
  → 相关性筛选与重排
  → 上下文预算裁剪
  → 大模型回答
  → 文本块与引用块
```

回答中的引用包含文档、章节和页码信息。没有足够资料时，系统应明确说明资料未覆盖，不能根据设备型号或订单信息自行推测。

### 智能问数

问数使用 LangGraph 编排 Text2SQL 流程：

```text
自然语言问题
  → 关键词和业务意图提取
  → Milvus 召回表、指标和字段
  → Elasticsearch 召回字段取值
  → Schema 分级剪枝
  → LLM 生成 SQL
  → 静态只读校验
  → 执行验证与反思纠错
  → SQL 块和表格块
```

问数使用独立的 Qwen 向量空间，不能与知识库的 BGE-M3 向量混用。`EXPLAIN` 只用于诊断，不能作为写保护；生产环境必须为 `zg_dw` 使用 SELECT-only 账号。

### 客服办理

客服 Flow 已迁入统一后端，并通过 Pydantic schema 校验后编译为 LangGraph。当前可用范围为只读服务：

- 订单选择与订单详情查询
- 物流信息查询
- 售后资格检查
- 多轮槽位收集、任务挂起和恢复

取消订单、修改收货信息、提交售后等写入动作保留业务入口定义，但执行时返回 `ACTION_NOT_IMPLEMENTED`，不会修改交易库。

### 统一服务

统一服务负责根据当前会话和业务对象组织知识、订单、物流和资格判断。它遵循“AI 负责理解和路由，确定性 Flow 负责业务步骤”的边界，避免知识问答和客服办理同时生成互相冲突的最终答案。

### 文档入库与 OCR

文档入库是独立的离线 Worker，不在 API 请求中执行。处理过程为：

```text
本机 PDF（只读）
  → 离线预检、SHA-256 和批准清单
  → pypdf 提取文本
  → 对低文字图片页按需调用本机 OCR
  → OCR 低分行丢弃，高分行去重后作为辅助文字追加
  → 标题和段落切片
  → Embedding
  → Milvus 写入并 Strong 读回
  → MySQL 发布指针更新
```

OCR 的设计原则是“文本层优先，OCR 辅助”：

- OCR 不是强制前置条件；已有 PDF 文本层可以继续入库。
- `score >= KNOWLEDGE_OCR_MIN_SCORE` 的行才允许进入辅助文字。
- 低分、空识别、超时或 OCR 服务异常不会覆盖原文。
- 原文和 OCR 文字经过 Unicode 归一化后去重，辅助文字带有来源标识。
- 整份文档没有任何可用文字时，才标记为 `needs_ocr` 并暂停发布。
- 原始 PDF 和解析缓存保留在本机，服务器只接收知识元数据、切片和向量。

OCR 使用 GPU 镜像优先，CPU 镜像兜底。模型缓存只读挂载到容器，避免把模型权重复制进业务代码或上传服务器。详细说明见 [deploy/knowledge-ocr.md](deploy/knowledge-ocr.md)。

## 技术栈

| 层级 | 技术 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite、原生 CSS、SSE |
| API | Python 3.12、FastAPI、Pydantic Settings、SQLAlchemy Async |
| Agent 编排 | LangChain、LangGraph、DeepAgents |
| 知识检索 | BGE-M3、SiliconFlow Embedding/Rerank、Milvus |
| 问数检索 | Qwen Embedding/Rerank、Milvus、Elasticsearch |
| 数据库 | MySQL 8，按平台、语义、数仓和交易域隔离 |
| 文档解析 | pypdf、PaddleX OCR；不依赖 Pandoc |
| 本地部署 | Docker Compose、SSH 正向隧道、Nginx |
| 任务通信 | MySQL 持久化任务、事件表和 SSE |

当前统一后端不启用 GraphRAG。Qdrant、MongoDB、Neo4j 保留在旧项目或历史适配范围，不作为新统一后端的必需运行依赖。

## 渐进式实施与性能边界

V01、E01–E04、K01–K03、A01–A03、S01–S02、P01–P02 已完成对应代码与静态检查，当前均为“代码完成，待运行验证”，不能据此宣称整个平台已经通过真实联调；K03 原件入口仍按配置默认关闭。任务范围、阶段证据和待验收项见 [渐进式路线图](deploy/progressive-roadmap.md)。

前端按页面及图表使用情况加载代码；HTML、API、会话和 SSE 不存储业务缓存，哈希代码资源与品牌图片只允许浏览器私有缓存。Access、只读数据权限和源站边界不因缓存优化而取消。当前缓存修正仍是仓库代码，需显式发布或更新对应服务后才可能生效。

Worker、模型调用、查询行数和知识上下文预算继续以根 `.env` 和明确的 Compose 配置为准，本轮未调参。源码默认值、缓存策略和预算限制见 [加载与性能复核](deploy/loading-performance.md)；构建包体不等于首屏速度，Token 上报阈值不等于硬费用上限，返回行数不等于数据库扫描量。

Git 提交/推送、Vercel 前端发布、Cloudflare 网关策略发布与本机 Docker 镜像更新互不替代。推送代码不会自动更新本机 API/Worker/OCR/Nginx，也不会自动迁移数据库、重建索引或导入 PDF。本次阶段实施没有执行这些操作。

## 快速启动

### 1. 准备配置

复制配置模板：

```powershell
Copy-Item .env.example .env
```

然后填写本机使用的数据库连接串、SSH 隧道信息、模型网关和 API Key。真实 `.env`、SSH 私钥、数据库密码和模型 Key 不得提交到 Git。

本机分离模式使用服务器提供的 MySQL、Milvus、Elasticsearch、MinIO 等数据服务；本机负责前端、API、业务 Worker 和 SSH 隧道。服务器数据端口默认只绑定服务器回环地址。

### 2. 启动服务器数据服务

在服务器项目目录执行：

```bash
docker compose --env-file .env -f docker-compose.server.yml up -d mysql etcd minio milvus elasticsearch
docker compose --env-file .env -f docker-compose.server.yml ps
```

服务器首次部署前，需要准备 Elasticsearch IK 镜像、MySQL schema、已有业务数据和 Milvus 数据。不要在已有数据卷上盲目执行包含 `DROP` 或批量 `INSERT` 的原始 SQL。

### 3. 启动本机前后端

在 Windows PowerShell 中执行：

```powershell
.\scripts\start-platform.ps1 -Build
```

默认启动：

- `frontend`：Nginx 静态前端，宿主端口默认 `5190`
- `api`：FastAPI，宿主端口默认 `8000`
- `worker`：任务执行进程
- `tunnel`：SSH 正向数据隧道

浏览器访问：

```text
http://127.0.0.1:5190
```

前端通过 Nginx 使用同源 `/api` 和 `/healthz`，不需要单独运行 Vite、Uvicorn 或 Worker 终端。所有本机项目容器使用 `restart: "no"`，Docker 重启后需要手动启动。

停止本机项目：

```powershell
docker compose --env-file .env -f docker-compose.local.yml --profile ingest --profile ops stop
```

不要使用 `docker compose down -v`，否则可能删除本机产物卷。

### 源码开发启动

如果不使用 Docker，可分别启动后端和前端：

```powershell
uv sync --project backend
uv run --project backend -- uvicorn zhanggui.main:app --app-dir backend/src --host 127.0.0.1 --port 8000
```

另开终端启动 Worker：

```powershell
uv run --project backend -- python -m zhanggui.worker
```

前端：

```powershell
cd frontend
npm install --prefer-offline --no-audit --no-fund
npm run dev
```

源码开发和 Docker 前端二选一，避免端口与 Worker 重复运行。

## 文档批量入库

原始 PDF 默认只留在本机。正式入库前必须先生成批准清单：

```powershell
.\scripts\prepare-knowledge-batch.ps1 -Limit 1
```

预检阶段不会调用 OCR、Embedding 或大模型，只检查文件稳定性、哈希、页数和解析条件。确认清单内容后，才设置 `KNOWLEDGE_INGEST_ENABLED=true` 并启动：

```powershell
.\scripts\start-platform.ps1 -Ingest -Build
```

批次处理失败会写入本机暂停标记，停止继续消费，避免错误一路扩散。处理结束后主动停止：

```powershell
docker compose --env-file .env -f docker-compose.local.yml --profile ingest stop knowledge-ingest
```

扩大批次前应核对：

1. 文档状态为 `published`。
2. `embedded_chunks` 和 `indexed_chunks` 与切片数量一致。
3. Milvus Strong 查询可以读回完整切片 ID。
4. 知识问答引用指向正确的文档和页码。
5. OCR 低分文字没有进入切片或回答上下文。

详细批次规则见 [deploy/knowledge-batches.md](deploy/knowledge-batches.md)。

## API 概览

### 平台与会话

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/healthz` | 服务健康检查 |
| GET | `/api/v1/capabilities` | 查看能力注册状态 |
| POST | `/api/v1/sessions` | 创建会话 |
| GET | `/api/v1/sessions/{session_id}` | 查询会话 |
| POST | `/api/v1/sessions/{session_id}/runs` | 提交知识、问数或统一服务任务 |
| GET | `/api/v1/runs/{run_id}` | 查询任务快照 |
| GET | `/api/v1/runs/{run_id}/events` | SSE 订阅任务事件 |
| POST | `/api/v1/runs/{run_id}/cancel` | 请求取消任务 |

任务事件采用 `id/event/data` 格式，终止事件通常为 `run.completed`、`run.failed` 或 `run.cancelled`。断线时前端应以任务快照补齐状态，不能只依赖最后一个 SSE 事件。

### 知识库

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/v1/knowledge/documents` | 查询文档登记和发布状态 |
| GET | `/api/v1/knowledge/documents/{document_id}` | 查询文档详情、版本和来源 |
| GET | `/api/v1/knowledge/ingestion` | 查询入库 Worker 心跳和状态 |

文档“已登记”不等于“已发布”，只有发布版本才参与知识问答。

### 智能问数

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/v1/analytics/tables` | 查询表级元数据 |
| GET | `/api/v1/analytics/tables/{table_id}/columns` | 查询字段元数据 |
| GET | `/api/v1/analytics/metrics` | 查询业务指标 |
| GET | `/api/v1/analytics/schema-context` | 查看分级 Schema 上下文 |
| POST | `/api/v1/analytics/sql/explain` | 只做 SQL 诊断 |
| POST | `/api/v1/analytics/sql/preview` | 只读预览结果 |

问数异步任务的最终结果块固定为 SQL 块和表格块。实际生产使用必须配合 `zg_dw` SELECT-only 账号，应用层 `sql_guard` 不能代替数据库权限。

## 数据与安全边界

统一数据域规划如下：

| 数据域 | 主要职责 |
| --- | --- |
| `zg_platform` | 会话、任务、消息、事件、知识登记和发布状态 |
| `zg_meta` | 表、字段、指标和业务语义 |
| `zg_dw` | 只读分析数仓 |
| `zg_business` / `ecs` | 订单、物流和售后等交易数据 |
| Milvus | 问数 Schema、知识切片和向量索引 |
| Elasticsearch | 问数字段值召回 |
| MinIO/S3 | 平台文件和对象存储能力 |

关键安全原则：

- 密码、API Key、SSH 私钥只放在 `.env` 或本机受保护文件，不提交 Git。
- API 和数据库默认绑定回环地址，本机通过 SSH 隧道访问服务器数据。
- `zg_dw`、客服交易库使用只读账号；平台迁移使用单独账号。
- SQL 查询必须限制为只读，并设置执行超时和结果上限。
- 统一客服的写入动作当前不开放，不能将前端演示状态理解为真实订单修改。
- `APP_ENV=local` 仅适合本机受控访问；staging/production 需要接入正式身份认证。

## 设计与文档

- [统一平台集成设计](docs/superpowers/specs/2026-12-01-zhanggui-platform-integration-design.md)
- [统一服务设计](docs/superpowers/specs/2026-12-05-zhanggui-unified-service-design.md)
- [统一数据存储方案](backend/docs/storage-architecture.md)
- [本机与服务器部署说明](deploy/README.md)
- [本机 OCR 设计](deploy/knowledge-ocr.md)
- [PDF 批次入库规则](deploy/knowledge-batches.md)
- [知识库评估说明](deploy/knowledge-evaluation.md)
- [前端设计交接](docs/design/zhanggui-ui-handoff.md)
- [Figma 实现状态](design/implementation-status.json)

前端设计流程遵循 `Stitch → Figma → Vue`。设计稿是布局和交互参考，最终实现仍以真实后端接口、权限和状态为准，不会因为设计稿出现按钮就自动增加未实现的业务能力。

## 开发提示

- 更新代码后，本机重新构建对应服务：`.\scripts\start-platform.ps1 -Build`。
- 修改平台表结构后，先显式执行 `migrate`，普通启动不会自动建表。
- 修改问数元数据索引后，显式运行 `python -m zhanggui.analytics.indexing`，该命令可能调用 Embedding 并写入索引。
- 修改 OCR 配置或解析版本后，需要重新生成批准清单；旧 `parsed.json` 不应被当作新策略的结果。
- 不能同时运行旧项目 Worker 和新统一 Worker，否则可能重复认领任务。
- 不使用 `docker system prune`、全局 `image prune` 或 `down -v` 清理项目数据。
- API 健康检查返回 200 只代表进程存活，不代表数据库、模型、向量库和 Elasticsearch 都已连通。

## 当前未开放或需要继续完善的部分

- 订单取消、修改地址、提交售后等真实写入能力。
- 面向生产的身份认证、细粒度权限和多租户隔离。
- 全量 PDF 的复杂版面、图表和图片语义理解。
- 多来源知识目录的命名空间隔离。
- 高并发生产级消息队列和跨实例任务调度。
- 完整的 SKU、设备型号与厂商手册自动映射。

这些限制是当前项目的真实边界，不能用演示数据、历史项目能力或界面入口代替实际实现。

## 许可证与项目状态

本仓库主要用于个人项目开发、架构验证和受控演示。旧项目源码、数据库导出文件、PDF 原件和模型缓存应按各自来源与授权要求使用；不要把包含业务数据或密钥的文件提交到公开仓库。
