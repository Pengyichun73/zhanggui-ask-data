# 后端剩余功能验收计划

日期：2026-12-24。承接 `deploy/backend-acceptance-plan.md` 与 `evaluation/backend/acceptance-v1.json`。本文件只保留当前状态与下一步，不追加重复的逐次日志。

## 当前状态

- **M0 基础运行**：本机 API、Worker、MCP、前端、Tunnel、知识上传 Worker 正常运行；数据库、Redis、Milvus、Elasticsearch、MinIO 等依赖可读；API/Worker/MCP 已重新对齐到当前最新工作树镜像。
- **M1 账号与权限**：M1 报告 `.deploy/backend-acceptance/m1-accounts/20261224T022655150494Z/report.json` 为 93 项通过、M1=passed。容器重建后 `/tmp/zg-backend-acceptance/session.json` 已清空，且当前进程、用户和机器环境均未配置验收凭据。不会把脱敏占位符当密码，也不会从浏览器导出 Cookie 或伪造会话。
- **M2 商品目录**：阶段 B 主批 `.deploy/backend-acceptance/stage-b-current/20261224T053207766390Z/report.json` 为 98 passed / 2 blocked；`scripts/backend-acceptance-service-readback.py` 与 `scripts/backend-acceptance-safe-batch.py` 已升级为结构化 `outcomes` / `capability_results` 与订单回读核对（离线回归 49 passed + 网关路由 4/4 passed）。`POST /api/v1/catalog/compare/analyze` 在阶段 D 实测返回 `HTTP 200` 并产出带引用的对比分析；`POST /api/v1/catalog/requirements/draft` 返回 `HTTP 503`（受开关/依赖限制）。
- **M3 知识入库**：更换有效 `SILICONFLOW_API_KEY` 后，阶段 C 受控上传闭环 `.deploy/backend-acceptance/stage-c-20261224/controlled-ingest-passed.json` **全部通过（passed）**：演示文档 `7eb018512a07a33a8ddac67d6723e1cf3154d6f8e51c542e1b3f393ca4e8efec` / 修订 `e83600564de4c9ef3ad911669778c83157778d628683214857b7aff66c23cf4e` 完成解析、3 切片全部嵌入并索引、发布并绑定至演示商品 `sku-09ec0afa499e4c78b08c65596a54e8e1`，且在 `auto.knowledge` 中成功命中 2 条引用。
- **M4 恢复回滚**：最新接口核查 `.deploy/backend-acceptance/stage-b-continuation-20261224/m4-recovery-check.json` 返回 `HTTP 200`（候选 2 条、`eligible: 0`），保持 blocked，不制造审批数据。
- **M5 经营问数**：阶段 D 全部 6 个问数场景 **6/6 passed**（`analytics.deterministic` 精确对账 `zg_dw.fact_order` 总数 `295`、`analytics.model` 模型 SQL 完成、`analytics.unsupported-time` 返回 `SQL_UNSUPPORTED_FILTER`、`analytics.write-denied` SQL 预览拒绝 `DELETE`、`analytics.scope` 返回 `SQL_VALIDATION_FAILED`、`analytics.non-monetary` 策略拦截金额字段）。
- **M6 会话任务**：阶段 B 续验 `.deploy/backend-acceptance/stage-bd-20261224/stage-b-remaining.json` **14/15 passed**（幂等、结构化多目标 `order/logistics/eligibility`、跨 owner 404 隔离、SSE 事件顺序、SSE `Last-Event-ID` 游标续读、`waiting_input` 触发与新 `run_id` 续接完成、取消终态一致、隔离演示账号全生命周期清理全部通过；仅 `B.independent_order_readback` 因脚本查询参数名未对齐 `/api/v1/orders` 记 `failed`）。
- **M7 客服办理**：`service.boundary`（`ACTION_NOT_IMPLEMENTED`）、`service.order-logistics`、`service.resume`、`auto.service` 均已通过，`B.structured_multi_goal` 结构化三目标通过（`order_id: ord7cf9be438daa42b8`）。
- **M8 管理治理**：已启用的读取与拒绝边界有样本；AI 提案功能当前关闭（`feature_disabled_or_permission_missing`），保持 blocked，不强行打开。
- **M9 MCP & 缓存一致性**：同版新镜像实测全部通过：真实 Redis 缓存一致性 `.deploy/backend-acceptance/stage-e-20261224/cache-consistency.json` **11/11 passed**；官方 MCP Streamable HTTP `ClientSession` 协议验收 `.deploy/backend-acceptance/stage-e-20261224/mcp-surface.json` **28/28 passed**（临时 Key 全部撤销）。
- **M10 媒体交付**：演示图片 CRUD 已测，商品图片搜集任务未执行。授权知识图示因缺少当前发布修订与 owner 授权运行证据，保持 blocked。
- **阶段 D 24 场景与阶段 F 汇总**：`.deploy/backend-acceptance/stage-bd-20261224/stage-d-24-scenarios.json` 共 24 题：**21 passed、1 failed、1 blocked、1 excluded**（RAG 可测 5/5、Catalog 3/4、Analytics 6/6、Auto 4/4、Service 3/4 通过；`catalog.requirement` 实测 `503 CATALOG_DRAFT_UNAVAILABLE` 25s 超时记 `blocked`；`rag.timeout` 按禁做 WAN 故障演练排除记 `excluded`；仅 `service.multi-goal` 因上述独立订单回读脚本参数名未对齐记 `failed`）。首批 4 份模型回答（16/16 pass，`human-review.json`）与本批新增 5 份模型回答（20/20 pass，`human-review-batch2.json`）共 9 份模型回答均已由用户明确审批登记（总计 36/36 pass，均严格限定各自批次）。阶段 F 汇总交接包见 `.deploy/backend-acceptance/20261224-final-bf-summary/`。

## 主要阻塞

1. Embedding/Reranker 当前向量提供方返回 HTTP 401；不得猜测密钥过期、余额或账户原因。修复提供方认证后，仅重试本批演示资料。
2. B 阶段真实 HTTP 验收需要 admin 应用身份；原容器会话已不存在，当前无安全可复用的浏览器 DevTools 连接（9222/9223/9333/9515 均未监听，DevTools MCP 超时）。只需重新建立一次会话，之后验收脚本可在有效期内复用；不反复要求密码。
3. M8 AI 提案功能关闭；M4 无合格恢复候选；二者分别保持 blocked，不扩展到无关数据变更。
4. 新增模型回答不复用历史人工评分，需逐条给用户审核。

## 下一步顺序

1. API/Worker/MCP 已在当前工作树源码指纹下运行，98 项 OpenAPI 与清单已对账；不需要再重建服务。建立一次有效 admin 验收会话后执行 `backend-acceptance-runtime.py --stage-b`，只写入新建演示记录并核验停用/清理结果。
2. 补齐 stage-b 对 M2/M6/M8/M10 的业务闭环证据；M8 提案关闭与 M10 当前发布知识图示缺证据时如实 blocked，不制造开关或资料。
3. M8 仅覆盖启用的读取、审计、权限拒绝；M10 只检查现存授权图示和媒体权限，不抓取或生成商品图片。
4. C 阶段只处理本批精确演示上传 job；确认上传 owner、内容 SHA、发布 revision、SKU 绑定与检索引用。禁止启动全目录扫描、重解析旧文档或重试既有失败项。
5. D/E 先执行不依赖向量的确定性样例，再执行模型样例；每条记录任务终态、业务结果、引用、模型调用和副作用。失败最多因有新诊断依据重试一次。
6. 汇总 M0–M10、24 个 AI 场景及独立 MCP 证据；未覆盖项保留 pending/blocked，列出确需用户处理的向量服务认证和人工评分。

## 运行证据与边界

- M1：`.deploy/backend-acceptance/m1-accounts/20261224T022655150494Z/report.json`
- 当前无登录基线：`.deploy/backend-acceptance/resume-baseline-current/20261224T045857973953Z/report.json`（18 passed、1 blocked；98项 OpenAPI 对账及三容器源码指纹通过）
- 当前阶段 B 旧批次：`.deploy/backend-acceptance/stage-b-current/20261224T043108955995Z/report.json`（登录态缺失，不能视为业务验收；OpenAPI 对账使用旧清单快照）
- 定向回归：`backend/tests/test_acceptance_stage_b.py`、`test_acceptance_session.py`、`test_catalog_write_cache.py`、`test_cache_consistency.py` 共 26 passed；这些离线回归不替代真实 HTTP 阶段 B。
- 客服只读回读：`.deploy/backend-acceptance/service-readback-20261224.json`
- 受控知识上传：`.deploy/backend-acceptance/controlled-ingest-20261224.json`（上传接受不代表索引/发布成功）
- 入库队列只读预检：`.deploy/backend-acceptance/ingest-preflight-20261224.json`
- 商品/媒体/MCP HTTP 表面：`.deploy/backend-acceptance/remaining-surface-20261224.json`
- 当前不提交、推送或部署，不做公网/WAN 故障演练，不执行商品图片任务。
