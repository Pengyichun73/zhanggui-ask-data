# PDF 批次入库

原始 PDF 只读挂载到本机容器，原件快照、解析结果及向量批次缓存写本机 Docker 卷；仅知识切片、向量及元数据写服务器。不得将本机原件卷挂到服务器或上传原始目录。

## 预检与选择

构建当前后端镜像后，在仓库根目录运行：

```powershell
docker compose --env-file .env -f docker-compose.local.yml build api
.\scripts\prepare-knowledge-batch.ps1 -Limit 1
```

预检容器断网，只读取 PDF，在内存完成解析与切片。沿用运行配置的 PDF 大小上限、切片长度与重叠参数；流式计算 SHA-256，并在解析前后复核文件签名和内容，拒绝扫描期间的变化。按 SHA-256 去重；待 OCR、损坏、过大文件标记 blocked；合格文档按切片数量升序选择。默认仅批准一份，其余标记 deferred，重复副本标记 duplicate。清单默认保存在本机忽略目录 `.deploy/ingestion/manifest.json`，不入库、不调用模型。扩大范围需显式重新生成清单。

脚本读取根 `.env` 的 `KNOWLEDGE_BATCH_HOST_DIR`，并将容器 `KNOWLEDGE_INGEST_MANIFEST` 映射到该目录；清单必须位于 `/run/ingestion/` 内。自定义宿主批次目录也应加入本机 Git 忽略规则，不提交文件路径清单。新预检清单携带大小与切片参数，启动时不匹配即拒绝处理。

扫描器只登记清单中 ready 的路径，并校验实际内容哈希。Worker 同时按文档哈希限制认领，历史队列不能绕过清单。部分扫描不将未选文档标记丢失。新增文件或内容变动需要重新预检。

启用 [本机前置 OCR](knowledge-ocr.md) 后，预检仍断网、不调用 OCR。整份无文本层的 PDF 可按 `requires_ocr=true` 进入批准范围，有正文且存在补充候选页时记录 `optional_ocr=true`；两者的最终切片或字数未知，相关计数为 null，按页数、已知切片数和路径选择小批次。识别在实际解析阶段执行，低分行丢弃，有效 OCR 仅去重追加；OCR 失败不阻断可用正文，整份无可用文字仍暂停。新清单记录 OCR 开关，修改开关后须重新预检；此前标为 blocked 的文件不会被静默放开。

## 失败暂停

第一次扫描、队列或文档处理失败会在本机产物卷写入 `ingestion-paused.json`，进程退出，取消其他扫描/消费任务。不自动换下一份，不持续重试；Docker 重启也不能绕过暂停标记。失败记录仍保存在平台库，不删除旧版本或缓存。

暂停后先检查清单、日志、平台错误及具体失败阶段。修复后应先对失败文档生成单份清单，人工归档并解除暂停标记，再显式启动。若其重试次数已耗尽，需针对该 revision 单独处理，不能全表重置 attempts。当前暂停是单机单入库 Worker 控制；不得并行启动其他入库副本或换一个空卷绕过暂停。

本次接入保持现行分离卷名，不自动搬迁旧缓存卷。旧卷 `zhanggui_zg_knowledge_artifacts` 保留；首次使用新卷可能需要重新解析，不能假定旧缓存已复用。

## 启动与停止

仅当批次清单已批准、入库账号及依赖已就绪时启动。根 `.env` 中 `KNOWLEDGE_INGEST_ENABLED=true` 才会执行；API 与业务 Worker 的入库开关始终关闭。

```powershell
.\scripts\start-platform.ps1 -Ingest
```

入库开始会调用外部 embedding API，发送切片文本并消耗配额。命名卷保留原件快照及阶段缓存，禁止 `down -v`。本机目录 `/run/ingestion` 是清单只读挂载，原始 PDF 不会通过它上传。

小批次完成后主动停止，核对 revision 为 published、切片计数与 Milvus 读回、发布指针及问答引用，再考虑增加范围：

```powershell
docker compose --env-file .env -f docker-compose.local.yml --profile ingest stop knowledge-ingest
```

单批通过不代表全量文档和 OCR 已完成。不得以已有旧知识回答成功替代新文档发布验收。

## 2026-12-04 单份试入记录

- 全目录清单：170 个 PDF，78 份唯一内容，92 个重复副本；53 份可解析，25 份需 OCR。本次清单仅批准 1 份，其余 52 份 deferred。
- 实际试入：`hak180产品安全手册(1).pdf`，642896 字节、1 页、6 个切片、4570 字符。内容 SHA-256：`dff3aaa8133427992d0e0693391287f936a81b4b3806bc1ebc3b047609026765`。
- 新版本：`4a7dbefa643e99172fd9affa334d39a422d63705918b880df025784651bcd16e`，attempts=1，status=published；embedded/indexed 均为 6，无错误。BGE-M3 一批 6 条返回 HTTP 200，接口记录约 513ms；这不是全量吞吐测量。
- Milvus 新集合已建立，Strong 查询读回 6 条、页码范围均为第 1 页；MySQL 发布指针一致。通过实际知识仓储按发布版本过滤检索返回 6 条，均属于本次文档；使用已有向量，没有额外调用问答模型。
- 本机新产物卷中有 1 份原件快照及解析/切片/向量/manifest 缓存，原件未上传服务器。旧产物卷未修改或删除。
- 本次只新增发布 1 个版本；原历史状态 failed 26、needs_ocr 17、parsing 1、queued 34 保留，没有放开消费历史队列。
- 核验后已主动停止入库容器，退出码 0；根 `.env` 的 `KNOWLEDGE_INGEST_ENABLED=false` 保持不变。API、Worker、前端与数据隧道运行。
- 已完成 Python/PowerShell 静态语法检查、Compose 解析与真实单份发布核验；未运行自动测试或注入故障，不声称已实测失败暂停分支。代码未提交或 push。

## 2026-12-05 单份增量发布

- 显式批准《华为擎云 W525 用户指南》一份，内容 SHA-256 为 `032a1bb1c759d2b752a6f304ec7ddd4a5a9b178ffdea964b0523ef37aea299f9`。
- 发布版本 `243664fafa9765009e72a873471f4c6656fcdd3bbecd31c52f58558befa7ed6a`，attempts=1，20 页，88 切片，embedded/indexed 均为 88，error_code 为空。Milvus Strong 计数读回 88，MySQL 发布指针与该版本一致。
- 封面已单独通过真实 GPU OCR；正文使用已有文本层。原 PDF 不上传服务器，入库结束后停止 Worker，默认开关仍关闭。
- 更早的 B3-271Q 尝试因接口图示低分识别而暂停，失败版本保留且未发布；只对已诊断的该次失败归档本机暂停记录，再切换为 W525 单份清单。未重置历史失败次数、未放开其他文档队列。详见 [OCR 验收记录](knowledge-ocr.md)。

## 2026-12-05 B3 辅助 OCR 新版本发布

- 仅批准内容 SHA-256 为 `38425bb54e6056265c9046fc3df9cb88ee59e0618d181d7a2125c8c7d729de0b` 的 B3-271Q 手册，未放开其他来源。
- 新辅助合并版本 `62bc64135d7425f8c730d5f0e459d7eaeae35eb5a5c914f37eeab6c5245b9690`，status=published、attempts=1、19 页、28 切片，embedded/indexed 均为 28，错误为空。旧失败版本保留，未修改其 attempts。
- 第 4 页保留原文，并仅合并通过阈值且去重后的 OCR；16 行通过、1 行丢弃。Milvus 全量 ID 读回与本机清单一致，API 文档详情返回 200 和新发布版本。
- 任务完成后停止入库容器，默认开关仍关闭；历史批准清单已在本机归档。测试与验收范围见 [辅助策略验收记录](knowledge-ocr.md)。
