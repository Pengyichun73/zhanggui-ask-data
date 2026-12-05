# 自动入库对接契约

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
