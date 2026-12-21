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

## 2026-12-21 87 份核心 PDF 与网页增量发布

- 当前核心资料清单为 87 份：81 份单型号 `manual.pdf` 和 6 份系列/组合 review PDF；系列/组合资料未拆成单型号证据。
- 81 个单型号商品均已存在于 220 商品目录，SHA-256 不匹配为 0；当前 81/81 个单型号 PDF 均有已发布知识关联。
- 本轮通过受控管理员上传补充了 36 个确认资料，随后补充 4 个 MatePad 资料和 3 个只有官方网页的商品资料；上传任务均已回读为 `published`，未重复上传 `partial` 或系列资料。
- 当前 API 全量回读为 134 个已发布文档，134 个完成分块、Embedding 和索引，绑定到 124 个 SKU；完整机器回读保存在 `.deploy/knowledge-upload/published-links.json`。
- 仅有网页的资料保存为带来源链接和访问日期的 Markdown，不声明为厂商原版 PDF；当前 87 份核心 PDF 商品清单保存在 `知识库/catalog-pdf-87-product-data-v1.json` 和 `知识库/catalog-pdf-87-product-data-v1.md`。
- 源氏木语橡木床官方页面本次返回的是依赖脚本的页面壳，正文脚本被拒绝且未出现型号/尺寸/材质标记，因此未提升为商品证据。

## 2026-12-21 87 份核心 PDF 结构化商品清单

- 已根据 `知识库/catalog-pdf-87-product-data-v1.json` 选取 81 份单型号 `manual.pdf`，生成 `知识库/catalog-pdf-87-structured-product-data-v1.json`。
- 结构化清单包含 81 个商品、81 个 SKU、38 个类目属性、466 个属性值和 81 个当前发布资料关联；其中 136 个值有 PDF 原文摘录、物理页码和原始 PDF SHA-256，330 个值明确保留为 `unknown`。
- 6 份系列/组合 review PDF 没有拆入具体型号；图片字段保持为空，因为这批 PDF 不能单独证明图片展示许可。
- `知识库/catalog-pdf-87-structured-product-data-v1.meta.json` 保存抽取规则和按商品统计；`知识库/catalog-pdf-87-structured-product-data-v1.md` 提供人工审阅摘要。
- 主 JSON 已按现有 `CatalogImport` schema 做结构校验，并通过版本化批次 `kb-catalog-pdf-87-structured-20261221-v2` 写入当前目录；本次没有重新上传 PDF 或调用 Embedding。批次结果为 81 个 SKU 更新、463 个字段写入、3 个已有已知值按来源保护、81 个资料关联核对；抽取清单中的 `unknown` 仍表示当前 PDF 未安全定位到字段值，不表示商品没有该规格。

## 2026-12-21 官方网页增量：海澜之家、贝亲、兰蔻

- 新增核验并整理 4 个官方商品页：海澜之家 `HNCGD3Y040A`、`HKXAD5F015A`，贝亲 `AA273`，兰蔻 `LAN00008`；网页正文均保存为对应商品目录下的 `official-web.md`，不伪装为厂商 PDF。
- 目录名称与官方标题存在规范化差异的字段已写入资料边界：海澜之家页面未出现“修身/休闲”，兰蔻页面未明确出现“第二代”；未将这些词当作已确认规格。
- 百雀羚页面显示 `50ml` 而目录请求为 `50g`，波司登页面仅为“极寒系列”入口；两项保留为 partial 审查，不入库、不移除缺口。
- 两个增量上传批次均为 `published`，回读显示两份资料均已分块、Embedding、索引并绑定确认 SKU；随后全量回读索引更新为 138 份已发布资料、138 份完成分块/Embedding/索引，0 个缺失链接。
- 阶段抓取、推广、回读证据分别保存在 `.deploy/official-source-research/phase43-hla*`、`.deploy/official-source-research/phase45-*` 和 `.deploy/knowledge-upload/phase43-hla*`、`.deploy/knowledge-upload/phase45-*`；全量证据为 `.deploy/knowledge-upload/published-links.json`。

## 2026-12-21 官方网页增量：溪木源

- 溪木源官方单品页 `https://www.simcaregroup.com/shanchahuaxilie/49` 明确显示“山茶花特修水乳”、`120ml+100ml` 规格、1%/2.5% RedSnow PRO 山茶花精萃及精萃水/精萃乳成分表。
- 目录名称“山茶花沁透舒缓水乳套装”作为规范化名称保留，官方标题差异和网页宣传边界已写入 `知识库/beauty/simpcare-camellia-set/official-web.md` 与 `notes.md`；未生成或伪装 PDF。
- 上传回执为 `published`，单文档回读显示已分块、Embedding、索引并绑定 SKU；全量回读更新为 139 份已发布资料、139 份完成分块/Embedding/索引，0 个缺失链接。

## 2026-12-21 食品官方来源复核与飞鹤去重回读

- `phase50` 复核确认：海普诺凯 FAQ 只分别出现荷致 3 段和 800g 大罐，未形成同一完整 SKU 证据；伊利候选 PDF 实际为 2019 年年度报告，未作为金典纯牛奶资料。
- `phase52` 抓取结果：统一页面因 TLS EOF 失败；旺旺官方页面确认 245ml 保久乳，但未直接确认目录字段“复原乳”；卫龙官方页面确认“大面筋”，但未出现 65g 净含量。三项均保持 `partial`，未入库。
- 飞鹤星飞帆卓睿 1 段/3 段 750g 已执行管理员上传预检，两个 Markdown 均 `deduplicated`；API 回执显示原发布版本已存在，每份 6 个切片。
- 全量 API 回读仍为 139 份 `published`，分块、Embedding、索引和 SKU 绑定均为 139，缺失链接为 0。详细记录见 `.deploy/official-source-research/phase52-reconciliation.json` 和 `.deploy/knowledge-upload/phase53-feihe-upload.json`。

## 2026-12-21 图书网页资料补充

- 复旦大学图书馆候选《逐鹿》页面重定向到错误提示，未形成可用证据。
- 掌阅页面成功同时出现《双天至尊》、新星出版社和 ISBN `978-7-5133-6383-9`；已保存为 `知识库/books/book-04-shuangtianzhizun/official-web.md`，状态保持 `partial`，因为来源是阅读平台而不是出版社官方商品页，未上传和向量化。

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
