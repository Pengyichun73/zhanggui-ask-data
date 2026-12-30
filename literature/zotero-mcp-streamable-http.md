# Zotero MCP Streamable HTTP 启动说明

项目内启动命令：

zotero-mcp serve --transport streamable-http --host 127.0.0.1 --port 8105

服务地址：

http://127.0.0.1:8105/mcp

当前服务仍依赖本机 Zotero 数据库或 Web API 配置。启动进程不会自动导入项目中的 BibTeX，也不会在没有可读 library 时生成有效索引。

全文索引命令：

zotero-mcp update-db --fulltext --config-path "$env:USERPROFILE\\.config\\zotero-mcp\\config.json"

执行前提是 Zotero 已运行并且已导入 literature/references.bib。索引目录已经配置为项目内 literature/chroma_db。
