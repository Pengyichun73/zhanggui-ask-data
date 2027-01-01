# 掌柜智元 V2.0（Zhanggui Ask Data）

查看[项目进度与剩余任务计划书](PROJECT_COMPLETION_PLAN.md)，按 A1–C9 查阅前后端实现、待补项、验收顺序和发布条件。

**掌柜智元 V2.0** 是一个面向多品类商品选型、企业知识溯源、智能经营问数与客服流程办理的一体化 AI 服务运营平台。项目基于 **Python 3.12 + FastAPI + LangGraph + Vue 3.5 + TypeScript** 构建，将原本分散的知识库、智能问数、多轮客服与多智能体能力收敛为统一平台、统一会话、持久化异步任务与 SSE 实时事件流协议，并原生支持 **入站 MCP Server + 出站 HTTP-Only MCP Client** 双向生态互联。

> **定位与演示边界说明**：本项目为个人全栈工程与本科毕业设计一体化作品。系统中的演示订单、客户映射与部分经营指标仅用于功能与算法验证，不作为真实商业交易证明；商品技术参数、本地知识库原件与公开厂商手册均严格遵守「证据可溯源、未知不编造、私有原件权限隔离」原则。

---

## 一、核心能力矩阵

| 能力域 | 核心实现 | 关键特性 |
|---|---|---|
| **AI 统一工作台** (`#/workspace`) | LangGraph 统一路由 + MySQL 持久化 Worker + SSE 流式交付 | 会话置顶/搜索/重命名/软删除、任务取消与续接、显式赞踩与归因反馈、后续追问预判、3 层幽灵补全（Tab Autocomplete）、结构化引用块与证据侧栏 |
| **商品目录与双轨溯源** (`#/catalog`) | 366 款跨品类 SKU、受控语义属性归一化 + 36 类受控语义标签 | 商品详情页支持「知识库原件高亮预览弹窗（模式 A：PyMuPDF 归一化 BBox 坐标框选 / 模式 B：页图与 OCR 文本层 / 模式 C：受控摘录降级）+ 官网出处外链」双轨核验 |
| **规格对比与智能选型** (`#/catalog/compare`, `#/catalog/selection`) | 跨品类属性语义对齐 + Equal / Weighted / TOPSIS 多属性排序 | 自动识别同义属性与单位换算（`mm/cm`、`g/kg`、`NBR/丁腈橡胶`），硬约束零违反过滤、未知属性保护、清单目录指纹漂移核对与 Markdown 对比单导出 |
| **企业知识 RAG（P35 / P36 增强）** (`#/knowledge`) | 自适应混合检索（Milvus 稠密向量 + BM25 + Reranker）+ 离线 OCR 入库 | 3 类查询动态加权 RRF（`exact_spec` / `scenario_natural` / `balanced`）、P35 全品类证据充分性与多源数值冲突检测、步骤类查询 Parent-Child `±2` 页上下文扩展、短时效签名页图与图示访问 |
| **智能经营问数（Text2SQL）** | LangGraph 多阶段 Text2SQL（独立 Qwen 向量空间 + ES 取值召回） | Schema 分级剪枝、静态只读 SQL 护栏、执行验证与反思纠错、结构化表格与图表交付 |
| **客服只读办理** (`#/orders`) | Pydantic 校验后的确定性客服 Flow 编译为 LangGraph | 订单查询、履约进度可视化、物流明细按需展开、售后资格核验与多轮槽位挂起/恢复（写入动作受控拒绝） |
| **双向 MCP 集成** (`#/mcp`) | 入站 MCP API Key 治理 + 出站 HTTP-Only 外接 MCP Client | 支持标准 `streamable-http` / `sse` 外部服务导入、SSRF 防护、Fernet 凭据加密、分页与批量清理失效凭据 |
| **管理后台与治理** (`#/admin`) | RBAC 角色权限 + 乐观锁目录管理 + AI 提案审批 + 审计日志 | 账号/角色/头像管理、AI 文档绑定提案人工审批、图库管理、证据健康度聚合审计接口 `GET /api/v1/catalog/admin/evidence-audit` |

---

## 二、系统架构

```mermaid
flowchart TB
    U1[普通用户 / 选型用户] --> FE[Vue 3.5 + TypeScript 前端<br/>统一 AppShell · 58px 顶栏 · SSE]
    U2[超级管理员] --> FE
    EXT_AGENT[外部智能体 / IDE] --> IN_MCP[入站 MCP Server<br/>API Key + 审计日志]

    FE --> API[FastAPI 统一服务层 /api/v1]
    IN_MCP --> CORE[共享业务能力层]
    API --> CORE

    CORE --> CAT[商品目录 · 语义归一化 · 双轨溯源]
    CORE --> KB[知识库治理 · 离线入库 · OCR]
    CORE --> JOB[异步任务队列 · 租约调度 · SSE]
    CORE --> AUTH[认证 · RBAC · Turnstile]
    CORE --> BIZ[订单 · 物流 · 客户只读台账]

    JOB --> WK[独立 Worker 执行器]
    WK --> ORCH[LangGraph 统一编排路由]

    ORCH --> RAG[知识问答<br/>P36 自适应混合检索 + P35 冲突检测]
    ORCH --> SEL[智能选型<br/>Equal / Weighted / TOPSIS]
    ORCH --> BI[智能问数 Text2SQL]
    ORCH --> CS[客服确定性 Flow]
    ORCH --> OUT_MCP[出站 HTTP-Only MCP Client]

    RAG --> MILVUS[(Milvus)]
    RAG --> RERANK[Reranker]
    BI --> ES[(Elasticsearch)]
    CAT & JOB & AUTH & BIZ --> MYSQL[(MySQL 8.0)]
    KB --> MINIO[(MinIO 私有桶)]
```

---

## 三、V2.0 数据治理与论文实验实测指标

| 维度 | 当前实测指标 | 证据与报告入口 |
|---|---|---|
| **全库商品规格覆盖** | **366 / 366**（0 规格 SKU = `0`，累计 **2,228** 条已知规格） | `scripts/experiments/complete-catalog-data-closure.py` |
| **受控语义标签覆盖** | **36** 类受控标签，覆盖 **359 / 366 款 SKU（98.1%）**，共 **633** 条关联 | `backend/src/zhanggui/catalog/canonical_dictionary.py` |
| **PDF BBox 高亮锚点** | **22** 条 PyMuPDF 归一化 `[x1, y1, x2, y2]` 真实坐标（4 款 SKU），模式 A 端到端通过 | `backend/src/zhanggui/catalog/evidence.py` |
| **真实媒体资产闭环** | **13** 张活跃图示覆盖 5 款 SKU（结构图 + 规格表 + 明纬 IRM-20-24 减额曲线图） | [P40 论文交付物总览](deploy/thesis/thesis-p40-final-deliverables.md) |
| **RQ1 检索消融（722 条人工评分）** | 范围约束组 E：`MRR = 0.6206`、`nDCG@5 = 0.6759`、`Recall@5 = 0.8669` | [RQ1–RQ3 正式结果台账](deploy/thesis/rq1-rq3-formal-results-20261228.md) |
| **RQ2 证据充分性对照（120 单元）** | 开启证据判断组：事实正确 `95.24%`、证据支持 `95.24%`（+20.24pp）、合理拒答 `89.19%`（33/37）、过度拒答 `10.81%`（4/37，全集 `6.67%`） | [RQ1–RQ3 实验状态与复核](deploy/thesis/rq1-rq3-formal-experiment-status-20261228.md) |
| **RQ3 多属性选型（24 题人工排序）** | Weighted / TOPSIS `NDCG@5 = 0.6584`、硬约束违反率 `0%`、解释覆盖率 `100%`、未知属性误判 `0` | [RQ1–RQ3 实验状态与复核](deploy/thesis/rq1-rq3-formal-experiment-status-20261228.md) |

---

## 四、技术栈

| 层级 | 技术选型 |
|---|---|
| **前端** | Vue 3.5、TypeScript、Vite 7、原生 CSS Design Tokens、ECharts、SSE |
| **后端 API 与异步执行** | Python 3.12、FastAPI、Pydantic v2、SQLAlchemy Async (`asyncmy`)、独立 Worker |
| **AI 编排与协议** | LangChain、LangGraph、DeepAgents、MCP (`mcp==2.3.0`) |
| **检索与模型** | BGE-M3 / Qwen Embedding、Reranker、Milvus、Elasticsearch、PaddleX OCR、PyMuPDF |
| **存储与基础设施** | MySQL 8.0、MinIO、Redis、Docker Compose、SSH 正向隧道、Nginx / Caddy、Vercel |

---

## 五、项目目录结构

```text
掌柜智元/
├─ backend/                         # 统一 Python 后端
│  ├─ src/zhanggui/                 # FastAPI 路由、catalog、knowledge、analytics、service、mcp、mcp_external
│  ├─ resources/                    # 客服 Flow、领域配置与提示词模板
│  ├─ migrations/                   # 0001–0021 MySQL 增量迁移脚本
│  └─ tests/                        # 核心单元与集成回归测试
├─ frontend/                        # Vue 3.5 + TypeScript + Vite 前端
├─ scripts/                         # 日常运维与启动脚本（根目录）
│  ├─ Start-LocalAll.ps1            # 本机一键启动全部容器服务
│  ├─ start-platform.ps1            # 本机核心前后端与隧道启动
│  ├─ Start-PublicAccess.ps1 / Stop-PublicAccess.ps1 / Watch-PublicAccess.ps1
│  ├─ Start-Mcp.ps1 / Stop-Mcp.ps1
│  ├─ prepare-knowledge-batch.ps1 / ensure-knowledge-ocr.ps1 / clean-application-images.ps1
│  ├─ public-access/                # 公网入口配置辅助脚本
│  └─ experiments/                  # 论文 RQ1–RQ3 复现实验与目录数据治理脚本
├─ deploy/                          # 部署运维手册、环境模板与论文交付物
│  ├─ gateway/  ocr/  ssh/          # 网关、OCR 镜像与 SSH 隧道构建上下文
│  ├─ local-development.md / server-application.md / knowledge-ocr.md / public-routing.md
│  ├─ thesis/                       # 论文最终交付物、答辩演示手册、RQ1–RQ3 正式台账
│  └─ archive/                      # 历史阶段验收与里程碑报告归档
├─ evaluation/                      # 冻结基准评测数据集
├─ knowledge-source/                # 本机知识源目录（原始 PDF 不入 Git）
├─ legacy/                          # 历史 4 个独立子项目源码归档（仅作迁移参考）
├─ docker-compose.local.yml         # 本机前端、API、Worker、隧道、OCR 与入库编排
├─ docker-compose.server.yml        # 服务器数据底座（MySQL / Milvus / ES / MinIO）编排
├─ docker-compose.public.yml        # 本机公网访问叠加配置
└─ .env.example                     # 无密钥环境变量模板
```

---

## 六、快速启动指南

### 1. 环境准备

```powershell
Copy-Item .env.example .env
```

按需填写数据库连接、SSH 隧道配置、模型网关与 API Key（真实 `.env`、私钥与凭据已由 `.gitignore` 忽略，禁止提交到 Git）。

### 2. 启动服务器数据底座（ECS）

在服务器 `/opt/zhanggui` 目录执行：

```bash
cd /opt/zhanggui && sudo docker compose -f docker-compose.server.yml start
```

首次冷启动可使用：

```bash
cd /opt/zhanggui && sudo docker compose --env-file .env -f docker-compose.server.yml up -d mysql etcd minio milvus elasticsearch
```

### 3. 本机一键启动全部服务（Windows PowerShell）

```powershell
.\scripts\Start-LocalAll.ps1
```

若需要重新构建本地应用镜像：

```powershell
.\scripts\start-platform.ps1 -Build
```

默认拉起 `tunnel`（SSH 数据隧道）、`api`（`:8000`）、`worker` 与 `frontend`（`:5190`）。停止本机容器：

```powershell
docker compose --env-file .env -f docker-compose.local.yml --profile ingest --profile ops stop
```

> 请勿使用 `docker compose down -v`，以免误删本机数据卷。

### 4. 源码本地开发（非 Docker 模式）

```powershell
# 后端 API
uv sync --project backend
uv run --project backend -- uvicorn zhanggui.main:app --app-dir backend/src --host 127.0.0.1 --port 8000

# 独立 Worker（另开终端）
uv run --project backend -- python -m zhanggui.worker

# 前端开发服务器（另开终端）
cd frontend && npm install && npm run dev
```

### 5. 离线文档批次入库（PDF + 按需 OCR）

```powershell
# 1. 预检生成批准清单（不调用 OCR / Embedding / LLM）
.\scripts\prepare-knowledge-batch.ps1 -Limit 5

# 2. 确认清单后开启入库 Worker
.\scripts\start-platform.ps1 -Ingest -Build

# 3. 批次完成后停止入库容器
docker compose --env-file .env -f docker-compose.local.yml --profile ingest stop knowledge-ingest
```

详细 OCR 与入库策略见 [deploy/knowledge-ocr.md](deploy/knowledge-ocr.md)。

---

## 七、核心文档与答辩资料导航

- **论文最终交付物总览（P40）**：[deploy/thesis/thesis-p40-final-deliverables.md](deploy/thesis/thesis-p40-final-deliverables.md)
- **答辩演示预演手册（3 条核心实时路径）**：[deploy/thesis/thesis-defense-demo-playbook.md](deploy/thesis/thesis-defense-demo-playbook.md)
- **RQ1–RQ3 正式实验状态与人工复核台账**：[deploy/thesis/rq1-rq3-formal-experiment-status-20261228.md](deploy/thesis/rq1-rq3-formal-experiment-status-20261228.md)
- **本地开发与运维指南**：[deploy/local-development.md](deploy/local-development.md) · [deploy/server-application.md](deploy/server-application.md) · [deploy/public-routing.md](deploy/public-routing.md)
