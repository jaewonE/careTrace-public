"""설정과 모델 사용량. /api/settings, /api/llm/usage"""

import sqlite3

from fastapi import APIRouter, Body, Depends

from ..services import llm_status
from ..services import settings as svc
from .deps import get_db

router = APIRouter(tags=["settings"])


@router.get("/api/settings")
def get_settings(conn: sqlite3.Connection = Depends(get_db)):
    return svc.get_settings(conn)


@router.put("/api/settings")
def put_settings(body: dict = Body(...), conn: sqlite3.Connection = Depends(get_db)):
    return svc.update_settings(conn, body)


@router.get("/api/llm/usage")
def llm_usage():
    return {"buckets": []}


@router.get("/api/llm/status")
def llm_status_():
    return llm_status.status()


@router.get("/api/llm/models")
def llm_models():
    return llm_status.MODELS
