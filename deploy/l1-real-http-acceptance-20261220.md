# L1 真实 HTTP 验收矩阵

日期：2026-12-20

## 目的

在真实身份和真实 HTTP 传输下，对确定性问数链路的身份、任务生命周期、SSE 交付和 owner 隔离进行单独验收。隔离 ASGI、合成 owner 和本机脚本结果只能作为前置证据，不能填充本矩阵。

## 当前门槛

- 当前 API 开启 `APP_AUTH_ENABLED=true` 和 `APP_AUTH_REQUIRE_GATEWAY=true`。
- 本机 Nginx 已从私有运行配置注入受控网关身份，API 侧网关校验可用。
- 本机 `/api/v1/auth/status` 当前返回 `200`；不带应用会话的业务请求返回 `401 APP_LOGIN_REQUIRED`；公网入口预检在 TLS 校验阶段失败，报告为证书已过期。
- 在取得可审计的真实应用会话或 Cloudflare Access 受邀会话前，本矩阵保持 `blocked_by_identity`。
- 禁止伪造 `zg_app_session`、`x-zhanggui-gateway-key`、`x-zhanggui-subject`、owner 或应用账号密码。

## 执行前固定项

每一轮都要记录以下信息，不能只记录 HTTP 状态码：

- 真实身份标识的不可逆摘要、登录入口和会话创建时间；不保存 Cookie、密码或 Access JWT。
- 目标 URL、请求时间、请求 ID、源码 SHA、镜像 ID、compose 配置哈希和配置非敏感哈希。
- API、Worker、Tunnel 的容器名称、启动时间和健康状态。
- 题目、批准指标、参考 SQL 哈希、返回表哈希和数据库只读守卫状态。
- 临时 owner、session、run、event 记录的创建数量和清理结果。

## 验收矩阵

| 编号 | 场景 | 真实操作 | 必须观察 | 通过条件 |
| --- | --- | --- | --- | --- |
| L1-01 | 认证与 owner 绑定 | 真实登录后创建问数会话和任务 | 登录身份、owner、session/run 关联 | owner 来源于已认证账号，不能由请求体覆盖 |
| L1-02 | 匿名拒绝 | 清除应用会话访问业务接口 | 状态码、错误码、无业务读取 | 匿名请求被拒绝，不创建任务和业务副作用 |
| L1-03 | 批准问数对账 | 执行批准的确定性题集 | 实际 SQL、参考 SQL、结果表、只读审计 | 结果与批准 SQL 一致，数仓只读 |
| L1-04 | SSE 续读 | 在 `run.queued` 后断开连接，再用 `Last-Event-ID` 恢复 | 事件序号、恢复事件、终态 | 序号不重复、不倒退，终态只出现一次 |
| L1-05 | 取消回执丢失 | 服务端完成取消后丢弃取消响应，再读取任务 | 任务状态、幂等键、取消事件 | 任务为 `cancelled`，结果为空，重复取消不产生第二终态 |
| L1-06 | 失租接管 | 让执行 Worker 在租约期间失联，等待其他 Worker 接管 | lease、attempt、started/terminal 事件 | 只产生一个有效终态，不重复执行外部副作用 |
| L1-07 | Worker 重启 | 执行中重启 Worker，再观察任务恢复 | Worker 启动时间、attempt、任务状态 | 任务按协议恢复或明确失败，不留下悬挂租约 |
| L1-08 | owner 隔离 | 使用第二个真实账号读取第一个账号的 run 和 SSE | 响应状态、错误码、无泄露内容 | 返回拒绝或 404，不泄露答案、事件和引用 |
| L1-09 | WAN/Tunnel 故障 | 在任务执行或 SSE 期间断开网络路径后恢复 | 客户端重连、服务端状态、事件回放 | WAN 故障不改变服务端终态，恢复后可按游标读取 |
| L1-10 | 开关回滚 | 在受控环境记录关闭、开启、回滚三个版本 | 开关值、源码/镜像/配置映射 | 开关关闭时功能不进入生产路径，回滚后旧行为可读且证据完整 |

## 证据输出

每次执行应生成一份新的私有 JSON/Markdown 报告，至少包含：

- `schema_version`、`captured_at`、`transport`、`identity_mode`；
- `source_sha`、`image_ids`、`compose_config_hash`、非敏感配置哈希；
- 每个矩阵项的请求、响应、事件序列、任务终态和失败原因；
- `business_database_hash_before/after`、`business_writes`、`temporary_records_cleaned`；
- `production_enablement`、`ready_to_enable` 和未完成项；
- 明确区分本机 HTTP、公网 HTTP、浏览器验收和隔离 ASGI。

## 当前结论

本文件是验收模板和身份门禁记录，不是通过报告。L1-01 至 L1-10 尚未形成完整真实身份 HTTP 证据前，继续保持：

## 2026-12-20 真实浏览器进展

- Chrome DevTools 已使用当前真实登录应用会话完成一个批准的只读问数任务；创建 session/run 均返回 `200`，模型调用为 `0`，未写交易表。
- SSE 首次读取返回事件序号 `1–9`，终态为 `run.completed`；使用 `Last-Event-ID: 4` 续读只返回 `5–9`，没有重复或旧事件。
- 工作台、知识库、智能问数、客服办理、任务记录和 MCP 接入六个真实页面均完成只读回读，当前 URL 已恢复默认目录入口；关键身份与能力接口均返回 `200`。
- 脱敏证据：`.deploy/thesis-evaluation/l1-real-browser-http-20261220.json`。
- 该进展只覆盖 L1-01 的部分任务创建/owner 运行证据与页面回读，不代表 L1-04 至 L1-10、WAN、owner 隔离、取消回执丢失或完整发布门禁通过。

## 2026-12-20 取消协议进展

- 第一次“客户端中止取消响应”未通过：任务创建前状态为 `running`，客户端观察为 `AbortError`，但服务端最终为 `completed`；该结果不能证明取消请求已被服务端接收。
- 第二次在确认 `running` 后正常调用取消接口通过：取消接口为 `200/cancelling`，事件顺序包含 `run.cancellation_requested`、`blocks.reset`、`run.cancelled`，最终状态为 `cancelled`，结果为空。
- 对已取消任务重复调用取消接口返回 `200/cancelled`，事件序列保持不变，没有第二个终态。
- 第三次在确认 `running` 后将取消请求的客户端等待窗口截断：客户端未收到响应，但服务端回读经历 `running → cancelling → cancelled`，最终结果为空；该场景作为一条真实“取消回执丢失”通过证据记录。
- 脱敏证据：`.deploy/thesis-evaluation/l1-cancellation-20261220.json`。
- 取消协议和“取消回执丢失”均已有一条真实认证会话证据，但仍不代表 owner 隔离、租约接管和 WAN 矩阵通过。

## 2026-12-20 origin/Tunnel 故障进展

- 按一次一个故障原则执行 `Stop-PublicAccess.ps1`，只停止当前项目 origin 与本机 connector；故障期间本机 connector 不可用，但公网根路径和 `auth/status` 仍返回 Cloudflare Access 登录 HTML 的 `200`。
- 该结果说明仍有其他 Tunnel/入口连接可返回 Access 层，不构成公网业务故障通过；脱敏证据：`.deploy/thesis-evaluation/l1-origin-stop-20261220.json`。
- 随后执行 `Start-PublicAccess.ps1 -ForSetup`，connector 恢复、ready connections 为 `1`；Chrome DevTools 页面恢复 `#/catalog`，`auth/me`、目录、知识库、能力和 MCP 状态均为 `200`，控制台无恢复后错误。

## 2026-12-20 Worker 任务恢复进展

- 在真实登录会话下创建只读问数任务，初始状态为 `running`；仅重启 `zhanggui-offline-worker-1`，API、origin 和 Cloudflare 配置未变更。
- 回读事件出现 `blocks.reset` 和新的 `run.started`，最终状态为 `completed`，`attempt=2`，结果非空，业务写入为 `0`。
- 脱敏证据：`.deploy/thesis-evaluation/l1-worker-restart-task-20261220.json`。
- 该结果通过 Worker 重启后的单任务恢复观察，但不替代租约失联接管、owner 隔离、WAN 故障和完整清理证据。

## 2026-12-20 API 任务恢复进展

- 在真实登录会话下创建只读问数任务并确认初始状态为 `running`，随后仅重启 `zhanggui-offline-api-1`；容器恢复 `healthy`。
- 同一 run 的 SSE 事件序号连续为 `1–9`，最终 `run.completed`，`attempt=1`，结果非空，业务写入为 `0`。
- 脱敏证据：`.deploy/thesis-evaluation/l1-api-restart-task-20261220.json`。
- 该结果通过 API 重启后的单任务恢复观察，但不替代租约失联接管、owner 隔离、WAN 故障和完整清理证据。

## 2026-12-20 API 与 Cloudflare 入口恢复

- `zhanggui-offline-api-1` 本次重启后于 `07:36:04Z` 恢复为 `running/healthy`；本机 API `/healthz` 返回 `200`。
- Cloudflare connector 的本地 `/ready` 返回 `200`；Chrome DevTools page `5` 保持认证上下文，默认入口为 `https://ask.takagihub.online/#/catalog`，页面身份显示为 `admin`，六个左上导航入口存在，当前控制台无错误或警告。
- 该结果说明本轮“Cloudflare 服务未打开”导致的入口不可用问题已恢复；它只证明 API/Tunnel/登录只读链路恢复，不代表发布门禁、owner 隔离、完整 WAN 故障、N1/N2/N3 或生产启用已通过。
- 脱敏证据：`.deploy/thesis-evaluation/l1-api-restart-live-20261220.json`。

## 2026-12-20 租约接管进展

- 真实任务在 `running/attempt=1` 时停止当前 Worker，等待超过源码配置的 `60s` 租约有效期后恢复 Worker。
- 同一 run 的事件序列出现 `blocks.reset` 和第二次 `run.started`，最终为 `completed/attempt=2`，结果非空，业务写入为 `0`。
- 脱敏证据：`.deploy/thesis-evaluation/l1-lease-takeover-20261220.json`。
- 该场景通过一次真实租约接管观察；仍需 owner 隔离和完整 WAN 故障证据。

## 2026-12-20 owner/WAN 边界

- 当前管理员会话只读账号清单接口返回 `200`，但没有第二个可直接使用的应用会话；未创建账号、未读取密码、未猜测凭据，因此 owner 隔离保持未通过。
- 在同一真实 admin 会话下，向既有任务和 SSE 请求附加伪造 `owner_id` 查询参数仍只能回到当前认证上下文；去掉浏览器凭据后由 Cloudflare Access 拦截，未暴露任务或事件内容。该证据只证明客户端参数不能覆盖服务端 owner，不能替代第二真实账号的跨身份隔离，脱敏记录见 `.deploy/thesis-evaluation/l1-owner-binding-boundary-20261220.json`。
- **L1 跨身份隔离已核对**：Chrome DevTools 同时存在 customer02（page 3）和 admin（page 15）。customer02 读取 admin 的 run 与 SSE 均为 404，伪造 owner 查询仍返回 0 条，管理账号接口 403，跨身份取消返回 404 且原 run 仍为 completed。为形成反向样本，只创建了一条空的 knowledge session，没有创建 run，也没有调用模型；admin 读取该 session 为 404，且列表中不可见。证据见 `.deploy/thesis-evaluation/l1-owner-isolation-20261220.json`。该结果不包含 WAN 恢复，不能把 ready 或 production_enablement 改为 true。
- **L1 当前会话复核补充**：在当前仍有效的 Chrome DevTools page `12`（admin）与 page `5`（customer02）上，admin 读取同一 completed run、SSE 和 session 均为 `200`；customer02 读取同一资源均为 `404`，`/admin/access` 返回 `can_access_admin=false`、角色 `customer_user`、权限数 `0`。证据见 `.deploy/thesis-evaluation/l1-owner-isolation-live-20261220.json`。该结果只更新 owner 隔离证据，不包含 WAN 恢复。
- 当前 Chrome DevTools 工具没有暴露网络离线模拟；本机 connector 停止时仍有其他入口可返回 Access/业务响应，因此不能将本次动作写成完整 WAN 中断通过。
- 已完成的 SSE 客户端断线与 `Last-Event-ID` 续读只能证明事件恢复协议，不能替代公网全路径 WAN 故障证据。
- 脱敏边界记录：`.deploy/thesis-evaluation/l1-owner-wan-boundary-20261220.json`。

## 2026-12-20 私有数据 Tunnel 故障恢复

- 按一次一个故障原则停止 `zhanggui-offline-tunnel-1`，未停止其他项目、未修改 Cloudflare 配置；停止后真实认证接口仍为 `200`，但目录数据接口 `/backend/api/v1/catalog/skus?limit=1` 返回 `503`，并产生一条资源失败记录。
- 重新启动同一 Tunnel 后容器恢复 `running/healthy`，本机 Cloudflare connector `/ready=200`；Chrome DevTools page `5` 的认证、目录、知识、能力和 MCP 接口均恢复为 `200`。
- reload 后默认入口恢复为 `https://ask.takagihub.online/#/catalog`，目录显示 `554` 个型号，控制台无错误或警告；本轮未产生业务写入或模型任务。
- 该证据覆盖项目私有数据 Tunnel 故障恢复，不等同于完整 Cloudflare/WAN 物理中断验收；脱敏证据：`.deploy/thesis-evaluation/l1-private-tunnel-fault-recovery-20261220.json`。

## 2026-12-20 API 停止边界

- 仅停止 `zhanggui-offline-api-1` 后，公网认证、目录权限、目录数据、知识权限和服务状态接口仍返回 `200`；这说明当前公网路径存在其他可用源站路径，不能将该动作记为 `origin_fault` 通过。
- 随后恢复同一 API 容器至 `running/healthy`，本机 `/healthz=200`，Chrome DevTools 页面仍在 `#/catalog`，目录显示 `554` 个型号且控制台无错误或警告。
- 脱敏边界证据：`.deploy/thesis-evaluation/l1-api-stop-public-path-boundary-20261220.json`。

```text
production_enablement=false
ready=false
```
