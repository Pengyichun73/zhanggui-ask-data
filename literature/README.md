# Project Literature Database

This directory stores the thesis literature inputs and the project-scoped semantic index.

## Layout

- `pdfs/` stores downloaded open-access PDFs.
- `references.bib` stores verified bibliographic metadata.
- `literature_index.md` stores the Chinese reading map and citation use suggestions.
- `zotero_data/` is reserved for an explicitly selected Zotero profile and is intentionally empty until the user chooses a profile.
- `chroma_db/` is the physical target of the Zotero MCP semantic index.

## Windows path handling

Zotero MCP uses the ASCII path `G:/zotero_chroma_db` because ChromaDB warns when a Windows path contains non-ASCII parent directories. The path is an NTFS junction to this directory, so the data remains under the project root.

The semantic index is not considered complete until Zotero returns readable items and `zotero-mcp update-db --fulltext` reports a non-zero document count.
