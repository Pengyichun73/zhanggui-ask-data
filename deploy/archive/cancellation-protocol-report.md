# 真实流式输出与安全取消协议实施报告

> 后续验收更新：2026-12-07 已执行授权运行验收，结果见 [验收记录](cancellation-protocol-acceptance-20261207.md)。下文保留实施阶段的静态结论与原始待验证矩阵；当前运行证据、剩余边界及恢复状态以验收记录为准。

## 结论与验证边界

基于 `9e771c1` 完成本轮源码改造；本报告的“已完成”仅指实现与静态核对，不代表运行验收。没有编写/修改测试，没有执行 pytest、类型构建、npm build、真实模型/检索、HTTP 测验或压测；没有操作容器、实际 `.env`、共享网关、数据库、Git 提交推送或部署。

本轮不引用基准版本的 446 项通过或历史耗时作为新代码成绩。正文逐 Token 开关仍关闭，后续必须另行授权验收。原有未跟踪设计文件保留。

## 已完成的实现

后端路径相对 `backend/src/zhanggui/`，前端相对 `frontend/src/`：

| 文件 / 函数 | 实现与契约 |
| --- | --- |
| `storage/repository.py::_finalize_cancelled` | 共用取消收口：清空 result/error、只清理指向当前 run 的 pending input、reset、case=open、释放 lease、cancelled 事件；不删除 checkpoint 或事件历史 |
| `cancel_run/complete_run/fail_run/await_input` | 所有能力遵循事务内取消优先；已存在取消意图不能被成功、普通失败或等待输入覆盖；完成先提交则后续取消保持 completed |
| `claim_next_run/cancel_stale_run` | 先识别候选，再锁 session/case、重新锁定并核对 run；过期 cancelling 只收口，不调用能力 |
| `execution_control` | 活跃执行的主键投影读取 status、lease_owner、attempt、lease_expires_at；不续租、不全表扫描 |
| `get_run_and_events/消息读取` | 不可交付状态的历史正文投影为同序号 reset；取消任务的 assistant 历史不进入正式恢复；审计记录本身不变 |
| `api/schemas.py::encode_run` | cancelling/cancelled/failed/interrupted 快照不交付业务 result，列表摘要采用相同规则；取消 REST 仍返回 `{run_id,status}` |
| `workers/runner.py` | execution + 独立控制 watcher + heartbeat。取消/失租停止执行；flush 位于受监督 execution 内；flush fence 错误重读当前状态，仍持有 cancelling 租约才收口 |
| `worker.py` | Linux SIGTERM 协作取消 Worker TaskGroup，记录 shutdown，继续 finally 资源释放；不冒充用户取消，不改变 restart 策略 |
| `orchestration/delivery.py` | close 后禁止入队；丢弃未提交缓冲，取消待决 receipt，关闭 pump；guard 后再检查关闭状态；TextDelivery 只有正常退出才 flush，取消时停止 pump 且不发布尾段 |
| `unified/repository.py::finish_case` | 当前最新 run 且 case 未 resolved/closed 才改变 case；case 关闭其 waiting run 时也清空/reset/cancel，不额外变更关闭命令版本语义 |
| `unified/capability.py/knowledge/capability.py` | 保留 TaskGroup、astream/aclosing、批次版本 guard 和最终复核。统一服务的敏感正文显式 `allow_token_delivery=False`，不因独立知识开关开启而意外开放 |
| `types.ts/run-events.ts` | Run 局部 `cancelControl/displayFrozen`；正文冻结仍推进接收游标；reset/失效处理可以越过展示冻结；终态与旧快照保护；权限拒绝标记阻止迟到回调重新展示正文 |
| `platform.ts` | 点击后同步 dispose RAF、冻结入口及最终赋值；独立取消 POST，15s 总控制期限、最多 8 次补读；不因请求失败恢复正文；按 run 去重并在结束清理控制资源 |
| `services/api.ts` | 取消请求独立 15s signal；验证码等待也响应请求 signal，保持原 Turnstile/认证流程，不复用 SSE 读取的 AbortSignal |
| `services/service.ts/ServiceView.vue` | 独立客服同样冻结；取消请求不被正在读取的 exclusive 锁挡住；等待输入调用既有 abandon 接口并校验 interaction ID/version；多会话切换清理视图控制状态 |
| `Composer.vue/TasksView.vue` | 停止生成、正在请求停止、正在停止、重试停止及只读状态说明；HTTP 200 不直接显示已停止；布局和实际业务动作保持 |
| `core/config.py/环境模板` | 新增 `APP_WORKER_CONTROL_POLL_INTERVAL_SECONDS=1`；只更新非敏感模板，未修改真实环境 |

## 状态、事务与 fencing

| 当前状态 | 请求或竞争 | 事务内结果 |
| --- | --- | --- |
| queued | 取消 | cancelled，reset，释放 lease |
| running | 取消 | cancelling，并写 cancellation_requested |
| cancelling | 重复取消 | 幂等返回当前状态；Worker 或过期恢复收口 |
| cancelling | 成功/失败/等待输入迟到 | 取消收口，不写成功答案或新交互 |
| waiting_input | abandon | 保留 ID/version/所属 run 校验；取消及清理匹配指针 |
| completed/failed/cancelled/interrupted | 迟到取消 | 保持原终态 |
| 任意状态 | 旧 lease/owner/attempt 写入 | fencing 拒绝，旧 Worker 不得抢写取消终态 |

常规修改采用 session→case→run 锁序。过期认领不再先持有 run 再反向锁 session；候选可能变化时重新验证资格，竞争失败返回空，不改别人的记录。Checkpoint 的 run fence 保留，它不随后反向锁 session。

取消事务提交是发布边界：`append_delivery_batch` 仍在持有合法租约及 run 行锁时检查 running；此后正文、业务块与步骤写入不能绕过状态。先完成发布事务的旧片段可能稍后才被网络送达，不等于取消之后又落库，前端冻结负责拒绝迟到展示。

case 收口增加最新 run 与终结状态保护，不将任务取消转为 answered/resolved/closed。关闭 case 时放弃等待输入属于已有关闭命令，不先做额外 open 转移，避免破坏其单次版本增长契约。

## Worker 与资源生命周期

- 控制周期默认 1s，实际感知延迟为 sleep + 主键查询/连接等待；最多当前活跃执行数个 watcher。并发 3 时，满载约每秒至多 3 次控制读取，另有连接池预检等开销，不能把它描述为全链路只有 3 条 SQL。
- TTL 仍沿用现有 60s 默认值，续租仍约 TTL/3；控制读取不写 lease。丢失租约只停止旧执行，用户取消才由合法 owner 收口。读取不可用时保守停止，交给持久恢复，不伪造取消成功。
- execution 覆盖 capability 与最终 buffer.flush，解决“执行已返回但 flush 正在竞争”的监督空窗。Repository 的最终事务裁决仍不可省略。
- 调用 cancel 后实际等待退出，监督中和 finally 都有有界等待；难以退出的协程保留引用并消费最终异常，记录 cleanup pending，而非声称已经完全退出。
- Buffer pump 关闭等待最多 5s，超出则消费延后异常、停止接收与丢弃队列。同步 Milvus/线程工作不能保证被强制终止；其迟到业务结果依靠 closed 门禁和数据库 fence 拒绝。
- 不关闭其他任务共用的模型 Client 或数据库池。本地关闭模型流不保证供应商立即停止远端推理或计费。
- 不保证 SIGKILL、进程崩溃、数据库不可用时两秒内收口；租约到期与 claim/stale recovery 仍是恢复线路。

## 前端与断线恢复

取消控制状态不替代 RunStatus：requesting 表示本地冻结并提交中，accepted 表示取消已受理，unconfirmed 表示需要重试或重新读取。取消先胜出才显示已停止；完成先胜出则恢复完整权威答案并说明已完成。

Renderer 的 pending 数据在网络请求前丢弃。后续事件入口、RAF 提交、最终 capability 结果与 Snapshot 赋值均经过冻结规则。正文事件不展示，但传输游标继续前进；reset/失效可清理旧内容，终态可完成收口。权限拒绝的局部标记优先于冻结保留，不被旧完成回调复活。

不同 run 的标志、请求去重与计时独立；新 run 不继承旧标志。会话切换只停止读取，不替用户取消后端；控制请求不复用该读取信号，执行有超时且 finally 清理。独立客服原 exclusive 仍保护提交，但不再禁止读取期间发送取消。

后端 cancelled 后结果清空，取消任务的 assistant 消息恢复被过滤；不新增部分回答存储，不把部分正文送入正式对话上下文，不将它写进 localStorage。SSE 的历史正文采用只读投影 reset，保留原 sequence/id，既不删除审计事件也不靠 DOM 清空解决重放。旧 attempt 和落后游标快照不得复活已结束任务。

## 权限、引用与流式配置

知识回答原有版本检查、批次 guard 与最后复核保留；没有缓存实时客户授权。统一服务仍复核客户授权、订单归属和 SKU—资料关系；本轮对这一敏感路径硬关闭正文逐 Token，只保留经过 guard 的完整业务块。

历史已完成业务记录的访问仍遵循现有 owner 及接口权限，不在本期重写成新的“撤权后全历史追溯撤销”系统。取消/失败/中断的历史正文重放防护已实施；已经显示或被复制的文字无法保证撤回。资料撤回和授权撤销不是用户取消，应沿原错误路径失败/reset，而不是假装点击了停止。

`knowledge/originals.py` 未放宽：仍需本人 completed 任务的实际正式引用、当前 published revision，以及原有业务范围检查。流式数字引用不产生 PDF 授权，取消正文没有新原件入口。

本轮未修改真实 `.env`。以后在另行授权并完成人工验收后，独立知识可按以下配置准备启用：

```dotenv
PROGRESSIVE_DELIVERY_ENABLED=true
KNOWLEDGE_MODEL_STREAMING_ENABLED=true
KNOWLEDGE_TOKEN_DELIVERY_ENABLED=true
APP_WORKER_CONTROL_POLL_INTERVAL_SECONDS=1
```

这不是当前已启用或已验证的配置。需要匹配的新 API、Worker 和前端一起更新，并确认模型确实支持真实流；旧无版本片段仍不提前公开。敏感统一服务不会被这一全局 Token 开关放开。若供应商不能可靠支持流，人工设 `KNOWLEDGE_MODEL_STREAMING_ENABLED=false` 使用已有 ainvoke 路径；取消及权限错误不触发重新生成。

回退正文只需将 `KNOWLEDGE_TOKEN_DELIVERY_ENABLED=false`，必要时再关闭渐进交付；保留取消竞争修复。不单独回退一端造成协议错配，不删除 checkpoint、事件或数据卷。本轮不重建或重启服务。

## 日志与待验证指标

- Repository：`run.cancel.request_received`（进入仓储后，已完成上游认证）、`run.cancel.intent_committed`（事务提交后）、`run.cancel.terminal_committed`（合法执行方取消提交后）。其他收口路径以已提交 `run.cancelled` 事件为权威证据，不将事务内阶段日志冒充提交成功。
- Worker：`run.cancel.worker_detected`、`run.cancel.execution_cancel_called`、`run.cancel.delivery_buffer_closed`、`run.cancel.execution_cleanup_completed/pending`，关联 run_id/attempt/reason；pending 不视为退出完成。
- 前端：既有 `VITE_PERFORMANCE_LOGS` 开启时记录 freeze、ACK 和控制流程结束；正常关闭时不输出。使用 performance.now；首次还未取得 backend run ID 时仅能关联本地 run，之后取得编号再独立提交取消。
- duration_ms 只在进程内用单调时钟；不相减不同进程单调时钟。没有保存新数据库时间字段、正文、认证头、Prompt 或 Token。

| 指标 | 设计目标 | 本轮状态 |
| --- | --- | --- |
| 前端冻结 P95 | <100ms | 待人工验证 |
| API 取消回执 P95 | <500ms，不含用户验证码操作 | 待人工验证 |
| Worker 感知 | 约 1s + 查询等待 | 待人工验证 |
| 取消提交后新增正文持久化 | 0 | 待事务竞争验收 |
| 可协作取消的终态 P95 | <2s | 待人工验证，异常/不可取消调用不保证 |

## 人工验收矩阵（本轮不执行）

事件简称：Q=queued，S=started，D=正文/完整块，CR=cancellation_requested，R=blocks.reset，C=cancelled，F=failed，E=completed。每项都需要比对真实 API、MySQL、事件与界面，不以按钮变化替代取消证明。

| 场景 | 前置条件 | 操作 | 预期前端 | 预期数据库 | 预期事件 | 资源要求 | 安全边界 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 正常真流 | 已发布版本、另行启用 Token | 发知识问题 | 真实增量→完整答案与来源 | running→completed、正式消息 | Q/S/D/E | 正常 flush 并关闭流 | 批次 guard、最终复核 | 待人工验证 |
| 2 生成中停止 | 有正文到达 | 点击停止 | 立即冻结→确认后清空/已停止 | cancelling→cancelled、result=None | CR/R/C | cancel/close/丢弃缓冲 | 停止后不写新正文 | 待人工验证 |
| 3 RAF 缓冲停止 | 已解码但未绘制 | 在下一帧前停止 | 缓冲不再显示 | 同用户取消 | CR/R/C | dispose RAF | 不靠隐藏 DOM | 待人工验证 |
| 4 重复停止 | 同 run 正在提交 | 连续点击 | 单个在途请求、状态一致 | 幂等、不重复终态 | 至多一次终态 C | 清理去重记录 | 不影响其他 run | 待人工验证 |
| 5 Cancel 超时 | 网络慢/不可达 | 超过控制期限 | 保持冻结、可重试 | 按实际事务决定，不伪造 | 可能无或 CR | 控制请求超时关闭 | 不自动恢复追加 | 待人工验证 |
| 6 回执丢失 | API 已提交取消 | 丢弃 HTTP 响应 | 补读/重试取得终态 | 既有意图不丢 | CR/R/C | 无重复模型调用 | HTTP失败≠未提交 | 待人工验证 |
| 7 停止后断网 | 已冻结 | 断开客户端网络 | 本地不追加、提示未确认 | Worker继续合法收口 | CR/R/C 或恢复后 C | 不依赖浏览器存活 | 只恢复权威状态 | 待人工验证 |
| 8 单纯 SSE 断线 | 未请求停止 | 断流后重连 | 游标恢复、不重复 | 任务继续执行 | S/D/E，无额外 CR | 重建 reader | 断线不取消任务 | 待人工验证 |
| 9 取消先提交 | 控制完成事务竞争 | 让取消先取得锁 | 最后已停止，无成功答案 | cancelling 胜出 | CR/R/C，无迟到 E | 丢弃未提交结果 | 同事务裁决 | 待人工验证 |
| 10 完成先提交 | 正式答案已提交 | 紧接点击停止 | 显示完整答案并提示先完成 | completed 不变 | E，无覆盖 C | 关闭局部控制状态 | 不由点击时间裁决 | 待人工验证 |
| 11 取消与失败 | 模型失败竞争取消 | 让 CR 先提交 | 已停止而非普通失败 | cancelled 胜出 | CR/R/C | 消费异常、关闭流 | 不写失败覆盖取消 | 待人工验证 |
| 12 等待输入竞争 | capability 即将 interrupt | 并发取消与 waiting | 不出现失效选择 | 取消胜出时无 pending input | CR/R/C | graph 不继续写 | 只清理匹配 run 指针 | 待人工验证 |
| 13 lease 失效 | 正在执行 | 到期/变更合法 owner | 不显示旧执行新正文 | 旧写入拒绝 | 无旧执行成功事件 | 停止旧任务、保留恢复 | 不擅写用户取消 | 待人工验证 |
| 14 旧 attempt | 新尝试已认领 | 旧结果迟到 | 不恢复旧块 | fence 拒绝 | 新 attempt 序列独立 | 消费迟到结果 | 旧执行无发布权 | 待人工验证 |
| 15 Worker 退出 | cancelling 已持久化 | SIGTERM/强退并恢复 | 最终读到已停止 | 过期取消仅收口 | CR/R/C | 可协作清理；强退靠 TTL | 不重新执行 capability | 待人工验证 |
| 16 buffer 未提交 | 队列已有正文 | 取消后释放 guard | 不出现队列尾段 | 无取消后新增正文 | CR/R/C | 清队列/receipt/pump | 行锁检查 running | 待人工验证 |
| 17 模型关闭异常 | 流 aclose 报错或延迟 | 用户停止 | 不伪装完整回答 | 按取消意图/租约收口 | CR/R/C 或后续恢复 | bounded wait、pending 日志 | 不触发备用生成 | 待人工验证 |
| 18 同步调用 | Milvus/to_thread 运行中 | 用户停止 | 停止追加不等待底层线程成功 | 迟到写入被拒绝 | CR/R/C | 不声称线程强制终止 | 不产生新业务写入 | 待人工验证 |
| 19 多分支 | 物流/资格/手册并行 | 停止整 run | 全部后续交付冻结 | case回可继续状态 | CR/R/C | TaskGroup 取消剩余分支 | 不把分支完成当解决 | 待人工验证 |
| 20 客户撤权 | 授权客户的统一服务 | 中途撤销授权 | 清理失效内容/权限错误 | 失败或已有错误语义 | R/F，不伪造用户 C | 停止敏感交付 | 保持实时授权复核 | 待人工验证 |
| 21 文档撤回 | 有版本的独立知识流 | 中途撤回修订 | 停止失效答案 | scope错误，不成功 | R/F | guard 阻断后续 | 已见文字不能追溯收回 | 待人工验证 |
| 22 SKU关联变化 | 统一服务检索中 | 变更适用关联 | 不发布旧资料答复 | 既有范围变化语义 | R/F 或needs_review | 重新复核、不重生成 | 敏感正文仍不逐 Token | 待人工验证 |
| 23 取消后重放 | 已取消任务 | sequence=0 读取 SSE | 不恢复历史正文 | 审计历史保持 | 内容投影为同序号 R，最终 C | reader正常结束 | 不删除审计历史 | 待人工验证 |
| 24 刷新恢复 | 已停止或取消未确认 | 刷新/切回/旧快照迟到 | 使用新权威状态，无旧正文复活 | result与pending一致 | 按游标恢复 | 清理旧 renderer/订阅 | 不持久化部分回答 | 待人工验证 |
| 25 多会话 | A/B 各有任务 | 停止A、切到B | B不被冻结，A无迟到UI串显 | 只取消A | 各自序列 | 清理局部请求/定时等待 | 真实 run ID 作用域 | 待人工验证 |
| 26 PDF访问 | 已取消任务有曾见正文 | 访问原件或伪造引用 | 无新PDF入口/显示拒绝 | 无正式引用授权 | 无额外成功引用 | 读取按原限制 | 本人 completed+current revision | 待人工验证 |
| 27 非流式兼容 | Token关闭/ainvoke路径 | 正常问答及停止 | 完整答案或准确取消 | 原结果契约保持 | S/E 或 CR/R/C | 关闭相关任务资源 | 不模拟逐字输出 | 待人工验证 |

## 尚待完成与限制

本轮静态证据：9 份 Python 修改源码通过 AST 解析及全局名称检查；8 份 TS/Vue 修改文件通过 TypeScript 脚本语法与 Vue SFC 结构解析；`git diff --check` 无空白错误。没有进行完整 TypeScript 类型检查、Vue 模板构建、导入执行或运行验证。`backend/tests/` 无本轮改动，暂存区未变更。

所有运行验收、回归用例新增/适配、浏览器行为、供应商关闭行为、数据库并发及性能指标均待另行授权；本轮未执行。特别需要关注新增 control watcher 和 case 最新 run 读取导致的测试替身契约变化，不用基准测试成绩替代新验收。

当前只是源码完成：没有启用生产/公网正文流，没有重建正在使用的镜像，没有发布。现有真实环境和生命周期不受本轮代码编辑影响。

本期不做自然语言“停止”、分支级取消、业务补偿、部分答案长期保存、新 MQ、DDL 或全历史权限重构。SIGKILL/网络分区/不可协作外部调用仍需持久恢复；取消 Agent 不代表回滚已提交的业务操作。

## 技术参考入口

实现复用现有依赖及标准 asyncio API，未升级库；以下是用户计划提供的官方入口，不作为本轮联网验证或运行成功证据：

- https://docs.python.org/3.12/library/asyncio-task.html
- https://www.python-httpx.org/async/
- https://docs.langchain.com/oss/python/langgraph/interrupts
- https://docs.langchain.com/oss/python/langgraph/persistence
- https://docs.langchain.com/oss/python/langchain/models
- https://developer.mozilla.org/en-US/docs/Web/API/AbortController
- https://developer.mozilla.org/en-US/docs/Web/API/Window/cancelAnimationFrame
