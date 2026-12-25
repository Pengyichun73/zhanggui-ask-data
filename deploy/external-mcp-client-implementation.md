# 外接 MCP 后端实施说明

## 架构决策

- 保留现有 Inbound MCP Server，不改变 `/mcp` 对外协议。
- 新增独立 `mcp_client` 包，作为 MCP Host/Client 管理外部服务。
- 外部工具统一命名为 `ext__{slug}__{tool}`，不能覆盖内置工具。
- 新发现工具默认禁用，管理员显式启用后才可见。
- 非只读工具直接拒绝；现有商品提案流程不承接外部写入。
- 默认关闭 `MCP_EXTERNAL_ENABLED`，未配置凭据保护密钥时不能保存凭据。

## 数据与接口

- `backend/migrations/0019_external_mcp_servers.sql`：服务配置、加密凭据、角色、健康状态和工具快照。
- `backend/migrations/0020_external_mcp_audit_logs.sql`：调用审计；只保存参数摘要，不保存参数明文。
- 管理接口：`/api/v1/mcp/external/servers` 及其更新、同步、删除。
- 用户接口：`/api/v1/mcp/external/tools`、`/tools/call`、`/audit`。
- 工作台显式调用字段：`external_mcp = {name, arguments}`，结果标注外部实时数据。

## 启用条件

```text
MCP_EXTERNAL_ENABLED=true
MCP_EXTERNAL_KMS_KEY=<至少32字符的服务端密钥>
MCP_EXTERNAL_ALLOW_CIDRS=<确需访问的私网CIDR，公网HTTPS通常留空>
```

生产仅允许无凭据、无查询参数的 HTTPS。HTTP 只允许本地调试。连接前解析 DNS 并拒绝回环、链路本地、云元数据和未授权私网地址。

## 当前实现

- MCP SDK 2.3.0 使用 `streamable_http_client` 与 `ClientSession(read_timeout_seconds=float)`。
- 每次连接使用固定已验证 IP，拒绝跨源重定向、控制字符、危险凭据头和基础设施端口。
- 本地 HTTP 仅允许 `localhost`、`127.0.0.1`、`::1`；生产环境不允许回环、链路本地或云元数据地址。
- 管理写入仅限 `super_admin`、`platform_admin`，沿用 `X-Mcp-Intent: mcp-keys.v1` 与受信 Origin。
- 调用时从数据库重读活跃账号和角色。
- 工具必须同时具备远端只读提示、非破坏提示和管理员确认；新工具及定义变更后重新禁用。
- Redis 熔断按 60 秒窗口计数，成功清零；Redis 不可用时使用进程内计数。

## 边界

- Redis 可用时，同一服务 60 秒内连续失败 3 次后熔断 60 秒。
- 外部结果限制为 32 KiB，并使用外部数据边界标记。
- OAuth Client Credentials 未实现，避免在没有刷新和令牌存储设计时声称支持。
- 公网路由白名单已加入源码，但本次未发布 Worker。
- 0019、0020 已在平台库创建并回读索引。
- 2026-12-25 定向测试：协议与安全 19 项、相关回归共 94 项通过。
- 尚未配置真实第三方服务；隔离协议验收不能外推为供应商已接通。
