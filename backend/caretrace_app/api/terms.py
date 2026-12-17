"""텀 API. /api/terms"""

import sqlite3

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ..services import terms as svc
from .deps import get_db

router = APIRouter(prefix="/api/terms", tags=["terms"])


class TermCreate(BaseModel):
    name: str
    age_group: str
    start_date: str
    child_ids: list[int] = []


class TermPatch(BaseModel):
    name: str | None = None
    activities: list[dict] | None = None


class TermEnd(BaseModel):
    end_date: str


@router.get("")
def list_terms(conn: sqlite3.Connection = Depends(get_db)):
    return svc.list_terms(conn)


@router.get("/current")
def current(conn: sqlite3.Connection = Depends(get_db)):
    term = svc.current_term(conn)
    return None if term is None else svc.get_term(conn, term["id"])


@router.get("/{term_id}")
def get_term(term_id: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return svc.get_term(conn, term_id, request.app.state.data_dir)


@router.post("")
def create_term(body: TermCreate, conn: sqlite3.Connection = Depends(get_db)):
    return svc.create_term(conn, body.name, body.age_group, body.start_date, body.child_ids)


@router.patch("/{term_id}")
def update_term(term_id: int, body: TermPatch, conn: sqlite3.Connection = Depends(get_db)):
    return svc.update_term(conn, term_id, name=body.name, activities=body.activities)


@router.post("/{term_id}/end")
def end_term(term_id: int, body: TermEnd, conn: sqlite3.Connection = Depends(get_db)):
    return svc.end_term(conn, term_id, body.end_date)
