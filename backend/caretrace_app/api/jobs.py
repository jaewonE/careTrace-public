"""작업 API. /api/jobs (목록·읽기·다시 시도·SSE)"""

import asyncio
import json
import sqlite3
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from ..services import jobs
from ..store.db import connect
from .deps import get_db

router = APIRouter(prefix="/api/jobs", tags=["jobs"])
FINAL = ("done", "failed", "paused")
POLL_S = 0.3
PING_S = 15


@router.get("")
def list_jobs(type: str | None = None, period: str | None = None, active: int = 0,
              conn: sqlite3.Connection = Depends(get_db)):
    return {"jobs": jobs.list_jobs(conn, type, period, bool(active))}


@router.get("/{job_id}")
def get_job(job_id: int, conn: sqlite3.Connection = Depends(get_db)):
    return jobs.get_job(conn, job_id)


@router.post("/{job_id}/retry")
def retry(job_id: int, request: Request, conn: sqlite3.Connection = Depends(get_db)):
    return jobs.retry(request.app, conn, job_id)


@router.get("/{job_id}/events")
async def events(job_id: int, request: Request):
    db_path = request.app.state.db_path
    conn = connect(db_path)
    try:
        first = jobs.get_job(conn, job_id)  # 없으면 404
    except Exception:
        conn.close()
        raise

    async def stream():
        last, last_sent = None, time.monotonic()
        job = first
        try:
            while True:
                data = json.dumps(job, ensure_ascii=False)
                if data != last:
                    last, last_sent = data, time.monotonic()
                    yield f"event: job\ndata: {data}\n\n"
                    if job["status"] in FINAL:
                        return
                elif time.monotonic() - last_sent >= PING_S:
                    last_sent = time.monotonic()
                    yield ": ping\n\n"
                await asyncio.sleep(POLL_S)
                if await request.is_disconnected():
                    return
                job = jobs.get_job(conn, job_id)
        finally:
            conn.close()

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
