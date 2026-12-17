"""마크다운 문서(자료 폴더/docs)의 읽기·쓰기·색인·검색.

파일이 원본이고 DB의 document·element는 색인이다. 버전 만들기는 services/versions.py가 맡고,
여기서는 바깥에서 고친 파일을 발견했을 때만 불러 쓴다(순환 import를 피하려고 함수 안에서 import).
"""

import hashlib
import logging
import os
import re
import sqlite3
import stat
import tempfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import quote

from ..services.errors import Invalid, NotFound
from ..services.formats import EXPECTATION_KEY, SPECIAL_KEY, TOYS_KEY, NOTE_KEY

TYPES = ("notice", "journal", "observation")
EXPORT_KEY = "한글 내보내기"
INPUT_KINDS = ("memo", "extra", "notes", "week_input", "week_note", "obs_memo")
_HEADING = re.compile(r"^## (.+)$")
_DAY_HEADING = re.compile(r"^### (\d{4}-\d{2}-\d{2}) ([월화수목금토일])$")
_DAY_KEY = re.compile(r"^일지: (\d{4}-\d{2}-\d{2})$")
log = logging.getLogger(__name__)


@dataclass
class Element:
    key: str
    text: str


@dataclass
class Doc:
    meta: dict[str, str] = field(default_factory=dict)
    preamble: str = ""
    elements: list[Element] = field(default_factory=list)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------- 형식 ----------

def _clean(text: str) -> str:
    """요소 글을 저장 형태로: \\r\\n → \\n, 앞쪽 빈 줄·뒤쪽 공백 제거, 줄머리 `## `는 `### `로."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.lstrip("\n").rstrip()
    return "\n".join("#" + line if line.startswith("## ") else line for line in text.split("\n"))


def parse(text: str) -> Doc:
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    doc = Doc()
    i = 0
    if lines and lines[0].rstrip() == "---":
        end = next((n for n in range(1, len(lines)) if lines[n].rstrip() == "---"), None)
        if end is None:
            raise Invalid("머리말(---)이 닫히지 않았습니다")
        for line in lines[1:end]:
            if not line.strip():
                continue
            key, sep, value = line.partition(":")
            if not sep or not key.strip():
                raise Invalid(f"머리말 줄을 읽을 수 없습니다: {line}")
            doc.meta[key.strip()] = value.strip()
        i = end + 1
    pre: list[str] = []
    while i < len(lines) and not _HEADING.match(lines[i]):
        pre.append(lines[i])
        i += 1
    doc.preamble = "".join(line + "\n" for line in pre)
    seen: set[str] = set()
    while i < len(lines):
        key = _HEADING.match(lines[i]).group(1).strip()
        if not key:
            raise Invalid("빈 머리글이 있습니다")
        if key in seen:
            raise Invalid(f"같은 머리글이 두 번 나옵니다: {key}", key=key)
        seen.add(key)
        i += 1
        body: list[str] = []
        while i < len(lines) and not _HEADING.match(lines[i]):
            body.append(lines[i])
            i += 1
        if body and body[0] == "":
            body.pop(0)
        if key == "날짜별 일지" and doc.meta.get("type") == "journal":
            current = None
            day_body = []

            def append_day():
                if current is not None:
                    if current in seen:
                        raise Invalid(f"같은 머리글이 두 번 나옵니다: {current}", key=current)
                    seen.add(current)
                    doc.elements.append(Element(current, "\n".join(day_body).strip("\n").rstrip()))

            for line in body:
                match = _DAY_HEADING.fullmatch(line)
                try:
                    day = date.fromisoformat(match[1]) if match else None
                except ValueError:
                    day = None  # 달력에 없는 날짜는 본문으로 보존한다
                if day is not None:
                    append_day()
                    current, day_body = day_key(day), []
                    if doc.meta.get("week") != _iso_week(day):
                        log.warning("날짜별 일지 %s는 문서 주 %s와 다릅니다. 요소를 보존합니다", day, doc.meta.get("week"))
                    if match[2] != "월화수목금토일"[day.weekday()]:
                        log.warning("날짜별 일지 %s의 요일을 날짜에 맞춰 읽습니다", day)
                else:
                    day_body.append(line)
            append_day()
        else:
            doc.elements.append(Element(key, "\n".join(body).rstrip()))
    return doc


def render(doc: Doc) -> str:
    out = ["---\n"]
    for k, v in doc.meta.items():
        out.append(f"{k}: {v}\n" if v else f"{k}:\n")
    out.append("---\n")
    out.append(doc.preamble)
    elements = list(doc.elements)
    days = []
    if doc.meta.get("type") == "journal":
        days = sorted((e for e in elements if _DAY_KEY.fullmatch(e.key) and e.text.strip()), key=lambda e: e.key)
        first = ("주간 입력", EXPECTATION_KEY, SPECIAL_KEY, TOYS_KEY)
        elements = [e for key in first for e in elements if e.key == key] + [
            e for e in elements if e.key not in first and e.key != NOTE_KEY and not _DAY_KEY.fullmatch(e.key)
        ] + [e for e in elements if e.key == NOTE_KEY]   # 비고는 맨 끝
    sections = [f"## {e.key}\n{e.text}\n" for e in elements]
    if days:
        body = []
        for e in days:
            day = date.fromisoformat(e.key[4:])
            body.append(f"### {day.isoformat()} {'월화수목금토일'[day.weekday()]}\n{e.text}\n")
        section = "## 날짜별 일지\n" + "\n".join(body)
        pos = sum(e.key in ("주간 입력", EXPECTATION_KEY, SPECIAL_KEY, TOYS_KEY) for e in elements)
        sections.insert(pos, section)
    out.append("\n".join(sections))
    return "".join(out)


def get_element(doc: Doc, key: str) -> Element | None:
    return next((e for e in doc.elements if e.key == key), None)


def set_element(doc: Doc, key: str, text: str) -> None:
    text = _clean(text)
    el = get_element(doc, key)
    if el:
        el.text = text
    else:
        doc.elements.append(Element(key, text))


def clean_key(key: str) -> str:
    key = (key or "").strip()
    if not key or "\n" in key or "\r" in key:
        raise Invalid("요소 이름이 올바르지 않습니다")
    match = _DAY_KEY.fullmatch(key)
    if match:
        try:
            date.fromisoformat(match[1])
        except ValueError:
            raise Invalid("일지 요소의 날짜가 올바르지 않습니다") from None
    return key


def day_key(day: date) -> str:
    return f"일지: {day.isoformat()}"


def kind_of(type_: str, key: str) -> str:
    if type_ in ("journal", "observation", "notice") and (key == EXPORT_KEY or key.startswith(EXPORT_KEY + ":")):
        return "export"   # 한글 내보내기 섹션: 화면 목록·검색·생성 입력에 쓰지 않는다
    if type_ == "notice":
        if key == "메모":
            return "memo"
        if key == "일지 추가 맥락":
            return "extra"
        if key == "반 운영 특이사항":
            return "notes"
        if key == "일지":
            return "journal_day"
        if key.startswith("알림장:"):
            return "notice"
    elif type_ == "journal":
        if _DAY_KEY.fullmatch(key):
            return "journal_day"
        if key == "주간 입력":
            return "week_input"
        return "week_note" if key == NOTE_KEY else "week_part"
    elif type_ == "observation":
        return "obs_memo" if key.startswith("비고 메모:") else "observation"
    return "other"


def is_input(kind: str) -> bool:
    return kind in INPUT_KINDS


def child_for(conn: sqlite3.Connection, type_: str, key: str) -> int | None:
    kind = kind_of(type_, key)
    if kind == "notice":
        name = key.split(":", 1)[1].strip()
    elif kind == "observation":
        name = key
    elif kind == "obs_memo":
        name = key.split(":", 1)[1].strip()
    else:
        return None
    row = conn.execute(
        "SELECT id FROM child WHERE short_name = ? OR name = ? ORDER BY id LIMIT 1", (name, name)
    ).fetchone()
    return row["id"] if row else None


# ---------- 경로·기간 ----------

def check_period(type_: str, period: str) -> None:
    if type_ not in TYPES:
        raise Invalid("문서 종류는 notice, journal, observation 중 하나입니다")
    try:
        if type_ == "notice":
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", period):
                raise ValueError
            date.fromisoformat(period)
        elif type_ == "journal":
            m = re.fullmatch(r"(\d{4})-W(\d{2})", period)
            if not m:
                raise ValueError
            date.fromisocalendar(int(m[1]), int(m[2]), 1)
        else:
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
                raise ValueError
    except ValueError:
        shape = {"notice": "YYYY-MM-DD", "journal": "YYYY-Www", "observation": "YYYY-MM"}[type_]
        raise Invalid(f"기간 형식이 올바르지 않습니다({shape}): {period}") from None


def doc_path(data_dir: Path, type_: str, period: str) -> Path:
    check_period(type_, period)
    return Path(data_dir) / "docs" / type_ / f"{period}.md"


def new_meta(conn: sqlite3.Connection, type_: str, period: str) -> dict[str, str]:
    check_period(type_, period)
    row = conn.execute("SELECT id FROM term WHERE end_date IS NULL").fetchone()
    term = str(row["id"]) if row else ""
    if type_ == "notice":
        return {"type": "notice", "date": period, "term": term, "holiday": ""}
    if type_ == "journal":
        y, w = int(period[:4]), int(period[6:])
        return {
            "type": "journal", "week": period,
            "start": date.fromisocalendar(y, w, 1).isoformat(),
            "end": date.fromisocalendar(y, w, 5).isoformat(),
            "term": term,
        }
    # 관찰일지: 그 달 1일이 속한 텀(없으면 현재 텀)
    first = conn.execute("SELECT id FROM term WHERE start_date <= ? AND (end_date IS NULL OR end_date >= ?) "
                         "ORDER BY start_date DESC LIMIT 1", (period + "-01",) * 2).fetchone()
    return {"type": "observation", "month": period, "term": str(first["id"]) if first else term}


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_doc(path: Path) -> Doc:
    return parse(path.read_text(encoding="utf-8"))


# ---------- 색인 ----------

def _row(conn, type_, period):
    return conn.execute("SELECT * FROM document WHERE type = ? AND period = ?", (type_, period)).fetchone()


def index_doc(conn: sqlite3.Connection, data_dir: Path, type_: str, period: str,
              generated_hash: dict[str, str] | None = None) -> tuple[int, list[str]]:
    """파일을 읽어 document·element 행을 맞춘다. (document_id, 바뀐 비입력 요소 key 목록)을 돌려준다.

    generated_hash를 주면 그 key의 generated_hash만 바꾼다. 주지 않으면 건드리지 않는다.
    """
    path = doc_path(data_dir, type_, period)
    st = path.stat()
    doc = read_doc(path)
    term = doc.meta.get("term", "")
    term_id = int(term) if term.isdigit() and conn.execute("SELECT 1 FROM term WHERE id = ?", (int(term),)).fetchone() else None
    rel = path.relative_to(Path(data_dir)).as_posix()
    row = _row(conn, type_, period)
    if row:
        doc_id = row["id"]
        conn.execute("UPDATE document SET term_id = ?, path = ?, mtime = ? WHERE id = ?", (term_id, rel, st.st_mtime, doc_id))
    else:
        doc_id = conn.execute(
            "INSERT INTO document (type, period, term_id, path, mtime) VALUES (?, ?, ?, ?, ?)",
            (type_, period, term_id, rel, st.st_mtime),
        ).lastrowid
    old = {r["key"]: r for r in conn.execute("SELECT * FROM element WHERE document_id = ?", (doc_id,))}
    changed: list[str] = []
    for ord_, el in enumerate(doc.elements):
        kind = kind_of(type_, el.key)
        child_id = child_for(conn, type_, el.key)
        h = text_hash(el.text)
        prev = old.pop(el.key, None)
        if prev is None:
            conn.execute(
                "INSERT INTO element (document_id, key, kind, child_id, ord, text, text_hash) VALUES (?,?,?,?,?,?,?)",
                (doc_id, el.key, kind, child_id, ord_, el.text, h),
            )
            if not is_input(kind):
                changed.append(el.key)
        else:
            if prev["text_hash"] != h and not is_input(kind):
                changed.append(el.key)
            conn.execute(
                "UPDATE element SET kind = ?, child_id = ?, ord = ?, text = ?, text_hash = ? WHERE id = ?",
                (kind, child_id, ord_, el.text, h, prev["id"]),
            )
    for key, prev in old.items():
        conn.execute("DELETE FROM element WHERE id = ?", (prev["id"],))
        if not is_input(prev["kind"]):
            changed.append(key)
    for key, h in (generated_hash or {}).items():
        conn.execute("UPDATE element SET generated_hash = ? WHERE document_id = ? AND key = ?", (h, doc_id, key))
    return doc_id, changed


def index_file(conn: sqlite3.Connection, data_dir: Path, type_: str, period: str,
               generated_hash: dict[str, str] | None = None) -> int:
    return index_doc(conn, data_dir, type_, period, generated_hash)[0]


def refresh_one(conn: sqlite3.Connection, data_dir: Path, type_: str, period: str) -> None:
    """파일 하나의 수정 시각이 DB와 다르면 다시 색인한다(바깥에서 고친 것이면 external 버전)."""
    from ..services import versions

    path = doc_path(data_dir, type_, period)
    row = _row(conn, type_, period)
    try:
        st = path.stat()
    except FileNotFoundError:
        st = None
    if st is None or not stat.S_ISREG(st.st_mode):
        if row:
            _delete_document(conn, row["id"])
        return
    if row and row["mtime"] == st.st_mtime:
        return
    doc_id, changed = index_doc(conn, data_dir, type_, period)
    if row and changed:
        versions.new_version(conn, data_dir, doc_id, "external")


def _delete_document(conn: sqlite3.Connection, doc_id: int) -> None:
    conn.execute("DELETE FROM element WHERE document_id = ?", (doc_id,))
    conn.execute("DELETE FROM document WHERE id = ?", (doc_id,))


def reindex_all(conn: sqlite3.Connection, data_dir: Path) -> int:
    """모든 마크다운을 처음부터 다시 색인한다(수정 시각을 잊게 한 뒤 `reindex_changed`). → 색인한 문서 수"""
    conn.execute("UPDATE document SET mtime = -1")
    return reindex_changed(conn, data_dir)


def reindex_changed(conn: sqlite3.Connection, data_dir: Path) -> int:
    """바뀐 파일만 다시 색인하고 없어진 파일의 행을 지운다. → 지금 있는 문서 수"""
    data_dir = Path(data_dir)
    present: set[tuple[str, str]] = set()
    for type_ in TYPES:
        folder = data_dir / "docs" / type_
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.md")):
            try:
                check_period(type_, p.stem)
                refresh_one(conn, data_dir, type_, p.stem)
            except Invalid:
                continue  # 이름이 기간 형식이 아니거나 깨진 파일은 건너뜀
            present.add((type_, p.stem))
    for row in conn.execute("SELECT id, type, period FROM document").fetchall():
        if (row["type"], row["period"]) not in present:
            _delete_document(conn, row["id"])
    return len(present)


# ---------- 보기·검색 ----------

_LAST_CACHE: dict[tuple, tuple] = {}   # (자료 폴더, type, period) → (version, mtime, 결과). 문서가 바뀌면 키 값이 달라져 다시 계산한다


def last_versions(conn: sqlite3.Connection, data_dir: Path, doc_id: int, type_: str, period: str, version: int,
                  mtime: float) -> dict[str, dict]:
    """요소 키 → 그 요소 글이 마지막으로 바뀐 버전 `{n, cause, created_at}`.

    `.history/<type>/<period>/v*.md`를 번호 순서로 읽어 요소 글(해시)이 앞 버전과 달라진(또는 처음 생긴) 마지막 버전을 찾는다.
    `document_version.element_key`는 생성처럼 여러 요소를 바꾼 버전을 구분하지 못해서 파일을 직접 비교한다.
    버전 파일이 없으면 그 버전은 건너뛴다(앞 버전과 같다고 본다).
    """
    ck = (str(data_dir), type_, period)
    hit = _LAST_CACHE.get(ck)
    if hit and hit[0] == version and hit[1] == mtime:
        return hit[2]
    root = Path(data_dir) / "docs" / ".history"
    prev: dict[str, str] = {}
    last: dict[str, dict] = {}
    for r in conn.execute("SELECT version, cause, path, created_at FROM document_version WHERE document_id = ? "
                          "ORDER BY version", (doc_id,)):
        p = root / r["path"]
        if not p.is_file():
            continue
        try:
            cur = {e.key: text_hash(e.text) for e in parse(p.read_text(encoding="utf-8")).elements}
        except (Invalid, OSError):
            continue
        for key, h in cur.items():
            if prev.get(key) != h:
                last[key] = {"n": r["version"], "cause": r["cause"], "created_at": r["created_at"]}
        prev = cur
    _LAST_CACHE[ck] = (version, mtime, last)
    return last


def get_document(conn: sqlite3.Connection, data_dir: Path, type_: str, period: str) -> dict:
    refresh_one(conn, data_dir, type_, period)
    row = _row(conn, type_, period)
    info = {"name": "", "source": ""}
    if type_ == "notice":
        from ..services.holidays import display_info
        info = display_info(conn, data_dir, date.fromisoformat(period))
    if not row:
        if info["name"]:
            # 자동 공휴일은 파일을 만들지 않아도 하루 화면에 보인다.
            return {"type": type_, "period": period, "meta": new_meta(conn, type_, period),
                    "preamble": "", "version": 0, "elements": [],
                    "holiday": info["name"], "holiday_source": info["source"]}
        raise NotFound("문서가 없습니다")
    doc = read_doc(doc_path(data_dir, type_, period))
    lasts = last_versions(conn, data_dir, row["id"], type_, period, row["version"], row["mtime"])
    elements = [
        {
            "key": r["key"], "kind": r["kind"], "child_id": r["child_id"], "text": r["text"],
            "hash": r["text_hash"], "input": is_input(r["kind"]),
            "edited": bool(r["generated_hash"]) and r["generated_hash"] != r["text_hash"],
            "last_version": None if is_input(r["kind"]) else lasts.get(r["key"]),
        }
        for r in conn.execute("SELECT * FROM element WHERE document_id = ? AND kind <> 'export' ORDER BY ord", (row["id"],))
    ]
    return {"type": type_, "period": period, "meta": doc.meta, "preamble": doc.preamble,
            "version": row["version"], "elements": elements,
            **({"holiday": info["name"], "holiday_source": info["source"]} if type_ == "notice" else {})}


def _snippet(text: str, q: str, radius: int = 30) -> str:
    i = text.lower().find(q.lower())
    if i < 0:
        return text[: radius * 2]
    j = i + len(q)
    a, b = max(0, i - radius), min(len(text), j + radius)
    s = text[a:i] + "[" + text[i:j] + "]" + text[j:b]
    s = s.replace("\n", " ")
    return ("…" if a > 0 else "") + s + ("…" if b < len(text) else "")


def _iso_week(day: date) -> str:
    y, w, _ = day.isocalendar()
    return f"{y}-W{w:02d}"


def _range_filter(from_date: date | None, to_date: date | None) -> tuple[str, list[str]]:
    """경계 날짜를 일·ISO 주·월로 바꿔 비교하면 문서 기간이 겹치는지 알 수 있다."""
    if from_date is None and to_date is None:
        return "", []
    clauses, args = [], []
    for type_ in TYPES:
        parts = ["d.type = ?"]
        args.append(type_)
        for day, op in ((from_date, ">="), (to_date, "<=")):
            if day is None:
                continue
            period = _iso_week(day) if type_ == "journal" else day.isoformat()
            if type_ == "observation":
                period = period[:7]
            parts.append(f"d.period {op} ?")
            args.append(period)
        clauses.append("(" + " AND ".join(parts) + ")")
    return "AND (" + " OR ".join(clauses) + ") ", args


def period_label(type_: str, period: str, conn: sqlite3.Connection | None = None) -> str:
    """화면용 이름: 알림장 '10월 26일 (월)', 보육일지 주 이름, 관찰일지 '2026년 10월'.

    보육일지 끝날은 금요일. `conn`이 있으면 마지막 주간 작성의 끝날(토·일이 들어갔으면 그날)을 써서 주 화면과 맞춘다.
    """
    from ..services import weekly

    if type_ == "notice":
        d = date.fromisoformat(period)
        return f"{d.month}월 {d.day}일 ({'월화수목금토일'[d.weekday()]})"
    if type_ == "journal":
        y, w = int(period[:4]), int(period[6:])
        end = date.fromisocalendar(y, w, 5)
        if conn is not None:
            row = conn.execute("SELECT json_extract(input, '$.end') AS e FROM generation WHERE task = 'journal_week' "
                               "AND period = ? AND ok = 1 ORDER BY id DESC LIMIT 1", (period,)).fetchone()
            if row and row["e"]:
                end = date.fromisoformat(row["e"])
        return weekly.week_label(date.fromisocalendar(y, w, 1), end)
    return f"{period[:4]}년 {int(period[5:])}월"


def result_path(type_: str, period: str, key: str, kind: str) -> str:
    """검색 결과·아이별 목록이 가리키는 화면 주소."""
    if type_ == "journal" and kind == "journal_day":
        return f"/journal/{period}#{key[4:]}"
    if type_ == "notice":
        if kind == "journal_day":
            return f"/journal/{_iso_week(date.fromisoformat(period))}#{period}"
        return f"/notice/{period}#{quote(key, safe='')}"
    return f"/{type_}/{period}#{quote(key, safe='')}"


def search(conn: sqlite3.Connection, q: str, type: str | None = None, child_id: int | None = None,
           limit: int = 50, kinds: list[str] | None = None,
           from_date: date | None = None, to_date: date | None = None) -> list[dict]:
    q = (q or "").strip()
    if not q:
        return []
    sql = ("SELECT d.type, d.period, e.key, e.kind, e.child_id, e.text FROM element e "
           "JOIN document d ON d.id = e.document_id ")
    args: list = []
    if len(q) >= 3:
        sql += "WHERE e.id IN (SELECT rowid FROM element_fts WHERE element_fts MATCH ?) "
        args.append('"' + q.replace('"', '""') + '"')
    else:
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql += "WHERE e.text LIKE ? ESCAPE '\\' "
        args.append(f"%{esc}%")
    sql += "AND e.kind <> 'export' "
    if type:
        sql += "AND d.type = ? "
        args.append(type)
    if child_id is not None:
        sql += "AND e.child_id = ? "
        args.append(child_id)
    if kinds:
        sql += f"AND e.kind IN ({','.join('?' * len(kinds))}) "
        args += kinds
    range_sql, range_args = _range_filter(from_date, to_date)
    sql += range_sql
    args += range_args
    sql += "ORDER BY d.period DESC, d.type, e.ord LIMIT ?"
    args.append(limit)
    return [
        {"type": r["type"], "period": r["period"], "key": r["key"], "kind": r["kind"],
         "child_id": r["child_id"], "snippet": _snippet(r["text"], q),
         "path": result_path(r["type"], r["period"], r["key"], r["kind"]),
         "label": period_label(r["type"], r["period"], conn)}
        for r in conn.execute(sql, args)
    ]


def _preview(els: list[sqlite3.Row]) -> str:
    first = next((e for e in els if not is_input(e["kind"]) and e["text"].strip()), None) \
        or next((e for e in els if e["kind"] == "memo" and e["text"].strip()), None)
    return " ".join(first["text"].split())[:60] if first else ""


def list_documents(conn: sqlite3.Connection, type: str | None = None, child_id: int | None = None,
                   data_dir: Path | None = None, from_date: date | None = None,
                   to_date: date | None = None) -> list[dict]:
    sql = "SELECT d.id, d.type, d.period, d.version, d.path FROM document d WHERE 1=1 "
    args: list = []
    if type:
        sql += "AND d.type = ? "
        args.append(type)
    if child_id is not None:
        sql += "AND EXISTS (SELECT 1 FROM element e WHERE e.document_id = d.id AND e.child_id = ?) "
        args.append(child_id)
    range_sql, range_args = _range_filter(from_date, to_date)
    sql += range_sql
    args += range_args
    sql += "ORDER BY d.period DESC, d.type"
    out = []
    for d in conn.execute(sql, args).fetchall():
        els = conn.execute("SELECT kind, child_id, text FROM element WHERE document_id = ? AND kind <> 'export' ORDER BY ord",
                           (d["id"],)).fetchall()
        kids = sorted({e["child_id"] for e in els if e["child_id"] is not None})
        info = {"name": "", "source": ""}
        if d["type"] == "notice" and data_dir is not None:
            from ..services.holidays import display_info
            info = display_info(conn, data_dir, date.fromisoformat(d["period"]))
        out.append({"type": d["type"], "period": d["period"], "version": d["version"],
                    "element_count": len(els), "child_ids": kids, "holiday": info["name"], "holiday_source": info["source"],
                    "notice_count": sum(e["kind"] == "notice" for e in els),
                    "notes_count": sum(e["kind"] == "notes" for e in els),
                    "part_count": sum(e["kind"] == "week_part" for e in els),
                    "observation_count": sum(e["kind"] == "observation" and e["child_id"] is not None for e in els),
                    "preview": _preview([e for e in els if e["kind"] == "week_part"] if d["type"] == "journal" else els), "label": period_label(d["type"], d["period"], conn)})
    return out


def children_index(conn: sqlite3.Connection, type_: str) -> list[dict]:
    """아이 요소가 있는 문서를 아이별로. 아이 순서: 현재 텀 순서, 그다음 나머지(아이 번호 순). 항목은 최근순."""
    if type_ not in ("notice", "observation"):
        raise Invalid("type은 notice 또는 observation입니다")
    rows = conn.execute(
        "SELECT e.child_id, d.period, e.key, e.kind FROM element e JOIN document d ON d.id = e.document_id "
        "WHERE d.type = ? AND e.child_id IS NOT NULL AND e.kind <> 'obs_memo' ORDER BY d.period DESC, e.ord", (type_,)).fetchall()
    groups: dict[int, list[dict]] = {}
    for r in rows:
        groups.setdefault(r["child_id"], []).append(
            {"period": r["period"], "key": r["key"], "path": result_path(type_, r["period"], r["key"], r["kind"]),
             "label": period_label(type_, r["period"])})
    order = [r["child_id"] for r in conn.execute(
        "SELECT tc.child_id FROM term_child tc JOIN term t ON t.id = tc.term_id WHERE t.end_date IS NULL ORDER BY tc.rowid")]
    ids = [c for c in order if c in groups] + sorted(c for c in groups if c not in order)
    return [{"child_id": c, "items": groups[c]} for c in ids]
