"""월 관찰일지: 프롬프트 채우기와 출력 검사. 단순한 문자열 치환만 한다(TS로 옮기기 쉽게).

자리 표시: {{AGE}} {{CURRICULUM}} {{AREAS}} {{OBSERVATION}} {{NOTE_MEMO}}
출력 형식: engine/prompts/observation.schema.json
  {"observation": [장면 문장…], "areas": [{"code": "영역|내용범주|내용", "text": 문단}], "note": 비고}
"""
import re

from .journal import PROMPTS, codes, curriculum_text

PLACEHOLDERS = ("{{AGE}}", "{{CURRICULUM}}", "{{AREAS}}", "{{OBSERVATION}}", "{{NOTE_MEMO}}")
LENGTH = (90, 170)   # 영역 문단 길이(자)
NONE = "(없음)"


def areas_text(areas: list[str]) -> str:
    """교사가 고른 영역 이름 목록 → 프롬프트 글. 비어 있으면 모델이 고른다."""
    return "\n".join(f"- {a}" for a in areas) if areas else "(교사가 고르지 않음: 관찰에 맞는 영역 3개를 고른다)"


def render(age: str, observation: str, areas: list[str] | None = None, note_memo: str = "",
           template: str | None = None, policy: str | None = None, style: str | None = None) -> str:
    from . import blocks
    tpl = blocks.fill(template if template is not None else (PROMPTS / "observation.md").read_text(encoding="utf-8"), "observation", policy, style)
    return (tpl.replace("{{AGE}}", age)
               .replace("{{CURRICULUM}}", curriculum_text(age))
               .replace("{{AREAS}}", areas_text(areas or []))
               .replace("{{OBSERVATION}}", observation.strip() or NONE)
               .replace("{{NOTE_MEMO}}", note_memo.strip() or NONE))


def check(out: dict, age: str, areas: list[str] | None = None, note_memo: str = "") -> list[str]:
    """형식 문제 목록(비면 통과). 내용의 옳고 그름은 보지 않는다."""
    bad, valid = [], set(codes(age))
    obs = out.get("observation") or []
    if not obs:
        bad.append("관찰내용 없음")
    got = out.get("areas") or []
    if len(got) != 3:
        bad.append(f"영역 {len(got)}개(3개여야 함)")
    for a in got:
        code = (a.get("code") or "").strip().rstrip(".")
        if code not in valid:
            bad.append(f"표준보육과정({age})에 없는 내용: {code}")
        n = len(a.get("text") or "")
        if not LENGTH[0] <= n <= LENGTH[1]:
            bad.append(f"길이 {n}자: {code.split('|')[-1]}")
    if areas and [a.get("code", "").split("|")[0] for a in got] != list(areas):
        bad.append(f"영역이 요청과 다름: {[a.get('code', '').split('|')[0] for a in got]}")
    if not note_memo.strip() and (out.get("note") or "").strip():
        bad.append("비고 메모가 없는데 비고를 씀")
    for s in obs + [a.get("text", "") for a in got] + [out.get("note") or ""]:
        for sent in re.split(r"(?<=[.!?])\s+", s.strip()):
            if re.search(r"(니다|어요|아요|해요|이다|한다|했다|었다)[.!]?[”\"]?$", sent) and not re.search(r"[“\"][^”\"]*$", sent):
                bad.append(f"명사형으로 맺지 않음: …{sent[-12:]}")
    return bad


def text(out: dict) -> str:
    """관찰일지 세 칸을 읽기 쉬운 글로."""
    L = ["관찰내용"] + [f"- {s}" for s in out.get("observation") or []] + ["", "해석 및 지도방안"]
    for a in out.get("areas") or []:
        L += [a.get("code", "").replace("|", " > "), a.get("text", ""), ""]
    L += ["비고", out.get("note") or ""]
    return "\n".join(L).strip() + "\n"
