# 两端容器安装记录

记录时间：2026-12-03。配置与容器已经实际部署，随后完成数据迁移与内容核对；未执行业务问答验收或测试套件。迁移详情见 `data-migration-20261203.md`。

## 服务器

- ECS：`i-f8zdkt01e78n6tgww1al`，`cn-heyuan`，4 核 8GB。
- 目录：`/opt/zhanggui`；Compose 项目名：`zhanggui`。
- 复用已安装的 Docker 26.1.3、Compose 2.27.0；没有更改 Docker 的开机启动设置。
- 运行容器：`zg-mysql`、`zg-milvus`、`zg-etcd`、`zg-minio`、`zg-elasticsearch`、`zg-gateway`。网关只负责 HTTPS 与转发，不运行 Python 业务。
- 镜像：MySQL `8.0`、Milvus `v2.4.0`、etcd `v3.5.5`、MinIO `RELEASE.2025-04-22T22-12-26Z`、ES `8.19.10` 加现有同版本 `analysis-ik`。
- MySQL、Milvus、ES 健康检查通过；MinIO、etcd 进程运行。ES 集群状态为 green。
- 数据端口仅监听服务器 `127.0.0.1`；专用 SSH 用户 `zg-tunnel` 只允许转发到项目所需的三个数据端口，无远程命令权限。
- `vm.max_map_count=262144`，配置位于 `/etc/sysctl.d/90-zhanggui.conf`。
- 空闲时整机 used 内存约 2.3GB，available 约 5.1GB；系统盘约已用 15GB、可用 24GB。这是启动快照，不是业务负载峰值。
- 其他项目已有容器保持原状态，没有删除容器、卷或复用其数据库口令。

## 本机

- 复用现有 Docker Desktop，手动启动了 Docker 引擎。
- Compose 文件：`docker-compose.local.yml`，项目名沿用 `zhanggui-offline`，保留原文档缓存卷归属。
- 运行容器：`zhanggui-offline-frontend-1`、`zhanggui-offline-api-1`、`zhanggui-offline-worker-1`、`zhanggui-offline-tunnel-1`。
- 页面：`http://127.0.0.1:5190`；API：`http://127.0.0.1:8000`。
- 当前仅使用本机入口 `http://127.0.0.1:5190`。原 `https://ask.takagihub.online/` 及其 API 源站链路不再用于开发；本机 SSH 脚本移除了 API 反向转发，保留访问服务器数据的正向通道。历史公网响应记录见 `public-routing.md`，不代表当前公网可用。
- 前端镜像已完成 Vue/TypeScript 编译与 Vite 构建；API 和 Worker 使用当前源码构建的同一个后端镜像。
- 页面、Nginx 代理的 `/healthz`、知识库入库状态接口均返回 HTTP 200。
- 四个数据库连接均已通过只读 `SELECT 1` 连通检查，Milvus 列举集合成功，ES 健康接口 HTTP 200。本机模型网关的模型列表接口 HTTP 200；未调用聊天、Embedding 或 Rerank。
- `.env` 已补齐本部署连接配置；私钥与 known_hosts 位于被 Git 忽略的 `deploy/ssh/`。原 `.env` 备份和部署凭据保存在被忽略的 `.deploy/`，不提交或外发。

## 数据范围

- 新建 `zg_platform`、`zg_meta`、`zg_dw`、`ecs` schema；平台 `0001/0006/0007` 加法迁移已执行，共 10 张平台表。
- `zg_app` 只读写平台库；`zg_migrate` 负责平台 DDL；问数数仓与客服账号只授予对应 schema 的 SELECT；入库账号只授予入库四表 SELECT/INSERT/UPDATE。
- `zg_meta` 4 表 33 行、`zg_dw` 5 表 246 行、`ecs` 17 表 4292 行已导入；平台知识元数据四表共 327 行已迁移。30 张迁移表均完成 UTC 会话下的逐表行数与内容指纹核对。
- Milvus 四个集合共 394 条可见记录已迁移，包括旧知识 120 个切片、7 个名称向量以及问数字段/指标向量 244/23 条；ES 两个业务索引共 448 条文档已迁移。均已回读核对内容指纹。
- 原始 PDF、图片、解析产物与本机缓存卷未上传；旧会话、任务、消息与客服 checkpoint 不在本次数据迁移范围。知识登记的失败、待 OCR、排队等状态按源记录保留，没有伪造发布状态。
- 旧知识集合在目标端使用显式主键，保留原切片和名称 ID；新入库仍使用独立的 v2 集合。ES 单节点副本数设为 0，当前集群为 green。上述迁移核对不等同于真实业务问答验收。
- 文档入库未启动，`KNOWLEDGE_INGEST_ENABLED=false`，没有处理 PDF 或消耗模型配额。

## 手动启停

共享 `zg-gateway` 已按最新要求设为 `restart=always`，Docker 开机启用，现有进程未因修改策略而重启，三个站点与证书未改动。原始网关 Compose 与发票项目的共享策略覆盖文件均已同步为 always。网关以 `shared-gateway` profile 与掌柜手动启停隔离，其他掌柜容器仍为 restart=no。未重启服务器做验证，未新增循环任务。

本机在仓库根目录启动：

```powershell
.\scripts\start-platform.ps1
```

更新本机应用代码后：

```powershell
.\scripts\start-platform.ps1 -Build
```

停止本机项目：

```powershell
docker compose --env-file .env -f docker-compose.local.yml --profile ingest --profile ops stop
```

SSH 登录服务器后启动数据服务：

```bash
sudo docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml up -d mysql etcd minio milvus elasticsearch
```

SSH 登录服务器后只停止本项目数据容器，保留数据卷和共享网关：

```bash
sudo docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml stop mysql etcd minio milvus elasticsearch
```

## 部署期间的连接恢复

服务器直连 Docker Hub 超时，改用可达的镜像分发源拉取 MySQL、Milvus；ES 基础镜像从 Elastic 官方仓库取得。IK 程序及 `config/analysis-ik` 词典配置从本机已使用的镜像中提取，传输后核对 SHA-256，再于服务器本地构建 ES 镜像。数据导入期间发现初次镜像遗漏词典配置，已补齐并重建，保留数据卷。

Workbench 的 OSS 文件传输出现网络 I/O 超时，插件改走既有 Workbench 命令通道分块传输。没有更换云账号、搜索其他 OAuth 凭据、修改全局镜像源或公开额外数据端口。

本记录中的数据迁移与云端安装未重复执行；本机版本更新记录见 `local-development.md`。
