"""옛 알림장 안의 일지를 주 문서로 한 번 옮긴다. 앱이 요청을 받기 전에 실행한다.

파일과 SQLite는 함께 커밋할 수 없으므로 먼저 옮길 글·색인 정보를 setting에 남긴다.
문서마다 버전과 진행 상태를 함께 커밋한다. 중간에 꺼지면 이 계획으로 이어서 끝낸다.
"""

import logging
from datetime import date
from pathlib import Path

from ..store import docs
from ..store.db import dumps, loads
from . import versions
from .errors import Invalid

log = logging.getLogger(__name__)
_MARK = "migration.journal_days.v1"


def _remember(conn, plan):
    conn.execute("INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)", (_MARK, dumps(plan)))
    conn.commit()


def _plan(conn, data_dir):
    groups = {}
    for path in sorted((Path(data_dir) / "docs" / "notice").glob("*.md")):
        try:
            docs.check_period("notice", path.stem)
            doc = docs.read_doc(path)
        except Invalid:
            log.warning("일지 이전: 읽을 수 없는 알림장 %s를 남깁니다", path.name)
            continue
        el = docs.get_element(doc, "일지")
        if el is None:
            continue
        day = date.fromisoformat(path.stem)
        week, key = docs._iso_week(day), docs.day_key(day)
        target = docs.doc_path(data_dir, "journal", week)
        if target.is_file() and docs.get_element(docs.read_doc(target), key) is not None:
            log.warning("일지 이전 충돌: %s → %s의 %s. 알림장 원본을 남깁니다", path.name, week, key)
            continue
        row = conn.execute("SELECT e.generated_hash FROM element e JOIN document d ON d.id = e.document_id "
                           "WHERE d.type = 'notice' AND d.period = ? AND e.key = '일지'", (path.stem,)).fetchone()
        # 생성 출처는 원래 generation을 그대로 가리킨다. 해석 등 다른 연결도 바꾸지 않는다.
        gen = conn.execute("SELECT id FROM generation WHERE task = 'journal_day' AND period = ? "
                           "AND ok = 1 ORDER BY id DESC LIMIT 1", (path.stem,)).fetchone()
        term = conn.execute("SELECT id FROM term WHERE start_date <= ? AND (end_date IS NULL OR end_date >= ?) "
                            "ORDER BY start_date DESC LIMIT 1", (path.stem, path.stem)).fetchone()
        group = groups.setdefault(week, {"days": [], "written": False, "term": str(term["id"]) if term else doc.meta.get("term", "")})
        group["days"].append({"date": path.stem, "key": key, "text": el.text,
                              "generated_hash": row["generated_hash"] if row else None,
                              "generation_id": gen["id"] if gen else None, "removed": False})
    return {"done": False, "weeks": groups}


def _sync(conn, data_dir, type_, period):
    # 앞선 시도가 파일만 저장했어도 external 버전을 더 만들지 않고 이어 간다.
    path = docs.doc_path(data_dir, type_, period)
    if path.is_file():
        docs.index_doc(conn, data_dir, type_, period)


def migrate(conn, data_dir: Path):
    row = conn.execute("SELECT value FROM setting WHERE key = ?", (_MARK,)).fetchone()
    plan = loads(row["value"]) if row else None
    if plan and plan["done"]:
        return
    if plan is None:
        plan = _plan(conn, data_dir)
        _remember(conn, plan)  # 파일을 고치기 전에 원래 글과 해시를 남긴다
    for week, group in plan["weeks"].items():
        if not group["written"]:
            _sync(conn, data_dir, "journal", week)
            path = docs.doc_path(data_dir, "journal", week)
            current = docs.read_doc(path) if path.is_file() else docs.Doc()
            for d in group["days"]:
                existing = docs.get_element(current, d["key"])
                d["conflict"] = existing is not None and existing.text != d["text"]
                if d["conflict"]:
                    log.warning("일지 이전 재시작 중 충돌: %s의 %s. 알림장 원본을 남깁니다", week, d["key"])
            moving = [d for d in group["days"] if not d["conflict"]]
            gids = {d["generation_id"] for d in moving}
            if moving:
                versions.write_elements(conn, data_dir, "journal", week,
                                        [(d["key"], d["text"]) for d in moving], "migrate",
                                        generation_id=next(iter(gids)) if len(gids) == 1 else None,
                                        meta={"term": group["term"]} if not docs.doc_path(data_dir, "journal", week).exists() else None)
            doc_id = docs._row(conn, "journal", week)["id"]
            for d in moving:
                conn.execute("UPDATE element SET generated_hash = ? WHERE document_id = ? AND key = ?",
                             (d["generated_hash"], doc_id, d["key"]))
            group["written"] = True
            _remember(conn, plan)
        for d in group["days"]:
            if d["removed"] or d.get("conflict"):
                continue
            target = docs.doc_path(data_dir, "journal", week)
            copied = docs.get_element(docs.read_doc(target), d["key"]) if target.is_file() else None
            if d["text"].strip() and (copied is None or copied.text != d["text"]):
                log.warning("일지 이전 중 주 문서의 %s가 바뀌어 알림장 원본을 남깁니다", d["key"])
                d["removed"] = True
                _remember(conn, plan)
                continue
            path = docs.doc_path(data_dir, "notice", d["date"])
            if path.is_file():
                current = docs.get_element(docs.read_doc(path), "일지")
                if current is not None and current.text != d["text"]:
                    log.warning("일지 이전 중 알림장 %s의 글이 바뀌어 원본을 남깁니다", d["date"])
                else:
                    _sync(conn, data_dir, "notice", d["date"])
                    versions.write_elements(conn, data_dir, "notice", d["date"], [], "migrate", remove_keys=["일지"])
            d["removed"] = True
            _remember(conn, plan)
    _remember(conn, {"done": True})
