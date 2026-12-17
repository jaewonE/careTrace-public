"""MCP 서버(채팅 에이전트용). `build_mcp(state)`가 도구를 등록한 FastMCP를 돌려준다.

main.py가 `streamable_http_app()`을 `/mcp`에 붙이고 lifespan에서 `session_manager.run()`을 돌린다.
도구의 업무 오류(`AppError`·`ValueError`)는 예외 대신 `{"error": 메시지, …}`로 돌려준다.
"""

import hmac

from mcp.server.fastmcp import FastMCP
from starlette.responses import JSONResponse

from ..services.errors import AppError
from . import tools as t


class McpTokenMiddleware:
    """`/mcp`로 오는 요청은 `Authorization: Bearer <토큰>`이 맞아야 한다(아니면 401). 다른 경로는 그대로 지난다.
    순수 ASGI라서 SSE 같은 스트리밍 응답을 건드리지 않는다."""

    def __init__(self, app, token: str):
        self.app = app
        self.want = f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] == "http" and (path == "/mcp" or path.startswith("/mcp/")):
            auth = dict(scope.get("headers") or []).get(b"authorization")
            if not hmac.compare_digest(auth or b"", self.want):
                resp = JSONResponse({"error": "인증이 필요합니다", "kind": "Unauthorized"}, status_code=401)
                return await resp(scope, receive, send)
        await self.app(scope, receive, send)


def _safe(fn, *args, **kwargs) -> dict:
    try:
        return fn(*args, **kwargs)
    except AppError as e:
        return {"error": e.message, **e.detail}
    except ValueError as e:
        return {"error": str(e) or "값이 올바르지 않습니다"}


def build_mcp(state) -> FastMCP:
    mcp = FastMCP("caretrace", stateless_http=True, json_response=True, streamable_http_path="/")
    tool = mcp.tool

    @tool(description=t.label_of("get_status"))
    def get_status() -> dict:
        return _safe(t.get_status, state)

    @tool(description=t.label_of("list_children"))
    def list_children(include_inactive: bool = False) -> dict:
        return _safe(t.list_children, state, include_inactive)

    @tool(description=t.label_of("get_child_profile"))
    def get_child_profile(child_id: int) -> dict:
        return _safe(t.get_child_profile, state, child_id)

    @tool(description=t.label_of("list_observations"))
    def list_observations(child_id: int, start: str | None = None, end: str | None = None) -> dict:
        return _safe(t.list_observations, state, child_id, start, end)

    @tool(description=t.label_of("list_documents"))
    def list_documents(type: str | None = None, child_id: int | None = None) -> dict:
        return _safe(t.list_documents, state, type, child_id)

    @tool(description=t.label_of("get_document"))
    def get_document(type: str, period: str) -> dict:
        return _safe(t.get_document, state, type, period)

    @tool(description=t.label_of("search_documents"))
    def search_documents(query: str, type: str | None = None, child_id: int | None = None) -> dict:
        return _safe(t.search_documents, state, query, type, child_id)

    @tool(description=t.label_of("add_child"))
    def add_child(name: str, short_name: str | None = None, sex: str | None = None,
                  birth_date: str | None = None) -> dict:
        return _safe(t.add_child, state, name, short_name, sex, birth_date)

    @tool(description=t.label_of("update_child"))
    def update_child(child_id: int, name: str | None = None, short_name: str | None = None,
                     sex: str | None = None, birth_date: str | None = None) -> dict:
        return _safe(t.update_child, state, child_id, name, short_name, sex, birth_date)

    @tool(description=t.label_of("set_child_active"))
    def set_child_active(child_id: int, active: bool) -> dict:
        return _safe(t.set_child_active, state, child_id, active)

    @tool(description=t.label_of("add_absence"))
    def add_absence(child_id: int, date: str, reason: str = "", kind: str = "absent") -> dict:
        return _safe(t.add_absence, state, child_id, date, reason, kind)

    @tool(description=t.label_of("remove_absence"))
    def remove_absence(child_id: int, date: str) -> dict:
        return _safe(t.remove_absence, state, child_id, date)

    @tool(description=t.label_of("save_memo"))
    def save_memo(date: str, text: str, mode: str = "replace") -> dict:
        return _safe(t.save_memo, state, date, text, mode)

    @tool(description=t.label_of("generate_daily"))
    def generate_daily(date: str, overwrite: bool = False, element: str | None = None) -> dict:
        return _safe(t.generate_daily, state, date, overwrite, element)

    @tool(description=t.label_of("set_week_input"))
    def set_week_input(week: str | None = None, date: str | None = None,
                       next_theme: str | None = None, expectation: str | None = None, toys: str | None = None) -> dict:
        return _safe(t.set_week_input, state, week, date, next_theme, expectation, toys)

    @tool(description=t.label_of("set_week_expectation"))
    def set_week_expectation(text: str, week: str | None = None, date: str | None = None) -> dict:
        return _safe(t.set_week_expectation, state, text, week, date)

    @tool(description=t.label_of("generate_weekly"))
    def generate_weekly(week: str | None = None, date: str | None = None, overwrite: bool = False) -> dict:
        return _safe(t.generate_weekly, state, week, date, overwrite)

    @tool(description=t.label_of("get_observation_month"))
    def get_observation_month(month: str) -> dict:
        return _safe(t.get_observation_month, state, month)

    @tool(description=t.label_of("generate_observation"))
    def generate_observation(month: str, child_ids: list[int] | None = None, overwrite: bool = False,
                             picks: dict[str, list[int]] | None = None, contexts: dict[str, str] | None = None) -> dict:
        return _safe(t.generate_observation, state, month, child_ids, overwrite, picks, contexts)

    @tool(description=t.label_of("set_holiday"))
    def set_holiday(date: str, name: str = "") -> dict:
        return _safe(t.set_holiday, state, date, name)

    @tool(description=t.label_of("export_journal_hangul"))
    def export_journal_hangul(week: str | None = None, date: str | None = None, prefer: str | None = None) -> dict:
        return _safe(t.export_journal_hangul, state, week, date, prefer)

    @tool(description=t.label_of("export_observation_hangul"))
    def export_observation_hangul(month: str, child_ids: list[int] | None = None, prefer: str | None = None) -> dict:
        return _safe(t.export_observation_hangul, state, month, child_ids, prefer)

    @tool(description=t.label_of("export_notice_hangul"))
    def export_notice_hangul(date: str, prefer: str | None = None) -> dict:
        return _safe(t.export_notice_hangul, state, date, prefer)

    @tool(description=t.label_of("get_job"))
    def get_job(job_id: int) -> dict:
        return _safe(t.get_job, state, job_id)

    @tool(description=t.label_of("update_element"))
    def update_element(type: str, period: str, key: str, text: str) -> dict:
        return _safe(t.update_element, state, type, period, key, text)

    @tool(description=t.label_of("get_child_card"))
    def get_child_card(child_id: int) -> dict:
        return _safe(t.get_child_card, state, child_id)

    @tool(description=t.label_of("update_child_card"))
    def update_child_card(child_id: int, body: str) -> dict:
        return _safe(t.update_child_card, state, child_id, body)

    @tool(description=t.label_of("propose_policy_change"))
    def propose_policy_change(doc: str, kind: str, request: str) -> dict:
        return _safe(t.propose_policy_change, state, doc, kind, request)

    @tool(description=t.label_of("list_unresolved"))
    def list_unresolved(date: str | None = None) -> dict:
        return _safe(t.list_unresolved, state, date)

    @tool(description=t.label_of("resolve_unresolved"))
    def resolve_unresolved(observation_id: int, subject: str, child_id: int | None = None) -> dict:
        return _safe(t.resolve_unresolved, state, observation_id, subject, child_id)

    @tool(description=t.label_of("list_document_versions"))
    def list_document_versions(type: str, period: str) -> dict:
        return _safe(t.list_document_versions, state, type, period)

    @tool(description=t.label_of("get_document_version"))
    def get_document_version(type: str, period: str, n: int) -> dict:
        return _safe(t.get_document_version, state, type, period, n)

    @tool(description=t.label_of("restore_document_version"))
    def restore_document_version(type: str, period: str, n: int) -> dict:
        return _safe(t.restore_document_version, state, type, period, n)

    @tool(description=t.label_of("retry_job"))
    def retry_job(job_id: int) -> dict:
        return _safe(t.retry_job, state, job_id)

    @tool(description=t.label_of("get_policy"))
    def get_policy(doc: str | None = None, kind: str | None = None) -> dict:
        return _safe(t.get_policy, state, doc, kind)

    @tool(description=t.label_of("list_policy_revisions"))
    def list_policy_revisions(doc: str | None = None, kind: str | None = None, limit: int = 10) -> dict:
        return _safe(t.list_policy_revisions, state, doc, kind, limit)

    @tool(description=t.label_of("get_policy_revision"))
    def get_policy_revision(revision_id: int) -> dict:
        return _safe(t.get_policy_revision, state, revision_id)

    @tool(description=t.label_of("list_terms"))
    def list_terms() -> dict:
        return _safe(t.list_terms, state)

    @tool(description=t.label_of("get_term"))
    def get_term(term_id: int) -> dict:
        return _safe(t.get_term, state, term_id)

    @tool(description=t.label_of("update_term"))
    def update_term(term_id: int, name: str | None = None, activities: list[dict] | None = None) -> dict:
        return _safe(t.update_term, state, term_id, name, activities)

    @tool(description=t.label_of("read_file"))
    def read_file(path: str, start: int = 0, pages: str | None = None) -> dict:
        return _safe(t.read_file, state, path, start, pages)

    @tool(description=t.label_of("list_folder"))
    def list_folder(path: str | None = None, pattern: str | None = None) -> dict:
        return _safe(t.list_folder, state, path, pattern)

    return mcp
