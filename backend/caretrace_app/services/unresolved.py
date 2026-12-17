"""이름 확인 목록(architecture 5절): 기록 뽑기에서 이름이 명단과 안 맞은 장면(observation.subject = 'unresolved').

고치기는 **그 행 하나**의 subject·child_id만 바꾼다. said_name(들린 이름)과 이미 생긴 해석 근거는 그대로 두고,
문서·다른 온톨로지는 다시 맞추지 않는다.
지난 텀의 관찰이어도 고칠 수 있다(아이 구성을 바꾸는 일이 아니다).
"""

from datetime import date as Date
from pathlib import Path
from urllib.parse import quote

from . import holidays
from .errors import Conflict, Invalid, NotFound
from .placeholder_names import SAID_NAMES

BOX_KEY = "이름 확인"   # 알림장 화면 상자의 주소 머리글(#이름 확인)

# 이름 정정 박스(name_groups): 자모 편집 거리 기준. 시험(test_unresolved)이 값을 고정한다.
GROUP_MAX_DISTANCE = 2   # 들린 이름끼리 이 거리 이하면 한 묶음(예: 나래/나레 = 1)
GUESS_MAX_DISTANCE = 2   # 묶음과 아이 이름이 이 거리 이하일 때만 추정(동점이면 명단 순서가 먼저)

_CHOSEONG = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JUNGSEONG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_JONGSEONG = " ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"   # 맨 앞 공백 = 받침 없음


def jamo(text: str) -> list[str]:
    """한글 음절을 초·중·종성으로 풀어 낱자 목록으로 만든다(받침 없음은 넣지 않음). 한글이 아닌 글자는 그대로 한 칸."""
    out: list[str] = []
    for ch in (text or "").strip():
        code = ord(ch) - 0xAC00
        if 0 <= code < 11172:
            out.append(_CHOSEONG[code // 588])
            out.append(_JUNGSEONG[(code % 588) // 28])
            if code % 28:
                out.append(_JONGSEONG[code % 28])
        else:
            out.append(ch)
    return out


def name_distance(a: str, b: str) -> int:
    """두 이름의 자모 편집 거리(삽입·삭제·바꿈 각 1)"""
    x, y = jamo(a), jamo(b)
    prev = list(range(len(y) + 1))
    for i, cx in enumerate(x, 1):
        cur = [i]
        for j, cy in enumerate(y, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (cx != cy)))
        prev = cur
    return prev[-1]


def name_groups(conn, date: str) -> dict:
    """이름 정정 박스용: 그날 unresolved 장면의 들린 이름을 비슷한 것끼리 묶고 묶음마다 그날 텀의 아이를 추정한다.

    → {"date", "count"(장면 수), "groups": [{"names"(많이 나온 순), "count"(장면 수), "guess": child_id|None}],
       "children": [{"id", "name", "short_name"}](활성 먼저, 그다음 아이 id 순), "path"}
    """
    rows = conn.execute("SELECT term_id, said_name FROM observation WHERE subject = 'unresolved' AND date = ? ORDER BY id",
                        (date,)).fetchall()
    terms = sorted({r["term_id"] for r in rows})
    kids: list[dict] = []
    seen: set[int] = set()
    for t in terms:
        for c in conn.execute(
                "SELECT c.id, c.name, c.short_name FROM term_child tc JOIN child c ON c.id = tc.child_id "
                "WHERE tc.term_id = ? ORDER BY (tc.left_on IS NOT NULL), c.id", (t,)):
            if c["id"] not in seen:
                seen.add(c["id"])
                kids.append({"id": c["id"], "name": c["name"], "short_name": c["short_name"]})
    counts: dict[str, int] = {}
    for r in rows:
        n = (r["said_name"] or "").strip()
        if n and n not in SAID_NAMES:   # OO·00은 알림장·장면을 만들 때 아이마다 펼쳐 처리한다
            counts[n] = counts.get(n, 0) + 1
    names = list(counts)   # 처음 나온 순
    parent = list(range(len(names)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            if name_distance(names[i], names[j]) <= GROUP_MAX_DISTANCE:
                parent[find(j)] = find(i)
    members: dict[int, list[str]] = {}
    for i, n in enumerate(names):
        members.setdefault(find(i), []).append(n)
    groups = []
    for ns in members.values():
        ns.sort(key=lambda n: -counts[n])   # 같은 수면 처음 나온 순(정렬이 안정적)
        # 들린 이름 안에 아이의 부르는 이름이 들어 있으면(우리나래 ⊃ 나래) 그 아이가 먼저, 여럿이면 긴 이름
        inside = [k for k in kids if len(k["short_name"] or "") >= 2 and any(k["short_name"] in n for n in ns)]
        best, best_d = None, GUESS_MAX_DISTANCE + 1
        if inside:
            best = max(inside, key=lambda k: len(k["short_name"]))["id"]
        else:
            for k in kids:
                d = min(name_distance(n, v) for n in ns for v in (k["short_name"], k["name"]))
                if d < best_d:
                    best, best_d = k["id"], d
        groups.append({"names": ns, "count": sum(counts[n] for n in ns), "guess": best})
    groups.sort(key=lambda g: -g["count"])
    return {"date": date, "count": len(rows), "groups": groups, "children": kids, "path": _path(date)}


def _path(day: str) -> str:
    return f"/notice/{day}#{quote(BOX_KEY, safe='')}"


def box_dates(conn, data_dir: Path) -> set[str]:
    """이름 정정 박스가 실제로 뜨는 날: 그날 name_groups가 1개 이상이고 쉬는 날이 아닌 날."""
    days = [r["date"] for r in conn.execute("SELECT DISTINCT date FROM observation WHERE subject = 'unresolved'")]
    return {d for d in days if name_groups(conn, d)["groups"] and not holidays.holiday_name(conn, data_dir, Date.fromisoformat(d))}


def list_unresolved(conn, date: str | None = None, term: int | None = None, data_dir: Path | None = None) -> dict:
    """→ {"count", "items": [...], "dates": [{"date", "count", "path"}], "terms": {"<term_id>": [고를 수 있는 child_id…]}}

    data_dir를 주면(아이 관리 화면 요약) 이름 정정 박스가 뜨는 날(box_dates)의 장면만, OO·00 장면은 빼고 센다.

    items(날짜 오름차순): id, date, term_id, said_name, scene, play_name, kind, path(그날 알림장의 이름 확인 상자).
    dates: 날짜별 개수(최근 날짜 먼저). terms: 항목이 속한 텀마다 그 텀의 아이(고르기 후보).
    """
    where, args = ["o.subject = 'unresolved'"], []
    if date:
        where.append("o.date = ?")
        args.append(date)
    if term is not None:
        where.append("o.term_id = ?")
        args.append(term)
    rows = conn.execute(
        "SELECT o.id, o.date, o.term_id, o.said_name, o.scene, o.kind, p.name AS play_name FROM observation o "
        "LEFT JOIN play p ON p.id = o.play_id WHERE " + " AND ".join(where) + " ORDER BY o.date, o.id", args).fetchall()
    if data_dir is not None:
        shown = box_dates(conn, data_dir)
        rows = [r for r in rows if r["date"] in shown and (r["said_name"] or "").strip() not in SAID_NAMES]
    items = [{"id": r["id"], "date": r["date"], "term_id": r["term_id"], "said_name": r["said_name"] or "",
              "scene": r["scene"], "play_name": r["play_name"], "kind": r["kind"], "path": _path(r["date"])} for r in rows]
    counts: dict[str, int] = {}
    for it in items:
        counts[it["date"]] = counts.get(it["date"], 0) + 1
    dates = [{"date": d, "count": n, "path": _path(d)} for d, n in sorted(counts.items(), reverse=True)]
    terms = {str(t): [r["child_id"] for r in conn.execute(
        "SELECT child_id FROM term_child WHERE term_id = ? ORDER BY child_id", (t,))]
        for t in sorted({it["term_id"] for it in items})}
    return {"count": len(items), "items": items, "dates": dates, "terms": terms}


def resolve(conn, observation_id: int, child_id: int | None, subject: str) -> dict:
    """한 장면을 아이 또는 반 전체로 정한다. unresolved인 행만(아니면 Conflict). → 고친 항목 {id, date, subject, child_id}"""
    if subject not in ("child", "class"):
        raise Invalid("subject는 child 또는 class여야 합니다")
    row = conn.execute("SELECT * FROM observation WHERE id = ?", (observation_id,)).fetchone()
    if row is None:
        raise NotFound("장면을 찾을 수 없습니다")
    if row["subject"] != "unresolved":
        raise Conflict("이미 이름이 확인된 장면입니다")
    if subject == "child":
        if child_id is None:
            raise Invalid("아이를 골라 주세요")
        if conn.execute("SELECT 1 FROM term_child WHERE term_id = ? AND child_id = ?",
                        (row["term_id"], child_id)).fetchone() is None:
            raise Invalid("그 날짜의 텀에 속한 아이만 고를 수 있습니다")
    elif child_id is not None:
        raise Invalid("반 전체로 정할 때는 아이를 고르지 않습니다")
    conn.execute("UPDATE observation SET subject = ?, child_id = ? WHERE id = ?", (subject, child_id, observation_id))
    return {"id": observation_id, "date": row["date"], "subject": subject, "child_id": child_id}
