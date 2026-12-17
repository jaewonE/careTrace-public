import sqlite3
from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from ..services import versions
from ..services.errors import Invalid, NotFound
from ..store import docs
from .deps import get_db

router = APIRouter(prefix="/api/docs", tags=["docs"])


class ElementBody(BaseModel):
    text: str
    base_hash: str | None = None


def _range_date(value: str | None, name: str) -> date | None:
    if value is None:
        return None
    try:
        day = date.fromisoformat(value)
        if day.isoformat() != value:
            raise ValueError
        return day
    except ValueError:
        error = Invalid(f"{name}은 YYYY-MM-DD 형식의 올바른 날짜여야 합니다")
        error.status = 400  # 날짜 범위 오류만 400으로 돌려준다.
        raise error from None


@router.get("")
def list_or_search(request: Request, type: str | None = None, q: str | None = None, child: int | None = None,
                   kind: str | None = None, from_: str | None = Query(None, alias="from"),
                   to: str | None = None, conn: sqlite3.Connection = Depends(get_db)):
    start, end = _range_date(from_, "from"), _range_date(to, "to")
    if start is not None and end is not None and start > end:
        error = Invalid("from은 to보다 늦을 수 없습니다")
        error.status = 400
        raise error
    docs.reindex_changed(conn, request.app.state.data_dir)
    if q:
        kinds = [k.strip() for k in (kind or "").split(",") if k.strip()]
        return {"results": docs.search(conn, q, type=type, child_id=child, kinds=kinds or None,
                                       from_date=start, to_date=end)}
    items = docs.list_documents(conn, type=type, child_id=child, data_dir=request.app.state.data_dir,
                                from_date=start, to_date=end)
    # 화면 목록·달력: 요소가 없거나 `반 운영 특이사항`(결석 기록이 자동으로 쓰는 칸)뿐이고 쉬는 날도 아닌 알림장은
    # 작성된 날이 아니다(쉬는 날 지정 뒤 해제하고 남은 빈 문서, 결석만 기록한 날). 메모만 있는 날은 전과 같이 보인다.
    # 문서 행·파일은 지우지 않는다.
    kept = [d for d in items if not (d["type"] == "notice" and d["element_count"] == d["notes_count"] and not d["holiday"])]
    for d in kept:
        d.pop("notes_count", None)   # 거르는 데만 쓰고 응답 모양은 그대로 둔다
    return {"documents": kept}


@router.get("/children-index")
def children_index(request: Request, type: str = "notice", conn: sqlite3.Connection = Depends(get_db)):
    docs.reindex_changed(conn, request.app.state.data_dir)
    return docs.children_index(conn, type)


@router.get("/{type}/{period}")
def get_document(type: str, period: str, request: Request, missing: str = "", conn: sqlite3.Connection = Depends(get_db)):
    """문서가 없으면 404. `?missing=null`이면 200 + null(화면이 콘솔 오류 없이 "없음"으로 받게)."""
    try:
        return docs.get_document(conn, request.app.state.data_dir, type, period)
    except NotFound:
        if missing == "null":
            return None
        raise


@router.put("/{type}/{period}/elements/{key}")
def put_element(type: str, period: str, key: str, body: ElementBody, request: Request,
                conn: sqlite3.Connection = Depends(get_db)):
    return versions.save_element(conn, request.app.state.data_dir, type, period, key, body.text, body.base_hash)


@router.get("/{type}/{period}/versions")
def list_versions(type: str, period: str, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    docs.refresh_one(conn, request.app.state.data_dir, type, period)
    return {"versions": versions.list_versions(conn, type, period)}


@router.get("/{type}/{period}/versions/{n}")
def get_version(type: str, period: str, n: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return versions.get_version(conn, request.app.state.data_dir, type, period, n)


@router.post("/{type}/{period}/versions/{n}/restore")
def restore_version(type: str, period: str, n: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    version = versions.restore(conn, request.app.state.data_dir, type, period, n)
    return {"version": version}
