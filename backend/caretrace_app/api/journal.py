"""주간 일지(보육일지 화면) API. /api/journal/{week}"""

import sqlite3
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..services import hangul_export, start, weekly
from ..store import docs
from .deps import get_db

router = APIRouter(prefix="/api/journal", tags=["journal"])


class GenerateBody(BaseModel):
    overwrite: bool = False


class HangulBody(BaseModel):
    choices: dict[str, str] | None = None   # 다른 값마다 "document"(문서 값) | "current"(지금 값). 없으면 다를 때 409


@router.get("/{week}")
def get_week(week: str, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    docs.check_period("journal", week)
    return weekly.week_view(conn, request.app.state.data_dir, week)


@router.post("/{week}/generate")
def generate(week: str, request: Request, body: GenerateBody | None = None, conn: sqlite3.Connection = Depends(get_db)):
    body = body or GenerateBody()
    return {"job_id": start.start_weekly(request.app, conn, week, body.overwrite)}


@router.get("/{week}/export")
def export(week: str, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    docs.check_period("journal", week)
    name, html = weekly.export_html(conn, request.app.state.data_dir, week)
    # 헤더는 latin-1이라 한글 이름은 filename*(RFC 5987)로, filename은 영문 대체 이름
    disposition = f'attachment; filename="journal_{week}.html"; filename*=UTF-8\'\'{quote(name)}'
    return Response(content=html, media_type="text/html; charset=utf-8", headers={"Content-Disposition": disposition})


@router.post("/{week}/hangul")
def export_hangul(week: str, request: Request, body: HangulBody | None = None, conn: sqlite3.Connection = Depends(get_db)):
    """보육 일지 한 주를 .hwpx로 내보내 내려준다. 헤더 `X-Export-Path`(글자 인코딩)가 저장 경로. 값이 다르면 409 `mismatches`."""
    docs.check_period("journal", week)
    result = hangul_export.export_journal(conn, request.app.state.data_dir, week, (body or HangulBody()).choices,
                                          staging=hangul_export.asks_location(conn))
    data = hangul_export.read_export(result["path"])
    disposition = f'attachment; filename="journal_{week}.hwpx"; filename*=UTF-8\'\'{quote(result["name"])}'
    return Response(content=data, media_type="application/vnd.hancom.hwpx",
                    headers={"Content-Disposition": disposition, "X-Export-Ask": "1" if hangul_export.asks_location(conn) else "0",
                             "X-Export-Path": quote(result["path"]),
                             "X-Export-Reused": "1" if result["reused"] else "0"})
