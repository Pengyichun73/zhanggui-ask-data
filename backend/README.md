# 掌柜智元统一后端

新后端按单一 Python 包构建，旧项目源码保持原位，迁移完成前不删除或改写旧服务。

## 统一数据选型

目标为 MySQL（平台/语义/分析/交易四个数据域）+ Milvus（统一向量）+ Elasticsearch（字段取值检索）+ MinIO/S3（文件）。不使用 GraphRAG，Neo4j 不进入新后端；Qdrant 与 MongoDB 在职责迁入后退出新后端，旧实例和数据卷不删除。

依据、数据映射与未完成项见 [统一数据存储方案](docs/storage-architecture.md)。该文档是迁移目标，不代表存储适配器和实例迁移已经完成。

## 当前状态

- 已建立 FastAPI 应用工厂、唯一根目录 `.env` 配置入口、会话/任务表和独立 Worker。
- LangChain、LangGraph 与 DeepAgents 已按当前上游版本约束统一到 Python 3.12。
- 已注册问数、知识问答、只读客服与统一服务四类 capability，API 和 Worker 共用注册入口；能力登记不代表依赖可达或业务验收通过。
- 统一服务关联已授权客户、订单、演示 SKU 型号映射与已发布手册；退款、改址及售后提交明确返回 `ACTION_NOT_IMPLEMENTED`，联网搜索不作为独立已上线能力承诺。
- 平台状态只使用独立平台 MySQL schema；不会自动建表，不会连接或修改旧业务库。
- PDF 转换不会依赖 Pandoc；Markdown 是当前文档交付格式。

## 环境与启动

双端管理与前后端联调计划见 [D1–D4 实施计划](../docs/redesign-v2/12-dual-workbench-integration-plan.md)。`ADMIN_GOVERNANCE_ENABLED` 默认关闭；启用前需显式执行 `0012`、维护角色并核对数据库审计保护。商品与知识的原功能开关、管理 Origin、intent 校验继续生效。角色 CLI 不会在启动时执行，AI 调数提案表目前没有执行接口。

日志配置、AI Harness 边界、维护计划和本地诊断摘要操作见 [LOGGING.md](LOGGING.md)。默认仅记录本地结构化日志，不启用云端追踪或自动模型评估。

复制根目录 `.env.example` 为 `.env`，只填写本机或部署环境自己的配置。数据库密码含 URL 特殊字符时需按 URL 规则编码。合并旧的问数/客服 YAML 时，仅迁移业务定义；数据库地址、密码、API Key 等运行机密应由配置负责人重新配置，不能盲目将旧值复制到新文件。

管理员需要先创建空的平台 schema，并单独执行 `migrations/0001_platform_core.sql`。此 SQL 不会导入、清理或更改旧系统数据。

```powershell
uv sync --project backend
uv run --project backend -- uvicorn zhanggui.main:app --app-dir backend/src --host 127.0.0.1 --port 8000
```

后台任务通过独立进程消费持久队列：

```powershell
uv run --project backend -- python -m zhanggui.worker
```

运行多个 Worker 时，它们共享 MySQL 任务表，使用 `SKIP LOCKED` 认领任务，并按租约和 attempt 防止失效进程覆写结果。`APP_WORKER_CONCURRENCY` 控制每个进程内并发任务数；GPU 推理部署仍应先根据显存限制设为较小值。

本地演示身份只在显式设置 `APP_ENV=local` 时启用；`staging` 和 `production` 在认证提供方接入前会拒绝身份请求。

## 可选依赖组

- `uv sync --project backend --extra knowledge`：Milvus、MinerU、Embedding 和对象存储适配。
- `uv sync --project backend --extra analytics`：Qdrant、Elasticsearch 和问数专属组件。
- `uv sync --project backend --extra customer-service`：客服对话引擎与自然语言组件（不含 GraphRAG/Neo4j）。
- `uv sync --project backend --extra agent-tools`：DeepAgents 文件、搜索和数据库工具。
- `uv sync --project backend --extra gpu-cu124`：现有 Windows CUDA 12.4 模型栈。

这些 extra 目前记录实际迁移候选依赖，并不代表四个业务模块已经接入。`agent-tools` 内与 Text2SQL、联网、文件处理重复的旧工具将在主调度适配完成后逐项删除。

## 已提供：问数 MySQL 接入基础代码（未连库）

`backend/docs/db-schema/mysql/` 归档了用户提供的 `meta.sql`、`dw.sql`。

配置（根 `.env`，密码按 URL 编码）：

```dotenv
PLATFORM_DATABASE_URL=mysql+asyncmy://<user>:<password>@<host>:3306/zg_platform
ANALYTICS_META_DATABASE_URL=mysql+asyncmy://<user>:<password>@<host>:3306/zg_meta
ANALYTICS_DW_DATABASE_URL=mysql+asyncmy://<user>:<password>@<host>:3306/zg_dw
CUSTOMER_DATABASE_URL=mysql+asyncmy://<user>:<password>@<host>:3306/zg_business
```

四个 schema 名由迁移脚本固定为 `zg_platform`、`zg_meta`、`zg_dw`、`zg_business`，排序规则统一为 `utf8mb4_0900_ai_ci`（MySQL 8 默认）。连接串中的库名必须与之一致；迁移期如需沿用旧库名，只改连接串，不改脚本。

迁移执行顺序：

```powershell
mysql -u <user> -p < backend/migrations/0001_platform_core.sql
mysql -u <user> -p < backend/migrations/0004_analytics_meta_schema.sql
mysql -u <user> -p < backend/migrations/0005_analytics_dw_data.sql
mysql -u <user> -p < backend/migrations/0003_customer_schema.sql
mysql -u <user> -p zg_meta < backend/migrations/analytics_meta/0002_correct_aov.sql
```

`0001` 需要在已创建并选中的 `zg_platform` 中执行；`0003/0004/0005` 自带 `CREATE DATABASE` 与 `USE`。`0002` 是数据修正，不是建表，必须在 `0004` 之后执行。

两个库各自建独立连接池（`APP_ANALYTICS_POOL_SIZE` / `APP_ANALYTICS_MAX_OVERFLOW`，默认 5+5），
与平台库连接池分离，避免单进程占满 MySQL 连接数。

连接数仍需按全部 API/Worker 进程求和预算，当前配置不构成高并发容量保证。客服交易库与问数 dw 不是同一份订单数据，不能直接合表或跨库推断用户关系。

合并版业务元数据在 `resources/analytics/meta_config.yaml`，修正了 AOV 的数量列关联与“平均单价”歧义别名；原始导出不修改。已导入 meta 的修正文件为 `migrations/analytics_meta/0002_correct_aov.sql`，应在备份后的目标 meta 库显式执行，本轮未执行。运行时元数据构建 Worker 尚未迁入，资源文件不会自动更新数据库或向量索引。

A01 在同一 YAML 增加 `semantic_policy`，生成/纠错与 Schema 上下文共用 5 项本地公式及数据域、时间、NULL、精度和单位边界；选中 GMV/AOV 的 meta 关联列或歧义别名冲突时明确拒绝，不能用改 YAML 冒充修库。3 项新增公式仍是候选，没有登记 meta、生成 KPI 或重建索引。静态盘点和待运行验收见 [A01 指标口径](../deploy/a01-metric-semantics.md)。

A02 保留 SQL/table，提供带版本的可选 dataset、metric/chart 引用契约；仅在实际执行 SQL、A01 公式和返回数值可对应时生成，其他情况回退基础结果。数值以字符串保留精度，单位未知不猜测；当前前端尚未绘图，A03 再按设计流程实现。范围、预算和静态验收边界见 [A02 结果契约](../deploy/a02-result-contract.md)。

只读接口（均需 `APP_ENV=local` 或后续接入身份认证）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/analytics/tables` | 表清单（表级摘要） |
| GET | `/api/v1/analytics/tables/{table_id}/columns` | 指定表的列定义 |
| GET | `/api/v1/analytics/metrics` | 指标定义 |
| GET | `/api/v1/analytics/schema-context` | 渲染 Text2SQL 用的分级 Schema 提示词 |
| POST | `/api/v1/analytics/sql/explain` | 仅 EXPLAIN，不返回数据 |
| POST | `/api/v1/analytics/sql/preview` | 只读试跑，最多 500 行，超限返回 `truncated: true` |

`sql_guard` 是初步关键字过滤，不是完整 SQL 安全边界；生产环境必须给 dw 账号最小 SELECT 权限，并补齐查询超时、结果预算和安全解析。当前返回前截断行数不保证驱动不会先缓冲大结果，接口不应未经加固直接公开。

## 问数全链路（已接入）

`analytics.query` 已注册执行器，`POST /api/v1/sessions/{id}/runs` 在 `mode=analytics` 时不再返回 `CAPABILITY_UNAVAILABLE`。链路为：

```
query → 关键词提取 → Milvus 列/指标向量召回 → ES 值召回 → RRF 合并
      → 表/指标过滤 → Schema 渲染 → LLM 生成 SQL → 静态校验
      → 执行/失败反思纠正 → 只读执行 → {"blocks":[sql, table]}
```

- `analytics/graph.py`：12 节点 LangGraph 图，使用 `init_chat_model` 与 `langgraph.runtime.Runtime`，依赖全部由 `Runtime` 注入，导入不触发客户端初始化。
- 纠正回路：`correct_sql` 之后必须回到 `validate_sql`，不会直接执行；已纠正一次仍失败则抛出 `SQL_VALIDATION_FAILED` 终止，避免无限循环与带病执行。
- `analytics/providers.py`：硅基流动 embedding / rerank 客户端，显式校验 1024 维、条数一致、分数有限，超时有界。
- `analytics/milvus_repository.py`：`zg_analytics_columns_v1` / `zg_analytics_metrics_v1`，COSINE 1024 维，按名称/说明/别名建立多个检索点，用稳定 ID 去重。
- `analytics/es_repository.py`：`zg-analytics-value` 索引承担字段取值召回。
- `analytics/repository.py`：`execute_readonly` 先过 `sql_guard` 再执行并 `fetchmany(max_rows+1)` 判定截断；`EXPLAIN` 只用于诊断，内层语句仍须只读；查询在 `asyncio.wait_for` 预算内执行，超时让连接失效并返回 `QUERY_TIMEOUT`。
- `analytics/capability.py`：把图输出转换为前端块，失败统一转为 `PlatformError`。
- 召回合并：指标的相关列会并入候选，主外键字段按表补齐，避免只召回指标时丢失事实表或 JOIN 条件。

### 索引重建（显式命令）

不在 API/Worker 启动时自动执行，避免隐性付费调用与启动副作用：

```powershell
uv run --project backend -- python -m zhanggui.analytics.indexing
```

依赖 Milvus（`MILVUS_URI`）、Elasticsearch（`ELASTICSEARCH_URL`，需 `analysis-ik`）与 `SILICONFLOW_API_KEY`。

### 新增配置项

```dotenv
SILICONFLOW_API_KEY=
EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
EMBEDDING_MODEL=Qwen/Qwen3-Embedding-0.6B
EMBEDDING_DIMENSIONS=1024
EMBEDDING_BATCH_SIZE=16
RERANK_BASE_URL=https://api.siliconflow.cn/v1
RERANK_MODEL=Qwen/Qwen3-Reranker-0.6B
RERANK_MAX_DOCUMENTS=64
INFERENCE_TIMEOUT_SECONDS=60
MILVUS_URI=http://127.0.0.1:19530
MILVUS_COLUMN_COLLECTION=zg_analytics_columns_v1
MILVUS_METRIC_COLLECTION=zg_analytics_metrics_v1
ELASTICSEARCH_URL=http://127.0.0.1:19200
ELASTICSEARCH_VALUE_INDEX=zg-analytics-value
```

Chat 仍走 `LLM_BASE_URL` / `LLM_MODEL`（默认 Magpie `http://127.0.0.1:3425/v1` + `group/auto`）。Magpie 只代理 chat，`/v1/embeddings` 不可用，向量必须走硅基流动。

### 安全边界

- `sql_guard` 拒绝注释内隐藏的写关键字、非常规前缀与多语句；`EXPLAIN UPDATE` 会被拒绝。
- `ensure_grouping_intent`：问题含“各/按/每个”等分组语义时，SQL 必须出现 `GROUP BY`；这是确定性兜底，不依赖模型遵守提示词。
- 但 MySQL 8 的 `EXPLAIN UPDATE` 本身会成功执行，因此**必须**给 dw 账号 SELECT-only 权限，应用层过滤不能替代数据库授权。
- 查询超时（`ANALYTICS_QUERY_TIMEOUT_SECONDS`）与结果行数（`ANALYTICS_MAX_RESULT_ROWS`）是预算控制，不是安全隔离。

### 前端接线

`frontend/src/services/analytics.ts` 复用 `PlatformApi`，封装“建会话 → 提交 run → 订阅 SSE → 取最终结果”；`platform.ts` 在 `mode=analytics` 时走真实链路，其余模式仍为演示并标注来源。`run.completed` 的 `payload.result` 固定为 `{"blocks":[{"type":"sql"...},{"type":"table"...}]}`。

## 知识问答（已接入）

K03 提供默认关闭的受控原件 GET/HEAD 接口，要求额外 owner 白名单、本人真实引用任务、当前发布版本及统一服务业务范围；API 只读挂载本机原件产物卷，支持单段 Range。前端主动核对成功后才显示新标签页 PDF 链接，不包含内嵌阅读器。配置、预算与未验收边界见 [K03 原件预览说明](../deploy/k03-controlled-originals.md)。本轮未启用或传输任何原件。

复用旧智库已建好的 Milvus 集合，不在请求路径里重新解析或入库。

- 集合：`kb_chunks`（BGE-M3 dense + sparse，1024 维），`kb_item_names` 为实体名集合。
- 查询向量必须用 **BGE-M3**（`BAAI/bge-m3`），不能用问数的 Qwen3 向量，两者向量空间不兼容。
- 流程：向量召回 → 过滤空片段与低分 → 硅基流动重排 → 上下文预算裁剪 → LLM 回答 → 文本块 + 引用块。
- 资料不足时提示词要求明确回答“现有资料未覆盖”，不做推测。

```dotenv
KNOWLEDGE_CHUNKS_COLLECTION=kb_chunks
KNOWLEDGE_ITEM_COLLECTION=kb_item_names
KNOWLEDGE_EMBEDDING_MODEL=BAAI/bge-m3
KNOWLEDGE_TOP_K=5
KNOWLEDGE_CANDIDATE_K=20
KNOWLEDGE_MIN_SCORE=0.25
KNOWLEDGE_MIN_CHUNK_CHARS=30
KNOWLEDGE_MAX_CONTEXT_CHARS=12000
```

`POST /api/v1/sessions/{id}/runs` 在 `mode=knowledge` 时返回 `text` + `citation` 块。前端知识库页提供真实问答入口。

## 统一服务（Case + 只读组合）

`orchestration.auto` 现通过 LangGraph 的范围解析与只读执行节点组合订单、物流、限定资料检索和售后规则检查。只有配置平台与客服连接时才登记此能力；运行前显式执行 `python -m zhanggui.migrate`，新增 `0008_unified_service.sql` 的七张平台表。业务库原表不改。

调用顺序：创建 `mode=auto` 的会话 → `POST /api/v1/service-cases` 绑定新会话 → 提交带 `case_id`、`expected_case_version` 的 Run → 按 `run.waiting_input` 返回的公开选项 ID 调 `/inputs` 继续。选择不返回服务端实体映射或 checkpoint。

Case 与 Session 一对一；Case 使用 open、waiting_input、answered、needs_review、resolved、closed。Run 完成只表示执行结束；仅当前 answered 答复可通过 `/service-cases/{id}/confirm-resolution` 显式确认解决，再通过 `/close` 归档。主动结束未解决问题使用关闭原因 `user_ended`。

### 配置业务范围与资料

客户授权和 SKU—型号—文档映射只通过受控管理命令配置，不开放普通用户自行授权接口：

```powershell
python -m zhanggui.unified.configure --help
python -m zhanggui.unified.configure grant --help
python -m zhanggui.unified.configure product --help
python -m zhanggui.unified.configure sku --help
python -m zhanggui.unified.configure document --help
```

- `grant`：提供平台 owner_id 与实际 customer_id，演示数据显式带 `--demo`。本机认证 owner 为 `local-user`；公网 owner 由现有认证产生，不能用邮箱字符串替代。
- `product`：登记实际确认的产品型号；`sku`：提供实际 SKU、产品 ID 和关联依据。
- `document`：指定已发布 revision_id、产品 ID 和适用依据；校验当前集合、向量模型、文档发布指针与有效发布来源。
- 重复的相同配置幂等；冲突配置拒绝覆盖。命令不修改 ecs，不下载或上传原始文档。
- 未授权时不回退 `CUSTOMER_DEFAULT_USER_ID`；未建立适用映射时不进行全库检索。现有独立客服接口仍保留原兼容逻辑，应与统一服务入口区别使用。
- 新资格适配器要求真实签收时间，缺失时返回 undetermined，不回退订单创建时间。窗口保持旧实现按完整已过天数比较的语义，并以 window_basis 标明；不静默改为精确小时截止。规则不代表正式保修承诺。
- `SERVICE_BUSINESS_TIMEZONE=Asia/Shanghai` 显式解释现有无时区业务日期；观察时间使用 UTC。

K02 已补齐 SKU/产品/适用文档范围快照、显式手册收窄检索、文档与处理版本配对、演示映射提示以及生成后和组合返回前的变化复核。只通过静态检查，未执行数据登记或运行验收；兼容边界和后续验收项见 [K02 证据范围说明](../deploy/k02-evidence-scope.md)。

前端原“自动协作”已改为真实“统一服务”，复用原消息与结果块布局，支持选择、继续输入、确认解决、关闭和恢复本浏览器上次服务问题。原演示历史保留标识，不用于新的统一请求。

S01 在完成结果中增加可选 `service_context`（`service-context.v1`），仅投影本次授权客户、订单/商品及实际能力结果；同事务绑定真实问题/会话/任务/版本。前端与引用共用单侧栏，旧结果缺字段或版本变化不回填旧事实。只通过静态检查，运行边界见 [S01 上下文说明](../deploy/s01-service-context.md)。

S02 复用既有确认解决/关闭接口，从当前版本的既有事件投影只读 `close_reason`，区分未解决结束与已解决归档；确认复核 completed 答复任务，澄清复核当前持久化输入指针。无新表或路径，未开放订单写入。前端本地核对与状态恢复规则见 [S02 生命周期说明](../deploy/s02-case-lifecycle.md)；本阶段仅静态验证。

### 小范围验证

`scripts/verify-unified-service.py` 使用隔离的临时验证操作者，只读查询真实客服数据，在平台库创建并清理其专属验证记录。它验证 API、Worker、SSE、授权边界、过期选择、幂等、解决确认与写入拒绝。运行需要先迁移；数据库与模型配置继续读取根 `.env`。未配置真实 SKU 映射时仅验证正确拒答，不调用模型或全库检索。

测试中的适用文档正向分支使用合成片段与 mock；不能把它描述为真实设备订单与手册已匹配。真实业务映射需有实际证据后再配置。

## 客服办理（只读能力已接入）

本期只开放只读查询，写入能力明确未实现。

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 订单列表 | 已接入 | 按用户查询，含商品摘要与金额 |
| 订单详情 | 已接入 | 状态、商品明细、收货信息 |
| 物流查询 | 已接入 | 关联 `order_logistics` → `logistics` |
| 售后资格检查 | 已接入 | 校验签收状态与 N 天期限 |
| 售后提交 | **未接入** | 涉及真实写入，需字段映射与授权 |
| 修改收货信息 | **未接入** | 同上 |
| 取消订单 | **未接入** | 同上 |

```dotenv
CUSTOMER_DATABASE_URL=mysql+asyncmy://<user>:<password>@<host>:3306/<schema>
APP_CUSTOMER_POOL_SIZE=5
APP_CUSTOMER_MAX_OVERFLOW=5
CUSTOMER_DEFAULT_USER_ID=1001
CUSTOMER_POSTSALE_WINDOW_DAYS=7
```

客服交易域使用独立连接池，避免与平台库、问数库互相挤占。当前客服仅使用确定性规则选择 Flow；无法匹配时明确返回错误，不猜测业务意图，也不调用模型。

### 关于 `flow_postsale.yml` 的字段冲突

原 Flow 收集 `postsale_order_id`，但动作读取 `order_id`。新后端资源已显式统一为 `order_id`，校验器与回归用例阻止该错配再次加载；旧 `ecs_demo` 保持不变。只读资格检查使用独立 `check_postsale` Flow。恢复售后提交前仍必须确定：

1. 确认提交字段、身份授权及脱敏展示规则（槽位名已统一）。
2. 确认售后记录按 `order_detail_id` 拆分写入的规则。
3. 确认订单状态流转与并发幂等（同一订单不能重复提交）。

### 类型化 Flow 与中断恢复

- 唯一资源入口为 `backend/resources/service/{flows,domains}`。未知字段、无效槽位、未注册动作、错误跳转与不可达步骤在加载阶段报错。
- YAML 编译为 LangGraph。`collect` 用 `interrupt()`，续接用 `Command(resume=...)`；每次执行重新构图，避免复用已关闭的数据库 session。
- `thread_id=session_id`。Checkpoint 与 pending writes 保存在平台 MySQL，而非 Worker 内存；新 Worker 可从平台保存的 checkpoint ID 恢复。写 checkpoint 时与平台 run 租约在同一事务校验，失去租约的 Worker 无权更新。
- `run.waiting_input` 与交互选项、客服状态同事务提交。选择用 `/actions`，文本补充用 `/inputs`；均带版本与幂等键，拒绝过期选项。取消等待仅取消平台任务，不取消订单。
- 写入 Flow 与账号切换入口未开放；写动作返回 `ACTION_NOT_IMPLEMENTED`，不得将确认卡片解释为业务写入成功。
- 本期不包含任务栈或跨能力插问恢复。根 `.env` 统一管理运行配置，业务 YAML 不放密钥。

```dotenv
SERVICE_FLOWS_DIR=backend/resources/service/flows
SERVICE_DOMAINS_DIR=backend/resources/service/domains
SERVICE_FLOW_VALIDATE_ON_STARTUP=true
```

以上相对路径以仓库根目录解析；省略时使用包路径推导的默认资源目录。设为 `false` 仅延后到首次执行校验，不允许执行非法 Flow。

部署前在平台 schema 显式执行 `backend/migrations/0006_service_checkpoints.sql`，仅新增两张平台表，不迁移 `ecs`。启动 API 不会自动建表。

```powershell
cd backend
.\.venv\Scripts\python.exe -m zhanggui.service.flows.validate
.\.venv\Scripts\python.exe -m zhanggui.worker
```

校验命令不连接数据库、不调用模型。API 与 Worker 必须部署同一版 Flow 资源；资源变化后旧交互明确过期，不自动重跑。

## Docker Compose 统一部署

### 推荐：服务器 / 本机分离部署

当前入口见仓库 `deploy/README.md`。服务器使用 `docker-compose.server.yml`，运行 MySQL、Milvus、etcd、MinIO、ES；本机使用 `docker-compose.local.yml`，运行前端、API、业务任务 Worker、SSH 正向数据隧道，按需启动入库 Worker。本机不启动数据库。当前只使用本机页面，不经过公网域名、Vercel 或 API 反向转发；服务器共享网关保留给其他项目使用。

两台机器分别用自己根目录的 `.env`，模板为 `deploy/server.env.example` / `deploy/local.env.example`。数据库和向量集合只保留服务器一套，本机通过 SSH 隧道访问；本机保存 PDF 原件与处理缓存。应用及数据容器均为 `restart: "no"`、手动启动；共享网关沿用 `always`，本机访问不依赖它。

```powershell
# 本机：启动前端、API、业务 Worker 与隧道；不会创建入库容器
.\scripts\start-platform.ps1 -Build
# 仅准备好凭据、来源目录并打开入库开关后才执行
.\scripts\start-platform.ps1 -Ingest -Build
```

首次建表或代码包含平台表结构变更时，本机通过 `--profile ops run --rm migrate` 显式执行迁移，使用 `LOCAL_MIGRATION_DATABASE_URL`。普通启动不执行迁移。本机前端访问 `http://127.0.0.1:5190`，Nginx 同源代理 API/SSE；不需要 Vercel 或单独运行 uvicorn。

下方的单机全套 Compose/`.env.docker` 说明保留为旧模式参考；使用旧入口必须显式 `-Mode Legacy`，不能把本机分离模式和旧模式同时运行。服务器初始化步骤、SSH 主机指纹与 key 权限、数据迁移及停止方法，以 `deploy/README.md` 为准。

### 手动启动策略与 4 核 8GB 服务器

统一 Compose 的全部服务均设为 `restart: "no"`。Docker/系统重启后不按重启策略拉起这些容器；进程崩溃或 OOM 后也不会自动恢复，需人工查看日志再启动。没有为本项目注册 systemd、定时任务或 Docker 自动拉起服务。

Linux 服务器使用仓库根目录的 `.env` 管理配置，不要直接复制 Windows 的 `.env.docker`：该文件含本机宿主服务地址，F 盘来源路径和 Magpie 的本机模型地址在云服务器不可用。容器之间使用 Compose 服务名和内部端口；宿主机或外部服务必须配置容器可达地址。实际启用入库前再配置 Linux PDF 目录，并保持 `KNOWLEDGE_INGEST_ENABLED=false`，不在部署诊断时处理文档。

如果复用外部或宿主机已经准备好的数据库/向量服务，在配置好 `.env` 后手动操作：

```bash
docker compose version
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 api worker
docker compose stop
```

`up` 会显式执行平台建表步骤，平台 schema 与最小数据库权限必须先准备好；不会导入业务数据。再次启用推荐仍使用 `docker compose up -d`，使一次性迁移和依赖条件按配置执行，而不是不加区分地 `docker compose start`。

若同机创建整套基础设施，先手动启动基础服务，确认健康、建立 schema/账户并显式迁移业务数据，再启动应用：

```bash
docker compose --profile infra up -d mysql etcd minio milvus elasticsearch
docker compose --profile infra ps
docker compose up -d --build
docker compose --profile infra stop
```

普通 `docker compose stop` 不一定包含未激活 profile 的中间件，停止整套服务须带 `--profile infra`；不要使用 `down -v`，以免删除持久化数据。现有本地特制镜像 `zgws-docker-elasticsearch:latest` 不会随 Git 传到服务器，需要预先构建或从可信镜像仓库拉取含 IK 的对应镜像。

修改 YAML 不会自动修改已经创建的容器。对旧配置已创建的本项目容器，可在服务器项目目录按服务分组更新策略，无需修改其他项目：

```bash
ids="$(docker compose ps -aq)"
if [ -n "$ids" ]; then docker update --restart=no $ids; fi
ids="$(docker compose --profile infra ps -aq)"
if [ -n "$ids" ]; then docker update --restart=no $ids; fi
```

以上策略不覆盖服务器上既有的 systemd/cron/面板自动执行 `docker compose up` 的规则；如果存在，必须另行停用该项目的启动规则。若 Docker 配置了 live-restore，daemon 重启时原进程可能保持运行；需要停服务时应先执行上述 `stop`，不能仅依赖重启 Docker。

4 核 8GB 适合当前外部模型 API + 单 Worker 的低并发演示后端，不包含本地大模型或 OCR/GPU 推理。全套 MySQL、Milvus、etcd、MinIO、ES 与应用同机部署资源偏紧；8GB 不是稳定高并发容量保证。先检查 `free -h`、`df -h`、`docker system df` 和 `docker stats --no-stream`；系统盘仅 40GiB 时须预留镜像构建、依赖、索引和文档产物空间，不自动清理既有卷。API 保持回环地址绑定；未经认证与受控 HTTPS 反向代理，不向公网暴露 API 或数据库端口。

### 自动文档入库（以下为 Legacy 单机模式）

当前分离模式只在显式 `-Ingest` 且启用入库开关后运行，见 `deploy/README.md`。下述 `.env.docker`、默认迁移和单机基础设施说明不适用于当前分离入口。

新增独立 `knowledge-ingest` 进程。启用后先加载本机批准清单，只扫描 `ready` 路径，等待文件大小与修改时间稳定，再校验 SHA-256；Worker 同时按清单内容哈希限制认领，历史队列不自动消费。每个进程同时处理一份文档，周期扫描与问答 API 相互独立。先按 [PDF 批次入库](../deploy/knowledge-batches.md) 离线预检，首次失败会持久化暂停并退出，排障后显式恢复。

流水线：只读来源 → 校验并缓存原件 → 本地 PDF 文本解析 → 标题/段落切片 → BGE-M3 dense 向量 → 新 Milvus 集合 → MySQL 发布指针。仅当前已发布版本参与新集合检索，原有 `kb_chunks` 保留兼容检索；未完成的向量不用于回答。

根 `.env` 配置示例：

```dotenv
KNOWLEDGE_INGEST_ENABLED=true
KNOWLEDGE_BATCH_HOST_DIR=./.deploy/ingestion
KNOWLEDGE_INGEST_MANIFEST=/run/ingestion/manifest.json
KNOWLEDGE_SOURCE_HOST_DIR=F:/knowledge-pdfs
KNOWLEDGE_INGEST_COLLECTION=zg_knowledge_chunks_v2
KNOWLEDGE_SCAN_INTERVAL_SECONDS=300
KNOWLEDGE_FILE_STABLE_SECONDS=15
KNOWLEDGE_INGEST_MAX_ATTEMPTS=3
KNOWLEDGE_INGEST_RETRY_SECONDS=300
KNOWLEDGE_CHUNK_CHARS=1400
KNOWLEDGE_CHUNK_OVERLAP=120
KNOWLEDGE_MAX_PDF_MB=200
```

来源目录必须已经存在。修改根 `.env` 后运行：

```powershell
.\scripts\start-platform.ps1 -Build
```

启动脚本使用现有 Python 环境与 `python-dotenv`，从根 `.env` 派生被忽略的 `.env.docker`，只转换依赖的 `localhost/127.0.0.1` 为 `host.docker.internal`，不输出凭据；不要单独维护两套配置。Compose 只读挂载来源目录，命名卷 `zg_knowledge_artifacts` 保存原件快照、解析、切片和分批向量缓存。请保留该卷，重启时可继续已缓存阶段。

默认启动包含 `migrate`：只对已配置的平台 schema 幂等创建 `0001/0006/0007` 的平台表，再启动 API、Worker 和入库进程。不会创建业务库、导入旧订单或自动重建原有向量集合；管理员仍需先准备平台 schema 和数据库权限。`infra` profile 只用于另外创建基础设施，不自动迁移宿主机已有数据。

文档状态：`queued/parsing/chunking/embedding/indexing/published/failed/needs_ocr`。错误码、退避时间和次数保存在 MySQL，但批次首次失败即暂停，解除本机暂停标记并显式恢复后仍受次数和退避约束；租约接管递增 fencing token，旧 Worker 无法发布。内容变化后保留旧发布内容直至新版完成；批次扫描不把未选择的来源标记缺失，不删除已发布知识。

默认文本解析器为本地 `pypdf`，不调用云端 MinerU、不上传 PDF 原件，不包含图片摘要或精确版面重建。启用 `KNOWLEDGE_OCR_ENABLED=true` 后，低文字图片页通过本机 PaddleX 提供辅助文字：保留文本层，逐行丢弃低分识别，经去重后追加有效补充并标注来源、保留页码。OCR 超时、服务或结构异常仅跳过辅助来源；整份文档没有任何可用文字才标记 `needs_ocr` 并暂停，不发布空知识。未识别页面不代表图示已被理解。详见 [本机前置 OCR](../deploy/knowledge-ocr.md)，原件和缓存仍留本机。向量化仍使用根 `.env` 已配置的硅基流动 API，会向该供应商提交切片文本并消耗配额。该版本是 **dense-only**，不声称生成了 sparse 向量。

只读管理接口：`GET /api/v1/knowledge/documents?limit=20&offset=0&status=published`、`GET /api/v1/knowledge/documents/{id}`、`GET /api/v1/knowledge/ingestion`。文档 ID 为内容哈希，列表来自真实数据库；扫描与心跳统计不会冒充模型生成质量指标。新表定义见 `migrations/0007_knowledge_ingestion.sql`，内部契约见 `src/zhanggui/knowledge/ingestion/CONTRACT.md`。

API 默认只绑定宿主机 `127.0.0.1`。Vercel 静态部署不包含此目录挂载或本地入库 Worker；未配置受控 HTTPS 后端时，线上页面应明确显示后端未连接。当前身份认证仅提供本地开发模式，不应通过无保护隧道直接公开业务 API。

仓库根目录的 `docker-compose.yml` 与 `backend/Dockerfile` 使用 `runtime` 和 `ingestion` 依赖，不含 GPU/PyTorch 与 Pandoc。通过 profiles 隔离中间件与运维命令：

1. **仅部署统一后端（复用宿主机或外部 MySQL / Milvus / ES）**：
   在根 `.env` 配置依赖和来源目录，生成容器配置后启动：
   ```powershell
   .\scripts\start-platform.ps1 -Build
   ```
2. **全新主机创建基础设施**：
   在根 `.env` 配置 `MYSQL_ROOT_PASSWORD`、`MINIO_ROOT_PASSWORD`，将连接串指向服务名 `mysql`、`milvus`、`elasticsearch`（默认 MySQL 宿主映射端口 `3308`）。先创建基础设施和所需 schema，再启动应用；此流程不搬迁旧数据：
   ```powershell
   docker compose --profile infra up -d mysql etcd minio milvus elasticsearch
   ```
   首次启动后仍需显式执行 `backend/migrations/` 下的 SQL 迁移与离线校验/索引重建。
3. **一次性运维命令（`ops` profile）**：
   ```powershell
   docker compose --env-file .env.docker --profile ops run --rm flow-validate
   docker compose --env-file .env.docker --profile ops run --rm analytics-reindex
   ```
4. **跨域配置（对接 Vercel 前端）**：
   若通过公网 HTTPS 暴露后端给 Vercel 前端（`VITE_API_BASE_URL`），在环境文件中设置 `CORS_ALLOW_ORIGINS=https://<your-vercel-domain>` 即可按需开启 CORS。

## 数据库连接与最小权限

问数低延迟改造的配置与回滚见 [L1 确定性直达](../deploy/analytics-deterministic-l1.md) 和 [L2 SQL 模型与上下文预算](../deploy/analytics-context-l2.md)。两轮新增优化开关默认关闭；源码静态检查不代表运行提速已验收。L2 可仅覆盖 SQL 生成／纠正模型，不影响其他业务模型。

知识低延迟改造见 [L3 候选融合与重排预算](../deploy/knowledge-retrieval-l3.md)：在明确小范围手册内，对已通过向量门槛的候选增加词面排序与 RRF；重排可限制总窗口与阶段等待，超时沿用已准入证据。两个开关默认关闭，不新增 sparse 索引或全库词面扫描；实际证据质量与时延尚未验收。

D3新增受限 `catalog.variant_label.set` 提案：先保存本人提案，5分钟内人工核对后确认，最多50个SKU。平台事务内重查角色/行版本并写审计，回执不明按原键恢复。独立 `ADMIN_AI_MUTATIONS_ENABLED` 默认关闭，不改真实配置、不自动执行0012。接口、命令边界和未运行验收项见 [D3提案说明](../docs/redesign-v2/14-dual-workbench-d3-proposals.md)。

D2新增三类管理只读Keyset列表与本人订单行/订单关联物流接口，沿用现有连接池、owner客户授权与数据库角色。独立读取权限及字段边界见[双端只读接口契约](../docs/redesign-v2/13-dual-workbench-d2-reading.md)。未授角色或后台关闭时不自动启用管理读取；本轮不修改交易库、不执行迁移。

- 平台库、meta 库、dw 库、客服库各自独立连接池，按进程求和预算连接数。
- `dw` 账号必须是 **SELECT-only**；应用层 `sql_guard` 不是安全边界。
- 客服只读能力也应以只读账号运行；写入能力接入时再单独授予最小写权限。
