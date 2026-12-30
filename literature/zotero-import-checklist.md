# Zotero 项目文献导入清单

目标集合：`毕设-掌柜智元RAG`

## 当前输入包

- BibTeX：`references.bib`，共 15 条已核验元数据。
- 开放获取 PDF：`pdfs/`，当前 10 份文件已完成 PDF 头校验。
- 仅元数据条目：5 条，原因是公开下载接口不可用或需要校园网权限。
- 项目语义索引：物理目录为 `chroma_db/`，MCP 通过 `G:/zotero_chroma_db` 访问。

## 用户侧导入步骤

1. 安装并启动 Zotero 10 或更高版本。
2. 在设置中启用允许本机其他应用程序与 Zotero 通信。
3. 创建集合 `毕设-掌柜智元RAG`。
4. 导入 `G:/代码/lang-graph-lang-chain-projects/literature/references.bib`。
5. 将 `G:/代码/lang-graph-lang-chain-projects/literature/pdfs/` 中的 PDF 附加到对应条目。
6. 确认附件路径可读后，通知继续执行只读回读和全文索引。

## 接通后的命令

```powershell
G:/Python 3.12/Scripts/zotero-mcp.EXE setup-info
G:/Python 3.12/Scripts/zotero-mcp.EXE update-db --fulltext
G:/Python 3.12/Scripts/zotero-mcp.EXE setup-info
```

## 验收门槛

- `zotero_list_libraries` 能返回真实 library。
- 集合中能回读 15 条条目，且标题、作者、年份和 DOI 或 arXiv ID 与 `references.bib` 一致。
- Chroma 文档数大于 0，最后更新时间已更新。
- 3 个只读查询均返回真实条目：`RAG citation verification`、`BM25 RRF reranker`、`TOPSIS product selection`。
- 查询结果能够区分已附加 PDF、仅元数据和待手动补 PDF 条目。

## 不自动处理的内容

- 不覆盖现有 Zotero 主库。
- 不创建伪造 `zotero.sqlite`。
- 不在项目中保存 API key。
- 不将仅有元数据的条目写成已完成全文索引。
