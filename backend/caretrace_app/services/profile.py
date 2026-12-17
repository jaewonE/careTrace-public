"""아이 기록 요약과 관련 문서. 규칙(SQL·코드)만 쓰고 모델은 부르지 않는다.

관찰·해석은 subject='child'이고 child_id가 그 아이인 행만 센다(반 전체·이름 미확인은 넣지 않는다).
"""

import sqlite3
from datetime import date
from urllib.parse import quote

from .errors import NotFound

NO_AREA = "(영역 없음)"
_ORDER = {"journal": 0, "notice": 1, "memo": 2, "observation": 3}


def _child(conn: sqlite3.Connection, child_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT id, short_name FROM child WHERE id = ?", (child_id,)).fetchone()
    if not row:
        raise NotFound("아이를 찾을 수 없습니다")
    return row


def profile(conn: sqlite3.Connection, child_id: int) -> dict:
    _child(conn, child_id)
    obs = "o.subject = 'child' AND o.child_id = ?"

    recent = [
        {"date": r["date"], "play_name": r["play_name"], "setting": r["setting"], "kind": r["kind"], "scene": r["scene"]}
        for r in conn.execute(
            f"""SELECT o.date, p.name AS play_name, p.setting, o.kind, o.scene
                FROM observation o LEFT JOIN play p ON p.id = o.play_id
                WHERE {obs} ORDER BY o.date DESC, o.id DESC LIMIT 5""",
            (child_id,),
        )
    ]
    plays = [
        {"name": r["name"], "count": r["n"], "last_date": r["last_date"]}
        for r in conn.execute(
            f"""SELECT p.name, COUNT(*) AS n, MAX(o.date) AS last_date
                FROM observation o JOIN play p ON p.id = o.play_id
                WHERE {obs} GROUP BY p.name ORDER BY n DESC, last_date DESC, p.name LIMIT 8""",
            (child_id,),
        )
    ]

    interp = "subject = 'child' AND child_id = ?"
    counts_area: dict[str, int] = {}
    for r in conn.execute(f"SELECT curriculum FROM interpretation WHERE {interp}", (child_id,)):
        area = (r["curriculum"] or "").split("|")[0].strip() or NO_AREA
        counts_area[area] = counts_area.get(area, 0) + 1
    areas = [{"area": a, "count": n} for a, n in sorted(counts_area.items(), key=lambda kv: (-kv[1], kv[0]))]

    changes = [
        {"date": r["date"], "change": r["change"], "text": r["text"], "curriculum": r["curriculum"] or ""}
        for r in conn.execute(
            f"SELECT date, change, text, curriculum FROM interpretation WHERE {interp} "
            "AND change IN ('first', 'extended') ORDER BY date, id",
            (child_id,),
        )
    ]
    home = [
        {"date": r["date"], "scene": r["scene"]}
        for r in conn.execute(
            f"SELECT o.date, o.scene FROM observation o WHERE {obs} AND o.kind = 'home' ORDER BY o.date DESC, o.id DESC",
            (child_id,),
        )
    ]
    absences = [
        {"date": r["date"], "reason": r["reason"]}
        for r in conn.execute("SELECT date, reason FROM absence WHERE child_id = ? ORDER BY date DESC", (child_id,))
    ]
    c = conn.execute(
        f"SELECT COUNT(*) AS n, COUNT(DISTINCT o.date) AS days, MIN(o.date) AS first_date, MAX(o.date) AS last_date "
        f"FROM observation o WHERE {obs}",
        (child_id,),
    ).fetchone()
    n_interp = conn.execute(f"SELECT COUNT(*) FROM interpretation WHERE {interp}", (child_id,)).fetchone()[0]
    return {
        "recent": recent,
        "plays": plays,
        "areas": areas,
        "changes": changes,
        "home": home,
        "absences": absences,
        "counts": {
            "observations": c["n"],
            "days": c["days"],
            "interpretations": n_interp,
            "absences": len(absences),
            "first_date": c["first_date"],
            "last_date": c["last_date"],
        },
    }


def iso_week(day: str) -> str:
    y, w, _ = date.fromisoformat(day).isocalendar()
    return f"{y}-W{w:02d}"


def _ko(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.month}월 {d.day}일"


def related_documents(conn: sqlite3.Connection, child_id: int) -> dict:
    child = _child(conn, child_id)
    items: dict[tuple, dict] = {}

    def add(tab, type_, period, key, label, day, path, reason):
        items.setdefault(
            (type_, period, key),
            {"tab": tab, "type": type_, "period": period, "key": key, "label": label, "date": day,
             "path": path, "reason": reason},
        )

    # 알림장·관찰일지: 그 아이 child_id가 붙은 요소
    for r in conn.execute(
        """SELECT d.type, d.period, e.key FROM element e JOIN document d ON d.id = e.document_id
           WHERE e.child_id = ? AND e.kind IN ('notice', 'observation')""",
        (child_id,),
    ):
        if r["type"] == "notice":
            add("notice", "notice", r["period"], r["key"], f"{_ko(r['period'])} 알림장", r["period"],
                f"/notice/{r['period']}#{quote(r['key'])}", "알림장")
        elif r["type"] == "observation":
            y, m = r["period"].split("-")
            add("observation", "observation", r["period"], r["key"], f"{int(m)}월 관찰일지", f"{r['period']}-01",
                f"/observation/{r['period']}#{quote(r['key'])}", "관찰일지")

    # 일지: 그 아이 관찰을 근거로 쓴 해석의 날짜와 같은 날짜별 요소가 있는 주 문서
    for r in conn.execute(
        """SELECT DISTINCT i.date, d.period, e.key FROM interpretation i
           JOIN interpretation_evidence ev ON ev.interpretation_id = i.id
           JOIN observation o ON o.id = ev.observation_id
           JOIN element e ON e.key = '일지: ' || i.date AND e.kind = 'journal_day'
           JOIN document d ON d.id = e.document_id AND d.type = 'journal'
           WHERE o.subject = 'child' AND o.child_id = ?""",
        (child_id,),
    ):
        day = r["date"]
        add("journal", "journal", r["period"], r["key"], f"{_ko(day)} 일지", day, f"/journal/{r['period']}#{day}", "일지 근거")

    # 메모: 메모 글에 그 아이 짧은 이름이 든 날(알림장으로 잡힌 날도 따로 한 줄)
    if child["short_name"]:
        for r in conn.execute(
            """SELECT d.period FROM element e JOIN document d ON d.id = e.document_id
               WHERE d.type = 'notice' AND e.key = '메모' AND instr(e.text, ?) > 0""",
            (child["short_name"],),
        ):
            day = r["period"]
            add("notice", "memo", day, "메모", f"{_ko(day)} 메모", day, f"/notice/{day}#{quote('메모')}", "메모에 이름")

    out = sorted(items.values(), key=lambda x: (x["date"], -_ORDER[x["type"]]), reverse=True)
    counts = {k: 0 for k in ("notice", "journal", "observation", "memo")}
    for it in out:
        counts[it["type"]] += 1
    return {"items": out, "counts": counts}
