"""받아쓰기 API. /api/voice/transcribe"""

import sqlite3

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import JSONResponse

from ..llm import LLMError, QuotaExceeded
from ..services import voice
from .deps import get_db

router = APIRouter(prefix="/api/voice", tags=["voice"])


@router.post("/transcribe")
def transcribe(request: Request, file: UploadFile = File(...), conn: sqlite3.Connection = Depends(get_db)):
    ext = voice.extension_of(file.filename, file.content_type)
    data = file.file.read(voice.MAX_BYTES + 1)
    try:
        return {"text": voice.transcribe(request.app.state, conn, data, ext)}
    except QuotaExceeded as e:
        return JSONResponse({"error": "사용 한도를 넘었습니다", "kind": "QuotaExceeded",
                             "reset_at": e.reset_at, "window": e.window}, status_code=429)
    except LLMError as e:
        return JSONResponse({"error": e.message or "받아쓰기에 실패했습니다", "kind": "LLMError"}, status_code=502)
