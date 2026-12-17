-- 알림장 한글 내보내기. export_file.type CHECK에 notice를 더한다(009와 같은 방식으로 표를 다시 만든다).
-- type: journal | observation | notice, period: 주(YYYY-Www) | 달(YYYY-MM) | 날짜(YYYY-MM-DD). child_id는 관찰 일지만.
CREATE TABLE export_file_new (
    id          INTEGER PRIMARY KEY,
    type        TEXT NOT NULL CHECK (type IN ('journal', 'observation', 'notice')),
    period      TEXT NOT NULL,
    child_id    INTEGER REFERENCES child (id) ON DELETE CASCADE,
    path        TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    exported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);
INSERT INTO export_file_new SELECT * FROM export_file;
DROP TABLE export_file;
ALTER TABLE export_file_new RENAME TO export_file;
CREATE UNIQUE INDEX export_file_key ON export_file (type, period, IFNULL(child_id, 0));
