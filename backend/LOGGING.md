# 日志系统与 AI Harness 维护计划

状态：源码实现及授权后的离线校验已完成，详细用例与结果见 [LOGGING-VALIDATION.md](LOGGING-VALIDATION.md)。范围为统一后端及步骤状态展示，不改业务实体、认证权限、知识入库开关或现有客服写入限制。

## 目标与取舍

保留标准库 logging，增加 structlog 统一格式、请求/任务关联和脱敏；由 Docker 轮转 stdout/stderr。复用现有任务、事件和检查点，不增加日志数据库、消息队列或追踪服务器。

Harness 覆盖问数、知识问答、客服三个真实执行器，记录模型 usage、外部推理和步骤耗时，提供可配置预算。LangSmith 默认关闭，显式启用时隐藏输入、输出和非白名单元数据。追踪不可用不改变业务执行结果。

## 实施步骤

- [x] 统一日志：新增 `core/logging.py`，接入 API、Worker、入库和问数索引入口；保留第三方标准库日志兼容。
- [x] 请求关联：新增纯 ASGI 中间件，生成/校验 `X-Request-ID`，只记录路由模板，屏蔽请求体、查询字符串和 Uvicorn 原始访问日志。
- [x] 执行上下文：在 Worker 绑定任务、会话、执行次数与执行实例，子任务继承上下文，退出时恢复。
- [x] AI Harness：集中模型工厂，采集逻辑调用次数、已报告 usage、提示词版本与调用耗时；支持可选任务时限与 Token 预算。
- [x] 真实进度：消费问数图自定义流，向现有事件表写入 `progress`；写入必须检查租约和 attempt，异常不能报告成功。
- [x] 外部调用：记录 embedding/rerank 的模型、批量大小、耗时及状态；记录知识检索和重排降级，不记录资料正文。
- [x] 维护入口：增加本地日志摘要工具，输出脱敏的故障定位材料供开发 Agent 使用。
- [x] 容量与文档：应用容器增加日志轮转，补充配置示例、诊断操作和效果改进流程。
- [x] 首次实现阶段仅做源码、差异、语法与配置审查；随后在用户明确授权下补充并执行日志专项和后端回归，未执行知识导入。

源码与配置交付、离线测试和实际部署分别记录。前端 `vue-tsc --noEmit` 与 Vite 构建、主/本地 Compose 的 `config --quiet` 均已通过；真实数据库、供应商及云端追踪是否完成验收，以对应运行态证据为准。

## 配置契约

| 配置 | 默认值 | 含义 |
| --- | --- | --- |
| `LOG_LEVEL` | `INFO` | 应用日志级别 |
| `LOG_FORMAT` | `json` | `json` 或开发用 `console` |
| `AI_MAX_MODEL_CALLS` | `12` | 单次 capability 执行的模型逻辑调用上限；`0` 关闭 |
| `AI_MAX_TOTAL_TOKENS` | `0` | 已报告总 Token 达到上限后阻止下一次模型调用；`0` 关闭 |
| `AI_RUN_TIMEOUT_SECONDS` | `0` | capability 总时限；`0` 保持原有时限策略 |
| `AI_TRACING_ENABLED` | `false` | 是否启用脱敏的 LangSmith 追踪 |
| `AI_TRACE_PROJECT` | `zhanggui` | 显式启用追踪时使用的项目 |

不自动切换模型、不增加评审模型、不增加额外重试。SDK 内部重试与租约接管不等同于逻辑模型调用次数；不把租约时长当作任务 deadline。

## 关联与数据边界

- HTTP 请求使用 `request_id`；异步任务使用既有 `run_id`。API 和 Worker 通过 `run_id` 关联，不假定 ContextVar 可以跨进程传播。
- 每次领取任务生成新的 `execution_id`，同时记录 `attempt`，防止把租约接管后的执行混为一次。
- 模型与外部调用使用独立 `span_id`；SDK 的调用 UUID 与业务 `run_id` 分开。
- 应用日志只接受已知观测字段；模型提示词、回复、文档、SQL、数据行、手机号、地址、凭据和请求体不进入新增日志。
- 异常保留类型、错误码和调用位置，省略异常原文及局部变量，避免数据库异常泄露 SQL/参数。
- Token 未报告时保留未知信息，摘要区分“已报告合计”和“所有调用合计”；不计算未经价格表支持的费用。
- 任务生命周期仍由现有数据库事务决定。模型调用成功、执行器返回、任务持久化完成是不同事件。

## 使用与维护

安装/更新应用依赖后，API、Worker 和入库进程自动使用统一日志配置；不需要单独部署日志服务。容器内不另写共享日志文件。

```powershell
New-Item -ItemType Directory -Force .deploy | Out-Null
docker compose --env-file .env.docker logs --no-color --no-log-prefix --tail 2000 api worker | Set-Content -Encoding utf8 .deploy/platform-logs.jsonl
backend/.venv/Scripts/python.exe scripts/summarize-ai-logs.py .deploy/platform-logs.jsonl
backend/.venv/Scripts/python.exe scripts/summarize-ai-logs.py .deploy/platform-logs.jsonl --run-id <任务编号>
```

以上命令在仓库根目录运行。使用 `docker-compose.local.yml` 的本地模式时，将采集命令改为 `docker compose --env-file .env -f docker-compose.local.yml logs --no-color --no-log-prefix --tail 2000 api worker`，输出仍保存到相同快照文件。

日志快照保存在已忽略的 `.deploy/`。摘要仅处理本地文件，不上传、不调用模型、不启动服务；适合将摘要交给开发 Agent 定位源码。摘要代表输入快照，不能作为全量任务成功率或业务验收。

Docker 轮转按容量保留，不按日期保留。应用服务使用 `local` 驱动，每文件 `10m`、保留 `3` 个文件。Compose 修改只有在对应容器重建后生效；本机应用更新重建前端、API 和 Worker，入库仍需显式选择。基础设施和网关沿用各自既有配置。

本机前端 Nginx 的访问日志使用 JSON，仅记录方法、状态、耗时和请求 ID，不记录 URI、查询参数或请求体；API 代理请求使用上游返回的请求 ID 关联。前端容器也显式配置 `local` 驱动和相同容量上限。Nginx 自身错误日志仍用于代理/进程诊断，与访问日志区分。

如需 LangSmith，显式设置 `AI_TRACING_ENABLED=true` 并通过运行环境提供标准 `LANGSMITH_API_KEY` 等配置。默认不会因为外部已有 `LANGSMITH_TRACING` 而自行上传。上传前再次按白名单过滤 run 字段，清空输入输出、剔除附件和序列化对象，将错误原文替换为固定分类；仅保留任务关联、attempt、提示词版本和节点等元数据。云端可查看调用关系和耗时，但不能查看完整 Prompt 或回放业务输入。停用后恢复纯本地观测。

日志事件名称使用稳定标识，旧的自由文本消息会归一为 `application.message` 或 `dependency.message`，不输出原文；维护信息以模块、错误码、异常类型和源码位置为准。

## 效果改进与后续工作

维护时按 `run_id` 收集错误码、失败步骤、模型调用次数、已报告 Token、耗时和重排降级情况，再定位源码。每次只调整一个提示词、检索策略或模型配置，并记录版本与原因。

当前只建设观测与执行边界，不宣称模型准确率提高。问数重复扩词、引用与结论一致性、小规模效果基线属于后续任务；获得明确授权后再建设和运行评估。日志不能代替 SQL 只读权限、检查点 fencing、客服业务约束或真实业务验收。

## 依据

- [structlog 标准库集成](https://www.structlog.org/en/stable/standard-library.html)
- [Docker 日志轮转](https://docs.docker.com/engine/logging/configure/)
- [LangGraph 观测与脱敏](https://docs.langchain.com/oss/python/langgraph/observability)
- [LangSmith 隐藏输入输出](https://docs.langchain.com/langsmith/mask-inputs-outputs)
- [DeepAgents 执行限制](https://docs.langchain.com/oss/python/deepagents/fault-tolerance)
