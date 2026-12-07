# 掌柜智元公网 Access 与 Turnstile

当前公网认证采用两层：Cloudflare Access 使用当前邮箱白名单和一次性验证码控制进入；Turnstile 保护创建状态或提交业务任务的 POST 请求。普通读取接口和 SSE 只校验 Access JWT。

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

## Access 策略与 ready

源码修复新增可见、可取消的验证对话框及 30 秒验证期限。关闭、请求中止、超时或 SDK 失败均不发送尚未验证的受保护请求；SDK 加载失败可以重试。相关改动需要重新构建前端后生效，不能以隔离 DOM 用例冒充真人质询通过。

公网 SSE 源站身份租约最多 30 秒，且不晚于 JWT 到期；租约结束只关闭连接、不取消任务。前端按游标重新经过 Access，健康轮换不消耗网络失败重试次数。登录重定向按认证失效处理，清理当前临时正文；这是有界重新认证，不是管理员撤销后瞬时中断所有连接。

配置脚本会把 Access 网站应用策略设为 `Explicit invited emails`，继续只允许当前白名单邮箱，并要求 Site Key、Secret 与 hostname 配置完整。配置完成不会自动把 `ready` 改为 true。

`ready=false` 时只能使用准备模式启动。必须完成白名单邮箱 OTP、受保护创建请求无 token 拒绝、过期/重复 token 拒绝、action/hostname 校验、普通 GET、SSE、断线重连、会话撤销、限流和启停回归，并保存真实证据后，才能登记当前版本 ready。取消请求单独验证 JWT、所属身份和限流，不再要求 Turnstile。旧验收记录不能覆盖加入 Turnstile 后的新版本。

`Confirm-PublicAccess.ps1` 使用 `public-access/acceptance.mjs` 的 17 项清单。`invited_login`、`revoked_session`、`turnstile_success` 需实际浏览器证据并注明 `method: "human_browser"`；缺失项、旧部署或合成身份/测试密钥不能登记为 ready。人工标签仍需验收人员如实填写，不代表脚本能够独立证明真人已经操作。

本机 `http://127.0.0.1:5190` 没有 Site Key 时不会添加 Turnstile 头，保留本地开发路径；公网 Worker 未配置 Secret 时会拒绝受保护 POST，避免缺少防护时静默放行。
