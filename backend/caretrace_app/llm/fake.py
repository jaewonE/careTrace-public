"""시험용 가짜 어댑터."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .base import LLMError, Result, call_checked


class FakeLLM:
    """FakeLLM(responses).

    responses:
      - list: 호출 순서대로 하나씩(다 쓰면 마지막 것을 되풀이하지 않고 LLMError).
      - dict: {표지 글: 답}. 프롬프트에 표지 글이 들어 있으면 그 답(먼저 적힌 것 우선).
    답: dict(스키마 출력) / str(글) / 예외 인스턴스(raise) / callable(prompt) -> 위 중 하나.
    `Quota(...)`처럼 QuotaExceeded를 넣으면 한도 초과를 흉내 낸다.
    받은 호출은 `calls`에 {prompt, model, schema, cwd, timeout_s}로 쌓는다.
    """
    name = "fake"

    def __init__(self, responses=None, *, is_available: bool = True):
        self.responses = responses if responses is not None else []
        self.calls: list[dict] = []
        self._i = 0
        self._ok = is_available

    def available(self) -> bool:
        return self._ok

    def _pick(self, prompt: str):
        if isinstance(self.responses, dict):
            for marker, ans in self.responses.items():
                if marker in prompt:
                    return ans
            raise LLMError("FakeLLM: 맞는 표지 글이 없음", prompt[:200])
        if self._i >= len(self.responses):
            raise LLMError("FakeLLM: 준비한 답이 모자람", prompt[:200])
        ans = self.responses[self._i]
        self._i += 1
        return ans

    def run(self, prompt: str, *, model: str, schema: dict | None = None,
            cwd: Path | None = None, timeout_s: int = 300) -> Result:
        def once() -> Result:
            self.calls.append({"prompt": prompt, "model": model, "schema": schema,
                               "cwd": cwd, "timeout_s": timeout_s})
            ans = self._pick(prompt)
            if callable(ans):
                ans = ans(prompt)
            if isinstance(ans, BaseException):
                raise ans
            if isinstance(ans, dict):
                return Result(text=None if schema else json.dumps(ans, ensure_ascii=False),
                              data=ans if schema else None, cli="fake", model=model,
                              raw=json.dumps(ans, ensure_ascii=False))
            return Result(text=str(ans), data=None, cli="fake", model=model, raw=str(ans))
        return call_checked(once, schema)
