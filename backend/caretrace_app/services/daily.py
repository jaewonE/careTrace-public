"""하루 작업(알림장 → 기록 뽑기 → 날짜별 일지). core `workflow.py`의 같은 일을 앱 자료(문서·DB)로 한다.

단계 함수는 각각 새 연결로 일하고 끝에 commit한다. 모델을 부르기 전에 generation 행을 먼저 남기고(commit),
실패하면 그 행에 오류를 적는다(ok=0). 모든 문서 쓰기는 versions를 지난다.
"""

import hashlib
import json
import re
from datetime import date, timedelta
from pathlib import Path

from ..engine import blocks as blocks_mod
from ..engine import context as ctx
from ..engine import journal
from ..engine import notice as notice_mod
from ..llm import BadOutput
from ..store import docs
from ..store.db import connect, dumps, loads
from . import formats, holidays, ontology, outputs, placeholder_names, versions
from .errors import Invalid, NotFound
from .llm_pick import pick
from .outputs import Prepared

STEPS = ("notice", "context", "journal_day")
LABELS = {"notice": "알림장 쓰기", "context": "기록 뽑기", "journal_day": "날짜별 일지 쓰기"}


# ---------- 읽기 도구 ----------

def parse_day(period: str) -> date:
    docs.check_period("notice", period)
    return date.fromisoformat(period)


def set_holiday(conn, data_dir: Path, day: date, name: str) -> dict:
    """쉬는 날 지정(이름 있음) 또는 교사 지정 해제(빈 이름; 등록 공휴일이면 "이 날도 작성하기"). → 그날 문서.
    REST `PUT /api/notice/{date}/holiday`와 채팅 도구 `set_holiday`가 같이 쓴다."""
    period = day.isoformat()
    name = " ".join(name.splitlines()).strip()
    values = {"holiday": name, "workday": "yes" if not name and holidays.public_name(conn, day) else None}
    row = conn.execute("SELECT id FROM term WHERE start_date <= ? AND (end_date IS NULL OR end_date >= ?) "
                       "ORDER BY start_date DESC LIMIT 1", (period, period)).fetchone()
    if row and not docs.doc_path(data_dir, "notice", period).is_file():
        values["term"] = str(row["id"])
    versions.set_meta(conn, data_dir, "notice", period, values)
    return docs.get_document(conn, data_dir, "notice", period)


def term_for(conn, day: date) -> dict:
    """그 날짜를 포함하는 텀. 없으면 Invalid."""
    row = conn.execute(
        "SELECT * FROM term WHERE start_date <= ? AND (end_date IS NULL OR end_date >= ?) "
        "ORDER BY start_date DESC LIMIT 1", (day.isoformat(), day.isoformat())).fetchone()
    if row is None:
        raise Invalid("이 날짜가 속한 텀이 없습니다")
    return dict(row)


def read_day(conn, data_dir: Path, day: date) -> dict | None:
    try:
        return docs.get_document(conn, data_dir, "notice", day.isoformat())
    except NotFound:
        return None


def read_journal(conn, data_dir: Path, day: date) -> dict | None:
    """그날 일지의 원본인 주 문서."""
    try:
        return docs.get_document(conn, data_dir, "journal", docs._iso_week(day))
    except NotFound:
        return None


def journal_element(conn, data_dir: Path, day: date) -> dict | None:
    return next((e for e in (read_journal(conn, data_dir, day) or {}).get("elements", [])
                 if e["key"] == docs.day_key(day)), None)


def element_text(doc: dict | None, key: str) -> str:
    for e in (doc or {}).get("elements", []):
        if e["key"] == key:
            return e["text"]
    return ""


def notice_text_of(doc: dict | None) -> str:
    """그날 문서의 `알림장: X` 요소들을 `### X\\n글`로 다시 이어 붙인 것(교사가 고친 글 반영)."""
    parts = []
    for e in (doc or {}).get("elements", []):
        if e["kind"] == "notice":
            parts.append(f"### {e['key'].split(':', 1)[1].strip()}\n{e['text']}")
    return "\n\n".join(parts)


def check_ready(conn, data_dir: Path, day: date) -> tuple[dict, dict]:
    """만들기 전 검사: 텀, 메모, 쉬는 날. → (텀, 문서)"""
    term = term_for(conn, day)
    doc = read_day(conn, data_dir, day)
    if holidays.holiday_name(conn, data_dir, day):
        raise Invalid("쉬는 날로 지정된 날짜입니다")
    if not element_text(doc, "메모").strip():
        raise Invalid("메모가 비어 있습니다")
    return term, doc


def check_element(element: str) -> str:
    """요소 하나만 다시 만들 때의 요소 키 검사. 알림장 요소(`알림장: 이름`)만 된다."""
    key = (element or "").strip()
    if not key.startswith("알림장:") or not key.split(":", 1)[1].strip():
        raise Invalid("다시 만들 수 있는 요소는 '알림장: 이름' 모양이어야 합니다")
    return key


def edited_elements(doc: dict | None, steps: list[str], element: str | None = None) -> list[str]:
    """덮어쓰게 될 요소 중 교사가 고친 것(generated_hash가 있고 text_hash와 다름). element를 주면 그 요소만 본다."""
    out = []
    for e in (doc or {}).get("elements", []):
        if element is not None and e["key"] != element:
            continue
        mine = (e["kind"] == "notice" and "notice" in steps) or (e["kind"] == "journal_day" and "journal_day" in steps)
        if mine and e["edited"]:
            out.append(e["key"])
    return out


def prompt_blocks(conn, doc_name: str) -> tuple[str | None, str | None, dict]:
    """(policy, style, {"notice.policy": 판 번호 | "default", ...}). 저장소 판이 없으면 기본 블록(None)."""
    got, versions_ = {}, {}
    for kind in blocks_mod.KINDS:
        row = conn.execute("SELECT body, version FROM prompt_block WHERE doc = ? AND kind = ? "
                           "ORDER BY version DESC LIMIT 1", (doc_name, kind)).fetchone()
        got[kind] = row["body"] if row else None
        versions_[f"{doc_name}.{kind}"] = row["version"] if row else "default"
    return got["policy"], got["style"], versions_


def parse_context(text: str) -> list[dict]:
    """일지 추가 맥락 → 덩어리. 빈 줄로 나누고 첫 줄이 [머리표]면 그 머리표(core `workflow.parse_context`와 같다)."""
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        m = re.match(r"\s*\[([^\]]{2,12})\]\s*", block)
        out.append({"tag": m.group(1) if m else None, "text": block[m.end():] if m else block})
    return [x for x in out if x["text"].strip()]


ATTENDANCE_HEADER = "출결"
_ATT_LINE = re.compile(r"^\s*[-*•]\s*(.+?)\s*[:：]\s*(결석|가정\s*보육)\s*(?:[\(（](.*?)[\)）])?\s*[.。]?\s*$")


def split_attendance(text: str) -> tuple[str, list[tuple[str, str, str]]]:
    """모델 출력 끝의 `### 출결` 칸을 떼어 읽는다. → (출결 칸을 뺀 알림장 글, [(이름, kind 'absent'|'home', 사유)]).
    `- 이름: 결석|가정보육 (사유)` 줄만 읽고(`- 모두 출석`·읽지 못한 줄은 무시), 칸은 다음 `### ` 머리글이나 끝까지다."""
    kept: list[str] = []
    found: list[tuple[str, str, str]] = []
    inside = False
    for line in (text or "").splitlines():
        m = re.match(r"^### (.+?)\s*$", line)
        if m:
            inside = m.group(1).strip() == ATTENDANCE_HEADER
            if inside:
                continue
        if not inside:
            kept.append(line)
            continue
        m = _ATT_LINE.match(line)
        if m:
            found.append((m.group(1).strip(), "absent" if m.group(2) == "결석" else "home", (m.group(3) or "").strip()))
    return "\n".join(kept).strip(), found


def match_child(name: str, children: list[tuple[int, str, str]]) -> int | None:
    """출결 칸의 이름 → child_id. children: [(id, short_name, name)]. 부르는 이름·전체 이름이 같거나,
    끝의 '이'를 뗀 것이 같으면 맞는다(`도호이`). 맞는 아이가 없거나 둘 이상이면 None."""
    n = re.sub(r"^우리\s*", "", (name or "").strip()).replace(" ", "")
    forms = {n, n[:-1]} if n.endswith("이") and len(n) > 1 else {n}
    hit = {cid for cid, short, full in children if forms & {short.replace(" ", ""), full.replace(" ", "")}}
    return hit.pop() if len(hit) == 1 else None


def apply_attendance(conn, term_id: int, day: date, found: list[tuple[str, str, str]]) -> int:
    """읽은 출결을 출석 기록으로 옮긴다(DB 행만; commit 안 함). 그날 명단에 있는 아이만, 이미 그날 기록이 있으면 건드리지 않는다.
    → 새로 넣은 건수. 반 운영 특이사항 줄은 부르는 쪽이 `attendance.sync_day_note`로 맞춘다."""
    from . import children as ch
    on_roster = set(ontology.roster(conn, term_id, day).values())
    children = [(r["id"], r["short_name"], r["name"]) for r in conn.execute(
        "SELECT id, short_name, name FROM child") if r["id"] in on_roster]
    added = 0
    for name, kind, reason in found:
        cid = match_child(name, children)
        if cid is None or conn.execute("SELECT 1 FROM absence WHERE child_id = ? AND date = ?",
                                       (cid, day.isoformat())).fetchone():
            continue
        ch.add_absence(conn, cid, day.isoformat(), reason, kind)
        added += 1
    return added


def split_notice(text: str) -> list[tuple[str, str]]:
    """모델이 낸 알림장 글 → [(요소 key, 글)]. `### 머리글`로 나눈다. 첫 머리글 앞의 글은 `알림장: 단체` 앞에 붙고,
    머리글이 없으면 전체가 `알림장: 단체`다. 같은 머리글이 또 나오면 이어 붙인다. `### 출결` 칸은 알림장이 아니라 뺀다."""
    text, _ = split_attendance(text)
    pre: list[str] = []
    parts: dict[str, list[str]] = {}
    cur = None
    for line in text.strip().splitlines():
        m = re.match(r"^### (.+?)\s*$", line)
        if m:
            cur = m.group(1).strip()
            parts.setdefault(cur, [])
        elif cur is None:
            pre.append(line)
        else:
            parts[cur].append(line)
    pre_text = "\n".join(pre).strip()
    out: dict[str, str] = {}
    if pre_text or not parts:
        out["단체"] = pre_text
    for name, lines in parts.items():
        body = "\n".join(lines).strip()
        out[name] = (out[name] + "\n\n" + body).strip() if name in out else body
    return [(f"알림장: {name}", body) for name, body in out.items()]


# ---------- generation 기록 ----------

def _start(conn, task, day, llm, model, blocks, inp, prompt, child_id=None) -> int:
    gid = conn.execute(
        "INSERT INTO generation (task, period, child_id, cli, model, blocks, input, prompt, ok) VALUES (?,?,?,?,?,?,?,?,0)",
        (task, day if isinstance(day, str) else day.isoformat(), child_id, getattr(llm, "name", ""), model, dumps(blocks),
         dumps(inp), prompt)).lastrowid
    conn.commit()
    return gid


def _finish(conn, gid: int, output) -> None:
    conn.execute("UPDATE generation SET output = ?, ok = 1 WHERE id = ?",
                 (output if isinstance(output, str) else dumps(output), gid))


def _fail(conn, gid: int, exc: BaseException) -> None:
    conn.rollback()
    text = f"{type(exc).__name__}: {exc}"
    raw = getattr(exc, "raw", "")
    if raw:
        text += f"\n{raw}"
    conn.execute("UPDATE generation SET output = ?, ok = 0 WHERE id = ?", (text, gid))
    conn.commit()


def _digest(*parts: str) -> str:
    return hashlib.sha256(dumps(list(parts)).encode("utf-8")).hexdigest()[:16]


# ---------- 단계 ----------

def run_step(state, name: str, day: date, *, with_notice: bool, element: str | None = None) -> tuple[str, str | None]:
    """한 단계를 실행한다. → ("done" | "skipped", note). 한도 초과·그 밖의 오류는 예외로 올린다.
    element: 알림장 단계에서만 쓴다 — 그 요소 하나만 쓴다(나머지 결과는 버린다)."""
    fn = {"notice": notice_step, "context": context_step, "journal_day": journal_step}.get(name)
    if fn is None:
        raise Invalid(f"알 수 없는 단계: {name}")
    conn = connect(state.db_path)
    try:
        result = fn(state, conn, day, with_notice, element) if name == "notice" else fn(state, conn, day, with_notice)
        conn.commit()
        return result
    finally:
        conn.close()


def model_memo(conn, term_id: int, doc: dict | None) -> str:
    """모델에 넣을 메모 글. '우리{이름}'(부르는 이름·전체 이름)을 '우리 {이름}'으로 띄운다."""
    names = [n for r in conn.execute("SELECT c.name, c.short_name FROM term_child tc JOIN child c ON c.id = tc.child_id "
                                     "WHERE tc.term_id = ?", (term_id,)) for n in (r["name"], r["short_name"])]
    return placeholder_names.space_uri(element_text(doc, "메모"), names)


def _use(given: str | None, stored: str | None) -> str | None:
    """블록을 따로 준 것(빈 글 포함)이 있으면 그것, 없으면 저장소 판."""
    return stored if given is None else given


def prepare_notice(conn, data_dir: Path, day: date, policy: str | None = None, style: str | None = None) -> Prepared:
    """알림장 프롬프트 조립(모델 호출 없음). policy·style을 주면 저장된 블록 대신 그것을 쓴다(정책 시험)."""
    term, doc = check_ready(conn, data_dir, day)
    memo = model_memo(conn, term["id"], doc)
    p0, s0, bl = prompt_blocks(conn, "notice")
    policy, style = _use(policy, p0), _use(style, s0)
    class_info = notice_mod.class_text(ontology.class_profile(conn, term["id"], day))
    prompt = notice_mod.render(memo, day, class_info=class_info, policy=policy, style=style)
    return Prepared(prompt, None, outputs.to_text_for("notice"),
                    {"memo": memo, "day": day.isoformat(), "class_info": class_info, "policy": policy, "style": style},
                    bl, {"term": term, "doc": doc})


def notice_step(state, conn, day: date, with_notice: bool, element: str | None = None):
    """알림장 단계. element를 주면 프롬프트는 똑같이(반 전체 알림장) 돌리고 결과 중 그 요소 하나만 쓴다."""
    p = prepare_notice(conn, state.data_dir, day)
    term, doc, prompt = p.ctx["term"], p.ctx["doc"], p.prompt
    llm, model = pick(state, conn, "task")
    inp = {**p.input, "element": element} if element else p.input
    gid = _start(conn, "notice", day, llm, model, p.blocks, inp, prompt)
    try:
        text = (llm.run(prompt, model=model).text or "").strip()
        if not text:
            raise BadOutput("빈 출력")
        # 전체 생성일 때만 끝의 '### 출결'을 출석 기록으로 옮긴다(이미 있는 기록은 그대로). DB 행만 넣고 commit은 아래에서 한꺼번에
        # 하므로, 이 뒤에서 실패하면 _fail의 rollback으로 함께 사라진다.
        added = 0 if element else apply_attendance(conn, term["id"], day, split_attendance(text)[1])
        # 'OO'/'00' 알림장은 결석·가정보육이 아니고 자기 알림장이 없는 아이마다 이름을 넣은 개별 알림장으로 펼친다
        items = placeholder_names.expand_notices(
            split_notice(text), placeholder_names.present_children(conn, term["id"], day.isoformat()))
        if element:
            items = [(k, t) for k, t in items if k == element]
            if not items or not items[0][1].strip():
                raise BadOutput(f"결과에 '{element}'가 없습니다")
            old = []
        else:
            keys = {k for k, _ in items}
            old = [e["key"] for e in doc["elements"] if e["kind"] == "notice" and e["key"] not in keys]
        versions.write_elements(conn, state.data_dir, "notice", day.isoformat(), items, "generate",
                                generation_id=gid, meta={"term": term["id"]}, remove_keys=old)
        if added:  # 문서 파일을 쓰는 일이라 DB를 되돌릴 수 없는 마지막에 한다(반 운영 특이사항 줄)
            from . import attendance
            attendance.sync_day_note(conn, state.data_dir, day.isoformat())
        _finish(conn, gid, text)
        conn.commit()
    except Exception as e:
        _fail(conn, gid, e)
        raise
    return "done", None


def context_step(state, conn, day: date, with_notice: bool):
    term, doc = check_ready(conn, state.data_dir, day)
    memo, extra = model_memo(conn, term["id"], doc), element_text(doc, "일지 추가 맥락")
    notice = notice_text_of(doc)
    digest = _digest(memo, notice, extra)
    if not with_notice:
        last = conn.execute("SELECT input FROM generation WHERE task = 'context' AND period = ? AND ok = 1 "
                            "ORDER BY id DESC LIMIT 1", (day.isoformat(),)).fetchone()
        if last and (loads(last["input"], {}) or {}).get("hash") == digest:
            return "skipped", "같은 입력이라 건너뜀"
    class_info = notice_mod.class_text(ontology.class_profile(conn, term["id"], day))
    prompt = ctx.render(day, class_info, memo, notice, extra)
    llm, model = pick(state, conn, "task")
    gid = _start(conn, "context", day, llm, model, {},
                 {"day": day.isoformat(), "class_info": class_info, "memo": memo, "notice": notice, "extra": extra,
                  "hash": digest}, prompt)
    try:
        schema = json.loads(ctx.SCHEMA.read_text(encoding="utf-8"))
        out = llm.run(prompt, model=model, schema=schema).data
        plays, obs, notes = ctx.link(out, ontology.roster(conn, term["id"], day), {}, notice)
        saved = ontology.save_extraction(conn, term["id"], day, gid, plays, obs)
        _finish(conn, gid, {"out": out, "notes": notes, "saved": saved})
        conn.commit()
    except Exception as e:
        _fail(conn, gid, e)
        raise
    return "done", (f"이름 확인이 필요한 장면 {len(notes)}개" if notes else None)


def previous_context(conn, data_dir: Path, day: date) -> str:
    """core `workflow.previous_context`와 같은 모양: 지난주의 다음 주 지원계획 + 이번 주 앞선 날의 일지."""
    parts = []
    y, w, _ = (day - timedelta(7)).isocalendar()
    try:
        last = element_text(docs.get_document(conn, data_dir, "journal", f"{y}-W{w:02d}"), formats.NEXT_PLAN_KEY)
    except NotFound:
        last = ""
    if last.strip():
        parts.append(f"지난주 '{formats.NEXT_PLAN_KEY}':\n" + last)
    monday = day - timedelta(days=day.weekday())
    prev = []
    for i in range(5):
        x = monday + timedelta(i)
        if x < day:
            text = element_text(read_journal(conn, data_dir, x), docs.day_key(x))
            if text.strip():
                prev.append(f"{x.isoformat()}\n{text}")
    if prev:
        parts.append("이번 주 앞선 날의 일지:\n" + "\n\n".join(prev))
    return "\n\n".join(parts)


def prepare_journal_day(conn, data_dir: Path, day: date, policy: str | None = None, style: str | None = None) -> Prepared:
    """날짜별 일지 프롬프트 조립(모델 호출 없음). 알림장 글은 저장된 요소 글을 쓴다."""
    term, doc = check_ready(conn, data_dir, day)
    memo, extra = model_memo(conn, term["id"], doc), element_text(doc, "일지 추가 맥락")
    notice = notice_text_of(doc)
    age = term["age_group"]
    materials = parse_context(extra)
    extra_tags = tuple(m["tag"] for m in materials if m.get("tag"))
    previous = previous_context(conn, data_dir, day)
    context, refs = ontology.daily_context(conn, term["id"], day)
    p0, s0, bl = prompt_blocks(conn, "journal_daily")
    policy, style = _use(policy, p0), _use(style, s0)
    prompt = journal.render_daily(day, age, {"memo": memo, "text": notice}, materials, previous,
                                  context=context, policy=policy, style=style)
    schema = json.loads((journal.PROMPTS / "journal_daily.schema.json").read_text(encoding="utf-8"))
    return Prepared(prompt, schema, outputs.to_text_for("journal_day", extra_tags=extra_tags),
                    {"day": day.isoformat(), "age": age, "notice": {"memo": memo, "text": notice}, "materials": materials,
                     "previous": previous, "context": context, "policy": policy, "style": style, "extra_tags": extra_tags},
                    bl, {"term": term, "age": age, "extra_tags": extra_tags, "refs": refs})


def journal_step(state, conn, day: date, with_notice: bool):
    p = prepare_journal_day(conn, state.data_dir, day)
    term, age, extra_tags, refs = (p.ctx[k] for k in ("term", "age", "extra_tags", "refs"))
    prompt = p.prompt
    llm, model = pick(state, conn, "task")
    gid = _start(conn, "journal_day", day, llm, model, p.blocks, p.input, prompt)
    try:
        schema = p.schema
        for _attempt in range(2):  # core retries=1: 검사 경고가 있으면 한 번 더, 마지막 것을 쓴다
            out = llm.run(prompt, model=model, schema=schema).data
            out, removed = journal.clean_tags(out, extra_tags)
            issues = journal.check_day(out, age, extra_tags)
            if not issues:
                break
        store = ontology.save_daily(conn, term["id"], day, gid, out, refs)
        versions.write_elements(conn, state.data_dir, "journal", docs._iso_week(day),
                                [(docs.day_key(day), p.to_text(out))], "generate", generation_id=gid,
                                meta={"term": term["id"]})
        _finish(conn, gid, {"out": out, "issues": issues, "store": store, "tags_removed": removed})
        conn.commit()
    except Exception as e:
        _fail(conn, gid, e)
        raise
    notes = []
    if issues:
        notes.append(f"검사 경고 {len(issues)}개")
    if store.get("notes"):
        notes.append(f"저장 안내 {len(store['notes'])}개")
    return "done", ", ".join(notes) or None
