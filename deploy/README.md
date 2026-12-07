# 本机前后端 / 服务器私有数据服务

当前实际安装状态、数据范围和绝对路径启停命令见 `installation-status.md`。下文为可重复使用的部署说明。

2026-12-07 的接口修复、问数/交互分通道、缓存边界与真实响应复测见 `response-optimization.md`。默认 Worker 并发为 3（一个问数消费者、两个其他能力消费者），不是三个无差别问数任务并发。

后续仅静态实施的低延迟改造见 `latency-optimization-plan.md` 和 `latency-optimization-report.md`；该轮未测试、未构建、未启动或部署，不能沿用上一轮实测作为新版性能验收。

受邀公网模式使用 Cloudflare Access、Worker、Named Tunnel、本机受限代理和现有 Vercel，完整启动、停止、发布、验收与恢复说明见 `invited-public-access.md`。该模式保持知识入库关闭，当前版本的真实执行状态应查看私有配置报告，不能把历史安装记录当作本次业务验收。

服务器前端、API 和 Worker 的可选完整发布入口为 `docker-compose.server-app.yml`，步骤与运行边界见 `server-application.md`。该入口复用现有数据服务，仅监听回环地址，不开放新的公网入口；当前模型网关仍通过私有转发连接本机。

当前受邀公网入口为 `https://ask.takagihub.online`，使用 Vercel 前端与本机后端；启停及验收以 `invited-public-access.md` 为准。下文保留本机模式的部署说明：该模式入口为 `http://127.0.0.1:5190`，Nginx 同源转发 API/SSE。两种模式共用项目容器，应先按项目范围停止再切换；服务器继续只提供私有数据连接。`public-routing.md` 中的旧公网方案不作为当前入口。

## 部署分工

| 位置 | Compose | 服务 | 什么时候启动 |
| --- | --- | --- | --- |
| 服务器 | `docker-compose.server.yml` | `mysql`、`etcd`、`minio`、`milvus`、`elasticsearch` | 需要使用项目时手动启动 |
| 服务器 | 同上，`shared-gateway` profile | `gateway` | 其他项目共用，保持原有常驻策略；本项目本机访问不依赖它 |
| 本机 | `docker-compose.local.yml` | `frontend`、`api`、`worker`、`tunnel` | 服务器数据服务准备完成后手动启动 |
| 本机 | 同上，`ingest` profile | `knowledge-ingest` | 要处理本机 PDF 时显式启动，另需启用开关 |
| 本机 | 同上，`ops` profile | `analytics-reindex` | 仅明确需要重建问数索引时执行；会消耗模型配额并改写索引 |
| 本机 | 同上，`ops` profile | `migrate`、`flow-validate` | 分别用于显式平台建表与 Flow 校验，执行后退出 |

默认分离方案中，服务器基础设施 Compose 不包含 Python 或前端容器；本机运行应用进程，没有数据库容器。选择服务器应用入口时，在同一服务器额外运行三个应用容器。Milvus 使用的 MinIO 在服务器；原始 PDF 和解析缓存保留在本机，已发布的知识文本及索引保存在服务器。两端不区分开发/生产，只按服务职责分工。

共享 `zg-gateway` 设为 `restart: always`，由已启用开机启动的 Docker 自动恢复；其余掌柜容器仍为 `restart: "no"`、手动启动。网关属于 `shared-gateway` profile，正常停止本项目时保留它。未修改发票和听书各业务容器的重启策略，也未新增循环任务。

架构：

```text
浏览器 --> 本机 frontend（Nginx，5190）--> 本机 api（8000）
                                               │
本机 worker ------------------------------------┤
                                               ↓
                                       本机 tunnel --SSH--> 服务器 MySQL / Milvus / ES
                                               ↑
本机 PDF（只读）--> 本机 knowledge-ingest --------┘
本机产物卷 <------ 解析、分块及向量批次缓存
```

本机关闭、Docker 停止或 SSH 断开后，前后端业务不能继续使用；服务器仍保留持久化数据。下次手动启动本机应用并建立隧道后再继续。前端容器提供构建后的静态文件，不需要单独运行 Vite、uvicorn 或 Worker 终端。

API 与业务 Worker 固定关闭文档扫描。只有显式选择入库容器且 `.env` 中 `KNOWLEDGE_INGEST_ENABLED=true` 才处理文档。页面按同一平台库中入库 Worker 报告的 `actual_enabled` 和心跳年龄显示运行状态。

本机 [前置 OCR](knowledge-ocr.md) 已纳入本机 Compose，默认 `KNOWLEDGE_OCR_DEVICE=auto`，GPU 优先、启动失败回退 CPU；现有模型缓存只读共享。`start-platform.ps1 -Ingest` 在 OCR 开启时准备辅助服务；准备失败给出警告，仍允许读取 PDF 文本层，入库不依赖 OCR 健康。通过阈值的 OCR 去重补充正文，低分行丢弃；整份无可用文字仍暂停。普通平台启动不会启动 OCR。服务通过私有 Docker 网络访问 `http://ocr:8080`，不占用宿主端口，均为 `restart: "no"`，停止本机项目即可一并停止。GPU 首次构建需要 Linux 运行库；启用 OCR 不等于启用入库。

## 配置原则

- 两台机器分别维护自己仓库根目录的 `.env`：服务器参考 `deploy/server.env.example`，本机参考 `deploy/local.env.example`。不要互相复制真实配置，不覆盖已有 `.env`，只合并所需键。Python 仍通过环境变量/根 `.env` 读取配置。
- 新方案不使用派生 `.env.docker`；不要运行旧的 `prepare-docker-env.py` 将连接改到本机数据库。`start-platform.ps1` 默认本机分离模式，旧单机全套模式必须显式 `-Mode Legacy`。
- `MYSQL_ROOT_PASSWORD` / `MINIO_ROOT_PASSWORD` 不能为空；密码、SSH 私钥、模型 Key 不提交 Git。
- 新模板保留空连接串，配置后才能运行。本机四个 `LOCAL_*DATABASE_URL` 映射到 Python 标准配置，均使用 `mysql+asyncmy`、主机 `tunnel:13306`：`LOCAL_PLATFORM_DATABASE_URL` 指向 `zg_platform`，`LOCAL_ANALYTICS_META_DATABASE_URL` 指向 `zg_meta`，`LOCAL_ANALYTICS_DW_DATABASE_URL` 指向 `zg_dw`，`LOCAL_CUSTOMER_DATABASE_URL` 指向 `ecs`。密码中的 URL 特殊字符需编码。模板不含真实账号密码，缺失时不回退本机数据库。
- `KNOWLEDGE_INGEST_COLLECTION`、`KNOWLEDGE_EMBEDDING_MODEL` 等由同一份本机 `.env` 管理，查询与入库保持一致。已有知识集合与元数据不会随 Git 自动搬迁；别把同维度但不同模型的向量混用。
- 平台运行账号需要任务、会话、事件与 checkpoint 的相应读写权限；`zg_dw` 和 `ecs` 使用只读账号，`zg_meta` 查询/重建索引只需 SELECT。本机 `LOCAL_INGEST_DATABASE_URL` 使用独立入库账号，只授予平台入库四表 SELECT/INSERT/UPDATE 权限；`LOCAL_MIGRATION_DATABASE_URL` 使用具备平台建表权限的单独账号，仅显式迁移时使用。本机不需要 root 密码或订单业务库写权限。
- 本机宿主模型网关通过 `LOCAL_LLM_BASE_URL` 指向 `http://host.docker.internal:3425/v1`；容器内 `127.0.0.1` 不代表宿主机。网关须允许 Docker 网络访问；若使用云模型，填写其实际可达地址。不要为了本机调用将网关未鉴权端口暴露公网。
- 知识向量仍调用已有硅基流动 API（外发切片文本并消耗配额）；解析/分块在本机容器完成，OCR 优先使用本机 GPU，CPU 兜底，不部署本地生成式大模型。不启用 GraphRAG/Qdrant/MongoDB。

## 服务器准备与手动启动

需要 Docker Compose 2.24.4 或更新版本（使用 extends 和 `!override`），在服务器仓库根目录执行；不要再把两套 YAML 通过 `-f` 合并，它们是两个独立入口。

先按 `deploy/server.env.example` 配置服务器根 `.env`。服务器只需数据库、MinIO、ES 等数据服务配置，不需要 LLM Key、Python 连接串或前端构建环境。客服库沿用 `ecs`，不改名。

当前 `ELASTICSEARCH_IMAGE` 是含 IK 的本地特制镜像。先在服务器准备相同镜像（可信仓库拉取或镜像归档导入），不能假定 Git 克隆会带来镜像和被忽略的插件 ZIP。该项目仍可复用原单机 Compose 的卷名称：服务器项目名保持 `zhanggui`，不要同时再启动旧单机入口。

IK 必须包含与 ES 同版本的程序和词典配置。使用 `elasticsearch-plugin install` 安装 ZIP 时保留其自动部署的配置；若从已有镜像提取文件重建，必须同时复制 `/usr/share/elasticsearch/plugins/analysis-ik` 与 `/usr/share/elasticsearch/config/analysis-ik`，只复制前者会导致中文文档写入时词典为空。当前服务器的完整构建目录为 `/opt/zhanggui/es-image`。

```bash
docker compose --env-file .env -f docker-compose.server.yml config --quiet
docker compose --env-file .env -f docker-compose.server.yml up -d mysql etcd minio milvus elasticsearch
docker compose --env-file .env -f docker-compose.server.yml ps
```

确认基础设施健康后，通过管理员创建应用账户和 schema，显式导入经过确认的 meta/dw/ecs 数据；原始迁移含 DROP/INSERT 的文件不要在已有数据上盲目重跑。MySQL `MYSQL_DATABASE=zg_platform` 只在空卷第一次初始化时生效，已有卷需要管理员检查平台 schema。再准备本机隧道与应用配置，在本机显式执行平台迁移。

服务器观察资源：

```bash
docker compose --env-file .env -f docker-compose.server.yml logs --tail=100 mysql milvus elasticsearch
docker stats --no-stream
```

新 MinIO 凭据与 Milvus 访问凭据由同一服务器 `.env` 注入；已有 MinIO 卷若使用不同凭据，须沿用已配置值，不擅自更换。

MySQL、MinIO、Milvus、ES 端口只绑定服务器 `127.0.0.1`，不开放数据库安全组端口。本项目仅通过 SSH 正向连接数据服务，不需要新增 TCP 80/443 规则，也不建立 API 反向转发。已有共享 HTTPS 网关与其他项目保持原状。前端和 API 只绑定本机 `127.0.0.1`，本机 Compose 使用现有 `APP_ENV=local` 单用户身份路径。

## 本机 SSH 与前后端启动

本机不需要启动 MySQL、Milvus、MinIO、etcd、ES。已有本机旧容器和数据卷不自动停止、删除或迁移；已有 Vite、API 或旧容器占用 5190/8000 时，应先停对应旧进程，或用 `FRONTEND_PORT` / `API_PORT` 改本方案宿主端口。不要同时启动旧 Worker 争抢同一任务队列。

1. 根据 `deploy/local.env.example` 合并本机根 `.env`：填写服务器地址、实际 SSH 用户和端口、私钥路径、known_hosts 路径、四个运行连接串、迁移连接串和模型配置。入库连接串在准备导入时再配置。所有账号连接服务器对应的同一组 schema。
2. 通过可信途径核对服务器 SSH 主机指纹，并将确认过的条目加入 known_hosts。非 22 端口的条目需要对应 `[host]:port`。容器固定开启 StrictHostKeyChecking，不会自动信任 `ssh-keyscan` 的未知结果。
3. 使用 OpenSSH 格式的专用隧道私钥，不使用 root 私钥。当前非交互隧道未挂载 ssh-agent，需要能非交互解锁的专用凭据；不要随意移除日常私钥的口令。可在服务器端对该专用 key/用户限制仅允许转发到 `127.0.0.1:3308/19530/19200`（端口随配置调整），SSH 服务必须允许相应 TCP forwarding。
4. 先只启动隧道，不会处理 PDF：

```powershell
docker compose --env-file .env -f docker-compose.local.yml up -d --build tunnel
docker compose --env-file .env -f docker-compose.local.yml logs --tail=50 tunnel
```

隧道只在独立 Docker 网络内监听，未映射到本机宿主端口。MySQL 转发为 `tunnel:13306`，Milvus 为 `tunnel:19530`，可选 ES 为 `tunnel:19200`。私钥只读挂载，运行时复制到临时内存目录并限制为 0600，停止容器不留镜像层私钥。健康检查仅验证转发监听已建立，不代表目标数据库或权限已就绪；应用失败仍须查看安全错误码。

5. 首次部署或版本包含平台表结构变更时，在本机显式迁移。`migrate` 使用专用连接串，仅幂等创建平台 `0001/0006/0007` 的表，不导入业务数据；普通启动不会执行建表：

```powershell
docker compose --env-file .env -f docker-compose.local.yml --profile ops run --rm --build migrate
```

6. 启动前后端、业务 Worker 与隧道，不导入 PDF：

```powershell
.\scripts\start-platform.ps1 -Build
```

或跨平台执行：

```bash
docker compose --env-file .env -f docker-compose.local.yml up -d --build tunnel api worker frontend
docker compose --env-file .env -f docker-compose.local.yml logs --tail=100 api worker frontend
```

打开 `http://127.0.0.1:5190`。前端构建使用相对 API 地址，Nginx 将 `/api/` 和 `/healthz` 代理给 `api:8000`，SSE 禁用代理缓冲并延长读超时；不需要跨域设置，也不依赖 Vercel。直接诊断 API 可用 `http://127.0.0.1:8000/healthz`，但健康响应不代表业务数据库和模型都已可用。

7. **仅在明确准备开始导入时**，先配置 `KNOWLEDGE_SOURCE_HOST_DIR`（Windows 路径可写 `F:/...`），构建后端镜像并按 [PDF 批次入库](knowledge-batches.md) 离线预检、生成批准清单。清单挂载目录默认 `.deploy/ingestion`，未生成清单时不要启动入库容器。确认范围后才设置 `KNOWLEDGE_INGEST_ENABLED=true`，再执行：

```powershell
.\scripts\start-platform.ps1 -Ingest -Build
```

或跨平台使用：

```bash
docker compose --env-file .env -f docker-compose.local.yml --profile ingest up -d --build
docker compose --env-file .env -f docker-compose.local.yml --profile ingest logs --tail=100 knowledge-ingest
```

默认启动 tunnel、api、worker、frontend；没有 ingest profile 不创建入库容器，开关 false 即使显式选择入库容器也不扫描/解析/嵌入。默认单文档并发，首次失败持久化本机暂停标记并退出；排障后才能显式恢复，断线后不会切回本机数据库。

现有 meta/dw/ecs、知识登记、旧知识切片与问数索引已迁移，范围见 `data-migration-20261203.md`。不重复导入，不重新生成向量；文档登记不代表 PDF 均已成功发布。新部署到空服务器时仍需单独准备数据。

当前来源记录以相对路径作为稳定 ID：本方案只支持一个权威的本机来源目录。不要并行启动其他电脑的不同来源目录写同一平台库，可能产生来源碰撞/缺失标记混淆；多来源命名空间不在本次范围内。

## 更新、停止与再次启动

后续应用更新只需在本机拉取代码后重建，不用登录服务器发布 Python 服务：

```powershell
git pull --ff-only
.\scripts\start-platform.ps1 -Build
```

前端、API、Worker 使用构建进镜像的代码，不挂载源码，也不启用热更新。仅更新部分服务时，保留上述 `--env-file .env -f docker-compose.local.yml` 参数，再指定 `up -d --build --no-deps api worker` 或 `up -d --build --no-deps frontend`。Nginx 使用 Docker DNS 动态解析 API 地址，缓存 10 秒。数据库版本、镜像或配置变化才需要更新服务器数据服务。若平台表结构变更，先显式迁移。Git push 可能仍触发原有 Vercel 自动构建，但不会部署本机容器，也不能让公网页面调用本机 API；本机访问不依赖其构建结果。

```powershell
# 本机：停止前后端、Worker、入库与隧道，保留缓存卷
docker compose --env-file .env -f docker-compose.local.yml --profile ingest --profile ops stop
```

```bash
# 服务器：只停止掌柜数据服务，保留共享网关及所有数据卷
docker compose --env-file .env -f docker-compose.server.yml stop mysql etcd minio milvus elasticsearch
```

禁止使用 `down -v` 清空数据。重启 Docker 后仅共享网关按其 `always` 策略自动恢复，掌柜其他服务仍需执行你选择的 `up -d`。有 live-restore 时重启 daemon 可能保留正在运行的进程，需要停数据服务时先主动 stop；不要用整组删除或停止共享网关处理单个项目的启停。

本机新产物卷属于 `zhanggui-offline` 项目，不自动复用之前 `zhanggui` 的本地产物卷；如需要复用缓存，先人工核对再迁移，不直接改卷名指向服务器数据库卷。

## 资源与运行限制

### P02 代码与配置更新边界

本阶段只复核和修改仓库代码，没有启动或更新这里列出的服务。`loading-performance.md` 记录请求、轮询、缓存及默认预算，`p02-performance-review.json` 记录静态证据；它们不是当前运行配置或云端发布状态。

采用本机 Compose 时，应用新的 API 缓存中间件需要更新 api 镜像，应用浏览器 fetch 策略与 Nginx 缓存规则需要更新 frontend 镜像；本轮没有改 Worker 执行预算，因此不因该缓存修正单独重建 GPU/OCR 或重跑数据。应按需要显式重建目标服务，不把拉代码、重启旧容器或 Git push 当作镜像更新。

Vercel Git 构建仅发布其前端目标；Cloudflare Worker/origin 需要各自发布步骤，不会随着本机 Compose 自动更新。仓库中的 Access 和私有静态缓存策略已复核，但未查询云端或验收真实头部；不能以静态 JSON/代码证明线上已生效。Nginx 本轮仅文本审阅，没有执行 nginx -t。

业务 API/HTML 坚持 private/no-store；哈希资源/品牌图只在成功或有效验证响应时私有缓存，错误不作为长期资源缓存；原件仍 no-store/no-transform，不开放共享业务响应缓存或取消 Access。未来部署前需授权检查实际状态码/头部、原件 Range、SSE 与恢复，再决定是否需要进一步优化。

本机业务 Worker 默认 1 并发，示例缩小数据库连接池；服务器不再承担 Python 进程与前端。4 核 8GB 运行 MySQL、ES、Milvus 及其依赖仍需观察实际峰值，远程查询额外受本机到服务器网络延迟影响。40GiB 系统盘要检查镜像、索引与缓存余量，不能以拆走原始 PDF 代替容量检查。OCR 使用本机 GPU/CPU 容器，不在服务器部署模型或 GPU 推理。Vercel 不参与本机访问链路，也不会自动部署这两套 Compose。

普通启动不更改线上安全组、服务器 SSH 设置或 root 密码。仅在显式运行相应 Compose 命令时创建或更新本项目容器；不会自动执行数据迁移、索引重建或文档入库。

从旧分工切换时，若服务器以前启动过 api/worker，需要先用旧版 Compose 停止它们；新版服务列表移除后，`up` 不会自动停止旧容器。旧方案固定容器名可用 `docker stop zg-worker zg-api` 显式停止，仅在确认它们属于本项目后执行。不要用 `--remove-orphans` 或删除数据卷处理这次切换。本机 Compose 保留原来的项目名 `zhanggui-offline`，以继续使用原本机文档缓存卷。
# 低延迟配置验收

快路径、独立业务块交付的最新配置、真实数据库/SSE 验收和回退步骤见 [低延迟优化修复、验收与启用](latency-completion-20261207.md)。知识正文提前逐 Token 交付仍关闭；服务保持人工启停，不因启用优化变为随 Docker 自动启动。
