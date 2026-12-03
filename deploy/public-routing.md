# 公网前端连接本机 API（历史配置）

2026-12-03 已切换为仅本机使用。当前入口为 `http://127.0.0.1:5190`，本机隧道脚本已移除 API 反向转发；下文仅记录此前的公网设置与当时响应，不代表现在可用，也不能按其中步骤恢复现行本地部署。DNS、Vercel 既有规则和共享网关未删除，其他项目不受影响。当前操作步骤以 `README.md` 为准。

## 当前入口

- 前端：`https://ask.takagihub.online/`，继续由原 Vercel 项目提供。
- 首次登录：`https://ask.takagihub.online/api/login`。浏览器提示 HTTP Basic 登录，验证后返回工作台。
- 登录账号与口令：本机根 `.env` 中的 `PUBLIC_API_USERNAME` / `PUBLIC_API_PASSWORD`。另外生成了被 Git 忽略的 `.deploy/public-api-access.txt`，供本人本机查看；不把该文件外发或提交 Git。
- 本机直接访问 `http://127.0.0.1:5190` 的方式保留，不经过公网网关。

只有一个个人项目操作身份。网关限制业务接口访问，后端仍使用原有 local-user 身份，不将该方案描述为企业多用户认证。

## 接线结构

```text
浏览器
  └─ HTTPS ask.takagihub.online（Vercel 原前端）
       └─ /api/*、/healthz 生产路由
            └─ HTTPS ask-api.takagihub.online（服务器 Caddy，访问口令校验）
                 └─ 服务器 127.0.0.1:18000
                      └─ SSH 反向转发至本机 Docker 的 api:8000
                           └─ API / Worker 通过原 SSH 正向通道访问服务器数据服务
```

Python API、业务 Worker 和文档处理均保留在本机。服务器增加轻量 Caddy 网关，仅负责 HTTPS、访问校验与转发；MySQL、Milvus、ES 的端口继续只绑定服务器回环地址。

## 已应用配置

- DNSPod 新增独立 `ask-api` A 记录指向当前 ECS，不修改 `ask` 前端记录或其他项目解析。
- ECS 安全组只新增 TCP 80/443 入站，用于 HTTPS 和证书签发；没有开放数据库端口。
- Caddy 自动签发并持久化 TLS 证书，使用 HTTP/1.1、HTTP/2；只处理业务 API、登录及健康路径，其余路径返回 404。
- 网关只保存 bcrypt 口令哈希。业务接口响应禁止缓存；转发前移除网关的 Authorization，避免把访问口令传给 Python 应用。
- 网关访问日志删除请求、响应头对象，不记录请求正文；保存在 Caddy 数据卷中，按 5MiB 轮转，保留两份归档。
- SSH 专用 key 的反向监听限制为 `127.0.0.1:18000`，不会把本机 API 直接监听在服务器公网地址上。
- Caddy 使用 `flush_interval -1`，保留 SSE 流式转发；本次未发起实际模型任务或 SSE 业务验收。
- Vercel 项目规则已暂存、回读并提升到生产，版本和两条规则保存在 `public-routing.json`。规则独立于静态前端构建，不需要为了这次接线重新构建前端。
- 没有修改前端 API_BASE_URL，没有把访问口令写入 VITE_* 或浏览器构建资源。

## 手动启动与停止

服务器日常启动掌柜智元数据服务，不操作共享网关：

```bash
sudo docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml up -d mysql etcd minio milvus elasticsearch
```

共享网关已独立标记为 `shared-gateway` profile，容器策略为 `restart=always`，Docker 服务已启用开机启动。服务器及 Docker 重启后自动恢复网关，其他掌柜服务仍手动启动。需手工恢复网关时：

```bash
sudo docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml --profile shared-gateway up -d gateway
```

本机在仓库根目录启动 API、Worker、前端及带双向转发的隧道：

```powershell
.\scripts\start-platform.ps1
```

本机代码或隧道脚本更新后，需要重建时：

```powershell
.\scripts\start-platform.ps1 -Build
```

本机关闭或隧道停止后，公网业务 API 会不可用，Vercel 静态页面仍可打开。只有共享网关设为 `restart=always`，掌柜其他容器仍使用 `restart=no`。没有通过重启服务器做验证，也没有新增循环任务。网关始终在线不代表本机 API 或数据库已经启动。

服务器只停止掌柜智元数据服务，保留数据卷和三个项目共用的网关：

```bash
sudo docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml stop mysql etcd minio milvus elasticsearch
```

不要将 `docker stop zg-gateway`、带全部 profile 的整组停止或 `down` 当作单个项目的停止命令；共享网关停止会同时影响三个项目的公网入口。

本机停止本项目：

```powershell
docker compose --env-file .env -f docker-compose.local.yml --profile ingest --profile ops stop
```

## 配置维护

本机 `.env` 中 `SERVER_API_FORWARD_ENABLED=true`、`SERVER_API_FORWARD_PORT=18000`。服务器的 `SERVER_API_FORWARD_PORT` 必须一致。服务器额外使用 `GATEWAY_DOMAIN`、`GATEWAY_FRONTEND_ORIGIN`、`GATEWAY_USERNAME`、`GATEWAY_PASSWORD_HASH`，模板见 `server.env.example`。

更改登录口令时，需同步本机记录与服务器 bcrypt 哈希并重启网关，仅修改本机 `.env` 不会更改已部署网关。服务器 `.env` 的哈希须加单引号，防止其中的美元符号被解释为变量。

该链路使用固定域名与持久化证书，不依赖临时隧道 URL；正常手动重启不需要重新发布 Vercel 路由。

## 本次连接证据与限制

正式域名下已确认：

| 请求 | 结果 |
| --- | --- |
| 已登录 `/healthz` | HTTP 200，ready |
| 已登录 `/api/v1/analytics/tables` | HTTP 200，5 条表定义 |
| 已登录 `/api/v1/knowledge/documents?limit=1` | HTTP 200，总计 78 条文档登记 |
| 已登录 `/api/login` | HTTP 303，返回原前端首页 |
| 未登录业务接口 | HTTP 401，包含 HTTP Basic 登录提示 |

上述完整回读使用不继承本机系统代理的连接方式。当前系统代理路径曾出现间歇超时和 Vercel 外部目标连接错误；若浏览器仍超时，可先将 `ask.takagihub.online` 加入代理直连规则。本次没有改动系统代理、VPN 或其他应用的网络配置。

## 中国内地公网入口的备案要求

当前共享 HTTPS 入口位于阿里云河源地域，属于中国内地。[阿里云官方访问规则](https://help.aliyun.com/zh/icp-filing/not-for-the-record-dns-can-access-to-different-areas)明确：未备案域名解析到阿里云中国内地服务器时，将被监测并阻断访问。固定域名、TLS 证书、Vercel 转发以及接口返回 JSON，都不能作为该入口免备案的依据。

历史 HTTP 200 仅证明当时某条链路可达，不证明未备案入口可以长期稳定对外服务。连接重置、超时和 502 也可能来自服务未运行或网络，未取得拦截证据前不能把每次失败都断言为备案原因。

长期对外使用应完成适用的备案，或将公网 HTTPS 入口迁到中国香港等非中国内地地域并核对适用要求。现有河源服务器可以继续提供受限的私有数据连接，不必迁移所有业务和数据库。本次只恢复现有服务，没有购买新云主机或改动公网域名解析。

本次仅执行配置解析、部署和连接诊断，未运行测试套件、创建业务办理或问答任务、调用付费模型。未提交 Git、Push 或生成新的静态前端部署；现有 Vercel 项目的生产路由已实际更新。
