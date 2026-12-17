"""claude -p 어댑터. 한 번 묻고 끝나는 호출용(채팅·세션 아님)."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .. import llm as _pkg
from .base import (LLMError, QuotaExceeded, Result, call_checked, first_line,
                   is_quota_text, parse_json_text, run_plain, workdir)

SCHEMA_IN_PROMPT = "\n\nJSON Schema\n"


def cli_model_args(name: str) -> list[str]:
    """전체 이름만 모델 ID와 추론 수준으로 나눈다. 별칭·자유 입력은 그대로 넘긴다."""
    match = re.fullmatch(r"(opus|sonnet|haiku|fable)-([0-9]+\.[0-9]+)(?:-(low|medium|high|xhigh|max))?", name)
    if not match:
        return ["--model", name]
    family, version, effort = match.groups()
    args = ["--model", f"claude-{family}-{version.replace('.', '-')}"]
    if effort:
        args += ["--effort", effort]
    return args


def is_shim(exe: str) -> bool:
    """Windows의 .cmd·.bat 껍데기. 인자가 cmd.exe를 거치며 따옴표·특수 문자가 깨질 수 있다."""
    return exe.lower().endswith((".cmd", ".bat"))


class ClaudeLLM:
    name = "claude"

    def available(self) -> bool:
        return _pkg.find_exe("claude") is not None

    def run(self, prompt: str, *, model: str, schema: dict | None = None,
            cwd: Path | None = None, timeout_s: int = 300) -> Result:
        return call_checked(lambda: self._once(prompt, model, schema, cwd, timeout_s), schema)

    def _once(self, prompt, model, schema, cwd, timeout_s) -> Result:
        exe = _pkg.find_exe("claude")
        if not exe:
            raise LLMError("claude 실행 파일을 찾을 수 없음")
        t0 = time.monotonic()
        cmd = [exe, "-p", *cli_model_args(model), "--output-format", "json",
               "--setting-sources", "", "--strict-mcp-config", "--tools", ""]
        # 스키마는 보통 인자로 넘긴다. .cmd 껍데기면 JSON 인자가 깨질 수 있어 프롬프트 끝에 붙이고 글에서 읽는다
        in_prompt = schema is not None and is_shim(exe)
        if in_prompt:
            prompt = prompt + SCHEMA_IN_PROMPT + json.dumps(schema, ensure_ascii=False)
        elif schema is not None:
            cmd += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
        with workdir(cwd) as wd:
            out, err, code = run_plain(cmd, prompt, wd, timeout_s + 30)
        combined = f"{out}\n{err}"
        obj = None
        try:
            obj = json.loads(out)
        except Exception:
            pass
        if not isinstance(obj, dict):
            if is_quota_text(combined):
                raise QuotaExceeded(first_line(err) or first_line(out) or "한도 초과", combined)
            raise LLMError(first_line(err) or first_line(out) or "claude 출력을 읽을 수 없음", combined)
        if obj.get("is_error") or code not in (0, None):
            msg = obj.get("result") if isinstance(obj.get("result"), str) else ""
            if is_quota_text(f"{msg}\n{combined}"):
                raise QuotaExceeded(first_line(msg) or "한도 초과", out)
            raise LLMError(first_line(msg) or first_line(err) or "claude 실패", out)
        so = obj.get("structured_output")
        if in_prompt and so is None:
            so = parse_json_text(obj.get("result") if isinstance(obj.get("result"), str) else None)
        return Result(text=obj.get("result") if isinstance(obj.get("result"), str) else None,
                      data=so if schema is not None else None, cli="claude", model=model,
                      usage=obj.get("usage") or {}, duration_s=time.monotonic() - t0,
                      raw=out)
