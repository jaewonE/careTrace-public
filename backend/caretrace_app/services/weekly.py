"""주간 일지 작업(날짜별 일지 → 주간 일지)과 날마다 상태·내보내기. core `workflow.run_weekly`의 같은 일을 앱 자료로 한다.

주 = ISO 주. 단계 함수는 daily.py와 같은 모양이다:
새 연결, 모델을 부르기 전에 generation 행을 남기고(commit), 실패하면 그 행에 오류를 적는다.
"""

import json
import re
from datetime import date, timedelta
from pathlib import Path

from ..engine import journal
from ..store import docs
from ..store.db import connect, dumps, loads
from . import attendance, daily, formats, holidays, ontology, outputs, versions
from .errors import Invalid, NotFound
from .llm_pick import pick
from .outputs import Prepared

STEPS = ("journal_week",)
LABELS = {"journal_week": "주간 일지 쓰기"}
WEEK_INPUT = "주간 입력"


# ---------- 주·주간 입력 ----------

def week_dates(week: str) -> list[date]:
    """월~일 일곱 날(core `weekdays`는 월~금만)."""
    docs.check_period("journal", week)
    monday = date.fromisocalendar(int(week[:4]), int(week[6:]), 1)
    return [monday + timedelta(i) for i in range(7)]


def parse_week(text: str) -> dict:
    """선택 입력. 여러 줄 값을 읽고 옛 주제·계획은 무시한다(core workflow와 같다)."""
    fields = re.split(r"^(다음 주 주제|교사의 기대|놀잇감|비고|주제|계획)[ \t]*:[ \t]*", text, flags=re.M)
    values = {fields[i]: fields[i + 1].strip() for i in range(1, len(fields), 2)}
    return {"next_theme": values.get("다음 주 주제", ""), "expectation": values.get("교사의 기대", ""),
            "toys": [x.strip() for x in values.get("놀잇감", "").split(",") if x.strip()], "note": values.get("비고", "")}


def week_label(first: date, last: date) -> str:
    """'10월 4주 (10/26~10/30)'(core와 같은 식)."""
    return f"{first.month}월 {(first.day - 1) // 7 + 1}주 ({first.month}/{first.day}~{last.month}/{last.day})"


# ---------- 날마다 상태 ----------

def _day_row(doc: dict | None, day: date, journal_doc: dict | None = None, *, holiday: dict) -> dict:
    name = holiday["name"]
    jour = next((e for e in (journal_doc or {}).get("elements", []) if e["key"] == docs.day_key(day) and e["text"].strip()), None)
    notes = daily.element_text(doc, "반 운영 특이사항").strip()
    notice = daily.notice_text_of(doc) if any(
        e["kind"] == "notice" and e["text"].strip() for e in (doc or {}).get("elements", [])) else ""
    memo = daily.element_text(doc, "메모").strip()
    if name:
        state = "holiday"
    elif jour:
        state = "journal"
    elif notice:
        state = "notice"
    elif memo:
        state = "memo"
    else:
        state = "empty"
    weekend = day.weekday() >= 5
    return {"date": day.isoformat(), "weekday": journal.WEEK[day.weekday()], "state": state, "holiday": name, "holiday_source": holiday["source"],
            "journal": ({"key": jour["key"], "text": jour["text"], "hash": jour["hash"], "edited": jour["edited"],
                        "last_version": jour.get("last_version")}
                        if jour else None),
            "notes": notes, "notice_text": notice if (weekend and state == "notice") else "",
            "version": journal_doc["version"] if jour else (doc["version"] if doc else None), "changed_since_week": False}


def included(row: dict) -> bool:
    """{{DAYS}}에 들어가는 날: 쉬는 날, 일지가 있는 날, 일지는 없지만 알림장이 있는 토·일."""
    return row["state"] in ("holiday", "journal") or (row["state"] == "notice" and bool(row["notice_text"]))


def day_line(row: dict) -> tuple[str, str]:
    """(글, 특이사항). 쉬는 날은 이름만(core와 같음)."""
    if row["state"] == "holiday":
        return row["holiday"], ""
    if row["state"] == "journal":
        return row["journal"]["text"], row["notes"]
    return row["notice_text"], row["notes"]


def days_text(rows: list[dict]) -> str:
    """`{{DAYS}}`: `10/26 (월)\\n글\\n(반 운영 특이사항: …)`를 빈 줄로 이은 것. 들어가지 않는 날은 뺀다."""
    parts = []
    for r in rows:
        if not included(r):
            continue
        text, notes = day_line(r)
        parts.append(f"{journal.day_label(date.fromisoformat(r['date']))}\n{text}" + (f"\n(반 운영 특이사항: {notes})" if notes else ""))
    return "\n\n".join(parts)


def week_span(rows: list[dict]) -> tuple[date, date]:
    """(월요일, 끝날): 금요일. 토·일 줄이 들어가면 들어간 가장 늦은 날."""
    monday = date.fromisoformat(rows[0]["date"])
    last = monday + timedelta(4)
    for r in rows[5:]:
        if included(r):
            last = date.fromisoformat(r["date"])
    return monday, last


def _last_generation(conn, week: str):
    return conn.execute("SELECT id, input, created_at FROM generation WHERE task = 'journal_week' AND period = ? AND ok = 1 "
                        "ORDER BY id DESC LIMIT 1", (week,)).fetchone()


def stale_days(conn, week: str, rows: list[dict]) -> list[str]:
    """주간 생성에 들어간 날짜별 글의 해시를 비교한다. 해시가 없는 옛 기록은 표시하지 않는다."""
    gen = _last_generation(conn, week)
    if gen is None:
        return []
    recorded = (loads(gen["input"], {}) or {}).get("day_hashes")
    if recorded is None:
        return []
    return [r["date"] for r in rows if recorded.get(r["date"]) != day_hash(r)]


def day_hash(row: dict) -> str | None:
    if not included(row):
        return None
    text, _notes = day_line(row)
    return docs.text_hash(text)


def week_days(conn, data_dir: Path, week: str) -> list[dict]:
    """그 주 월~일의 날마다 상태. `changed_since_week`까지 채운다."""
    journal_doc = week_doc(conn, data_dir, week)
    rows = [_day_row(daily.read_day(conn, data_dir, d), d, journal_doc,
                     holiday=holidays.holiday_info(conn, data_dir, d)) for d in week_dates(week)]
    stale = set(stale_days(conn, week, rows))
    for r in rows:
        r["changed_since_week"] = r["date"] in stale
    return rows


def week_term(conn, rows: list[dict]) -> dict:
    """월요일이 속한 텀. 없으면 그 주의 일지가 있는 첫날이 속한 텀."""
    try:
        return daily.term_for(conn, date.fromisoformat(rows[0]["date"]))
    except Invalid:
        for r in rows:
            if r["state"] == "journal":
                return daily.term_for(conn, date.fromisoformat(r["date"]))
        raise Invalid("이 주가 속한 텀이 없습니다") from None


def check_ready(conn, data_dir: Path, week: str) -> tuple[dict, list[dict]]:
    """만들기 전 검사: 날짜별 일지가 하루 이상, 텀. → (텀, 날마다 상태)"""
    rows = week_days(conn, data_dir, week)
    if not any(r["state"] == "journal" for r in rows):
        raise Invalid("이 주에 날짜별 일지가 없습니다")
    return week_term(conn, rows), rows


def warnings(rows: list[dict]) -> list[str]:
    return [f"{journal.day_label(date.fromisoformat(r['date']))} 일지가 없습니다"
            for r in rows[:5] if r["state"] not in ("journal", "holiday")]


def week_doc(conn, data_dir: Path, week: str) -> dict | None:
    try:
        return docs.get_document(conn, data_dir, "journal", week)
    except NotFound:
        return None


def week_view(conn, data_dir: Path, week: str) -> dict:
    """`GET /api/journal/{week}`의 내용."""
    rows = week_days(conn, data_dir, week)
    # 화면 전용 이름. 생성이 읽는 week_days의 notes는 바꾸지 않는다.
    for r in rows:
        r["absence_lines"] = attendance.absence_lines(conn, r["date"], full=True)
    first, last = week_span(rows)
    reason = None
    if not any(r["state"] == "journal" for r in rows):
        reason = "이 주에 날짜별 일지가 없습니다"
    else:
        try:
            week_term(conn, rows)
        except Invalid as e:
            reason = e.message
    gen = _last_generation(conn, week)
    return {"week": week, "label": week_label(first, last), "start": rows[0]["date"], "end": rows[6]["date"],
            "days": rows, "doc": week_doc(conn, data_dir, week), "generated_at": gen["created_at"] if gen else None,
            "default_note": formats.DEFAULT_NOTE, "can_generate": reason is None, "reason": reason, "warnings": warnings(rows),
            "stale_days": [r["date"] for r in rows if r["changed_since_week"]]}


def edited_week_elements(doc: dict | None) -> list[str]:
    """덮어쓰게 될 주간 요소 중 교사가 고친 것. 교사의 기대는 생성이 덮어쓰지 않으므로 넣지 않는다."""
    return [e["key"] for e in (doc or {}).get("elements", [])
            if e["kind"] == "week_part" and e["edited"] and e["key"] != formats.EXPECTATION_KEY]


def expectation_decision(rows: list[dict], doc: dict | None) -> tuple[bool, str]:
    """(모델 출력으로 교사의 기대를 채울지, 안내 글).
    교사의 기대는 교사가 주는 값이다. 이미 있으면 덮어쓰지 않고, 비어 있을 때만 그 주 평일(쉬는 날 제외)
    날짜별 일지가 모두 있으면 채운다."""
    if daily.element_text(doc, formats.EXPECTATION_KEY).strip():
        return False, "교사의 기대: 이미 있어 그대로 둠"
    missing = [journal.day_label(date.fromisoformat(r["date"])) for r in rows[:5] if r["state"] not in ("journal", "holiday")]
    if missing:
        return False, f"교사의 기대: 평일 일지가 다 없어 비워 둠 ({', '.join(missing)})"
    return True, ""


# ---------- 단계 ----------

def run_step(state, name: str, week: str) -> tuple[str, str | None]:
    """한 단계를 실행한다. → ("done", note). 한도 초과·그 밖의 오류는 예외로 올린다."""
    if name != "journal_week":
        raise Invalid(f"알 수 없는 단계: {name}")
    conn = connect(state.db_path)
    try:
        result = journal_week_step(state, conn, week)
        conn.commit()
        return result
    finally:
        conn.close()


def prepare_journal_week(conn, data_dir: Path, week: str, policy: str | None = None, style: str | None = None) -> Prepared:
    """주간 일지 프롬프트 조립(모델 호출 없음). policy·style을 주면 저장된 블록 대신 그것을 쓴다(정책 시험)."""
    term, rows = check_ready(conn, data_dir, week)
    first, last = week_span(rows)
    doc = week_doc(conn, data_dir, week)
    w = parse_week(daily.element_text(doc, WEEK_INPUT))
    label, text = week_label(first, last), days_text(rows)
    expectation = daily.element_text(doc, formats.EXPECTATION_KEY).strip() or w["expectation"]
    previous = week_doc(conn, data_dir, docs._iso_week(first - timedelta(7)))
    previous_plan = daily.element_text(previous, formats.NEXT_PLAN_KEY)
    context, refs = ontology.weekly_context(conn, term["id"], first, last)
    p0, s0, bl = daily.prompt_blocks(conn, "journal_weekly")
    policy, style = daily._use(policy, p0), daily._use(style, s0)
    prompt = journal.render_weekly(label, w["next_theme"], text, expectation, w["toys"], previous_plan,
                                   context=context, policy=policy, style=style)
    schema = json.loads((journal.PROMPTS / "journal_weekly.schema.json").read_text(encoding="utf-8"))
    return Prepared(prompt, schema, outputs.to_text_for("journal_week", expectation=expectation, toys=w["toys"]),
                    {"week": week, "label": label, "next_theme": w["next_theme"], "days": text,
                     "expectation": expectation, "toys": w["toys"], "previous_plan": previous_plan,
                     "context": context, "policy": policy, "style": style,
                     "start": first.isoformat(), "end": last.isoformat(), "term": term["id"],
                     "day_hashes": {r["date"]: day_hash(r) for r in rows}},
                    bl, {"term": term, "rows": rows, "first": first, "last": last, "doc": doc, "refs": refs})


def journal_week_step(state, conn, week: str):
    p = prepare_journal_week(conn, state.data_dir, week)
    term, rows, first, last, doc, refs = (p.ctx[k] for k in ("term", "rows", "first", "last", "doc", "refs"))
    prompt = p.prompt
    llm, model = pick(state, conn, "task")
    gid = daily._start(conn, "journal_week", week, llm, model, p.blocks, p.input, prompt)
    try:
        out = llm.run(prompt, model=model, schema=p.schema).data
        issues = journal.check_week(out, term["age_group"])
        assembled = journal.assemble_weekly(out, p.input["expectation"], p.input["toys"])
        fill, why = expectation_decision(rows, doc)
        if p.input["expectation"] and not daily.element_text(doc, formats.EXPECTATION_KEY).strip():
            fill, why = True, ""   # 주간 입력으로 준 기대도 사용자 값이다
        items = [(k, t) for k, t in formats.week_elements(assembled) if fill or k != formats.EXPECTATION_KEY]
        keep = {k for k, _ in items} | {formats.EXPECTATION_KEY}   # 교사의 기대는 생성이 지우지도 않는다
        old = [e["key"] for e in (doc or {}).get("elements", []) if e["kind"] == "week_part" and e["key"] not in keep]
        versions.write_elements(conn, state.data_dir, "journal", week, items, "generate", generation_id=gid,
                                meta={"week": week, "start": first.isoformat(), "end": last.isoformat(),
                                      "term": term["id"]}, remove_keys=old)
        # 이전에 끝날이 달랐다면(토요일이 들어갔다 빠짐 등) 옛 끝날에 저장한 주간 해석이 남지 않게 먼저 지운다
        for d in week_dates(week):
            if d != last:
                ontology._delete_interpretations(conn, ontology._day_interpretation_ids(conn, term["id"], d.isoformat(), "journal_week"))
        store = ontology.save_weekly(conn, term["id"], first, last, gid, out, refs)
        expectation = ("written" if any(k == formats.EXPECTATION_KEY for k, _ in items)
                       else "kept" if why.endswith("그대로 둠") else "skipped" if why else "empty")
        daily._finish(conn, gid, {"out": out, "assembled": assembled, "issues": issues, "store": store, "expectation": expectation,
                                  "auto_confirmed": store.get("auto_confirmed", 0)})
        conn.commit()
    except Exception as e:
        daily._fail(conn, gid, e)
        raise
    notes = []
    if issues:
        notes.append(f"검사 경고 {len(issues)}개")
    if store.get("notes"):
        notes.append(f"저장 안내 {len(store['notes'])}개")
    if store.get("auto_confirmed"):
        notes.append(f"이어진 놀이 {store['auto_confirmed']}건 자동 확정")
    if why:
        notes.append(why)
    return "done", ", ".join(notes) or None


# ---------- 내보내기 ----------

def export_name(week: str) -> str:
    return f"보육일지_{week}.html"


def export_html(conn, data_dir: Path, week: str) -> tuple[str, str]:
    """작성한 날을 기준으로 예시 주간 표 HTML을 만들고 `exports/`에도 쓴다. → (파일 이름, html)"""
    rows = week_days(conn, data_dir, week)
    doc = week_doc(conn, data_dir, week)
    if doc is None or not (daily.element_text(doc, formats.EXPECTATION_KEY).strip() or daily.element_text(doc, formats.NEXT_PLAN_KEY).strip()):
        raise Invalid("아직 만든 주간 일지가 없습니다")
    first, last = week_span(rows)
    days = [{"date": date.fromisoformat(r["date"]), "text": "놀이 기록 예시", "notes": "운영 메모란"}
            for r in rows if included(r)]
    table = journal.week_html(first, last, "블록으로 길을 만든다.", "블록", days,
                              "다리의 길이를 바꾸어 본다.", note="공개용 예시")
    # 엔진은 표만 만든다. 파일로 열 때 한글이 깨지지 않게 문서로 감싼다
    title = f"보육일지 {week_label(first, last)}"
    html = (f'<!doctype html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n<title>{title}</title>\n</head>\n'
            f'<body>\n{table}\n</body>\n</html>\n')
    name = export_name(week)
    docs.write_atomic(Path(data_dir) / "exports" / name, html)
    return name, html
