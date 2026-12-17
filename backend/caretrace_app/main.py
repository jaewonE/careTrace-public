import argparse
import os
import secrets
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import health
from .api import holidays as holidays_api
from .api import admin as admin_api
from .api import children, terms
from .api import policy as policy_api
from .api import chat as chat_api
from .api import jobs as jobs_api
from .api import journal as journal_api
from .api import notice as notice_api
from .api import observation as observation_api
from .api import observations as observations_api
from .api import settings as settings_api
from .api import tags as tags_api
from .api import voice as voice_api
from . import llm
from .auth import ENV_NAME, AppTokenMiddleware, hide_token_in_access_log
from .mcp.server import McpTokenMiddleware, build_mcp
from .services import chat as chat_svc
from .services import migrate_journals, migrate_journal_week_parts, migrate_journal_week_special
from .services import migrate_observation_dates, migrate_placeholder_names
from .services.holidays import HolidaySync
from .services import jobs as jobs_svc
from .api import docs as docs_api
from .services.errors import AppError
from .store.db import connect
from .store.docs import reindex_changed

SUBDIRS = ("docs", "photos", "observation_images", "uploads", "exports", "agent", "tmp")
# app/backend/caretrace_app/main.py -> app/web/dist
DEFAULT_WEB_DIR = Path(__file__).resolve().parents[2] / "web" / "dist"


def create_app(data_dir: Path, web_dir: Path | None = None, port: int = 8791,
               app_token: str | None = None) -> FastAPI:
    """app_token을 주면 /mcp를 뺀 모든 요청이 그 토큰을 가져야 한다(Electron용). 없으면 열려 있다."""
    data_dir = Path(data_dir).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    for name in SUBDIRS:
        (data_dir / name).mkdir(exist_ok=True)

    web_dir = Path(web_dir).resolve() if web_dir else DEFAULT_WEB_DIR

    @asynccontextmanager
    async def lifespan(_app):
        threading.Thread(target=_app.state.holiday_sync.ensure, daemon=True, name="holidays").start()
        async with mcp.session_manager.run():   # /mcp 세션 관리자는 앱이 도는 동안 켜 둔다
            yield
        chat_svc.shutdown(_app.state)           # 도는 claude 끝내기
        _app.state.executor.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title="careTrace", lifespan=lifespan)
    app.state.data_dir = data_dir
    app.state.db_path = data_dir / "caretrace.db"
    app.state.holiday_sync = HolidaySync(app.state.db_path)
    from .llm.demo import DemoLLM, chat_demo
    app.state.llm_factory = lambda cli: DemoLLM()
    app.state.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="job")
    app.state.port = port
    app.state.mcp_token = secrets.token_urlsafe(32)   # claude가 /mcp를 부를 때만 아는 값
    app.state.chat_runner = chat_demo
    app.state.chat_turns = {}
    app.state.chat_procs = set()
    app.state.chat_lock = threading.Lock()
    app.state.chat_stop = threading.Event()
    mcp = build_mcp(app.state)
    # 시작할 때 한 번: 마이그레이션(connect 안에서), 바깥에서 고친 문서 다시 색인
    conn = connect(app.state.db_path)
    try:
        migrate_journals.migrate(conn, data_dir)
        migrate_journal_week_parts.migrate(conn, data_dir)
        migrate_journal_week_special.migrate(conn, data_dir)
        migrate_observation_dates.migrate(conn, data_dir)
        migrate_placeholder_names.migrate(conn, data_dir)
        reindex_changed(conn, data_dir)
        jobs_svc.fail_interrupted(conn)   # 앱이 꺼지며 멈춘 작업
        conn.commit()
    finally:
        conn.close()

    app.add_middleware(McpTokenMiddleware, token=app.state.mcp_token)
    if app_token:   # 나중에 단 것이 바깥이라 이 검사가 먼저 돈다
        app.add_middleware(AppTokenMiddleware, token=app_token)
        hide_token_in_access_log()

    @app.exception_handler(AppError)
    def app_error(_request, exc: AppError):
        return JSONResponse({"error": exc.message, "kind": type(exc).__name__, **exc.detail}, status_code=exc.status)

    app.include_router(health.router)
    app.include_router(holidays_api.router)
    # 라우터는 여기에 더한다: from .api import X  →  app.include_router(X.router)
    app.include_router(docs_api.router)
    app.include_router(terms.router)
    app.include_router(children.router)
    app.include_router(settings_api.router)
    app.include_router(tags_api.router)
    app.include_router(notice_api.router)
    app.include_router(jobs_api.router)
    app.include_router(journal_api.router)
    app.include_router(observation_api.router)
    app.include_router(observations_api.router)
    app.include_router(voice_api.router)
    app.include_router(chat_api.router)
    app.include_router(policy_api.router)
    app.include_router(admin_api.router)
    app.mount("/mcp", mcp.streamable_http_app())

    index = web_dir / "index.html"
    if index.is_file():
        assets = web_dir / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path == "api" or path.startswith(("api/", "mcp/")) or path == "mcp":
                raise HTTPException(status_code=404)
            target = (web_dir / path).resolve()
            if path and target.is_file() and target.is_relative_to(web_dir):
                return FileResponse(target)
            return FileResponse(index)
    else:

        @app.get("/", include_in_schema=False)
        def no_web():
            return JSONResponse({"message": "화면이 빌드되지 않았습니다"})

    return app


def main() -> None:
    parser = argparse.ArgumentParser(prog="caretrace_app")
    parser.add_argument("--data", required=True, type=Path, help="자료 폴더")
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--web", type=Path, default=None, help="화면 빌드 폴더(기본: app/web/dist)")
    parser.add_argument("--token-env", default=ENV_NAME,
                        help="접근 토큰을 담은 환경 변수 이름(기본 CARETRACE_APP_TOKEN). 값이 없으면 열려 있다. "
                             "토큰을 명령줄에 쓰지 않는다")
    parser.add_argument("--exit-on-stdin-close", action="store_true",
                        help="표준 입력이 닫히면(껍데기가 죽으면) 스스로 끝낸다")
    args = parser.parse_args()
    # 토큰을 읽은 뒤 환경에서 지운다: claude·agy·codex 자식 프로세스에 넘어가지 않게
    token = os.environ.pop(args.token_env, None) or None
    server = uvicorn.Server(uvicorn.Config(
        create_app(args.data, args.web, args.port, token), host=args.host, port=args.port))
    if args.exit_on_stdin_close:
        def watch_parent():
            try:
                while sys.stdin.buffer.read(4096):
                    pass
            except Exception:
                pass
            server.should_exit = True

        threading.Thread(target=watch_parent, daemon=True).start()
    server.run()
