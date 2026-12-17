"""결석·가정보육 기록을 넣고 지우는 공통 길(API·채팅 도구가 모두 여기를 지난다).

기록이 바뀌면 그날 알림장 문서의 `반 운영 특이사항` 요소(보육 일지 날짜별 칸이 읽고 쓰는 그 요소)를 맞춘다.
요소 글에서 `결석:`·`가정보육:`으로 시작하는 줄만 지금 기록으로 다시 만들어 맨 앞에 두고,
교사가 직접 쓴 다른 줄은 그대로 아래에 둔다.
"""

from datetime import date
from pathlib import Path

from ..store import docs
from . import children as ch
from . import daily, versions

NOTES_KEY = "반 운영 특이사항"
KIND_LABEL = {"absent": "결석", "home": "가정보육"}   # 줄 순서: 결석이 먼저
_PREFIXES = tuple(f"{w}:" for w in KIND_LABEL.values())


def absence_lines(conn, day: str, full: bool = False) -> list[str]:
    """결석·가정보육 줄. 저장·프롬프트는 부르는 이름, 화면·내보내기는 full=True로 전체 이름을 쓴다."""
    rows = conn.execute(
        "SELECT c.name, c.short_name, a.reason, a.kind FROM absence a JOIN child c ON c.id = a.child_id "
        "WHERE a.date = ? ORDER BY c.id", (day,)).fetchall()
    field = "name" if full else "short_name"
    lines = []
    for kind, word in KIND_LABEL.items():
        names = [f"{r[field]}({r['reason']})" if (r["reason"] or "").strip() else r[field]
                 for r in rows if r["kind"] == kind]
        if names:
            lines.append(f"{word}: {', '.join(names)}")
    return lines


def merge_notes(old_text: str, lines: list[str]) -> str:
    """기록 줄은 지우고 새 줄을 맨 앞에, 교사가 쓴 줄은 그대로 아래에. 앞뒤 빈 줄은 정리한다."""
    mine = [ln for ln in (old_text or "").splitlines() if not ln.lstrip().startswith(_PREFIXES)]
    return "\n".join(lines + mine).strip("\n") if (lines or any(m.strip() for m in mine)) else ""


def sync_day_note(conn, data_dir: Path, day: str) -> None:
    """그날 알림장의 `반 운영 특이사항` 요소를 지금 기록에 맞춘다. 문서가 없고 쓸 줄도 없으면 아무것도 하지 않는다."""
    doc = daily.read_day(conn, data_dir, date.fromisoformat(day))
    el = next((e for e in (doc or {}).get("elements", []) if e["key"] == NOTES_KEY), None)
    old = el["text"] if el else ""
    new = merge_notes(old, absence_lines(conn, day))
    if new == old or (el is None and not new):
        return
    versions.save_element(conn, data_dir, "notice", day, NOTES_KEY, new, el["hash"] if el else None)


def add_absence(conn, data_dir: Path, child_id: int, day: str, reason: str = "", kind: str = "absent") -> list[dict]:
    out = ch.add_absence(conn, child_id, day, reason, kind)
    sync_day_note(conn, data_dir, ch.check_date(day))
    return out


def remove_absence(conn, data_dir: Path, child_id: int, day: str) -> list[dict]:
    out = ch.remove_absence(conn, child_id, day)
    sync_day_note(conn, data_dir, ch.check_date(day))
    return out
