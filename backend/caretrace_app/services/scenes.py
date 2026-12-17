"""월 관찰일지의 장면 고르기. 모델을 부르지 않고 규칙으로만 점수를 매겨 고른다.

순수 함수만 둔다(DB 행을 읽은 값을 받는다). 점수는 아래 상수만 고치면 바뀐다.

입력
- cands: 그 달 그 아이의 관찰 중 play·routine. 각 {"id", "date", "kind", "play_id", "play_name", "setting", "scene"}
- links: 날짜별 일지(journal_day) 해석. 각 {"change": first|extended|None, "area": 영역 이름|None,
         "current": [근거 관찰 id], "compared": [비교한 관찰 id]}
- followed: 이어진 놀이(follow_up)가 있는 놀이 id 집합
- peers: 같은 텀의 다른 아이 부르는 이름
"""

# ---------- 점수 (조정은 여기만) ----------
NOTED, FIRST, EXTENDED, CONTINUED = 3, 2, 2, 2     # 일지에서 주목 / 처음 / 넓어짐 / 이어진 흥미
QUOTE, PEER, DETAILED, PLAY = 1, 1, 1, 2           # 아이의 말 / 또래 / 구체적 / 놀이 장면(일상보다 앞서게 2)
SHORT = -2                                         # 짧은 기록
DETAILED_LEN = (40, 200)
SHORT_BELOW = 20
CONTINUED_DAYS = 2                                 # 같은 놀이가 이만큼 날에 나오면 "이어진 흥미"
QUOTE_MARKS = ("“", "”", '"')
QUOTE_WORD = "라고"
# ---------- 벌점 (이미 고른 장면마다 남은 후보에) ----------
SAME_DAY, SAME_PLAY, SAME_AREA = -2, -3, -1
# ---------- 기록이 적음 ----------
MIN_SCENES, MIN_DAYS = 2, 2
MAX_PICKS = 2   # 2026-11-15부터 최대 두 장면

R_NOTED, R_FIRST, R_EXTENDED, R_CONTINUED = "일지에서 주목한 장면", "처음 보인 모습", "놀이가 넓어짐", "이어진 흥미"
R_QUOTE, R_PEER, R_DETAILED, R_SHORT, R_PLAY = "아이의 말", "또래와의 상호작용", "구체적인 장면", "짧은 기록", "놀이 장면"
P_SAME_DAY, P_SAME_PLAY, P_SAME_AREA = "같은 날", "같은 놀이", "다룬 영역"


def number(cands: list[dict]) -> list[dict]:
    """(날짜, id) 순서로 번호 n(1부터)을 붙인 사본."""
    return [{**c, "n": n} for n, c in enumerate(sorted(cands, key=lambda c: (c["date"], c["id"])), 1)]


def where_of(c: dict) -> str:
    """'놀이 이름 · 장소', 놀이가 없으면 '일상'."""
    if not c.get("play_name"):
        return "일상"
    return f"{c['play_name']} · {c['setting']}" if c.get("setting") else c["play_name"]


def type_of(c: dict) -> str:
    """장면의 유형(화면의 후보 줄): 일상은 '일상생활', 놀이는 장소(실내 → '실내놀이'). 장소가 없으면 '놀이'."""
    if c.get("kind") == "routine" or not c.get("play_name"):
        return "일상생활"
    setting = (c.get("setting") or "").strip()
    return "실내놀이" if setting in ("실내", "실내놀이") else setting or "놀이"


def score_one(c: dict, links: list[dict], days_by_play: dict[str, int], followed: set[int],
              peers: list[str]) -> tuple[int, list[str]]:
    """벌점 전 점수와 이유(표의 순서)."""
    mine = [k for k in links if c["id"] in k["current"] or c["id"] in k["compared"]]
    now = [k for k in links if c["id"] in k["current"]]     # 변화는 지금 장면에 붙는다
    score, why = 0, []

    def add(points: int, reason: str) -> None:
        nonlocal score
        score += points
        why.append(reason)

    if mine:
        add(NOTED, R_NOTED)
    if any(k["change"] == "first" for k in now):
        add(FIRST, R_FIRST)
    if any(k["change"] == "extended" for k in now):
        add(EXTENDED, R_EXTENDED)
    name = c.get("play_name")
    if (name and days_by_play.get(name, 0) >= CONTINUED_DAYS) or (c.get("play_id") in followed):
        add(CONTINUED, R_CONTINUED)
    text = c["scene"]
    if any(m in text for m in QUOTE_MARKS) or QUOTE_WORD in text:
        add(QUOTE, R_QUOTE)
    if any(p and p in text for p in peers):
        add(PEER, R_PEER)
    n = len(text.strip())
    if DETAILED_LEN[0] <= n <= DETAILED_LEN[1]:
        add(DETAILED, R_DETAILED)
    elif n < SHORT_BELOW:
        add(SHORT, R_SHORT)
    if c["kind"] == "play":
        add(PLAY, R_PLAY)
    return score, why


def _pairs(links: list[dict]) -> set[tuple[int, int]]:
    """변화가 보이는 짝(넓어짐 해석의 지금 장면 ↔ 비교한 장면). 어느 쪽을 먼저 골라도 벌점이 없다."""
    out = set()
    for k in links:
        if k["change"] == "extended":
            for a in k["current"]:
                for b in k["compared"]:
                    out |= {(a, b), (b, a)}
    return out


def _penalty(c: dict, chosen: list[dict], info: dict, pairs: set) -> tuple[int, list[dict]]:
    total, log = 0, []
    for p in chosen:
        if (c["id"], p["id"]) in pairs:
            continue
        found = []
        if c["date"] == p["date"]:
            found.append((SAME_DAY, P_SAME_DAY))
        if c.get("play_name") and c["play_name"] == p.get("play_name"):
            found.append((SAME_PLAY, P_SAME_PLAY))
        if info[c["id"]]["areas"] & info[p["id"]]["areas"]:
            found.append((SAME_AREA, P_SAME_AREA))
        for pts, reason in found:
            total += pts
            log.append({"by": p["id"], "reason": reason, "points": pts})
    return total, log


def select(cands: list[dict], links: list[dict], followed: set[int], peers: list[str], n: int) -> dict:
    """후보 점수 매기기 + 자동 고르기.
    → {"candidates": 점수순(점수, 날짜, id 내림차순) [{id, n, date, kind, where, scene, score, reasons, auto}],
       "auto_ids": 고른 순서, "few_reason": 기록이 적을 때만 글, "pick_log": 고른 순서·벌점}"""
    rows = number(cands)
    days_by_play: dict[str, set] = {}
    for c in rows:
        if c.get("play_name"):
            days_by_play.setdefault(c["play_name"], set()).add(c["date"])
    counts = {k: len(v) for k, v in days_by_play.items()}
    info = {}
    for c in rows:
        score, why = score_one(c, links, counts, followed, peers)
        areas = {k["area"] for k in links if k.get("area") and (c["id"] in k["current"] or c["id"] in k["compared"])}
        info[c["id"]] = {"score": score, "reasons": why, "areas": areas}
    pairs = _pairs(links)

    def adjusted(c, chosen):
        return info[c["id"]]["score"] + _penalty(c, chosen, info, pairs)[0]

    days = len({c["date"] for c in rows})
    auto, log, few = [], [], None
    if len(rows) < MIN_SCENES or days < MIN_DAYS:
        few = f"기록이 적음 (장면 {len(rows)}개, {days}일)"
    else:
        chosen, left = [], list(rows)
        while left and len(chosen) < n:
            best = max(left, key=lambda c: (adjusted(c, chosen), c["date"], c["id"]))
            pen = _penalty(best, chosen, info, pairs)
            log.append({"id": best["id"], "score": info[best["id"]]["score"] + pen[0],
                        "base": info[best["id"]]["score"], "penalties": pen[1]})
            chosen.append(best)
            left.remove(best)
        # 모두 같은 날이면 마지막 것을 다른 날 후보 중 가장 높은 것으로 바꾼다
        if len(chosen) > 1 and len({c["date"] for c in chosen}) == 1:
            other = [c for c in left if c["date"] != chosen[0]["date"]]
            if other:
                head = chosen[:-1]
                best = max(other, key=lambda c: (adjusted(c, head), c["date"], c["id"]))
                pen = _penalty(best, head, info, pairs)
                log[-1] = {"id": best["id"], "score": info[best["id"]]["score"] + pen[0],
                           "base": info[best["id"]]["score"], "penalties": pen[1], "swap_for": chosen[-1]["id"]}
                chosen[-1] = best
        auto = [c["id"] for c in chosen]
    out = [{"id": c["id"], "n": c["n"], "date": c["date"], "kind": c["kind"], "where": where_of(c), "scene": c["scene"],
            "play": c.get("play_name") or "일상", "type": type_of(c),
            "score": info[c["id"]]["score"], "reasons": info[c["id"]]["reasons"], "auto": c["id"] in auto} for c in rows]
    out.sort(key=lambda c: (c["score"], c["date"], c["id"]), reverse=True)
    return {"candidates": out, "auto_ids": auto, "few_reason": few, "pick_log": log}
