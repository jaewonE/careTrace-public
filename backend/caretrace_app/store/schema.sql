-- careTrace 앱 SQLite 스키마 판 1 (설계: app/docs/architecture.md 4.2절)
-- 날짜 YYYY-MM-DD, 시각 YYYY-MM-DDTHH:MM:SS (TEXT). JSON 값은 TEXT.
-- 업무 규칙(텀 규칙 등)은 서비스 코드가 지킨다. 트리거는 FTS 동기화만 둔다.

-- 설정: 모델 배정, 정책 시험 개수 N, 특이사항 등 (key -> JSON 또는 글)
CREATE TABLE setting (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- 텀(반 한 학기·한 해). end_date가 NULL이면 현재 텀. special은 정기 활동 {"수": "몸놀이"}
CREATE TABLE term (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    age_group  TEXT NOT NULL CHECK (age_group IN ('0~1세', '2세')),
    start_date TEXT NOT NULL,
    end_date   TEXT,
    special    TEXT NOT NULL DEFAULT '{}'
);
-- 현재 텀은 하나뿐
CREATE UNIQUE INDEX term_current ON term ((end_date IS NULL)) WHERE end_date IS NULL;

-- 아이. short_name은 성 뗀 이름(프롬프트·머리글에 씀). photo는 자료 폴더 기준 상대 경로
CREATE TABLE child (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    short_name TEXT NOT NULL UNIQUE,
    sex        TEXT CHECK (sex IN ('여', '남')),
    birth_date TEXT,
    photo      TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- 텀별 아이 구성. left_on이 비면 활성
CREATE TABLE term_child (
    term_id  INTEGER NOT NULL REFERENCES term (id),
    child_id INTEGER NOT NULL REFERENCES child (id) ON DELETE CASCADE,
    joined_on TEXT NOT NULL,
    left_on  TEXT,
    PRIMARY KEY (term_id, child_id)
);

-- 아이별 결석·휴가 (날짜당 한 건)
CREATE TABLE absence (
    child_id INTEGER NOT NULL REFERENCES child (id) ON DELETE CASCADE,
    date     TEXT NOT NULL,
    reason   TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (child_id, date)
);

-- 문서 색인(파일에서 다시 만들 수 있음). period: '2026-10-26' | '2026-W44' | '2026-10'. version = 지금 파일의 버전 번호
CREATE TABLE document (
    id      INTEGER PRIMARY KEY,
    type    TEXT NOT NULL CHECK (type IN ('notice', 'journal', 'observation')),
    period  TEXT NOT NULL,
    term_id INTEGER REFERENCES term (id),
    path    TEXT NOT NULL,
    mtime   REAL,
    version INTEGER NOT NULL DEFAULT 0,
    UNIQUE (type, period)
);

-- 문서 글의 버전 기록. path는 .history 아래 상대 경로. element_key는 바뀐 요소(여럿이면 NULL)
CREATE TABLE document_version (
    document_id   INTEGER NOT NULL REFERENCES document (id) ON DELETE CASCADE,
    version       INTEGER NOT NULL,
    cause         TEXT NOT NULL CHECK (cause IN ('generate', 'edit', 'restore', 'import', 'external')),
    element_key   TEXT,
    generation_id INTEGER REFERENCES generation (id),
    path          TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')),
    PRIMARY KEY (document_id, version)
);

-- 문서 안의 요소(메모·알림장 글·일지 날 등). generated_hash가 text_hash와 다르면 "고침"
CREATE TABLE element (
    id             INTEGER PRIMARY KEY,
    document_id    INTEGER NOT NULL REFERENCES document (id) ON DELETE CASCADE,
    key            TEXT NOT NULL,
    kind           TEXT NOT NULL,  -- memo | extra | notes | notice | journal_day | week_input | week_note | week_part | observation | obs_memo | export
    child_id       INTEGER REFERENCES child (id),
    ord            INTEGER NOT NULL DEFAULT 0,
    text           TEXT NOT NULL DEFAULT '',
    text_hash      TEXT NOT NULL DEFAULT '',
    generated_hash TEXT,
    UNIQUE (document_id, key)
);
CREATE INDEX element_child ON element (child_id);

-- 요소 글 전문 검색(한국어 부분 검색). element와 트리거로 동기화
CREATE VIRTUAL TABLE element_fts USING fts5(text, content='element', content_rowid='id', tokenize='trigram');

CREATE TRIGGER element_fts_ai AFTER INSERT ON element BEGIN
    INSERT INTO element_fts (rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER element_fts_ad AFTER DELETE ON element BEGIN
    INSERT INTO element_fts (element_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE TRIGGER element_fts_au AFTER UPDATE ON element BEGIN
    INSERT INTO element_fts (element_fts, rowid, text) VALUES ('delete', old.id, old.text);
    INSERT INTO element_fts (rowid, text) VALUES (new.id, new.text);
END;

-- 생성 기록: 무엇을 넣어 무엇이 나왔나. 정책 시험과 온톨로지의 출처
CREATE TABLE generation (
    id         INTEGER PRIMARY KEY,
    task       TEXT NOT NULL,  -- notice | context | journal_day | journal_week | observation | card | block_revise | policy_review
    period     TEXT,
    child_id   INTEGER REFERENCES child (id),
    cli        TEXT,
    model      TEXT,
    blocks     TEXT NOT NULL DEFAULT '{}',  -- {"notice.style": 3, "notice.policy": "default"}
    input      TEXT NOT NULL DEFAULT '{}',  -- 렌더러에 넣은 인자(JSON). 다시 돌릴 수 있어야 한다
    prompt     TEXT,
    output     TEXT,
    ok         INTEGER NOT NULL DEFAULT 0 CHECK (ok IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- 온톨로지: 놀이(그날 한 놀이)
CREATE TABLE play (
    id            INTEGER PRIMARY KEY,
    term_id       INTEGER NOT NULL REFERENCES term (id),
    date          TEXT NOT NULL,
    name          TEXT NOT NULL,
    setting       TEXT,
    materials     TEXT NOT NULL DEFAULT '[]',
    support       TEXT,
    cause         TEXT,
    generation_id INTEGER REFERENCES generation (id)
);
CREATE INDEX play_term_date ON play (term_id, date);

-- 온톨로지: 관찰(아이나 반이 한 장면). subject가 unresolved면 이름 확인 대기
CREATE TABLE observation (
    id            INTEGER PRIMARY KEY,
    term_id       INTEGER NOT NULL REFERENCES term (id),
    date          TEXT NOT NULL,
    subject       TEXT NOT NULL CHECK (subject IN ('child', 'class', 'unresolved')),
    child_id      INTEGER REFERENCES child (id),
    said_name     TEXT,
    play_id       INTEGER REFERENCES play (id),
    kind          TEXT NOT NULL CHECK (kind IN ('play', 'routine', 'home')),
    scene         TEXT NOT NULL,
    generation_id INTEGER REFERENCES generation (id)
);
CREATE INDEX observation_child_date ON observation (child_id, date);
CREATE INDEX observation_play ON observation (play_id);
CREATE INDEX observation_generation ON observation (generation_id);

-- 온톨로지: 해석(관찰을 보육과정으로 읽은 글)
CREATE TABLE interpretation (
    id            INTEGER PRIMARY KEY,
    term_id       INTEGER NOT NULL REFERENCES term (id),
    date          TEXT NOT NULL,
    subject       TEXT NOT NULL CHECK (subject IN ('child', 'class', 'unresolved')),
    child_id      INTEGER REFERENCES child (id),
    text          TEXT NOT NULL,
    curriculum    TEXT,
    change        TEXT,
    plan          TEXT,
    generation_id INTEGER REFERENCES generation (id)
);
CREATE INDEX interpretation_child_date ON interpretation (child_id, date);
CREATE INDEX interpretation_generation ON interpretation (generation_id);

-- 온톨로지: 해석의 근거가 된 관찰 (role: 근거의 역할)
CREATE TABLE interpretation_evidence (
    interpretation_id INTEGER NOT NULL REFERENCES interpretation (id),
    observation_id    INTEGER NOT NULL REFERENCES observation (id),
    role              TEXT,
    PRIMARY KEY (interpretation_id, observation_id)
);
CREATE INDEX interpretation_evidence_observation ON interpretation_evidence (observation_id);

-- 온톨로지: 해석에서 이어진 다음 놀이 계획과 실행 상태
CREATE TABLE follow_up (
    interpretation_id INTEGER NOT NULL REFERENCES interpretation (id),
    play_id           INTEGER NOT NULL REFERENCES play (id),
    status            TEXT,
    basis             TEXT,
    PRIMARY KEY (interpretation_id, play_id)
);

-- 아이 카드(화면에 직접 보이지 않음. 채팅 에이전트가 읽고 고친다)
CREATE TABLE child_card (
    child_id      INTEGER PRIMARY KEY REFERENCES child (id) ON DELETE CASCADE,
    body          TEXT NOT NULL DEFAULT '',
    generation_id INTEGER REFERENCES generation (id),
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- 정책(프롬프트 블록)의 판 목록. 문서별 policy·style 두 블록
CREATE TABLE prompt_block (
    id         INTEGER PRIMARY KEY,
    doc        TEXT NOT NULL CHECK (doc IN ('notice', 'journal_daily', 'journal_weekly', 'observation', 'card')),
    kind       TEXT NOT NULL CHECK (kind IN ('policy', 'style')),
    version    INTEGER NOT NULL,
    body       TEXT NOT NULL,
    reason     TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')),
    UNIQUE (doc, kind, version)
);

-- 블록 고치기 제안과 시험 결과. preview: [{generation_id, before, after}], review(해석)
CREATE TABLE block_revision (
    id          INTEGER PRIMARY KEY,
    doc         TEXT NOT NULL,
    kind        TEXT NOT NULL,
    request     TEXT NOT NULL,
    proposed    TEXT,
    explanation TEXT,
    status      TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'applied', 'discarded')),
    preview     TEXT NOT NULL DEFAULT '{}',
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- 긴 작업(생성·정책 시험). steps: [{name, status(pending|running|done|failed|quota), error, reset_at}]
CREATE TABLE job (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,
    params     TEXT NOT NULL DEFAULT '{}',
    steps      TEXT NOT NULL DEFAULT '[]',
    status     TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- 채팅 대화. cli_session_id는 채팅 CLI가 이어 말하는 데 쓰는 번호
CREATE TABLE chat_session (
    id             INTEGER PRIMARY KEY,
    title          TEXT NOT NULL DEFAULT '',
    cli_session_id TEXT,
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')),
    updated_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- 채팅 말풍선. links: [{tab, path, label}]
CREATE TABLE chat_message (
    id         INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES chat_session (id) ON DELETE CASCADE,
    role       TEXT NOT NULL,
    content    TEXT NOT NULL DEFAULT '',
    links      TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);
CREATE INDEX chat_message_session ON chat_message (session_id, id);
