# 日志系统校验计划与结果

## 范围与执行边界

本轮已获明确测试授权。使用合成输入、进程内 ASGI、LangChain 离线模型和 HTTP MockTransport，运行日志专项及已有后端回归；不使用真实业务数据，不连接业务数据库，不调用付费模型，不启用知识导入，不启动或部署服务。

测试结果证明相应用例覆盖的行为，不等同于线上日志轮转、真实数据库并发、供应商 Token 准确性或云端追踪验收。

## 用例矩阵

| 模块 | 必须校验的行为 | 证据 |
| --- | --- | --- |
| 日志出口 | 标准 logging/structlog 均输出单行 JSON；级别、UTC、模块与角色正确；重复初始化不重复输出 | `tests/logging/test_logging_core.py` |
| 数据边界 | 凭据与非白名单字段不输出；异常链只保留类型及源码位置；NaN/Infinity 不破坏 JSON | 同上 |
| 并发上下文 | 并发任务、子任务继承与异常退出均不串号，退出恢复原上下文 | 同上及 Harness 用例 |
| HTTP | 请求 ID 校验与回传、路由模板、查询/请求体隐藏、404/500、流中断和取消、非 HTTP 透传 | `tests/logging/test_logging_http.py` |
| AI 执行 | 真正经 SDK 回调执行离线模型；调用次数与 Token、未知 usage、模型/提示词版本、预算、超时及取消 | `tests/logging/test_logging_harness.py` |
| 可选追踪 | 默认关闭覆盖外部 tracing 环境；初始化/关闭/上下文失败不破坏任务；上传白名单隐藏输入输出及错误原文 | 同上 |
| 主链路 | 真实问数图消费自定义流，Worker 正确结束；异常步骤不成功；进度写入经过租约与序列校验 | `tests/logging/test_logging_integration.py` |
| 外部推理 | MockTransport 模拟 embedding/rerank 成功、HTTP 失败及响应格式错误；日志不含付费请求正文 | 同上 |
| 诊断摘要 | 损坏行、筛选、执行次数、重复摘要、未知 Token、异常位置、恶意额外字段及 CLI 退出码 | `tests/logging/test_logging_summary.py` |
| 配置 | 两种 Compose 应用服务继承容量轮转，配置可解析；前端失败步骤有独立展示 | 配置检查与前端构建 |

## 初始基线

2026-12-03：原有后端测试 `204 passed, 1 failed, 1 skipped`。失败为 `test_unavailable_capability_is_still_explicit`：日志上下文在可用性判断前强制读取缺失的 `session_id`。真实 MySQL 集成用例保持跳过。

## 离线校验结果

2026-12-03 最终回归：**315 passed、1 skipped**，其中新增日志专项 **110 项全部通过**。跳过项为需要显式连接真实 MySQL 的集成用例。7 个警告均来自既有 `datetime.utcnow()` 用法，没有修改无关日期逻辑。

| 专项 | 用例数 |
| --- | ---: |
| 结构化日志、脱敏、并发上下文和异常组 | 26 |
| Harness、SDK 回调、预算、取消和可选追踪 | 36 |
| HTTP 请求关联、错误、CORS 和流中断 | 12 |
| 问数/知识主链路、租约与外部推理 | 15 |
| 公共模型工厂 | 5 |
| 本地摘要及 CLI | 14 |
| 两种 Compose 轮转配置 | 2 |

覆盖率统计开启分支及 Python 子进程采集，仅针对以下五个日志相关文件，不代表整个后端覆盖率：

| 文件 | 语句与分支综合覆盖率 |
| --- | ---: |
| `api/middleware.py` | 100.00% |
| `core/logging.py` | 98.41% |
| `orchestration/harness.py` | 95.26% |
| `orchestration/models.py` | 100.00% |
| `scripts/summarize-ai-logs.py` | 90.76% |
| 合计 | **95.19%** |

前端类型检查与 Vite 构建、主/本地 Compose 解析、差异空白检查均通过。前端编译不等同于浏览器交互验收。

## 发现并修复的问题

1. 日志绑定提前读取 `session_id`，破坏未注册能力的原有失败路径；观测字段改为可选读取。
2. 未捕获 HTTP 异常的 500 响应缺少请求 ID 和关联错误日志；新增安全错误响应，已发送响应头的流只记录中断，不重复发送响应头；CORS 保留在外层。
3. 可选追踪上下文进入或退出异常会影响业务；现在降级为本地执行，并保留原业务结果或异常。
4. 非字符串 progress 状态在集合判断时抛错；现在忽略不合法事件，不让观测输入破坏执行。
5. 摘要中的畸形 `outcome` 导致崩溃；现在校验类型并忽略非法值。
6. Windows CLI 的参数错误与文件错误使用系统编码，导致 UTF-8 调用方读取失败；现在在参数解析前统一 stdout/stderr 编码。
7. Worker 的 `ExceptionGroup` 丢失子任务错误类型与位置；现在在日志和摘要中保留有界子异常信息，不记录错误原文或局部变量。

上述问题均先由用例复现，再修复并回归。初轮另外存在三处测试夹具问题（stdout 捕获及 Worker 上下文形状），已修正，不计入产品缺陷数量。

## 部署前运行态快照

本轮检查时，本机 API/Worker 正在运行旧镜像：两者均缺少 `core/logging.py` 和 structlog，日志驱动为 `json-file` 且容器配置无轮转参数。对本机 API 发出的唯一合成 404 请求未返回 `X-Request-ID`，也未发现该请求对应的结构化事件。这证明源码校验通过时，新实现尚未进入运行容器。

用户随后已授权推送、部署和部署后测试。部署后的镜像版本、源码一致性和运行态测试另行记录，不能将上述部署前快照当成部署后的结论。

## 复现与证据

从仓库根目录运行；数据库集成测试显式关闭，环境值在结束时恢复：

```powershell
$previousIntegrationFlag = $env:RUN_SERVICE_MYSQL_INTEGRATION
try {
    $env:RUN_SERVICE_MYSQL_INTEGRATION = '0'
    & backend/.venv/Scripts/python.exe -m coverage run --rcfile=backend/logging.coveragerc --data-file=.deploy/logging-verified.coverage -m pytest -c backend/pytest.ini backend/tests -q --tb=short --junitxml=.deploy/logging-regression.xml
    if ($LASTEXITCODE -ne 0) { throw '后端回归未通过。' }
    & backend/.venv/Scripts/python.exe -m coverage combine --rcfile=backend/logging.coveragerc --data-file=.deploy/logging-verified.coverage
    & backend/.venv/Scripts/python.exe -m coverage report --rcfile=backend/logging.coveragerc --data-file=.deploy/logging-verified.coverage -m
} finally {
    if ($null -eq $previousIntegrationFlag) { Remove-Item Env:RUN_SERVICE_MYSQL_INTEGRATION -ErrorAction SilentlyContinue }
    else { $env:RUN_SERVICE_MYSQL_INTEGRATION = $previousIntegrationFlag }
}
```

本地证据：`.deploy/logging-baseline.xml`、`.deploy/logging-initial.xml`、`.deploy/logging-boundary-red.xml`、`.deploy/logging-regression.xml`、`.deploy/logging-coverage.json`。报告只包含合成测试与代码覆盖信息；这些运行产物不提交 Git。

未证明的范围：真实 MySQL 事务并发、实际磁盘轮转保留、真实供应商 usage 与费用、LangSmith 服务端接收、浏览器中的完整业务交互。离线模型不能作为业务答案准确率证明。
