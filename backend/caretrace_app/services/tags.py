"""태그 통합. 보육 일지 날짜별 일지(`일지: YYYY-MM-DD`)의 줄 머리 `[태그]`와 설정 `tag_colors`를 함께 바꾼다."""

from pathlib import Path

from ..store import docs
from . import settings as settings_svc
from . import versions
from .errors import Invalid


def _check_name(name, label: str) -> str:
    if not isinstance(name, str):
        raise Invalid(f"{label} 태그 이름이 올바르지 않습니다")
    name = name.strip()
    if not name or len(name) > 30 or any(c in name for c in "[]\n\r"):
        raise Invalid(f"{label} 태그 이름이 올바르지 않습니다: {name or '(빈 이름)'}")
    return name


def _replace(text: str, old: str, new: str) -> tuple[str, int]:
    """줄 머리가 정확히 `[old]`인 줄만 `[new]`로 바꾼다. (새 글, 바뀐 줄 수)."""
    head, n, out = f"[{old}]", 0, []
    for line in text.split("\n"):
        if line.startswith(head):
            line = f"[{new}]" + line[len(head):]
            n += 1
        out.append(line)
    return "\n".join(out), n


def _day_elements(conn, name: str):
    """(주, 요소 key, 글, 줄 수) — 그 태그가 줄 머리에 있는 날짜별 일지."""
    head = f"[{name}]"
    rows = conn.execute(
        "SELECT d.period, e.key, e.text FROM element e JOIN document d ON d.id = e.document_id "
        "WHERE d.type = 'journal' AND e.kind = 'journal_day' ORDER BY d.period, e.key").fetchall()
    for r in rows:
        n = sum(1 for line in r["text"].split("\n") if line.startswith(head))
        if n:
            yield r["period"], r["key"], r["text"], n


def usage(conn, name: str) -> dict:
    name = _check_name(name, "")
    days = [{"week": week, "key": key, "date": key.removeprefix("일지: "), "lines": n}
            for week, key, _text, n in _day_elements(conn, name)]
    return {"name": name, "days": len(days), "lines": sum(d["lines"] for d in days),
            "documents": sorted({d["week"] for d in days}), "items": days}


def merge(conn, data_dir: Path, source, target) -> dict:
    source, target = _check_name(source, "합칠"), _check_name(target, "합쳐질")
    if source == target:
        raise Invalid("같은 태그끼리는 통합할 수 없습니다")
    cur = settings_svc.get_settings(conn)
    colors = dict(cur["tag_colors"])
    by_week: dict[str, list[tuple[str, str]]] = {}
    changed = 0
    for week, key, text, _n in _day_elements(conn, source):
        new_text, n = _replace(text, source, target)
        by_week.setdefault(week, []).append((key, new_text))
        changed += n
    for week, items in by_week.items():
        versions.write_elements(conn, data_dir, "journal", week, items, "edit")
    colors.setdefault(target, colors.get(source, "#000000"))
    colors.pop(source, None)
    new_settings = settings_svc.update_settings(conn, {"tag_colors": colors})
    return {"changed": changed, "documents": sorted(by_week), "settings": new_settings}
