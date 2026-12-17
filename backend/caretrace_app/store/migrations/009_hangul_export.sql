-- 한글(.hwpx) 내보내기. 문서 버전의 원인에 `export`를 더하고(004와 같은 방식으로 표를 다시 만든다),
-- 내보낸 파일 기록 표를 만든다. 같은 섹션·그림이면 파일을 다시 만들지 않는 판단에 쓴다.
CREATE TABLE document_version_new (
    document_id INTEGER NOT NULL REFERENCES document (id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    cause TEXT NOT NULL CHECK (cause IN ('generate', 'edit', 'restore', 'import', 'external', 'migrate', 'export')),
    element_key TEXT,
    generation_id INTEGER REFERENCES generation (id),
    path TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')),
    PRIMARY KEY (document_id, version)
);
INSERT INTO document_version_new SELECT * FROM document_version;
DROP TABLE document_version;
ALTER TABLE document_version_new RENAME TO document_version;

-- type: journal | observation, period: 주(YYYY-Www) | 달(YYYY-MM). child_id는 관찰 일지만.
-- source_hash = 섹션 글 + 사진 파일 내용 + 변환기 판. path는 내보낸 파일의 전체 경로.
CREATE TABLE export_file (
    id          INTEGER PRIMARY KEY,
    type        TEXT NOT NULL CHECK (type IN ('journal', 'observation')),
    period      TEXT NOT NULL,
    child_id    INTEGER REFERENCES child (id) ON DELETE CASCADE,
    path        TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    exported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);
CREATE UNIQUE INDEX export_file_key ON export_file (type, period, IFNULL(child_id, 0));
