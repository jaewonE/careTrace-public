"""관찰 장면 API. /api/observations (이름 확인 목록)"""

import sqlite3

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ..services import unresolved
from .deps import get_db

router = APIRouter(prefix="/api/observations", tags=["observations"])


class ResolveBody(BaseModel):
    child_id: int | None = None
    subject: str


@router.get("/unresolved")
def list_unresolved(request: Request, date: str | None = None, term: int | None = None,
                    conn: sqlite3.Connection = Depends(get_db)):
    """아이 관리 요약: 이름 정정 박스가 실제로 뜨는 날의 장면만(쉬는 날·박스에 없는 이름은 제외)"""
    return unresolved.list_unresolved(conn, date, term, request.app.state.data_dir)


@router.get("/unresolved/names")
def unresolved_names(date: str, conn: sqlite3.Connection = Depends(get_db)):
    """이름 정정 박스: 그날 들린 이름 묶음과 추정 아이"""
    return unresolved.name_groups(conn, date)


@router.post("/{observation_id}/resolve")
def resolve(observation_id: int, body: ResolveBody, conn: sqlite3.Connection = Depends(get_db)):
    return unresolved.resolve(conn, observation_id, body.child_id, body.subject)
