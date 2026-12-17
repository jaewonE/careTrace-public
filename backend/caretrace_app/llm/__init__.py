"""모델 호출 어댑터. `get("agy" | "codex" | "claude" | "fake")`."""
from __future__ import annotations

import shutil

from .base import BadOutput, LLM, LLMError, QuotaExceeded, Result

__all__ = ["BadOutput", "LLM", "LLMError", "QuotaExceeded", "Result", "find_exe", "get"]


def find_exe(name: str) -> str | None:
    """실행 파일의 전체 경로. shutil.which가 Windows의 PATHEXT(.cmd·.exe)도 본다."""
    return shutil.which(name)


def get(cli_name: str) -> LLM:
    if cli_name == "agy":
        from .agy import AgyLLM
        return AgyLLM()
    if cli_name == "codex":
        from .codex import CodexLLM
        return CodexLLM()
    if cli_name == "claude":
        from .claude import ClaudeLLM
        return ClaudeLLM()
    if cli_name == "fake":
        from .fake import FakeLLM
        return FakeLLM()
    raise ValueError(f"알 수 없는 CLI: {cli_name}")
