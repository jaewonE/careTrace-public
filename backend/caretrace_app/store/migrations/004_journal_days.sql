-- 날짜별 일지의 저장 위치를 옮긴 문서에도 출처 migrate를 남긴다.
CREATE TABLE document_version_new (
    document_id INTEGER NOT NULL REFERENCES document (id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    cause TEXT NOT NULL CHECK (cause IN ('generate', 'edit', 'restore', 'import', 'external', 'migrate')),
    element_key TEXT,
    generation_id INTEGER REFERENCES generation (id),
    path TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')),
    PRIMARY KEY (document_id, version)
);
INSERT INTO document_version_new SELECT * FROM document_version;
DROP TABLE document_version;
ALTER TABLE document_version_new RENAME TO document_version;
