"""아이 API. /api/children"""

import sqlite3

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..services import attendance
from ..services import children as svc
from ..services import profile as profile_svc
from .deps import get_db

router = APIRouter(prefix="/api/children", tags=["children"])


class ChildCreate(BaseModel):
    name: str
    short_name: str | None = None
    sex: str | None = None
    birth_date: str | None = None


class ChildPatch(BaseModel):
    name: str | None = None
    short_name: str | None = None
    sex: str | None = None
    birth_date: str | None = None


class ActiveBody(BaseModel):
    active: bool


class AbsenceBody(BaseModel):
    date: str
    reason: str = ""
    kind: str = "absent"   # absent(결석) | home(가정보육)


@router.get("")
def list_children(request: Request, scope: str = "current", conn: sqlite3.Connection = Depends(get_db)):
    return svc.list_children(conn, scope, request.app.state.data_dir)


@router.get("/absences")
def absences_on(date: str, conn: sqlite3.Connection = Depends(get_db)):
    """그날 결석·가정보육 기록(아이 전원). /api/children/absences?date=YYYY-MM-DD"""
    return svc.absences_on(conn, date)


@router.get("/short-name")
def short_name(name: str = ""):
    return {"short_name": svc.short_name_of(name)}


@router.post("")
def add_child(body: ChildCreate, conn: sqlite3.Connection = Depends(get_db)):
    return svc.add_child(conn, body.name, body.short_name, body.sex, body.birth_date)


@router.get("/{child_id}")
def get_child(child_id: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return svc.get_child(conn, child_id, request.app.state.data_dir)


@router.patch("/{child_id}")
def update_child(child_id: int, body: ChildPatch, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    # 보낸 칸만 고친다(sex·birth_date는 null을 보내 비울 수 있다)
    result = svc.update_child(conn, child_id, **body.model_dump(exclude_unset=True))
    result["photo_version"] = svc.photo_version(request.app.state.data_dir, _photo(conn, child_id))
    return result


def _photo(conn: sqlite3.Connection, child_id: int):
    row = conn.execute("SELECT photo FROM child WHERE id = ?", (child_id,)).fetchone()
    return row["photo"] if row else None


@router.delete("/{child_id}")
def delete_child(child_id: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    svc.delete_child(conn, request.app.state.data_dir, child_id)
    return {"ok": True}


@router.post("/{child_id}/active")
def set_active(child_id: int, body: ActiveBody, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    result = svc.set_active(conn, child_id, body.active)
    result["photo_version"] = svc.photo_version(request.app.state.data_dir, _photo(conn, child_id))
    return result


@router.put("/{child_id}/photo")
async def put_photo(child_id: int, request: Request, file: UploadFile = File(...),
                    conn: sqlite3.Connection = Depends(get_db)):
    data = await file.read(svc.PHOTO_MAX_BYTES + 1)
    return svc.set_photo(conn, request.app.state.data_dir, child_id, data, file.filename, file.content_type)


@router.delete("/{child_id}/photo")
def delete_photo(child_id: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return svc.delete_photo(conn, request.app.state.data_dir, child_id)


@router.get("/{child_id}/photo")
def get_photo(child_id: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    path = svc.photo_path(conn, request.app.state.data_dir, child_id)
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/{child_id}/absences")
def list_absences(child_id: int, conn: sqlite3.Connection = Depends(get_db)):
    svc.get_child(conn, child_id)
    return svc.list_absences(conn, child_id)


@router.post("/{child_id}/absences")
def add_absence(child_id: int, body: AbsenceBody, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return attendance.add_absence(conn, request.app.state.data_dir, child_id, body.date, body.reason, body.kind)


@router.delete("/{child_id}/absences/{day}")
def remove_absence(child_id: int, day: str, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return attendance.remove_absence(conn, request.app.state.data_dir, child_id, day)


@router.get("/{child_id}/profile")
def get_profile(child_id: int, conn: sqlite3.Connection = Depends(get_db)):
    return profile_svc.profile(conn, child_id)


@router.get("/{child_id}/documents")
def get_related_documents(child_id: int, conn: sqlite3.Connection = Depends(get_db)):
    return profile_svc.related_documents(conn, child_id)
