"""모델 출력 → 교사가 원본 표에 옮겨 쓰는 문서 요소. 가져오기·생성·미리보기가 같이 쓴다."""

EXPECTATION_KEY = "교사의 기대"
SPECIAL_KEY = "놀이 및 특별활동"
TOYS_KEY = "놀잇감"
NEXT_PLAN_KEY = "다음 주 예상 놀이 및 지원계획"
NOTE_KEY = "비고"   # 교사가 고치는 입력 칸. 모델에 넣지도 모델이 쓰지도 않는다(2026-11-14)
DEFAULT_NOTE = "예시 · 다음 주 놀이에 필요한 재료를 확인합니다."


def week_elements(out: dict) -> list[tuple[str, str]]:
    """조립한 주간 출력 → 원본 표의 네 칸. 새 칸이 없는 옛 출력도 읽는다. 비고는 교사 입력이다."""
    values = ((EXPECTATION_KEY, out.get("expectation")), (SPECIAL_KEY, out.get("special_text")),
              (TOYS_KEY, ", ".join(out.get("toys") or [])), (NEXT_PLAN_KEY, out.get("next_plan")))
    return [(key, text) for key, value in values if (text := (value or "").strip())]
