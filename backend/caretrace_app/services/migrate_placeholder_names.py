"""2026-11-16: 이미 저장된 자료의 'OO'·'00'(아무개)를 한 번 아이 이름으로 펼친다.

알림장 문서의 `알림장: OO`/`00` 요소는 그날 결석·가정보육이 아니고 자기 알림장이 없는 아이마다 이름을 넣은 개별 알림장으로,
said_name이 OO/00인 unresolved 장면은 그날 같은 대상 아이마다 child 장면으로 바꾼다(placeholder_names의 규칙 그대로).
다시 돌려도 바뀔 것이 없어 같은 결과다.
"""

import logging
from pathlib import Path

from ..store import docs
from ..store.db import dumps
from . import placeholder_names as ph
from . import versions
from .errors import Invalid

log = logging.getLogger(__name__)
_MARK = "migration.placeholder_names.v1"


def _term_id(conn, day: str) -> int | None:
    row = conn.execute("SELECT id FROM term WHERE start_date <= ? AND (end_date IS NULL OR end_date >= ?) "
                       "ORDER BY start_date DESC LIMIT 1", (day, day)).fetchone()
    return row["id"] if row else None


def _notices(conn, data_dir: Path) -> None:
    for path in sorted((Path(data_dir) / "docs" / "notice").glob("*.md")):
        try:
            docs.check_period("notice", path.stem)
            doc = docs.read_doc(path)
        except Invalid:
            log.warning("이름 펼치기: 읽을 수 없는 알림장 %s를 남깁니다", path.name)
            continue
        found = [e for e in doc.elements if e.key in ph.NOTICE_KEYS]
        term = _term_id(conn, path.stem)
        if not found or term is None:
            continue
        items = [(e.key, e.text) for e in doc.elements if e.key.startswith("알림장:")]
        out = ph.expand_notices(items, ph.present_children(conn, term, path.stem))
        keep = {k for k, _ in items if k not in ph.NOTICE_KEYS}
        added = [(k, t) for k, t in out if k not in keep]
        if not added:
            log.warning("이름 펼치기: %s에 알림장을 받을 아이가 없어 %s를 남깁니다", path.name, found[0].key)
            continue
        versions.write_elements(conn, data_dir, "notice", path.stem, added, "migrate",
                                mark_generated=False, remove_keys=[e.key for e in found])


def _scenes(conn) -> None:
    rows = conn.execute("SELECT * FROM observation WHERE subject = 'unresolved' AND TRIM(said_name) IN ('OO', '00') "
                        "ORDER BY date, id").fetchall()
    kids: dict[tuple[int, str], list[tuple[int, str]]] = {}
    for r in rows:
        kids_ = kids.setdefault((r["term_id"], r["date"]), ph.present_children(conn, r["term_id"], r["date"]))
        if not kids_:
            continue
        # 첫 아이에게 원래 행을 주고(해석 근거가 그대로 이어진다) 나머지는 복사한다
        conn.execute("UPDATE observation SET subject = 'child', child_id = ? WHERE id = ?", (kids_[0][0], r["id"]))
        for cid, _ in kids_[1:]:
            conn.execute(
                "INSERT INTO observation (term_id, date, subject, child_id, said_name, play_id, kind, scene, generation_id) "
                "VALUES (?, ?, 'child', ?, ?, ?, ?, ?, ?)",
                (r["term_id"], r["date"], cid, r["said_name"], r["play_id"], r["kind"], r["scene"], r["generation_id"]))


def migrate(conn, data_dir: Path):
    if conn.execute("SELECT 1 FROM setting WHERE key = ?", (_MARK,)).fetchone():
        return
    _notices(conn, data_dir)
    _scenes(conn)
    conn.execute("INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)", (_MARK, dumps({"done": True})))
    conn.commit()
