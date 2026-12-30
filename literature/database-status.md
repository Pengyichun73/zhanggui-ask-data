# Zotero MCP 项目数据库状态

更新时间：2026-12-29

## 已配置

| 组件 | 状态 | 位置或说明 |
|---|---|---|
| 文献 PDF 目录 | 已创建 | `literature/pdfs/`（10 份开放获取 PDF） |
| BibTeX 文献库 | 已创建 | `literature/references.bib`（15 条核验文献） |
| 中文阅读清单 | 已创建 | `literature/literature_index.md` |
| 项目专属 Zotero 库 | 已运行 | `literature/zotero_data/zotero.sqlite`（命令行 `-datadir` 隔离，未覆盖主库） |
| Zotero 集合 | 已写入 | `毕设-掌柜智元RAG`（Key: `LHJ9H8BL`，15 条文献，10 份 PDF 附件） |
| Zotero Local API | 已开启 | `127.0.0.1:23119`，local write 已授权 |
| Chroma 语义库 | 已初始化并完成索引 | 物理目录 `literature/chroma_db/`（`chroma.sqlite3` 2.62 MB，`Document count: 225`） |
| Chroma ASCII 访问路径 | 已配置 | `G:/zotero_chroma_db`，指向项目内物理目录 |
| Zotero MCP | 已安装 | `zotero-mcp-server 0.18.0` |
| MCP 客户端入口 | 已配置 | Claude Desktop `zotero` server + Magpie `zotero` MCP |

## 验收结果（2026-12-29）

1. `zotero-mcp setup-info` 回读：`Document count: 225`，`Last update: 2026-12-29T23:17:12.321077`，`Full-text indexing: enabled`。
2. `zotero_get_collection_items` 回读集合 `LHJ9H8BL`：15 条真实文献全部可读，其中 10 条附带 PDF 附件并已切分为全文 passage chunks，5 条无 OA PDF 仅保存核验元数据。
3. 三组测试查询已落盘 `.deploy/zotero-acceptance-queries.json`：
   - 语义检索 `RAG citation verification`：命中 *Retrieval-Augmented Generation for Large Language Models: A Survey* (2023, 有 PDF 全文)、*Self-RAG* (2023, 有 PDF 全文)、*RARR* (2023, 有 PDF 全文)、*Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks* (2020, 有 PDF 全文)、*FActScore* (2023, 有 PDF 全文)。
   - 语义检索 `BM25 RRF reranker`：命中 *Passage Re-ranking with BERT* (2019, 有 PDF 全文)、*Dense Passage Retrieval for Open-Domain Question Answering* (2020, 有 PDF 全文)。
   - 元数据检索 `TOPSIS` / `BM25` / `Reciprocal Rank Fusion`：命中 Behzadian (2012)、Opricovic & Tzeng (2004)、Salih (2019)、Robertson & Zaragoza (2009)、Cormack et al. (2009)（均无 OA PDF，仅元数据可检，未冒充全文命中）。

## 仍保留的限制

- 5 篇无开放获取 PDF 的经典文献（BM25、RRF、TOPSIS 3 篇）需校园网或作者主页手动补 PDF 后再执行一次 `update-db --fulltext` 才能进入全文 passage 检索。
- 索引日志中抽取年份显示 `2026` 为本地导入/抽取日期，论文引用统一以 Zotero 条目真实发表年份为准。

## 安全边界

项目不会创建或覆盖用户原有 Zotero 主库，不会在仓库保存 API key，也不会将私有 PDF 或 Zotero 数据库提交到 Git。`zotero_data/` 仅作为用户明确选择项目专属 Zotero profile 后的预留目录。
