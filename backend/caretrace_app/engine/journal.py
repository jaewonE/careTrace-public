"""보육일지 프롬프트를 채우고, 모델 출력을 검사·조립한다.

작업 A (매일, 그날 알림장이 나온 뒤): render_daily() → 모델(JSON) → clean_tags() → check_day() → day_text()
작업 B (주 1회): render_weekly() → 모델(JSON) → check_week() → assemble_weekly() → week_html()
특별활동은 모델이 날짜별 머리표와 주간 요일을 고른다. 교사의 기대·놀잇감은 교사 입력을 우선하고, 비고는 교사만 쓴다.

"""
import json
import re
from copy import deepcopy
from datetime import date as Date
from pathlib import Path

CORE = Path(__file__).resolve().parent
PROMPTS = CORE / "prompts"
CURRICULUM = CORE / "curriculum" / "standard_2024.json"
WEEK = "월화수목금토일"

TAGS = ["바깥놀이", "대체놀이", "계획되지 않은 놀이", "안전", "비상대응", "소방대피훈련", "기본생활", "영양.건강",
        "그림책 놀이", "현장체험학습", "지역사회연계", "촉감 놀이", "요리 놀이", "생일잔치", "몸놀이", "소리놀이"]
META_WORDS = ["표준보육과정", "보육과정", "내용범주", "내용 범주", "개정안", "배움읽기", "배움 읽기", "인간상"]


# ---------- 개정안 ----------

def curriculum() -> dict:
    return json.loads(CURRICULUM.read_text(encoding="utf-8"))


def codes(age: str) -> list[str]:
    """'영역|내용범주|내용' 목록. 내용 끝의 마침표는 뺀다."""
    return [f"{a['name']}|{c['name']}|{x.rstrip('.')}"
            for a in curriculum()["ages"][age] for c in a["categories"] for x in c["contents"]]


def curriculum_text(age: str) -> str:
    """프롬프트에 넣을 표. 한 줄에 코드 하나."""
    return "\n".join(f"- {c}" for c in codes(age))


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s)


def banned_terms(age: str) -> dict:
    """본문에 나오면 안 되는 말. hard = 위반, soft = 내용 문장을 거의 그대로 옮긴 경우(경고)."""
    cur = curriculum()
    hard = set(META_WORDS) | set(cur["ideal_person"])
    soft = set()
    for a in cur["ages"][age]:
        hard.add(a["name"])
        if "·" in a["name"]:
            hard.add(a["name"].split("·")[0])  # '신체운동'. '건강'은 일반어라 넣지 않는다
        for c in a["categories"]:
            hard.add(c["name"])
            for x in c["contents"]:
                stem = _squash(x.rstrip("."))[:-2]  # 어미를 떼고 비교: '또래와함께놀이한다' → '또래와함께놀이'
                if len(stem) >= 6:
                    soft.add(stem)
    return {"hard": sorted(hard, key=len, reverse=True), "soft": sorted(soft)}


def find_banned(text: str, age: str) -> tuple[list[str], list[str]]:
    t = _squash(text)
    b = banned_terms(age)
    return [w for w in b["hard"] if _squash(w) in t], [w for w in b["soft"] if w in t]


# ---------- 날짜 ----------

def day_label(d: Date) -> str:
    """2026-10-15 → '10/15 (목)'"""
    return f"{d.month}/{d.day} ({WEEK[d.weekday()]})"


def format_date(d: Date) -> str:
    return f"{d.year}년 {d.month}월 {d.day}일 ({WEEK[d.weekday()]}요일)"


# ---------- 작업 A: 날짜별 ----------

def materials_text(materials: list[dict]) -> str:
    """일지 추가 맥락(선택) → 프롬프트 글. 재료: {"tag": 머리표 또는 None, "text": 글}. 없으면 '(없음)'."""
    out = []
    for i, m in enumerate(materials or [], 1):
        if not m.get("text", "").strip():
            continue
        head = f"[추가 맥락 {i}]" + (f" (머리표 지정: {m['tag']})" if m.get("tag") else "")
        out.append(f"{head}\n{m['text'].strip()}")
    return "\n\n".join(out) or "(없음)"


def render_daily(day: Date, age: str, notice: dict, materials: list[dict] | None = None, previous: str = "",
                 template: str | None = None, context: str = "", policy: str | None = None,
                 style: str | None = None) -> str:
    """날짜별 일지 프롬프트. 기본 입력은 그날의 알림장이다.

    notice: {"memo": 교사가 알림장을 위해 쓴 메모, "text": 완성된 알림장(교사가 고친 최종본)}
    materials: 일지만을 위한 추가 맥락(계획안 발문, [안전]·[기본생활] 메모 등). 없을 수 있다.
    context: 맥락 저장소의 오늘 장면·지난 기록(journal_store.daily_context). {{CONTEXT}} 자리가 있는 프롬프트만 쓴다.
    policy, style: 어린이집 정책·교사 문체 블록(blocks.py). None이면 기본 블록.
    """
    from . import blocks
    tpl = blocks.fill((PROMPTS / "journal_daily.md").read_text(encoding="utf-8") if template is None else template, "journal_daily", policy, style)
    return (tpl.replace("{{DATE}}", format_date(day))
               .replace("{{AGE}}", age)
               .replace("{{CURRICULUM}}", curriculum_text(age))
               .replace("{{TAGS}}", ", ".join(TAGS))
               .replace("{{PREVIOUS}}", previous.strip() or "(없음)")
               .replace("{{CONTEXT}}", context.strip() or "(없음)")
               .replace("{{NOTICE_MEMO}}", (notice.get("memo") or "").strip() or "(없음)")
               .replace("{{NOTICE}}", (notice.get("text") or "").strip() or "(없음)")
               .replace("{{INPUT}}", materials_text(materials or [])))


def clean_tags(out, extra_tags=()):
    """복사본과 지운 (1부터 세는 문단 번호, 원래 머리표) 목록. 공백·철자·동의어는 보정하지 않는다."""
    cleaned, removed = deepcopy(out), []
    allowed = [*TAGS, *extra_tags]
    for i, p in enumerate((cleaned or {}).get("paragraphs") or [], 1):
        tag = p.get("tag")
        if tag and tag not in allowed:
            removed.append((i, tag))
            p["tag"] = ""
    return cleaned, removed


def check_day(out: dict, age: str, extra_tags: tuple = ()) -> list[str]:
    """모델 출력 {"paragraphs": [{"tag", "curriculum", "text"}]} 검사. 위반 목록(빈 목록 = 통과)."""
    issues = []
    paras = out.get("paragraphs") if isinstance(out, dict) else None
    if not paras:
        return ["문단 없음"]
    valid = set(codes(age))
    areas = {a["name"] for a in curriculum()["ages"][age]} | {"신체운동"}
    seen = {}  # 같은 날 두 문단이 같은 개정안 내용을 쓰면 안 된다(같은 놀이라도 관점이 달라야 함)
    for i, p in enumerate(paras, 1):
        tag, code, text = p.get("tag") or None, p.get("curriculum") or "", (p.get("text") or "").strip()
        if code and code.rstrip(".") in seen:
            issues.append(f"{i}번 문단 개정안 내용이 {seen[code.rstrip('.')]}번 문단과 같음")
        seen.setdefault(code.rstrip("."), i)
        if not text:
            issues.append(f"{i}번 문단 본문 없음")
        if tag in areas:
            issues.append(f"{i}번 문단 머리표가 영역명 '{tag}'")
        if code.rstrip(".") not in valid:
            issues.append(f"{i}번 문단 개정안 코드 '{code}' 가 {age} 표에 없음")
        hard, _ = find_banned(text, age)
        if hard:
            issues.append(f"{i}번 문단 금지어 {hard}")
        if re.match(r"^\s*\[", text):
            issues.append(f"{i}번 문단 본문이 머리표로 시작(머리표는 tag에)")
    return issues


def day_text(out: dict) -> str:
    """정리·검사한 문단을 일지 칸 글로 잇는다. 특별활동 문단도 모델 출력 그대로 쓴다."""
    lines = [(f"[{p['tag']}] " if p.get("tag") else "") + p["text"].strip() for p in out["paragraphs"]]
    return "\n".join(lines)


# ---------- 작업 B: 주간 ----------

def render_weekly(week: str, next_theme: str, days: str, expectation: str = "", toys=(), previous_plan: str = "",
                  template: str | None = None, context: str = "", policy: str | None = None,
                  style: str | None = None) -> str:
    """다음 주 주제·교사 입력·지난주 계획·날짜별 일지·저장소 맥락을 넣는다. 입력 글자는 바꾸지 않는다."""
    from . import blocks
    tpl = blocks.fill((PROMPTS / "journal_weekly.md").read_text(encoding="utf-8") if template is None else template, "journal_weekly", policy, style)
    values = {"WEEK": week, "NEXT_THEME": next_theme or "(없음)", "EXPECTATION": expectation or "(없음)",
              "TOYS": ", ".join(toys or []) or "(없음)", "PREVIOUS_PLAN": previous_plan or "(없음)",
              "DAYS": days, "CONTEXT": context or "(없음)"}
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values.get(m[1], m[0]), tpl)


def check_week(out: dict, age: str = "2세") -> list[str]:
    """기대·다음 주 계획의 문장과 금지어 검사. 교사가 기대를 줬으면 모델 기대는 비어도 된다."""
    issues = []
    exp, plan = (out.get("expectation") or "").strip(), (out.get("next_plan") or "").strip()
    if exp and len([s for s in re.split(r"[.!?]+", exp) if s.strip()]) != 1:
        issues.append("교사의 기대가 한 문장이 아님")
    if not plan:
        issues.append("다음 주 계획 없음")
    for name, t in [("교사의 기대", exp), ("다음 주 계획", plan)]:
        hard, _ = find_banned(t, age)
        if hard:
            issues.append(f"{name} 금지어 {hard}")
    return issues


ACTIVITIES = {"몸놀이": "몸놀이 체육활동", "소리놀이": "소리놀이 음악활동"}


def clean_special(items):
    """월~금 요일 한 글자와 보기의 특별활동 이름만 남기고, 중복을 빼고 요일 순으로 정리한다."""
    pairs = {(x.get("weekday"), x.get("name")) for x in items or [] if isinstance(x, dict)
             and x.get("weekday") in tuple(WEEK[:5]) and x.get("name") in TAGS and x.get("name") in ACTIVITIES}
    return [{"weekday": day, "name": name} for day, name in sorted(pairs, key=lambda p: (WEEK.index(p[0]), p[1]))]


def special_text(items):
    items = clean_special(items)
    return "-" + " / ".join(f"{x['weekday']}요일 : {ACTIVITIES[x['name']]}" for x in items) if items else ""


def assemble_weekly(out: dict, expectation: str = "", toys=()) -> dict:
    """교사 기대·놀잇감 우선. 모델 놀잇감은 공백을 뺀 이름이 서로 포함되면 같은 것으로 본다."""
    names = list(dict.fromkeys(toys or []))
    for name in out.get("toys") or []:
        compact = _squash(name)
        if name.strip() and not any(compact and _squash(old) and
                                   (compact in _squash(old) or _squash(old) in compact) for old in names):
            names.append(name)
    return {"expectation": expectation or out.get("expectation", ""), "special": clean_special(out.get("special")),
            "special_text": special_text(out.get("special")), "toys": names, "next_plan": out.get("next_plan", "")}


ROUTINE = "예시 일과 · 등원, 간식, 휴식"
PLAY = "놀이 예시 · 블록으로 다리 만들기<br>"


def week_html(start: Date, end: Date, expectation: str, toys: str, days: list[dict], next_plan: str,
              special: str = "", note: str = "") -> str:
    """주간 표 조립. days: [{"date": Date, "text": 일지 칸 글, "notes": 특이사항}] (공휴일은 text에 이름만)."""
    br = lambda s: (s or "").strip().replace("\n", "<br>")
    rows = [
        "<table>",
        f"<tr><th>교사의 기대</th><th>{expectation}</th><th>{start:%Y. %m. %d.} ~ {end:%Y. %m. %d.}</th></tr>".replace(". 0", ". "),
        "<tr><td>활동명</td><td>내용 및 시간</td><td>놀잇감</td></tr>",
        f"<tr><td>일상생활</td><td>{ROUTINE}</td><td rowspan=\"2\">{br(toys)}</td></tr>",
        f"<tr><td>놀이 </td><td>{PLAY}{br(special)}</td></tr>",
        "<tr><td>날 짜</td><td>놀이 평가 및 다음날 지원계획</td><td> 반 운영 특이사항 </td></tr>",
    ]
    for d in days:
        rows.append(f"<tr><td>{day_label(d['date'])}</td><td>{br(d['text'])}</td><td>{br(d.get('notes'))}</td></tr>")
    rows += [f"<tr><td>다음 주 예상 놀이 및 지원계획</td><td colspan=\"2\">{next_plan}</td></tr>",
             f"<tr><td>비고</td><td colspan=\"2\">{br(note)}</td></tr>", "</table>"]
    return "\n".join(rows)
