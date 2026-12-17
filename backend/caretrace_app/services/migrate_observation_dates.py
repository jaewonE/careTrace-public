"""2026-11-15: 옛 관찰일지의 날짜 칸을 마지막 성공 기록의 남아 있는 장면으로 한 번 채운다."""

import logging
from pathlib import Path

from ..store import docs
from ..store.db import dumps
from . import observation, versions
from .errors import Invalid

log = logging.getLogger(__name__)
_MARK = "migration.observation_dates.v1"


def migrate(conn, data_dir: Path):
    if conn.execute("SELECT 1 FROM setting WHERE key = ?", (_MARK,)).fetchone():
        return
    children = list(conn.execute("SELECT id, short_name FROM child"))
    for path in sorted((Path(data_dir) / "docs" / "observation").glob("*.md")):
        try:
            start, end = observation.month_range(path.stem)
            doc = docs.read_doc(path)
        except Invalid:
            log.warning("관찰 날짜 채우기: 읽을 수 없는 월 문서 %s를 남깁니다", path.name)
            continue
        items = []
        for child in children:
            key = f"{observation.DATE}: {child['short_name']}"
            if docs.get_element(doc, child["short_name"]) is None or docs.get_element(doc, key) is not None:
                continue
            gen = observation._last_generation(conn, path.stem, child["id"])
            ids = set(observation._generation_picks(gen)) if gen else set()
            if not ids:
                continue
            # 사라진 장면 대신 자동 후보나 이전 성공 기록을 쓰지 않는다.
            picked = [dict(r) for r in conn.execute(
                "SELECT o.id, o.date, o.kind, p.setting, p.name AS play_name FROM observation o "
                "LEFT JOIN play p ON p.id = o.play_id WHERE o.subject = 'child' AND o.child_id = ? "
                "AND o.date BETWEEN ? AND ? AND o.kind IN ('play', 'routine')", (child["id"], start, end))
                if r["id"] in ids]
            if picked:
                items.append((key, observation.picked_date_line(picked)))
        if items:
            versions.write_elements(conn, data_dir, "observation", path.stem, items, "migrate", mark_generated=False)
    conn.execute("INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)", (_MARK, dumps({"done": True})))
    conn.commit()
