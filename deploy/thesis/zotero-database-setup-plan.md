# Zotero 文献库接入与论文引用补全计划

## 当前状态

- 项目论文初稿位于 deploy/thesis/draft/。
- 当前 Zotero MCP 已配置连接入口，但未发现本机 zotero.sqlite。
- 当前 Web API library、library ID 和 API key 均未配置。
- 当前无法从 Zotero 回读条目、集合、批注或附件，因此第 2 章的待补文献不能直接改写为已核验引用。
- 项目不会创建空的或伪造的 zotero.sqlite，也不会使用 MySQL、Redis 或 Milvus 替代 Zotero 文献库。
- Chroma 语义库配置已完成。由于 Windows 对包含中文父目录的路径有兼容性限制，配置使用 `G:/zotero_chroma_db`，该路径是指向项目 `G:/代码/lang-graph-lang-chain-projects/literature/chroma_db` 的 NTFS junction，数据仍落在项目目录内。
- `chromadb` 已安装，当前 Chroma 数据库已初始化，但文档数为 0，因为 Zotero library 尚未接通。

## 推荐接入方式

### 方案 A：本机 Zotero 数据库

适用于 Zotero 客户端已经在本机维护文献的情况。

1. 在 Zotero 客户端中确认数据目录位置。
2. 保证 MCP 进程能够读取该目录中的 zotero.sqlite。
3. 通过环境变量 ZOTERO_DB_PATH 指向真实绝对路径。
4. 重启 MCP 进程后执行只读回读。
5. 先读取 library 和条目，再读取集合、笔记、批注和附件元数据。

本方案只读取数据库和附件元数据。论文项目不复制完整 Zotero 数据库，也不把私有 PDF 纳入 Git。

### 方案 B：Zotero Web API

适用于本机没有可读数据库，或需要稳定的远程文献库访问。

需要由用户在 MCP 的安全配置中提供：

- library type，例如 user 或 group。
- library ID。
- 只读 API key 的安全引用。

API key 不写入项目文件、终端输出、论文、运行报告或前端构建产物。项目只保存配置引用名和脱敏连接状态。

## 项目级无密钥配置模板

将下列变量配置到 MCP 运行环境或本机私有环境文件中，不能把真实值提交到仓库。

ZOTERO_LIBRARY_TYPE=user
ZOTERO_LIBRARY_ID=<由用户提供的 library id>
ZOTERO_API_KEY_REF=<由 MCP 安全管理器提供的引用名>
ZOTERO_DB_PATH=<本机 zotero.sqlite 的绝对路径，可与 Web API 二选一>

配置规则：本机数据库优先使用 ZOTERO_DB_PATH，Web API 访问优先使用 MCP 的安全凭据绑定。不要同时配置两个来源后无条件覆盖，连接器必须在状态报告中明确实际使用的来源。

## 接通后的只读验收

1. 回读 library 标识和可访问性。
2. 按标题、作者、DOI 和关键词检索论文。
3. 读取与 RAG、BM25、DPR、RRF、Reranker、TOPSIS、证据支持问答相关的条目元数据。
4. 有权限时读取摘要、笔记和批注。附件全文只在用户明确授权且 MCP 支持安全读取时使用。
5. 建立论文引用映射，记录条目 key、题名、作者、年份、出处、DOI 或 URL、对应章节和支撑论断。
6. 运行引用审查，检查作者、年份、题名、出处和 DOI 是否来自 Zotero 回读结果。
7. 更新论文初稿、待补文献清单和学术门禁报告。

## 后续阶段

### P48 文献库接通

完成真实 library 回读，记录连接方式、可访问范围和不可读字段。只读失败时保留失败原因，不补造文献。

### P49 论文核心文献映射

为第 1、2、5、6、9 章建立论断到文献的映射，优先覆盖 RAG、稀疏检索、密集检索、RRF、重排和多属性决策。

### P50 引用审查与正文更新

把已核验文献写入 Markdown 初稿，统一引用编号和 GB/T 7714 参考文献条目。没有 Zotero 证据的内容继续保留待补标记。

### P51 学术门禁

检查引用存在性、论断与文献语境匹配、图表编号、实验数字、分母和限制说明。检查结果写入独立审查报告。

### P52 文献与实验版本固定

记录论文初稿版本、文献映射文件、实验数据文件和审查报告的 SHA-256。此阶段只固定可追溯材料，不自动提交、推送或发布。

### P53 项目文献库接通与全文索引

执行顺序固定为：

1. 用户启动 Zotero，并在设置中启用允许本机其他应用程序通信。
2. 通过 `zotero-mcp setup-info` 确认本地 API 或 Web API 的实际读权限。
3. 将 `literature/references.bib` 和 `literature/pdfs/` 导入指定 Zotero 集合。
4. 运行 `zotero-mcp update-db --fulltext`，确认文档数大于 0、最后更新时间和项目 Chroma 路径。
5. 对 `RAG citation verification`、`BM25 RRF reranker` 和 `TOPSIS product selection` 各执行一次只读查询。
6. 将命中条目、PDF 索引状态和失败原因写入脱敏验收报告。

当前 P53 的阻塞条件是 Zotero 本地 API 未运行且没有 Web API library 凭据。该条件需要用户在本机 Zotero 中完成授权，项目不会代为覆盖主库或猜测 library ID。

## 当前需要人工提供的内容

二选一即可：

1. 真实 zotero.sqlite 的绝对路径，或让 MCP 进程环境提供 ZOTERO_DB_PATH。
2. 在 MCP 安全配置中绑定 Zotero Web API 的 library type、library ID 和只读 API key 引用。

不需要在聊天中发送 API key、数据库文件、Cookie 或私有附件。接通后我会先做只读回读，再更新论文文件。

## 当前限制

截至本计划生成时，Zotero library 尚未可读。因此项目当前只能确认论文草稿结构和实验数据映射，不能声称 Zotero 文献已完成导入、核验或引用更新。
