"""월 관찰일지 API. /api/observation/{month}"""

import io
import json
import sqlite3
import zipfile
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from ..services import hangul_export, observation, observation_images as images, start
from ..store import docs
from .deps import get_db

router = APIRouter(prefix="/api/observation", tags=["observation"])


class GenerateBody(BaseModel):
    children: list[int] | None = None
    picks: dict[str, list[int]] | None = None
    overwrite: bool = False
    contexts: dict[str, str] | None = None   # 아이 번호 → 교사가 덧붙인 맥락(장면 글 끝에 붙는다)


class HangulBody(BaseModel):
    children: list[int] | None = None       # 비우면 내보낼 수 있는 아이 전부
    choices: dict[str, str] | None = None   # id(`<아이 번호>:<칸>`)마다 "document" | "current". 없으면 다를 때 409


@router.get("/{month}/children/{child_id}/images")
def list_images(month: str, child_id: int, conn: sqlite3.Connection = Depends(get_db)):
    return images.list_images(conn, month, child_id)


@router.post("/{month}/children/{child_id}/images")
async def add_images(month: str, child_id: int, request: Request, files: list[UploadFile] = File(...),
                     conn: sqlite3.Connection = Depends(get_db)):
    got = [(f.filename, f.content_type, await f.read(images.MAX_BYTES + 1)) for f in files]
    return images.add_images(conn, request.app.state.data_dir, month, child_id, got)


@router.delete("/images/{image_id}")
def delete_image(image_id: int, conn: sqlite3.Connection = Depends(get_db)):
    return images.delete_image(conn, image_id)


@router.get("/images/{image_id}/file")
def image_file(image_id: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    path, mime = images.image_file(conn, request.app.state.data_dir, image_id)
    return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/{month}")
def get_month(month: str, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    docs.check_period("observation", month)
    return observation.month_view(conn, request.app.state.data_dir, month)


@router.post("/{month}/generate")
def generate(month: str, request: Request, body: GenerateBody | None = None, conn: sqlite3.Connection = Depends(get_db)):
    body = body or GenerateBody()
    return {"job_id": start.start_observation(request.app, conn, month, body.children, body.picks, body.overwrite, body.contexts)}


@router.post("/{month}/hangul")
def export_hangul(month: str, request: Request, body: HangulBody | None = None, conn: sqlite3.Connection = Depends(get_db)):
    """그 달 관찰 일지를 아이마다 .hwpx로 내보내 zip으로 내려준다(한 명이면 .hwpx 하나). 헤더 `X-Export-Path`(폴더)·`X-Export-Skipped`(JSON)·
    `X-Export-Notes`(JSON)는 글자 인코딩이다. 값이 다르면 409 `mismatches`."""
    docs.check_period("observation", month)
    body = body or HangulBody()
    result = hangul_export.export_observation(conn, request.app.state.data_dir, month, body.children, body.choices,
                                              staging=hangul_export.asks_location(conn))
    ask = "1" if hangul_export.asks_location(conn) else "0"
    meta = {"X-Export-Ask": ask, "X-Export-Path": quote(result["folder"]),
            "X-Export-Skipped": quote(json.dumps(result["skipped"], ensure_ascii=False)),
            "X-Export-Notes": quote(json.dumps(result["notes"], ensure_ascii=False)),
            "X-Export-Count": str(len(result["files"]))}
    if len(result["files"]) == 1:
        # 한 명이면 압축하지 않고 .hwpx 파일 하나를 준다
        f = result["files"][0]
        disposition = f'attachment; filename="observation_{month}.hwpx"; filename*=UTF-8\'\'{quote(f["name"])}'
        return Response(content=hangul_export.read_export(f["path"]), media_type="application/vnd.hancom.hwpx",
                        headers={"Content-Disposition": disposition, **meta})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in result["files"]:
            z.writestr(f["name"], hangul_export.read_export(f["path"]))
    name = f"관찰 일지_{month[:4]}년 {int(month[5:])}월.zip"
    disposition = f'attachment; filename="observation_{month}.zip"; filename*=UTF-8\'\'{quote(name)}'
    return Response(content=buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": disposition, **meta})
