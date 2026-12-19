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

```text
production_enablement=false
ready=false
```
