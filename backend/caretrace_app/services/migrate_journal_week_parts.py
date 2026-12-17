"""주 문서를 원본 표의 세 칸으로 한 번 정리한다. 옛 .history와 온톨로지는 건드리지 않는다.

파일을 쓰기 전에 setting에 글·해시를 남기고, 문서의 버전·진행 상태를 함께 커밋한다.
파일만 바뀐 채 꺼졌어도 같은 계획으로 색인과 버전을 마저 만든다.
"""

import logging
from pathlib import Path

from ..store import docs
from ..store.db import dumps, loads
from . import formats, versions
from .errors import Invalid

log = logging.getLogger(__name__)
_MARK = "migration.journal_week_parts.v1"
_OLD_PLAN_KEY = "다음 주 계획"
_REMOVE_KEYS = {"추구하는 인간상", "흥미와 지원 계획", "지난 계획 실행"}


def _remember(conn, plan):
    conn.execute("INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)", (_MARK, dumps(plan)))
    conn.commit()


def _entry(conn, data_dir, path):
    before = path.read_text(encoding="utf-8")
    doc = docs.parse(before)
    old = docs.get_element(doc, _OLD_PLAN_KEY)
    renamed = old is not None and docs.get_element(doc, formats.NEXT_PLAN_KEY) is None
    if old is not None and not renamed:
        log.warning("주간 칸 이전 충돌: %s에 %s가 이미 있어 두 글을 남깁니다", path.name, formats.NEXT_PLAN_KEY)
    docs.index_doc(conn, data_dir, "journal", path.stem)
    row = conn.execute("SELECT e.generated_hash FROM element e JOIN document d ON d.id = e.document_id "
                       "WHERE d.type = 'journal' AND d.period = ? AND e.key = ?", (path.stem, _OLD_PLAN_KEY)).fetchone()
    if renamed:
        old.key = formats.NEXT_PLAN_KEY
    doc.elements = [e for e in doc.elements if e.key not in _REMOVE_KEYS]
    return {"before": before, "after": docs.render(doc), "renamed": renamed,
            "generated_hash": row["generated_hash"] if row else None, "written": False}


def migrate(conn, data_dir: Path):
    row = conn.execute("SELECT value FROM setting WHERE key = ?", (_MARK,)).fetchone()
    plan = loads(row["value"]) if row else None
    if plan and plan["done"]:
        return
    if plan is None:
        plan = {"done": False, "weeks": {}}
        for path in sorted((Path(data_dir) / "docs" / "journal").glob("*.md")):
            try:
                docs.check_period("journal", path.stem)
                entry = _entry(conn, data_dir, path)
            except Invalid:
                log.warning("주간 칸 이전: 읽을 수 없는 주 문서 %s를 남깁니다", path.name)
                continue
            if entry["before"] != entry["after"]:
                plan["weeks"][path.stem] = entry
        _remember(conn, plan)
    for week, entry in plan["weeks"].items():
        if entry["written"]:
            continue
        path = docs.doc_path(data_dir, "journal", week)
        if not path.is_file():
            log.warning("주간 칸 이전: 사라진 주 문서 %s를 건너뜁니다", path.name)
            entry["written"] = True
            _remember(conn, plan)
            continue
        if path.read_text(encoding="utf-8") not in (entry["before"], entry["after"]):
            # 중단 중 바깥에서 고친 글은 덮지 않고 지금 파일로 계획을 다시 잡는다.
            entry = plan["weeks"][week] = _entry(conn, data_dir, path)
            _remember(conn, plan)
        docs.write_atomic(path, entry["after"])
        if entry["renamed"]:
            # 행의 키만 먼저 바꾸면 id·generated_hash 등도 유지한 채 다시 색인할 수 있다.
            conn.execute("UPDATE element SET key = ? WHERE document_id = "
                         "(SELECT id FROM document WHERE type = 'journal' AND period = ?) AND key = ? "
                         "AND NOT EXISTS (SELECT 1 FROM element e WHERE e.document_id = element.document_id AND e.key = ?)",
                         (formats.NEXT_PLAN_KEY, week, _OLD_PLAN_KEY, formats.NEXT_PLAN_KEY))
        hashes = {formats.NEXT_PLAN_KEY: entry["generated_hash"]} if entry["renamed"] else None
        doc_id, _ = docs.index_doc(conn, data_dir, "journal", week, hashes)
        versions.new_version(conn, data_dir, doc_id, "migrate")
        entry["written"] = True
        _remember(conn, plan)
    _remember(conn, {"done": True})
