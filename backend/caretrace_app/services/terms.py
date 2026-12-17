"""텀 만들기·끝내기·수정.

현재 텀(end_date NULL)은 하나뿐이다. 끝난 텀은 읽기만 되고, 끝난 텀의 term_child는 고치지 않는다.
"""

import sqlite3
from datetime import timedelta
from datetime import date as _date
from pathlib import Path

from ..store.db import dumps, loads
from .children import check_date, photo_version
from .errors import Conflict, Invalid, NotFound, ReadOnly

AGE_GROUPS = ("0~1세", "2세")
ACTIVITY_KINDS = ("special", "regular")


def clean_activities(activities) -> list[dict]:
    """정기 활동 목록 검사. 항목마다 name 필수, desc 선택, kind는 special|regular. 글자 앞뒤 공백은 뗀다."""
    if not isinstance(activities, list):
        raise Invalid("정기 활동 형식이 올바르지 않습니다")
    out = []
    for a in activities:
        if not isinstance(a, dict):
            raise Invalid("정기 활동 형식이 올바르지 않습니다")
        name = str(a.get("name") or "").strip()
        if not name:
            raise Invalid("정기 활동의 이름을 입력하세요")
        if a.get("kind") not in ACTIVITY_KINDS:
            raise Invalid("정기 활동의 종류는 special 또는 regular여야 합니다")
        out.append({"name": name, "desc": str(a.get("desc") or "").strip(), "kind": a["kind"]})
    return out


def _term_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    count = conn.execute("SELECT COUNT(*) FROM term_child WHERE term_id = ?", (row["id"],)).fetchone()[0]
    active = conn.execute(
        "SELECT COUNT(*) FROM term_child WHERE term_id = ? AND left_on IS NULL", (row["id"],)
    ).fetchone()[0]
    return {
        "id": row["id"],
        "name": row["name"],
        "age_group": row["age_group"],
        "start_date": row["start_date"],
        "end_date": row["end_date"],
        "activities": loads(row["activities"], []) or [],
        "is_current": row["end_date"] is None,
        "child_count": count,
        "active_count": active,
    }


def current_term(conn: sqlite3.Connection) -> dict | None:
    row = conn.execute("SELECT * FROM term WHERE end_date IS NULL").fetchone()
    return _term_dict(conn, row) if row else None


def list_terms(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM term ORDER BY start_date DESC, id DESC").fetchall()
    return [_term_dict(conn, r) for r in rows]


def get_term(conn: sqlite3.Connection, term_id: int, data_dir: Path | None = None) -> dict:
    row = conn.execute("SELECT * FROM term WHERE id = ?", (term_id,)).fetchone()
    if row is None:
        raise NotFound("텀을 찾을 수 없습니다")
    term = _term_dict(conn, row)
    term["children"] = [
        {
            "id": r["id"],
            "name": r["name"],
            "short_name": r["short_name"],
            "has_photo": bool(r["photo"]),
            "photo_version": photo_version(data_dir, r["photo"]),
            "joined_on": r["joined_on"],
            "left_on": r["left_on"],
        }
        for r in conn.execute(
            """SELECT c.id, c.name, c.short_name, c.photo, tc.joined_on, tc.left_on
               FROM term_child tc JOIN child c ON c.id = tc.child_id
               WHERE tc.term_id = ? ORDER BY c.name, c.id""",
            (term_id,),
        )
    ]
    return term


def create_term(conn: sqlite3.Connection, name: str, age_group: str, start_date: str,
                child_ids: list[int] | None = None) -> dict:
    name = (name or "").strip()
    if not name:
        raise Invalid("텀 이름을 입력하세요")
    if age_group not in AGE_GROUPS:
        raise Invalid("연령은 0~1세 또는 2세여야 합니다")
    start = check_date(start_date, "시작일")
    child_ids = list(dict.fromkeys(child_ids or []))
    for cid in child_ids:
        if conn.execute("SELECT 1 FROM child WHERE id = ?", (cid,)).fetchone() is None:
            raise NotFound(f"아이를 찾을 수 없습니다(번호 {cid})")

    activities = "[]"
    prev = conn.execute("SELECT * FROM term WHERE end_date IS NULL").fetchone()
    if prev is not None:
        end = (_date.fromisoformat(start) - timedelta(days=1)).isoformat()
        if end < prev["start_date"]:
            raise Invalid(f"새 텀 시작일은 지금 텀 시작일({prev['start_date']}) 다음 날 이후여야 합니다")
        conn.execute("UPDATE term SET end_date = ? WHERE id = ?", (end, prev["id"]))
        activities = prev["activities"]

    cur = conn.execute(
        "INSERT INTO term (name, age_group, start_date, activities) VALUES (?, ?, ?, ?)",
        (name, age_group, start, activities),
    )
    term_id = cur.lastrowid
    for cid in child_ids:
        conn.execute(
            "INSERT INTO term_child (term_id, child_id, joined_on) VALUES (?, ?, ?)", (term_id, cid, start)
        )
    return get_term(conn, term_id)


def _current_row(conn: sqlite3.Connection, term_id: int, action: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM term WHERE id = ?", (term_id,)).fetchone()
    if row is None:
        raise NotFound("텀을 찾을 수 없습니다")
    if row["end_date"] is not None:
        raise ReadOnly(f"끝난 텀은 {action} 수 없습니다")
    return row


def end_term(conn: sqlite3.Connection, term_id: int, end_date: str) -> dict:
    row = _current_row(conn, term_id, "다시 끝낼")
    end = check_date(end_date, "끝나는 날")
    if end < row["start_date"]:
        raise Invalid(f"끝나는 날은 시작일({row['start_date']}) 이후여야 합니다")
    conn.execute("UPDATE term SET end_date = ? WHERE id = ?", (end, term_id))
    return get_term(conn, term_id)


def update_term(conn: sqlite3.Connection, term_id: int, name: str | None = None,
                activities: list | None = None) -> dict:
    """이름과 정기 활동 목록(activities)만 고친다. 연령은 바꿀 수 없다."""
    row = _current_row(conn, term_id, "고칠")
    if name is not None:
        name = name.strip()
        if not name:
            raise Invalid("텀 이름을 입력하세요")
        conn.execute("UPDATE term SET name = ? WHERE id = ?", (name, term_id))
    if activities is not None:
        conn.execute("UPDATE term SET activities = ? WHERE id = ?", (dumps(clean_activities(activities)), term_id))
    return get_term(conn, row["id"])
