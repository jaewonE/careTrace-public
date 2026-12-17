"""채팅 API. /api/chat (대화 목록·만들기·읽기·지우기, 메시지 보내기, 이벤트 SSE)"""

import asyncio
import json
import sqlite3
import time

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..services import chat, files
from ..store.db import connect
from .deps import get_db

router = APIRouter(prefix="/api/chat", tags=["chat"])
PING_S = 15
WAIT_S = 1.0


class MessageBody(BaseModel):
    text: str = ""
    files: list[str] = []   # /uploads가 돌려준 path


@router.get("/sessions")
def list_sessions(limit: int = 50, conn: sqlite3.Connection = Depends(get_db)):
    return {"sessions": chat.list_sessions(conn, limit)}


@router.post("/sessions")
def create_session(conn: sqlite3.Connection = Depends(get_db)):
    return chat.create_session(conn)


@router.get("/sessions/{session_id}")
def get_session(session_id: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return chat.get_session(request.app.state, conn, session_id)


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    chat.delete_session(request.app.state, conn, session_id)
    return Response(status_code=204)


@router.post("/sessions/{session_id}/messages", status_code=202)
def send(session_id: int, body: MessageBody, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return {"message_id": chat.start_turn(request.app.state, conn, session_id, body.text, body.files)}


@router.post("/uploads")
async def upload(request: Request, file: UploadFile = File(...)):
    """채팅에 끌어다 놓은 파일 하나를 자료 폴더 uploads/에 저장한다. → {name, path, size}"""
    content = await file.read(files.MAX_UPLOAD_BYTES + 1)
    return files.save_upload(request.app.state.data_dir, file.filename, content)


def _sse(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/sessions/{session_id}/events")
async def events(session_id: int, request: Request):
    state = request.app.state
    c = connect(state.db_path)   # 세션이 있는지만 본다(없으면 404)
    try:
        chat.get_session(state, c, session_id)
    finally:
        c.close()
    turn = chat.get_turn(state, session_id)

    async def stream():
        if turn is None:
            yield _sse("idle", {})
            return
        index, last_sent = 0, time.monotonic()
        while True:
            batch = await asyncio.to_thread(turn.wait, index, WAIT_S)
            for name, data in batch:
                index += 1
                last_sent = time.monotonic()
                yield _sse(name, data)
                if name in ("done", "error"):
                    return
            if not batch and time.monotonic() - last_sent >= PING_S:
                last_sent = time.monotonic()
                yield ": ping\n\n"
            if await request.is_disconnected():
                return

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
