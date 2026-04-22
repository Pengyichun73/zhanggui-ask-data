这是一个**基于大语言模型（LLM）的智能数据问答/Text-to-SQL 系统**。从依赖配置（`pyproject.toml`, `uv.lock`）和模块命名可以推断：
* **核心框架**：使用 **FastAPI** 作为 Web 框架层。
* **AI/Agent 框架**：使用了基于图（Graph）的 Agent 架构（类似 LangGraph），通过各个 Node（如 `generate_sql.py`, `correct_sql.py` 等）实现复杂的工作流。
* **数据/存储栈**：采用了多数据源架构，包括 **MySQL**（业务和元数据存储）、**Qdrant**（向量检索，用于 Schema 或语义匹配）、**Elasticsearch (ES)**（用于精确值或日志检索）。

下面我将为你深度剖析该项目的结构、梳理执行过程链，并为你提炼出一套高可用标准架构模板。

---

### 1. 结构深度解析 (模块化表格)

当前项目的目录结构非常清晰，采用了经典的**分层架构（Layered Architecture）**，并融合了**领域驱动设计（DDD）**中的仓储模式（Repository Pattern）。

| 目录/文件 | 核心职责与存放内容 | 架构评价与设计初衷 |
| :--- | :--- | :--- |
| `zgws/main.py` | **程序入口**：FastAPI 应用的初始化、路由注册、中间件挂载。 | 职责单一，符合规范。 |
| `zgws/conf/` | **静态配置文件**：存放 `app_config.yaml` 和 `meta_config.yaml`。 | 将配置数据与代码解耦。 |
| `zgws/prompts/` | **LLM 提示词模板**：如 `generate_sql.prompt`, `correct_sql.prompt` 等。 | **亮点**：将 Prompt 作为静态资源独立管理，便于非研发人员调优。 |
| `app/api/` | **API 接入层**：包含 `routers/` (路由定义), `schemas/` (Pydantic 请求/响应体), `dependencies.py` (依赖注入)。 | 遵循 FastAPI 最佳实践，实现了请求处理与业务逻辑的解耦。 |
| `app/agent/` | **核心 AI 工作流**：`graph.py` 定义状态机/执行图，`nodes/` 存放具体的执行节点（如 `filter_metric`, `execute_sql`），`state.py` 定义上下文状态。 | **亮点**：将复杂的 Text2SQL 逻辑拆分为独立的 Node，极大地提升了可维护性和可测试性。 |
| `app/services/` | **业务逻辑层**：如 `query_service.py` 和 `meta_knowledge_service.py`。负责编排 Agent 和数据库操作。 | 承上启下，隔离了 API 层和底层数据流。 |
| `app/repositories/` | **数据仓储层**：按数据源划分为 `mysql/`, `qdrant/`, `es/`。封装了具体的 CRUD 操作。 | **亮点**：标准的 Repository 模式，对上层屏蔽了数据库的具体实现细节。 |
| `app/clients/` | **基础设施客户端**：单例或连接池管理，如 `mysql_client_manager.py`, `embedding_client_manager.py`。 | 集中管理 I/O 资源的生命周期。 |
| `app/models/` | **ORM 数据模型**：存放 SQLAlchemy 模型（如 `table_info_mysql.py`），映射数据库表结构。 | 与实体层（Entities）分离，避免数据库结构污染业务。 |
| `app/entities/` | **业务实体**：存放内部流转的核心领域对象（如 `column_info.py`）。 | 定义了系统内部通用的数据结构。 |
| `app/core/` | **核心基础组件**：如 `context.py` (全局上下文), `lifespan.py` (应用生命周期), `log.py` (日志系统)。 | 基础设施层，支撑整个应用的运转。 |

**🔍 存在的耦合或可优化点：**
* **Models 与 Entities 的转换**：项目中同时存在 `models/` (DB模型) 和 `entities/` (业务实体)，如果在 `services/` 层中到处写转换逻辑会导致臃肿。建议在 `repositories/` 层内部完成 Model 到 Entity 的转换，Service 层只拿 Entity。
* **Clients 和 Repositories 边界**：`clients/` 负责连接管理，`repositories/` 负责数据操作，目前拆分得很好，但需要注意确保 `services` 层不要越过 `repositories` 直接调用 `clients`。

---

### 2. 核心过程链梳理 (Data/Execution Flow)

以用户发起一次 **“自然语言查询数据 (Text-to-SQL)”** 为例，系统的数据流向如下：

1.  **启动阶段 (Bootstrapping)**
    * `main.py` 启动 -> 触发 `app/core/lifespan.py`。
    * `lifespan.py` 初始化基础资源：加载配置(`app/conf/config_loader.py`) -> 初始化各类 Client 连接池（MySQL, Qdrant, ES, LLM Embedding）。
2.  **API 接收阶段 (Ingress)**
    * 用户 HTTP 请求 -> `app/api/routers/query_router.py` 命中接口。
    * 请求体被传递给 `app/api/schemas/query_schema.py` 进行 Pydantic 字段级校验。
    * 通过 `dependencies.py` 注入所需的 `QueryService` 实例。
3.  **业务调度阶段 (Service Orchestration)**
    * Router 调用 `app/services/query_service.py`。
    * Service 准备全局上下文（`app/core/context.py`）并初始化 Agent 状态机（`app/agent/state.py`）。
4.  **Agent 推理执行流 (The Brain Flow)**
    * `query_service` 唤起 `app/agent/graph.py` 中的执行图，数据进入 `nodes/` 构成的流水线：
        * **节点1 (提取):** `extract_keywords.py` - 利用 LLM 从用户问句中提取关键业务词汇。
        * **节点2 (召回):** `recall_column.py`, `recall_metric.py` - 根据关键词，调用 `app/repositories/` 从 Qdrant (向量) 和 ES (关键字) 中召回可能用到的表名、列名和指标定义。
        * **节点3 (过滤与合并):** `filter_table.py`, `merge_retrieved_info.py` - 对召回的 Schema 信息进行筛选组合，形成最终的 Prompt 上下文。
        * **节点4 (生成):** `generate_sql.py` - 读取 `prompts/generate_sql.prompt`，结合 Schema 上下文，调用 LLM 生成 SQL 语句。
        * **节点5 (校验与修正):** `validate_sql.py` 检查 SQL 合法性，若有错则流转到 `correct_sql.py` 让 LLM 进行自我修正。
        * **节点6 (执行):** `execute_sql.py` - 调用 MySQL 仓储执行生成的 SQL。
5.  **返回阶段 (Egress)**
    * Node 执行完毕，Graph 返回最终结果给 `QueryService`。
    * Router 将结果包装为标准的 HTTP Response 返回给用户。

---

### 3. 未来项目标准规范模板 (Standard Project Layout)

基于你当前项目的优秀实践，我为你提炼了一套**现代 Python 后端项目（特别是 AI/Web 复合型项目）的标准目录骨架**：

```text
my_awesome_project/
├── .env.example             # 环境变量示例文件
├── pyproject.toml           # 依赖与项目元数据 (推荐使用 uv 或 poetry)
├── README.md                # 项目说明文档
├── configs/                 # 静态配置目录
│   └── app_config.yaml      # YAML 配置文件
├── scripts/                 # 运维/开发辅助脚本 (如数据库迁移、初始化脚本)
├── tests/                   # 单元测试与集成测试
│   ├── conftest.py          # Pytest 共享夹具
│   ├── api/                 # API 层测试
│   └── services/            # 业务逻辑测试
└── src/                     # 源码核心目录 (使用 src 布局解决包导入路径问题)
    ├── main.py              # FastAPI 应用入口
    ├── core/                # 全局核心设施 (框架无关)
    │   ├── config.py        # 环境变量解析 (Pydantic BaseSettings)
    │   ├── exceptions.py    # 全局自定义异常
    │   ├── logging.py       # 日志配置
    │   └── security.py      # 鉴权与加密工具
    ├── api/                 # API 接口层
    │   ├── dependencies.py  # 依赖注入 (Auth, DB session 等)
    │   ├── routers/         # 路由分发
    │   └── schemas/         # API 请求与响应模型 (Pydantic DTOs)
    ├── services/            # 业务逻辑层
    │   └── user_service.py  # 包含纯粹的业务规则和流程编排
    ├── infrastructure/      # 基础设施与数据层 (等同于当前项目的 repositories/clients)
    │   ├── database/        # 关系型数据库相关 (连接池、Migrations)
    │   ├── cache/           # Redis/Memory Cache
    │   ├── llm/             # 外部 LLM API 客户端封装
    │   └── repositories/    # 数据访问层实现
    └── domain/              # 领域模型层 (业务核心)
        ├── models.py        # ORM 数据库映射模型
        └── entities.py      # 内存中流转的业务实体类
```

#### 💡 架构保持规范的 3 条建议：

1.  **坚守“依赖倒置”原则 (Dependency Rule)**：
    * 外层（API、Infrastructure）可以依赖内层（Services、Domain），但内层**绝对不能**依赖外层。例如：`services` 层中不应该出现 HTTP Request 的对象，也不应该直接 import FastAPI 的模块；它只处理纯 Python 的实体和逻辑。
2.  **严格区分 DTO 与 ORM 模型 (Data Transfer Object vs ORM)**：
    * 永远不要把 SQLAlchemy 的 Model 直接通过 API 返回给前端，也不要直接用 Pydantic API Schema 去操作数据库。必须在 API 层或 Repository 层进行转换。这能保证当数据库结构变动时，API 接口契约不会被意外破坏。
3.  **Prompt 资源化与版本化 (Treat Prompts as Assets)**：
    * 当前项目将 `prompts/` 单独拿出来的做法非常棒。在新项目中，进一步建议将 Prompt 视为“配置文件”或“静态资源”，甚至在复杂项目中将其存入数据库或配置中心（如 Apollo/Nacos），这样可以在不重新部署代码的情况下热更新 AI 提示词。