# 文档来源占位目录

默认关闭自动入库时，Compose 使用这个已存在的空 PDF 来源目录。

启用自动入库请在仓库根 `.env` 设置 `KNOWLEDGE_INGEST_ENABLED=true` 和已存在的 `KNOWLEDGE_SOURCE_HOST_DIR`。文档会只读挂载，不经浏览器上传。此目录中的实际文件默认不提交到 Git。
