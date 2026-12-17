"""맥락 추출: 하루의 기록(알림장 메모, 완성된 알림장, 일지용 추가 메모)에서 놀이와 장면을 뽑아 저장소에 넣는다.

    render() → 모델(JSON, prompts/context_extract.schema.json) → link() → store.save_extraction()

모델은 장면마다 who(반 정보의 아이 이름 / 반 전체 / 적힌 이름)와 written(기록에 적힌 이름 그대로)을 낸다.
아이와 연결할지는 코드가 정한다(link). 모델이 고른 이름은 다음 중 하나로 뒷받침될 때만 받아들이고, 아니면 '미확인'으로 둔다.
    - 적힌 이름이 그 아이의 부르는 이름과 같다(조사·성 차이는 허용: 달빛이는, 김달빛)
    - 적힌 이름이 보정 사전에서 그 아이 이름으로 고쳐진다(달빗이 → 달빛이)
    - 완성된 알림장에 그 아이의 `### 이름` 머리글이 있다(교사가 확정한 알림장)
잘못 연결(다른 아이의 기록이 쌓임)이 빠뜨림보다 나쁘므로, 애매하면 연결하지 않는다.
"""
import hashlib
import re
from datetime import date as Date
from pathlib import Path

from . import notice as notice_mod

CORE = Path(__file__).resolve().parent
PROMPT = CORE / "prompts" / "context_extract.md"
SCHEMA = CORE / "prompts" / "context_extract.schema.json"
CLASS_WORDS = ("반 전체", "반전체", "단체", "친구들", "")
PLACEHOLDERS = ("00", "○○", "OO", "oo")
NAMELESS = ("영아", "유아", "아이", "친구", "친구들")   # "한 영아", "어떤 친구": 이름이 아니므로 반 전체
PARTICLES = ("이에게", "에게", "이는", "이가", "이의", "이를", "이도", "이랑", "이와", "이한테", "는", "가", "의", "를", "도",
             "랑", "와", "아", "야", "이")


def render(day: Date, class_info: str | None, memo: str, notice: str, extra: str = "", template: str | None = None) -> str:
    tpl = PROMPT.read_text(encoding="utf-8") if template is None else template
    return (tpl.replace("{{DATE}}", notice_mod.format_date(day))
               .replace("{{CLASS}}", class_info or notice_mod.NO_CLASS)
               .replace("{{NOTICE}}", (notice or "").strip() or "(없음)")
               .replace("{{EXTRA}}", (extra or "").strip() or "(없음)")
               .replace("{{MEMO}}", (memo or "").strip() or "(없음)"))


def prompt_version(template: str | None = None) -> str:
    """프롬프트 글의 짧은 해시. 저장소의 '같은 추출인가' 판정에 쓴다(바뀌면 명령으로만 다시 추출)."""
    tpl = PROMPT.read_text(encoding="utf-8") if template is None else template
    return hashlib.sha256(tpl.encode()).hexdigest()[:10]


def headers(notice: str) -> list[str]:
    """완성된 알림장의 `### 이름` 머리글(단체 제외)."""
    return [h.strip() for h in re.findall(r"^###\s*(.+?)\s*$", notice or "", re.M) if h.strip() not in ("단체",)]


def header_children(notice: str, roster: dict[str, int], corrections: dict[str, str]) -> tuple[list[str], list[str]]:
    """알림장의 `### 이름` 머리글 → (명단의 부르는 이름들, 아이로 못 붙인 머리글 글). `### 단체`는 어느 쪽에도 넣지 않는다.
    머리글에서 '알림장'을 떼고 resolve()와 같은 규칙(조사·성 떼기, 보정 사전)으로 본다. 한 머리글이 여러 아이를 가리키면(달빛이와 구름이) 모두 붙는다."""
    names, unmatched = [], []
    for h in headers(notice):
        written = re.sub(r"알림장", "", h).strip()
        by_id = {i: c for c, i in roster.items()}
        found = [resolve(c, written, roster, corrections, []) for c in roster] if written else []
        hit = [by_id[cid] for kind, cid, _ in found if kind == "child"]   # 보정된 이름이면 그 아이(resolve가 돌려준 아이)로
        for c in hit:
            if c not in names:
                names.append(c)
        if not hit and h not in unmatched:
            unmatched.append(h)
    return names, unmatched


def bare(name: str) -> str:
    """'달빛이는' → '달빛', ' 별빛이 ' → '별빛'. 띄어쓰기와 뒤에 붙은 조사·호격을 뗀다."""
    n = re.sub(r"\s+", "", name or "")
    for p in PARTICLES:
        if n.endswith(p) and len(n) - len(p) >= 2:
            return n[: -len(p)]
    return n


def _fixed(name: str, corrections: dict[str, str]) -> str | None:
    for k in (name, bare(name), bare(name) + "이"):
        if k in corrections:
            return bare(corrections[k])
    return None


def resolve(who: str, written: str, roster: dict[str, int], corrections: dict[str, str], heads: list[str]):
    """장면의 대상을 정한다 → ("child", child_id, None) | ("class", None, None) | ("unresolved", None, 적힌 이름)."""
    who, written = (who or "").strip(), (written or "").strip()
    if who in CLASS_WORDS and not written:
        return "class", None, None
    if bare(who) not in roster and any(bare(x).endswith(n) or x.strip().endswith(n) for x in (who, written) if x for n in NAMELESS):
        return "class", None, None
    if bare(who) in PLACEHOLDERS or bare(written) in PLACEHOLDERS:
        return "unresolved", None, bare(written) or bare(who)
    w, h = bare(written), {bare(x) for x in heads}
    candidates = []
    if bare(who) in roster:
        candidates.append(bare(who))
    fw = _fixed(written, corrections) if written else None
    if fw in roster and fw not in candidates:
        candidates.append(fw)
    parts = [bare(x) for x in SEP.split(w) if x] or [w]                   # '달빛이와 별빛은' → 달빛, 별빛
    for c in candidates:
        same = any(p == c or (p.endswith(c) and len(p) - len(c) == 1) for p in parts)   # 달빛 / 김달빛
        fixed = any(_fixed(p, corrections) == c for p in parts)
        if same or fixed or (c in h and (not written or w in h)):
            return "child", roster[c], None
    if who in CLASS_WORDS:
        return "class", None, None
    return "unresolved", None, bare(written) or bare(who)


def link(out: dict, roster: dict[str, int], corrections: dict[str, str], notice: str) -> tuple[list[dict], list[dict], list[str]]:
    """모델 출력 → store.save_extraction 의 plays, observations. 고친 점은 notes로 돌려준다."""
    notes, plays, keys = [], [], {}
    for i, p in enumerate(out.get("plays") or [], 1):
        k = f"p{i}"
        keys.setdefault(str(p.get("key") or k), k)
        plays.append({"key": k, "name": (p.get("name") or "").strip() or "(이름 없음)", "setting": p.get("setting") or "실내",
                      "materials": [m.strip() for m in p.get("materials") or [] if m and m.strip()],
                      "support": (p.get("support") or "").strip(), "cause": (p.get("cause") or "").strip()})
    heads, obs, seen = headers(notice), [], set()
    for o in out.get("observations") or []:
        scene = (o.get("scene") or "").strip()
        if not scene:
            continue
        play = keys.get(str(o.get("play") or ""))
        kind = o.get("kind") if o.get("kind") in ("play", "routine", "home") else "play"
        if kind == "play" and not play:
            kind = "routine"
        if kind != "play":
            play = None
        for who, written in split_names(o.get("who", ""), o.get("written", ""), roster, corrections):
            subject, child_id, said = resolve(who, written, roster, corrections, heads)
            if subject == "unresolved":
                notes.append(f"이름 미확인: who={who!r} written={written!r}")
            item = {"subject": subject, "child_id": child_id, "said_name": said, "play": play, "kind": kind, "scene": scene}
            if (subject, child_id, said, play, scene) not in seen:
                seen.add((subject, child_id, said, play, scene))
                obs.append(item)
    return plays, obs, notes


SEP = re.compile(r"\s*(?:,|·|/|&|이랑|하고|와|과|랑)\s*")


def split_names(who: str, written: str, roster: dict[str, int], corrections: dict[str, str]) -> list[tuple[str, str]]:
    """'달빛과 별빛'처럼 한 장면에 아이 여럿을 묶어 낸 경우 아이마다 나눈다. 나눈 조각이 모두 명단의 이름일 때만."""
    def known(x):
        return bare(x) in roster or _fixed(x, corrections) in roster
    parts = [x for x in SEP.split((who or "").strip()) if x]
    if len(parts) < 2 or not all(known(x) for x in parts):
        return [(who, written)]
    wparts = [x for x in SEP.split((written or "").strip()) if x]
    return list(zip(parts, wparts if len(wparts) == len(parts) else [""] * len(parts)))
