"""하루(알림장 화면) API. /api/notice/{date}"""

import sqlite3
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..services import daily, hangul_export, start
from .deps import get_db

router = APIRouter(prefix="/api/notice", tags=["notice"])


class HolidayBody(BaseModel):
    name: str = ""


class GenerateBody(BaseModel):
    steps: list[str] | None = None
    overwrite: bool = False
    element: str | None = None   # 예: "알림장: 하나" — 그 알림장 하나만 다시 만든다


class HangulBody(BaseModel):
    choices: dict[str, str] | None = None   # 다른 값마다 "document"(문서 값) | "current"(지금 값). 없으면 다를 때 409


@router.put("/{date}/holiday")
def put_holiday(date: str, body: HolidayBody, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return daily.set_holiday(conn, request.app.state.data_dir, daily.parse_day(date), body.name)


@router.post("/{date}/generate")
def generate(date: str, body: GenerateBody, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return {"job_id": start.start_daily(request.app, conn, date, body.steps, body.overwrite, body.element)}


@router.post("/{date}/hangul")
def export_hangul(date: str, request: Request, body: HangulBody | None = None, conn: sqlite3.Connection = Depends(get_db)):
    """알림장 한 날짜를 .hwpx 한 파일로 내보내 내려준다. 헤더 `X-Export-Path`(글자 인코딩)가 저장 경로. 값이 다르면 409 `mismatches`."""
    day = daily.parse_day(date).isoformat()
    result = hangul_export.export_notice(conn, request.app.state.data_dir, day, (body or HangulBody()).choices,
                                         staging=hangul_export.asks_location(conn))
    data = hangul_export.read_export(result["path"])
    disposition = f'attachment; filename="notice_{day}.hwpx"; filename*=UTF-8\'\'{quote(result["name"])}'
    return Response(content=data, media_type="application/vnd.hancom.hwpx",
                    headers={"Content-Disposition": disposition, "X-Export-Ask": "1" if hangul_export.asks_location(conn) else "0",
                             "X-Export-Path": quote(result["path"]),
                             "X-Export-Reused": "1" if result["reused"] else "0"})
