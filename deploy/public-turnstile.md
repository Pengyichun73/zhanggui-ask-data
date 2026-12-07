# 掌柜智元公网 Access 与 Turnstile

当前公网认证采用两层：Cloudflare Access 使用当前邮箱白名单和一次性验证码控制进入；Turnstile 保护创建状态或提交业务任务的 POST 请求。普通读取接口和 SSE 只校验 Access JWT。

## 登录有效期

掌柜网站应用及其邮箱白名单策略的会话有效期均为 `24h`。邮箱成功登录后，在同一浏览器保留 Cookie 的情况下，可在会话有效期内访问掌柜，无需每次重新获取邮箱验证码；主动退出、管理员撤销、清除 Cookie、无痕窗口关闭或风控要求可能提前结束会话。该设置只作用于掌柜应用，不修改账号级全局会话或其他项目。

邮箱验证码本身仍是 10 分钟有效，不能通过延长登录会话恢复已过期的验证码。当前过期页面需重新申请一次最新验证码并成功登录，之后才开始计算 24 小时。Turnstile 属于独立的请求防护，保留一次性 token，不因免重复登录而复用或跳过。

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

Secret 不进入前端、不进入 Git、不写入日志。Site Key 可以进入生产前端构建；Secret 只作为 Worker secret binding。Cloudflare Turnstile 控制台允许的 hostname 必须与 `turnstile.hostnames` 一致，生产配置不添加 `localhost` 或 `127.0.0.1`。

Vercel 项目的 Production 环境必须持久配置 `VITE_API_BASE_URL=/backend` 与 `VITE_TURNSTILE_SITE_KEY`，不能仅在一次直接上传部署中附带 `.env.production`。后续 Git 自动构建不会继承未提交的环境文件。配置脚本同时同步两个公开变量；修改构建变量后需要重新部署。Vite 在 Vercel Production 构建缺少 Site Key 时直接拒绝构建，本机未配置 Site Key 的开发模式保持不变。验收须确认线上 JS 包含配置的真实 Site Key，仅出现小组件代码不算配置生效。

## 请求策略

| 请求 | Access JWT | Turnstile |
| --- | --- | --- |
| 普通 GET 查询 | 必须 | 不需要 |
| SSE 建立与 Last-Event-ID 重连 | 必须 | 不需要 |
| `POST /api/v1/sessions` | 必须 | `session` |
| `POST /sessions/{id}/runs` | 必须 | `task` |
| `POST /sessions/{id}/actions`、`inputs` | 必须 | `action` |
| `POST /runs/{id}/cancel` | 必须 | 不需要，保留限流与后端 owner 校验 |

前端每次受保护 POST 前获取一个新 token，通过 `X-Turnstile-Token` 发送。Worker 根据路径决定 action，调用 Cloudflare Siteverify，校验 `success`、`action` 和 `hostname`，再删除该请求头并回源。token 不能缓存、重用或跨请求转发。

取消是已授权任务的减载控制，不创建新任务；无需让用户在停止前再等待人机验证。Siteverify 请求限制为 10 秒，不可用时受保护的创建操作仍拒绝执行。发布时先更新 Worker，再发布取消不携带 token 的前端，避免新前端请求被旧 Worker 拒绝。

## 提交前失败与结果待核对

验证组件加载失败、验证取消或超时发生在业务请求发送前；公网网关明确返回人机验证拒绝时，请求也未转发至业务服务。前端以 `REQUEST_NOT_SENT` 区分这些情况，保留草稿和已有澄清选项，允许用户重新验证后手动提交，不自动重试，也不把它们标为服务端任务结果不确定。

业务请求已经发送但网络中断、响应丢失或状态无法核对时，仍保留恢复锁，通过原有会话引用只读核对，不按“未发送”处理。旧页面若没有保存任何服务端引用，仍不能猜测恢复关系或自动重放，请新建独立会话；新建不删除已有服务端任务。

## Access 策略与 ready

源码修复新增可见、可取消的验证对话框及 30 秒验证期限。关闭、请求中止、超时或 SDK 失败均不发送尚未验证的受保护请求；SDK 加载失败可以重试。相关改动需要重新构建前端后生效，不能以隔离 DOM 用例冒充真人质询通过。

公网 SSE 源站身份租约最多 30 秒，且不晚于 JWT 到期；租约结束只关闭连接、不取消任务。前端按游标重新经过 Access，健康轮换不消耗网络失败重试次数。登录重定向按认证失效处理，清理当前临时正文；这是有界重新认证，不是管理员撤销后瞬时中断所有连接。

配置脚本会把 Access 网站应用策略设为 `Explicit invited emails`，继续只允许当前白名单邮箱，并要求 Site Key、Secret 与 hostname 配置完整。配置完成不会自动把 `ready` 改为 true。

`ready=false` 时只能使用准备模式启动。必须完成白名单邮箱 OTP、受保护创建请求无 token 拒绝、过期/重复 token 拒绝、action/hostname 校验、普通 GET、SSE、断线重连、会话撤销、限流和启停回归，并保存真实证据后，才能登记当前版本 ready。取消请求单独验证 JWT、所属身份和限流，不再要求 Turnstile。旧验收记录不能覆盖加入 Turnstile 后的新版本。

`Confirm-PublicAccess.ps1` 使用 `public-access/acceptance.mjs` 的 17 项清单。`invited_login`、`revoked_session`、`turnstile_success` 需实际浏览器证据并注明 `method: "human_browser"`；缺失项、旧部署或合成身份/测试密钥不能登记为 ready。人工标签仍需验收人员如实填写，不代表脚本能够独立证明真人已经操作。

本机 `http://127.0.0.1:5190` 没有 Site Key 时不会添加 Turnstile 头，保留本地开发路径；公网 Worker 未配置 Secret 时会拒绝受保护 POST，避免缺少防护时静默放行。
