# 仅本机使用

掌柜智元的浏览器入口由 `scripts/start-platform.ps1` 根据 Compose 实际端口输出；当前本机配置为 `http://127.0.0.1:15190`。登录与业务请求必须从该前端同源入口发出，不要直接打开 API 端口，也不要沿用已停用的 `5190`。前端、FastAPI、任务 Worker 和 SSH 数据隧道在本机 Docker；MySQL、Milvus、ES 及依赖保留在服务器，通过 SSH 正向端口转发访问。原公网域名不参与本机访问，不需要备案、Cloudflare 或 Vercel 才能使用此入口。

## 更新和启动

在仓库根目录执行：

```powershell
.\scripts\start-platform.ps1 -Build
```

已有根 `.env` 与专用 SSH 密钥继续使用；若存在公网接入生成的私有 `.deploy/public-access/runtime.env`，启动脚本会一并加载其中的受控网关密钥；首次配置参考 `local.env.example`。脚本只启动 `tunnel`、`api`、`worker`、`frontend`，不迁移数据、不重建索引、不导入 PDF。所有本机容器为 `restart: "no"`，Docker 重启后手动启动。不必另开 uvicorn 或 Vite 终端。

Nginx 将 `/api/`、`/healthz` 转发给 Docker 内的 `api:8000`，保留 SSE 流式响应。应用账号开启网关校验时，前端容器从可选的私有 `.deploy/public-access/runtime.env` 读取 `ZHANGGUI_GATEWAY_SECRET`，只在容器内向 API 注入固定本机 subject；密钥不会进入浏览器资源。前端容器构建使用相对 API 地址；前端与 API 端口均只绑定 `127.0.0.1`。本机隧道不接受 API 反向转发参数，即使旧 `.env` 仍有相关键也不会重新公开接口。

只读查看运行状态和日志：

```powershell
docker compose --env-file .env -f docker-compose.local.yml ps
docker compose --env-file .env -f docker-compose.local.yml logs --tail=50 api worker tunnel frontend
```

停止本机项目，保留所有数据和缓存卷：

```powershell
docker compose --env-file .env -f docker-compose.local.yml --profile ingest --profile ops stop
```

## 服务器

服务器必须开机，所需数据容器必须运行。SSH 登录后启动：

```bash
sudo docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml up -d mysql etcd minio milvus elasticsearch
```

只停止掌柜数据容器，保留其他项目共用的 `zg-gateway`：

```bash
sudo docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml stop mysql etcd minio milvus elasticsearch
```

## 数据与公网设置

已迁移的 meta/dw/ecs、知识元数据与检索索引继续使用，不修改数据库中的业务地址或重导数据。原始 PDF 和解析缓存保留在本机，文档入库保持关闭。

本项目没有听书封面或媒体域名替换逻辑，本次不改其他仓库。既有 DNS、Vercel 绑定、路由与共享 Caddy 配置保持原状；Git push 可能触发 Vercel 静态构建，但公网入口无法再经已移除的反向通道调用本机 API。本地容器必须单独重建，不能以 Vercel 的 READY 状态判断本机部署完成。

## 2026-12-03 本机部署记录

- 已使用当前源码重建前端、后端与 SSH 隧道镜像，并启动四个本机容器；API 与隧道健康，全部重启策略为 `no`。
- 前端容器内 `vue-tsc --noEmit` 与 Vite 构建完成；页面加载资源 `/assets/index-CfMg9cDz.js`。
- 本机 Nginx 的首页、`/healthz`、`/api/v1/capabilities`、`/api/v1/analytics/tables`、知识登记和入库状态接口均返回 HTTP 200。表定义返回 5 条，知识登记总数 78；这些只读响应不等同于模型问答验收。
- 入库状态 `enabled=false`，没有启动入库容器、扫描 PDF、重建索引或调用模型。本次没有运行测试套件。
- 未重新部署云端数据服务或共享网关，没有改动 DNS、Vercel 路由及其他项目。
