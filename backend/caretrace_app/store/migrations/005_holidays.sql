-- 자동으로 받은 공휴일. 교사의 개원·휴원 선택은 알림장 머리말에 둔다.
CREATE TABLE holiday (
    date TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'ics',
    fetched_at TEXT
);
