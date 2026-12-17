"""받아쓰기. 녹음 파일을 빈 임시 폴더에 두고 모델에게 받아쓰게 한 뒤 폴더를 지운다."""

import shutil
import re
import unicodedata
import uuid
from pathlib import Path

from .errors import Invalid
from .llm_pick import pick

EXTENSIONS = ("webm", "ogg", "m4a", "mp4", "wav")
MAX_BYTES = 25 * 1024 * 1024
PROMPT = "# Demo / voice\n{name}"
_TYPES = {"audio/webm": "webm", "video/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/x-m4a": "m4a",
          "audio/m4a": "m4a", "video/mp4": "mp4", "audio/wav": "wav", "audio/x-wav": "wav", "audio/wave": "wav"}


def extension_of(filename: str | None, content_type: str | None) -> str:
    ext = Path(filename or "").suffix.lstrip(".").lower()
    if ext not in EXTENSIONS:
        ext = _TYPES.get((content_type or "").split(";")[0].strip().lower(), "")
    if ext not in EXTENSIONS:
        raise Invalid("지원하지 않는 소리 형식입니다(webm, ogg, m4a, mp4, wav)")
    return ext


def transcribe(app_state, conn, data: bytes, ext: str) -> str:
    if not data:
        raise Invalid("빈 파일입니다")
    if len(data) > MAX_BYTES:
        raise Invalid("파일이 너무 큽니다(25MB까지)")
    llm, model = pick(app_state, conn, "transcribe")
    folder = Path(app_state.data_dir) / "tmp" / "audio" / uuid.uuid4().hex
    try:
        folder.mkdir(parents=True)
        name = f"rec.{ext}"
        (folder / name).write_bytes(data)
        res = llm.run(PROMPT.format(name=name), model=model, cwd=folder)
        text = (res.text or "").strip()
        marker = unicodedata.normalize("NFKC", text).strip("[]【】〔〕 \t\r\n")
        if re.fullmatch(r"말소리\s*없음", marker):
            return ""
        return text
    finally:
        shutil.rmtree(folder, ignore_errors=True)
