"""백엔드 전체 접근 토큰(Electron으로 띄울 때만). 토큰이 없으면 이 미들웨어를 달지 않는다.

`/mcp`를 뺀 모든 요청은 `Authorization: Bearer <토큰>` 또는 쿠키 `caretrace_token`이 맞아야 한다(아니면 401).
`/mcp`는 따로 `McpTokenMiddleware`가 지킨다.
예외: 화면 경로로 오는 GET에 `?token=<토큰>`이 맞으면 쿠키를 심고 token을 뺀 같은 주소로 302.
순수 ASGI라서 SSE 같은 스트리밍 응답을 건드리지 않는다.
"""
from __future__ import annotations

import logging
import re
import secrets
from http.cookies import SimpleCookie
from urllib.parse import parse_qsl, urlencode

from starlette.responses import JSONResponse, RedirectResponse

COOKIE = "caretrace_token"
ENV_NAME = "CARETRACE_APP_TOKEN"


def _is_mcp(path: str) -> bool:
    return path == "/mcp" or path.startswith("/mcp/")


def _is_api(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


class AppTokenMiddleware:
    def __init__(self, app, token: str):
        self.app = app
        self.token = token

    def _same(self, got: str | None) -> bool:
        return bool(got) and secrets.compare_digest(got.encode(), self.token.encode())

    def _allowed(self, scope) -> bool:
        headers = dict(scope.get("headers") or [])
        auth = headers.get(b"authorization", b"").decode("latin-1")
        if auth.startswith("Bearer ") and self._same(auth[7:].strip()):
            return True
        raw = headers.get(b"cookie", b"").decode("latin-1")
        if raw:
            try:
                jar = SimpleCookie(raw)
            except Exception:
                return False
            if COOKIE in jar and self._same(jar[COOKIE].value):
                return True
        return False

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        path = scope.get("path", "")
        if kind not in ("http", "websocket") or _is_mcp(path) or self._allowed(scope):
            return await self.app(scope, receive, send)
        if kind == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        if scope["method"] == "GET" and not _is_api(path):
            pairs = parse_qsl((scope.get("query_string") or b"").decode("latin-1"), keep_blank_values=True)
            given = next((v for k, v in pairs if k == "token"), None)
            if self._same(given):
                rest = urlencode([(k, v) for k, v in pairs if k != "token"])
                resp = RedirectResponse((path or "/") + (f"?{rest}" if rest else ""), status_code=302)
                resp.set_cookie(COOKIE, self.token, httponly=True, samesite="strict", path="/")
                return await resp(scope, receive, send)
        resp = JSONResponse({"error": "인증이 필요합니다", "kind": "auth"}, status_code=401)
        await resp(scope, receive, send)


_TOKEN_IN_URL = re.compile(r"(token=)[^&\s]+")


class HideTokenFilter(logging.Filter):
    """접근 기록(uvicorn.access)에 첫 주소의 ?token= 값이 남지 않게 가린다."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(_TOKEN_IN_URL.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        return True


def hide_token_in_access_log() -> None:
    log = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, HideTokenFilter) for f in log.filters):
        log.addFilter(HideTokenFilter())
