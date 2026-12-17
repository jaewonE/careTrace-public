"""아이 카드: 한 아이의 여러 달 관찰일지를 영역별 지금 모습·흥미·가정 정보로 요약한다. 단순한 문자열 치환만 한다.

자리 표시: {{AGE}} {{RECORDS}}
입력 기록(record): {"month": "2026-09", "observation": 관찰내용(글 또는 문장 목록), "areas": [{"code", "text"}], "note": 비고}
출력 형식: engine/prompts/card.schema.json
  {"areas": [{"area", "now", "months"}], "interests": [{"text", "months"}], "home": [{"text", "months"}]}
"""
import re

from .journal import PROMPTS

AREAS = ("신체운동·건강", "의사소통", "사회관계", "예술경험", "자연탐구")
NOW_MAX = 130   # 영역 문장 길이(자)


def records_text(records: list[dict]) -> str:
    """기록 → 프롬프트의 [관찰일지]. 달마다 관찰내용·해석·비고."""
    L = []
    for r in sorted(records, key=lambda r: r["month"]):
        obs = r["observation"] if isinstance(r["observation"], str) else "\n".join(f"- {s}" for s in r["observation"])
        L += [f"### {r['month']}", "관찰내용", obs.strip(), "해석 및 지도방안"]
        L += [f"- {a['code'].replace('|', ' > ')}: {a['text']}" for a in r.get("areas") or []]
        L += [f"비고: {r.get('note') or '(없음)'}", ""]
    return "\n".join(L).strip()


def render(age: str, records: list[dict], template: str | None = None, policy: str | None = None,
           style: str | None = None) -> str:
    from . import blocks
    tpl = blocks.fill(template if template is not None else (PROMPTS / "card.md").read_text(encoding="utf-8"), "card", policy, style)
    return tpl.replace("{{AGE}}", age).replace("{{RECORDS}}", records_text(records) or "(없음)")


def check(out: dict, records: list[dict]) -> list[str]:
    """형식 문제 목록(비면 통과). 근거 달이 입력에 있는가, 가정 정보는 비고가 있는 달에서만 왔는가."""
    bad = []
    months = {r["month"] for r in records}
    noted = {r["month"] for r in records if (r.get("note") or "").strip()}
    got = [a.get("area") for a in out.get("areas") or []]
    if got != list(AREAS):
        bad.append(f"영역이 {list(AREAS)} 순서가 아님: {got}")
    for a in out.get("areas") or []:
        now, ms = (a.get("now") or "").strip(), a.get("months") or []
        if ms and not now:
            bad.append(f"{a.get('area')}: 근거 달은 있는데 문장이 없음")
        if now and not ms and now != "기록 없음":
            bad.append(f"{a.get('area')}: 근거 달 없음")
        if len(now) > NOW_MAX:
            bad.append(f"{a.get('area')}: {len(now)}자")
    for kind in ("areas", "interests", "home"):
        for x in out.get(kind) or []:
            extra = set(x.get("months") or []) - months
            if extra:
                bad.append(f"{kind}: 입력에 없는 달 {sorted(extra)}")
    for h in out.get("home") or []:
        if not set(h.get("months") or []) <= noted:
            bad.append(f"가정 정보가 비고 없는 달에서 옴: {h.get('months')}")
    for s in [a.get("now", "") for a in out.get("areas") or []] + [x.get("text", "") for k in ("interests", "home") for x in out.get(k) or []]:
        if re.search(r"(니다|어요|아요|이다|한다|했다)[.!]?$", s.strip()):
            bad.append(f"명사형으로 맺지 않음: …{s.strip()[-12:]}")
    return bad


def text(out: dict) -> str:
    L = ["영역별 지금 모습"]
    for a in out.get("areas") or []:
        ms = ", ".join(m[5:].lstrip("0") + "월" for m in a.get("months") or [])
        L.append(f"- {a.get('area')}: {a.get('now') or '기록 없음'}" + (f" ({ms})" if ms else ""))
    for title, kind in (("이어지는 흥미", "interests"), ("가정에서 온 정보", "home")):
        items = [f"- {x.get('text')} ({', '.join(m[5:].lstrip('0') + '월' for m in x.get('months') or [])})"
                 for x in out.get(kind) or []]
        L += ["", title] + (items or ["- (없음)"])
    return "\n".join(L) + "\n"
