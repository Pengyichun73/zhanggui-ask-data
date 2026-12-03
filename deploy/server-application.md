# 服务器应用容器

`docker-compose.server-app.yml` 在已有服务器上额外运行前端、API 和 Worker，复用原有数据服务，不执行迁移、导入、重建索引或知识入库。数据服务仍由 `docker-compose.server.yml` 管理。原本机应用入口可以继续使用，两端连接同一平台库，Worker 沿用已有任务租约。

应用仅监听服务器回环地址：前端 `127.0.0.1:5190`，API `127.0.0.1:18010`。沿用当前单用户身份设置，不把这些端口开放到公网，也不修改共享网关或其他项目。API 使用独立端口，避免接入历史网关的 18000 上游。需要远程页面访问时，使用受控 SSH 本地转发。

三个应用容器采用有界日志轮转，分别设置内存上限 512/768/96 MiB。它们使用 Linux host 网络访问服务器已有回环数据端口；本入口不适用于 Windows Docker Desktop。镜像标签使用完整 Git 提交号，OCI revision 必须与其一致。

## 准备

将已推送提交的干净 Git 归档解压到 `/opt/zhanggui/releases/<commit>`，导入同一提交构建的两个应用镜像，分别标记为 `zhanggui-backend:<commit>` 和 `zhanggui-frontend:<commit>`。保留旧发布目录和镜像以供回退，不覆盖服务器原有 `.env`。

参考 `server-app.env.example`，将专用运行配置保存在 `/opt/zhanggui/app.env`，权限设为 0600。复用已有应用账号，数据库连接地址使用 `127.0.0.1:3308`，保留原 schema、密码编码及只读权限。该文件含密钥，不纳入 Git 或发布源码归档。

当前 `group/auto` 来自本机模型网关。服务器运行配置将其指向私有 SSH 反向转发地址 `127.0.0.1:13425`；它仍依赖本机和该转发持续在线。不得把本机 `host.docker.internal` 原样复制到服务器，也不能据此宣称模型推理已完全独立于本机。若要独立运行，应另行配置可从服务器访问的、经过授权的模型服务与凭据。

从同一提交的 Nginx 配置生成服务器版本，仅替换监听地址和 API 上游，保留结构化脱敏日志及 SSE 设置：

```bash
sed -e 's/listen 80;/listen 127.0.0.1:5190;/' \
    -e 's@api:8000@127.0.0.1:18010@' \
    frontend/nginx.conf > /opt/zhanggui/server-app.nginx.conf
```

## 启动与更新

在发布目录执行，先将 `APP_REVISION` 设置为该目录对应的完整提交号：

```bash
export SERVER_APP_ENV_FILE=/opt/zhanggui/app.env
export SERVER_APP_NGINX_FILE=/opt/zhanggui/server-app.nginx.conf
docker compose -f docker-compose.server-app.yml config --quiet
docker compose -f docker-compose.server-app.yml up -d --no-build --wait --wait-timeout 120 api frontend
docker compose -f docker-compose.server-app.yml up -d --no-build worker
docker compose -f docker-compose.server-app.yml ps
curl --fail http://127.0.0.1:5190/healthz
```

启动不自动迁移平台表，不创建入库服务。更新前确认没有活跃任务，并保存当前发布标识；失败时切回旧目录及其 `APP_REVISION`，重建三个应用容器，保留数据服务和卷。部署核验应同时检查源码哈希、镜像 revision、HTTP/SSE、模型网关连通性及实际 Worker 日志，健康接口成功不能替代业务验收。

API 和前端使用健康检查等待；Worker 单独启动并核对运行状态与任务完成日志。服务器现有 Compose 2.27 对显式禁用健康检查的 Worker 使用 `up --wait` 会返回错误，即使该进程已经启动；不要因此重复部署或重启数据库。
