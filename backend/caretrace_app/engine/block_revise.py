"""블록 고치기: 교사(또는 원)의 말 → 고친 블록. 단순한 문자열 치환만 한다.

자리 표시: {{DOC}} {{KIND}} {{BLOCK}} {{OTHER}} {{REQUEST}}
출력 형식: engine/prompts/block_revise.schema.json
  {"change": 블록을 바꾸는가, "block": 새 블록 전체(안 바꾸면 지금 블록 그대로), "explanation": 교사에게 보여 줄 설명}
교사가 고친 블록은 평가 없이 바로 쓰인다. 그래서 쓰기 전에 check()로 형식과 금지어를 본다.
"""
from . import blocks
from .journal import PROMPTS

DOC_NAMES = {"notice": "알림장", "journal_daily": "보육일지 (날짜별)", "journal_weekly": "보육일지 (주간)",
             "observation": "월 관찰일지", "card": "아이 카드"}
KIND_NAMES = {"policy": "어린이집 방침 (원 전체에 적용: 문서에 무엇을 넣고 뺄지, 구성과 순서)",
              "style": "교사 문체 (이 교사에게만 적용: 말투, 마침말, 길이, 표현)"}
EMPTY = "(비어 있음: 기본 규칙만 씀)"


def render(doc: str, kind: str, current: str, request: str, other: str | None = None,
           template: str | None = None) -> str:
    """other: 같은 문서의 다른 블록(읽기만). None이면 기본 블록."""
    tpl = template if template is not None else (PROMPTS / "block_revise.md").read_text(encoding="utf-8")
    other_kind = "style" if kind == "policy" else "policy"
    other = blocks.default(doc, other_kind) if other is None else other
    return (tpl.replace("{{DOC}}", DOC_NAMES[doc])
               .replace("{{KIND}}", KIND_NAMES[kind])
               .replace("{{OTHER}}", f"{KIND_NAMES[other_kind]}\n{other.strip() or EMPTY}")
               .replace("{{BLOCK}}", current.strip() or EMPTY)
               .replace("{{REQUEST}}", request.strip()))


def normalize(out: dict, current: str) -> dict:
    """바꾸지 않으면 블록은 지금 블록 그대로(모델이 무엇을 적었든). 빈 블록 자리 표시 글은 빈 블록으로."""
    out = dict(out)
    if not out.get("change"):
        out["block"] = current
    elif (out.get("block") or "").strip() == EMPTY:
        out["block"] = ""
    return out


def check(out: dict, doc: str, kind: str, current: str) -> list[str]:
    """문제 목록(비면 바로 쓸 수 있음). normalize() 다음에 부른다."""
    bad = []
    body = out.get("block") or ""
    if out.get("change") and body.strip() == current.strip():
        bad.append("바꾼다면서 블록이 같음")
    if not (out.get("explanation") or "").strip():
        bad.append("설명 없음")
    return bad + blocks.check_block(doc, kind, body)


def revise(doc: str, kind: str, current: str, request: str, llm, other: str | None = None,
           template: str | None = None, schema: dict | None = None) -> dict:
    """→ {"prompt", "output"(드라이런이면 None), "problems"}"""
    import json
    prompt = render(doc, kind, current, request, other, template)
    schema = schema or json.loads((PROMPTS / "block_revise.schema.json").read_text(encoding="utf-8"))
    out = llm(prompt, schema)
    if out is None:
        return {"prompt": prompt, "output": None, "problems": []}
    out = normalize(out, current)
    return {"prompt": prompt, "output": out, "problems": check(out, doc, kind, current)}
