"""SQLite 연결과 스키마 올리기.

스키마 변경 규칙: `schema.sql`은 판 1로 고정한다. 이후 변경은 `store/migrations/`에
`002_<이름>.sql`, `003_<이름>.sql`처럼 번호 파일을 더하고 `SCHEMA_VERSION`을 올린다.
`migrate`가 `PRAGMA user_version`보다 큰 번호를 순서대로 적용한다(파일 하나 = 트랜잭션 하나).
앱보다 새 DB(user_version > SCHEMA_VERSION)는 열지 않는다.
"""

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = 10

_DIR = Path(__file__).parent
_MIGRATION = re.compile(r"^(\d+)_.+\.sql$")


def now() -> str:
    """로컬 시각 ISO 초까지."""
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def loads(text, default=None):
    if text is None or text == "":
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    try:
        migrate(conn)
    except Exception:
        conn.close()
        raise
    return conn


def user_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _migration_files() -> list[tuple[int, Path]]:
    folder = _DIR / "migrations"
    if not folder.is_dir():
        return []
    found = []
    for p in folder.iterdir():
        m = _MIGRATION.match(p.name)
        if m:
            found.append((int(m.group(1)), p))
    return sorted(found)


def _apply(conn: sqlite3.Connection, sql: str, version: int) -> None:
    """스크립트와 user_version 올리기를 한 트랜잭션으로 실행한다."""
    if conn.in_transaction:
        conn.commit()
    try:
        conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {int(version)};\nCOMMIT;")
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise


def migrate(conn: sqlite3.Connection) -> None:
    current = user_version(conn)
    if current > SCHEMA_VERSION:
        raise RuntimeError(
            f"DB 판({current})이 앱이 아는 판({SCHEMA_VERSION})보다 높습니다. 앱을 새 판으로 올리세요."
        )
    if current == 0:
        _apply(conn, (_DIR / "schema.sql").read_text(encoding="utf-8"), 1)
        current = 1
    for number, path in _migration_files():
        if current < number <= SCHEMA_VERSION:
            _apply(conn, path.read_text(encoding="utf-8"), number)
            current = number
