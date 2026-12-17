"""codex exec 어댑터. 프롬프트는 표준 입력(`-`), 결과는 -o 파일."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .. import llm as _pkg
from .base import (LLMError, QuotaExceeded, Result, call_checked, first_line,
                   is_quota_text, parse_json_text, run_plain, scratch, workdir)


def strict_schema(node):
    """OpenAI 구조화 출력 규칙: 모든 object에 additionalProperties=false, 모든 속성을 required로.
    (codex가 이 규칙을 어긴 스키마를 400 오류로 거절하는 것을 실측함.) 복사본을 돌려준다."""
    if isinstance(node, list):
        return [strict_schema(x) for x in node]
    if not isinstance(node, dict):
        return node
    out = {k: strict_schema(v) if k in ("properties", "items", "anyOf", "oneOf", "allOf", "$defs", "definitions") else v
           for k, v in node.items()}
    if isinstance(out.get("properties"), dict):
        out["properties"] = {k: strict_schema(v) for k, v in out["properties"].items()}
        out["additionalProperties"] = False
        out["required"] = list(out["properties"].keys())
    for key in ("$defs", "definitions"):
        if isinstance(out.get(key), dict):
            out[key] = {k: strict_schema(v) for k, v in out[key].items()}
    return out


class CodexLLM:
    name = "codex"

    def available(self) -> bool:
        return _pkg.find_exe("codex") is not None

    def run(self, prompt: str, *, model: str, schema: dict | None = None,
            cwd: Path | None = None, timeout_s: int = 300) -> Result:
        return call_checked(lambda: self._once(prompt, model, schema, cwd, timeout_s), schema)

    def _once(self, prompt, model, schema, cwd, timeout_s) -> Result:
        exe = _pkg.find_exe("codex")
        if not exe:
            raise LLMError("codex 실행 파일을 찾을 수 없음")
        t0 = time.monotonic()
        with workdir(cwd) as wd, scratch() as aux:
            out_file = aux / "last.txt"
            cmd = [exe, "exec", "-m", model, "--skip-git-repo-check",
                   "--sandbox", "read-only", "--ephemeral"]
            if schema is not None:
                sf = aux / "schema.json"
                sf.write_text(json.dumps(strict_schema(schema), ensure_ascii=False), encoding="utf-8")
                cmd += ["--output-schema", str(sf)]
            cmd += ["-o", str(out_file), "-"]
            out, err, code = run_plain(cmd, prompt, wd, timeout_s + 30)
            last = out_file.read_text(encoding="utf-8", errors="replace") if out_file.exists() else ""
        combined = f"{out}\n{err}"
        if code != 0 or not last.strip():
            if is_quota_text(combined):
                raise QuotaExceeded(first_line(err) or first_line(out) or "한도 초과", combined)
            raise LLMError(first_line(err) or first_line(out) or "codex 실패", combined)
        data = parse_json_text(last) if schema is not None else None
        return Result(text=last.strip(), data=data, cli="codex", model=model,
                      usage={}, duration_s=time.monotonic() - t0, raw=last)
