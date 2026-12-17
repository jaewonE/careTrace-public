"""작업 시작: 검사 → 진행 중 확인 → 고친 글 확인 → job 만들기 → 실행 맡기기.
REST(`api/notice`·`journal`·`observation`)와 채팅 도구(`mcp/tools`)가 같이 쓴다.
"""

from . import daily, jobs, observation, weekly
from ..store import docs


def start_daily(app, conn, date: str, steps: list[str] | None = None, overwrite: bool = False,
                element: str | None = None) -> int:
    """element(예: "알림장: 하나")를 주면 알림장 단계 하나만 돌려 그 요소만 새로 쓴다."""
    day = daily.parse_day(date)
    if element is not None:
        element = daily.check_element(element)
        if steps is not None and list(steps) != ["notice"]:
            raise daily.Invalid("요소 하나를 다시 만들 때 steps는 notice뿐이어야 합니다")
        steps = ["notice"]
    steps = list(daily.STEPS) if steps is None else steps
    unknown = [s for s in steps if s not in daily.STEPS]
    if unknown or not steps:
        raise daily.Invalid("steps는 notice, context, journal_day 중에서 고르세요")
    steps = [s for s in daily.STEPS if s in steps]
    _term, doc = daily.check_ready(conn, app.state.data_dir, day)
    busy = jobs.active_job(conn, "notice", date)
    if busy:
        raise jobs.Conflict("이 날짜의 작업이 이미 진행 중입니다", job_id=busy["id"])
    edited = daily.edited_elements(doc, [s for s in steps if s != "journal_day"], element)
    if "journal_day" in steps:
        journal = daily.journal_element(conn, app.state.data_dir, day)
        edited += daily.edited_elements({"elements": [journal] if journal else []}, ["journal_day"])
    if edited and not overwrite:
        raise jobs.Conflict("고친 글이 있습니다", edited=edited)
    job = jobs.create_job(conn, "notice", date, steps, overwrite, extra={"element": element} if element else None)
    jobs.submit(app, job["id"])
    return job["id"]


def start_weekly(app, conn, week: str, overwrite: bool = False) -> int:
    docs.check_period("journal", week)
    data_dir = app.state.data_dir
    weekly.check_ready(conn, data_dir, week)
    busy = jobs.active_job(conn, "journal", week)
    if busy:
        raise jobs.Conflict("이 주의 작업이 이미 진행 중입니다", job_id=busy["id"])
    edited = weekly.edited_week_elements(weekly.week_doc(conn, data_dir, week))
    if edited and not overwrite:
        raise jobs.Conflict("고친 글이 있습니다", edited=edited)
    job = jobs.create_job(conn, "journal", week, list(weekly.STEPS), overwrite)
    jobs.submit(app, job["id"])
    return job["id"]


def start_observation(app, conn, month: str, children: list[int] | None = None,
                      picks: dict[str, list[int]] | None = None, overwrite: bool = False,
                      contexts: dict[str, str] | None = None) -> int:
    docs.check_period("observation", month)
    plan = observation.plan(conn, app.state.data_dir, month, children, picks, contexts)
    busy = jobs.active_job(conn, "observation", month)
    if busy:
        raise jobs.Conflict("이 달의 작업이 이미 진행 중입니다", job_id=busy["id"])
    if plan["edited"] and not overwrite:
        raise jobs.Conflict("고친 글이 있습니다", edited=plan["edited"])
    steps, labels, extra = observation.job_extras(plan)
    job = jobs.create_job(conn, "observation", month, steps, overwrite, labels=labels, extra=extra)
    jobs.submit(app, job["id"])
    return job["id"]
