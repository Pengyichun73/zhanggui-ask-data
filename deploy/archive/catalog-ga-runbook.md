# 商品选型 V2：GA 发布与回滚手册

2026-12-08。本文件是后续获授权时的操作说明，本轮没有执行任何服务、迁移、导入或发布命令。

## 1. 当前门禁

从仓库根目录执行只读盘点：

```powershell
node scripts/catalog-release-status.mjs
```

此命令只读受控源码清单，输出源文件SHA-256汇总指纹和待执行门禁，不读取真实`.env`／私有部署配置、不联网、不构建、不测试、不自动发布。配置、业务代码、SQL和候选清单变化会改变指纹；证据应绑定实际验收版本。

```powershell
node scripts/catalog-release-status.mjs --require-ready
```

当前预期退出码2，表示静态候选不可直接发布；退出码1表示盘点文件或配置无效。不是把pending验收当测试失败。该脚本有意不能认证真人验收或生成发布授权；实际完成后应在后续授权阶段更新放行流程，不能删去门禁冒充通过。

## 2. 发布前保存与审核

1. 检查Git工作区，精准选择M0–GA代码和必要JSON／Markdown；不要全量`git add .`。旧设计大PNG／HTML、`.deploy/`、环境文件、模型缓存和PDF原件不随Git上传。
2. 记录本次源码指纹；获授权后再形成独立提交与镜像revision。当前工作区不是已部署提交，不重用旧运行镜像宣称新版生效。
3. 保留当前已发布前端、Worker／origin代码与后端镜像作为回滚锚点，先确认它们实际存在，不能用固定历史ID猜测。
4. 对平台库执行既有备份方案并确认可读性，记录迁移前表结构和导入批次。交易库不做写入，不复制原始PDF到服务器。

## 3. 数据准备（需要单独授权）

仅开启本项目已有云MySQL／Milvus／ES等必要数据容器、本机SSH隧道；不要启动OCR或入库，不操作其他项目／共享网关。使用既有私有连接配置，不输出展开环境。

先构建包含当前代码、迁移和resources的新后端镜像，再以维护账号执行增量迁移；运行账号不要临时授予DDL或交易写权限。公网模式沿用两份env和两份Compose，禁止误切匿名本机身份：

```powershell
$compose = @('compose', '--project-name', 'zhanggui-offline', '--env-file', '.env', '--env-file', '.deploy/public-access/runtime.env', '-f', 'docker-compose.local.yml', '-f', 'docker-compose.public.yml', '--profile', 'ops')
docker @compose run --rm --no-deps migrate
docker @compose run --rm --no-deps migrate python -m zhanggui.catalog.importing --file /app/backend/resources/catalog/seed-v1.json
docker @compose run --rm --no-deps migrate python -m zhanggui.catalog.importing --file /app/backend/resources/catalog/ac8-v5-supplement-v1.json --reuse-definitions
```

上述两个import命令仅验证；只有确认迁移与资料发布前置条件后，才执行：

```powershell
docker @compose run --rm --no-deps migrate python -m zhanggui.catalog.importing --file /app/backend/resources/catalog/seed-v1.json --apply
docker @compose run --rm --no-deps migrate python -m zhanggui.catalog.importing --file /app/backend/resources/catalog/ac8-v5-supplement-v1.json --reuse-definitions --apply
```

seed同批次同指纹幂等；其他既有商品／规格／资料标识冲突一律拒绝。仅显式复用逐字段一致的类目与属性；不UPDATE覆盖旧定义。前三份资料的当前发布修订、集合、embedding模型及有效来源不匹配时先处理真实缺口，不静默改清单中的修订或重新导入全库。AC8仅登记出处，不进行知识向量化。

迁移是MySQL增量DDL，不能假设全文件可事务回滚。创建表成功不代表已有同名表完全兼容，应与 `0009_catalog.sql`／ORM逐列核对；发现差异停下，不自动DROP、重建或清卷。

## 4. 兼容部署与启用顺序

| 开关 | 默认 | 用途 |
| --- | --- | --- |
| `CATALOG_COPILOT_ENABLED` | false | API接收新商品任务；关闭后同键已接受任务可核对，Worker仍可排空 |
| `VITE_CATALOG_COPILOT_ENABLED` | false | 前端发送新问题；关闭后已知线程仍可恢复、读取和取消 |
| `VITE_CATALOG_ENABLED` | true | 保持M2–M4当前目录入口；false构建隐藏入口，直接访问只显示未开放说明 |

1. 先部署兼容旧请求和新块的API／Worker及前端解码，新提交仍关闭。
2. 新增目录只读GET路由需同步Cloudflare Worker和本机origin共用白名单；不放开原SQL诊断、任意文件或维护接口。
3. 目录数据准备后，先验收无模型浏览、同类对比、清单与CSV；不能因为M3未启用就把目录错误归咎于模型。
4. 显式开启后端接收与前端构建开关；前端变量变化需要重新构建。本机Compose已透传build args，Vercel同名变量也需构建；只推送Git不更新本机Worker。
5. 运行M1–M4矩阵：上下文切换／固定、原请求幂等、取消／重连、资料变化、旧订单授权、四档视口、CSV公式防护；记录响应、数据与版本，而非只记HTTP200。
6. 保持Access、登录一次安全验证、JWT／SSE身份和限流。仅在用户另行授权后提交推送及发布Vercel／Cloudflare，回读实际版本并分别记录成功／失败。

## 5. 停收、排空与回滚

1. 关闭API的 `CATALOG_COPILOT_ENABLED`，仅更新该服务的接收配置；先保留Worker运行以完成已接受任务。同键完整请求可读原Run，不新建任务。
2. 关闭前端 `VITE_CATALOG_COPILOT_ENABLED`并重构建；旧引用仍允许恢复和取消。若要隐藏整个新工作区，再用 `VITE_CATALOG_ENABLED=false`构建。该开关不影响旧任务页读取，不清空浏览器清单。
3. 按原任务取消接口或正常完成排空；观察queued／running／cancelling真实状态。不能直接杀Worker然后把任务标成已取消，也不能用“停止观察SSE”代替后台取消。
4. 确认没有新商品活动任务后再回退后端镜像；旧后端不认识商品上下文，不能在队列未排空时直接换回。
5. 若需回退网关白名单，仅移除本轮目录GET增量；保留旧任务／取消／事件／身份路由，不关闭共享网关或其他项目。
6. 目录增量表、导入批次、旧Run和本机清单保留，不执行DROP、不删卷、不删除PDF或模型缓存。不要使用 `down -v`、全仓revert或remove-orphans。

## 6. 放行记录

独立记录：源码指纹／提交、镜像revision、迁移与候选实际计数、功能及身份验收、四档浏览器／CSV验收、部署ID及回读证据。缺一项就在 `catalog-ga.json` 保留pending，不写ready=true。

本轮仅完成GA-01至GA-03的静态准备；GA-04发布授权、M2数据准备、运行验收和真实发布均未完成。
