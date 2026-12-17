"""작업(job): 하루 생성처럼 여러 단계로 된 긴 일. 상태는 `job` 표에 남겨 앱을 껐다 켜도 이어서 다시 시도할 수 있다.

실행기는 app.state.executor(ThreadPoolExecutor, 2개). 작업 하나는 단계를 차례로 실행하고, 단계 시작·끝마다 job 행을 고쳐 commit한다.
"""

import threading
from datetime import date

from ..llm import QuotaExceeded
from ..store.db import connect, dumps, loads, now
from . import daily, observation, weekly
from .errors import Conflict, Invalid, NotFound

ACTIVE = ("queued", "running", "paused")
_lock = threading.Lock()


def _step(name: str, label: str | None = None) -> dict:
    """label이 없으면 이름으로 찾는다(관찰일지 단계 `obs:<id>`는 만들 때 label을 준다)."""
    return {"name": name, "label": label or {**daily.LABELS, **weekly.LABELS}[name], "status": "pending", "error": None, "reset_at": None,
            "window": None, "note": None, "started_at": None, "ended_at": None}


def job_dict(row) -> dict:
    params = loads(row["params"], {}) or {}
    return {"id": row["id"], "kind": row["kind"], "type": params.get("type"), "period": params.get("period"),
            "status": row["status"], "steps": loads(row["steps"], []) or [],
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def get_job(conn, job_id: int) -> dict:
    row = conn.execute("SELECT * FROM job WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise NotFound("작업을 찾을 수 없습니다")
    return job_dict(row)


def list_jobs(conn, type_: str | None = None, period: str | None = None, active: bool = False) -> list[dict]:
    rows = conn.execute("SELECT * FROM job ORDER BY id DESC").fetchall()
    out = [job_dict(r) for r in rows]
    return [j for j in out if (type_ is None or j["type"] == type_) and (period is None or j["period"] == period)
            and (not active or j["status"] in ACTIVE)]


def active_job(conn, type_: str, period: str) -> dict | None:
    return next((j for j in list_jobs(conn, type_, period, active=True)), None)


def _busy(job: dict) -> Conflict:
    msg = {"journal": "이 주의 작업이 이미 진행 중입니다", "observation": "이 달의 작업이 이미 진행 중입니다"}.get(
        job["type"], "이 날짜의 작업이 이미 진행 중입니다")
    return Conflict(msg, job_id=job["id"])


KINDS = {"journal": "weekly", "observation": "monthly", "policy": "policy"}


def create_job(conn, type_: str, period: str, steps: list[str], overwrite: bool,
               labels: dict[str, str] | None = None, extra: dict | None = None) -> dict:
    """labels: 단계 이름 → 표시 이름. extra: params에 더 남길 것(관찰일지의 고른 장면 — 다시 시도해도 같은 장면을 쓴다)."""
    with _lock:
        busy = active_job(conn, type_, period)
        if busy:
            raise _busy(busy)
        params = {"type": type_, "period": period, "steps": steps, "overwrite": overwrite, **(extra or {})}
        job_id = conn.execute("INSERT INTO job (kind, params, steps, status) VALUES (?,?,?,?)",
                              (KINDS.get(type_, "daily"), dumps(params),
                               dumps([_step(n, (labels or {}).get(n)) for n in steps]), "queued")).lastrowid
        conn.commit()
    return get_job(conn, job_id)


def submit(app, job_id: int) -> None:
    app.state.executor.submit(run_job, app, job_id)


def retry(app, conn, job_id: int) -> dict:
    job = get_job(conn, job_id)
    if job["status"] not in ("failed", "paused"):
        raise Conflict("실패했거나 멈춘 작업만 다시 시도할 수 있습니다")
    with _lock:
        busy = next((j for j in list_jobs(conn, job["type"], job["period"], active=True) if j["id"] != job_id), None)
        if busy:
            raise _busy(busy)
        steps = job["steps"]
        first = next((i for i, s in enumerate(steps) if s["status"] not in ("done", "skipped")), None)
        if first is not None:
            steps[first] = _step(steps[first]["name"], steps[first]["label"])
        conn.execute("UPDATE job SET status = 'queued', steps = ?, updated_at = ? WHERE id = ?",
                     (dumps(steps), now(), job_id))
        conn.commit()
    submit(app, job_id)
    return get_job(conn, job_id)


def _save(conn, job_id: int, status: str, steps: list[dict]) -> None:
    conn.execute("UPDATE job SET status = ?, steps = ?, updated_at = ? WHERE id = ?",
                 (status, dumps(steps), now(), job_id))
    conn.commit()


def run_job(app, job_id: int) -> None:
    conn = connect(app.state.db_path)
    try:
        job = get_job(conn, job_id)
        steps = job["steps"]
        try:
            _run(app, conn, job, steps)
        except Exception as e:  # 단계 밖의 뜻밖의 오류(DB 등)
            conn.rollback()
            _save(conn, job_id, "failed", steps)
            raise e
    finally:
        conn.close()


def _run(app, conn, job: dict, steps: list[dict]) -> None:
    job_id = job["id"]
    kind = job["type"]
    day = date.fromisoformat(job["period"]) if kind not in ("journal", "observation", "policy") else None
    params = loads(conn.execute("SELECT params FROM job WHERE id = ?", (job_id,)).fetchone()["params"], {}) or {}
    picks = params.get("picks") or {}
    element = params.get("element")   # 하루 작업에서 요소 하나만 다시 만들 때(다시 시도해도 같은 요소)
    with_notice = any(s["name"] == "notice" for s in steps)
    _save(conn, job_id, "running", steps)
    for step in steps:
        if step["status"] in ("done", "skipped"):
            continue
        step.update(status="running", started_at=now(), ended_at=None, error=None, reset_at=None, window=None, note=None)
        _save(conn, job_id, "running", steps)
        try:
            if kind == "policy":
                from . import policy   # policy가 jobs를 쓰므로 여기서 늦게 가져온다
                status, note = policy.run_step(app.state, step["name"], int(job["period"]))
            elif kind == "observation":
                status, note = observation.run_step(app.state, step["name"], job["period"], picks)
            elif kind == "journal":
                status, note = weekly.run_step(app.state, step["name"], job["period"])
            else:
                status, note = daily.run_step(app.state, step["name"], day, with_notice=with_notice, element=element)
        except QuotaExceeded as e:
            step.update(status="quota", reset_at=e.reset_at, window=e.window, ended_at=now(),
                        error=(e.message or "사용 한도를 넘었습니다"))
            _save(conn, job_id, "paused", steps)
            return
        except Exception as e:
            msg = next((ln.strip() for ln in str(getattr(e, "message", e)).splitlines() if ln.strip()), "")
            step.update(status="failed", error=(msg or type(e).__name__)[:300], ended_at=now())
            _save(conn, job_id, "failed", steps)
            return
        step.update(status=status, note=note, ended_at=now())
        _save(conn, job_id, "running", steps)
    _save(conn, job_id, "done", steps)


def fail_interrupted(conn) -> int:
    """앱을 시작할 때: 하던 작업(queued·running)은 멈춘 것이다."""
    n = 0
    for row in conn.execute("SELECT * FROM job WHERE status IN ('queued', 'running')").fetchall():
        steps = loads(row["steps"], []) or []
        target = next((s for s in steps if s["status"] == "running"), None) \
            or next((s for s in steps if s["status"] == "pending"), None)
        if target:
            target.update(status="failed", error="앱이 다시 시작되어 멈췄습니다", ended_at=now())
        conn.execute("UPDATE job SET status = 'failed', steps = ?, updated_at = ? WHERE id = ?",
                     (dumps(steps), now(), row["id"]))
        n += 1
    return n
