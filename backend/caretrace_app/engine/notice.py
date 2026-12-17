"""알림장 프롬프트를 채운다.

자리 표시: {{DATE}} 날짜, {{INPUT}} 교사 메모, {{CLASS}} 반 정보(class_text()가 만든 글).
"""
from datetime import date as Date
from pathlib import Path

PROMPT = Path(__file__).resolve().parent / "prompts" / "notice.md"
WEEK = "월화수목금토일"
NO_CLASS = "(반 정보 없음)"


def format_date(d: Date) -> str:
    """2026-10-16 → '2026년 10월 16일 (금요일)'. 프롬프트의 금요일 주말 인사 규칙이 요일을 본다."""
    return f"{d.year}년 {d.month}월 {d.day}일 ({WEEK[d.weekday()]}요일)"


def class_text(profile: dict) -> str:
    """반 정보 → 프롬프트의 "반 정보" 목록. profile은 store.class_profile()의 결과(또는 같은 모양의 dict).

    {"name": "예시반", "children": ["별빛", ...], "activities": [{"name", "desc", "kind": "special"|"regular"}],
     "corrections": [["몸놀이", ["몬놀이", "봄놀이"]], ...]}   # [바른 말, [잘못 인식된 말들]]
    빈 항목의 줄은 쓰지 않는다.
    """
    def acts(kind):
        return ", ".join(f"{a['name']}({a['desc']})" if a.get("desc") else a["name"]
                         for a in profile.get("activities", []) if a.get("kind") == kind)
    lines = [("반", profile.get("name", "")),
             ("아이 이름", ", ".join(profile.get("children", []))),
             ("특별활동", acts("special")),
             ("그 밖의 정기 활동", acts("regular")),
             ("자주 나오는 음성 입력 오타", " / ".join(f"{'·'.join(wrongs)} → {right}"
                                              for right, wrongs in profile.get("corrections", [])))]
    return "\n".join(f"- {k}: {v}" for k, v in lines if v) or NO_CLASS


def render(memo: str, day: Date, template: str | None = None, class_info: str | None = None,
           policy: str | None = None, style: str | None = None) -> str:
    """교사 메모와 날짜, 반 정보로 프롬프트를 완성한다. template을 주면 그 프롬프트를 쓴다.
    class_info는 class_text()의 결과. 없으면 '(반 정보 없음)'."""
    from . import blocks
    tpl = blocks.fill(PROMPT.read_text(encoding="utf-8") if template is None else template, "notice", policy, style)
    return (tpl.replace("{{DATE}}", format_date(day))
               .replace("{{CLASS}}", class_info or NO_CLASS)
               .replace("{{INPUT}}", memo))
