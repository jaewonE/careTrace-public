"""정책 개정: 문서별 정책·문체 블록의 판, 고치기 제안(개정 작업), 지난 기록으로 시험, 결과 해석, 적용.


개정 작업 = job `type: policy`, `period: <revision id>`. 단계: `revise`(블록 고치기, review 모델) → `test:1…k`(작업 모델,
표본 하나씩) → `review`(결과 해석, review 모델). 시험은 문서·온톨로지에 아무것도 쓰지 않는다(prepare_*로 프롬프트만 다시 조립).
"""

import json
import re
import threading
from datetime import date
from pathlib import Path

from ..engine import block_revise
from ..engine import blocks as blocks_mod
from ..llm import BadOutput, QuotaExceeded
from ..store import docs
from ..store.db import connect, dumps, loads, now
from . import daily, jobs, observation, outputs, weekly
from .errors import Conflict, Invalid, NotFound
from .llm_pick import pick
from .settings import get_settings

DOCS = {"notice": "알림장", "journal_daily": "날짜별 일지", "journal_weekly": "주간 일지", "observation": "관찰일지"}
KINDS = {"policy": "어린이집 방침", "style": "교사 문체"}
TASKS = {"notice": "notice", "journal_daily": "journal_day", "journal_weekly": "journal_week", "observation": "observation"}
REASONS = ("yes", "partly", "no", "na")
RECOMMENDS = ("apply", "revise", "discard")
_PROMPTS = Path(__file__).resolve().parent.parent / "prompts"
REVIEW_PROMPT = _PROMPTS / "policy_review.md"
REVIEW_SCHEMA = _PROMPTS / "policy_review.schema.json"
_lock = threading.Lock()


def check_target(doc: str, kind: str) -> None:
    if doc not in DOCS:
        raise Invalid(f"알 수 없는 문서입니다: {doc}")
    if kind not in KINDS:
        raise Invalid(f"알 수 없는 블록 종류입니다: {kind}")


# ---------- 블록 판 ----------

def current_block(conn, doc: str, kind: str) -> dict:
    """지금 블록: 저장소의 가장 큰 판, 없으면 기본 블록."""
    row = conn.execute("SELECT version, body, created_at FROM prompt_block WHERE doc = ? AND kind = ? "
                       "ORDER BY version DESC LIMIT 1", (doc, kind)).fetchone()
    default = blocks_mod.default(doc, kind)
    if row is None:
        return {"version": "default", "body": default, "default_body": default, "updated_at": None}
    return {"version": row["version"], "body": row["body"], "default_body": default, "updated_at": row["created_at"]}


def overview(conn) -> dict:
    """`GET /api/policy`: 문서 넷 × 종류 둘의 지금 블록."""
    return {"docs": [{"doc": d, "name": name,
                      "kinds": [{"kind": k, "name": kname, **current_block(conn, d, k)} for k, kname in KINDS.items()]}
                     for d, name in DOCS.items()]}


def list_versions(conn, doc: str, kind: str) -> dict:
    check_target(doc, kind)
    rows = conn.execute("SELECT version, body, reason, created_at FROM prompt_block WHERE doc = ? AND kind = ? "
                        "ORDER BY version DESC", (doc, kind)).fetchall()
    return {"versions": [dict(r) for r in rows], "default_body": blocks_mod.default(doc, kind)}


def write_version(conn, doc: str, kind: str, body: str, reason: str) -> dict:
    n = (conn.execute("SELECT MAX(version) FROM prompt_block WHERE doc = ? AND kind = ?", (doc, kind)).fetchone()[0] or 0) + 1
    conn.execute("INSERT INTO prompt_block (doc, kind, version, body, reason) VALUES (?,?,?,?,?)", (doc, kind, n, body, reason))
    return {"doc": doc, "kind": kind, "version": n, "body": body, "reason": reason,
            "created_at": conn.execute("SELECT created_at FROM prompt_block WHERE doc = ? AND kind = ? AND version = ?",
                                       (doc, kind, n)).fetchone()[0]}


def restore(conn, doc: str, kind: str, version) -> dict:
    """그 판(또는 "default" = 기본 블록)의 본문으로 새 판을 만든다. 지금과 같으면 Invalid."""
    check_target(doc, kind)
    if version == "default":
        body, reason = blocks_mod.default(doc, kind), "되돌리기: 기본"
    elif isinstance(version, int) and not isinstance(version, bool):
        row = conn.execute("SELECT body FROM prompt_block WHERE doc = ? AND kind = ? AND version = ?", (doc, kind, version)).fetchone()
        if row is None:
            raise NotFound("그 판을 찾을 수 없습니다")
        body, reason = row["body"], f"되돌리기: 판 {version}"
    else:
        raise Invalid('version은 판 번호나 "default"여야 합니다')
    if body == current_block(conn, doc, kind)["body"]:
        raise Invalid("지금 블록과 같습니다")
    return write_version(conn, doc, kind, body, reason)


# ---------- 시험 표본 ----------

def _label(conn, doc: str, period: str, child_id: int | None) -> str:
    if doc in ("notice", "journal_daily"):
        return docs.period_label("notice", period)
    if doc == "journal_weekly":
        return docs.period_label("journal", period, conn)
    row = conn.execute("SELECT name FROM child WHERE id = ?", (child_id,)).fetchone()
    return f"{row['name'] if row else '?'} · {docs.period_label('observation', period)}"


def select_samples(conn, doc: str, n: int) -> list[dict]:
    """그 문서의 성공한 generation 중 가장 최근 기간 n개(기간마다 가장 최근 하나).
    관찰일지는 가장 최근 달의 아이별 generation을 최근순으로 n개."""
    task = TASKS[doc]
    if doc == "observation":
        month = conn.execute("SELECT MAX(period) FROM generation WHERE task = 'observation' AND ok = 1 "
                             "AND child_id IS NOT NULL").fetchone()[0]
        rows = [] if month is None else conn.execute(
            "SELECT g.id, g.period, g.child_id FROM generation g WHERE g.task = 'observation' AND g.ok = 1 AND g.period = ? "
            "AND g.child_id IS NOT NULL AND g.id = (SELECT MAX(id) FROM generation WHERE task = g.task AND ok = 1 "
            "AND period = g.period AND child_id = g.child_id) ORDER BY g.id DESC LIMIT ?", (month, n)).fetchall()
    else:
        rows = conn.execute(
            "SELECT g.id, g.period, g.child_id FROM generation g WHERE g.task = ? AND g.ok = 1 AND g.period IS NOT NULL "
            "AND g.id = (SELECT MAX(id) FROM generation WHERE task = g.task AND ok = 1 AND period = g.period) "
            "ORDER BY g.period DESC LIMIT ?", (task, n)).fetchall()
    return [{"generation_id": r["id"], "period": r["period"], "child_id": r["child_id"],
             "label": _label(conn, doc, r["period"], r["child_id"]), "before": None, "after": None, "error": None}
            for r in rows]


def prepare(conn, data_dir: Path, doc: str, period: str, child_id: int | None,
            policy: str | None = None, style: str | None = None) -> outputs.Prepared:
    """문서 종류에 맞는 prepare_*를 부른다."""
    if doc == "notice":
        return daily.prepare_notice(conn, data_dir, date.fromisoformat(period), policy, style)
    if doc == "journal_daily":
        return daily.prepare_journal_day(conn, data_dir, date.fromisoformat(period), policy, style)
    if doc == "journal_weekly":
        return weekly.prepare_journal_week(conn, data_dir, period, policy, style)
    return observation.prepare_observation(conn, data_dir, period, child_id, policy, style)


# ---------- 개정 ----------

def _row(conn, revision_id: int):
    row = conn.execute("SELECT * FROM block_revision WHERE id = ?", (revision_id,)).fetchone()
    if row is None:
        raise NotFound("정책 제안을 찾을 수 없습니다")
    return row


def _preview(row) -> dict:
    return loads(row["preview"], {}) or {}


def _save(conn, revision_id: int, preview: dict, **cols) -> None:
    sets = ", ".join(f"{k} = ?" for k in ("preview", *cols))
    conn.execute(f"UPDATE block_revision SET {sets} WHERE id = ?", (dumps(preview), *cols.values(), revision_id))
    conn.commit()


def revision_dict(row) -> dict:
    pv = _preview(row)
    return {"id": row["id"], "doc": row["doc"], "kind": row["kind"], "request": row["request"], "proposed": row["proposed"],
            "explanation": row["explanation"], "status": row["status"], "created_at": row["created_at"], **pv}


def list_revisions(conn, doc: str | None = None, kind: str | None = None, limit: int = 30) -> list[dict]:
    rows = conn.execute("SELECT * FROM block_revision WHERE (? IS NULL OR doc = ?) AND (? IS NULL OR kind = ?) "
                        "ORDER BY id DESC LIMIT ?", (doc, doc, kind, kind, max(1, min(int(limit), 200)))).fetchall()
    out = []
    for r in rows:
        pv = _preview(r)
        out.append({"id": r["id"], "doc": r["doc"], "kind": r["kind"], "request": r["request"], "status": r["status"],
                    "created_at": r["created_at"], "change": pv.get("change"),
                    "recommend": (pv.get("review") or {}).get("recommend")})
    return out


def get_revision(conn, revision_id: int) -> dict:
    row = _row(conn, revision_id)
    pv = _preview(row)
    job = None
    if pv.get("job_id") is not None:
        try:
            job = jobs.get_job(conn, pv["job_id"])
        except NotFound:
            job = None
    cur = current_block(conn, row["doc"], row["kind"])
    return {"revision": revision_dict(row), "current": {"version": cur["version"], "body": cur["body"]}, "job": job}


def create_revision(app, conn, doc: str, kind: str, request, rebaseline: bool = False, parent_id: int | None = None) -> dict:
    """개정 작업을 시작한다. → {"revision_id", "job_id"}. 빈 의견 Invalid, 같은 블록의 진행 중 작업이 있으면 Conflict."""
    check_target(doc, kind)
    request = request.strip() if isinstance(request, str) else ""
    if not request:
        raise Invalid("의견을 입력하세요")
    if parent_id is not None:
        parent = _row(conn, parent_id)
        if (parent["doc"], parent["kind"]) != (doc, kind):
            raise Invalid("이전 제안과 문서·종류가 다릅니다")
        request = f"{parent['request'].rstrip()}\n{request}"
    with _lock:
        for j in jobs.list_jobs(conn, "policy", active=True):
            r = conn.execute("SELECT doc, kind FROM block_revision WHERE id = ?", (int(j["period"]),)).fetchone()
            if r and (r["doc"], r["kind"]) == (doc, kind):
                raise Conflict("이 블록의 정책 제안 작업이 이미 진행 중입니다", job_id=j["id"])
        cur = current_block(conn, doc, kind)
        samples = select_samples(conn, doc, get_settings(conn)["policy_samples"])
        pv = {"job_id": None, "base_version": cur["version"], "base_body": cur["body"], "change": None, "problems": [],
              "rebaseline": bool(rebaseline), "parent_id": parent_id, "samples": samples, "review": None}
        rid = conn.execute("INSERT INTO block_revision (doc, kind, request, preview) VALUES (?,?,?,?)",
                           (doc, kind, request, dumps(pv))).lastrowid
        k = len(samples)
        tests = [f"test:{i}" for i in range(1, k + 1)] or ["test"]
        labels = {"revise": "블록 고치기", "review": "결과 해석",
                  **({f"test:{i}": f"시험 {i}/{k}" for i in range(1, k + 1)} if k else {"test": "시험"})}
        job = jobs.create_job(conn, "policy", str(rid), ["revise", *tests, "review"], False, labels=labels)
        pv["job_id"] = job["id"]
        conn.execute("UPDATE block_revision SET preview = ? WHERE id = ?", (dumps(pv), rid))
        conn.commit()
    jobs.submit(app, job["id"])
    return {"revision_id": rid, "job_id": job["id"]}


def apply(conn, revision_id: int) -> dict:
    """제안 블록을 새 판으로 적용한다."""
    row = _row(conn, revision_id)
    pv = _preview(row)
    if row["status"] != "proposed":
        raise Invalid("이미 처리된 제안입니다")
    if row["proposed"] is None:
        raise Invalid("아직 제안이 만들어지지 않았습니다")
    if not pv.get("change"):
        raise Invalid("바꾸지 않는 제안은 적용할 수 없습니다")
    if pv.get("problems"):
        raise Invalid("문제가 있는 제안은 적용할 수 없습니다")
    job = None
    if pv.get("job_id") is not None:
        try:
            job = jobs.get_job(conn, pv["job_id"])
        except NotFound:
            pass
    if job and job["status"] in ("queued", "running"):
        raise Conflict("작업이 아직 진행 중입니다")
    cur = current_block(conn, row["doc"], row["kind"])
    if cur["version"] != pv.get("base_version"):
        raise Conflict("제안 뒤에 블록이 바뀌었습니다")
    reason = (row["request"].strip().splitlines() or [""])[0][:60]
    write_version(conn, row["doc"], row["kind"], row["proposed"], reason)
    conn.execute("UPDATE block_revision SET status = 'applied' WHERE id = ?", (revision_id,))
    return get_revision(conn, revision_id)


def discard(conn, revision_id: int) -> dict:
    row = _row(conn, revision_id)
    if row["status"] != "proposed":
        raise Invalid("이미 처리된 제안입니다")
    conn.execute("UPDATE block_revision SET status = 'discarded' WHERE id = ?", (revision_id,))
    return get_revision(conn, revision_id)


# ---------- 단계 ----------

def run_step(state, name: str, revision_id: int) -> tuple[str, str | None]:
    """한 단계를 실행한다. → ("done" | "skipped", note). 한도 초과·그 밖의 오류는 예외로 올린다."""
    conn = connect(state.db_path)
    try:
        if name == "revise":
            result = revise_step(state, conn, revision_id)
        elif name == "review":
            result = review_step(state, conn, revision_id)
        elif name == "test" or re.fullmatch(r"test:\d+", name):
            result = test_step(state, conn, revision_id, int(name[5:]) - 1 if name != "test" else None)
        else:
            raise Invalid(f"알 수 없는 단계: {name}")
        conn.commit()
        return result
    finally:
        conn.close()


def _msg(e: BaseException) -> str:
    text = str(getattr(e, "message", e))
    return (next((ln.strip() for ln in text.splitlines() if ln.strip()), "") or type(e).__name__)[:300]


def revise_step(state, conn, revision_id: int):
    row = _row(conn, revision_id)
    if row["status"] != "proposed":
        return "skipped", "이미 처리된 제안"
    doc, kind = row["doc"], row["kind"]
    cur = current_block(conn, doc, kind)
    other = current_block(conn, doc, "style" if kind == "policy" else "policy")["body"]
    llm, model = pick(state, conn, "review")
    prompt = block_revise.render(doc, kind, cur["body"], row["request"], other)
    gid = daily._start(conn, "block_revise", str(revision_id), llm, model, {f"{doc}.{kind}": cur["version"]},
                       {"revision_id": revision_id, "doc": doc, "kind": kind, "request": row["request"],
                        "current": cur["body"], "other": other}, prompt)
    try:
        res = block_revise.revise(doc, kind, cur["body"], row["request"], lambda p, s: llm.run(p, model=model, schema=s).data,
                                  other=other)
        out = res["output"]
        daily._finish(conn, gid, out)
        pv = _preview(_row(conn, revision_id))
        pv.update(base_version=cur["version"], base_body=cur["body"], change=bool(out.get("change")), problems=res["problems"])
        _save(conn, revision_id, pv, proposed=out.get("block") or "", explanation=out.get("explanation") or "")
    except Exception as e:
        daily._fail(conn, gid, e)
        raise
    return "done", (f"문제 {len(res['problems'])}개" if res["problems"] else None)


def _run_prepared(llm, model: str, prep: outputs.Prepared) -> str:
    """준비한 프롬프트로 모델을 불러 요소 글을 얻는다."""
    if prep.schema is None:
        text = (llm.run(prep.prompt, model=model).text or "").strip()
        if not text:
            raise BadOutput("빈 출력")
        return prep.to_text(text)
    return prep.to_text(llm.run(prep.prompt, model=model, schema=prep.schema).data)


def test_step(state, conn, revision_id: int, index: int | None):
    """표본 하나: 이전 글(저장된 출력, 기준을 다시 만들면 지금 블록으로 새로)과 새 글(제안 블록)."""
    row = _row(conn, revision_id)
    pv = _preview(row)
    if row["status"] != "proposed":
        return "skipped", "이미 처리된 제안"
    if not pv.get("change"):
        return "skipped", "바꾸지 않음"
    samples = pv.get("samples") or []
    if index is None or index >= len(samples):
        return "skipped", "시험할 지난 기록이 없습니다"
    s = samples[index]
    doc, kind, task = row["doc"], row["kind"], TASKS[row["doc"]]
    gen = conn.execute("SELECT output FROM generation WHERE id = ?", (s["generation_id"],)).fetchone()
    override = {kind: row["proposed"] or ""}
    llm, model = pick(state, conn, "task")
    prep = None
    before = after = error = None
    try:
        prep = prepare(conn, state.data_dir, doc, s["period"], s["child_id"], **override)
        before = prep.to_text(outputs.load_output(task, gen["output"] if gen else ""))
    except Exception as e:
        error = _msg(e)
        try:
            before = outputs.output_text(task, gen["output"]) if gen else None
        except Exception:
            before = None
    if error is None:
        try:
            if pv.get("rebaseline"):
                before = _run_prepared(llm, model, prepare(conn, state.data_dir, doc, s["period"], s["child_id"]))
            after = _run_prepared(llm, model, prep)
        except QuotaExceeded:
            conn.rollback()
            raise
        except Exception as e:
            conn.rollback()
            error, after = _msg(e), None
    s.update(before=before, after=after, error=error)
    _save(conn, revision_id, pv)
    return "done", ("실패" if error else None)


def render_review(doc: str, kind: str, request: str, current: str, proposed: str, samples: list[dict]) -> str:
    """해석 프롬프트(`prompts/policy_review.md`). 자리 표시는 한 번에 바꿔 넣어 의견·글 안의 `{{…}}`이 다시 바뀌지 않게 한다."""
    text = "\n\n".join(f"### 시험 {i}: {s['label']}\n[이전 글]\n{s['before']}\n\n[새 글]\n{s['after']}"
                       for i, s in enumerate(samples, 1))
    vals = {"DOC": DOCS[doc], "KIND": KINDS[kind], "REQUEST": request.strip(),
            "CURRENT": current.strip() or block_revise.EMPTY, "PROPOSED": proposed.strip() or block_revise.EMPTY,
            "SAMPLES": text}
    return re.sub(r"\{\{(\w+)\}\}", lambda m: vals.get(m.group(1), m.group(0)), REVIEW_PROMPT.read_text(encoding="utf-8"))


def normalize_review(out: dict, samples: list[dict]) -> dict:
    """모델 출력을 약속한 모양으로. 표본 이름은 우리 것으로(순서대로), 모르는 값은 안전한 값으로."""
    got = [x for x in (out.get("samples") or []) if isinstance(x, dict)]
    rows = []
    for i, s in enumerate(samples):
        x = got[i] if i < len(got) else {}
        rows.append({"label": s["label"], "reflected": x.get("reflected") if x.get("reflected") in REASONS else "na",
                     "note": str(x.get("note") or ""), "unintended": str(x.get("unintended") or ""),
                     "noise": str(x.get("noise") or "")})
    rec = out.get("recommend")
    return {"samples": rows, "summary": str(out.get("summary") or ""), "recommend": rec if rec in RECOMMENDS else "revise"}


def review_step(state, conn, revision_id: int):
    row = _row(conn, revision_id)
    pv = _preview(row)
    if row["status"] != "proposed":
        return "skipped", "이미 처리된 제안"
    if not pv.get("change"):
        return "skipped", "바꾸지 않음"
    if not pv.get("samples"):
        return "skipped", "시험할 지난 기록이 없습니다"
    done = [s for s in pv["samples"] if s.get("after") is not None and not s.get("error")]
    if not done:
        return "skipped", "비교할 새 글이 없습니다"
    prompt = render_review(row["doc"], row["kind"], row["request"], pv.get("base_body") or "", row["proposed"] or "", done)
    llm, model = pick(state, conn, "review")
    gid = daily._start(conn, "policy_review", str(revision_id), llm, model, {},
                       {"revision_id": revision_id, "doc": row["doc"], "kind": row["kind"]}, prompt)
    try:
        schema = json.loads(REVIEW_SCHEMA.read_text(encoding="utf-8"))
        out = llm.run(prompt, model=model, schema=schema).data
        pv["review"] = normalize_review(out, done)
        daily._finish(conn, gid, pv["review"])
        _save(conn, revision_id, pv)
    except Exception as e:
        daily._fail(conn, gid, e)
        raise
    return "done", None
