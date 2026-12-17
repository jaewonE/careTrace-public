"""채팅: 세션·메시지 저장, claude 실행(스트림 읽기), 지금 턴의 이벤트 버퍼.

한 턴 = 사용자 메시지 하나에 대한 답 하나. 턴은 자기 스레드에서 돈다(작업 실행기와 섞지 않는다 — 몇 분 걸릴 수 있다).
이벤트(delta·tool·link·done·error)는 메모리 버퍼에 쌓고, SSE가 처음부터 다시 읽어 간다(`Turn`).
실행부는 `app.state.chat_runner(prompt, RunArgs) -> stream-json 줄(dict)들`이다. 시험은 가짜를 끼운다.
"""

import json
import queue
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ..llm import QuotaExceeded, find_exe
from ..llm.base import LLMError, first_line, is_quota_text, kill_tree, popen
from ..llm.claude import cli_model_args
from ..mcp import tools as mcp_tools
from ..store.db import connect, dumps, loads, now
from . import files, terms
from .errors import Conflict, Invalid, NotFound
from .settings import get_settings

TURN_TIMEOUT_S = 600
KEEP_FINISHED_S = 30     # 끝난 턴의 이벤트를 다시 읽을 수 있게 두는 시간
SYSTEM_PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "agent_system.md"
WEEKDAYS = "월화수목금토일"


# ---------- 시스템 프롬프트 ----------

def render_system(conn) -> str:
    today = date.today()
    term = terms.current_term(conn)
    term_text = (f"{term['name']} ({term['age_group']}, 활성 아이 {term['active_count']}명)" if term
                 else "아직 만들어진 텀이 없습니다")
    rows = conn.execute(
        "SELECT c.short_name FROM term_child tc JOIN term t ON t.id = tc.term_id JOIN child c ON c.id = tc.child_id "
        "WHERE t.end_date IS NULL AND tc.left_on IS NULL ORDER BY tc.rowid").fetchall()
    kids = ", ".join(r["short_name"] for r in rows) or "없음"
    text = SYSTEM_PROMPT.read_text(encoding="utf-8")
    for k, v in (("{{TODAY}}", f"{today.isoformat()} ({WEEKDAYS[today.weekday()]}요일)"),
                 ("{{TERM}}", term_text), ("{{CHILDREN}}", kids)):
        text = text.replace(k, v)
    return text


# ---------- 세션·메시지 ----------

def _session(row) -> dict:
    return {"id": row["id"], "title": row["title"], "created_at": row["created_at"], "updated_at": row["updated_at"]}


def message_dict(row) -> dict:
    return {"id": row["id"], "role": row["role"], "content": row["content"], "links": loads(row["links"], []) or [],
            "tools": loads(row["tools"], []) or [], "status": row["status"], "created_at": row["created_at"]}


def _row(conn, session_id: int):
    row = conn.execute("SELECT * FROM chat_session WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise NotFound("대화를 찾을 수 없습니다")
    return row


def list_sessions(conn, limit: int = 50) -> list[dict]:
    out = []
    for r in conn.execute("SELECT * FROM chat_session ORDER BY updated_at DESC, id DESC LIMIT ?", (max(1, limit),)):
        last = conn.execute("SELECT content FROM chat_message WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                            (r["id"],)).fetchone()
        body = (last["content"] if last else "").split("\n\n[첨부 파일]\n")[0]
        out.append({**_session(r), "last": " ".join(body.split())[:60]})
    return out


def create_session(conn) -> dict:
    sid = conn.execute("INSERT INTO chat_session (title) VALUES ('')").lastrowid
    return _session(_row(conn, sid))


def get_session(state, conn, session_id: int) -> dict:
    row = _row(conn, session_id)
    msgs = [message_dict(m) for m in conn.execute(
        "SELECT * FROM chat_message WHERE session_id = ? ORDER BY id", (session_id,))]
    return {"session": _session(row), "messages": msgs, "running": is_running(state, session_id)}


def delete_session(state, conn, session_id: int) -> None:
    _row(conn, session_id)
    if is_running(state, session_id):
        raise Conflict("답을 만드는 중입니다")
    conn.execute("DELETE FROM chat_session WHERE id = ?", (session_id,))   # 메시지는 외래 키로 함께 지워진다
    with state.chat_lock:
        state.chat_turns.pop(session_id, None)


# ---------- 턴(이벤트 버퍼) ----------

class Turn:
    """지금 턴의 이벤트 버퍼. 스레드(쓰기)와 SSE(읽기)가 Condition으로 맞춘다."""

    def __init__(self):
        self.events: list[tuple[str, dict]] = []
        self.cond = threading.Condition()
        self.finished_at: float | None = None

    @property
    def finished(self) -> bool:
        return self.finished_at is not None

    def emit(self, name: str, data: dict) -> None:
        with self.cond:
            self.events.append((name, data))
            if name in ("done", "error"):
                self.finished_at = time.monotonic()
            self.cond.notify_all()

    def wait(self, index: int, timeout: float) -> list[tuple[str, dict]]:
        """index 이후 이벤트. 없으면 timeout까지 기다린다."""
        with self.cond:
            if len(self.events) <= index and not self.finished:
                self.cond.wait(timeout)
            return self.events[index:]


def get_turn(state, session_id: int) -> Turn | None:
    """지금 턴(끝난 지 오래된 것은 버린다)."""
    with state.chat_lock:
        turn = state.chat_turns.get(session_id)
        if turn and turn.finished and time.monotonic() - turn.finished_at > KEEP_FINISHED_S:
            del state.chat_turns[session_id]
            return None
        return turn


def is_running(state, session_id: int) -> bool:
    turn = get_turn(state, session_id)
    return bool(turn and not turn.finished)


def start_turn(state, conn, session_id: int, text: str, attachments: list[str] | None = None) -> int:
    """사용자 메시지를 저장하고 답 만들기를 백그라운드로 시작한다. → 사용자 메시지 id
    attachments: 업로드 폴더에 저장된 파일 경로. 메시지 끝에 [첨부 파일] 줄로 붙여 에이전트가 read_file로 연다."""
    row = _row(conn, session_id)
    text = (text or "").strip()
    title = text or ", ".join(Path(a).name.split("_", 1)[-1] for a in attachments or [])
    extra = files.attachment_lines(state.data_dir, attachments)
    if extra:
        text = f"{text}\n\n{extra}" if text else f"첨부한 파일을 읽어 주세요.\n\n{extra}"
    if not text:
        raise Invalid("메시지를 입력하세요")
    cfg = get_settings(conn)["models"]["chat"]
    if cfg["cli"] != "claude":
        raise Invalid("채팅은 claude CLI만 씁니다")
    with state.chat_lock:
        old = state.chat_turns.get(session_id)
        if old and not old.finished:
            raise Conflict("답을 만드는 중입니다")
        turn = state.chat_turns[session_id] = Turn()
    try:
        mid = conn.execute("INSERT INTO chat_message (session_id, role, content) VALUES (?, 'user', ?)",
                           (session_id, text)).lastrowid
        if not row["title"]:
            conn.execute("UPDATE chat_session SET title = ? WHERE id = ?", (" ".join(title.split())[:30], session_id))
        conn.execute("UPDATE chat_session SET updated_at = ? WHERE id = ?", (now(), session_id))
        conn.commit()   # 스레드가 시작되기 전에 반영
    except Exception:
        with state.chat_lock:
            state.chat_turns.pop(session_id, None)
        raise
    threading.Thread(target=_run_turn, args=(state, session_id, turn, text, cfg["model"]), daemon=True,
                     name=f"chat-{session_id}").start()
    return mid


# ---------- 한 턴 실행 ----------

@dataclass
class RunArgs:
    model: str
    system_prompt: str
    session_id: str | None   # 새 대화: 이 번호로 시작
    resume: str | None       # 이어 말하기: 이 번호를 이어 감
    state: object            # 실행부가 포트·토큰·자료 폴더를 읽는다


class TurnError(Exception):
    def __init__(self, message: str, kind: str = "LLMError", reset_at: str | None = None):
        super().__init__(message)
        self.message, self.kind, self.reset_at = message, kind, reset_at


class _Acc:
    """한 턴에서 모은 것: 글·도구·이동 버튼."""

    def __init__(self):
        self.text = ""
        self.tools: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self.links: list[dict] = []
        self.emitted = False       # 이벤트를 하나라도 냈는가(재시도 가능 여부)
        self.new_block = False


def _tool_event(t: dict, status: str, error: str | None = None) -> dict:
    out = {"id": t["id"], "name": t["name"], "label": t["label"], "input": t["input"], "status": status}
    if error:
        out["error"] = error
    return out


def _result_json(content) -> dict | None:
    """tool_result의 content(글 조각 목록 또는 글)가 JSON이면 dict."""
    if isinstance(content, list):
        content = "".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    if not isinstance(content, str):
        return None
    data = loads(content.strip(), None)
    return data if isinstance(data, dict) else None


def _handle(line: dict, acc: _Acc, turn: Turn) -> bool:
    """줄 하나를 처리한다. result 줄이면 True. 오류면 TurnError."""
    kind = line.get("type")
    if kind == "stream_event":
        ev = line.get("event") or {}
        if ev.get("type") == "content_block_start" and (ev.get("content_block") or {}).get("type") == "text":
            acc.new_block = True
        elif ev.get("type") == "content_block_delta":
            delta = ev.get("delta") or {}
            if delta.get("type") == "text_delta" and delta.get("text"):
                piece = delta["text"]
                if acc.new_block and acc.text and not acc.text.endswith("\n"):
                    piece = "\n\n" + piece   # 도구 호출 앞뒤의 글을 나눈다
                acc.new_block = False
                acc.text += piece
                acc.emitted = True
                turn.emit("delta", {"text": piece})
    elif kind == "assistant":
        for block in (line.get("message") or {}).get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("id") not in acc.by_id:
                name = mcp_tools.short_name(block.get("name", ""))
                t = {"id": block["id"], "name": name, "label": mcp_tools.label_of(name),
                     "input": block.get("input") or {}, "ok": None}
                acc.by_id[t["id"]] = t
                acc.tools.append(t)
                acc.emitted = True
                turn.emit("tool", _tool_event(t, "running"))
    elif kind == "user":
        content = (line.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if not (isinstance(block, dict) and block.get("type") == "tool_result"):
                continue
            t = acc.by_id.get(block.get("tool_use_id"))
            if t is None:
                continue
            data = _result_json(block.get("content"))
            err = None
            if block.get("is_error"):
                err = (data or {}).get("error") or "도구 오류"
            elif data and data.get("error"):
                err = str(data["error"])
            t["ok"] = err is None
            turn.emit("tool", _tool_event(t, "ok" if err is None else "error", err))
            for link in ([data["link"]] if isinstance((data or {}).get("link"), dict) else []) + \
                    [x for x in ((data or {}).get("links") or []) if isinstance(x, dict)]:
                if not link.get("path"):
                    continue
                extra = {k: link[k] for k in ("hangul", "file") if isinstance(link.get(k), str)}   # 알림장 한글 내보내기 단추용
                same = next((l for l in acc.links if l["path"] == link["path"]), None)
                if same is None:
                    link = {"tab": link.get("tab", "main"), "path": link["path"], "label": link.get("label", ""), **extra}
                    acc.links.append(link)
                    turn.emit("link", link)
                elif extra.get("hangul") and not same.get("hangul"):
                    same.update(extra)   # 같은 화면 link가 먼저 나왔어도 한글 파일 단추는 남긴다
                    turn.emit("link", same)
    elif kind == "result":
        msg = line.get("result") if isinstance(line.get("result"), str) else ""
        if line.get("is_error") or str(line.get("subtype", "success")) != "success":
            if is_quota_text(msg):
                raise TurnError(first_line(msg) or "사용 한도를 넘었습니다", "QuotaExceeded")
            raise TurnError(first_line(msg) or "claude가 오류로 끝났습니다")
        if not acc.text.strip() and msg:
            acc.text = msg
            turn.emit("delta", {"text": msg})
        return True
    return False


def _save_answer(conn, session_id: int, acc: _Acc, status: str, fallback: str = "") -> dict:
    tools = [{"name": t["name"], "label": t["label"], "input": t["input"], "ok": t["ok"]} for t in acc.tools]
    content = acc.text if acc.text.strip() else fallback
    mid = conn.execute("INSERT INTO chat_message (session_id, role, content, links, tools, status) "
                       "VALUES (?, 'assistant', ?, ?, ?, ?)",
                       (session_id, content, dumps(acc.links), dumps(tools), status)).lastrowid
    conn.execute("UPDATE chat_session SET updated_at = ? WHERE id = ?", (now(), session_id))
    conn.commit()
    return message_dict(conn.execute("SELECT * FROM chat_message WHERE id = ?", (mid,)).fetchone())


def _attempt(state, turn: Turn, acc: _Acc, text: str, args: RunArgs) -> None:
    saw_result = False
    lines = state.chat_runner(text, args)
    try:
        for line in lines:
            if isinstance(line, dict) and _handle(line, acc, turn):
                saw_result = True
    finally:
        close = getattr(lines, "close", None)   # 오류로 나가도 실행부(프로세스)를 바로 정리하게
        if close:
            close()
    if not saw_result:
        raise TurnError("claude가 답을 끝내지 못했습니다")


def _run_turn(state, session_id: int, turn: Turn, text: str, model: str) -> None:
    conn = connect(state.db_path)
    acc = _Acc()
    try:
        row = _row(conn, session_id)
        system = render_system(conn)
        resume = row["cli_session_id"]
        new_id = None if resume else str(uuid.uuid4())
        if new_id:
            conn.execute("UPDATE chat_session SET cli_session_id = ? WHERE id = ?", (new_id, session_id))
            conn.commit()
        args = RunArgs(model=model, system_prompt=system, session_id=new_id, resume=resume, state=state)
        try:
            try:
                _attempt(state, turn, acc, text, args)
            except Exception as first:
                if args.resume is None or acc.emitted or _as_turn_error(first).kind == "QuotaExceeded":
                    raise
                # 이어 말하기가 안 되면(세션이 없어짐) 새 번호로 한 번 다시 한다. 앞 대화 맥락 없이 이어진다
                new_id = str(uuid.uuid4())
                conn.execute("UPDATE chat_session SET cli_session_id = ? WHERE id = ?", (new_id, session_id))
                conn.commit()
                acc = _Acc()
                args = RunArgs(model=model, system_prompt=system, session_id=new_id, resume=None, state=state)
                _attempt(state, turn, acc, text, args)
        except Exception as e:
            err = _as_turn_error(e)
            msg = _save_answer(conn, session_id, acc, "error", fallback=err.message)
            data = {"error": err.message, "kind": err.kind, "message": msg}
            if err.reset_at:
                data["reset_at"] = err.reset_at
            turn.emit("error", data)
            return
        turn.emit("done", {"message": _save_answer(conn, session_id, acc, "done")})
    except Exception as e:  # DB 등 뜻밖의 오류
        turn.emit("error", {"error": str(e) or type(e).__name__, "kind": type(e).__name__})
    finally:
        if not turn.finished:
            turn.emit("error", {"error": "답을 만들지 못했습니다", "kind": "LLMError"})
        conn.close()


def _as_turn_error(e: Exception) -> TurnError:
    if isinstance(e, TurnError):
        return e
    if isinstance(e, QuotaExceeded):
        return TurnError(e.message or "사용 한도를 넘었습니다", "QuotaExceeded", e.reset_at)
    if isinstance(e, LLMError):
        return TurnError(e.message or "claude 실행 오류", "LLMError")
    return TurnError(str(e) or type(e).__name__, type(e).__name__)


# ---------- 진짜 실행부(claude CLI) ----------

def claude_runner(prompt: str, args: RunArgs):
    """claude를 띄워 stream-json 줄(dict)을 하나씩 내놓는다. 한 턴 제한 10분. 끝나면 자식까지 정리한다."""
    state = args.state
    exe = find_exe("claude")
    if not exe:
        raise LLMError("claude 실행 파일을 찾을 수 없음")
    agent_dir, tmp_dir = state.data_dir / "agent", state.data_dir / "tmp"
    agent_dir.mkdir(exist_ok=True)
    tmp_dir.mkdir(exist_ok=True)
    mcp_json = agent_dir / "mcp.json"
    mcp_json.write_text(json.dumps({"mcpServers": {"caretrace": {
        "type": "http", "url": f"http://127.0.0.1:{state.port}/mcp/",
        "headers": {"Authorization": f"Bearer {state.mcp_token}"}}}}), encoding="utf-8")
    sys_file = tmp_dir / f"agent_system_{uuid.uuid4().hex}.md"
    sys_file.write_text(args.system_prompt, encoding="utf-8")
    cmd = [exe, "-p", *cli_model_args(args.model), "--output-format", "stream-json", "--verbose",
           "--include-partial-messages", "--setting-sources", "", "--strict-mcp-config",
           "--mcp-config", str(mcp_json), "--tools", "", "--allowedTools", "mcp__caretrace__*",
           "--append-system-prompt-file", str(sys_file)]
    cmd += ["--resume", args.resume] if args.resume else ["--session-id", args.session_id]
    proc = popen(cmd, agent_dir)
    with state.chat_lock:
        state.chat_procs.add(proc)
    lines: queue.Queue = queue.Queue()
    err_buf: list[str] = []

    def pump_out():
        try:
            for ln in proc.stdout:
                lines.put(ln)
        finally:
            lines.put(None)

    def pump_err():
        try:
            for ln in proc.stderr:
                err_buf.append(ln)
        except Exception:
            pass

    def feed():
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except Exception:
            pass

    for f in (pump_out, pump_err, feed):
        threading.Thread(target=f, daemon=True).start()
    end = time.monotonic() + TURN_TIMEOUT_S
    saw_result = False
    try:
        while True:
            if state.chat_stop.is_set():
                raise LLMError("앱이 꺼지는 중입니다")
            if time.monotonic() >= end:
                raise LLMError("시간 초과(10분)")
            try:
                ln = lines.get(timeout=0.5)
            except queue.Empty:
                continue
            if ln is None:
                break
            ln = ln.strip()
            if not ln.startswith("{"):
                continue
            try:
                obj = json.loads(ln)
            except ValueError:
                continue
            yield obj
            if obj.get("type") == "result":
                saw_result = True
                break
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
        if not saw_result:
            err = "".join(err_buf)
            if is_quota_text(err):
                raise QuotaExceeded(first_line(err) or "사용 한도를 넘었습니다", err)
            raise LLMError(first_line(err) or "claude가 답 없이 끝났습니다", err)
    finally:
        if proc.poll() is None:
            kill_tree(proc)
        with state.chat_lock:
            state.chat_procs.discard(proc)
        try:
            sys_file.unlink()
        except OSError:
            pass


def shutdown(state) -> None:
    """앱이 꺼질 때: 도는 claude를 자식까지 끝낸다."""
    state.chat_stop.set()
    with state.chat_lock:
        procs = list(state.chat_procs)
    for p in procs:
        if p.poll() is None:
            kill_tree(p)
