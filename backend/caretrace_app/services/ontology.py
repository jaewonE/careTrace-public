"""온톨로지(놀이·관찰·해석·근거·이어진 놀이) 읽기·쓰기.

core의 `journal_store.py`·`store.py`가 하던 일을 앱 스키마로 옮겼다. 일지 프롬프트의 `{{CONTEXT}}`와 `{{CLASS}}` 글이
core가 만든 것과 같아야 하므로 글 모양·고르는 규칙·판단 규칙은 core와 같게 둔다.

core와 다른 점(앱 스키마 때문)
- class_id → term_id, source_id(문서) → generation_id, 부르는 이름 = child.short_name.
- 보정 사전이 없다(이름 맞추기는 engine.context에 `corrections={}`를 넘긴다).
- 문서의 판·확정이 없어 모든 행이 유효하다(`current_*`·`valid_*` 뷰 대신 표를 그대로 읽는다). 해석은 언제나 "확정"으로 보인다.
- core는 DB 트리거가 막던 규칙을 앱 DB는 트리거가 없으므로 `save_interpretations`·`add_follow_up`·`save_extraction`이 코드로 검사한다
  (어긋나면 core와 같은 말의 ValueError).
- 다시 만들면 지운다: core는 새 판이 옛 판을 "대체됨"으로 만들어 조회에서 뺐다. 앱은 같은 일을 지우기로 한다
  (`save_extraction`은 그날의 놀이·관찰, `save_daily`는 그날의 날짜별 일지 해석, `save_weekly`는 그 주의 주간 해석).

이 모듈은 commit하지 않는다(호출한 쪽이 한다). 안쪽 저장은 SAVEPOINT로 묶어, 틀리면 그 호출만 되돌린다.
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import date as Date
from datetime import timedelta
from itertools import count

from ..engine import journal
from ..store.db import loads
from . import placeholder_names

WEEKS = 4          # 아이별 지난 기록을 거슬러 보는 기간
PER_CHILD = 10     # 아이마다 넣는 지난 기록 수(최근 것)
CLASS_DAYS = 14    # 반 전체 지난 기록 기간
NONE = "(없음)"

_savepoints = count(1)


# ---------- 작은 도구 ----------

def _d(d) -> str | None:
    return None if d is None else (d if isinstance(d, str) else d.isoformat())


def _md(d: str) -> str:
    x = Date.fromisoformat(d)
    return f"{x.month}/{x.day}"


def _shift(d, days: int) -> str:
    return (Date.fromisoformat(_d(d)) + timedelta(days=days)).isoformat()


@contextmanager
def _savepoint(conn: sqlite3.Connection):
    """SAVEPOINT로 묶는다. 안에서 다시 불러도 된다. 예외가 나면 이 안의 쓰기만 되돌린다."""
    name = f"ont{next(_savepoints)}"
    conn.execute(f"SAVEPOINT {name}")
    try:
        yield
    except BaseException:
        conn.execute(f"ROLLBACK TO {name}")
        conn.execute(f"RELEASE {name}")
        raise
    else:
        conn.execute(f"RELEASE {name}")


def _ph(n: int) -> str:
    return ",".join("?" * n)


# ---------- 반 정보 ----------

def roster(conn: sqlite3.Connection, term_id: int, day) -> dict[str, int]:
    """그날 그 텀의 활성 아이 {short_name: child_id}. 순서는 term_child에 넣은 순서."""
    day = _d(day)
    return {r["short_name"]: r["id"] for r in conn.execute(
        "SELECT c.id, c.short_name FROM term_child tc JOIN child c ON c.id = tc.child_id "
        "WHERE tc.term_id = ? AND tc.joined_on <= ? AND (tc.left_on IS NULL OR tc.left_on >= ?) ORDER BY tc.rowid",
        (term_id, day, day))}


def names_of(conn: sqlite3.Connection, term_id: int) -> dict[int, str]:
    """텀에 한 번이라도 있던 아이 {child_id: short_name}. 지난 기록의 이름을 붙일 때 쓴다."""
    return {r["child_id"]: r["short_name"] for r in conn.execute(
        "SELECT tc.child_id, c.short_name FROM term_child tc JOIN child c ON c.id = tc.child_id "
        "WHERE tc.term_id = ? ORDER BY tc.rowid", (term_id,))}


def class_profile(conn: sqlite3.Connection, term_id: int, day) -> dict:
    """알림장·맥락 추출 프롬프트의 `{{CLASS}}`에 넣을 것. engine.notice.class_text()가 글로 바꾼다.
    core `store.class_profile`과 같은 모양이다. 오타 사전이 없어 corrections는 비어 있다."""
    row = conn.execute("SELECT * FROM term WHERE id = ?", (term_id,)).fetchone()
    if row is None:
        raise ValueError(f"텀 {term_id} 없음")
    return {"name": row["name"], "age_group": row["age_group"], "children": list(roster(conn, term_id, day)),
            "activities": loads(row["activities"], []) or [], "corrections": []}


# ---------- 맥락 저장 ----------

def _day_interpretation_ids(conn: sqlite3.Connection, term_id: int, day: str, task: str) -> list[int]:
    return [r[0] for r in conn.execute(
        "SELECT i.id FROM interpretation i JOIN generation g ON g.id = i.generation_id "
        "WHERE i.term_id = ? AND i.date = ? AND g.task = ?", (term_id, day, task))]


def _delete_interpretations(conn: sqlite3.Connection, ids: list[int]) -> None:
    if ids:
        q = _ph(len(ids))
        conn.execute(f"DELETE FROM follow_up WHERE interpretation_id IN ({q})", ids)
        conn.execute(f"DELETE FROM interpretation_evidence WHERE interpretation_id IN ({q})", ids)
        conn.execute(f"DELETE FROM interpretation WHERE id IN ({q})", ids)


def save_extraction(conn: sqlite3.Connection, term_id: int, day, generation_id: int | None, plays: list[dict],
                    observations: list[dict]) -> dict:
    """그날의 놀이·관찰을 저장한다. 그날(term_id·date)의 기존 것을 먼저 지우고 새로 넣는다(한 SAVEPOINT).

    지우는 것: 그날의 관찰·놀이, 그 관찰을 근거로 쓴 interpretation_evidence 행, 그 놀이를 가리키는 follow_up 행,
    그리고 그날의 날짜별 일지 generation에서 나온 해석(interpretation.date = day, generation.task = 'journal_day')과
    그 해석의 근거·follow_up.
    남기는 것: 다른 날의 해석(날짜별 일지 해석이든 주간 해석이든)은 그대로 둔다. 다만 그날 관찰을 근거로 쓴 연결만 빠진다
    (다른 날 해석의 비교 근거가 빠질 수 있고, 주간 흥미 해석의 근거가 줄어들 수 있다). 해석 자체는 지우지 않는다.
    같은 날 주간 해석(task = 'journal_week', date = day)도 남는다.
    generation 행은 지우지 않는다.

    plays:        [{"key": "p1", "name", "setting", "materials": [..], "support", "cause"}]
    observations: [{"subject": "child"|"class"|"unresolved", "child_id", "said_name", "play": "p1" 또는 None,
                    "kind": "play"|"routine"|"home", "scene"}]
    돌려주는 것: {"plays": {key: 놀이 id}, "observations": [관찰 id…], "removed": {"plays", "observations", "evidence"(지운 해석에 딸린 것은 빼고 센다),
                  "follow_ups", "interpretations"}}
    core와 같은 규칙(DB 트리거가 막던 것)을 코드로 검사해 어긋나면 ValueError(그 호출은 되돌림): 놀이 이름표가 없음,
    kind=play인데 놀이 없음(또는 그 반대), 대상과 child_id·said_name 불일치, 그날 텀에 없는 아이.
    """
    day = _d(day)
    active = set(roster(conn, term_id, day).values())
    observations = placeholder_names.expand_observations(conn, term_id, day, observations)   # 'OO'/'00' 장면은 아이마다 복사
    with _savepoint(conn):
        removed = delete_day(conn, term_id, day)
        ids: dict[str, int] = {}
        for p in plays:
            ids[p["key"]] = conn.execute(
                "INSERT INTO play (term_id, date, name, setting, materials, support, cause, generation_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (term_id, day, p["name"], p.get("setting"), json.dumps(p.get("materials", []), ensure_ascii=False),
                 p.get("support", ""), p.get("cause", ""), generation_id)).lastrowid
        obs_ids = []
        for o in observations:
            if o.get("play") and o["play"] not in ids:
                raise ValueError(f"관찰이 놀이 목록에 없는 '{o['play']}'를 가리킴")
            subject, child_id, said = o["subject"], o.get("child_id"), o.get("said_name")
            kind = o.get("kind", "play" if o.get("play") else "routine")
            if kind not in ("play", "routine", "home"):
                raise ValueError(f"관찰 종류가 올바르지 않음: {kind}")
            if (kind == "play") != bool(o.get("play")):
                raise ValueError("놀이 관찰에만 놀이가 있어야 함")
            if not ((subject == "child" and child_id is not None and said is None)
                    or (subject == "class" and child_id is None and said is None)
                    or (subject == "unresolved" and child_id is None and said is not None)):
                raise ValueError(f"관찰 대상({subject})과 아이·적힌 이름이 맞지 않음")
            if child_id is not None and child_id not in active:
                raise ValueError("관찰 날짜에 그 아이가 반에 없음")
            obs_ids.append(conn.execute(
                "INSERT INTO observation (term_id, date, subject, child_id, said_name, play_id, kind, scene, generation_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (term_id, day, subject, child_id, said, ids.get(o.get("play")), kind, o["scene"], generation_id)).lastrowid)
    return {"plays": ids, "observations": obs_ids, "removed": removed}


def delete_day(conn: sqlite3.Connection, term_id: int, day) -> dict[str, int]:
    """그날의 놀이·관찰과 거기에 매달린 것을 지운다(save_extraction의 지우기. 자세한 범위는 그 docstring)."""
    day = _d(day)
    obs = [r[0] for r in conn.execute("SELECT id FROM observation WHERE term_id = ? AND date = ?", (term_id, day))]
    plays = [r[0] for r in conn.execute("SELECT id FROM play WHERE term_id = ? AND date = ?", (term_id, day))]
    interps = _day_interpretation_ids(conn, term_id, day, "journal_day")
    removed = {"plays": len(plays), "observations": len(obs), "evidence": 0, "follow_ups": 0, "interpretations": len(interps)}
    with _savepoint(conn):
        _delete_interpretations(conn, interps)
        if obs:
            removed["evidence"] = conn.execute(
                f"DELETE FROM interpretation_evidence WHERE observation_id IN ({_ph(len(obs))})", obs).rowcount
        if plays:
            removed["follow_ups"] = conn.execute(
                f"DELETE FROM follow_up WHERE play_id IN ({_ph(len(plays))})", plays).rowcount
        if obs:
            conn.execute(f"DELETE FROM observation WHERE id IN ({_ph(len(obs))})", obs)
        if plays:
            conn.execute(f"DELETE FROM play WHERE id IN ({_ph(len(plays))})", plays)
    return removed


# ---------- 해석 ----------

def _term_row(conn: sqlite3.Connection, term_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM term WHERE id = ?", (term_id,)).fetchone()
    if row is None:
        raise ValueError(f"텀 {term_id} 없음")
    return row


def _active_on(conn: sqlite3.Connection, term_id: int, child_id: int, day: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM term_child WHERE term_id = ? AND child_id = ? AND joined_on <= ? "
        "AND (left_on IS NULL OR left_on >= ?)", (term_id, child_id, day, day)).fetchone() is not None


def save_interpretations(conn: sqlite3.Connection, term_id: int, generation_id: int | None,
                         items: list[dict]) -> list[int]:
    """해석들을 근거와 함께 저장한다(한 SAVEPOINT, 하나라도 틀리면 모두 취소).

    item: {"subject": "child"|"class", "child_id", "text", "curriculum": '영역|내용범주|내용' 또는 None,
           "change": "first"|"extended"|None, "plan": "", "date": 해석 날짜,
           "evidence": [(observation_id, "current"|"compared"), ...]}
    core는 코드 검사(지금 장면 근거, 확장의 비교 대상, 개정안 내용표, 관찰이 있음)와 DB 트리거 검사를 했다.
    앱에는 트리거가 없어 여기서 같은 순서·같은 말로 검사한다:
      - 해석 날짜에 그 아이가 텀에 없음
      - 이름 미확인 관찰은 근거가 될 수 없음
      - 반 전체 해석의 근거는 그 텀의 관찰만 / 아이 해석의 근거는 그 아이의 관찰만
      - 반 전체의 변화는 반 전체 관찰로만 판단함
      - 해석보다 나중의 관찰은 근거가 될 수 없음
      - 비교 대상은 변화 해석에만, 해석 날짜보다 이전의 관찰만
    """
    term = _term_row(conn, term_id)
    valid_codes = set(journal.codes(term["age_group"]))
    out = []
    with _savepoint(conn):
        for it in items:
            ev = [(o, r) for o, r in it["evidence"]]
            roles = [r for _, r in ev]
            if "current" not in roles:
                raise ValueError(f"해석 '{it['text'][:20]}'에 지금 장면 근거가 없음")
            if it.get("change") == "extended" and "compared" not in roles:
                raise ValueError(f"해석 '{it['text'][:20]}'은 확장인데 비교한 이전 관찰이 없음")
            code = it.get("curriculum")
            if code and code.rstrip(".") not in valid_codes:
                raise ValueError(f"개정안 내용 '{code}'이 {term['name']}({term['age_group']}) 표에 없음")
            obs = {}
            for o, _ in ev:
                row = conn.execute("SELECT * FROM observation WHERE id = ?", (o,)).fetchone()
                if row is None:
                    raise ValueError(f"관찰 {o}은 없음")
                obs[o] = row
            subject, child_id, date = it["subject"], it.get("child_id"), _d(it.get("date"))
            if subject not in ("child", "class") or (subject == "child") != (child_id is not None):
                raise ValueError("해석 대상(child·class)과 아이가 맞지 않음")
            if date is None:
                raise ValueError("해석 날짜가 없음")
            if child_id is not None and not _active_on(conn, term_id, child_id, date):
                raise ValueError("해석 날짜에 그 아이가 반에 없음")
            change = it.get("change")
            for o, role in ev:
                row = obs[o]
                if row["subject"] == "unresolved":
                    raise ValueError("이름 미확인 관찰은 근거가 될 수 없음")
                if subject == "class" and row["term_id"] != term_id:
                    raise ValueError("반 전체에 대한 해석의 근거는 그 반의 관찰만 됨")
                if subject == "child" and (row["child_id"] is None or row["child_id"] != child_id):
                    raise ValueError("아이에 대한 해석의 근거는 그 아이의 관찰만 됨")
                if subject == "class" and change is not None and row["subject"] != "class":
                    raise ValueError("반 전체의 변화는 반 전체 관찰로만 판단함")
                if row["date"] > date:
                    raise ValueError("해석보다 나중의 관찰은 근거가 될 수 없음")
                if role == "compared" and change is None:
                    raise ValueError("비교 대상은 변화 해석에만 붙임")
                if role == "compared" and row["date"] >= date:
                    raise ValueError("비교 대상은 해석 날짜보다 이전의 관찰이어야 함")
            iid = conn.execute(
                "INSERT INTO interpretation (term_id, date, subject, child_id, text, curriculum, change, plan, generation_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (term_id, date, subject, child_id, it["text"], code.rstrip(".") if code else None, change,
                 it.get("plan", ""), generation_id)).lastrowid
            conn.executemany("INSERT INTO interpretation_evidence (interpretation_id, observation_id, role) "
                             "VALUES (?, ?, ?)", [(iid, o, r) for o, r in ev])
            out.append(iid)
    return out


# ---------- 해석에서 이어진 놀이 ----------

def add_follow_up(conn: sqlite3.Connection, interpretation_id: int, play_id: int, basis: str) -> str:
    """지원 계획 → 실제 놀이 연결. 새로 저장하면 basis와 상관없이 바로 확정(confirmed)이다도 승인 없이 확정, basis에는 모델이 판단했다는 것이 남는다). 교사는 나중에 거부(rejected)할 수 있다.
    이미 판단이 있으면(거부 포함) 바꾸지 않고 그 상태를 돌려준다.
    core의 트리거 규칙: 지원 계획이 있는 해석에만, 같은 텀의 놀이만, 해석보다 나중의 놀이만(어긋나면 ValueError)."""
    old = conn.execute("SELECT status FROM follow_up WHERE interpretation_id = ? AND play_id = ?",
                       (interpretation_id, play_id)).fetchone()
    if old:
        return old["status"]
    it = conn.execute("SELECT * FROM interpretation WHERE id = ?", (interpretation_id,)).fetchone()
    play = conn.execute("SELECT * FROM play WHERE id = ?", (play_id,)).fetchone()
    if it is None or play is None:
        raise ValueError("해석이나 놀이가 없음")
    if not it["plan"]:
        raise ValueError("지원 계획이 없는 해석에는 이어진 놀이를 붙일 수 없음")
    if play["term_id"] != it["term_id"]:
        raise ValueError("이어진 놀이는 같은 반의 놀이여야 함")
    if play["date"] <= it["date"]:
        raise ValueError("이어진 놀이는 해석보다 나중이어야 함")
    conn.execute("INSERT INTO follow_up (interpretation_id, play_id, status, basis) VALUES (?, ?, 'confirmed', ?)",
                 (interpretation_id, play_id, basis))
    return "confirmed"


def set_follow_up(conn: sqlite3.Connection, interpretation_id: int, play_id: int, status: str) -> None:
    """후보를 확정(confirmed)하거나 거부(rejected)한다."""
    if not conn.execute("UPDATE follow_up SET status = ? WHERE interpretation_id = ? AND play_id = ?",
                        (status, interpretation_id, play_id)).rowcount:
        raise ValueError("이어진 놀이 판단 없음")


def open_plans(conn: sqlite3.Connection, term_id: int, until) -> list[dict]:
    """지원 계획이 있는데 아직 확정된 이어진 놀이가 없는 해석(주간 계획의 '아직 실행하지 않은 계획')."""
    return [dict(r) for r in conn.execute(
        "SELECT i.* FROM interpretation i WHERE i.term_id = ? AND i.plan <> '' AND i.date <= ? "
        "AND NOT EXISTS (SELECT 1 FROM follow_up f WHERE f.interpretation_id = i.id AND f.status = 'confirmed') "
        "ORDER BY i.date, i.id", (term_id, _d(until)))]


# ---------- 조회 ----------

def _where(o) -> str:
    if o["play_name"]:
        return o["play_name"]
    return {"routine": "일상", "home": "가정"}.get(o["kind"], o["kind"])


def _obs(conn: sqlite3.Connection, sql: str, args) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT o.*, p.name AS play_name FROM observation o LEFT JOIN play p ON p.id = o.play_id " + sql, args)]


def _interpretations_of(conn: sqlite3.Connection, observation_ids: list[int]) -> dict[int, list[dict]]:
    if not observation_ids:
        return {}
    rows = conn.execute(
        f"SELECT e.observation_id, e.role, i.* FROM interpretation_evidence e "
        f"JOIN interpretation i ON i.id = e.interpretation_id "
        f"WHERE e.observation_id IN ({_ph(len(observation_ids))}) ORDER BY i.date, i.id", observation_ids).fetchall()
    out: dict[int, list[dict]] = {}
    for r in rows:
        out.setdefault(r["observation_id"], []).append({**dict(r), "document_status": "final"})  # 앱에는 확정 단계가 없다
    return out


def child_timeline(conn: sqlite3.Connection, child_id: int, start, end) -> list[dict]:
    """한 아이의 관찰을 시간순으로, 놀이와 그 관찰을 근거로 한 해석과 함께. 텀이 바뀌어도 이어진다.
    관찰마다 "interpretations"(그 아이에 대한 해석만. 각각 role과 document_status='final' 포함)."""
    obs = [dict(r) for r in conn.execute(
        "SELECT o.*, p.name AS play_name, p.setting, p.materials FROM observation o "
        "LEFT JOIN play p ON p.id = o.play_id WHERE o.subject = 'child' AND o.child_id = ? AND o.date BETWEEN ? AND ? "
        "ORDER BY o.date, o.id", (child_id, _d(start), _d(end)))]
    interp = _interpretations_of(conn, [o["id"] for o in obs])
    for o in obs:
        o["materials"] = json.loads(o["materials"]) if o["materials"] else []
        o["interpretations"] = [i for i in interp.get(o["id"], []) if i["subject"] == "child"]
    return obs


# ---------- 날짜별 일지 ----------

def daily_context(conn: sqlite3.Connection, term_id: int, day) -> tuple[str, dict[str, int]]:
    """오늘 장면(T) + 오늘 나온 아이별 지난 기록(P, 해석 포함) + 반 전체 지난 기록(P). → (글, {이름표: 관찰 id})"""
    day = _d(day)
    names, refs = names_of(conn, term_id), {}
    today = _obs(conn, "WHERE o.term_id = ? AND o.date = ? ORDER BY o.id", (term_id, day))
    L = ["## 오늘 기록된 장면"]
    for i, o in enumerate(today, 1):
        refs[f"T{i}"] = o["id"]
        who = names.get(o["child_id"]) if o["subject"] == "child" else "반 전체" if o["subject"] == "class" else f"이름 확인 전: {o['said_name']}"
        L.append(f"T{i} [{who}] ({_where(o)}) {o['scene']}")
    if not today:
        L.append(NONE)
    p = 0
    kids = list(dict.fromkeys(o["child_id"] for o in today if o["subject"] == "child"))
    L += ["", f"## 아이별 지난 기록 (오늘 나온 아이, 최근 {WEEKS}주 중 최근 {PER_CHILD}개)"]
    for c in kids:
        tl = child_timeline(conn, c, _shift(day, -7 * WEEKS), _shift(day, -1))[-PER_CHILD:]
        L.append(f"### {names.get(c, '?')}")
        if not tl:
            L.append("(지난 기록 없음)")
        for o in tl:
            p += 1
            refs[f"P{p}"] = o["id"]
            L.append(f"P{p} {_md(o['date'])} ({_where(o)}) {o['scene']}")
            for it in o.get("interpretations") or []:
                L.append(f"    └ 그때의 해석(확정): {it['text']}")  # 앱에는 확정 단계가 없어 언제나 "확정"
    if not kids:
        L.append(NONE)
    past = _obs(conn, "WHERE o.term_id = ? AND o.subject = 'class' AND o.date BETWEEN ? AND ? ORDER BY o.date, o.id",
                (term_id, _shift(day, -CLASS_DAYS), _shift(day, -1)))
    L += ["", f"## 반 전체 지난 기록 (최근 {CLASS_DAYS // 7}주)"]
    for o in past:
        p += 1
        refs[f"P{p}"] = o["id"]
        L.append(f"P{p} {_md(o['date'])} ({_where(o)}) {o['scene']}")
    if not past:
        L.append(NONE)
    return "\n".join(L), refs


def daily_items(conn: sqlite3.Connection, day, out: dict, refs: dict[str, int]) -> tuple[list[dict], list[str]]:
    """일지 출력 → save_interpretations 항목. 규칙에 안 맞는 연결은 버리고 notes에 남긴다.

    문단 근거(T)가 모두 한 아이의 장면이면 그 아이에 대한 해석, 아니면 반 전체에 대한 해석.
    반 전체 문단이 한 아이의 변화를 다루면(그 아이의 T와 P가 함께 있으면) 그 아이에 대한 해석을 하나 더 만든다.
    변화: 처음 = 비교 대상 없이, 확장 = 같은 대상(같은 아이 / 반 전체끼리)의 앞선 날 장면과 비교할 때만."""
    ids = [v for v in refs.values()]
    info = {r["id"]: dict(r) for r in conn.execute(
        f"SELECT id, subject, child_id, date FROM observation WHERE id IN ({_ph(len(ids))})", ids)} if ids else {}
    day, items, notes = _d(day), [], []
    for n, para in enumerate(out.get("paragraphs") or [], 1):
        cur = [refs[x] for x in para.get("evidence") or [] if x in refs and x.startswith("T") and refs[x] in info]
        comp = [refs[x] for x in para.get("compared") or [] if x in refs and x.startswith("P") and refs[x] in info]
        bad = [x for x in (para.get("evidence") or []) + (para.get("compared") or []) if x not in refs]
        if bad:
            notes.append(f"{n}번 문단: 없는 이름표 {bad}")
        unresolved = [o for o in cur if info[o]["subject"] == "unresolved"]
        cur = [o for o in cur if o not in unresolved]
        if unresolved:
            notes.append(f"{n}번 문단: 이름 확인 전 장면은 근거에서 뺌")
        if not cur:
            notes.append(f"{n}번 문단: 오늘 장면 근거 없음 → 해석 저장 안 함")
            continue
        change = para.get("change") or None
        if change in ("none", ""):
            change = None
        if change not in (None, "first", "extended"):
            notes.append(f"{n}번 문단: 변화 값 '{change}' 무시")
            change = None
        base = {"text": para.get("text", "").strip(), "curriculum": para.get("curriculum") or None, "date": day}
        first = len(items)
        kids = {info[o]["child_id"] for o in cur if info[o]["subject"] == "child"}
        all_child = all(info[o]["subject"] == "child" for o in cur)

        def judged(subject, child, current):
            """그 대상에 맞는 비교 대상만 남기고 변화를 정한다."""
            mine = [o for o in comp if info[o]["date"] < day and
                    (info[o]["subject"] == "child" and info[o]["child_id"] == child if subject == "child"
                     else info[o]["subject"] == "class")]
            ch = change
            if subject == "class" and any(info[o]["subject"] != "class" for o in current):
                ch = None  # 반 전체의 변화는 반 전체 관찰끼리만
            if ch == "extended" and not mine:
                ch = None
            if ch != "extended":
                mine = []
            return {**base, "subject": subject, "child_id": child, "change": ch,
                    "evidence": [(o, "current") for o in current] + [(o, "compared") for o in mine]}

        if all_child and len(kids) == 1:
            it = judged("child", next(iter(kids)), cur)
            items.append(it)
        else:
            it = judged("class", None, cur)
            items.append(it)
            for c in sorted(kids):  # 반 전체 문단 안의 한 아이 변화
                mine_cur = [o for o in cur if info[o]["subject"] == "child" and info[o]["child_id"] == c]
                extra = judged("child", c, mine_cur)
                if extra["change"]:
                    items.append(extra)
        if change and not any(x["change"] for x in items[first:]):
            notes.append(f"{n}번 문단: 변화 '{change}'를 뒷받침할 같은 대상의 이전 장면이 없어 변화 판단을 뺌")
    return items, notes


def _save_items(conn: sqlite3.Connection, term_id: int, generation_id: int | None,
                items: list[dict]) -> tuple[list[int], list[str]]:
    """해석을 하나씩 저장한다. 하나가 규칙에 걸리면 그것만 빼고 notes에 남긴다."""
    ids, notes = [], []
    for it in items:
        try:
            ids += save_interpretations(conn, term_id, generation_id, [it])
        except (ValueError, sqlite3.Error) as e:
            notes.append(f"해석 저장 안 함 '{it['text'][:20]}…': {e}")
    return ids, notes


def save_daily(conn: sqlite3.Connection, term_id: int, day, generation_id: int | None, out: dict,
               refs: dict[str, int]) -> dict:
    """날짜별 일지 출력 → 해석 저장. → {"interpretations": [id…], "notes": [...]}
    core는 새 문서 판이 옛 판을 대체했다. 앱은 같은 날의 날짜별 일지 해석(generation.task = 'journal_day')을
    근거·follow_up과 함께 먼저 지우고 새로 넣는다. 다른 날·주간 해석은 건드리지 않는다."""
    day = _d(day)
    items, notes = daily_items(conn, day, out, refs)
    with _savepoint(conn):
        _delete_interpretations(conn, _day_interpretation_ids(conn, term_id, day, "journal_day"))
        ids, more = _save_items(conn, term_id, generation_id, items)
    return {"interpretations": ids, "notes": notes + more}


# ---------- 주간 일지 ----------

def weekly_context(conn: sqlite3.Connection, term_id: int, start, end) -> tuple[str, dict[str, tuple[str, int]]]:
    """이번 주 해석(I) + 아직 이어지지 않은 지원 계획(L) + 이번 주 놀이(W). → (글, {이름표: (종류, id)})
    "이번 주 해석"은 날짜별 일지 generation(task = 'journal_day')에서 나온 것만."""
    start, end = _d(start), _d(end)
    names, refs = names_of(conn, term_id), {}
    rows = conn.execute(
        "SELECT i.* FROM interpretation i JOIN generation g ON g.id = i.generation_id "
        "WHERE i.term_id = ? AND g.task = 'journal_day' AND i.date BETWEEN ? AND ? ORDER BY i.date, i.id",
        (term_id, start, end)).fetchall()
    L = ["## 이번 주 해석 (날짜별 일지에서)"]
    for n, r in enumerate(rows, 1):
        refs[f"I{n}"] = ("interpretation", r["id"])
        who = names.get(r["child_id"], "?") if r["subject"] == "child" else "반 전체"
        ch = {"first": " (처음 보인 모습)", "extended": " (전보다 나아간 모습)"}.get(r["change"], "")
        L.append(f"I{n} {_md(r['date'])} [{who}]{ch} {r['text']}")
    if not rows:
        L.append(NONE)
    plans = [r for r in open_plans(conn, term_id, _shift(start, -1)) if r["subject"] == "class"]
    L += ["", "## 아직 이어지지 않은 지원 계획 (지난 주간 일지에서)"]
    for n, r in enumerate(plans, 1):
        refs[f"L{n}"] = ("interpretation", r["id"])
        L.append(f"L{n} {_md(r['date'])} 흥미: {r['text']} / 계획: {r['plan']}")
    if not plans:
        L.append(NONE)
    plays = conn.execute("SELECT * FROM play WHERE term_id = ? AND date BETWEEN ? AND ? ORDER BY date, id",
                         (term_id, start, end)).fetchall()
    L += ["", "## 이번 주 놀이"]
    for n, r in enumerate(plays, 1):
        refs[f"W{n}"] = ("play", r["id"])
        L.append(f"W{n} {_md(r['date'])} {r['name']}")
    if not plays:
        L.append(NONE)
    return "\n".join(L), refs


def weekly_items(conn: sqlite3.Connection, end, out: dict, refs: dict) -> tuple[list[dict], list[tuple[int, int]], list[str]]:
    """주간 출력 → (흥미별 반 전체 해석 항목, [(계획 해석 id, 놀이 id)], notes).
    흥미의 근거는 고른 이번 주 해석(I)들의 지금 장면 근거를 모은 것이다."""
    items, follows, notes = [], [], []
    for n, x in enumerate(out.get("interests") or [], 1):
        iids = [refs[k][1] for k in x.get("evidence") or [] if k in refs and refs[k][0] == "interpretation" and k.startswith("I")]
        obs = sorted({r["observation_id"] for r in conn.execute(
            f"SELECT e.observation_id FROM interpretation_evidence e JOIN observation o ON o.id = e.observation_id "
            f"WHERE e.role = 'current' AND e.interpretation_id IN ({_ph(len(iids))})", iids)}) if iids else []
        if not obs:
            notes.append(f"흥미 {n}: 이번 주 해석 근거 없음 → 저장 안 함")
            continue
        items.append({"subject": "class", "child_id": None, "text": (x.get("interest") or "").strip(), "curriculum": None,
                      "change": None, "plan": (x.get("plan") or "").strip(), "date": _d(end),
                      "evidence": [(o, "current") for o in obs]})
    for x in out.get("followed") or []:
        plan, plays = refs.get(x.get("plan", "")), [refs.get(k) for k in x.get("plays") or []]
        if not plan or not plan[0] == "interpretation" or not x.get("plan", "").startswith("L"):
            notes.append(f"이어진 놀이: 없는 계획 이름표 {x.get('plan')!r}")
            continue
        for k, pl in zip(x.get("plays") or [], plays):
            if pl and pl[0] == "play":
                follows.append((plan[1], pl[1]))
            else:
                notes.append(f"이어진 놀이: 없는 놀이 이름표 {k!r}")
    return items, follows, notes


def save_weekly(conn: sqlite3.Connection, term_id: int, start, end, generation_id: int | None, out: dict,
                refs: dict) -> dict:
    """흥미 → 지원 계획이 있는 반 전체 해석, 이어진 놀이 → 바로 확정(confirmed, basis match).
    → {"interpretations", "follow_ups"(상태 목록), "auto_confirmed"(이번에 새로 확정한 건수), "notes"}
    core는 새 문서 판이 옛 판을 대체했다. 앱은 같은 주(해석 날짜 = end, generation.task = 'journal_week')의 옛 해석을
    근거·follow_up과 함께 먼저 지우고 새로 넣는다. start는 core와 같은 인자 모양을 위해 받는다."""
    end = _d(end)
    items, follows, notes = weekly_items(conn, end, out, refs)
    with _savepoint(conn):
        _delete_interpretations(conn, _day_interpretation_ids(conn, term_id, end, "journal_week"))
        ids, more = _save_items(conn, term_id, generation_id, items)
        states, fresh = [], 0
        for plan, play in follows:
            try:
                with _savepoint(conn):
                    existed = conn.execute("SELECT 1 FROM follow_up WHERE interpretation_id = ? AND play_id = ?",
                                           (plan, play)).fetchone()
                    states.append(add_follow_up(conn, plan, play, "match"))
                    fresh += 0 if existed else 1
            except (ValueError, sqlite3.Error) as e:
                more.append(f"이어진 놀이 저장 안 함 (계획 {plan} → 놀이 {play}): {e}")
    return {"interpretations": ids, "follow_ups": states, "auto_confirmed": fresh, "notes": notes + more}
