"""아이 등록·수정·활성 전환·사진·결석.

아이 정보(이름·성별 등)는 텀에 묶이지 않아 언제든 고친다. 텀에 묶이는 것은 term_child 뿐이고,
끝난 텀의 term_child는 어떤 함수도 바꾸지 않는다.
"""

import sqlite3
from datetime import date
from pathlib import Path

from .errors import Conflict, Invalid, NotFound

PHOTO_EXTS = {"jpg", "jpeg", "png", "webp"}
PHOTO_MAX_BYTES = 5 * 1024 * 1024
_CONTENT_TYPES = {"image/jpeg": "jpg", "image/jpg": "jpg", "image/png": "png", "image/webp": "webp"}
SEXES = ("여", "남")
_UNSET = object()


def today() -> str:
    return date.today().isoformat()


def check_date(value, label: str = "날짜") -> str:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except (TypeError, ValueError):
        raise Invalid(f"{label} 형식이 올바르지 않습니다(예: 2026-03-02)") from None


def short_name_of(name: str) -> str:
    """성을 뗀 이름. 세 글자 이상이면 첫 글자를 뗀다. 두 글자 이하는 그대로."""
    name = (name or "").strip()
    return name[1:] if len(name) >= 3 else name


def _current_term_id(conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT id FROM term WHERE end_date IS NULL").fetchone()
    return row["id"] if row else None


# ---------- 조회 ----------

def photo_version(data_dir: Path | None, photo: str | None) -> int:
    """사진 파일 mtime(밀리초). 화면 캐시를 깨는 용도. 사진이 없으면 0."""
    if not photo or data_dir is None:
        return 0
    try:
        return (Path(data_dir) / photo).stat().st_mtime_ns // 1_000_000
    except OSError:
        return 0


def _status(term_id: int | None, row) -> str:
    """row: 현재 텀의 term_child 행(없으면 None)."""
    if term_id is None or row is None:
        return "past"
    return "inactive" if row["left_on"] else "active"


def _summary(row: sqlite3.Row, status: str, data_dir: Path | None) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "short_name": row["short_name"],
        "sex": row["sex"],
        "birth_date": row["birth_date"],
        "has_photo": bool(row["photo"]),
        "photo_version": photo_version(data_dir, row["photo"]),
        "status": status,
    }


def list_children(conn: sqlite3.Connection, scope: str = "current", data_dir: Path | None = None) -> list[dict]:
    """scope current: 현재 텀의 active+inactive(활성 먼저). all: 모든 아이(상태 포함)."""
    if scope not in ("current", "all"):
        raise Invalid("scope는 current 또는 all 이어야 합니다")
    term_id = _current_term_id(conn)
    rows = conn.execute(
        """SELECT c.*, tc.left_on AS tc_left, tc.term_id AS tc_term
           FROM child c LEFT JOIN term_child tc ON tc.child_id = c.id AND tc.term_id = ?
           ORDER BY c.name, c.id""",
        (term_id,),
    ).fetchall()
    out = []
    for r in rows:
        in_term = r["tc_term"] is not None
        status = _status(term_id, {"left_on": r["tc_left"]} if in_term else None)
        if scope == "current" and status == "past":
            continue
        out.append(_summary(r, status, data_dir))
    order = {"active": 0, "inactive": 1, "past": 2}
    out.sort(key=lambda c: order[c["status"]])  # 안정 정렬: 같은 상태는 이름순 유지
    return out


def _row(conn: sqlite3.Connection, child_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM child WHERE id = ?", (child_id,)).fetchone()
    if row is None:
        raise NotFound("아이를 찾을 수 없습니다")
    return row


def child_status(conn: sqlite3.Connection, child_id: int) -> str:
    term_id = _current_term_id(conn)
    row = None
    if term_id is not None:
        row = conn.execute(
            "SELECT left_on FROM term_child WHERE term_id = ? AND child_id = ?", (term_id, child_id)
        ).fetchone()
    return _status(term_id, row)


def get_child(conn: sqlite3.Connection, child_id: int, data_dir: Path | None = None) -> dict:
    """아이 정보 + 상태 + 지금까지 속한 텀 + 결석."""
    row = _row(conn, child_id)
    info = _summary(row, child_status(conn, child_id), data_dir)
    info["terms"] = [
        dict(r)
        for r in conn.execute(
            """SELECT t.id AS term_id, t.name, t.age_group, t.start_date, t.end_date,
                      tc.joined_on, tc.left_on
               FROM term_child tc JOIN term t ON t.id = tc.term_id
               WHERE tc.child_id = ? ORDER BY t.start_date DESC, t.id DESC""",
            (child_id,),
        )
    ]
    info["absences"] = list_absences(conn, child_id)
    return info


# ---------- 등록·수정 ----------

def _check_sex(sex):
    if sex in (None, ""):
        return None
    if sex not in SEXES:
        raise Invalid("성별은 여 또는 남이어야 합니다")
    return sex


def _check_birth(birth):
    if birth in (None, ""):
        return None
    return check_date(birth, "생년월일")


def _check_short_unique(conn: sqlite3.Connection, short_name: str, exclude_id: int | None = None) -> None:
    row = conn.execute(
        "SELECT id FROM child WHERE short_name = ? AND id IS NOT ?", (short_name, exclude_id)
    ).fetchone()
    if row:
        raise Conflict(f"같은 이름({short_name})의 아이가 있습니다")


def add_child(conn, name, short_name=None, sex=None, birth_date=None) -> dict:
    name = (name or "").strip()
    if not name:
        raise Invalid("이름을 입력하세요")
    term_id = _current_term_id(conn)
    if term_id is None:
        raise Conflict("먼저 텀을 만드세요")
    short = (short_name or "").strip() or short_name_of(name)
    sex = _check_sex(sex)
    birth = _check_birth(birth_date)
    _check_short_unique(conn, short)
    cur = conn.execute(
        "INSERT INTO child (name, short_name, sex, birth_date) VALUES (?, ?, ?, ?)", (name, short, sex, birth)
    )
    child_id = cur.lastrowid
    conn.execute(
        "INSERT INTO term_child (term_id, child_id, joined_on) VALUES (?, ?, ?)", (term_id, child_id, today())
    )
    return get_child(conn, child_id)


def update_child(conn, child_id, name=_UNSET, short_name=_UNSET, sex=_UNSET, birth_date=_UNSET) -> dict:
    row = _row(conn, child_id)
    new_name = row["name"]
    new_short = row["short_name"]
    if name is not _UNSET:
        new_name = (name or "").strip()
        if not new_name:
            raise Invalid("이름을 입력하세요")
    if short_name is not _UNSET:
        new_short = (short_name or "").strip() or short_name_of(new_name)
    new_sex = row["sex"] if sex is _UNSET else _check_sex(sex)
    new_birth = row["birth_date"] if birth_date is _UNSET else _check_birth(birth_date)
    if new_short != row["short_name"]:
        _check_short_unique(conn, new_short, child_id)
    conn.execute(
        "UPDATE child SET name = ?, short_name = ?, sex = ?, birth_date = ? WHERE id = ?",
        (new_name, new_short, new_sex, new_birth, child_id),
    )
    return get_child(conn, child_id)


def set_active(conn, child_id: int, active: bool, on: str | None = None) -> dict:
    """현재 텀 기준 활성/비활성. 지난 텀에만 있던 아이를 활성화하면 현재 텀에 새로 넣는다."""
    _row(conn, child_id)
    term_id = _current_term_id(conn)
    if term_id is None:
        raise Conflict("현재 텀이 없습니다. 먼저 텀을 만드세요")
    on = check_date(on) if on else today()
    existing = conn.execute(
        "SELECT 1 FROM term_child WHERE term_id = ? AND child_id = ?", (term_id, child_id)
    ).fetchone()
    if active:
        if existing:
            conn.execute(
                "UPDATE term_child SET left_on = NULL WHERE term_id = ? AND child_id = ?", (term_id, child_id)
            )
        else:
            conn.execute(
                "INSERT INTO term_child (term_id, child_id, joined_on) VALUES (?, ?, ?)", (term_id, child_id, on)
            )
    else:
        if not existing:
            raise Conflict("현재 텀에 속한 아이가 아닙니다")
        conn.execute(
            "UPDATE term_child SET left_on = ? WHERE term_id = ? AND child_id = ?", (on, term_id, child_id)
        )
    return get_child(conn, child_id)


def delete_child(conn, data_dir: Path, child_id: int) -> None:
    _row(conn, child_id)
    for table in ("element", "observation", "interpretation", "generation"):
        if conn.execute(f"SELECT 1 FROM {table} WHERE child_id = ? LIMIT 1", (child_id,)).fetchone():
            raise Conflict("기록이 있어 지울 수 없습니다. 비활성화하세요")
    _remove_photo_files(Path(data_dir), child_id)
    conn.execute("DELETE FROM child WHERE id = ?", (child_id,))  # term_child · absence · child_card는 CASCADE


# ---------- 사진 ----------

def _remove_photo_files(data_dir: Path, child_id: int, keep: str | None = None) -> None:
    folder = data_dir / "photos"
    if not folder.is_dir():
        return
    for p in folder.glob(f"{child_id}.*"):
        if p.name != keep:
            p.unlink(missing_ok=True)


def _photo_ext(filename: str | None, content_type: str | None) -> str:
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext not in PHOTO_EXTS:
        ext = _CONTENT_TYPES.get((content_type or "").split(";")[0].strip().lower(), "")
    if ext not in PHOTO_EXTS:
        raise Invalid("사진은 jpg, png, webp 파일만 올릴 수 있습니다")
    return "jpg" if ext == "jpeg" else ext


def set_photo(conn, data_dir: Path, child_id: int, data: bytes, filename: str | None = None,
              content_type: str | None = None) -> dict:
    _row(conn, child_id)
    ext = _photo_ext(filename, content_type)
    if not data:
        raise Invalid("빈 파일입니다")
    if len(data) > PHOTO_MAX_BYTES:
        raise Invalid("사진은 5MB까지 올릴 수 있습니다")
    data_dir = Path(data_dir)
    (data_dir / "photos").mkdir(exist_ok=True)
    name = f"{child_id}.{ext}"
    (data_dir / "photos" / name).write_bytes(data)
    _remove_photo_files(data_dir, child_id, keep=name)
    conn.execute("UPDATE child SET photo = ? WHERE id = ?", (f"photos/{name}", child_id))
    return get_child(conn, child_id, data_dir)


def delete_photo(conn, data_dir: Path, child_id: int) -> dict:
    _row(conn, child_id)
    _remove_photo_files(Path(data_dir), child_id)
    conn.execute("UPDATE child SET photo = NULL WHERE id = ?", (child_id,))
    return get_child(conn, child_id, data_dir)


def photo_path(conn, data_dir: Path, child_id: int) -> Path:
    row = _row(conn, child_id)
    if not row["photo"]:
        raise NotFound("사진이 없습니다")
    path = (Path(data_dir) / row["photo"]).resolve()
    if not path.is_file():
        raise NotFound("사진이 없습니다")
    return path


# ---------- 결석 ----------

ABSENCE_KINDS = ("absent", "home")


def add_absence(conn, child_id: int, day: str, reason: str = "", kind: str = "absent") -> list[dict]:
    _row(conn, child_id)
    day = check_date(day)
    kind = (kind or "absent").strip()
    if kind not in ABSENCE_KINDS:
        raise Invalid("종류는 absent(결석) 또는 home(가정보육)이어야 합니다")
    conn.execute(
        """INSERT INTO absence (child_id, date, reason, kind) VALUES (?, ?, ?, ?)
           ON CONFLICT (child_id, date) DO UPDATE SET reason = excluded.reason, kind = excluded.kind""",
        (child_id, day, (reason or "").strip(), kind),
    )
    return list_absences(conn, child_id)


def remove_absence(conn, child_id: int, day: str) -> list[dict]:
    _row(conn, child_id)
    cur = conn.execute("DELETE FROM absence WHERE child_id = ? AND date = ?", (child_id, day))
    if cur.rowcount == 0:
        raise NotFound("그 날짜의 결석 기록이 없습니다")
    return list_absences(conn, child_id)


def list_absences(conn, child_id: int) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT date, reason, kind FROM absence WHERE child_id = ? ORDER BY date DESC", (child_id,)
        )
    ]


def absences_on(conn, day: str) -> list[dict]:
    """그날 결석·가정보육 기록 전체(아이 번호 포함)."""
    day = check_date(day)
    return [
        dict(r)
        for r in conn.execute(
            "SELECT child_id, date, reason, kind FROM absence WHERE date = ? ORDER BY child_id", (day,)
        )
    ]
