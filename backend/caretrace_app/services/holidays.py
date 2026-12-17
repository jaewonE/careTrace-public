"""대한민국 공휴일 받기와 교사의 선택을 합친 쉬는 날 판단."""

import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from ..store.db import connect
from .errors import Invalid

ICS_URL = "https://calendar.daehyeoni.dev/holidays.ics"
RETRY_SECONDS = 6 * 60 * 60
KST = timezone(timedelta(hours=9))
log = logging.getLogger(__name__)


def korea_today() -> date:
    """Windows의 tzdata 설치 여부와 관계없는 대한민국 날짜."""
    return datetime.now(KST).date()


def fetch_ics() -> str:
    # 파이썬 기본 User-Agent는 그 서버가 403으로 막는다. 이름만 밝히는 짧은 값을 쓴다.
    with urlopen(Request(ICS_URL, headers={"User-Agent": "careTrace/1.0"}), timeout=10) as response:
        return response.read().decode("utf-8-sig")


def _unescape(value: str) -> str:
    return re.sub(r"\\([nN,;\\])", lambda m: " " if m[1] in "nN" else m[1], value).strip()


def parse_ics(text: str) -> dict[str, str]:
    """접힌 줄을 펴고 VEVENT의 종일 날짜와 이름만 읽는다. 잘못된 행은 건너뛴다."""
    lines: list[str] = []
    for line in text.lstrip("\ufeff").splitlines():
        if line.startswith((" ", "\t")):
            if lines:
                lines[-1] += line[1:]
        else:
            lines.append(line)
    names: dict[str, list[str]] = {}
    event = None
    for line in lines:
        if line == "BEGIN:VEVENT":
            event = {}
        elif line == "END:VEVENT":
            if event and event.get("date") and event.get("name"):
                bucket = names.setdefault(event["date"], [])
                if event["name"] not in bucket:
                    bucket.append(event["name"])
            event = None
        elif event is not None:
            key, sep, value = line.partition(":")
            if not sep:
                continue
            field = key.split(";", 1)[0]
            if field == "SUMMARY":
                event["name"] = _unescape(value)
            elif field == "DTSTART" and re.fullmatch(r"\d{8}", value):
                try:
                    event["date"] = date(int(value[:4]), int(value[4:6]), int(value[6:])).isoformat()
                except ValueError:
                    pass
    return {day: ", ".join(items) for day, items in names.items()}


class HolidaySync:
    """앱 하나의 동기화 잠금·마지막 시도. 연결은 받는 스레드 안에서 따로 연다."""

    def __init__(self, db_path: Path, *, automatic: bool = True, fetch=None, today=None, clock=None):
        self.db_path = db_path
        self.automatic = automatic
        self.fetch = fetch or fetch_ics
        self.today = today or korea_today
        self.clock = clock or time.monotonic
        self.lock = threading.Lock()
        self.last_attempt: tuple[int, float] | None = None
        self.ready_year: int | None = None   # 올해 공휴일이 있다고 확인한 해(요청마다 DB를 보지 않게)

    def ensure(self, *, force: bool = False, wait: bool = False) -> dict:
        result = {"count": 0, "years": [], "error": ""}
        if not force and not self.automatic:
            return result
        if not force and self.ready_year == self.today().year:
            return result
        if not self.lock.acquire(blocking=False):
            if wait and not force:
                # 첫 화면이 다운로드 직전의 빈 결과를 계속 보여 주지 않게 기다린다.
                with self.lock:
                    pass
                return result
            return {**result, "error": "공휴일을 이미 받는 중입니다"} if force else result
        conn = None
        try:
            year = self.today().year
            at = self.clock()
            conn = connect(self.db_path)
            if not force:
                if conn.execute("SELECT 1 FROM holiday WHERE date >= ? AND date <= ? LIMIT 1",
                                (f"{year:04d}-01-01", f"{year:04d}-12-31")).fetchone():
                    self.ready_year = year
                    return result
                if self.last_attempt and self.last_attempt[0] == year and at - self.last_attempt[1] < RETRY_SECONDS:
                    return result
            self.last_attempt = (year, at)
            days = parse_ics(self.fetch())
            if not any(day.startswith(f"{year:04d}-") for day in days):
                message = f"받은 공휴일에 {year}년 날짜가 없습니다"
                log.warning(message)
                return {**result, "error": message}
            days = {day: name for day, name in days.items() if int(day[:4]) >= year}
            fetched = datetime.now(KST).isoformat(timespec="seconds")
            with conn:
                conn.executemany(
                    "INSERT INTO holiday(date, name, source, fetched_at) VALUES (?, ?, 'ics', ?) "
                    "ON CONFLICT(date) DO UPDATE SET name=excluded.name, source=excluded.source, fetched_at=excluded.fetched_at",
                    [(day, name, fetched) for day, name in days.items()])
            self.ready_year = year
            return {"count": len(days), "years": sorted({int(day[:4]) for day in days}), "error": ""}
        except Exception as exc:
            log.warning("공휴일을 받지 못했습니다: %s", exc)
            return {**result, "error": str(exc) or type(exc).__name__}
        finally:
            if conn is not None:
                conn.close()
            self.lock.release()


def public_name(conn, day: date) -> str:
    row = conn.execute("SELECT name FROM holiday WHERE date = ?", (day.isoformat(),)).fetchone()
    return row["name"] if row else ""


def holiday_info(conn, data_dir: Path, day: date) -> dict[str, str]:
    """교사 휴원 이름 → 개원 표시 → 자동 공휴일 순으로 판단한다. 파일은 만들지 않는다."""
    from ..store import docs

    meta = {}
    path = docs.doc_path(data_dir, "notice", day.isoformat())
    try:
        if path.is_file():
            meta = docs.read_doc(path).meta
    except (OSError, Invalid):
        log.warning("쉬는 날 머리말을 읽지 못했습니다: %s", day)
    name = meta.get("holiday", "").strip()
    if name:
        return {"name": name, "source": "teacher"}
    if meta.get("workday", "").strip().lower() == "yes":
        return {"name": "", "source": ""}
    name = public_name(conn, day)
    return {"name": name, "source": "public" if name else ""}


def display_info(conn, data_dir: Path, day: date) -> dict[str, str]:
    """화면용. 교사 휴원 이름이 공휴일 달력의 이름과 같으면(옛 화면이 그대로 적어 둔 것) 공휴일로 보인다.
    생성 입력(`holiday_info`)은 바꾸지 않는다."""
    info = holiday_info(conn, data_dir, day)
    if info["source"] == "teacher" and info["name"] == public_name(conn, day):
        return {"name": info["name"], "source": "public"}
    return info


def holiday_name(conn, data_dir: Path, day: date) -> str:
    return holiday_info(conn, data_dir, day)["name"]


def list_holidays(conn, data_dir: Path, first: date, last: date) -> list[dict]:
    out = []
    day = first
    while day <= last:
        info = holiday_info(conn, data_dir, day)
        if info["name"]:
            out.append({"date": day.isoformat(), **info})
        if day == last:
            break
        day += timedelta(days=1)
    return out
