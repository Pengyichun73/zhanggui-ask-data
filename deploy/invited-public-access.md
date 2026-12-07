# 掌柜智元受邀公网部署

## 架构与范围

```mermaid
flowchart LR
    Browser[公网浏览器] --> Access[Cloudflare Access 邮箱验证码]
    Access --> Worker[掌柜 Worker 校验 JWT 与同源路由]
    Worker --> Vercel[现有 Vercel 前端]
    Worker --> OriginAccess[专用 Service Token 保护的源站]
    OriginAccess --> Tunnel[Named Tunnel 与源站 AUD 校验]
    Tunnel --> Proxy[本机回环受限代理]
    Proxy --> API[本机 FastAPI 与业务 Worker]
    API --> SSH[严格主机密钥校验的 SSH 私有通道]
    SSH --> Data[既有 ECS 数据库与检索服务]
```

公网网页为 `ask.takagihub.online`，本项目源站为 `ask-origin.takagihub.online`。Worker 使用固定配置的 Vercel 与源站地址，不从客户端参数决定回源目标。Vercel 继续只承载前端；本机关闭、休眠、断网或依赖停止会导致业务不可用，不回退旧公网 API。

2026-12-04 最新核查确认：根域权威 NS 已是 Cloudflare，Zone 为 Active，DNSSEC 已为 active；公网父区 DS 的 KeyTag、算法和摘要与 Cloudflare 公布记录一致。早期快照中的 disabled 状态已过时。本次没有重复启用 DNSSEC、生成密钥或添加 DS，也没有修改注册商、根域 NS 或其他项目解析。DNSPod 中旧 NS 记录不代表实际权威 NS。普通子域共享域名级 DNSSEC，无需为掌柜单独添加 DS。

资源标识与凭据只保存在被忽略的 `.deploy/public-access/`，来自本项目实际云资源查询。复用了现有账户、Zone、Access 组织和邮箱验证码提供方；掌柜使用自己的应用、Service Token、Tunnel、Worker 和限速命名空间。参考听书的处理方式，没有复制听书资源绑定或业务路由。

## 身份与业务边界

当前继续采用当前 Cloudflare 登录账号的邮箱白名单 + 一次性验证码，只有白名单邮箱可以进入。Turnstile 保护创建会话、提交任务和客服交互；取消任务不再要求重新完成人机验证，继续由 Access JWT、Worker 限流和后端任务所属身份校验保护。普通 GET 与 SSE 继续校验 Access JWT。完整配置见 `public-turnstile.md`。

当前后端没有独立业务登录、管理员或会员体系。原本本地模式固定使用 `local-user`，不能直接向多名访问者公开。本次公网模式设为 production：受限代理再次验证网页 Access JWT 后，向后端提供可信代理凭据和 subject；后端验证凭据，使用 subject 的散列区分会话与任务所有者。本地模式仍保持原行为，不迁移或重写旧会话。

Access 不赋予管理员、会员或真实客户身份。知识库、数仓与默认客服演示账号继续遵守原业务规则，并非为每个受邀邮箱创建独立业务数据。会话/任务隔离不等同于完整的多租户业务授权。

公网只放行当前前端所需的会话、任务、SSE、知识查询和问数元数据接口。手动 SQL 预览、schema prompt、管理端、内部端点、任意代理不对公网开放。代码中没有实际后端上传、媒体读取或 WebSocket 端点，因此没有添加虚构的上传、媒体或 WebSocket 路由；前端本地文件操作不会因接入而变成远程上传。

JSON 总请求体上限为 1 MiB，原有 query、字段类型、数据库只读约束与业务校验不变。SSE 保留 Last-Event-ID，关闭共享缓存并透传流。Worker 和回环代理使用同一份 `routes.mjs`，拒绝重复编码、残留编码、反斜线及穿越路径，清理伪造代理身份和回源凭据。业务 Authorization 和非 Access Cookie 按需保留；Vercel 静态回源不携带业务身份。

网页 JWT 校验 RS256 签名、固定 issuer、audience、有效期和 subject。源站由另一 Access 应用仅允许专用 Service Token，连接器开启 Protect with Access 并校验源站 AUD；网页 JWT 不被源站服务身份替代。本机代理还验证 Worker 转发的原网页 JWT。没有把邮箱请求头或仅存在的 JWT 头当作认证。

Worker 默认 URL 和预览 URL 已关闭。Vercel 项目级防火墙仅允许带专用回源密钥的请求，覆盖默认、部署及分支域名；仅保留域名证书验证路径的 GET/HEAD 例外。该密钥不进入前端构建。

Worker 使用本项目独立的 Rate Limiting 绑定，默认每位已认证访问者每分钟 120 次 API 请求、10 次任务/交互提交，返回 429。命名空间与阈值保存在私有部署清单。它是各 Cloudflare 地点的近似限速，不是严格全局消费预算。没有修改听书现有限速规则或启用全站五秒盾。

## 配置、发布与恢复执行

当前已核实的私有绑定保存在 `.deploy/public-access/deployment.json`。首次在另一机器恢复时，需要先恢复本项目私有配置、既有 SSH 私钥与可信 known_hosts；不要因为配置缺失自动新建资源或旋转密钥。

在项目根目录执行：

```powershell
.\scripts\Configure-PublicAccess.ps1
```

若连接器尚未复制到本项目私有目录，可用 `-CloudflaredPath` 指定本机已有 cloudflared.exe。脚本校验复制哈希，不自动下载安装。配置目录 ACL 限制为当前用户、SYSTEM 与本机管理员。

配置当前邮箱白名单与 Turnstile：

```powershell
.\scripts\Configure-PublicAccess.ps1 -InvitedEmails 'pengyichun0703@gmail.com'
```

配置前必须在被 Git 忽略的 `.deploy/public-access/deployment.json` 保留当前 Cloudflare 登录账号邮箱，并填写 Turnstile public Site Key；对应 Secret 保存到 `.deploy/public-access/turnstile-secret.json`。配置脚本会在发布前要求这些值完整；不会输出 Secret。

配置流程先保存当前 DNS、Zone、Access、Vercel 防火墙及项目快照，再配置限制策略、发布 Worker 和当前前端源码，最后开放本项目路由。保留根域及其他项目记录。Vercel 使用现有项目，前端部署为当前本地源码上传，不是重建旧 Git 提交；配置脚本本身不自动提交或推送 Git。后续经授权提交的发布，以对应 Git 提交与私有发布记录为准。

Vercel 构建根为 frontend，使用 npm ci、npm run build、dist，并继承查询到的现有项目 Node 版本。公开构建变量仅有 `VITE_API_BASE_URL=/backend`，通过上传集内的生产配置绑定。当前托管工具的显式 Node 参数枚举落后于项目 Node 26，因此不传该覆盖参数，不擅自降级项目。

发布检查点包含源文件、构建配置和环境指纹。只恢复同指纹的进行中部署；成功、失败、取消与被替代状态分别归档。当前线上目标发生变化时，不永久复用旧成功部署。发布操作及启停操作使用同一生命周期锁，防止同项目并行控制。

## 按需启动

首次部署准备或尚未完成业务验收的版本：

```powershell
.\scripts\Start-PublicAccess.ps1 -ForSetup -Build
```

已经登记本版本实际验收记录后的日常启动：

```powershell
.\scripts\Start-PublicAccess.ps1
```

源码或镜像变化后使用 `-Build`。默认先核对现有镜像依赖清单，只构建应用更新层；复用已安装依赖，不拉取或重新安装。依赖清单确实变更或首次安装时，审查后显式使用 `-Build -RebuildDependencies`。构建和运行源指纹或镜像 ID 不匹配时停止，不默默运行旧代码。

顺序为：核对发布与本机 Docker → 查询绑定 ECS，必要时仅由此启动流程启动已有实例 → 等待运行和当前公网 IP → 原子更新私有连接 → 仅启动掌柜五个云中间件 → SSH 容器 → API 和业务 Worker → 数据连接就绪 → 回环代理 → Tunnel `/ready`。

ECS 查询核对固定地域、实例、状态和资源锁；无 IP、查询失败、认证失败或异常状态时停止，不使用缓存地址，不购买 EIP、扩容或更改带宽。SSH 使用固定 HostKeyAlias，别名仅迁移自该实例旧地址的既有可信主机密钥；保持 StrictHostKeyChecking=yes，主机密钥改变必须人工核实。

启动只做必要的运行就绪诊断：四个数据库 SELECT 1、ES 集群健康、Milvus 连接及连接器就绪，不运行测试套件、不创建会话、不上传数据、不调用模型。模型网关沿用已有本机配置，应保持可用；知识入库与重建索引不会启动。

进程复用检查可执行路径、项目脚本、配置/令牌文件参数和实际就绪状态；配置、源码或启动参数不符时要求先显式停止。PID 文件丢失时按同样身份找回。启动失败只停止本次新建进程、新启动的本项目容器和中间件，不回收复用进程，不自动停止整台共享 ECS。

公网模式与原本地模式共用掌柜 Compose 项目，不同时启动两套身份模式。公网 API 不接受本机页面伪造身份；公网模式下本机浏览器也应使用受邀域名。

## 停止与计费

仅关闭公网入口：

```powershell
.\scripts\Stop-PublicAccess.ps1
```

同时停止本项目本机容器和 SSH：

```powershell
.\scripts\Stop-PublicAccess.ps1 -LocalDependencies
```

需要连掌柜云端数据容器也停止时显式加参数：

```powershell
.\scripts\Stop-PublicAccess.ps1 -LocalDependencies -CloudMiddleware
```

先停止连接器再停代理，确认进程已退出后才处理依赖。停止限制为 `zhanggui-offline` 的本机服务和 `zhanggui` 的五个数据服务，不停止共享 zg-gateway、发票、听书容器，不删除卷。无法确认退出或 PID 被别的进程占用时明确报错。

这些命令不停止 ECS，不等于停止服务器计费。共享实例整机停机需要另外明确授权；不配置自动关机或周期性任务。

## 验收与日常开放

本轮先完成必要构建与有限只读接入检查，随后依据本人明确的完整验收授权执行协议测试、后端回归和项目启停检查。本人完成验证码并确认登录，提供同源知识文档 GET 成功响应，并在公网页面提交一次订单查询。匿名访问、防绕过、生产资源哈希与已知密钥排查也已执行。云配置回读、构建 READY、连接器就绪与业务读取分别记录，不能互相替代。

已核对 DNS/TLS、白名单与拒绝、应用会话撤销后重新认证、Vercel/源站绕过、线上资源哈希、业务身份与只读接口、公网 SSE 请求、Tunnel 断开失败、重复启动及仅本项目停止。Last-Event-ID 续传由协议测试和现有任务回放验证，没有另外演练浏览器物理断网重连，也没有提取或回放旧 Access 令牌。WebSocket、媒体及上传因当前无真实后端端点，不编造验收结果。

实际验收记录应保存为私有 JSON：顶层包含 `operator`、`executedAt`、`stackFingerprint`、`vercelDeploymentId`，`checks` 包含 `dns_tls`、`invited_login`、`denied_anonymous`、`revoked_session`、`vercel_bypass_denied`、`origin_bypass_denied`、`published_asset_hashes`、`business_identity_and_readonly`、`sse`、`tunnel_stop_fail_closed`、`repeated_start`、`scoped_stop_data_preserved`。每项包含实际 `status` 和 `evidence`，不能用未执行的 passed 占位。

```powershell
.\scripts\Confirm-PublicAccess.ps1 -EvidencePath '.deploy/public-access/acceptance.json'
```

该命令只核对版本和记录完整度，不执行测试，不生成成功证据。2026-12-04 已登记当前源码与前端部署对应的实际记录，ready 为 true，可使用普通日常启动。没有匹配当前版本的实际验收时，普通启动拒绝开放，准备流程仍需明确 -ForSetup。每次重新配置发布都会撤销旧 ready 状态。

## 访问统计与日志

- Cloudflare 控制台选择本项目 `zhanggui-access-gateway`，在 Workers & Pages 的 Metrics/Analytics 查看请求、错误与 CPU 用量。这里统计 Worker 请求/调用，不是独立访客、后端成功任务或 AI Token 消费；不要将整个账户或其他 Worker 的统计归给掌柜。
- Zero Trust 控制台在 Insights / Logs 的 Access 登录日志中，按 `Zhanggui invited website` 应用和时间过滤，查看邮箱认证与允许/拒绝决策。Access 登录次数不是页面浏览量，也不是实际业务成功次数。控制台菜单名称可能随版本调整，应以当前应用筛选为准。
- Zone 的 Security / Analytics / Events 中，按 `ask.takagihub.online` 与 `ask-origin.takagihub.online` 主机名过滤 WAF、安全事件。域名级概览包含听书和发票流量，不应直接作为掌柜统计。Worker Rate Limiting 返回的 429 不保证逐条出现为 WAF 事件。
- 后端结构化日志使用 `docker compose --env-file .env --env-file .deploy/public-access/runtime.env -f docker-compose.local.yml -f docker-compose.public.yml logs --tail 100 api worker` 按需查看。事件用于诊断请求、任务和模型调用，不记录原始提问或凭据；不要将全部日志直接外发。
- 本机代理和连接器运行诊断保存在私有目录的 `origin.*.log`、`cloudflared.*.log`。Worker 未启用持久化请求日志或新增 Logpush，也未创建定时采集任务。免费套餐的保留期、采样和统计精度以当前控制台显示为准，不承诺完整审计留存。

朋友后续在本项目 Access 应用的 Explicit invited emails 策略中添加具体邮箱，保留 8 小时会话；Access 只控制进入资格。移除访问时，在同一策略移除邮箱，并撤销该项目应用会话；操作前核对范围，避免影响其他项目。已执行本项目应用令牌撤销，并确认随后出现新的本人登录审计。仅撤销应用令牌不会注销 Access 全局会话；邮箱仍在白名单时，刷新可能通过全局会话直接重新认证，不一定再次发送验证码。不能以直接进入页面认定撤销失败，也不能只撤销令牌而保留白名单来实现永久移除。

## 恢复原则

先用停止脚本关闭本项目连接器，保留 Access、源站保护和 Vercel 防火墙，优先保持失败关闭。私有备份包含 deployment、binding、secrets、service-token、SSH 可信文件、运行配置和 snapshots；其中有凭据，需加密备份，不能放入 Git、截图或日志。

配置中断后再次执行 Configure，会复用已创建资源和匹配的部署。创建部署前先保存 intent；若请求结果不明且没有部署 ID，后续执行会要求从 Vercel 实际部署列表核对 ID、源码与构建指纹后恢复检查点，不直接重复创建。Token 只可在创建时读到，若服务端已有本项目 Token 而本机密钥丢失，脚本要求恢复备份，不重复创建。恢复应用时使用兼容公网身份校验的已记录镜像/源码，重新构建或发布并完成对应版本验收，不把 APP_ENV 改回 local 绕过认证。

DNS 恢复只处理本项目变更：ask 的 proxied 状态与新增 ask-origin 记录。根域已由其他项目共同使用，不恢复根域旧 NS，不整区覆盖快照。不要删除其他项目迁移后新增的解析。旧 ask-api 记录不作为自动备用源站。

## 2026-12-04 实际执行记录

- 已复用当前 Zone、Vercel 项目和河源 ECS；新增掌柜自己的 Access 应用、Service Token、Named Tunnel、Worker 和限速绑定。
- 当前前端源码以本地上传方式发布，生产部署 `dpl_7zHy4MwJWZTj88h8cySg3k2Bo6Tg` 已 READY；没有提交或推送 Git。本地检查点记录上传源与构建配置指纹，生产别名回源取得的 JS/CSS 均与本次本机构建 SHA256 一致。部署专属域名另有 Vercel 认证跳转，其响应不当作资源内容比较。
- 云配置回读确认网页为具体邮箱白名单、源站为 Service Token 策略、连接器开启 AUD 校验、Worker 默认/预览 URL 关闭、Vercel 回源防火墙 active；本项目以外 DNS 记录保持原值。
- 通过项目脚本实际启动了掌柜五个云数据服务和本机 SSH、API、业务 Worker、受限代理及 Tunnel。四个数据库、ES 和 Milvus 连接就绪，连接器 /ready 成功；没有启动知识入库、重新导入业务数据或调用付费推理。
- 本轮修复了 Worker 不支持 `redirect: error` 导致取公钥前抛错的问题，改为 manual 并拒绝非 2xx 响应，完整验签与白名单不变。修复代码已回读确认，随后本人确认登录成功。
- 已登录浏览器的同源文档查询返回一条记录、总数 78，证实 Access → Worker → Service Auth → Tunnel → 本机受限代理 → 后端数据库读取成功。仅保存返回结构、数量和状态，不保存文档名称或内容。queued 为已有登记状态，不代表本轮启动入库。
- 匿名网页请求返回 Access 登录跳转；默认 Vercel 域名及伪造回源密钥均返回 403；部署域名另有认证跳转；源站无 Service Token 返回 401，只有 Service Token 或伪造用户身份返回 403，未知及内部 API 返回 404。已知平台密钥、Service Token 与 Tunnel 令牌未在生产 JS/CSS 中发现，不宣称完成通用凭据扫描。
- 当前版本受邀公网访问已打通，实际验收记录已登记，ready 为 true。本人提交的订单查询属于只读业务流程，平台正常保存会话、任务、事件及 checkpoint；没有修改订单或启停其他项目服务。
- 私有运行与配置回读记录为 `.deploy/public-access/completion-report.json`、`limited-acceptance.json`、`finite-read-check.json`、`signing-keys-fix.json`、`connection.json` 和 `backend-build.json`；这些文件不进入 Git。

### 完整验收结果

收到完整验收授权后，已执行项目启停、丢失 PID 文件恢复识别、重复启动、Tunnel 断开失败关闭和恢复，以及包括云数据服务的完整停止/启动。73 项生命周期断言全部通过；入口断开返回 502，不返回业务内容；恢复后只有 Service Token、没有网页用户身份的源站请求返回 403。其他项目容器状态与容器 ID 保持原样，掌柜平台表停止前后的只读内容指纹相同，没有删除卷或停止整台 ECS。证据为 `.deploy/public-access/full-acceptance/lifecycle.json`。

SSE 和 HTTP 流相关协议检查 19 项通过，包括终态事件、Last-Event-ID 续传、无效游标拒绝及流异常日志。另以现有数据库中的历史本地任务进行了只读后端回放：3 个事件有序、游标续传返回剩余 1 个事件，终态流正常结束，没有数据库写入。完整后端回归为 319 passed、1 skipped，包含上述协议检查；跳过的是需显式启用的 MySQL 集成套件，另有 7 条已有 datetime.utcnow 弃用警告。

本人随后在 `https://ask.takagihub.online/#/service` 提交“查一下我的订单”。只读检查确认任务所有者使用 Access 身份，流程为 query_order_detail，已生成 8 个订单选项，当前为 waiting_input；这是正常等待选择订单，不是任务卡住。该任务持久化了序号 1、2、3 的 queued、started、waiting_input 事件；真实浏览器的 SSE 端点请求与随后任务快照请求均返回 200。Worker 汇总 model_calls=0，没有新增付费模型调用。没有重复提交或自动选择订单，没有另行验证浏览器事件呈现与物理断网重连。证据为 `.deploy/public-access/full-acceptance/public-sse.json`。

掌柜网页应用于 08:15:56 UTC 完成 revoke_tokens，只撤销该应用签发的令牌，没有调用账号级注销或撤销其他项目。本人报告刷新后直接进入，项目 Access 审计于 08:18:11 UTC 记录了新的本人允许登录，与仍有效的全局会话重新认证相符；没有捕获旧令牌进行重放。审计与撤销记录位于 `.deploy/public-access/full-acceptance/`。

最终核查确认父区 DS 与 active DNSSEC 匹配、TLS strict 与最低 1.2、匿名 HTTPS 返回 Access 跳转、源码与后端构建及运行代理指纹匹配、Tunnel 就绪。12 项必需验收记录保存在 `.deploy/public-access/acceptance.json`，并经 Confirm-PublicAccess 登记为 ready=true；历史 acceptance-in-progress.json 仅保留过程快照，不代表最终状态。后续修改源码、构建配置或云配置时应按受影响范围重新发布和验收，不将本次结果自动继承给新版本。

### 后续停机发布

本人随后授权停止本项目服务器容器，并提交、推送及发布当前前后端。服务器范围包括掌柜五个数据服务和旧应用容器，不包括共享 zg-gateway 或其他项目；本机入口和应用随依赖有序停止，不删除卷、不停止整台 ECS。服务器依赖保持停止时，即使 Vercel 前端 READY、后端镜像与容器配置已更新，也不代表业务在线。

该次发布的提交、远端核对、Vercel 部署及本机镜像记录位于私有 `.deploy/public-access/release.json`。前端仍采用现有项目的源码上传，上传集绑定已推送提交；不创建重复项目。后端更新应用层并创建停止状态的本机容器，不为通过健康检查自动重启服务器依赖。部署过程中不重新运行自动化测试或提交真实业务任务；历史验收保留，新的前端部署不会自动继承旧部署的 ready 标记。

恢复时，先核对发布记录；未登记新部署验收的版本使用 `Start-PublicAccess.ps1 -ForSetup`，它会明确启动项目依赖并实时查询 ECS 地址。实际接入核查后再登记新部署对应的验收，不能直接修改 ready 字段绕过。停容器不会停止 ECS 计费。

## 架构决策

| 决策 | 原因与代价 |
| --- | --- |
| 复用现有 Vercel 前端和共享 ECS，仅本机运行业务 | 避免迁移数据库/存储和购买新实例；本机离线时业务不可用 |
| Access 网页与源站分开应用 | 网页邮箱资格与源站服务身份分离；需维护两个 AUD 和专用凭据 |
| Worker 与受限代理分别校验网页 JWT | 连接器服务身份不替代最终访问者；增加少量验签开销 |
| 公网后端改用可信身份，保留本地模式 | 复用既有 owner_id 过滤，不改 ORM；不等于引入业务账户/角色体系 |
| 项目自己的限速绑定与严格路径白名单 | 少数受邀访问者无需大型网关；近似限速不承诺严格消费上限 |
| 保存私有绑定、检查点和恢复快照 | 断线可恢复，不重建资源；私有备份必须妥善保管 |
