"""설정(`setting` 표: key, value JSON)."""

import copy
import re
from pathlib import Path

from ..hangul.styles import TAG_COLORS

from ..store.db import dumps, loads
from .errors import Invalid

CLIS = ("agy", "codex", "claude")
ROLES = ("task", "transcribe", "chat", "review")
DEFAULTS = {
    "models": {
        "task": {"cli": "agy", "model": "demo"},
        "transcribe": {"cli": "agy", "model": "demo"},
        "chat": {"cli": "claude", "model": "demo"},
        "review": {"cli": "claude", "model": "demo"},
    },
    "observation_scenes": 2,   # 관찰 일지 장면(경험) 수의 최대. 2026-11-15부터 1~2
    "policy_samples": 3,
    "center_name": "예시 어린이집",
    "teacher_name": "교사A",
    "export_dir": str(Path.home() / "Documents" / "CareTrace Demo"),   # 한글 내보내기 파일을 두는 폴더
    "export_ask": False,   # 켜면 내보낼 때마다 저장 위치를 고른다(화면이 파일을 받아 저장)
    "tag_colors": dict(TAG_COLORS),   # 보육 일지 `[태그]` 이름 → 한글 내보내기 색. 목록에 없는 태그는 검정
}

MAX_SCENES = 2
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def get_settings(conn) -> dict:
    out = copy.deepcopy(DEFAULTS)
    for row in conn.execute("SELECT key, value FROM setting"):
        if row["key"] not in DEFAULTS:
            continue
        value = loads(row["value"])
        if row["key"] == "models" and isinstance(value, dict):
            for role, cfg in value.items():
                if role in out["models"] and isinstance(cfg, dict):
                    out["models"][role].update({k: v for k, v in cfg.items() if k in ("cli", "model")})
        elif value is not None:
            out[row["key"]] = value
    if not isinstance(out["observation_scenes"], int) or not 1 <= out["observation_scenes"] <= MAX_SCENES:
        out["observation_scenes"] = MAX_SCENES   # 예전 기본값 3을 저장해 둔 경우
    return out


def check_tag_colors(value) -> dict:
    """태그 이름 → `#RRGGBB`. 이름은 대괄호·줄바꿈 없이 30자 이하."""
    if not isinstance(value, dict):
        raise Invalid("태그 색 형식이 올바르지 않습니다")
    out = {}
    for name, color in value.items():
        name = name.strip() if isinstance(name, str) else ""
        if not name or len(name) > 30 or any(c in name for c in "[]\n\r"):
            raise Invalid(f"태그 이름이 올바르지 않습니다: {name or '(빈 이름)'}")
        if name in out:
            raise Invalid(f"같은 태그가 두 번 있습니다: {name}")
        if not isinstance(color, str) or not _HEX.match(color.strip()):
            raise Invalid(f"{name}의 색은 #RRGGBB 형식이어야 합니다")
        out[name] = color.strip().upper()
    return out


def _count(name: str, value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
        raise Invalid(f"{name}은 1~5 사이의 정수여야 합니다")
    return value


def check_export_dir(value) -> str:
    """내보내기 폴더 글 검사. 문자열이고, 비지 않고, 절대 경로(또는 ~로 시작)여야 한다. 폴더는 내보낼 때 만든다."""
    if not isinstance(value, str):
        raise Invalid("내보내기 경로는 문자열이어야 합니다")
    value = value.strip()
    if not value:
        raise Invalid("내보내기 경로를 입력하세요")
    if len(value) > 500 or "\x00" in value or "\n" in value:
        raise Invalid("내보내기 경로가 올바르지 않습니다")
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise Invalid("내보내기 경로는 전체 경로(예: /example/export)로 입력하세요")
    if path.exists() and not path.is_dir():
        raise Invalid("내보내기 경로가 폴더가 아닙니다")
    return value


def update_settings(conn, patch) -> dict:
    """patch는 설정과 같은 모양의 일부. 깊은 병합 후 저장한다. 잘못된 것이 하나라도 있으면 아무것도 저장하지 않는다."""
    if not isinstance(patch, dict):
        raise Invalid("설정 형식이 올바르지 않습니다")
    unknown = set(patch) - set(DEFAULTS)
    if unknown:
        raise Invalid(f"알 수 없는 설정: {', '.join(sorted(unknown))}")
    cur = get_settings(conn)
    if "models" in patch:
        models = patch["models"]
        if not isinstance(models, dict):
            raise Invalid("models 형식이 올바르지 않습니다")
        for role, cfg in models.items():
            if role not in ROLES:
                raise Invalid(f"알 수 없는 모델 역할: {role}")
            if not isinstance(cfg, dict) or set(cfg) - {"cli", "model"}:
                raise Invalid(f"{role} 설정은 cli와 model만 쓸 수 있습니다")
            if "cli" in cfg and cfg["cli"] not in CLIS:
                raise Invalid(f"cli는 {', '.join(CLIS)} 중 하나여야 합니다")
            if "model" in cfg and (not isinstance(cfg["model"], str) or not cfg["model"].strip()):
                raise Invalid("모델 이름을 입력하세요")
            if "model" in cfg:
                cfg = {**cfg, "model": cfg["model"].strip()}
            cur["models"][role].update(cfg)
    if "observation_scenes" in patch:
        n = patch["observation_scenes"]
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MAX_SCENES:
            raise Invalid(f"observation_scenes는 1~{MAX_SCENES} 사이의 정수여야 합니다")
        cur["observation_scenes"] = n
    if "policy_samples" in patch:
        cur["policy_samples"] = _count("policy_samples", patch["policy_samples"])
    for key, label in (("center_name", "어린이집 이름"), ("teacher_name", "사용자 이름")):
        if key in patch:
            value = patch[key]
            if not isinstance(value, str):
                raise Invalid(f"{label}은 문자열이어야 합니다")
            value = value.strip()
            if not value:
                raise Invalid(f"{label}을 입력하세요")
            if len(value) > 40:
                raise Invalid(f"{label}은 40자 이하여야 합니다")
            cur[key] = value
    if "export_dir" in patch:
        cur["export_dir"] = check_export_dir(patch["export_dir"])
    if "export_ask" in patch:
        if not isinstance(patch["export_ask"], bool):
            raise Invalid("export_ask는 참·거짓이어야 합니다")
        cur["export_ask"] = patch["export_ask"]
    if "tag_colors" in patch:
        cur["tag_colors"] = check_tag_colors(patch["tag_colors"])
    for key, value in cur.items():
        conn.execute("INSERT INTO setting (key, value) VALUES (?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, dumps(value)))
    return cur
