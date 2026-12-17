"""관찰 일지 이미지 첨부. 아이·달마다 살아 있는 것 최대 2장. 생성 입력(프롬프트)에는 쓰지 않는다.

파일은 자료 폴더의 `observation_images/<YYYY-MM>/<uuid>.<확장자>`에 두고, 지우면 행의 deleted_at만 기록한다.
"""

import sqlite3
import uuid
from pathlib import Path

from ..store import docs
from ..store.db import now
from . import children
from .errors import Invalid, NotFound

MAX_IMAGES = 2
MAX_BYTES = 20 * 1024 * 1024
EXTS = {"jpg", "jpeg", "png", "webp", "gif"}
_CONTENT_TYPES = {"image/jpeg": "jpg", "image/jpg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
_MIME = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}


def _ext(filename: str | None, content_type: str | None) -> str:
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext not in EXTS:
        ext = _CONTENT_TYPES.get((content_type or "").split(";")[0].strip().lower(), "")
    if ext not in EXTS:
        raise Invalid("이미지는 jpg, png, webp, gif 파일만 올릴 수 있습니다")
    return "jpg" if ext == "jpeg" else ext


def _view(row) -> dict:
    return {"id": row["id"], "url": f"/api/observation/images/{row['id']}/file", "original_name": row["original_name"],
            "mime": row["mime"], "size": row["size"], "position": row["position"], "created_at": row["created_at"]}


def _check(conn, month: str, child_id: int) -> None:
    docs.check_period("observation", month)
    children.get_child(conn, child_id)


def list_images(conn: sqlite3.Connection, month: str, child_id: int) -> list[dict]:
    """살아 있는 이미지, 왼쪽부터(position 순)."""
    _check(conn, month, child_id)
    return [_view(r) for r in conn.execute(
        "SELECT * FROM observation_image WHERE child_id = ? AND month = ? AND deleted_at IS NULL ORDER BY position, id",
        (child_id, month))]


def add_images(conn: sqlite3.Connection, data_dir: Path, month: str, child_id: int,
               files: list[tuple[str | None, str | None, bytes]]) -> list[dict]:
    """files: (파일 이름, content-type, 내용). 모두 검사한 뒤 저장한다. 남은 칸보다 많으면 Invalid."""
    _check(conn, month, child_id)
    if not files:
        raise Invalid("올릴 파일이 없습니다")
    row = conn.execute("SELECT COUNT(*) AS n, COALESCE(MAX(position), -1) AS top FROM observation_image "
                       "WHERE child_id = ? AND month = ? AND deleted_at IS NULL", (child_id, month)).fetchone()
    left = MAX_IMAGES - row["n"]
    if len(files) > left:
        raise Invalid(f"이미지는 한 달에 {MAX_IMAGES}장까지 올릴 수 있습니다" + (f"(남은 칸 {left})" if left > 0 else ""))
    checked = []
    for filename, content_type, data in files:
        ext = _ext(filename, content_type)
        if not data:
            raise Invalid("빈 파일입니다")
        if len(data) > MAX_BYTES:
            raise Invalid(f"이미지는 {MAX_BYTES // (1024 * 1024)}MB까지 올릴 수 있습니다")
        checked.append((filename, ext, data))
    folder = Path(data_dir) / "observation_images" / month
    folder.mkdir(parents=True, exist_ok=True)
    pos = row["top"] + 1
    out = []
    for filename, ext, data in checked:
        name = f"{uuid.uuid4().hex}.{ext}"
        (folder / name).write_bytes(data)
        cur = conn.execute(
            "INSERT INTO observation_image (child_id, month, path, original_name, mime, size, position, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (child_id, month, f"observation_images/{month}/{name}", Path(filename or "").name[:200], _MIME[ext],
             len(data), pos, now()))
        out.append(_view(conn.execute("SELECT * FROM observation_image WHERE id = ?", (cur.lastrowid,)).fetchone()))
        pos += 1
    return out


def _live(conn, image_id: int):
    row = conn.execute("SELECT * FROM observation_image WHERE id = ? AND deleted_at IS NULL", (image_id,)).fetchone()
    if not row:
        raise NotFound("이미지가 없습니다")
    return row


def delete_image(conn: sqlite3.Connection, image_id: int) -> dict:
    """soft delete: deleted_at만 기록하고 파일은 남긴다."""
    row = _live(conn, image_id)
    conn.execute("UPDATE observation_image SET deleted_at = ? WHERE id = ?", (now(), image_id))
    return {"id": row["id"]}


def image_file(conn: sqlite3.Connection, data_dir: Path, image_id: int) -> tuple[Path, str]:
    row = _live(conn, image_id)
    root = Path(data_dir).resolve()
    path = (root / row["path"]).resolve()
    if root not in path.parents or not path.is_file():
        raise NotFound("이미지 파일이 없습니다")
    return path, row["mime"] or "application/octet-stream"
