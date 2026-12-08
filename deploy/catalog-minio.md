# 商品图片：本机Pillow＋服务器MinIO

## 运行分工

| 组件 | 位置 | 职责 |
| --- | --- | --- |
| API＋Pillow | 本机Docker | 管理授权、图片解码校验、缩放、WebP重编码、图库事务、鉴权读取 |
| MinIO | 服务器Docker | 保存处理后的WebP，不保存此次上传原件 |
| MySQL | 服务器Docker | 商品、SKU、图库默认指针、来源许可、幂等回执 |
| SSH tunnel | 本机Docker | 私有转发服务器MySQL、Milvus、ES和MinIO |

MinIO固定使用 `minio/minio:RELEASE.2025-04-22T22-12-26Z`。根Compose已固定该版本，服务器Compose继承它；已核对服务器实际运行镜像一致。MinIO仍使用原数据卷，不新建第二套MinIO，不改Milvus使用的桶或凭据，不动共享网关及其他项目。

## 图片链路

浏览器上传到本机API → Pillow验证、按EXIF修正方向、缩放至2048×2048内、转WebP → SSH加密通道 → 服务器MinIO → MySQL保存元信息和回执。每张输入上限2MiB、12MP，最多12张。原始文件只在本机有界内存中处理；服务器接收的是重编码结果。

图片存储于私有桶 `zg-catalog-media`，对象路径为 `images/<随机32位标识>.webp`。数据库保留内部对象标识，不绑定服务器IP或临时签名URL。前端继续使用鉴权 `/api/v1/catalog/images/{id}`，不持有MinIO账户，不直接开放桶。

本机不再使用商品图片卷；知识库PDF原件卷保持原状，不上传到MinIO。服务器MinIO卷仍需备份，数据库备份不能代替图片对象备份。

## Compose与配置

- 本机入口：`docker-compose.local.yml`，MinIO地址固定为 `tunnel:19000`，内部HTTP封装在SSH中，不是关闭公网TLS。
- 转发关系：本机Docker内部 `tunnel:19000` → 服务器回环 `127.0.0.1:9000`。不映射本机宿主S3端口、不转发控制台、不开放服务器公网S3端口。
- 服务器入口：`docker-compose.server.yml`；仅数据容器手动启动。业务容器仍 `restart: "no"`，没有增加系统自启动任务。
- 专用MinIO账户仅有此桶的List/GetBucketLocation及 `images/*` 的Get/Put/Delete权限，没有管理权限、其他桶权限或公共访问权限。根账户仅用于初始化，不配置给API。
- 运行机密在本机根 `.env`，模板见 `.env.example` 与 `deploy/local.env.example`。包括 `CATALOG_MINIO_ACCESS_KEY`、`CATALOG_MINIO_SECRET_KEY`；不把它们放在VITE变量、源码、镜像或Git中。
- 已显式开启本机商品管理和图库，限定既有已核对Access身份与本机 `local-user`；Origin仅允许本机前端与掌柜既有域名。未修改Access白名单或关闭生产认证。

当前Windows拒绝绑定宿主 `8000`（socket错误10013），本机私有配置改用 **18080**；容器内仍为8000，前端通过Docker服务名访问，不受影响。私有公网origin配置目标也同步更新，未发布公网代码。

## 构建与启停

日常本机启动仍使用现有脚本：

```powershell
.\scripts\start-platform.ps1
```

该入口使用local配置。若沿用已配置的公网生产身份模式，使用项目 `Start-PublicAccess.ps1` 流程；不能把本机匿名页面当作已经登录的Access入口。生产API继续拒绝无可信身份的请求，不为调试而关闭认证。

完整依赖构建可使用本机Compose的build；旧镜像增量升级且只新增Pillow／MinIO依赖时，可用：

```powershell
docker build -f backend/Dockerfile.catalog-update --build-arg BASE_IMAGE=zhanggui-backend:local -t zhanggui-backend:catalog-minio backend
```

此增量方式依赖已有可用业务基底，不能代替其他依赖变更的完整构建。本次复用已有镜像，仅安装Pillow及MinIO SDK相关小依赖，没有重建OCR、CUDA或模型。Docker磁盘位置已核对为F盘。

## 迁移与本次运行记录

`zhanggui.migrate` 新增 `--only`，仅允许已登记脚本，仍持有项目数据库迁移锁：

```text
python -m zhanggui.migrate --only 0010_catalog_management.sql
```

必须在已有平台库和 `0009_catalog.sql` 前置表存在的条件下、用专用迁移账户执行，不使用业务API账户授予DDL权限。

本次首先执行0010时发现缺少 `catalog_skus`，故停下补建0009，再执行0010成功；未关闭外键或跳过错误继续。已只读确认：

- 目录3表与管理3表存在，当前均0行；未自动把旧商城数据导入新目录。
- `catalog_galleries` 的主键、SKU外键及同SKU默认图复合外键存在。
- API容器Pillow **12.3.0**、MinIO SDK **7.2.20**已安装；API账户能通过SSH读取专用Bucket是否存在。
- API健康接口返回200；知识入库关闭，OCR未启动。
- API/Worker保持production身份模式，本机启动并不代表公网Access、Worker白名单或Vercel已发布本轮代码。

本次按授权执行环境部署、结构迁移和必要只读诊断，**没有生成或运行测试、没有真实商品图片上传或订单写入、没有提交推送或发布公网**。完整上传、排序、删除、重试及浏览器效果仍需单独授权验收；不把健康200当成业务闭环通过。

## 故障与数据安全

MySQL与MinIO没有共享事务。对象上传后事务回执不明时，必须保留对象并先恢复幂等命令，不得直接删掉可能已关联的图片。数据库移除关联后再删MinIO对象；删除失败只记录待清理，不假称物理对象必定删除。

本期不自动清理孤儿对象，不按对象年龄设置删除生命周期。清理前须核对所有数据库引用、幂等回执和备份。迁移是新增结构，不需要删库、重建卷或执行 `down -v`。
