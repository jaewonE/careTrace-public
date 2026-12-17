"""설정의 모델 배정에서 (어댑터, 모델 이름)을 고른다. 시험은 app.state.llm_factory에 가짜를 끼운다."""

from .. import llm
from .settings import ROLES, get_settings


def pick(app_state, conn, role: str):
    """role: task | transcribe | chat | review → (LLM, model)."""
    if role not in ROLES:
        raise ValueError(f"알 수 없는 모델 역할: {role}")
    cfg = get_settings(conn)["models"][role]
    factory = getattr(app_state, "llm_factory", None) or llm.get
    return factory(cfg["cli"]), cfg["model"]
