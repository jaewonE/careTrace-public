"""agy(Antigravity CLI) 어댑터."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .. import llm as _pkg
from .base import (LLMError, QuotaExceeded, Result, call_checked, first_line,
                   is_quota_text, run_plain, scratch, stream_run, workdir)

EXIT_WAIT_S = 3          # 결과 줄을 받은 뒤 프로세스가 끝나기를 기다리는 시간
DEADLINE_MARGIN_S = 30   # 전체 마감 = timeout_s + 이 값
USAGE_TIMEOUT_S = 30


def _exe() -> str:
    exe = _pkg.find_exe("agy")
    if not exe:
        raise LLMError("agy 실행 파일을 찾을 수 없음")
    return exe


def _raise_failure(error_text: str, stderr: str, raw: str, window_lookup: bool = True):
    combined = f"{error_text}\n{stderr}"
    if is_quota_text(combined):
        reset_at, window = (None, None)
        if window_lookup:
            try:
                reset_at, window = usage()
            except Exception:
                reset_at, window = None, None
        raise QuotaExceeded(first_line(error_text) or first_line(stderr) or "한도 초과",
                            raw or combined, reset_at, window)
    raise LLMError(first_line(error_text) or first_line(stderr) or "agy 실패", raw or combined)


class AgyLLM:
    name = "agy"

    def available(self) -> bool:
        return _pkg.find_exe("agy") is not None

    def run(self, prompt: str, *, model: str, schema: dict | None = None,
            cwd: Path | None = None, timeout_s: int = 300) -> Result:
        return call_checked(lambda: self._once(prompt, model, schema, cwd, timeout_s), schema)

    def _once(self, prompt, model, schema, cwd, timeout_s) -> Result:
        exe = _exe()
        t0 = time.monotonic()
        with workdir(cwd) as wd, scratch() as aux:
            cmd = [exe, "--print=", "--input-format", "stream-json",
                   "--output-format", "stream-json", "--model", model]
            if schema is not None:
                sf = aux / "schema.json"
                sf.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
                cmd += ["--json-schema", str(sf)]
            cmd += ["--print-timeout", f"{timeout_s}s"]
            stdin = json.dumps({"event": "user", "message": {"content": prompt}},
                               ensure_ascii=False) + "\n"

            def on_line(line: str):
                line = line.strip()
                if not line.startswith("{"):
                    return None
                try:
                    obj = json.loads(line)
                except Exception:
                    return None
                return obj if isinstance(obj, dict) and obj.get("event") == "result" else None

            found, stderr, _code = stream_run(
                cmd, stdin, wd, on_line=on_line,
                deadline_s=timeout_s + DEADLINE_MARGIN_S, exit_wait_s=EXIT_WAIT_S)
        raw = json.dumps(found, ensure_ascii=False) if found else ""
        if found is None:
            _raise_failure("", stderr, stderr)
        res = found.get("result") if isinstance(found.get("result"), dict) else {}
        if res.get("status") != "SUCCESS":
            err = res.get("error") or found.get("error") or ""
            if not isinstance(err, str):
                err = json.dumps(err, ensure_ascii=False)
            _raise_failure(err, stderr, raw)
        so = res.get("structured_output")
        return Result(text=res.get("response"), data=so if schema is not None else None,
                      cli="agy", model=model, usage=res.get("usage") or {},
                      duration_s=time.monotonic() - t0, raw=raw)


def usage_buckets() -> list[dict]:
    """`agy /usage`(모델을 부르지 않음)의 칸들. 실패하면 LLMError."""
    exe = _exe()
    buf: list[str] = []

    def on_line(line: str):
        buf.append(line)
        try:
            obj = json.loads("".join(buf))
        except Exception:
            return None
        return obj if isinstance(obj, dict) else None

    with workdir(None) as wd:
        found, stderr, _ = stream_run(
            [exe, "--print", "/usage", "--output-format", "json"], "", wd,
            on_line=on_line, deadline_s=USAGE_TIMEOUT_S, exit_wait_s=EXIT_WAIT_S)
    if not isinstance(found, dict):
        raise LLMError("usage 조회 실패", stderr)
    out = []
    data = (found.get("command") or {}).get("data") or {}
    for g in data.get("groups") or []:
        group = g.get("name") or g.get("group") or g.get("id")
        if isinstance(group, str) and group.strip().casefold() == "claude and gpt models":
            continue
        for b in g.get("buckets") or []:
            out.append({"group": group,
                        "window": b.get("window"),
                        "remaining_fraction": b.get("remaining_fraction"),
                        "reset_time": b.get("reset_time")})
    return out


def usage() -> tuple[str | None, str | None]:
    """남은 양이 가장 적은 칸의 (reset_time, window). 조회 실패면 (None, None)."""
    try:
        buckets = [b for b in usage_buckets()
                   if isinstance(b.get("remaining_fraction"), (int, float))]
    except Exception:
        return None, None
    if not buckets:
        return None, None
    low = min(buckets, key=lambda b: b["remaining_fraction"])
    return low.get("reset_time"), low.get("window")
