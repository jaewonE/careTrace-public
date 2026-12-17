"""주간 일지 새 판(weekly2 v3, 2026-11-14)에 맞춰 옛 주 문서에 '놀이 및 특별활동' 칸을 한 번 채운다.

옛 판은 이 칸을 만들지 않고 내보낼 때 반 요일표(term.special, 판 6에서 없앰)로 고정 문장을 넣었다.
새 판은 날짜별 일지의 특별활동 머리표([몸놀이]·[소리놀이])에서 요일을 고른다. 옛 문서도 같은 규칙으로
날짜별 일지 글에서 머리표를 읽어 채운다(모델을 부르지 않는다). 주간 일지를 만든 주(주간 칸이 있는 주)만,
이 칸이 아직 없을 때만 쓴다. 놀잇감은 일지에서 모델이 고르는 것이라 여기서 지어 채우지 않는다(다시 만들면 생김).
"""

import logging
import re
from datetime import date
from pathlib import Path

from ..engine import journal
from ..store import docs
from ..store.db import dumps
from . import formats, versions
from .errors import Invalid

log = logging.getLogger(__name__)
_MARK = "migration.journal_week_special.v1"
_TAG = re.compile(r"^\[([^\[\]]+)\]", re.M)
_WEEK_PARTS = (formats.EXPECTATION_KEY, formats.NEXT_PLAN_KEY)


def special_from_days(doc) -> str:
    """날짜별 일지 칸 글의 문단 머리표에서 특별활동 요일을 읽어 engine의 special_text로 만든다."""
    items = []
    for e in doc.elements:
        if not re.fullmatch(r"일지: \d{4}-\d{2}-\d{2}", e.key):
            continue
        weekday = "월화수목금토일"[date.fromisoformat(e.key[4:]).weekday()]
        items += [{"weekday": weekday, "name": name} for name in _TAG.findall(e.text)]
    return journal.special_text(items)


def migrate(conn, data_dir: Path):
    if conn.execute("SELECT 1 FROM setting WHERE key = ?", (_MARK,)).fetchone():
        return
    for path in sorted((Path(data_dir) / "docs" / "journal").glob("*.md")):
        try:
            docs.check_period("journal", path.stem)
            doc = docs.read_doc(path)
        except Invalid:
            log.warning("특별활동 칸 채우기: 읽을 수 없는 주 문서 %s를 남깁니다", path.name)
            continue
        if docs.get_element(doc, formats.SPECIAL_KEY) is not None:
            continue
        if not any((docs.get_element(doc, k) or docs.Element("", "")).text.strip() for k in _WEEK_PARTS):
            continue   # 주간 일지를 아직 만들지 않은 주
        text = special_from_days(doc)
        if text:
            # 모델이 쓴 글이 아니므로 generated_hash를 남기지 않는다.
            versions.write_elements(conn, data_dir, "journal", path.stem, [(formats.SPECIAL_KEY, text)], "migrate",
                                    mark_generated=False)
    conn.execute("INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)", (_MARK, dumps({"done": True})))
    conn.commit()
