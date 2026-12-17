"""한글(.hwpx) 내보내기.

흐름: 지금 문서 요소와 DB로 내보내기 섹션을 만든다 → 문서에 이미 섹션이 있으면 DB에서만 오는 값을 비교해 다르면
묻는다(409 `mismatches`, 또는 `choices`) → 섹션이 바뀌었으면 문서에 쓰고 버전 하나(원인 `export`) → 섹션과 그림이 지난번과
같고 파일이 있으면 다시 만들지 않고, 아니면 변환해 내보내기 폴더에 덮어쓴다.

문서 요소는 늘 지금 글로 다시 쓴다(요소는 섹션과 같은 파일이라 버전을 되돌리면 함께 되돌아간다).
DB에서만 오는 값(반 이름·결석 줄·아이 정보·관찰 교사·사진)만 비교한다.
"""

import hashlib
import os
import re
import tempfile
from datetime import date
from pathlib import Path

from ..engine import journal
from ..hangul import convert, section, styles
from ..store import docs
from ..store.db import now
from . import attendance, daily, formats, observation, versions, weekly
from . import settings as settings_svc
from .errors import Conflict, Invalid, NotFound

JOURNAL_FOLDER = "보육 일지"
OBSERVATION_FOLDER = "관찰 일지"
NOTICE_FOLDER = "알림장"
CHOICES = ("document", "current")
_ABSENCE_PREFIXES = tuple(f"{w}:" for w in attendance.KIND_LABEL.values())
_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


# ---------- 공통 ----------

def export_dir(conn, staging: Path | None = None) -> Path:
    """한글 파일을 쓸 폴더. staging(자료 폴더)을 주면 기본 경로 대신 자료 폴더의 임시 칸에 만든다
    — 화면에서 '저장 위치 확인'이 켜져 있을 때 받은 파일을 사용자가 고른 곳에 저장하므로 기본 경로에 두지 않는다."""
    if staging is not None:
        return Path(staging) / "tmp" / "hangul"
    return Path(settings_svc.get_settings(conn)["export_dir"]).expanduser()


def asks_location(conn) -> bool:
    return bool(settings_svc.get_settings(conn)["export_ask"])


def safe_name(text: str) -> str:
    return _BAD_NAME.sub("_", text).strip().rstrip(".") or "문서"


def _check_choices(choices) -> dict[str, str] | None:
    if choices is None:
        return None
    if not isinstance(choices, dict):
        raise Invalid("choices 형식이 올바르지 않습니다")
    for k, v in choices.items():
        if v not in CHOICES:
            raise Invalid(f"choices 값은 document 또는 current여야 합니다: {k}")
    return choices


def _check_default(default: str) -> str:
    if default not in CHOICES:
        raise Invalid("prefer는 document 또는 current여야 합니다")
    return default


def _raw_section(data_dir: Path, type_: str, period: str, key: str) -> str | None:
    path = docs.doc_path(data_dir, type_, period)
    if not path.is_file():
        return None
    el = docs.get_element(docs.read_doc(path), key)
    return el.text if el else None


def _resolve(mismatches: list[dict], choices, default: str):
    """어느 값을 쓸지: id → "document" | "current". 값이 다른데 choices가 없으면 409."""
    if mismatches and choices is None:
        raise Conflict("문서와 지금 값이 다릅니다", mismatches=mismatches)
    return lambda mid: (choices or {}).get(mid, default)


def _store(conn, data_dir: Path, type_: str, period: str, items: list[tuple[str, str]]) -> int | None:
    """바뀐 섹션만 문서에 쓰고 버전 하나(원인 export)를 남긴다. 바뀐 것이 없으면 None."""
    path = docs.doc_path(data_dir, type_, period)
    doc = docs.read_doc(path) if path.is_file() else None
    changed = []
    for key, text in items:
        el = docs.get_element(doc, key) if doc else None
        if el is None or el.text != docs._clean(text):
            changed.append((key, text))
    if not changed:
        return None
    return versions.write_elements(conn, data_dir, type_, period, changed, "export")


def _atomic_write(path: Path, data: bytes) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    except OSError as e:
        raise Invalid(f"내보내기 폴더를 만들 수 없습니다: {e}") from e
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except OSError as e:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise Invalid(f"파일을 쓸 수 없습니다(한글에서 열려 있으면 닫아 주세요): {e}") from e


def _write_file(conn, type_: str, period: str, child_id: int | None, path: Path, source_hash: str, build) -> bool:
    """섹션과 그림의 해시가 지난번과 같고 파일이 있으면 만들지 않는다. → 다시 쓰지 않았으면 True"""
    row = conn.execute("SELECT path, source_hash FROM export_file WHERE type = ? AND period = ? AND IFNULL(child_id, 0) = ?",
                       (type_, period, child_id or 0)).fetchone()
    if row and row["source_hash"] == source_hash and row["path"] == str(path) and path.is_file():
        return True
    _atomic_write(path, build())
    conn.execute("DELETE FROM export_file WHERE type = ? AND period = ? AND IFNULL(child_id, 0) = ?", (type_, period, child_id or 0))
    conn.execute("INSERT INTO export_file (type, period, child_id, path, source_hash, exported_at) VALUES (?,?,?,?,?,?)",
                 (type_, period, child_id, str(path), source_hash, now()))
    return False


def _hash(text: str, photos: list[bytes] = (), extra: str = "") -> str:
    h = hashlib.sha256()
    h.update(f"v{styles.CONVERTER_VERSION}\n".encode())
    if extra:
        h.update(extra.encode("utf-8") + b"\0")
    h.update(text.encode("utf-8"))
    for data in photos:
        h.update(b"\0" + hashlib.sha256(data).digest())
    return h.hexdigest()


# ---------- 보육 일지 ----------

def _absence_part(text: str) -> list[str]:
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip().startswith(_ABSENCE_PREFIXES)]


def journal_period_text(first: date, last: date) -> str:
    return f"{first:%Y. %m. %d.} ~ {last:%Y. %m. %d.}".replace(". 0", ". ")


def journal_section(conn, data_dir: Path, week: str, choices=None, default: str = "current") -> tuple[str, list[dict], str]:
    """보육 일지 섹션 글. → (섹션 글, 처음 찾은 다른 값 목록, 파일 이름 앞부분 `2026년 10월 3주`)"""
    docs.check_period("journal", week)
    rows = weekly.week_days(conn, data_dir, week)
    doc = weekly.week_doc(conn, data_dir, week)

    def text_of(key):
        return daily.element_text(doc, key).strip()

    if doc is None or not (text_of(formats.EXPECTATION_KEY) or text_of(formats.NEXT_PLAN_KEY)):
        raise Invalid("아직 만든 주간 일지가 없습니다")
    term = weekly.week_term(conn, rows)
    first, last = weekly.week_span(rows)
    week_name = weekly.week_label(first, last).split(" (")[0]
    old_text = _raw_section(data_dir, "journal", week, section.KEY)
    old = section.parse_journal(old_text) if old_text is not None else None

    class_name, mismatches = term["name"], []
    old_class = old.title.rsplit(" 보육일지 ", 1)[0] if old and " 보육일지 " in old.title else None
    if old_class is not None and old_class != class_name:
        mismatches.append({"id": "class_name", "label": "반 이름", "document": old_class, "current": class_name})
    days = []
    for r in rows:
        if not weekly.included(r):
            continue
        label = journal.day_label(date.fromisoformat(r["date"]))
        cur_abs = attendance.absence_lines(conn, r["date"], full=True)
        old_day = next((d for d in old.days if d.label == label), None) if old else None
        old_abs = _absence_part(old_day.notes) if old_day else None
        if old_abs is not None and old_abs != cur_abs:
            mismatches.append({"id": f"absence:{r['date']}", "label": f"{label} 결석·가정보육",
                               "document": "\n".join(old_abs), "current": "\n".join(cur_abs)})
        days.append((r, label, cur_abs, old_abs))
    pick = _resolve(mismatches, _check_choices(choices), _check_default(default))
    if pick("class_name") == "document" and old_class is not None:
        class_name = old_class
    sec = section.JournalSection(
        title=f"{class_name} 보육일지 {week_name}", period=journal_period_text(first, last),
        expectation=text_of(formats.EXPECTATION_KEY), special=text_of(formats.SPECIAL_KEY),
        toys=_week_toys(doc), next_plan=text_of(formats.NEXT_PLAN_KEY),
        note=text_of(formats.NOTE_KEY) or formats.DEFAULT_NOTE)
    for r, label, cur_abs, old_abs in days:
        text, notes = weekly.day_line(r)
        lines = old_abs if old_abs is not None and pick(f"absence:{r['date']}") == "document" else cur_abs
        sec.days.append(section.JournalDay(label, text, attendance.merge_notes(notes, lines)))
    return section.format_journal(sec), mismatches, f"{first.year}년 {week_name}"


def _week_toys(doc: dict) -> str:
    el = next((e for e in doc["elements"] if e["key"] == formats.TOYS_KEY), None)
    # 새 칸이 아예 없는 옛 문서는 교사가 주간 입력에 적은 놀잇감을 쓴다(HTML 내보내기와 같다)
    return el["text"].strip() if el is not None else ", ".join(weekly.parse_week(daily.element_text(doc, weekly.WEEK_INPUT))["toys"])


def export_journal(conn, data_dir: Path, week: str, choices=None, default: str = "current", staging: bool = False) -> dict:
    """보육 일지 한 주를 .hwpx로 내보낸다. 값이 다르고 choices가 없으면 Conflict(mismatches).
    → {"path", "name", "reused"(파일을 다시 만들지 않음), "section_version"(섹션이 바뀌어 남긴 문서 버전, 없으면 None)}"""
    text, _mismatches, name = journal_section(conn, data_dir, week, choices, default)
    version = _store(conn, data_dir, "journal", week, [(section.KEY, text)])
    saved = docs._clean(text)
    sec = section.parse_journal(saved)
    path = export_dir(conn, data_dir if staging else None) / JOURNAL_FOLDER / f"{safe_name(name)}.hwpx"
    colors = settings_svc.get_settings(conn)["tag_colors"]
    color_key = "\n".join(f"{k}={v}" for k, v in sorted(colors.items()))   # 태그 색을 바꾸면 파일을 다시 만든다
    reused = _write_file(conn, "journal", week, None, path, _hash(saved, extra=color_key),
                         lambda: convert.journal_to_hwpx(sec, colors))
    return {"path": str(path), "name": path.name, "reused": reused, "section_version": version}


# ---------- 관찰 일지 ----------

def _birth_text(value: str | None) -> str:
    try:
        d = date.fromisoformat(value or "")
    except ValueError:
        return value or ""
    return f"{d.year}년 {d.month}월 {d.day}일"


def _live_photos(conn, child_id: int, month: str) -> list[str]:
    return [r["path"] for r in conn.execute(
        "SELECT path FROM observation_image WHERE child_id = ? AND month = ? AND deleted_at IS NULL "
        "ORDER BY position, id LIMIT ?", (child_id, month, 2))]


def _photo_label(conn, path: str) -> str:
    row = conn.execute("SELECT original_name FROM observation_image WHERE path = ?", (path,)).fetchone()
    return (row["original_name"] if row and row["original_name"] else Path(path).name)


def _targets(conn, data_dir: Path, month: str, wanted: list[int] | None):
    """내보낼 수 있는 아이 = 그 달 관찰 요소(글이 있는 것)가 있는 아이. → (텀, 문서, 대상, 건너뜀)"""
    term = observation.month_term(conn, month)
    kids = observation.month_children(conn, term["id"], month)
    by_id = {c["id"]: c for c in kids}
    if wanted is not None:
        unknown = [i for i in dict.fromkeys(wanted) if i not in by_id]
        if unknown:
            raise Invalid(f"이 달 관찰일지 대상이 아닌 아이입니다: {unknown}")
        kids = [by_id[i] for i in dict.fromkeys(wanted)]
    doc = observation.month_doc(conn, data_dir, month)
    targets, skipped = [], []
    for c in kids:
        el = observation.element_of(doc, c["short_name"])
        if el is None or not el["text"].strip():
            skipped.append({"child_id": c["id"], "name": c["name"], "reason": "관찰일지가 없습니다"})
        else:
            targets.append({"child": c, "element": el})
    if not targets:
        raise Invalid("내보낼 관찰일지가 없습니다. 먼저 관찰일지를 만드세요")
    return term, doc, targets, skipped


def observation_sections(conn, data_dir: Path, month: str, wanted: list[int] | None = None,
                         choices=None, default: str = "current"):
    """아이마다 관찰 일지 섹션 글. → (대상 [{child, key, text}], 건너뜀, 다른 값 목록)
    다른 값이 있고 choices가 없으면 Conflict(mismatches)."""
    term, doc, targets, skipped = _targets(conn, data_dir, month, wanted)
    teacher = settings_svc.get_settings(conn)["teacher_name"]
    plans, mismatches = [], []
    for t in targets:
        c = t["child"]
        row = conn.execute("SELECT sex, birth_date FROM child WHERE id = ?", (c["id"],)).fetchone()
        cur = {"class_name": term["name"], "child_name": c["name"], "teacher": teacher,
               "birth": _birth_text(row["birth_date"]), "sex": row["sex"] or "", "photos": _live_photos(conn, c["id"], month)}
        key = section.observation_key(c["short_name"])
        old_text = _raw_section(data_dir, "observation", month, key)
        old = section.parse_observation(old_text) if old_text is not None else None
        found = []
        labels = {"class_name": "반 명", "child_name": "영아 명", "teacher": "관찰 교사", "birth": "생년월일", "sex": "성별", "photos": "사진"}
        if old is not None:
            for field in labels:
                was, now_ = getattr(old, field), cur[field]
                if was != now_:
                    show = (lambda v: "\n".join(_photo_label(conn, p) for p in v)) if field == "photos" else (lambda v: v)
                    found.append({"id": f"{c['id']}:{field}", "label": f"{c['short_name']} · {labels[field]}",
                                  "document": show(was), "current": show(now_)})
        mismatches += found
        plans.append((t, key, cur, old))
    pick = _resolve(mismatches, _check_choices(choices), _check_default(default))
    out = []
    for t, key, cur, old in plans:
        c, el = t["child"], t["element"]
        values = {f: (getattr(old, f) if old is not None and pick(f"{c['id']}:{f}") == "document" else cur[f]) for f in cur}
        obs_text, areas, note = section.split_observation_text(el["text"])
        memo = observation.element_of(doc, f"{observation.MEMO}: {c['short_name']}")
        date_el = observation.element_of(doc, f"{observation.DATE}: {c['short_name']}")
        sec = section.ObservationSection(
            title=f"{int(month[5:])}월 관찰일지", date=date_el["text"].strip() if date_el else "",
            observation=obs_text, areas=areas, note=memo["text"].strip() if memo else note, **values)
        out.append({"child": c, "key": key, "text": section.format_observation(sec)})
    return out, skipped, mismatches


def export_observation(conn, data_dir: Path, month: str, children: list[int] | None = None,
                       choices=None, default: str = "current", staging: bool = False) -> dict:
    """그 달 관찰 일지를 아이마다 .hwpx로 내보낸다(children이 없거나 비면 내보낼 수 있는 아이 전부).
    → {"folder", "files": [{child_id, name, path, reused}], "skipped": [{child_id, name, reason}], "notes": [글], "section_version"}"""
    docs.check_period("observation", month)
    plan, skipped, _ = observation_sections(conn, data_dir, month, children or None, choices, default)
    version = _store(conn, data_dir, "observation", month, [(p["key"], p["text"]) for p in plan])
    folder = export_dir(conn, data_dir if staging else None) / OBSERVATION_FOLDER / f"{month[:4]}년 {int(month[5:])}월"
    files, notes = [], []
    for p in plan:
        c = p["child"]
        saved = docs._clean(p["text"])
        sec = section.parse_observation(saved)
        name = f"관찰 예시 {c['id']:03d}"
        path = folder / f"{name}.hwpx"
        reused = _write_file(conn, "observation", month, c["id"], path, _hash(saved),
                             lambda sec=sec: convert.observation_to_hwpx(sec))
        files.append({"child_id": c["id"], "name": path.name, "path": str(path), "reused": reused})
    return {"folder": str(folder), "files": files, "skipped": skipped, "notes": notes, "section_version": version}


# ---------- 알림장 ----------

def notice_section(conn, data_dir: Path, day: str, choices=None, default: str = "current") -> tuple[str, list[dict]]:
    """알림장 한 날짜의 섹션 글(설계 7절). → (섹션 글, 처음 찾은 다른 값 목록)
    담는 것은 `알림장: <이름>` 요소뿐이다(메모·일지 추가 맥락·반 운영 특이사항·일지 글은 넣지 않는다)."""
    d = daily.parse_day(day)
    iso = d.isoformat()
    doc = daily.read_day(conn, data_dir, d)
    notices = [(e["key"].split(":", 1)[1].strip(), e["text"].strip("\n")) for e in (doc or {}).get("elements", [])
               if e["kind"] == "notice" and e["text"].strip()]
    if not notices:
        raise Invalid("아직 만든 알림장이 없습니다")
    cur = {"class_name": daily.term_for(conn, d)["name"], "teacher": settings_svc.get_settings(conn)["teacher_name"]}
    old_text = _raw_section(data_dir, "notice", iso, section.KEY)
    old = section.parse_notice(old_text) if old_text is not None else None
    labels = {"class_name": "반 명", "teacher": "담임 교사"}
    mismatches = [{"id": f, "label": labels[f], "document": getattr(old, f), "current": cur[f]}
                  for f in labels if old is not None and getattr(old, f) != cur[f]]
    pick = _resolve(mismatches, _check_choices(choices), _check_default(default))
    values = {f: (getattr(old, f) if old is not None and pick(f) == "document" else cur[f]) for f in cur}
    sec = section.NoticeSection(title=f"{d.month}월 {d.day}일 알림장", date=f"{d.year}년 {d.month}월 {d.day}일 ({'월화수목금토일'[d.weekday()]})",
                                notices=notices, **values)
    return section.format_notice(sec), mismatches


def export_notice(conn, data_dir: Path, day: str, choices=None, default: str = "current", staging: bool = False) -> dict:
    """알림장 한 날짜를 .hwpx 한 파일로 내보낸다. 값이 다르고 choices가 없으면 Conflict(mismatches).
    → {"path", "name", "reused", "section_version"}"""
    text, _mismatches = notice_section(conn, data_dir, day, choices, default)
    d = daily.parse_day(day)
    iso = d.isoformat()
    version = _store(conn, data_dir, "notice", iso, [(section.KEY, text)])
    saved = docs._clean(text)
    sec = section.parse_notice(saved)
    path = export_dir(conn, data_dir if staging else None) / NOTICE_FOLDER / f"{d.year}년 {d.month}월" / f"{iso} 알림장.hwpx"
    reused = _write_file(conn, "notice", iso, None, path, _hash(saved), lambda: convert.notice_to_hwpx(sec))
    return {"path": str(path), "name": path.name, "reused": reused, "section_version": version}


def read_export(path: str) -> bytes:
    p = Path(path)
    if not p.is_file():
        raise NotFound("내보낸 파일이 없습니다")
    return p.read_bytes()
