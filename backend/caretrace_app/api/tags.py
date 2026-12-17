"""태그 통합. /api/tags"""

import sqlite3

from fastapi import APIRouter, Body, Depends, Query, Request

from ..services import tags as svc
from .deps import get_db

router = APIRouter(prefix="/api/tags", tags=["tags"])


@router.get("/usage")
def usage(name: str = Query(), conn: sqlite3.Connection = Depends(get_db)):
    return svc.usage(conn, name)


@router.post("/merge")
def merge(request: Request, body: dict = Body(...), conn: sqlite3.Connection = Depends(get_db)):
    return svc.merge(conn, request.app.state.data_dir, body.get("from"), body.get("to"))
