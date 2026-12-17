-- 관찰 일지 이미지 첨부(아이·달마다 살아 있는 것 최대 2장). 파일은 자료 폴더 아래에 두고 path는 그 기준 상대 경로.
-- 지우면 deleted_at만 기록하고 파일은 남긴다(soft delete). 생성 입력에는 쓰지 않는다.
CREATE TABLE observation_image (
    id            INTEGER PRIMARY KEY,
    child_id      INTEGER NOT NULL REFERENCES child (id) ON DELETE CASCADE,
    month         TEXT NOT NULL,
    path          TEXT NOT NULL,
    original_name TEXT NOT NULL DEFAULT '',
    mime          TEXT NOT NULL DEFAULT '',
    size          INTEGER NOT NULL DEFAULT 0,
    position      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')),
    deleted_at    TEXT
);
CREATE INDEX observation_image_child_month ON observation_image (child_id, month, deleted_at);
