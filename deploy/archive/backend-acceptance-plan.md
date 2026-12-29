# 后端模块划分与功能验收

## 2026-12-24 最新续验入口

当前进度以 `backend-acceptance-next-plan.md` 最新逐批证据为准，以下早期阻塞为历史记录：M1 已在 `m1-accounts/20261224T022655150494Z/report.json` 完成 93 passed。B 最新主批 98 passed、2 blocked，另有规格治理 11 passed；C 受控上传在向量服务 HTTP 401 处失败，未发布；D 最新确定性问数与未支持时间条件两题通过（24 题中的 2 题）；E 独立 Redis 客户端恢复 11 passed。主会话已从浏览器正常登录态复用并保存，后续不要求逐批输入密码。上述有限证据不表示 B–F 整体通过。

后续执行见 [后端剩余功能验收实施计划](backend-acceptance-next-plan.md)。最新 M1 批次登录成功，头像上传因存储策略缺少 `avatars/*` 权限返回 500；已追加该路径读写删除权限并验证随机头像写入、回读及清理。云端 Redis 原为停止状态，已启动并从 API 容器 PING 成功。原失败报告保留，M1 完整 HTTP 生命周期仍需重新交互验收，不提前标记 passed。

## 基线与范围

以 Git 提交、工作树源码摘要和实际容器源码共同绑定验收。HTTP 清单从源码生成；运行 OpenAPI 独立对照，固定数量仅为基线，不是运行证据。首次检查将 cf7805c 的 HTTP 操作计为 93；真实 OpenAPI 对照发现遗漏 api_route 注册的原件 GET/HEAD，纠正为 95 个 HTTP 操作、15 个 MCP 工具、2 个资源、3 个模板、24 个 AI 场景。M3 包含 14 个操作。

沿用 FastAPI、Worker、独立 MCP 和知识入库进程，不拆微服务，不增加业务接口。先本机真实闭环，再检查公网接口兼容；本计划不发布公网，不进行 WAN 故障演练，不提交推送。

## 模块与依赖

| 模块 | 职责 | 必须具备的证据 |
| --- | --- | --- |
| M0 基础运行 | API、Worker、隧道、MCP、数据库与存储 | 实际连接读取、字段和迁移、配置开关、源码绑定 |
| M1 账号权限 | 登录、会话、密码、资料、头像、超管账号管理 | 真实 HTTP 身份、普通用户拒绝、超管操作、头像闭环 |
| M2 商品目录 | 筛选、规格、需求识别、资料绑定与图库 | 真实商品快照、写入回读、失效缓存与动态对比属性 |
| M3 知识资料 | 上传、预检、解析、索引、发布、治理与问答 | 当前修订、商品绑定、引用与无资料拒答 |
| M4 文档恢复 | 候选、预览、确认、执行 | 真实候选与回滚；无候选记 blocked，不制造候选 |
| M5 问数 | 元数据、SQL、确定性与模型路径 | 独立参考查询、只读和未支持过滤拒绝 |
| M6 会话任务 | 创建、领取、续租、SSE、取消、补充输入 | 幂等、owner 隔离、事件续读、终态一致 |
| M7 客服 | case 与订单、物流、售后咨询 | 本人范围、多目标、续接、越权和写入拒绝 |
| M8 管理治理 | 权限、审计、业务读取、AI 提案 | 确认前不落地、版本冲突、重复请求与权限变更 |
| M9 MCP | HTTP 控制台、独立协议、Key、工具、资源、模板 | 官方 ClientSession、Scope、owner、撤销和审计 |
| M10 媒体 | 商品封面、知识图示 | 授权、内容类型、缓存、缺失与失效 |

```mermaid
flowchart TD
  Client[HTTP 客户端] --> API[FastAPI 认证与路由]
  Agent[MCP 客户端] --> MCP[独立 MCP 身份与 Scope]
  API --> Direct[账号 目录 管理 资料同步服务]
  API --> Tasks[MySQL 会话 任务 交互 事件]
  MCP --> Direct
  MCP --> Tasks
  Tasks --> Worker[Worker 领取与续租]
  Worker --> Router[能力注册与自动路由]
  Router --> RAG[商品咨询与 RAG]
  Router --> SQL[只读问数]
  Router --> Service[客服流程]
  RAG --> Retrieval[Milvus Embedding Reranker LLM]
  SQL --> DW[Meta 与 DW 独立连接池]
  Service --> Customer[客服业务库]
  Worker --> Tasks
  Tasks --> Delivery[SSE 结果 续接 取消]
  Ingestion[知识上传与入库进程] --> Published[解析 索引 发布修订]
  Published --> Retrieval
  Direct --> Store[MySQL MinIO]
  API --> Cache[Redis 与内存回退]
```

Redis 是缓存，任务队列由平台库驱动。知识问答与上传分开验收。HTTP 控制台不能替代 MCP 协议验收，健康检查不能替代依赖连通。

## 执行顺序

1. M0：恢复现有 Docker，引擎就绪后仅启动本项目已有容器；记录实际端口、镜像、运行源码、真实依赖和迁移。不得读取或输出完整敏感配置。
2. M1 → M2 → M6 基础 → M8 → M10：先确定性业务闭环。已有业务只读；写入使用标识清楚的演示记录，保留可复用案例；不停用原有用户，不覆盖原商品或解绑原资料。
3. M3 → M5 → M7 → 自动路由：24 场景串行，每场景最多两次，分别记录提供方请求数。人工分数默认空，不能自动继承历史 pass。
4. M9：官方 MCP 客户端运行工具、资源、模板与凭据生命周期，再核对 HTTP 控制台。最后静态检查公网白名单、上传边界和 Cookie 契约。

## 使用入口与证据

在项目根目录执行，使用已安装的后端 Python 环境：

```powershell
& .\backend\.venv\Scripts\python.exe .\scripts\backend-acceptance-inventory.py
& .\backend\.venv\Scripts\python.exe .\scripts\backend-acceptance-runtime.py --output .deploy/backend-acceptance/current
```

清单已存在时生成器默认拒绝覆盖；需要重新生成时指定其他输出路径，或明确使用 --force。运行器创建独立批次报告，不把源码清单修改成通过。

认证验收读取进程环境中的 BACKEND_ACCEPTANCE_USERNAME、BACKEND_ACCEPTANCE_PASSWORD，口令不接受命令行参数、不写报告。未提供时记 blocked，不利用数据库伪造登录态或关闭认证。内部 HTTP 仅用于本机隔离检查；公网安全 Cookie 的浏览器行为另行验收。

运行器的 --container 默认 zhanggui-offline-api-1；通过容器配置读取实际连接，不使用宿主机 DSN。报告输出脱敏状态、OpenAPI 差异、数据库结构、只读商品与资料样例、配置开关、容器源码摘要、认证与端点读取证据。内部基线读取和真实 HTTP 验收明确分层。

自动化单元和契约检查必须另附 pytest/JUnit 与网关测试证据；它们不使整个业务模块 passed。新模型答案按事实正确性、证据支持、范围正确性、拒答边界四项人工复核。

## 状态与前端交接

仅使用 pending、running、passed、failed、blocked、excluded。失败和阻塞保留原因；关闭功能不能计通过。全部适用成功、无效参数、权限拒绝和业务闭环证据齐备，才将模块置为 passed。

每个模块交接需附：真实接口及角色、请求和响应样例、错误码与错误状态、任务轮询/SSE 和 waiting_input 处理、样例商品和资料修订、已知限制、演示写入清单。不得向前端交付虚构成功响应。

当前已确认修复点：登记 MCP 审计迁移；头像 multipart 上限预留有界表单开销，后端图片仍限制 2 MiB。缓存断连、恢复、失效与同请求合并须定向回归。最新运行结果见 .deploy/backend-acceptance 下批次，不复用 12 月 22 日通过记录。

## 2026-12-23 本轮执行进度

本轮未完成全后端验收，不能出具“已启用后端功能全部闭环”的结论。

| 阶段 | 状态 | 实际进度与剩余项 |
| --- | --- | --- |
| 运行基线 | blocked | API、Worker、MCP、SSH 隧道已启动；四数据库、Milvus、MinIO、ES 实读可用，95 个 OpenAPI 操作一致；Redis 转发及真实应用登录仍阻塞 |
| 确定性业务 | blocked | 离线回归通过，真实账号/头像/管理写入尚未执行；不得用机器凭据冒充应用登录 |
| 24 个 AI 场景 | pending | 题集已落盘；MCP 选定商品问答、对比、问数、客服续接提供有限运行证据，不等于 24 场景已全部执行 |
| MCP 与跨模块 | running | 新版 Resources、Prompts、Scope、撤销、过期及审计已通过协议检查；HTTP 控制台、全工具正向覆盖与跨模块业务闭环尚未收口 |

### 已修复并有离线回归的根因

- 迁移注册遗漏：将既有 `0012_mcp_audit_logs.sql` 纳入迁移入口。运行库已存在该表，没有再次盲目执行迁移。
- 头像边界：公网整个 multipart 请求上限为 2 MiB + 64 KiB；后端文件上限仍是 2 MiB。仅本地源码修改，未发布 Worker。
- 缓存一致性：Redis 不可用时失效不能遗留旧值；恢复先清本应用缓存命名空间，不清其他应用数据。失效后的新请求不再合并到旧的加载任务，旧任务完成也不能覆盖新缓存。
- 测试环境隔离：离线单元测试不读取真实业务 `.env`，清理继承的 Settings 环境变量；显式 MySQL 集成运行保留原有配置路径。未削弱业务认证以适配测试。

Redis 命名空间恢复清理以一致性优先，会带来冷缓存开销；真实 Redis 恢复、跨进程并发与缓存性能未通过有限替身测试自动推定成立。

### 当前阻塞与处理条件

1. **应用身份**：本轮进程没有 `BACKEND_ACCEPTANCE_USERNAME/PASSWORD`。Chrome DevTools 已尝试既有连接，但缺少可用的远程调试会话。需要合法的本次验收账号或可访问的已登录浏览器会话；不修改原账号口令、不伪造 Cookie、不关闭认证。
2. **Redis 转发**：服务器 Redis healthy，项目隧道用户 `zg-tunnel` 的 SSH key 白名单未包含 `127.0.0.1:6379`，隧道日志明确返回 `administratively prohibited`。需要授权为本项目实际使用的 key 增加这一条精确 `permitopen`，保留 `restrict`、强制命令和其他限制；本轮未放宽服务器规则。
3. **入库闭环**：OCR、知识扫描与上传 Worker 当前停用。缺少真实应用上传和受控演示文件前，不启动全目录扫描，避免消费原有资料或重复入库。
4. **恢复候选**：本轮尚未取得授权接口的候选回读，不沿用历史“0 候选”作为当前结论，也不制造恢复候选。
5. **人工评分**：本轮真实模型回答另存独立评分文件，四维初始为 `null`；历史全部 pass 不转填。

### 证据入口和前端交接

- `evaluation/backend/acceptance-v1.json`：95 个 HTTP 操作、15 个工具、2 个资源、3 个模板和 24 个 AI 场景；未执行项保持 pending。
- `.deploy/backend-acceptance/regression-final-complete.xml`：本轮 799 项离线回归通过；真实 MySQL 集成测试未包含在这一统计中。
- `.deploy/backend-acceptance/gateway-final.tap`：4 项网关路由检查通过；不是已发布公网证据。
- `.deploy/backend-acceptance/final-baseline/`：同版源码、真实依赖、实际 OpenAPI、角色前置条件与业务数据快照。
- `.deploy/backend-acceptance/cloud-runtime-final-20261223.json`：云端容器状态和项目 SSH key 选项，不含密钥内容。
- `scripts/backend-acceptance-summary.py`：从指定批次生成 `summary.json`、`human-review.json`、`mutations.json`、运行 `openapi.json` 和 `frontend-handoff.md`；不提升未经闭环的模块状态。
- `scripts/backend-acceptance-usage.py`：按本批跟踪任务 ID 和时间边界提取 Worker 的 LLM、Embedding、Reranker 观测事件，不记录请求正文或凭据，不把 started 等同于提供方计费确认。

前端只能使用交接的同版接口契约和真实样例；未验收的成功分支仍须等后端闭环。前端本轮保持停止，未执行商品图片任务，未提交、推送或发布公网。

### 最终批次索引

当前汇总以 `.deploy/backend-acceptance/20261223-authenticated-v5/summary.json` 为准；同目录提供 `openapi.json`、`frontend-handoff.md`、`human-review.json` 和 `mutations.json`。前一版汇总与失败测试记录均保留，不覆盖历史证据。

最终批次：基线 17 passed / 2 blocked；MCP 扩展协议 28/28；MCP AI 运行检查 33/33、契约 20/20；8 张既有业务表快照一致；本批临时凭据撤销、任务清理完成。既有其他 MCP Key 未撤销，waiting_input 数量为 8→8，活动任务为 0→0。

最终批次的提供方观测为 LLM 2 次、Embedding 3 次、Reranker 3 次，均有完成事件；按本批任务 ID 提取，不把缓存命中或模型候选数量当作真实网络请求次数。2 份新模型回答的 8 个评分项仍为空，填写 `.deploy/backend-acceptance/20261223-final-v2/human-review.json` 中各题的 `review`，允许 `pass / partial / fail / not_applicable`。

API、Worker、MCP 和提供方观测的源码摘要已核对一致。当前本机 API 为 `127.0.0.1:18080`，MCP 为 `127.0.0.1:18011/mcp`；端口由现有脚本动态选择，后续启动应读取实际绑定，不硬编码历史端口。这些结果只代表本机有限验收，不替代真实应用身份、公网链路或全部 24 个 AI 场景。

### 2026-12-23 Redis 授权与人工评分续验

本节覆盖上文旧批次中的 Redis 和评分待办，不追溯改写旧运行报告。

- 按本次明确授权核对项目隧道实际 Key 指纹与服务器 `zg-tunnel` 匹配，仅增加 `permitopen="127.0.0.1:6379"`。原有 `restrict`、强制命令、其他端口、公钥、owner 和 `0600` 权限保留，服务器保留原文件备份；没有修改全局 sshd、没有开放其他 Key。已重启项目隧道使新 SSH 连接生效。
- 真实 Redis 验收 11/11 通过：读写、实际存储、隔离客户端连接失败、内存回退、失效、恢复后不返回旧值、命名空间隔离、恢复读写与删除。只使用随机 `zg:acceptance:` 命名空间，临时 Key 已清理；未停止 Redis，未执行 FLUSHDB，未清业务缓存。该实验是客户端断连恢复，不外推为服务器重启或跨进程故障矩阵。
- 两份回答 `knowledge-submit-linked` 与 `knowledge-unbound-document` 按用户本轮明确审批登记 8/8 pass。汇总只通过显式 `--review` 导入完全匹配 case_id、run_id、问题、SKU、回答和引用的评分，不批准其他历史或未来回答。
- 新依赖基线为 18 passed / 1 blocked；唯一基线阻塞是缺少可用的真实应用登录口令。进程、用户和机器级 `BACKEND_ACCEPTANCE_PASSWORD` 均未设置；本次消息中的口令仅为脱敏占位符，未尝试将其当真实密码登录。Chrome DevTools 当前缺少 DevToolsActivePort，无法复用已登录页面。
- 定向离线回归 15 passed；此前完整离线 799 passed 保留原始批次，不与本次数量相加。不新增模型请求，不复跑已审批回答。
- API healthy，Worker/MCP running，项目隧道 healthy；云端项目 MySQL、Milvus、Elasticsearch、Redis healthy，MinIO、etcd running。原前端和入库进程保持停止，不启动全目录扫描。

新增证据：`.deploy/backend-acceptance/redis-permitopen-20261223.json`、`cache-recovery-20261223.json`、`redis-restored-baseline/20261223T133709372662Z/report.json`、`redis-review-regression-20261223.xml`、`cloud-runtime-redis-restored-20261223.json`。

后续仍按顺序完成真实身份下的 M1 账号/头像及演示账号管理、M2/M6/M8/M10 确定性业务闭环、受控上传发布绑定、24 个 AI 场景和同版 MCP 复验。当前未执行项保持 blocked/pending，不能用 8/8 人工 pass 或 Redis 恢复代替全后端通过。

安全读取真实账号的方法（由用户在本机终端输入口令，不回显、不落盘）：

```powershell
Set-Location 'G:\代码\lang-graph-lang-chain-projects'
& .\backend\.venv\Scripts\python.exe .\scripts\backend-acceptance-runtime.py --prompt-credentials --output .deploy/backend-acceptance/authenticated-baseline
```

此命令仅执行登录与只读基线，成功后会撤销本次会话，不保留可复用 Cookie 或密码；不等于后续管理写入和 AI 场景已完成。完整续验仍需要当前执行进程可安全获得真实凭据或可访问的已登录调试会话。

### 2026-12-23 真实应用身份基线完成

已回读用户交互执行生成的 `authenticated-baseline/20261223T142047963330Z/report.json`，29 项全部通过，`real_identity_verified=true`。登录、身份回读、目录/知识/会话/任务/MCP 的授权只读访问、非法目录参数拒绝和退出均有本批证据，既有业务快照未改变。API、Worker、MCP 源码摘要与前批一致，因此本次汇总可显式关联前批同版 MCP、Redis 与两份已审批回答的证据；不将这些前批检查声称为本次重新执行。

最新汇总状态由 `blocked` 变为 `pending`，表示本机内部 HTTP 登录基线已通过，但各模块的管理写入和 AI 业务闭环仍待执行，不是错误也不是全后端通过。本次没有执行公网浏览器 Cookie 验收。

用户输入的口令未保留，本次会话已退出。此报告证明此前登录成功，但不是当前可继续使用的会话；后续带身份的写入闭环仍需要安全的交互执行入口或可用的已登录调试会话，不应要求用户重复运行同一个只读基线来解决凭据续用。

### 2026-12-23 M1 一次登录业务闭环执行器

新增 `scripts/backend-acceptance-accounts.py`，通过真实 HTTP 接口驱动演示账号生命周期，不直接写认证数据库、不伪造登录身份、不使用机器 MCP Key 代替应用账号。`evaluation/backend/m1-account-lifecycle-v1.json` 定义本模块场景；在实际执行前保持 pending。

`backend-acceptance-runtime.py --account-lifecycle` 会在同一次超管登录尚未退出时运行 M1：新建随机标识的普通演示账号、首次改密、默认头像切换、资料修改、合成图片上传/读取/恢复、越权拒绝、角色编辑及会话撤销、演示账号密码重置、停用与拒绝再次登录。所有写入仅针对本批新账号，原管理员不改资料/头像/密码/权限；图片为本地生成的测试头像，不执行商品图片任务。

创建回执丢失时按精确随机用户名回读，避免遗留未登记账号；普通用户创建权限拒绝使用已存在的同名演示账号作为目标，即使鉴权存在缺陷也不额外创建未知账号。finally 清理阶段尝试移除头像、退出、停用并回读。头像或退出失败不能跳过停用；无法完成清理时记录 failed 和待处理对象，不声称已清理。演示账号停用保留，不删除认证审计；不保存随机演示密码或原管理员凭据。

执行器源码通过 stdin 送入现有 API 容器，不要求重建业务镜像。宿主机缺少 Pillow，但 API 容器已确认可导入，因此不安装新依赖；离线执行器测试使用 HTTP 和图像替身，仅证明流程、清理及汇总控制，不是实际 MinIO/HTTP 业务通过。已有真实登录 29/29 与源码摘要证据继续保留，本轮尚不能复用已退出的会话执行管理写入。

实际执行只需下面这一条新命令（不是再次重复只读基线）：

```powershell
Set-Location 'G:\代码\lang-graph-lang-chain-projects'
& .\backend\.venv\Scripts\python.exe .\scripts\backend-acceptance-runtime.py --prompt-credentials --account-lifecycle --output .deploy/backend-acceptance/m1-accounts
```

成功后会额外输出 `module_results.M1=passed`，并输出变更清单路径；总体 pending 表示其他模块尚未完成。失败时按本批 report.json 的 M1 检查及 mutations.json 修复根因，不对原管理员重置密码、不把失败项排除来凑通过。M1 真实通过后，再推进 M2/M6/M8/M10、受控上传及 AI 场景。

本轮离线定向回归 33 passed，记录 `.deploy/backend-acceptance/m1-runner-regression-complete.xml`；组合脚本在 API 容器导入通过，确认运行容器已有 Pillow，不需要安装或重建。曾因宿主机未安装 Pillow 导致初版测试收集失败，已将执行器控制流测试改为明确的图像替身；早期失败报告保留。M1 真实业务执行仍为 pending，未创建真实演示账号、未上传真实头像、未产生新模型回答，未提交/推送/发布。
# 2026-12-24 阶段 B 继续记录

真实身份只读批次 `foundation-readonly/20261224T023422231337Z/report.json` 为 61 passed；M1 独立批次仍为 93 passed。只读批次未覆盖管理写入、任务生命周期或完整媒体授权，不将 M2/M6/M8/M10 改为 passed。

商品管理写入及 AI 提案确认后补齐目录缓存失效。四个旧缓存回归先复现失败，修复后的缓存、提案与 SSE 定向检查共 39 passed，见 `.deploy/backend-acceptance/stage-b-preparation.xml`。新增完整 B 入口 `backend-acceptance-runtime.py --prompt-credentials --stage-b`；实际业务批次尚未运行，需用户安全输入应用密码，已有报告不保留可复用会话。

API、Worker、MCP 已重建启动，三者按相同路径与内容摘要算法核对源码一致，SHA256 为 `e9d1ebc40952e0acfa31f570c11ee11a78289f08fef34e31fabdc692242a3178`。API 和项目 SSH 隧道 healthy，前端与 Worker/MCP running。MCP 本机端口为 18011，匿名 401。未提交推送或发布公网。

管理 AI 提案功能当前关闭，真实提案闭环记录 blocked；知识图示仍需发布与 owner 授权任务证据。后续按 `backend-acceptance-next-plan.md` 推进，不将准备完成记为整阶段通过。

