"""모델 CLI 상태(있는지·버전)와 모델 이름 제안. 버전은 `--version`(5초 제한), 결과는 60초 기억한다."""

import subprocess
import threading
import time

from .. import llm

CLIS = ("agy", "codex", "claude")
TTL_S = 60
TIMEOUT_S = 5
# 화면의 모델 고르기 상자에 보이는 제안(고정 목록, 자유 입력도 된다)
MODELS = {cli: ["demo"] for cli in CLIS}
_cache: dict[str, tuple[str, float, dict]] = {}   # cli → (실행 파일 경로, 시각, 결과)
_lock = threading.Lock()


def _probe(cli: str, exe: str) -> dict:
    try:
        r = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=TIMEOUT_S, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"cli": cli, "found": True, "version": None, "error": "버전 확인 시간 초과"}
    except Exception as e:
        return {"cli": cli, "found": True, "version": None, "error": str(e) or type(e).__name__}
    text = next((ln.strip() for ln in (r.stdout or "").splitlines() + (r.stderr or "").splitlines() if ln.strip()), "")
    if r.returncode != 0:
        return {"cli": cli, "found": True, "version": None, "error": text or f"종료 코드 {r.returncode}"}
    return {"cli": cli, "found": True, "version": text or None, "error": None}


def status() -> dict:
    out = []
    for cli in CLIS:
        exe = llm.find_exe(cli)
        if not exe:
            out.append({"cli": cli, "found": False, "version": None, "error": None})
            continue
        with _lock:
            hit = _cache.get(cli)
        if hit and hit[0] == exe and time.monotonic() - hit[1] < TTL_S:
            out.append(hit[2])
            continue
        res = _probe(cli, exe)
        with _lock:
            _cache[cli] = (exe, time.monotonic(), res)
        out.append(res)
    return {"clis": out}


def clear_cache() -> None:
    with _lock:
        _cache.clear()


TEST_PROMPT = "# Demo / status"
TEST_TIMEOUT_S = 90


def pick_test_model(cli: str, assigned: dict) -> str:
    """시험에 쓸 모델: 설정에 이 CLI로 배정된 것 하나, 없으면 제안 첫 모델."""
    for role in ("task", "transcribe", "review", "chat"):
        cfg = assigned.get(role) or {}
        if cfg.get("cli") == cli and cfg.get("model"):
            return cfg["model"]
    return MODELS[cli][0]


def test_cli(factory, cli: str, model: str, cwd) -> dict:
    """한 줄 시험 호출. 실제 모델 사용량을 쓴다. 어떤 오류도 글로 돌려주고 예외로 터뜨리지 않는다."""
    out: dict = {"ok": False, "cli": cli, "model": model, "seconds": 0.0}
    t0 = time.monotonic()
    try:
        adapter = factory(cli)
        if not adapter.available():
            out["error"] = f"{cli}를 찾을 수 없습니다"
        else:
            res = adapter.run(TEST_PROMPT, model=model, schema=None, cwd=cwd, timeout_s=TEST_TIMEOUT_S)
            out["ok"] = True
            out["reply"] = (res.text or "").strip()[:200]
    except llm.QuotaExceeded as e:
        out["error"] = e.message or "한도를 넘었습니다"
        out["quota"] = {"reset_at": e.reset_at}
    except llm.LLMError as e:
        out["error"] = e.message or "호출에 실패했습니다"
    except Exception as e:   # 어떤 이유로든 500을 내지 않는다
        out["error"] = str(e) or type(e).__name__
    out["seconds"] = round(time.monotonic() - t0, 1)
    return out
