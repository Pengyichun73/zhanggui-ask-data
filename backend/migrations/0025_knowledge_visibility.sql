CREATE TABLE IF NOT EXISTS knowledge_document_visibility (
    document_id VARCHAR(64) NOT NULL PRIMARY KEY,
    visibility VARCHAR(16) NOT NULL,
    version BIGINT NOT NULL,
    CONSTRAINT fk_kb_visibility_document FOREIGN KEY (document_id) REFERENCES knowledge_ingest_documents(id),
    CONSTRAINT ck_kb_visibility_value CHECK (visibility IN ('public', 'private')),
    CONSTRAINT ck_kb_visibility_version CHECK (version > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

INSERT INTO knowledge_document_visibility (document_id, visibility, version)
SELECT d.id, CASE WHEN EXISTS (
    SELECT 1 FROM catalog_document_links l
    JOIN knowledge_ingest_revisions r ON r.id = l.revision_id AND r.document_id = d.id
    WHERE l.document_id = d.id AND l.confirmed = 1 AND l.access_scope = 'public_catalog'
      AND r.id = d.published_revision_id AND r.status = 'published'
      AND (l.source_document_sha256 IS NULL OR l.source_document_sha256 = d.sha256)
) THEN 'public' ELSE 'private' END, 1
FROM knowledge_ingest_documents d
LEFT JOIN knowledge_document_visibility v ON v.document_id = d.id
WHERE v.document_id IS NULL;
