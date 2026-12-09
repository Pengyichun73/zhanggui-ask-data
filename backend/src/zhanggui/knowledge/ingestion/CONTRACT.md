# 自动入库对接契约

## S1：知识治理数据基座

`0011_knowledge_governance_and_figures.sql` 是追加迁移，依赖 `0007` 和 `0009`。不改历史表、向量或发布指针。旧读取和普通入库路径不查询新表。DDL 可逐表重入；`IF NOT EXISTS` 不修复已有但不一致的表结构。

| 新表 | 事实与边界 |
|---|---|
| `knowledge_document_relations` | 从补充、勘误或新版指向原文档；有向文档对加类型唯一，禁止自环。勘误优先级为 200，其他为 100。适用条件不是权限，也不等于已确认适用。 |
| `knowledge_figure_assets` | 每个修订按 1-based 物理页号及页内序号唯一。只登记私有对象信息，不保存签名链接。两个独立外键不能排除跨文档错配；写方用 `register_figure` 核对修订归属和页数，读方再次核对并过滤归档图。 |
| `knowledge_upload_jobs` | `local_raw_key` 是服务端分配的本机相对键，去重任务可为空；不是用户文件路径或服务器原件地址。内容哈希有索引但不唯一，同一内容可有不同挂载意图。任务状态不是内容发布的依据。 |

- `find_by_sha256` 只证明内容登记过；复用还须核对目标流水线、实际发布修订与来源指针，不能把失败或排队当作已发布。
- `publish_with_governance` 在调用方事务内复用租约、源快照、重算哈希和完整计数检查。补充资料只发布到空来源或其自身来源；换代只切换指定 `source.id`，其旧指针必须仍是 `target_doc_id`。其他来源仍引用旧文档时，旧文档仍可见。替代边记录沿革，不是全库禁用标志。
- 写入替代边时锁定文档端点并使用锁定读遍历活跃替代链。所有替代边须走同一入口；已撤销边不被重放激活。死锁或校验失败须回滚整笔事务，不得捕获后继续提交。S2 还须在同一事务核对任务、适用 SKU 关联及最终回执。
- `list_active_supplements` 的输入是已授权、已发布的主文档；结果仅含当前仍有发布来源且匹配集合及模型的补充修订。`list_figures_for_ranges` 仅返回给定文档、修订和页码闭区间内的有效元数据，不构成图片访问授权。S3 仍须核对本人任务、实际引用与型号范围。
- S1 提供事务与查询方法。S2 的任务领取、治理发布与回执见下节。

## S2 管理员上传与治理

接口前缀为 `/api/v1`。管理接口复用已认证身份和 `CATALOG_ADMIN_OWNER_IDS`；所有写请求（含预检）还需配置中精确匹配的 `Origin` 和 `X-Knowledge-Intent: knowledge-admin.v1`。回执只对受理该任务的管理员可见。

| 方法与路径 | 行为 |
|---|---|
| `POST /admin/knowledge/uploads/preflight` | 提交 `filename`、`sha256`、`size_bytes` 及治理意图。`deduplicated=true` 表示查询时相同内容、大小、流水线指纹、已发布修订和来源均匹配。正式上传重新计算哈希和判定。 |
| `POST /admin/knowledge/uploads` | `multipart/form-data`。普通完全重复返回 200 和去重回执。带挂载、图示或 SKU 的操作及新资料返回 202 和 `job_id`，由 Worker 处理。 |
| `GET /admin/knowledge/uploads/{job_id}` | 返回 `accepted`、`queued`、`published`、`deduplicated` 或 `failed`，含结果文档 ID 或错误码。终态 `deduplicated` 表示复用已有修订，并已提交本次要求的治理变更。 |
| `PATCH /admin/knowledge/relations/{relation_id}` | 提交 `{"status":"revoked"}` 撤销补充或勘误，重复撤销保持同一状态。 |
| `GET /knowledge/documents/{document_id}/governance` | 返回发布修订、活跃补充及勘误、替代链和图示页码。管理员还可读取用于换代的 `published_source_ids` 和治理摘要。图片下载及原件访问另有授权边界。 |

- `file` 接受 PDF 或 UTF-8 Markdown。`supplement` 模式还可单独传 `supplement_text`，服务端将换行规范化为 LF，去除首尾空白并加一个末尾换行后计算 UTF-8 哈希。请求体含 multipart 开销最多 32 MiB，主文件另受 `KNOWLEDGE_MAX_PDF_MB` 限制。
- `supplement` 需要 `target_doc_id` 与 `relation_type=supplements|errata`。`supersede` 需要 `target_doc_id` 和一个当前提供旧版的 `target_source_id`。目标改变时整笔发布回滚。旧版的最后一个发布来源切换后即退出发布白名单；其他来源仍持有旧版时继续提供旧版。勘误保留原手册页码。SKU 限定勘误遇到多 SKU 共用目标时拒绝，防止扩大适用范围。
- `figure_files[]` 与 `figure_pages` 按顺序一一对应，物理页码从 1 起。`pdf_figures` 可重复传入 `页码:页内嵌图序号`（均从 1 起）。仅处理显式选定的图；两类合计最多四张，接受 JPEG、PNG、WebP，每张不超过 2 MiB。Worker 复核页号、解码并重编码 WebP 后，用内容确定的键写入私有 `KNOWLEDGE_FIGURES_BUCKET`。PDF 原件、Markdown 和扫描产物保存在本机。
- 先完成 `0011` 迁移并构建含 `python-multipart`、入库依赖、Pillow、MinIO SDK 的后端镜像。仅复制源码的增量镜像不足以升级依赖。API 需要治理表的受理、查询和撤销权限；上传 Worker 的平台库账号需要入库表、关系表、图示表、上传任务表和显式关联的商品资料写权限。图示专用凭据只授予目标桶所需权限。
- 准备上述依赖后显式设置 `KNOWLEDGE_UPLOADS_ENABLED=true`，本机 Compose 使用 `knowledge-uploads` profile 下的 `knowledge-upload-worker`。API 可写 `knowledge_uploads` 卷，Worker 只读该卷并写 `knowledge_artifacts`。两者应使用同一镜像、解析和嵌入配置。若启用 OCR，需已有可达的本机 OCR 服务。原批准清单扫描器独立启停。
- 可见性以平台库已提交事务为准。向量写入后经 Strong 读回，才提交修订、来源指针、治理关系、SKU 关联、图示登记及回执。跨 MinIO、文件系统、Milvus 和 MySQL 没有分布式回滚；失败后可能有未登记对象及暂存文件。核对任务终态、租约和所有数据引用后才能清理，禁止按哈希直接删除共享原件。停用时先停止受理并保留卷和回执，已提交的资料继续沿用原有发布读取规则。

## S3 联合检索与图示交付

真实存储交付条件：先准备私有 `KNOWLEDGE_FIGURES_BUCKET`（默认 `kb-assets`），图示专用账户在该桶对象上需 `s3:GetObject`，上传 Worker 还需 `s3:PutObject`。本机容器经现有 `tunnel:19000` 访问服务器 MinIO；不开放公网桶，不复用商品桶或 MinIO root 凭据。上传 Worker 对每幅图执行 PutObject 后按同一对象键 GetObject，校验大小和 SHA-256，再交付数据库登记。失败不登记为可展示；对象写入与数据库事务非原子，失败可能留下未引用对象。

当前媒体补丁：`KNOWLEDGE_ASYNC_MEDIA_PATCH_ENABLED=true` 与现有渐进交付开关共同启用 `block.upsert` v1/v2。查图与生成并行，媒体查询的 1500ms 预算不含正文、权限复核或 SSE 事务。关闭补丁开关即恢复同步组装，不需要迁移。订单统一服务仍在最终业务范围确定后公开图示。

历史结果保留证据标识、页码和商品事实，读取时整页各至多一次批查图示与当前默认封面。`GET /media/kb/figures/{id}?v={sha8}&run_id={run}` 要求本人任务与有效证据，采用私有缓存、每次复核；`GET /media/catalog/skus/{sku}/cover?v={sha8}` 私有缓存 300 秒。旧版本指纹不返回新字节。图示标识变化时不跨修订猜测替代图；以下签名接口为兼容入口。

在 API 和业务 Worker 使用相同的 `KNOWLEDGE_GOVERNANCE_READ_ENABLED=true` 后，主检索限定在有发布来源的当前修订。曾作为补充或勘误的文档从主目录排除，撤销后不能借全库检索重新进入回答。知识问答、商品咨询和订单排障均从本次适用的手册出发，批量读取活跃关系，用同一问题向量定向召回补充资料。勘误与补充的排序分数分别加 0.18 和 0.12，结果条数和上下文预算内预留最多两条。回答保留生效条件、实际资料修订与物理页码。发布时复核已用关系和修订；已交付的历史正文仍是原回答记录。

回答按选中片段的引用页匹配最多四幅已登记图示。模型只看到图号、页码、图题，客户端收到独立 `figure_gallery`。同源链接使用 30 分钟 HMAC 签名，绑定当前身份、任务与图示。`POST /api/v1/knowledge/figures/{figure_id}/presign?run_id=...` 续签，`GET /api/v1/knowledge/figures/{figure_id}/content` 核验签名并代理私有 MinIO 对象。两条路径均要求本人已完成任务、实际图示和页码引用、有效发布及当前业务授权。对象内容按登记哈希复核后返回；归档图返回 `FIGURE_UNAVAILABLE`。客户端保留手册定位入口。

部署前需要 `0011`、一致的 API/Worker 图示签名凭据和 API 对专桶的读权限，以及网关两条图示路由。该开关独立于 S2 上传开关。

## S4 管理入口与发布准备

知识库首页可登记新资料；在目标文档详情中可以提交补充、勘误或整本换代。界面先通过 `GET /api/v1/knowledge/access` 读取真实权限。管理写请求仍独立检查 owner、Origin 和治理意图。管理员可刷新 `GET /api/v1/admin/knowledge/uploads` 核对自己最近 20 笔回执。网络超时后先核对回执，界面不会自动补发。普通用户只读已发布文档的治理元信息。Copilot 与知识问答均通过同一结果块组件展示图示。

**发布顺序**

1. 准备 `0011`、本机卷、私有图示桶与最小权限凭据。先发布兼容的 API、业务 Worker、上传 Worker 镜像、网关路由和前端。此时保持上传关闭。
2. API 与业务 Worker 同步启用 `KNOWLEDGE_GOVERNANCE_READ_ENABLED=true`，使主检索剔除已登记的补充类资料。`KNOWLEDGE_RELATIONS_ENABLED` 与 `KNOWLEDGE_FIGURES_ENABLED` 均默认 `true`，只有治理读取启用时生效。
3. 配置管理员与 Origin 白名单，准备好上传 Worker 后再启用 `KNOWLEDGE_UPLOADS_ENABLED`。运行验收应分别核实受理回执与发布终态。

**独立回滚**

- 图示异常：在 API 与业务 Worker 设置 `KNOWLEDGE_FIGURES_ENABLED=false` 并重载配置。新答复不带图集，历史签名不能读取或续签；历史正文、引用和定位入口继续可用。
- 关联异常：保持治理读取开启，仅设置 `KNOWLEDGE_RELATIONS_ENABLED=false` 并重载业务 Worker，新答复只检索发布的主资料。旧勘误不会作为普通主资料重新进入检索。恢复该开关后仍只挂载活跃关系。
- 停收上传：先在 API 关闭上传入口，已受理任务可在独立 Worker 中排空，再停该 Worker。已提交的发布指针、关系、对象与回执保留。不删除表、卷或向量索引。功能开关为进程配置，修改环境文件后需重新加载对应进程。

**可重复的隔离验收**

先执行 `npm --prefix frontend run build`。在已安装后端依赖的 Python 3.12 环境中补齐 `aiosqlite` 和 `playwright`，然后运行 `python scripts/verify-knowledge-governance.py --browser "C:/Program Files/Google/Chrome/Application/chrome.exe"`。脚本启动临时回环 HTTP 端口，加载当前 `frontend/dist`，完成后释放端口和临时文件。使用内存 SQLite、合成修订和图像，替代对象存储客户端及向量提供方。

本阶段在隔离 Chrome 中走通三种上传意图、重复内容直接复用、管理员与普通身份隔离、勘误撤销、图示续签及独立降级和恢复。带图与无图历史记录经会话 API 回放，浏览器未报告页面异常。测试不运行上传 Worker；MySQL 发布锁、真实 MinIO 权限、模型回答质量和线上网关仍需部署环境验收。

## 现有入库入口

入口：`python -m zhanggui.knowledge.ingestion.main`。直接使用 `load_settings()`，不在 API 进程内执行解析或嵌入。每个进程仅一个文档 worker，扫描与处理分别运行。

## 数据库与迁移

必须先通过主项目的迁移入口执行 `backend/migrations/0007_knowledge_ingestion.sql`，本包不自动执行 DDL，不使用 `Base.metadata.create_all()`。

四个模型均继承 `zhanggui.storage.models.Base`，表为：

- `knowledge_ingest_documents`：内容 SHA-256 即 64 字符文档主键，保存最新版本与当前发布版本指针。
- `knowledge_ingest_revisions`：稳定版本、阶段、尝试次数、递增 fencing token、租约、进度和安全错误码。
- `knowledge_ingest_sources`：相对路径的 SHA-256 主键，记录 `relative_path/sha256/published_sha256/seen`、文件签名、稳定观察时间与缺失时间。
- `knowledge_ingest_scans`：单行扫描租约、扫描统计与独立 worker 心跳、实际启用状态。

SQL 只创建这四张表，均使用 InnoDB、utf8mb4 和区分大小写的 `utf8mb4_0900_bin`。三个外键均指向内容文档，无级联删除。版本指针由发布事务维护，不建立循环外键。依赖 MySQL 8 的 `SKIP LOCKED` 与上述排序规则。租约和 API 时间均以数据库 UTC 为准。

## 异步读取接口

`Repository(sessions)` 与 `IngestionRepository(sessions)` 是同一个类；`sessions` 为 `async_sessionmaker[AsyncSession]`。

- `list_documents(limit=20, offset=0, status=None)` → `{items, total, limit, offset}`。允许 limit 1–200；status 为下列持久化状态之一。
- `get_document(document_id)` → 文档详情，不存在抛出 `PlatformError("RESOURCE_NOT_FOUND", ..., 404)`。
- `summary()` → 实际扫描与文档统计。
- `published_revision_ids(*, collection_name=None, embedding_model=None)` → `list[str]`，仅返回仍至少被一个来源的 `published_sha256` 引用、文档当前发布指针所指且状态为 `published` 的版本。传入集合或模型时分别加精确过滤，避免混用同维度的不同嵌入空间。新集合检索必须用此清单过滤；不能将整个集合直接暴露给查询。

文档 item 包括 `id/name/title/sha256/size_bytes/status/page_count/chunk_count/attempts/published_revision_id/revision_id/updated_at/error/sources_count/source_missing`，另含模型、集合、dense-only 标识和分批进度。`source_missing` 表示此内容当前没有仍被观察到的来源，不影响已发布内容的保留。

详情增加 `sources` 与 `revisions`，来源包含当前内容绑定或仍在提供的已发布内容引用。来源只返回相对路径、`sha256/published_sha256`、扫描代次、时间、ready 与安全错误。UTC 时间为带 Z 的 ISO 字符串；文本 JSON 采用 UTF-8。`error` 为固定白名单 `{code, message}` 或 null，不包含源绝对路径、提供商原始异常或密钥。

`summary` 包括 `counts/total_documents/total_sources/duplicates/missing_sources/last_scan_at/scan_started_at/scan_running/scan_error/scanned_files/failed_files/worker_last_heartbeat_at/worker_heartbeat_age_seconds/actual_enabled/vector_mode`。

- `counts` 按最新版本状态统计全部内容文档；重复副本不增加文档数。
- `duplicates` 为已绑定来源数减去其不同内容哈希数，包含已保留的缺失来源记录。
- `actual_enabled` 是最近报告心跳的入库进程实际配置，尚无心跳时为 null；不是 API 进程环境变量，也不是永久在线保证。前端应结合心跳年龄展示。
- `last_scan_at` 是最近结束扫描的时间；扫描失败也记录结束时间，并通过 `scan_error` 区分。扫描中的计数是本轮累计值。

## 处理与发布

状态：`queued/parsing/chunking/embedding/indexing/published/failed/needs_ocr`。先观察大小与 mtime 稳定，再流式计算哈希。启动首次扫描后按稳定窗口追加一次扫描，再恢复配置间隔。

入库启用时必须读取 `KNOWLEDGE_INGEST_MANIFEST` 指定的本机批准清单，仅接受 `version=1`、`status=ready` 的 PDF 相对路径及 SHA-256。预检记录了分块和大小参数时，必须与当前运行配置一致；历史无参数清单仍校验路径、哈希及实际文件边界。扫描只登记批准路径，Worker 认领也按批准的内容哈希过滤，历史队列不因启动自动放开。批次属于部分扫描，不把未选来源标记为丢失，不删除文档、版本、原件或向量。

批准文件缺失、内容变化、扫描或文档处理失败时，在本机产物卷写入 `ingestion-paused.json` 并退出，取消其他扫描/消费任务。后续启动先检查暂停文件，不自动转入下一份。数据库仍保留失败次数和退避时间，恢复需要人工排障、解除本机暂停并显式启动，不自动清空尝试次数。此机制仅支持单机单入库进程，不能用并行副本或新卷绕过暂停。

版本 ID 为内容哈希与流水线版本的 SHA-256；当前 engine 为 `knowledge-pdf-v3`，默认 parser 为 `pypdf-text-v4-auxiliary-ocr`，启用 OCR 后使用 `pypdf-local-ocr-v2` 指纹。流水线指纹包含解析器、pypdf 与 fonttools 版本、分块参数、模型、1024 维、集合和 batch size；依赖缺失时版本记录为 unavailable。改变这些配置产生独立版本，不复用旧版本的 parsed/chunks/vector batch 产物；内容哈希对应的原件仍可复用。标题固定为首次创建该内容文档时的文件名，副本复用相同版本和切片 ID。

默认 pypdf 本地文本解析，不上传原 PDF。空白页保留空文本和原页码；单页缺少文字不再阻断其他页面，整份没有可用文字才标记 `needs_ocr`，该版本不自动重试。图片检测覆盖页面内容流、Image XObject、Form XObject 的内容流内联图片及嵌套资源，visited 集合防止 Form 引用环。正文按标题层级、段落、句子边界切片，保留原页码区间。切片硬上限 1400 字符，实际值取 `min(knowledge_chunk_chars, 1400)`，重叠必须小于实际长度。PDF 大小限制来自 `knowledge_max_pdf_mb`。

显式启用 `knowledge_ocr_enabled` 后，Pipeline 默认改用 `LocalOcrParser`：保留 pypdf 文本，低文字图片页及文字提取失败页逐个封装为单页 PDF，经本机 PaddleX `/ocr` 获取辅助文字。先验证一页结果、数组长度、有效坐标与有限分数，再逐行丢弃低于阈值的识别；全低分或空识别返回空补充，不使已有文本失败。通过阈值的文字按 Unicode、大小写和空白归一化去重，以“【OCR 辅助文字】”追加，既不覆盖原文，也不解决来源间的语义冲突。

OCR 的超时、服务异常、响应异常、页数或页面大小限制只跳过辅助来源。服务、超时或响应异常后，同文档余下候选页不再发起请求；下一份文档重新尝试。原 PDF 不可读取、内容变化、租约丢失、向量化或索引失败等仍暂停批次。默认每份最多 100 个 OCR 页，单页有超时、输入/返回大小与像素预算，不自动重试。调用发生在独立入库 Worker 的线程，事件循环仍负责租约续期；取消后不开始后续 OCR 页。模型、阈值与协议进入解析器版本，不复用旧文本解析的版本产物。显式传入的 `ReviewedParser` 保持其原有批准与哈希契约，不被 OCR 配置替换。

本机 `parsed.json` 的每页保留 `text_sources`、`ocr_status`，有异常时记录 `ocr_error_code` 或 `text_layer_error`，有响应时记录 `ocr_quality.accepted_lines/discarded_lines`。本机产物 `manifest.json` 保留 `ocr_summary`，包含接受页数、跳过页码和丢弃行数。这些诊断不增加数据库实体字段或公共 API 字段，也不代表全部图示已识别；不包含可供引用的低分文字。

启用 OCR 时的断网预检不识别文档。整份无可用文本时记录 `requires_ocr=true`；已有文字但有补充候选页时记录 `optional_ocr=true`，对应 `chunks/characters` 为 null，避免把补充前计数冒充最终计数。这些标记是处理许可，不是质量认证；实际需得到非空文字并完成正常发布校验。

嵌入复用 `SiliconFlowEmbeddings(settings.model_copy(update={"embedding_model": settings.knowledge_embedding_model}))`。只提交切片文本，校验向量条数、1024 维和有限数值；不生成 sparse 向量。

worker 用 `FOR UPDATE SKIP LOCKED` 领取任务，租约恢复会递增 token；续租、阶段写入、错误记录、发布均校验 owner/token/未到期状态。失败指数退避不超过一天，尝试数受配置上限约束。过期且已用尽尝试数的任务落为 failed。

产物布局：`<knowledge_artifacts_dir>/<sha256>/original.pdf` 与 `<sha256>/<revision_id>/{parsed.json,chunks.json,manifest.json,vectors/00000000.json,...}`。JSON 为带 SHA-256 校验的 `{sha256,data}` envelope。原件和产物均临时文件、fsync 后原子替换；有效原件、解析、切片、向量 batch 可复用。Milvus 已写 batch 在恢复后重新幂等 upsert，无需重新付费嵌入。

源文件仅只读打开。哈希与快照前后检查打开文件和路径签名；解析后核对缓存原件哈希。全部 batch flush 并 Strong 读回切片 ID 后，发布事务锁定文档、当前租约版本和所选来源，再重新计算源哈希、复核 token 与最新版本、检查完整进度，才更新发布指针。`manifest.json` 是准备完成的清单；文件存在本身不代表已发布，MySQL 发布指针才是查询事实。

扫描绑定仅更新来源的当前 `sha256`，不改变 `published_sha256`。新内容发布时，同一事务只切换已经锁定、ready、未缺失且重新校验哈希的所选来源 `source.id` 的 `published_sha256`；不批量改写其他同哈希来源，其余副本需由扫描逐个确认接入。旧内容不再被任何来源的发布指针引用时立即退出检索清单。改版处理期间仍提供旧内容。来源删除保留其发布指针；若另一个已删除的副本仍引用旧内容，旧内容仍按保留策略可检索。

新副本或内容回退可能指向已经发布的内容。扫描将本轮目标 `revision_id` 传给 `adopt_published_source`；只有文档发布指针等于该目标、目标属于该文档且状态为 published，才在独立接入事务锁定版本和来源、再次验证文件哈希后更新该来源的 `published_sha256`。存在旧模型或旧解析版本的发布记录不满足此条件时保留原来源发布指针，等待本轮目标版本发布。

## Milvus v2 schema

默认集合由 `knowledge_ingest_collection` 决定；禁止与 legacy 知识或问数集合同名。仅新建本集合，不修改已有不兼容集合。

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| chunk_id | VARCHAR(64) | 稳定字符串主键，auto_id=false |
| revision_id | VARCHAR(64) | 发布过滤字段 |
| document_id | VARCHAR(64) | 内容哈希 |
| content | VARCHAR(8192) | 切片正文 |
| title | VARCHAR(2048) | 当前标题 |
| parent_title | VARCHAR(2048) | 父标题 |
| item_name | VARCHAR(2048) | 文档名称 |
| page_start | INT64 | 原 PDF 起始页，1-based |
| page_end | INT64 | 原 PDF 结束页，含末页 |
| dense_vector | FLOAT_VECTOR(1024) | HNSW，COSINE |

无 dynamic field、无 sparse field。索引参数 M=16、efConstruction=200，发布前 flush + Strong 读回。API 查询保持 dense-only 标识，并独立保留 legacy 检索。

本包每次 Milvus 远程操作均显式传入 `timeout=min(60, settings.inference_timeout_seconds)`，包括存在性读取、创建、集合与索引描述、索引列表、load、upsert、flush 和 get；flush/load 内部轮询也收到该超时。schema/index 参数构造及 close 为 SDK 本地操作，不额外发起检索或更改旧集合。
