import shutil

from fastapi import APIRouter, Request

from .. import __version__
from ..store.db import connect, user_version

router = APIRouter()


@router.get("/api/health")
def health(request: Request) -> dict:
    conn = connect(request.app.state.db_path)
    try:
        schema_version = user_version(conn)
    finally:
        conn.close()
    return {
        "ok": True,
        "version": __version__,
        "data_dir": str(request.app.state.data_dir),
        "schema_version": schema_version,
        "cli": {name: shutil.which(name) is not None for name in ("agy", "codex", "claude")},
    }
