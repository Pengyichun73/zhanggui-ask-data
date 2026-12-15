# Milvus 2.4 → 2.5 与原生 BM25 安全升级方案

日期：2026-12-15。本文同时记录本次已执行的升级与验收结果。生产已切换到 Milvus `v2.5.27`；原 `v2.4.0` 镜像、原始卷和回滚快照仍保留。

## 目标与保护原则

- 保留现有 MySQL、Milvus、etcd、MinIO、ES 与共享 `zg-gateway` 的容器、卷和归属；禁止拿官方示例 Compose 覆盖项目配置。
- 原生产 Milvus 集合及其 dense 向量在新集合完整验收前只读保留。Native BM25 使用新集合，不原位改造生产集合。
- 先完成两条独立恢复路径的隔离演练：Milvus Backup 逻辑备份恢复，以及完整冷快照在克隆环境启动。两者不能指向现有生产卷。
- 全程使用写冻结、校验和、恢复演练、切换门禁和保留原卷；这些控制降低风险，**不能数学保证零数据丢失**。
- 任何阶段失败都停止向下一阶段推进。当前检索开关保持关闭，生产升级需单独授权。

## 已知基线与候选版本

项目服务器 Compose 项目名为 `zhanggui`，配置文件 `docker-compose.server.yml` 继承根 `docker-compose.yml` 的 Milvus 服务。当前逻辑卷为 `zg_etcd_data`、`zg_minio_data`、`zg_milvus_data`；本计划执行前必须在服务器重新核对 Compose 展开后的实际挂载源、Docker 卷标签、数据路径和服务镜像 digest，不能仅凭本地文件或历史文档判断。

- Milvus 目标候选：`milvusdb/milvus:v2.5.27`。官方发布矩阵对应 PyMilvus `2.5.18`，并说明 2.5.27 修复 metrics 端口认证绕过 CVE。执行前复核补丁发布说明、已知问题和支持矩阵，并检查 9091 端口没有公网/非必要网络暴露；若候选不再合适，记录理由后重新审批精确 tag 与 digest。
- Milvus Backup 候选：`v0.5.16`。官方兼容表列出 v2.4 → v2.5 可恢复；执行前必须再核对该工具版本、配置和目标补丁版兼容性。逻辑备份覆盖 Milvus collection metadata/segments/data，不替代 etcd、MinIO 与卷的冷快照。
- PyMilvus 对照候选：`2.5.18`。在独立环境核对官方 2.5 安装页与兼容表；应用当前声明 `pymilvus>=2.6.12`，不能因为服务端版本变化就盲目把应用 SDK 降级。分别验证当前 SDK 与 2.5 服务端的既有 API，再验证 native BM25 所需 schema/function/query API。
- 本仓库没有 `backend/uv.lock`。任何依赖调整前须决定是否增加锁文件；至少在验收证据中记录 Python、PyMilvus 精确版本、wheel/hash、安装 extras、Milvus server tag/digest 和 API 清单。未通过版本矩阵时不修改生产依赖。
- 当前生产入库契约的旧知识集合没有 native BM25 function/sparse 输出；L3 词面重排不是完整 sparse 检索。2.5 升级本身不会自动改造 schema 或为既有文档计算 BM25。

## 阶段 0：盘点与冻结基线

1. 确认项目、实例身份、维护窗口、可用磁盘、备份目标容量和恢复环境容量。备份必须在服务器故障域之外再保留一份校验副本；凭据单独加密存储。
2. 记录 Compose 源文件及其 SHA-256、`.env` 键名清单（不记录明文值）、Milvus/etcd/MinIO 镜像 tag 与 digest、容器启动参数、健康状态、实际数据卷挂载和存储桶。
3. 对 Milvus 列举全部集合、别名、schema、主键、字段类型、function、索引参数、分区、加载状态、行数及可查询状态。导出 collection properties 与应用实际查询过滤条件。
4. 对需要保留的数据制作可重复的逻辑指纹：按主键稳定排序，分别统计文本/metadata、dense 向量维度和数值校验摘要；不要把访问凭据写入清单。
5. 记录 etcd 集群身份及快照校验方式；记录 MinIO 中 Milvus 实际使用的 bucket/prefix 和对象数/容量。不得假设只备份 `zg_milvus_data` 就覆盖元数据与对象。
6. 生成只读检查报告并由操作者确认：集合清单与数据量匹配先前审核基线、所有写入者已知、磁盘及备份空间足够、独立恢复机可用。任何数量不符先停下调查。
7. 核对官方 2.5.27 standalone 升级说明中的 MinIO 迁移先决条件。项目当前 MinIO 是独立服务，记录其确切镜像和配置；若官方条件适用，先在克隆环境完成对应对象存储迁移演练。不能将“当前 MinIO 镜像较新”推定为 bucket/配置已经兼容，也不能在此次升级中顺带替换生产 MinIO。

## 阶段 1：停写与双层备份

### 1.1 建立写入屏障

1. 暂停知识入库、问数索引任务、管理索引工具及其他可能写 Milvus 的应用或脚本；API 查询可保留，但确认没有写路径。
2. 检查任务队列与正在执行的导入/索引任务，等待其进入明确终态；不能仅依赖“容器当前没日志”。
3. 记录写冻结开始时间与 Milvus 集合计数/指纹。写入屏障持续到切换通过或回滚完成。

### 1.2 Milvus Backup 逻辑备份

1. 固定 Milvus Backup `v0.5.16` 候选及其二进制 SHA-256，检查该工具对 Milvus 2.4 的支持、目标 2.5 恢复兼容矩阵、备份后端配置和权限范围。若版本或矩阵不匹配则停止，不临时换未经审查的 latest。
2. 配置只写入隔离备份 bucket/prefix 的最小权限账户；不得复用/打印 MinIO root 凭据。先用一个非生产探针确认权限，再对所有生产集合创建备份。
3. 对每个集合保存备份 ID、源集群/集合名、行数、开始结束时间、工具版本、命令摘要和日志。备份输出不得覆盖旧备份。
4. 等待工具明确报告完成，检查备份清单、对象数、总字节数、校验和，并将清单另存至独立故障域。进程退出码为 0 不足以代替内容核对。

### 1.3 冷快照

1. 逻辑备份完成后停止所有 Milvus 客户端写入者，再按受支持的顺序干净停止 Milvus、etcd 和 MinIO。
2. 在服务完全停止后，分别快照/归档**实际挂载的** Milvus、etcd 与 MinIO 数据目录，以及项目 Compose、配置和镜像 digest 记录。保留原始卷，不在原卷上压缩、改权限或启动其他版本。
3. 对每个归档记录大小、SHA-256、恢复路径、文件权限/属主信息、加密状态；做一次独立读取校验。将冷快照和逻辑备份分开存放。
4. 只在所有备份核对通过后继续。任何卷无法快照或校验失败，就恢复原服务到 2.4 并取消升级。

## 阶段 2：两个隔离恢复演练

### A. 逻辑备份恢复到新 2.5 环境

1. 在独立主机或隔离 Compose project 中准备全新的 etcd、MinIO 和 Milvus 数据目录、网络、端口及备份 bucket 只读凭据；与生产网络/卷明确隔离。
2. 启动候选 2.5 digest，并用固定 Milvus Backup 工具把 2.4 逻辑备份恢复至全新目标。不得将目标挂载到生产 MinIO/etcd/Milvus 卷。
3. 核对全部集合/别名/主键/字段/行数/分区/索引及 stable fingerprints。验证加载、过滤、查询、删除/更新语义（只在合成演练集合做写行为）。
4. 保存恢复日志与耗时、告警和校验报告；彻底停掉隔离环境后保留证据。

### B. 冷快照在克隆环境升级演练

1. 复制已校验的冷快照至另一套隔离目录和 Compose project，确认所有卷名带演练隔离前缀。
2. 在克隆卷上启动原 Milvus 2.4 digest，确认数据指纹与基线一致；再严格按官方 Standalone 升级步骤把**克隆**升级到候选 2.5 digest。
3. 检查服务启动日志、etcd 元数据迁移、MinIO 对象读取、集合加载和索引可用性；重复阶段 A 的 schema/数据核验与只读业务查询。
4. 记录完整的 2.4 克隆恢复步骤。若克隆升级失败，删除/封存的也只能是此隔离副本；生产卷和备份不触碰。

**通过门槛：**A、B 两种演练均能独立恢复到一致数据；关键目录与限定引用查询结果符合既有基线；无无法解释的数据差异；资源和启动时间在维护窗口内可接受。否则停止，不改生产镜像。

## 阶段 3：PyMilvus 与应用兼容矩阵

在隔离 Python 环境中测试，不改生产容器、不向现有索引写入：

1. 固定并分别验证当前应用候选 `pymilvus==2.6.12`（或经检查后的当前精确版本）对 Milvus `2.4.0`、候选 `2.5.27` 的 `MilvusClient` 初始化、`has_collection`、`describe_collection`、`list_collections`、dense search、过滤表达式、超时/关闭。
2. 使用另一隔离依赖环境验证 `pymilvus==2.5.18` 与目标 2.5 的 API。对照官方兼容表，核实是否必须与 server minor 匹配；不得把“能连接”当作 API 兼容已通过。
3. 对应用真实调用路径逐项核对：知识 dense 检索、分析字段/指标读取、索引构建/加载管理、collection schema/function 创建、native BM25 的文本插入和查询、HybridSearch/RRFRanker。生产应用如不调用管理 API，不必扩大其权限。
4. 在目标 2.5 候选上建删一个纯合成临时集合，验证 BM25 Function 的 schema、VARCHAR analyzer、稀疏输出字段、SPARSE_INVERTED_INDEX 参数、函数输入输出以及 query sparse input 的格式；记录实际 SDK 对象结构与序列化结果。
5. 检查现有三组依赖 extras 是否重复安装不一致版本。只有矩阵通过后，才决定统一 pin 到已验证版本，或为离线索引工具新增独立精确依赖锁；同时构建镜像并留存 SBOM/依赖清单。
6. 对每个版本组合记录命令、Python、操作系统、平台、PyMilvus 版本、server digest、API 方法、期望与实际结果。无法验证的操作标为未验证，不凭文档推断。

## 阶段 4：原生 BM25 sibling collection

1. 只在逻辑恢复的隔离 2.5 集群创建新 collection；原集合和生产别名保持只读。
2. schema 保留原主键、文档/修订/页码/治理关系、文本 metadata 与原 dense vector；增加经版本文档验证的可分析文本输入字段、BM25 Function 生成的 sparse 输出字段及索引。分析器先用三手册题集验证中文、英文型号、标点、大小写和精确代码。
3. 从冻结的恢复副本迁移已有数据行，保持主键及 dense 向量不变；由 2.5 Function 对已有文本生成 sparse，不重做 PDF/OCR/切片/embedding。
4. 以总行数、主键全集、逐行 canonical text/metadata hash、dense vector digest、函数/索引配置和加载结果验证新集合。所有不一致都阻止双读。
5. shadow 双读同一冻结题集：dense baseline 与新集合 dense+sparse 分开记录原始候选、scope 过滤前后、并集、排序、引用和耗时。限制 sparse 最多新增 8 个候选；dense top‑20 全部保留为锚点；候选总数和重排窗口最多 64；重排整体 3 秒超时。
6. sparse 搜索/函数/分析器失败时请求回到 dense 排序与 dense evidence，不把错误降级伪装为 hybrid 成功。owner、授权范围、已发布 revision 与治理关系的校验在两路检索前后保持一致。
7. 使用 16 题已批准人工校准集及新增长中文/多手册题，随机交错配置。报告证据命中、dense 回退/退化题、来源与页码有效性、拒答/澄清、越范围数、p50/p95 检索和端到端耗时；现有 480 chunks/三手册只代表窄范围样本。

**门槛：**不得出现 scope violation；已签核 dense 锚点不得因候选融合被提前丢弃；所有回归题逐条解释；模型答案引用与人工证据一致；p95 不能超出预先批准预算。未达到时保留 dense-only，不切别名。

## 阶段 5：生产维护窗口切换

仅在阶段 0–4 全部签核且用户另行明确批准生产窗口后执行：

1. 再次开启写冻结，确认队列静止；创建最后一份 Milvus Backup 和 etcd/MinIO/Milvus 冷快照，核验 SHA-256。
2. 保留旧 2.4 镜像 digest、Compose 文件、原始数据卷和旧应用镜像。严禁在没有新备份的情况下删除/重命名卷。
3. 按官方升级步骤升级生产服务；先只读检查原集合、然后对原生 BM25 新集合运行 shadow 查询，保持用户请求走 dense-only。
4. 比较基线行数/指纹，运行限定范围只读业务抽查、Milvus/MinIO/etcd 健康和应用 SDK canary；任何偏差立即进入失败恢复。
5. 只有以上通过，才能分阶段启用新查询开关；初始只对明确版本范围的小流量或内部请求 shadow，不允许直接对所有请求切换。
6. 观察期内保留 dense-only 路径及旧 collection。每阶段记录开始/结束时间、配置指纹、指标和回退结果。

## 失败恢复与回滚判定

### 升级期间、尚未接受任何新写入

1. 立即停止 API/Worker/入库等访问 Milvus 的项目写者并保持写冻结。
2. 停止 2.5 Milvus；不在 2.5 已修改的数据卷上启动 2.4。
3. 使用原封存的 2.4 Compose、镜像 digest 和**从未被 2.5 打开的原始卷**恢复启动；或者在干净卷上从 2.4 一致冷快照恢复。
4. 用原 SDK/2.4 容器核对全量集合清单、计数和基线指纹，执行限定只读查询。只有核对通过才恢复 API/Worker 与写入。

### 2.5 已接受写入后

- 不能假设 2.5 的 etcd/数据目录与新写入能安全降回 2.4。不得把已升级的卷直接挂给旧镜像。
- 以最新 2.5 一致备份恢复到新的 2.5 目标并前向修复；若业务必须回 2.4，需停写后设计经过验证的数据反向导出/转换，逐集合核对，不得丢弃 2.5 写入，也不得自动执行未经演练的反向迁移。

### 逻辑备份/恢复失败

1. 保留损坏/失败目标及日志用于诊断，不覆盖原备份。
2. 从另一个独立副本重新校验备份清单与对象完整性，修复隔离演练环境后重试；生产实例保持 2.4 与原卷。
3. 若两条备份路径均不能恢复，取消升级，维持 2.4 原状态，重新制定并演练备份策略。

### 原生 BM25 集合或质量验收失败

- 删除操作只允许针对隔离的实验 collection；生产阶段保留失败新集合以便调查，不删除原 dense collection、不清空卷。
- 关闭 sparse 查询开关/别名切换，使业务恢复 dense-only。检查授权、scope 和引用核验日志；若发现越界，暂停相关能力而不是仅切回排序。

## 执行记录模板与签核

执行时另建忽略目录审计记录，至少包含：操作者、工单/批准时间、服务与镜像 digest、卷源与快照 ID、停写时间、备份 ID、备份 SHA-256、恢复测试、SDK/API 矩阵、集合逐项差异、故障演练、开关/别名变化、回滚耗时、最终运行状态。**不得**保存明文密码、Access JWT、API Key 或用户问题正文。

| 阶段 | 进入条件 | 通过证据 | 当前状态 |
| --- | --- | --- | --- |
| 0 盘点 | 计划审核 | 清单、卷、指纹、容量基线 | 已完成 |
| 1 停写备份 | 阶段0批准 | 逻辑备份、最终冷快照及 SHA-256 | 已完成 |
| 2 双路径恢复 | 阶段1通过 | 2.5.27 隔离逻辑恢复、冷快照升级 | 已完成 |
| 3 SDK 矩阵 | 阶段2通过 | PyMilvus 3.0.4 dense/native BM25 API 核对 | 已完成 |
| 4 原生 BM25 | 阶段3通过 | 2035 行等价、生产题集双读、dense 回退 | 已完成 |
| 5 生产切换 | 用户单独批准 | 生产 2.5.27、旁路集合、应用开关 | 已完成 |

## 本次执行记录

- 生产升级前停止项目 API/Worker 及 Milvus 写入者；最后逻辑备份为 `zg_pre25_final_20261215`，升级完成后另存 `zg_post25_bm25_20261215`。备份对象保存在独立 MinIO bucket/prefix，原生产卷未删除。
- 最终冷快照来自实际卷 `zhanggui_zg_etcd_data`、`zhanggui_zg_milvus_data`、`zhanggui_zg_minio_data`，服务器与本机副本 SHA-256 已逐项一致：etcd `f6d9a3360782f34a8b6170cf2a32a69e2a69d3ae43410330c029efaaf3d4fe50`、Milvus `633de739fa3d74b882f2cc71d2a094a946ce146f3c7917f02928c4156e3d15bd`、MinIO `ec49a02ee4c7dfb81e82cd3a5346992504f8314d0b9e0e69635f51dfdaac6ba2`。
- 冷快照克隆升级与逻辑备份恢复均使用隔离目录、网络和容器；2.5.27 + PyMilvus 3.0.4 六集合数据指纹与基线一致。生产升级后再次核对六集合，结果仍一致。
- 新建 `zg_knowledge_bm25_v1_20261215`，2035 行；原字段、dense 向量指纹、BM25 Function、稀疏索引及加载状态核对通过。原 `zg_knowledge_chunks_v2` 未修改。
- 12 道人工签核题在隔离和生产集群各完成两次双读：dense 完整依据 8/12，并集 10/12；3 道 dense 漏召回被候选并集恢复，dense 已命中项未因融合丢失，范围越权为 0。两道多目标题仍需后续查询分解优化。
- 应用已在本机 API/Worker 读取 `KNOWLEDGE_NATIVE_BM25_ENABLED=true`、`KNOWLEDGE_HYBRID_RETRIEVAL_ENABLED=true` 和新集合名；BM25 查询失败仍返回 dense 基线，取消、权限和资料范围检查保持不变。
- 通用全量盘点器不能读取 Milvus 2.5 原生稀疏字段；BM25 专用校验器已完成字段/向量等价与索引核对，不能把通用盘点器中止记为数据丢失。
- 生产 API/Worker 已恢复运行；旧 2.4 原始卷、镜像和升级前快照保留。2.5 卷不得直接交给 2.4 镜像，失败恢复按本方案“2.5 已接受写入后”路径执行。

## 官方依据

- [Milvus 2.5 Standalone Docker Compose 升级](https://milvus.io/docs/v2.5.x/upgrade_milvus_standalone-docker.md)
- [Milvus Backup 概览与版本兼容矩阵](https://milvus.io/docs/milvus_backup_overview.md)
- [Milvus Backup 0.5.x CLI](https://milvus.io/docs/milvus_backup_cli.md)
- [Milvus 2.5 全文检索与 BM25 Function](https://milvus.io/docs/v2.5.x/full-text-search.md)
- [PyMilvus 安装与版本选择](https://milvus.io/docs/v2.5.x/install-pymilvus.md)
- [Milvus 2.5 Release Notes](https://milvus.io/docs/v2.5.x/release_notes.md)
