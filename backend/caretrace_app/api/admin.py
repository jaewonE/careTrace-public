"""자료 관리. /api/admin/info, reindex, cli-test, open-folder, save-as"""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Form, Request, UploadFile

from ..services import hangul_export, llm_status
from ..services import settings as settings_svc
from ..services.errors import Invalid
from ..store import db, docs
from .deps import get_db

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/info")
def info(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return {"data_dir": str(request.app.state.data_dir), "db_path": str(request.app.state.db_path),
            "schema_version": db.user_version(conn),
            "documents": conn.execute("SELECT COUNT(*) FROM document").fetchone()[0]}


@router.post("/reindex")
def reindex(request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return {"indexed": docs.reindex_all(conn, request.app.state.data_dir)}


@router.post("/cli-test")
def cli_test(request: Request, body: dict = Body(...), conn: sqlite3.Connection = Depends(get_db)):
    """CLI에 한 줄을 보내 본다(실제 모델 사용량을 쓴다). 실패해도 200으로 {ok: false, error}를 준다."""
    cli = body.get("cli")
    if cli not in llm_status.CLIS:
        raise Invalid(f"알 수 없는 CLI: {cli}")
    model = body.get("model")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        raise Invalid("모델 이름이 올바르지 않습니다")
    model = model.strip() if model else llm_status.pick_test_model(cli, settings_svc.get_settings(conn)["models"])
    state = request.app.state
    factory = getattr(state, "llm_factory", None)
    from .. import llm
    return llm_status.test_cli(factory or llm.get, cli, model, state.data_dir / "agent")


def open_path(path: Path) -> None:
    """폴더를 이 컴퓨터의 파일 탐색기로 연다. 파일이면 탐색기에서 그 파일을 고른 채 연다(Linux는 폴더만). 시험은 이 함수를 바꿔 끼운다."""
    if sys.platform == "win32":
        if path.is_file():
            subprocess.Popen(["explorer", f"/select,{path}"])
        else:
            os.startfile(str(path))  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)] if path.is_file() else ["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent if path.is_file() else path)])


# save-as로 사용자가 고른 곳에 저장한 파일. open-folder는 이 파일도 열 수 있다
_saved_by_dialog: set[str] = set()

_MAC_SAVE = """on run argv
  tell me to activate
  set f to choose file name with prompt "저장할 위치를 고르세요" default name (item 1 of argv)
  return POSIX path of f
end run"""

_WIN_SAVE = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "Add-Type -AssemblyName System.Windows.Forms;"
    "$f=New-Object System.Windows.Forms.Form; $f.TopMost=$true;"
    "$d=New-Object System.Windows.Forms.SaveFileDialog;"
    "$d.FileName=$env:CARETRACE_SAVE_NAME; $d.Filter=$env:CARETRACE_SAVE_FILTER;"
    "if($d.ShowDialog($f) -eq 'OK'){[Console]::Out.Write($d.FileName)}"
)


def save_dialog(name: str) -> str | None:
    """이 컴퓨터의 저장 창을 띄워 고른 경로를 돌려준다. 취소하면 None. 시험은 이 함수를 바꿔 끼운다."""
    if sys.platform == "darwin":
        r = subprocess.run(["osascript", "-e", _MAC_SAVE, name], capture_output=True, text=True)
        if r.returncode != 0:
            if "-128" in r.stderr:  # 사용자가 취소
                return None
            raise RuntimeError(r.stderr.strip() or "저장 창을 띄우지 못했습니다")
        return r.stdout.strip() or None
    if sys.platform == "win32":
        ext = Path(name).suffix.lstrip(".") or "hwpx"
        env = {**os.environ, "CARETRACE_SAVE_NAME": name, "CARETRACE_SAVE_FILTER": f"{ext} 파일 (*.{ext})|*.{ext}"}
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", _WIN_SAVE], capture_output=True,
                           env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "replace").strip() or "저장 창을 띄우지 못했습니다")
        return r.stdout.decode("utf-8", "replace").strip() or None
    raise RuntimeError("이 운영체제에서는 저장 창을 띄울 수 없습니다")


@router.post("/save-as")
async def save_as(file: UploadFile = File(...), name: str = Form(...)):
    """받은 파일을 저장 창에서 고른 곳에 쓴다(저장 위치 확인 설정). {saved: 경로 | null}"""
    data = await file.read()
    safe = hangul_export.safe_name(Path(name).name)
    from starlette.concurrency import run_in_threadpool
    try:
        path = await run_in_threadpool(save_dialog, safe)
    except Exception as e:
        raise Invalid(f"저장 창을 띄우지 못했습니다: {e}") from e
    if not path:
        return {"saved": None}
    target = Path(path)
    if not target.suffix and Path(safe).suffix:
        target = target.with_suffix(Path(safe).suffix)
    try:
        target.write_bytes(data)
    except OSError as e:
        raise Invalid(f"저장하지 못했습니다: {e}") from e
    _saved_by_dialog.add(str(target.resolve()))
    return {"saved": str(target)}


@router.post("/open-folder")
def open_folder(request: Request, body: dict = Body(default={}), conn: sqlite3.Connection = Depends(get_db)):
    """which: data(기본) | exports(HTML 내보내기 폴더) | hangul(한글 내보내기 폴더, 설정 `export_dir`) | logs.
    logs는 자료 폴더 옆 `logs`(Electron이 씀)가 있을 때만."""
    which = body.get("which", "data")
    data_dir: Path = request.app.state.data_dir
    if which == "data":
        target = data_dir
    elif which == "exports":
        target = data_dir / "exports"
        target.mkdir(parents=True, exist_ok=True)
    elif which == "hangul":
        target = hangul_export.export_dir(conn)
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise Invalid(f"내보내기 폴더를 만들 수 없습니다: {e}") from e
        sub = body.get("path")
        if sub:
            # 방금 내보낸 파일·폴더. 내보내기 폴더 안(또는 저장 위치를 묻는 설정의 임시 폴더)일 때만 연다
            p = Path(str(sub)).resolve()
            roots = [target.resolve(), (data_dir / "tmp" / "hangul").resolve()]
            if (any(p == r or r in p.parents for r in roots) or str(p) in _saved_by_dialog) and p.exists():
                target = p
    elif which == "logs":
        target = data_dir.parent / "logs"
        if not target.is_dir():
            raise Invalid("로그 폴더가 없습니다")
    else:
        raise Invalid(f"열 수 없는 폴더: {which}")
    try:
        open_path(target)
    except Exception as e:
        raise Invalid(f"폴더를 열지 못했습니다: {e}") from e
    return {"opened": str(target)}
