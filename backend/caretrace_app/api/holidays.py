"""교사의 선택을 반영한 쉬는 날 API."""

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..services import holidays
from .deps import get_db
from .docs import _range_date

router = APIRouter(prefix="/api/holidays", tags=["holidays"])


@router.get("")
def list_days(request: Request, from_: str = Query(alias="from"), to: str = Query(),
              conn: sqlite3.Connection = Depends(get_db)):
    first, last = _range_date(from_, "from"), _range_date(to, "to")
    if first > last or (last - first).days >= 366:
        raise HTTPException(400, "날짜 범위는 시작일부터 최대 366일이어야 합니다")
    return holidays.list_holidays(conn, request.app.state.data_dir, first, last)


@router.get("/status")
def status(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    year = holidays.korea_today().year
    count = conn.execute("SELECT COUNT(*) FROM holiday WHERE date >= ? AND date <= ?",
                         (f"{year:04d}-01-01", f"{year:04d}-12-31")).fetchone()[0]
    return {"year": year, "count": count}


@router.post("/refresh")
def refresh(request: Request):
    return request.app.state.holiday_sync.ensure(force=True)
