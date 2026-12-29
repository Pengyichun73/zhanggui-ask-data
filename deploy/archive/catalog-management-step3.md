# 第三步：管理员商品维护与多图管理

日期：2026-12-08。最初为静态候选；后续用户授权准备环境并迁移，现已切换为本机Pillow＋服务器MinIO，迁移及启动记录见 `deploy/catalog-minio.md`。模板中的管理和图库仍默认关闭；本机私有配置已显式开启。未运行测试或真实上传，未提交推送或发布公网。

## 实现范围

- 新增 `#/catalog/manage`；现有目录、对比、清单和详情保留。授权用户可在现有类目中新建独立商品、维护基本资料，并在详情页进入编辑。
- 不提供管理员账号管理、类目或领域新建、技术规格编辑、订单写入、价格库存、自动知识入库。
- 多SKU共享Product暂不使用单SKU编辑器修改，防止只更新一个版本却改变其他SKU事实。
- 货架仅展示默认预览和图片张数；详情多图支持横向滑动、键盘方向键、左右按钮和缩略图。默认图与排序只在服务端确认后生效。无图或读取失败仍使用品类示意，不冒充商品实拍。

## 权限与来源

`GET /api/v1/catalog/access` 只返回 `can_manage` / `media_enabled`。菜单隐藏不是权限边界；每个管理接口仍独立验证现有可信身份和显式owner白名单。local模式的 `local-user` 也不自动成为管理员。

新配置全部放根 `.env`，本轮未修改真实环境文件：

```dotenv
CATALOG_MANAGEMENT_ENABLED=false
CATALOG_MEDIA_ENABLED=false
CATALOG_ADMIN_OWNER_IDS=
CATALOG_ADMIN_ORIGINS=
```

`CATALOG_ADMIN_ORIGINS` 只接受精确Origin，不填路径或末尾斜杠；HTTPS为常规入口，HTTP仅支持本机loopback。写入还要求 `X-Catalog-Intent: catalog-admin.v1`。不修改Access、登录验证、普通查询权限或限流。

厂商来源沿用既有HTTPS域名校验，不由服务器抓取URL。来源说明和展示许可是管理员声明，不代表平台已核验版权或型号适用性。

## 接口

以下均位于 `/api/v1/catalog`：

| 方法 | 路径 | 能力 |
| --- | --- | --- |
| GET | `/access` | 读取管理开关和当前身份权限 |
| GET | `/admin/commands/{key}` | 按当前owner恢复幂等命令回执 |
| POST | `/admin/products` | 已有类目中新建Product与单SKU |
| PUT | `/admin/skus/{sku_id}` | 按期望版本维护基本资料 |
| GET | `/admin/skus/{sku_id}/gallery` | 读取图库和版本 |
| POST | `/admin/skus/{sku_id}/images` | 上传一张图片 |
| PUT | `/admin/skus/{sku_id}/gallery` | 保存完整顺序和默认指针 |
| DELETE | `/admin/skus/{sku_id}/images/{image_id}` | 移除关联和图片 |
| GET | `/images/{image_id}` | 已认证用户读取已登记图片 |

上传采用原始二进制body和对应Content-Type；`X-Catalog-Image-Metadata` 是UTF-8 JSON的Base64，最大8192字符，含期望版本、幂等键、替代文本、来源和许可。不是multipart，不新增multipart运行依赖。DELETE使用JSON命令body。

## 并发、回执与状态

- 所有写入绑定owner、幂等键和请求摘要；同键不同请求冲突。先恢复已提交回执，再检查期望版本。
- SKU行锁保护资料、图片数、排序和版本；每次确认写入增加目录版本。同键并发依赖持久命令唯一键收敛，不使用进程内字典作为事实。
- 默认图使用独立图库表和复合外键约束，只能引用同SKU图片。移除默认图后取剩余第一张；全部移除则退回原有授权图或品类示意。
- 新管理写请求最长等待60秒；超时不等于事务失败。浏览器保留原键与当前页原请求，可读回执或同键重试；刷新后只保留键，不把File保存到sessionStorage。
- 每张上传取得提交回执后立即标为已上传。随后读取图库失败只暂停展示与后续操作，不把已上传文件重新发送。恢复未知回执后清空旧文件队列，防止重复上传。
- 图片处理每API进程最多2项，图片读取另有8项限流；超额明确429。多图队列逐个提交，不以乐观成功代替回执。

## 图片处理与存储

- 每SKU最多12张，每张2MiB，只接受PNG/JPEG/WebP；拒绝动画、SVG、类型不匹配、超像素与解码失败。
- Pillow验证后重新解码，应用EXIF方向，缩放至2048×2048内，重新编码WebP并移除上传元数据。限制12MP及单边12000像素。
- 对象名是随机内部标识，不使用用户文件名；读取校验大小和SHA256，图片响应私有no-store，不公开Bucket或签名地址。
- Pillow在本机API内处理图片，WebP写入服务器MinIO独立私有桶；服务器MySQL保存元信息。Compose不再挂载本机商品图片卷，上传原件只在有界内存中处理、不另存。
- 事务结果不明时保留已写对象，不能因COMMIT回执丢失删掉可能已关联的图片。移除关联后才删除MinIO对象；删除失败记录 `cleanup_pending`。因此可能存在未关联孤儿对象，**本期不自动清理**；后续须先核对数据库引用、命令回执和备份，不能直接按对象年龄删除。

## 环境准备与剩余验收

1. 已显式执行前置 `0009` 和 `0010`，确认新表及图库外键存在；未导入商品或图片，旧业务数据和原件不变。
2. 已通过增量依赖镜像安装Pillow和MinIO SDK。普通 `Dockerfile.application-update` 仍不会安装新依赖，升级旧基底请使用 `Dockerfile.catalog-update` 或完整构建。
3. 已创建服务器私有Bucket、专用受限账户并配置SSH转发；本机root `.env` 已配置已核对身份和Origin。运行机密不写入文档或Git。
4. 本机前后端重建和启动记录见新运行说明。公网Worker／Vercel路径白名单未发布，不能把本机部署当作公网已更新。
5. 上传、同键重试、版本冲突、事务提交不明、删除和四档屏幕尚无本轮运行验收，不视为全部通过。

## 静态证据与设计

- Python AST 19份文件、5类请求JSON Schema、9项管理OpenAPI操作构建完成；没有连接数据库或发接口请求。
- 0010的3张表共22列与ORM列名对齐，MySQL SQL静态解析、Compose YAML及项目TOML解析完成；不等于MySQL已应用。
- Node脚本语法、Vue类型检查和Vite构建、diff空白检查完成。Git提示已有LF/CRLF转换策略，不是运行验收结果。
- Stitch提案已归档；Figma独立页 `106:24`，桌面 `106:25`、手机 `106:92`。原Logo和既有组件实例保留，已回读尺寸、父页与可编辑图层，并查看手机渲染。
- 设计及实现记录：`design/catalog-management/manifest.json`、`review.json`。
