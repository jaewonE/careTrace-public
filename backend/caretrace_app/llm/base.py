"""모델 호출 어댑터의 공통 부분: 오류 종류, 결과, 프로세스 실행·종료, 스키마 검사."""
from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Protocol

IS_WINDOWS = sys.platform == "win32"

QUOTA_PHRASES = (
    "usage limit", "resource_exhausted", "quota exceeded", "quota exhausted",
    "out of credits", "insufficient_quota", "exceeded your current quota",
    "usage limit reached", "credit balance is too low", "5-hour limit", "weekly limit",
)


class LLMError(Exception):
    def __init__(self, message: str, raw: str = ""):
        super().__init__(message)
        self.message = message
        self.raw = raw[:2000]


class QuotaExceeded(LLMError):
    def __init__(self, message: str, raw: str = "", reset_at: str | None = None,
                 window: str | None = None):
        super().__init__(message, raw)
        self.reset_at = reset_at  # ISO(UTC) 또는 None(알 수 없음)
        self.window = window      # "5h" | "weekly" | None


class BadOutput(LLMError):
    pass


@dataclass
class Result:
    text: str | None = None
    data: dict | None = None
    cli: str = ""
    model: str = ""
    usage: dict = field(default_factory=dict)
    duration_s: float = 0.0
    raw: str = ""


class LLM(Protocol):
    name: str

    def run(self, prompt: str, *, model: str, schema: dict | None = None,
            cwd: Path | None = None, timeout_s: int = 300) -> Result: ...

    def available(self) -> bool: ...


def is_quota_text(text: str) -> bool:
    low = (text or "").lower()
    return any(p in low for p in QUOTA_PHRASES)


def first_line(text: str) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()
    return ""


# ---------- 임시 폴더 ----------

@contextmanager
def workdir(cwd: Path | None) -> Iterator[Path]:
    """cwd를 주면 그대로, 아니면 빈 임시 폴더를 만들었다 지운다."""
    if cwd is not None:
        yield Path(cwd)
        return
    with tempfile.TemporaryDirectory(prefix="caretrace-llm-") as d:
        yield Path(d)


@contextmanager
def scratch() -> Iterator[Path]:
    """작업 폴더 밖에 스키마·출력 파일을 두는 임시 폴더."""
    with tempfile.TemporaryDirectory(prefix="caretrace-llm-aux-") as d:
        yield Path(d)


# ---------- 프로세스 ----------

def popen(cmd: list[str], cwd: Path) -> subprocess.Popen:
    kw: dict = {}
    if IS_WINDOWS:
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    return subprocess.Popen(
        cmd, cwd=str(cwd), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, shell=False, encoding="utf-8", errors="replace", **kw)


def kill_tree(proc: subprocess.Popen) -> None:
    """프로세스와 그 자식까지 끝낸다."""
    try:
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           capture_output=True, check=False)
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


def stream_run(cmd: list[str], stdin_text: str, cwd: Path, *,
               on_line: Callable[[str], object | None], deadline_s: float,
               exit_wait_s: float) -> tuple[object | None, str, int | None]:
    """표준 입력을 쓰고 닫은 뒤 표준 출력을 줄 단위로 읽는다.

    on_line이 None이 아닌 값을 돌려주면 그것이 결과다. 결과를 받으면 프로세스가
    exit_wait_s 안에 끝나기를 기다리고, 안 끝나면 자식까지 끝낸다.
    전체 마감(deadline_s)이 지나면 끝내고 LLMError("시간 초과").
    반환: (결과 또는 None, stderr, 종료 코드).
    """
    proc = popen(cmd, cwd)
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
            proc.stdin.write(stdin_text)
            proc.stdin.close()
        except Exception:
            pass

    threads = [threading.Thread(target=f, daemon=True) for f in (pump_out, pump_err, feed)]
    for t in threads:
        t.start()
    end = time.monotonic() + deadline_s
    result = None
    try:
        while True:
            left = end - time.monotonic()
            if left <= 0:
                kill_tree(proc)
                raise LLMError("시간 초과", "".join(err_buf))
            try:
                ln = lines.get(timeout=min(left, 0.5))
            except queue.Empty:
                continue
            if ln is None:
                break
            result = on_line(ln)
            if result is not None:
                break
        try:
            proc.wait(timeout=exit_wait_s if result is not None else max(1.0, end - time.monotonic()))
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            if result is None:
                raise LLMError("시간 초과", "".join(err_buf))
    finally:
        if proc.poll() is None:
            kill_tree(proc)
    threads[1].join(timeout=1)
    return result, "".join(err_buf), proc.returncode


def run_plain(cmd: list[str], stdin_text: str, cwd: Path, timeout_s: float
              ) -> tuple[str, str, int | None]:
    """한 번에 끝나는 CLI용. 마감이 지나면 자식까지 끝내고 LLMError("시간 초과")."""
    proc = popen(cmd, cwd)
    try:
        out, err = proc.communicate(stdin_text, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        raise LLMError("시간 초과")
    finally:
        if proc.poll() is None:
            kill_tree(proc)
    return out or "", err or "", proc.returncode


# ---------- 스키마 검사 ----------

def check_schema_output(data, schema: dict) -> bool:
    """dict이고 required 키가 모두 있는가. 값 검사는 하지 않는다."""
    if not isinstance(data, dict):
        return False
    return all(k in data for k in (schema.get("required") or []))


def call_checked(once: Callable[[], Result], schema: dict | None) -> Result:
    """스키마가 있으면 형식이 틀릴 때 한 번 더 부르고, 또 틀리면 BadOutput."""
    res = once()
    if schema is None:
        return res
    if check_schema_output(res.data, schema):
        return res
    res = once()
    if check_schema_output(res.data, schema):
        return res
    raise BadOutput("스키마 형식의 출력이 아님", res.raw or (res.text or ""))


def parse_json_text(text: str | None):
    """모델이 코드 울타리를 두른 JSON을 줘도 읽는다. 실패하면 None."""
    if text is None:
        return None
    s = text.strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:]
    try:
        return json.loads(s)
    except Exception:
        return None
