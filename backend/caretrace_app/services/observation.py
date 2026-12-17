"""월 관찰일지: 달의 텀·아이, 장면 고르기 자료 읽기, 화면 상태, 아이마다 단계 `obs:<child_id>`, 온톨로지 저장.
core `observation_store.py`(candidates·observation_input·evidence_for·save)의 같은 일을 앱 자료로 한다.

단계 함수는 weekly.py와 같은 모양이다: 새 연결, 모델을 부르기 전에 generation 행을 남기고(commit), 실패하면 그 행에 오류를 적는다.
"""

import calendar
import json
import re
import sqlite3
from datetime import date
from pathlib import Path

from ..engine import observation as engine
from ..store import docs
from ..store.db import connect, loads
from . import daily, ontology, outputs, scenes, versions
from .errors import Invalid, NotFound
from .llm_pick import pick
from .outputs import Prepared
from .settings import get_settings

MEMO = "비고 메모"
DATE = "관찰 날짜"
FEW_NOTE = "기록이 적음"


# ---------- 달·텀·아이 ----------

def month_range(month: str) -> tuple[str, str]:
    """'2026-10' → ('2026-10-01', '2026-10-31')"""
    docs.check_period("observation", month)
    y, m = map(int, month.split("-"))
    return date(y, m, 1).isoformat(), date(y, m, calendar.monthrange(y, m)[1]).isoformat()


def month_label(month: str) -> str:
    return f"{month[:4]}년 {int(month[5:])}월"


def month_term(conn, month: str) -> dict:
    """그 달 1일이 속한 텀. 없으면 그 달 안 관찰이 있는 첫날의 텀."""
    start, end = month_range(month)
    try:
        return daily.term_for(conn, date.fromisoformat(start))
    except Invalid:
        row = conn.execute("SELECT MIN(date) AS d FROM observation WHERE date BETWEEN ? AND ?", (start, end)).fetchone()
        if row["d"]:
            try:
                return daily.term_for(conn, date.fromisoformat(row["d"]))
            except Invalid:
                pass
    raise Invalid("이 달이 속한 텀이 없습니다")


def month_children(conn, term_id: int, month: str) -> list[dict]:
    """그 텀에서 그 달에 한 번이라도 활성인 아이(텀 순서)."""
    start, end = month_range(month)
    return [dict(r) for r in conn.execute(
        "SELECT c.id, c.short_name, c.name FROM term_child tc JOIN child c ON c.id = tc.child_id "
        "WHERE tc.term_id = ? AND tc.joined_on <= ? AND (tc.left_on IS NULL OR tc.left_on >= ?) ORDER BY tc.rowid",
        (term_id, end, start))]


def month_doc(conn, data_dir: Path, month: str) -> dict | None:
    try:
        return docs.get_document(conn, data_dir, "observation", month)
    except NotFound:
        return None


def element_of(doc: dict | None, key: str) -> dict | None:
    return next((e for e in (doc or {}).get("elements", []) if e["key"] == key), None)


# ---------- 장면 고르기 자료 ----------

def load_scenes(conn, term_id: int, child_id: int, month: str) -> dict:
    """한 아이의 그 달 관찰을 읽는다. → {"cands": play·routine, "home": 가정, "links", "followed", "peers"}"""
    start, end = month_range(month)
    tl = ontology.child_timeline(conn, child_id, start, end)
    cands = [{k: o[k] for k in ("id", "date", "kind", "play_id", "play_name", "setting", "scene")}
             for o in tl if o["kind"] in ("play", "routine")]
    home = [{"id": o["id"], "date": o["date"], "scene": o["scene"]} for o in tl if o["kind"] == "home"]
    interps = {i["id"]: i for o in tl for i in o["interpretations"]}
    gens = list({i["generation_id"] for i in interps.values() if i["generation_id"] is not None})
    tasks = {r["id"]: r["task"] for r in conn.execute(
        f"SELECT id, task FROM generation WHERE id IN ({ontology._ph(len(gens))})", gens)} if gens else {}
    links = []
    mine = [i for i in interps.values() if tasks.get(i["generation_id"]) == "journal_day"]
    if mine:
        ev: dict[int, dict[str, list[int]]] = {}
        for r in conn.execute(f"SELECT interpretation_id, observation_id, role FROM interpretation_evidence "
                              f"WHERE interpretation_id IN ({ontology._ph(len(mine))})", [i["id"] for i in mine]):
            ev.setdefault(r["interpretation_id"], {"current": [], "compared": []}).setdefault(r["role"] or "current", []).append(r["observation_id"])
        for i in mine:
            e = ev.get(i["id"], {})
            links.append({"change": i["change"], "area": (i["curriculum"] or "").split("|")[0] or None,
                          "current": e.get("current", []), "compared": e.get("compared", [])})
    plays = [c["play_id"] for c in cands if c["play_id"] is not None]
    followed = {r[0] for r in conn.execute(
        f"SELECT DISTINCT play_id FROM follow_up WHERE COALESCE(status, '') <> 'rejected' "
        f"AND play_id IN ({ontology._ph(len(plays))})", plays)} if plays else set()
    peers = [n for cid, n in ontology.names_of(conn, term_id).items() if cid != child_id]
    return {"cands": cands, "home": home, "links": links, "followed": followed, "peers": peers}


def choose(data: dict, n: int) -> dict:
    return scenes.select(data["cands"], data["links"], data["followed"], data["peers"], n)


# ---------- 입력 글 ----------

def observation_text(picked: list[dict]) -> str:
    """`{{OBSERVATION}}`: 고른 장면을 (날짜, id) 순서로 `-장면` 한 줄씩(core `observation_input`과 같다)."""
    return "\n".join(f"-{c['scene']}" for c in sorted(picked, key=lambda c: (c["date"], c["id"])))


def date_line(scene: dict) -> str:
    """한 장면의 날짜와 활동을 원본 양식의 날짜 칸 글로 만든다."""
    day = date.fromisoformat(scene["date"])
    if scene["kind"] == "routine":
        activity = "일상생활"
    else:
        setting = (scene.get("setting") or "").strip()
        activity = "오전실내놀이" if setting in ("실내", "실내놀이") else setting or scene.get("play_name") or ""
    return f"{day.year}년 {day.month}월 {day.day}일({'월화수목금토일'[day.weekday()]}) {activity}".rstrip()


def picked_date_line(picked: list[dict]) -> str:
    """고른 장면(최대 2개)의 날짜·활동을 관찰내용과 같은 (날짜, id) 순서로 ` / `로 잇는다. 장면이 없으면 빈 글.
    """
    lines = [date_line(c) for c in sorted(picked, key=lambda c: (c["date"], c["id"]))]
    return " / ".join(dict.fromkeys(lines))


def date_line_of(doc: dict | None, short_name: str, picked: list[dict]) -> dict:
    key = f"{DATE}: {short_name}"
    saved = element_of(doc, key)
    return {"key": key, "text": saved["text"] if saved else picked_date_line(picked), "saved": saved is not None}


CONTEXT_LABEL = "교사가 덧붙인 맥락: "


def with_context(obs_text: str, context: str | None) -> str:
    """`{{OBSERVATION}}` 끝에 교사가 화면에서 적은 맥락을 빈 줄 뒤에 덧붙인다. 맥락이 비면 입력 글 그대로."""
    ctx = (context or "").strip()
    return f"{obs_text}\n\n{CONTEXT_LABEL}{ctx}" if ctx else obs_text


def default_memo(home: list[dict]) -> str:
    """비고 메모 기본값: 그 달 가정 관찰을 시간순으로 한 줄씩."""
    return "\n".join(h["scene"] for h in sorted(home, key=lambda h: (h["date"], h["id"])))


def memo_of(doc: dict | None, short_name: str, home: list[dict]) -> dict:
    key = f"{MEMO}: {short_name}"
    saved = element_of(doc, key)
    if saved:
        return {"key": key, "text": saved["text"], "hash": saved["hash"], "saved": True}
    return {"key": key, "text": default_memo(home), "hash": "", "saved": False}


def _pairs(s: str) -> set[str]:
    s = re.sub(r"[^가-힣A-Za-z0-9]", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def evidence_for(text: str, picked: list[dict]) -> list[int]:
    """해석 글의 근거 장면 id. 글자쌍이 겹치는 정도가 최고점의 절반 이상인 장면(겹침이 없으면 고른 장면 모두). core와 같다."""
    t = _pairs(text)
    score = {c["id"]: len(t & _pairs(c["scene"])) / max(len(_pairs(c["scene"])), 1) for c in picked}
    top = max(score.values(), default=0)
    if top == 0:
        return [c["id"] for c in picked]
    return [c["id"] for c in picked if score[c["id"]] >= top / 2]


# ---------- 화면 ----------

def _last_generation(conn, month: str, child_id: int):
    return conn.execute("SELECT input, created_at FROM generation WHERE task = 'observation' AND period = ? "
                        "AND child_id = ? AND ok = 1 ORDER BY id DESC LIMIT 1", (month, child_id)).fetchone()


def _generation_picks(gen) -> list[int]:
    inp = loads(gen["input"], {}) or {}
    return [i for i in (inp.get("picked") or inp.get("picked_observation_ids") or []) if isinstance(i, int)]


def child_view(conn, doc: dict | None, term: dict, child: dict, month: str, n: int) -> dict:
    data = load_scenes(conn, term["id"], child["id"], month)
    chosen = choose(data, n)
    ids = {c["id"] for c in chosen["candidates"]}
    element = element_of(doc, child["short_name"])
    gen = _last_generation(conn, month, child["id"])
    from_gen = [i for i in (_generation_picks(gen) if gen else []) if i in ids]
    picked, source = (from_gen, "generation") if from_gen else (chosen["auto_ids"], "auto")
    if element:
        state = "written"
    elif chosen["auto_ids"]:
        state = "ready"
    elif chosen["candidates"]:
        state = "few"
    else:
        state = "none"
    return {"child_id": child["id"], "short_name": child["short_name"], "name": child["name"], "state": state,
            "few_reason": chosen["few_reason"],
            "element": ({k: element.get(k) for k in ("key", "text", "hash", "edited", "last_version")} if element else None),
            "generated_at": gen["created_at"] if gen else None,
            "context": str((loads(gen["input"], {}) or {}).get("context") or "") if gen else "",
            "picked_ids": picked, "picks_source": source, "auto_ids": chosen["auto_ids"],
            "candidates": [{**c, "picked": c["id"] in picked} for c in chosen["candidates"]],
            "home": sorted(data["home"], key=lambda h: (h["date"], h["id"])),
            "memo": memo_of(doc, child["short_name"], data["home"]),
            "date_line": date_line_of(doc, child["short_name"], [c for c in data["cands"] if c["id"] in picked])}


def month_view(conn, data_dir: Path, month: str) -> dict:
    """`GET /api/observation/{month}`의 내용."""
    n = get_settings(conn)["observation_scenes"]
    doc = month_doc(conn, data_dir, month)
    out = {"month": month, "label": month_label(month), "term": None, "scenes": n, "children": [], "doc": doc,
           "can_generate": False, "reason": None}
    try:
        term = month_term(conn, month)
    except Invalid as e:
        out["reason"] = e.message
        return out
    out["term"] = {"id": term["id"], "name": term["name"], "age_group": term["age_group"]}
    out["children"] = [child_view(conn, doc, term, c, month, n) for c in month_children(conn, term["id"], month)]
    if any(c["state"] in ("written", "ready") for c in out["children"]):
        out["can_generate"] = True
    else:
        out["reason"] = "관찰일지를 만들 수 있는 아이가 없습니다"
    return out


# ---------- 만들기 전 검사 ----------

def plan(conn, data_dir: Path, month: str, children: list[int] | None, picks: dict[str, list[int]] | None,
         contexts: dict[str, str] | None = None) -> dict:
    """요청 검사와 아이마다 쓸 장면 정하기(자동은 지금 고른다). 틀리면 Invalid.
    → {"term", "targets": [{"child": 아이, "ids": [...], "auto": bool}], "edited": [고친 결과가 있는 아이 이름]}"""
    term = month_term(conn, month)
    kids = month_children(conn, term["id"], month)
    by_id = {c["id"]: c for c in kids}
    wanted = list(dict.fromkeys(children)) if children is not None else [c["id"] for c in kids]
    unknown = [i for i in wanted if i not in by_id]
    if unknown:
        raise Invalid(f"이 달 관찰일지 대상이 아닌 아이입니다: {unknown}")
    picks = picks or {}
    given: dict[int, list[int]] = {}
    for k, ids in picks.items():
        try:
            cid = int(k)
        except ValueError:
            raise Invalid(f"장면을 고른 아이 번호가 올바르지 않습니다: {k}") from None
        if cid not in wanted:
            raise Invalid(f"장면을 고른 아이가 요청한 아이에 없습니다: {cid}")
        given[cid] = ids
    ctx: dict[int, str] = {}
    for k, text in (contexts or {}).items():
        try:
            cid = int(k)
        except ValueError:
            raise Invalid(f"맥락을 적은 아이 번호가 올바르지 않습니다: {k}") from None
        if cid not in wanted:
            raise Invalid(f"맥락을 적은 아이가 요청한 아이에 없습니다: {cid}")
        ctx[cid] = (text or "").strip()
    n = get_settings(conn)["observation_scenes"]
    doc = month_doc(conn, data_dir, month)
    targets, edited = [], []
    for cid in wanted:
        data = load_scenes(conn, term["id"], cid, month)
        if cid in given:
            ids = given[cid]
            ok = {c["id"] for c in data["cands"]}
            if not 1 <= len(ids) <= scenes.MAX_PICKS or len(set(ids)) != len(ids):
                raise Invalid(f"장면은 서로 다른 1~{scenes.MAX_PICKS}개를 골라야 합니다")
            if any(i not in ok for i in ids):
                raise Invalid(f"{by_id[cid]['name']}의 이 달 장면이 아닌 것이 있습니다: {[i for i in ids if i not in ok]}")
            targets.append({"child": by_id[cid], "ids": ids, "auto": False, "context": ctx.get(cid, "")})
        else:
            targets.append({"child": by_id[cid], "ids": choose(data, n)["auto_ids"], "auto": True, "context": ctx.get(cid, "")})
    if not any(t["ids"] for t in targets):
        raise Invalid("관찰일지를 만들 수 있는 아이가 없습니다 (기록이 적음)")
    for t in targets:
        if t["ids"]:
            short_name = t["child"]["short_name"]
            for key in (short_name, f"{DATE}: {short_name}"):
                el = element_of(doc, key)
                if el and el["edited"]:
                    edited.append(el["key"])
    return {"term": term, "targets": targets, "edited": edited}


def step_name(child_id: int) -> str:
    return f"obs:{child_id}"


def job_extras(p: dict) -> tuple[list[str], dict[str, str], dict]:
    """plan → (단계 이름들, 단계 표시 이름, job params에 남길 고른 장면)"""
    names = [step_name(t["child"]["id"]) for t in p["targets"]]
    labels = {step_name(t["child"]["id"]): f"{t['child']['name']} 관찰일지" for t in p["targets"]}
    picks = {str(t["child"]["id"]): {"ids": t["ids"], "auto": t["auto"], **({"context": t["context"]} if t.get("context") else {})}
             for t in p["targets"]}
    return names, labels, {"picks": picks}


# ---------- 단계 ----------

def run_step(state, name: str, month: str, picks: dict) -> tuple[str, str | None]:
    """한 단계를 실행한다. → ("done" | "skipped", note). 한도 초과·그 밖의 오류는 예외로 올린다."""
    m = re.fullmatch(r"obs:(\d+)", name)
    entry = picks.get(m.group(1)) if m else None
    if entry is None:
        raise Invalid(f"알 수 없는 단계: {name}")
    conn = connect(state.db_path)
    try:
        result = observation_step(state, conn, month, int(m.group(1)), entry["ids"], bool(entry.get("auto")),
                                  str(entry.get("context") or ""))
        conn.commit()
        return result
    finally:
        conn.close()


def prepare_observation(conn, data_dir: Path, month: str, child_id: int, policy: str | None = None,
                        style: str | None = None, *, ids: list[int] | None = None, context: str = "") -> Prepared:
    """아이 한 명의 월 관찰일지 프롬프트 조립(모델 호출 없음). ids가 없으면 그 아이의 마지막 generation이 고른 장면 중
    지금도 있는 것, 그것도 없으면 자동으로 고른 장면(정책 시험). 장면이 없으면 Invalid."""
    term = month_term(conn, month)
    child = conn.execute("SELECT id, short_name FROM child WHERE id = ?", (child_id,)).fetchone()
    if child is None:
        raise NotFound("아이를 찾을 수 없습니다")
    data = load_scenes(conn, term["id"], child_id, month)
    by_id = {c["id"]: c for c in data["cands"]}
    if ids is None:
        gen = _last_generation(conn, month, child_id)
        ids = [i for i in (_generation_picks(gen) if gen else []) if i in by_id] \
            or choose(data, get_settings(conn)["observation_scenes"])["auto_ids"]
        if not ids:
            raise Invalid("고를 수 있는 장면이 없습니다")
    if any(i not in by_id for i in ids):
        raise Invalid("고른 장면이 없어졌습니다. 장면을 다시 골라 주세요")
    picked = [by_id[i] for i in ids]
    doc = month_doc(conn, data_dir, month)
    obs_text = with_context(observation_text(picked), context)
    memo = memo_of(doc, child["short_name"], data["home"])["text"]
    p0, s0, bl = daily.prompt_blocks(conn, "observation")
    policy, style = daily._use(policy, p0), daily._use(style, s0)
    prompt = engine.render(term["age_group"], obs_text, None, memo, policy=policy, style=style)
    schema = json.loads((engine.PROMPTS / "observation.schema.json").read_text(encoding="utf-8"))
    return Prepared(prompt, schema, outputs.to_text_for("observation"),
                    {"month": month, "child_id": child_id, "picked": ids, "observation": obs_text,
                     "note_memo": memo, "age": term["age_group"]},
                    bl, {"term": term, "child": dict(child), "picked": picked, "memo": memo, "ids": ids})


def observation_step(state, conn, month: str, child_id: int, ids: list[int], auto: bool, context: str = ""):
    if not ids:
        return "skipped", FEW_NOTE
    p = prepare_observation(conn, state.data_dir, month, child_id, ids=ids, context=context)
    term, child, picked, memo = p.ctx["term"], p.ctx["child"], p.ctx["picked"], p.ctx["memo"]
    prompt = p.prompt
    llm, model = pick(state, conn, "task")
    inp = {"month": month, "child_id": child_id, "picked": ids, "auto": auto, "observation": p.input["observation"],
           "note_memo": memo, "age": term["age_group"], **({"context": context.strip()} if context.strip() else {})}
    gid = daily._start(conn, "observation", month, llm, model, p.blocks, inp, prompt, child_id=child_id)
    try:
        out = llm.run(prompt, model=model, schema=p.schema).data
        issues = engine.check(out, term["age_group"], None, memo)
        items = [(child["short_name"], p.to_text(out)),
                 (f"{DATE}: {child['short_name']}", picked_date_line(picked))]
        note = (out.get("note") or "").strip()
        memo_key = f"{MEMO}: {child['short_name']}"
        if note:   # 비고는 화면에서 한 칸이다: 생성 비고가 비고 메모 칸에 들어간다(이전 글은 버전 기록에 남는다)
            items.append((memo_key, note))
        versions.write_elements(conn, state.data_dir, "observation", month, items,
                                "generate", generation_id=gid, meta={"month": month, "term": term["id"]})
        if note:   # 입력 요소는 생성물이 아니므로 고침 비교용 값을 두지 않는다
            conn.execute("UPDATE element SET generated_hash = NULL WHERE key = ? AND document_id = "
                         "(SELECT id FROM document WHERE type = 'observation' AND period = ?)", (memo_key, month))
        store = save_interpretations(conn, term["id"], child_id, month, gid, out, picked)
        daily._finish(conn, gid, {"out": out, "issues": issues, "store": store})
        conn.commit()
    except Exception as e:
        daily._fail(conn, gid, e)
        raise
    notes = []
    if issues:
        notes.append(f"검사 경고 {len(issues)}개")
    if store["notes"]:
        notes.append(f"저장 안내 {len(store['notes'])}개")
    return "done", ", ".join(notes) or None


def save_interpretations(conn, term_id: int, child_id: int, month: str, gid: int, out: dict, picked: list[dict]) -> dict:
    """영역마다 해석 하나(core `observation_store.save`). 같은 아이·같은 달의 이전 관찰일지 해석은 먼저 지운다.
    해석 하나가 규칙에 걸리면 그것만 빼고 notes에 남긴다."""
    old = [r[0] for r in conn.execute(
        "SELECT i.id FROM interpretation i JOIN generation g ON g.id = i.generation_id "
        "WHERE i.child_id = ? AND g.task = 'observation' AND g.period = ?", (child_id, month))]
    ontology._delete_interpretations(conn, old)
    dates = {c["id"]: c["date"] for c in picked}
    ids, notes = [], []
    for a in out.get("areas") or []:
        ev = evidence_for(a.get("text", ""), picked)
        item = {"subject": "child", "child_id": child_id, "text": a.get("text", ""), "curriculum": a.get("code"),
                "change": None, "plan": "", "date": max(dates[i] for i in ev), "evidence": [(i, "current") for i in ev]}
        try:
            ids += ontology.save_interpretations(conn, term_id, gid, [item])
        except (ValueError, sqlite3.Error) as e:
            notes.append(f"해석 저장 안 함 '{item['text'][:20]}…': {e}")
    return {"interpretations": ids, "notes": notes}
