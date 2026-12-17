"""정책 개정 API. /api/policy (블록·판·되돌리기·개정 제안)."""

import sqlite3

from fastapi import APIRouter, Body, Depends, Request
from pydantic import BaseModel

from ..services import policy as svc
from .deps import get_db

router = APIRouter(prefix="/api/policy", tags=["policy"])


class RevisionIn(BaseModel):
    doc: str
    kind: str
    request: str = ""
    rebaseline: bool = False
    parent_id: int | None = None


@router.get("")
def overview(conn: sqlite3.Connection = Depends(get_db)):
    return svc.overview(conn)


@router.get("/revisions")
def list_revisions(doc: str | None = None, kind: str | None = None, limit: int = 30,
                   conn: sqlite3.Connection = Depends(get_db)):
    return {"revisions": svc.list_revisions(conn, doc, kind, limit)}


@router.post("/revisions")
def create_revision(body: RevisionIn, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return svc.create_revision(request.app, conn, body.doc, body.kind, body.request, body.rebaseline, body.parent_id)


@router.get("/revisions/{revision_id}")
def get_revision(revision_id: int, conn: sqlite3.Connection = Depends(get_db)):
    return svc.get_revision(conn, revision_id)


@router.post("/revisions/{revision_id}/apply")
def apply(revision_id: int, conn: sqlite3.Connection = Depends(get_db)):
    return svc.apply(conn, revision_id)


@router.post("/revisions/{revision_id}/discard")
def discard(revision_id: int, conn: sqlite3.Connection = Depends(get_db)):
    return svc.discard(conn, revision_id)


@router.get("/{doc}/{kind}/versions")
def versions(doc: str, kind: str, conn: sqlite3.Connection = Depends(get_db)):
    return svc.list_versions(conn, doc, kind)


@router.post("/{doc}/{kind}/restore")
def restore(doc: str, kind: str, body: dict = Body(...), conn: sqlite3.Connection = Depends(get_db)):
    return svc.restore(conn, doc, kind, body.get("version"))
