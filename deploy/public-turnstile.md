# 掌柜智元公网 Access 与 Turnstile

当前公网认证采用登录入口验证：Cloudflare Access 使用当前邮箱白名单和一次性验证码控制进入；OTP 登录后由 Worker 展示一次 Turnstile 入站验证，成功后进入工作台。聊天、建会话、问数、客服续答与 SSE 不再反复获取或消费 Turnstile token。不启用全站 Under Attack“五秒盾”。

## 登录有效期

掌柜网站应用及其邮箱白名单策略的会话有效期均为 `24h`。邮箱成功登录后，在同一浏览器保留 Cookie 的情况下，可在会话有效期内访问掌柜，无需每次重新获取邮箱验证码；主动退出、管理员撤销、清除 Cookie、无痕窗口关闭或风控要求可能提前结束会话。该设置只作用于掌柜应用，不修改账号级全局会话或其他项目。

邮箱验证码本身仍是 10 分钟有效，不能通过延长登录会话恢复已过期的验证码。Turnstile token 只在入站验证时消费一次，不缓存或重复验证该 token。Worker 签发另一种不可伪造的登录入站凭据，有效期取当前 Access JWT 到期与 24 小时中的较短值。

入站凭据使用 `__Host-zg_entry` Cookie，包含到期时间、当前 Access JWT 的 SHA-256 指纹及带专用用途标识的 HMAC 签名。签名使用 Worker 中既有 Turnstile Secret，不进入前端。Cookie 设置 `Secure; HttpOnly; SameSite=Lax; Path=/`，无 Domain 属性；绑定确切的登录令牌，不能在不同身份或下一次登录之间复用，不会替代 Access JWT 校验。API 仍检查该凭据，但不再次向 Siteverify 发请求。Cookie 不转发给业务后端。

掌柜的 `/cdn-cgi/access/*` 使用更具体、无 Worker 的路由，让 Access 自己处理登录、回调与授权 Cookie，避免全站业务 Worker 改写该流程。这不是 Access 的 Bypass 策略；首页和业务 API 仍由原 Access 白名单及业务 Worker 保护。不得为修复登录而直接转发其他源站的 Access Cookie。

## 私有配置

在被 Git 忽略的 `.deploy/public-access/deployment.json` 中填写公开 Site Key：

```json
"accessMode": "invited_email_otp",
"turnstile": {
  "siteKey": "Cloudflare Turnstile 公共 Site Key",
  "hostnames": ["ask.takagihub.online"]
}
```

在同目录创建 `turnstile-secret.json`：

```json
{"secret":"Cloudflare Turnstile Secret Key"}
```

Secret 不进入前端、不进入 Git、不写入日志。Site Key 作为 Worker 的 `TURNSTILE_SITE_KEY` 公开绑定，Secret 继续作为 `TURNSTILE_SECRET` secret binding。控件允许的 hostname 必须与 `turnstile.hostnames` 一致，生产配置不添加 `localhost` 或 `127.0.0.1`。

Vercel 的业务前端只需要 `VITE_API_BASE_URL=/backend`，不再内置 Turnstile SDK 或 Site Key，也不再为每次提交打开验证弹窗。Worker 入站验证缺少 Site Key、Secret 或 hostname 配置时拒绝提供业务服务。此前遗留的 Vercel 公开 Site Key 变量即使仍存在，也不再被业务前端读取。

## 请求策略

| 请求 | Access JWT | 人机验证 |
| --- | --- | --- |
| OTP 后首次进入页面 | 必须 | 展示一次登录入站验证 |
| Worker 独占的 `POST /__access/verify` | 必须 | 校验一次性 token、`login` action、hostname 和同源 Origin |
| 普通 GET、SSE、建会话、提交任务与交互 | 必须 | 只检查签名入站凭据，不弹窗、不调用 Siteverify |
| `POST /runs/{id}/cancel` | 必须 | 不要求入站凭据，保留限流与后端 owner 校验 |

`/__access/verify` 只由公网 Worker 处理，不新增后端业务接口，不向 FastAPI 或 Vercel 转发。普通 API 没有入站凭据时返回 401，引导刷新页面进入登录验证，不自动重放业务 POST。入站页面验证失败时只允许重新加载验证，不创建业务任务。

取消是已授权任务的减载控制，不创建新任务；无需在停止前再等待人机验证。Siteverify 请求限制为 10 秒，故障只阻止尚未完成验证的新登录，不对已有有效入站凭据的聊天逐次重新验证。发布时先更新 Worker 的入站处理和绑定，再发布移除聊天验证的前端。

## 提交前失败与结果待核对

验证组件加载失败、验证取消或超时发生在业务请求发送前；公网网关明确返回人机验证拒绝时，请求也未转发至业务服务。前端以 `REQUEST_NOT_SENT` 区分这些情况，保留草稿和已有澄清选项，允许用户重新验证后手动提交，不自动重试，也不把它们标为服务端任务结果不确定。

业务请求已经发送但网络中断、响应丢失或状态无法核对时，仍保留恢复锁，通过原有会话引用只读核对，不按“未发送”处理。旧页面若没有保存任何服务端引用，仍不能猜测恢复关系或自动重放，请新建独立会话；新建不删除已有服务端任务。

## Access 策略与 ready

验证页面由边缘 Worker 独立提供，验证通过后重新进入原地址，包括 Hash 会话路径。它不是 Vue 聊天组件，移除了原业务请求前的验证弹窗。Cookie 失效、清理 Cookie、更换浏览器或重新登录后可能再次要求入站验证；正常聊天、刷新和 SSE 重连不会逐次挑战。

公网 SSE 源站身份租约最多 30 秒，且不晚于 JWT 到期；租约结束只关闭连接、不取消任务。前端按游标重新经过 Access，健康轮换不消耗网络失败重试次数。登录重定向按认证失效处理，清理当前临时正文；这是有界重新认证，不是管理员撤销后瞬时中断所有连接。

配置脚本会把 Access 网站应用策略设为 `Explicit invited emails`，继续只允许当前白名单邮箱，并要求 Site Key、Secret 与 hostname 配置完整。配置完成不会自动把 `ready` 改为 true。

`ready=false` 时只能使用准备模式启动。必须完成白名单 OTP、入站验证无 token/过期/重放拒绝、`login` action/hostname 校验、聊天无需重复挑战、普通 GET、SSE、断线重连、会话撤销、限流与启停回归，并保存真实证据后才能登记当前版本 ready。取消请求单独验证 JWT、所属身份和限流。旧的逐请求 Turnstile 验收不能冒充当前登录入站协议通过。

`Confirm-PublicAccess.ps1` 使用 18 项清单，包含 `chat_without_rechallenge`。`invited_login`、`revoked_session`、`turnstile_success` 需实际浏览器证据并注明 `method: "human_browser"`；缺失项、旧部署或合成身份不能登记为 ready。`turnstile_*` 的拒绝检查仅针对入站验证接口，不再针对聊天提交。

本机直接访问的前端没有公网 Worker，因此不额外执行人机验证；本机 API 原有身份模式保持不变。Cloudflare Access 白名单、源站隔离、SSE 租约及其他项目设置均不因本次改动而关闭。

## 统一登录页内嵌链路（V2.0）

Worker 在 Access JWT 有效时放行登录页静态入口、版本化资源、品牌图标、`/favicon*` 和 `GET /api/v1/auth/status`。Worker 独占的 `GET /__access/turnstile-config` 只返回公开 Site Key 与 `action: login`，不返回 Secret。登录页在密码框下方动态加载 Turnstile；登录按钮点击后依次调用 `POST /__access/verify` 和 `POST /api/v1/auth/login`。安全核验失败或过期时只清空密码并重置控件，不自动重放登录请求。其他业务 API 仍要求有效的 `__Host-zg_entry`，不再提供独立中央五秒盾页面。
