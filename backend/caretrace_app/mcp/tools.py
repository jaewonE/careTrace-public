"""채팅 에이전트 도구. 평범한 함수: `(state, 인자…) -> dict`.

함수마다 DB 연결을 열고 닫는다(`store.db.connect`). 만들거나 고치거나 작업을 시작한 도구는 `link`를 돌려준다.
`link` = {"tab": main|notice|journal|observation|children|settings, "path": 화면 주소, "label": 이름}.
업무 오류(`AppError`)는 그대로 올린다 — 도구 서버(`mcp/server.py`)가 `{"error": …}`로 바꾼다.
"""

from contextlib import contextmanager
from datetime import date as _date
from datetime import timedelta as _timedelta
from types import SimpleNamespace
from urllib.parse import quote

from ..services import attendance
from ..services import children as ch
from ..services import daily, files, formats, hangul_export, holidays, jobs, observation, policy, profile, start, terms, unresolved, versions, weekly
from ..services.errors import Invalid, NotFound
from ..services.ontology import child_timeline
from ..store import docs
from ..store.db import connect, now

# 도구 이름 → 화면에 보이는 이름. 채팅 서비스도 쓴다
LABELS = {
    "get_status": "지금 상태 보기",
    "list_children": "아이 목록 보기",
    "get_child_profile": "아이 기록 보기",
    "list_observations": "관찰 장면 보기",
    "list_documents": "문서 목록 보기",
    "get_document": "문서 읽기",
    "search_documents": "글 검색",
    "add_child": "아이 등록",
    "update_child": "아이 정보 고치기",
    "set_child_active": "아이 활성 바꾸기",
    "add_absence": "결석 넣기",
    "remove_absence": "결석 지우기",
    "save_memo": "메모 저장",
    "generate_daily": "알림장 쓰기 시작",
    "set_week_input": "주간 입력 저장",
    "set_week_expectation": "교사의 기대 저장",
    "generate_weekly": "주간 일지 쓰기 시작",
    "get_observation_month": "관찰일지 장면 보기",
    "generate_observation": "관찰일지 쓰기 시작",
    "set_holiday": "쉬는 날 바꾸기",
    "export_journal_hangul": "보육일지 한글 내보내기",
    "export_observation_hangul": "관찰일지 한글 내보내기",
    "export_notice_hangul": "알림장 한글 내보내기",
    "get_job": "작업 상태 보기",
    "update_element": "글 고치기",
    "get_child_card": "아이 카드 읽기",
    "update_child_card": "아이 카드 고치기",
    "propose_policy_change": "정책 제안 시작",
    "list_unresolved": "이름 확인 목록 보기",
    "resolve_unresolved": "이름 확인하기",
    "list_document_versions": "문서 버전 보기",
    "get_document_version": "문서 버전 읽기",
    "restore_document_version": "문서 버전 되돌리기",
    "retry_job": "작업 다시 시도",
    "get_policy": "정책 블록 보기",
    "list_policy_revisions": "정책 제안 목록 보기",
    "get_policy_revision": "정책 제안 보기",
    "list_terms": "텀 목록 보기",
    "get_term": "텀 보기",
    "update_term": "텀 고치기",
    "read_file": "파일 읽기",
    "list_folder": "폴더 보기",
}
PREFIX = "mcp__caretrace__"


def short_name(name: str) -> str:
    """claude가 부르는 이름(`mcp__caretrace__x`) → `x`."""
    return name[len(PREFIX):] if name.startswith(PREFIX) else name


def label_of(name: str) -> str:
    """claude가 부르는 이름이나 짧은 이름 → 한국어 이름(모르면 짧은 이름)."""
    short = short_name(name)
    return LABELS.get(short, short)


@contextmanager
def _db(state):
    if getattr(state, "holiday_sync", None):
        state.holiday_sync.ensure(wait=True)
    conn = connect(state.db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _app(state):
    """services.jobs·start는 `app.state`를 쓴다."""
    return SimpleNamespace(state=state)


def _link(tab: str, path: str, label: str) -> dict:
    return {"tab": tab, "path": path, "label": label}


def _doc_link(type_: str, period: str, key: str | None = None, label_tail: str = "") -> dict:
    name = {"notice": "알림장", "journal": "보육일지", "observation": "관찰일지"}[type_]
    path = docs.result_path(type_, period, key, docs.kind_of(type_, key)) if key else f"/{type_}/{period}"
    return _link(type_, path, f"{docs.period_label(type_, period)} {name}{label_tail}")


def _child_link(child: dict) -> dict:
    return _link("children", f"/children/{child['id']}", f"{child['name']} 상세")


def _day(value) -> str:
    return daily.parse_day(str(value or "").strip()).isoformat()


def _week_of(week: str | None, day: str | None) -> str:
    if week:
        docs.check_period("journal", week)
        return week
    if day:
        return profile.iso_week(ch.check_date(day))
    raise Invalid("week(YYYY-Www) 또는 date(YYYY-MM-DD)를 알려 주세요")


def _element(conn, data_dir, type_: str, period: str, key: str) -> dict | None:
    try:
        doc = docs.get_document(conn, data_dir, type_, period)
    except NotFound:
        return None
    return next((e for e in doc["elements"] if e["key"] == key), None)


def _put(conn, data_dir, type_: str, period: str, key: str, text: str) -> dict:
    """base hash 없이 저장 = 지금 글을 덮어쓴다(도구 규칙). 현재 해시를 읽어 그대로 넘긴다."""
    cur = _element(conn, data_dir, type_, period, key)
    return versions.save_element(conn, data_dir, type_, period, key, text, cur["hash"] if cur else None)


def _kid(row: dict) -> dict:
    return {"id": row["id"], "name": row["name"], "short_name": row["short_name"], "sex": row["sex"],
            "active": row["status"] == "active", "in_current_term": row["status"] != "past"}


# ---------- 읽기 ----------

def get_status(state) -> dict:
    today = holidays.korea_today().isoformat()
    with _db(state) as conn:
        term = terms.current_term(conn)
        out: dict = {"today": today, "term": None, "notice_today": None, "journal_week": None,
                     "observation_month": None, "active_jobs": []}
        if term:
            out["term"] = {"id": term["id"], "name": term["name"], "age_group": term["age_group"],
                           "child_count": term["child_count"], "active_count": term["active_count"]}
        doc = daily.read_day(conn, state.data_dir, _date.fromisoformat(today))
        els = (doc or {}).get("elements", [])
        holiday = holidays.holiday_info(conn, state.data_dir, _date.fromisoformat(today))
        out["notice_today"] = {
            "date": today, "holiday": holiday["name"],
            "holiday_source": holiday["source"],
            "memo": bool(daily.element_text(doc, "메모").strip()),
            "notice": any(e["kind"] == "notice" and e["text"].strip() for e in els),
            "journal": bool((daily.journal_element(conn, state.data_dir, _date.fromisoformat(today)) or {}).get("text", "").strip())}
        week = profile.iso_week(today)
        try:
            rows = weekly.week_days(conn, state.data_dir, week)
            wdoc = weekly.week_doc(conn, state.data_dir, week)
            out["journal_week"] = {
                "week": week, "journal_days": [r["date"] for r in rows if r["state"] == "journal"],
                "weekly": any(e["kind"] == "week_part" and e["key"] != formats.EXPECTATION_KEY and e["text"].strip() for e in (wdoc or {}).get("elements", []))}
        except Exception:
            pass
        month = today[:7]
        try:
            view = observation.month_view(conn, state.data_dir, month)
            out["observation_month"] = {
                "month": month, "written": sum(1 for c in view["children"] if c["state"] == "written"),
                "targets": len(view["children"])}
        except Exception:
            pass
        out["active_jobs"] = [{"id": j["id"], "type": j["type"], "period": j["period"], "status": j["status"]}
                              for j in jobs.list_jobs(conn, active=True)]
    return out


def list_children(state, include_inactive: bool = False) -> dict:
    with _db(state) as conn:
        rows = ch.list_children(conn, "all")
    kids = [_kid(r) for r in rows if include_inactive or r["status"] == "active"]
    return {"children": kids}


def get_child_profile(state, child_id: int) -> dict:
    with _db(state) as conn:
        child = ch.get_child(conn, child_id)
        related = profile.related_documents(conn, child_id)
        card = conn.execute("SELECT body FROM child_card WHERE child_id = ?", (child_id,)).fetchone()
        return {"child": {k: child[k] for k in ("id", "name", "short_name", "sex", "birth_date", "status", "absences")},
                "profile": profile.profile(conn, child_id),
                "related_documents": {"counts": related["counts"], "items": related["items"][:30]},
                "card": card["body"] if card else "",
                "link": _child_link(child)}


def list_observations(state, child_id: int, start: str | None = None, end: str | None = None) -> dict:
    end_day = ch.check_date(end, "end") if end else _date.today().isoformat()
    start_day = ch.check_date(start, "start") if start else (_date.fromisoformat(end_day) - _timedelta(30)).isoformat()
    with _db(state) as conn:
        ch.get_child(conn, child_id)
        rows = child_timeline(conn, child_id, start_day, end_day)
    return {"child_id": child_id, "start": start_day, "end": end_day, "observations": [
        {"date": o["date"], "play": o["play_name"], "setting": o["setting"], "kind": o["kind"], "scene": o["scene"],
         "areas": sorted({(i.get("curriculum") or "").split("|")[0].strip() for i in o["interpretations"]} - {""})}
        for o in rows]}


def list_documents(state, type: str | None = None, child_id: int | None = None) -> dict:
    if type and type not in docs.TYPES:
        raise Invalid("type은 notice, journal, observation 중 하나입니다")
    with _db(state) as conn:
        items = docs.list_documents(conn, type=type or None, child_id=child_id, data_dir=state.data_dir)[:20]
    return {"documents": [{k: d[k] for k in ("type", "period", "label", "preview", "holiday", "holiday_source", "version")} for d in items]}


def get_document(state, type: str, period: str) -> dict:
    docs.check_period(type, period)
    with _db(state) as conn:
        doc = docs.get_document(conn, state.data_dir, type, period)
    return {"type": type, "period": period, "version": doc["version"], "meta": doc["meta"],
            **({"holiday": doc["holiday"], "holiday_source": doc["holiday_source"]} if type == "notice" else {}),
            "elements": [{"key": e["key"], "text": e["text"], "edited": e["edited"]} for e in doc["elements"]],
            "link": _doc_link(type, period)}


def search_documents(state, query: str, type: str | None = None, child_id: int | None = None) -> dict:
    with _db(state) as conn:
        found = docs.search(conn, query, type=type or None, child_id=child_id, limit=20)
    return {"results": [{k: r[k] for k in ("type", "period", "key", "snippet", "label", "path")} for r in found]}


# ---------- 아이 ----------

def add_child(state, name: str, short_name: str | None = None, sex: str | None = None,
              birth_date: str | None = None) -> dict:
    with _db(state) as conn:
        child = ch.add_child(conn, name, short_name, sex, birth_date)
    return {"child": _brief(child), "link": _child_link(child)}


def _brief(child: dict) -> dict:
    return {k: child.get(k) for k in ("id", "name", "short_name", "sex", "birth_date", "status")}


def update_child(state, child_id: int, name: str | None = None, short_name: str | None = None,
                 sex: str | None = None, birth_date: str | None = None) -> dict:
    """birth_date: None이면 그대로, ""이면 지운다."""
    patch = {k: v for k, v in (("name", name), ("short_name", short_name), ("sex", sex),
                               ("birth_date", birth_date)) if v is not None}
    with _db(state) as conn:
        child = ch.update_child(conn, child_id, **patch)
    return {"child": _brief(child), "link": _child_link(child)}


def set_child_active(state, child_id: int, active: bool) -> dict:
    with _db(state) as conn:
        child = ch.set_active(conn, child_id, bool(active))
    return {"child": _brief(child), "link": _child_link(child)}


def add_absence(state, child_id: int, date: str, reason: str = "", kind: str = "absent") -> dict:
    with _db(state) as conn:
        attendance.add_absence(conn, state.data_dir, child_id, date, reason, kind)
        day = ch.check_date(date)
    return {"ok": True, "child_id": child_id, "date": day, "link": _doc_link("notice", day)}


def remove_absence(state, child_id: int, date: str) -> dict:
    with _db(state) as conn:
        attendance.remove_absence(conn, state.data_dir, child_id, date)
        day = ch.check_date(date)
    return {"ok": True, "child_id": child_id, "date": day, "link": _doc_link("notice", day)}


# ---------- 쓰기 ----------

def save_memo(state, date: str, text: str, mode: str = "replace") -> dict:
    day = _day(date)
    if mode not in ("replace", "append"):
        raise Invalid("mode는 replace 또는 append입니다")
    with _db(state) as conn:
        if mode == "append":
            cur = _element(conn, state.data_dir, "notice", day, "메모")
            old = (cur or {}).get("text", "").rstrip()
            text = f"{old}\n{text}" if old else text
        _put(conn, state.data_dir, "notice", day, "메모", text)
    return {"ok": True, "date": day, "link": _doc_link("notice", day, "메모", " 메모")}


def generate_daily(state, date: str, overwrite: bool = False, element: str | None = None) -> dict:
    day = _day(date)
    with _db(state) as conn:
        job_id = start.start_daily(_app(state), conn, day, None, bool(overwrite), element or None)
    # hangul·file: 화면이 이 link 옆에 알림장 한글 내보내기 단추를 둔다(설계 7.6절)
    return {"job_id": job_id, "status": "queued",
            "link": {**_doc_link("notice", day), "hangul": f"/api/notice/{day}/hangul", "file": f"{day} 알림장.hwpx"}}


def set_week_input(state, week: str | None = None, date: str | None = None,
                   next_theme: str | None = None, expectation: str | None = None, toys: str | None = None) -> dict:
    wk = _week_of(week, date)
    with _db(state) as conn:
        cur = _element(conn, state.data_dir, "journal", wk, weekly.WEEK_INPUT)
        w = weekly.parse_week((cur or {}).get("text", ""))
        if next_theme is not None:
            w["next_theme"] = next_theme.strip()
        if toys is not None:
            w["toys"] = [x.strip() for x in toys.split(",") if x.strip()]
        text = f"다음 주 주제: {w['next_theme']}\n놀잇감: {', '.join(w['toys'])}\n"
        # 교사의 기대·비고는 각각의 문서 요소에 둔다. 주간 입력에 있던 사용자 글도 보존한다.
        if expectation is not None:
            _put(conn, state.data_dir, "journal", wk, formats.EXPECTATION_KEY, expectation)
        elif w["expectation"] and not _element(conn, state.data_dir, "journal", wk, formats.EXPECTATION_KEY):
            _put(conn, state.data_dir, "journal", wk, formats.EXPECTATION_KEY, w["expectation"])
        if w["note"] and not _element(conn, state.data_dir, "journal", wk, formats.NOTE_KEY):
            _put(conn, state.data_dir, "journal", wk, formats.NOTE_KEY, w["note"])
        _put(conn, state.data_dir, "journal", wk, weekly.WEEK_INPUT, text)
        w = {"next_theme": w["next_theme"], "toys": w["toys"],
             "expectation": (_element(conn, state.data_dir, "journal", wk, formats.EXPECTATION_KEY) or {}).get("text", "")}
    return {"ok": True, "week": wk, "input": w, "link": _doc_link("journal", wk, weekly.WEEK_INPUT, " 주간 입력")}


def set_week_expectation(state, text: str, week: str | None = None, date: str | None = None) -> dict:
    """그 주의 '교사의 기대'를 교사가 준 값으로 저장한다. 오지 않은 주여도 되고 주 문서가 없으면 만든다."""
    wk = _week_of(week, date)
    with _db(state) as conn:
        info = _put(conn, state.data_dir, "journal", wk, formats.EXPECTATION_KEY, text)
    return {"ok": True, "week": wk, "edited": info["edited"],
            "link": _doc_link("journal", wk, formats.EXPECTATION_KEY, " 교사의 기대")}


def generate_weekly(state, week: str | None = None, date: str | None = None, overwrite: bool = False) -> dict:
    wk = _week_of(week, date)
    with _db(state) as conn:
        job_id = start.start_weekly(_app(state), conn, wk, bool(overwrite))
    return {"job_id": job_id, "status": "queued", "link": _doc_link("journal", wk)}


def get_observation_month(state, month: str) -> dict:
    docs.check_period("observation", month)
    with _db(state) as conn:
        view = observation.month_view(conn, state.data_dir, month)
    kids = [{"child_id": c["child_id"], "short_name": c["short_name"], "state": c["state"], "few_reason": c["few_reason"],
             "written": c["element"] is not None, "edited": bool(c["element"] and c["element"]["edited"]),
             "context": c["context"], "picked_ids": c["picked_ids"], "picks_source": c["picks_source"],
             "candidates": [{k: x[k] for k in ("id", "date", "kind", "where", "scene", "picked", "auto")}
                            for x in c["candidates"]]} for c in view["children"]]
    return {"month": month, "scenes": view["scenes"], "can_generate": view["can_generate"], "reason": view["reason"],
            "children": kids, "link": _doc_link("observation", month)}


def generate_observation(state, month: str, child_ids: list[int] | None = None, overwrite: bool = False,
                         picks: dict[str, list[int]] | None = None, contexts: dict[str, str] | None = None) -> dict:
    with _db(state) as conn:
        job_id = start.start_observation(_app(state), conn, month, child_ids, picks, bool(overwrite), contexts)
    return {"job_id": job_id, "status": "queued", "link": _doc_link("observation", month)}


def _prefer(prefer: str | None) -> tuple[dict | None, str]:
    """prefer가 있으면 다른 값을 모두 그쪽으로 정하고, 없으면 값이 다를 때 내보내지 않고 목록을 돌려준다(서버가 {error, mismatches}로 바꿈)."""
    if prefer is None or prefer == "":
        return None, "current"
    if prefer not in hangul_export.CHOICES:
        raise Invalid("prefer는 document(문서에 적힌 값) 또는 current(지금 값)입니다")
    return {}, prefer


def export_journal_hangul(state, week: str | None = None, date: str | None = None, prefer: str | None = None) -> dict:
    wk = _week_of(week, date)
    choices, default = _prefer(prefer)
    with _db(state) as conn:
        r = hangul_export.export_journal(conn, state.data_dir, wk, choices, default)
    return {"path": r["path"], "reused": r["reused"], "link": _doc_link("journal", wk, label_tail=" 한글 내보내기")}


def export_observation_hangul(state, month: str, child_ids: list[int] | None = None, prefer: str | None = None) -> dict:
    docs.check_period("observation", month)
    choices, default = _prefer(prefer)
    with _db(state) as conn:
        r = hangul_export.export_observation(conn, state.data_dir, month, child_ids or None, choices, default)
    return {"folder": r["folder"], "files": [{"name": f["name"], "path": f["path"], "reused": f["reused"]} for f in r["files"]],
            "skipped": r["skipped"], "notes": r["notes"], "link": _doc_link("observation", month, label_tail=" 한글 내보내기")}


def export_notice_hangul(state, date: str, prefer: str | None = None) -> dict:
    day = _day(date)
    choices, default = _prefer(prefer)
    with _db(state) as conn:
        r = hangul_export.export_notice(conn, state.data_dir, day, choices, default)
    return {"path": r["path"], "reused": r["reused"], "link": _doc_link("notice", day, label_tail=" 한글 내보내기")}


def get_job(state, job_id: int) -> dict:
    with _db(state) as conn:
        job = jobs.get_job(conn, job_id)
    return _job_summary(job)


def _job_summary(job: dict) -> dict:
    steps = [{k: s.get(k) for k in ("name", "label", "status", "error", "reset_at")} for s in job["steps"]]
    bad = next((s for s in steps if s["status"] in ("failed", "quota")), None)
    return {"id": job["id"], "type": job["type"], "period": job["period"], "status": job["status"],
            "steps": steps, "error": bad["error"] if bad else None, "reset_at": bad["reset_at"] if bad else None}


def _job_link(job: dict) -> dict | None:
    """작업이 다루는 문서(알림장·보육일지·관찰일지) 또는 정책 제안으로 가는 링크. 모르는 종류면 None."""
    if job["type"] in docs.TYPES:
        return _doc_link(job["type"], job["period"])
    if job["type"] == "policy":
        return _link("settings", f"/settings/policy/{job['period']}", "정책 제안 보기")
    return None


def retry_job(state, job_id: int) -> dict:
    with _db(state) as conn:
        job = jobs.retry(_app(state), conn, job_id)
    out = _job_summary(job)
    link = _job_link(job)
    return {**out, **({"link": link} if link else {})}


def update_element(state, type: str, period: str, key: str, text: str) -> dict:
    docs.check_period(type, period)
    key = docs.clean_key(key)
    with _db(state) as conn:
        cur = _element(conn, state.data_dir, type, period, key)
        if cur is None:
            raise NotFound("그 글을 찾을 수 없습니다")
        info = versions.save_element(conn, state.data_dir, type, period, key, text, cur["hash"])
    return {"ok": True, "key": key, "edited": info["edited"], "version": info["version"],
            "link": _doc_link(type, period, key, f" '{key}'")}


# ---------- 아이 카드 ----------

def get_child_card(state, child_id: int) -> dict:
    with _db(state) as conn:
        ch.get_child(conn, child_id)
        row = conn.execute("SELECT body, updated_at FROM child_card WHERE child_id = ?", (child_id,)).fetchone()
    return {"child_id": child_id, "body": row["body"] if row else "", "updated_at": row["updated_at"] if row else None}


def update_child_card(state, child_id: int, body: str) -> dict:
    with _db(state) as conn:
        ch.get_child(conn, child_id)
        conn.execute("INSERT INTO child_card (child_id, body, generation_id, updated_at) VALUES (?, ?, NULL, ?) "
                     "ON CONFLICT(child_id) DO UPDATE SET body = excluded.body, generation_id = NULL, "
                     "updated_at = excluded.updated_at", (child_id, body, now()))
    return {"ok": True, "child_id": child_id}


def set_holiday(state, date: str, name: str = "") -> dict:
    day = daily.parse_day(str(date or "").strip())
    with _db(state) as conn:
        daily.set_holiday(conn, state.data_dir, day, name or "")
        info = holidays.holiday_info(conn, state.data_dir, day)
    return {"ok": True, "date": day.isoformat(), "holiday": info["name"], "holiday_source": info["source"],
            "link": _doc_link("notice", day.isoformat())}


# ---------- 정책 ----------

def propose_policy_change(state, doc: str, kind: str, request: str) -> dict:
    """정책 개정 작업을 시작한다(제안·시험까지). 적용은 화면에서 교사가 한다."""
    with _db(state) as conn:
        out = policy.create_revision(_app(state), conn, doc, kind, request)
    return {"revision_id": out["revision_id"], "job_id": out["job_id"], "status": "queued",
            "link": _link("settings", f"/settings/policy/{out['revision_id']}", "정책 제안 보기")}


def get_policy(state, doc: str | None = None, kind: str | None = None) -> dict:
    """doc·kind를 모두 주면 그 블록의 지금 글과 판 목록, 아니면 문서 넷 × 종류 둘의 지금 판 요약."""
    if doc is None and kind is None:
        with _db(state) as conn:
            ov = policy.overview(conn)
        return {"docs": [{"doc": d["doc"], "name": d["name"], "kinds": [
            {k: x[k] for k in ("kind", "name", "version", "updated_at")} for x in d["kinds"]]} for d in ov["docs"]]}
    if doc is None or kind is None:
        raise Invalid("doc과 kind를 함께 알려 주세요")
    policy.check_target(doc, kind)
    with _db(state) as conn:
        cur = policy.current_block(conn, doc, kind)
        vs = policy.list_versions(conn, doc, kind)["versions"]
    return {"doc": doc, "kind": kind, "name": policy.KINDS[kind],
            "current": {"version": cur["version"], "body": cur["body"], "updated_at": cur["updated_at"],
                        "is_default": cur["version"] == "default"},
            "versions": [{k: v[k] for k in ("version", "reason", "created_at")} for v in vs]}


def list_policy_revisions(state, doc: str | None = None, kind: str | None = None, limit: int = 10) -> dict:
    with _db(state) as conn:
        rows = policy.list_revisions(conn, doc or None, kind or None, limit)
    return {"revisions": [{**r, "link": _link("settings", f"/settings/policy/{r['id']}", "정책 제안 보기")} for r in rows]}


def get_policy_revision(state, revision_id: int) -> dict:
    with _db(state) as conn:
        out = policy.get_revision(conn, revision_id)
    r, job = out["revision"], out["job"]
    return {"id": r["id"], "doc": r["doc"], "kind": r["kind"], "status": r["status"], "request": r["request"],
            "proposed": r["proposed"], "explanation": r["explanation"], "change": r.get("change"),
            "problems": r.get("problems") or [], "review": r.get("review"),
            "tests": [{k: x.get(k) for k in ("label", "before", "after", "error")} for x in r.get("samples") or []],
            "base_version": r.get("base_version"), "current_version": out["current"]["version"],
            "job": {"id": job["id"], "status": job["status"]} if job else None,
            "link": _link("settings", f"/settings/policy/{r['id']}", "정책 제안 보기")}


# ---------- 이름 확인 ----------

def list_unresolved(state, date: str | None = None) -> dict:
    """지금 텀에서 이름이 명단과 안 맞은 장면. children은 고를 수 있는 아이(지금 텀)."""
    day = ch.check_date(date) if date else None
    with _db(state) as conn:
        term = terms.current_term(conn)
        if term is None:
            return {"count": 0, "items": [], "children": []}
        out = unresolved.list_unresolved(conn, day, term["id"])
        kids = conn.execute("SELECT c.id, c.short_name FROM term_child tc JOIN child c ON c.id = tc.child_id "
                            "WHERE tc.term_id = ? ORDER BY c.name, c.id", (term["id"],)).fetchall()
    items = [{k: i[k] for k in ("id", "date", "said_name", "scene", "play_name", "kind")} for i in out["items"]]
    return {"count": out["count"], "items": items, "children": [{"id": k["id"], "short_name": k["short_name"]} for k in kids],
            "dates": [{"date": d["date"], "count": d["count"]} for d in out["dates"]],
            **({"link": _doc_link("notice", out["dates"][0]["date"])} if out["dates"] else {})}


def resolve_unresolved(state, observation_id: int, subject: str, child_id: int | None = None) -> dict:
    with _db(state) as conn:
        out = unresolved.resolve(conn, observation_id, child_id, subject)
    # 알림장 화면의 '이름 확인' 상자는 2026-11-15 개편으로 빠졌다 → 그날 알림장으로 보낸다
    return {**out, "link": _doc_link("notice", out["date"])}


# ---------- 문서 버전 ----------

def list_document_versions(state, type: str, period: str) -> dict:
    docs.check_period(type, period)
    with _db(state) as conn:
        docs.refresh_one(conn, state.data_dir, type, period)
        vs = versions.list_versions(conn, type, period)
    return {"type": type, "period": period, "versions": vs, "link": _doc_link(type, period)}


def get_document_version(state, type: str, period: str, n: int) -> dict:
    docs.check_period(type, period)
    with _db(state) as conn:
        v = versions.get_version(conn, state.data_dir, type, period, n)
    return {"type": type, "period": period, "n": v["n"], "cause": v["cause"], "element_key": v["element_key"],
            "created_at": v["created_at"], "elements": [{"key": e["key"], "text": e["text"]} for e in v["elements"]]}


def restore_document_version(state, type: str, period: str, n: int) -> dict:
    docs.check_period(type, period)
    with _db(state) as conn:
        new = versions.restore(conn, state.data_dir, type, period, n)
    return {"ok": True, "restored_from": n, "version": new, "link": _doc_link(type, period, label_tail=" (되돌림)")}


# ---------- 텀 ----------

def _term_brief(term: dict) -> dict:
    return {k: term[k] for k in ("id", "name", "age_group", "start_date", "end_date", "is_current", "child_count", "active_count", "activities")}


def list_terms(state) -> dict:
    with _db(state) as conn:
        return {"terms": [_term_brief(x) for x in terms.list_terms(conn)]}


def get_term(state, term_id: int) -> dict:
    with _db(state) as conn:
        term = terms.get_term(conn, term_id, state.data_dir)
    return {**_term_brief(term), "children": [{k: c[k] for k in ("id", "short_name", "joined_on", "left_on")} for c in term["children"]]}


def update_term(state, term_id: int, name: str | None = None, activities: list[dict] | None = None) -> dict:
    """이름과 정기 활동(통째로)만 고친다. 연령은 바꿀 수 없다. 끝난 텀은 서비스가 막는다."""
    with _db(state) as conn:
        term = terms.update_term(conn, term_id, name=name, activities=activities)
    return {"term": _term_brief(term), "link": _link("children", "/children/terms", f"{term['name']} 텀")}


# ---------- 컴퓨터의 파일 ----------

def read_file(state, path: str, start: int = 0, pages: str | None = None) -> dict:
    return files.read_file(state.data_dir, path, start=start, pages=pages)


def list_folder(state, path: str | None = None, pattern: str | None = None) -> dict:
    return files.list_folder(state.data_dir, path, pattern)
