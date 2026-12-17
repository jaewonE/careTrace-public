from collections.abc import Iterator
import sqlite3

from fastapi import Request

from ..store.db import connect


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    """요청마다 연결을 열고, 예외가 없으면 commit, 있으면 rollback 하고 닫는다."""
    request.app.state.holiday_sync.ensure(wait=True)
    conn = connect(request.app.state.db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
