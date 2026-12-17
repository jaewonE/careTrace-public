"""문서 저장과 버전. 문서 파일을 만들거나 고치는 길은 모두 여기를 지난다."""

import shutil
from pathlib import Path

from ..store import docs
from ..store.db import now
from .errors import Conflict, Invalid, NotFound


def _history_path(data_dir: Path, type_: str, period: str, n: int) -> Path:
    return Path(data_dir) / "docs" / ".history" / type_ / period / f"v{n:04d}.md"


def new_version(conn, data_dir: Path, document_id: int, cause: str, element_key: str | None = None,
                generation_id: int | None = None) -> int:
    row = conn.execute("SELECT type, period, version FROM document WHERE id = ?", (document_id,)).fetchone()
    if not row:
        raise NotFound("문서가 없습니다")
    n = row["version"] + 1
    while _history_path(data_dir, row["type"], row["period"], n).exists():  # 지워졌다 다시 생긴 문서가 옛 판을 덮지 않게
        n += 1
    dest = _history_path(data_dir, row["type"], row["period"], n)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(docs.doc_path(data_dir, row["type"], row["period"]), dest)
    conn.execute(
        "INSERT INTO document_version (document_id, version, cause, element_key, generation_id, path, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (document_id, n, cause, element_key, generation_id, dest.relative_to(Path(data_dir) / "docs" / ".history").as_posix(), now()),
    )
    conn.execute("UPDATE document SET version = ? WHERE id = ?", (n, document_id))
    return n


def _load(conn, data_dir: Path, type_: str, period: str) -> docs.Doc:
    docs.refresh_one(conn, data_dir, type_, period)  # 바깥에서 고친 것이 있으면 먼저 반영
    path = docs.doc_path(data_dir, type_, period)
    if path.is_file():
        return docs.read_doc(path)
    return docs.Doc(meta=docs.new_meta(conn, type_, period))


def _element_info(conn, doc_id: int, key: str) -> dict:
    r = conn.execute("SELECT * FROM element WHERE document_id = ? AND key = ?", (doc_id, key)).fetchone()
    v = conn.execute("SELECT version FROM document WHERE id = ?", (doc_id,)).fetchone()["version"]
    return {
        "key": r["key"], "kind": r["kind"], "child_id": r["child_id"], "text": r["text"],
        "hash": r["text_hash"], "input": docs.is_input(r["kind"]),
        "edited": bool(r["generated_hash"]) and r["generated_hash"] != r["text_hash"],
        "version": v,
    }


def save_element(conn, data_dir: Path, type_: str, period: str, key: str, text: str, base_hash: str | None) -> dict:
    key = docs.clean_key(key)
    if docs.kind_of(type_, key) == "export":
        raise Invalid("한글 내보내기 섹션은 직접 고칠 수 없습니다. 내보낼 때 지금 문서로 다시 만들어집니다")
    doc = _load(conn, data_dir, type_, period)
    path = docs.doc_path(data_dir, type_, period)
    existing = docs.get_element(doc, key)
    if existing and docs.text_hash(existing.text) != (base_hash or ""):
        raise Conflict("다른 곳에서 먼저 고쳤습니다", current_text=existing.text, current_hash=docs.text_hash(existing.text))
    if type_ == "notice":
        # 화면에서 교사 글만 보내거나 전체 이름 줄을 보내도, 저장은 항상 부르는 이름으로 맞춘다.
        from . import attendance
        if key == attendance.NOTES_KEY:
            text = attendance.merge_notes(text, attendance.absence_lines(conn, period))
    old_text = existing.text if existing else None
    docs.set_element(doc, key, text)
    if old_text is not None and old_text == docs.get_element(doc, key).text:
        doc_id = docs._row(conn, type_, period)["id"]
        return _element_info(conn, doc_id, key)
    docs.write_atomic(path, docs.render(doc))
    doc_id, _ = docs.index_doc(conn, data_dir, type_, period)
    if not docs.is_input(docs.kind_of(type_, key)):
        new_version(conn, data_dir, doc_id, "edit", element_key=key)
    if type_ == "journal" and docs.kind_of(type_, key) == "journal_day" and not text.strip():
        # 빈 날짜별 일지는 파일에서 머리글까지 빠진다. 저장 응답은 비운 요소로 돌려준다.
        row = docs._row(conn, type_, period)
        return {"key": key, "kind": "journal_day", "child_id": None, "text": "", "hash": docs.text_hash(""),
                "input": False, "edited": False, "version": row["version"]}
    return _element_info(conn, doc_id, key)


def write_elements(conn, data_dir: Path, type_: str, period: str, items: list[tuple[str, str]], cause: str,
                   generation_id: int | None = None, meta: dict | None = None,
                   mark_generated: bool | None = None, remove_keys: list[str] | None = None) -> int:
    """remove_keys: 지울 요소(쓰는 요소와 같은 key면 지우지 않는다). 지운 것도 같은 버전 하나에 담긴다.
    mark_generated: None이면 cause가 generate일 때만 쓴 요소 전부의 generated_hash를 채운다.
    True면 cause와 상관없이 입력 요소가 아닌 쓴 요소만 채운다(가져오기). False면 채우지 않는다."""
    doc = _load(conn, data_dir, type_, period)
    for key, text in items:
        docs.set_element(doc, docs.clean_key(key), text)
    if remove_keys:
        keep = {docs.clean_key(k) for k, _ in items}
        gone = {docs.clean_key(k) for k in remove_keys} - keep
        doc.elements = [e for e in doc.elements if e.key not in gone]
    for k, v in (meta or {}).items():
        doc.meta[k] = str(v)
    docs.write_atomic(docs.doc_path(data_dir, type_, period), docs.render(doc))
    hashes = None
    if mark_generated is None:
        if cause == "generate":
            hashes = {k: docs.text_hash(docs.get_element(doc, k).text) for k, _ in items}
    elif mark_generated:
        hashes = {k: docs.text_hash(docs.get_element(doc, k).text) for k, _ in items
                  if not docs.is_input(docs.kind_of(type_, k))}
    doc_id, _ = docs.index_doc(conn, data_dir, type_, period, hashes)
    return new_version(conn, data_dir, doc_id, cause,
                       element_key=items[0][0] if len(items) == 1 and not remove_keys else None,
                       generation_id=generation_id)


def set_meta(conn, data_dir: Path, type_: str, period: str, values: dict[str, str | None]) -> None:
    """머리말 값만 고친다. None은 키 삭제. 버전 없이 저장하며 문서가 없으면 만든다."""
    doc = _load(conn, data_dir, type_, period)
    for k, v in values.items():
        if v is None:
            doc.meta.pop(k, None)
        else:
            doc.meta[k] = str(v)
    docs.write_atomic(docs.doc_path(data_dir, type_, period), docs.render(doc))
    docs.index_doc(conn, data_dir, type_, period)


def _doc_id(conn, type_: str, period: str) -> int:
    docs.check_period(type_, period)
    row = docs._row(conn, type_, period)
    if not row:
        raise NotFound("문서가 없습니다")
    return row["id"]


def list_versions(conn, type_: str, period: str) -> list[dict]:
    doc_id = _doc_id(conn, type_, period)
    return [
        {"n": r["version"], "cause": r["cause"], "element_key": r["element_key"], "created_at": r["created_at"]}
        for r in conn.execute("SELECT * FROM document_version WHERE document_id = ? ORDER BY version DESC", (doc_id,))
    ]


def _version_row(conn, type_: str, period: str, n: int):
    doc_id = _doc_id(conn, type_, period)
    r = conn.execute("SELECT * FROM document_version WHERE document_id = ? AND version = ?", (doc_id, n)).fetchone()
    if not r:
        raise NotFound("그 버전이 없습니다")
    return r


def read_version(conn, data_dir: Path, type_: str, period: str, n: int) -> str:
    r = _version_row(conn, type_, period, n)
    p = Path(data_dir) / "docs" / ".history" / r["path"]
    if not p.is_file():
        raise NotFound("버전 파일이 없습니다")
    return p.read_text(encoding="utf-8")


def get_version(conn, data_dir: Path, type_: str, period: str, n: int) -> dict:
    r = _version_row(conn, type_, period, n)
    text = read_version(conn, data_dir, type_, period, n)
    doc = docs.parse(text)
    return {
        "n": n, "cause": r["cause"], "element_key": r["element_key"], "created_at": r["created_at"], "text": text,
        "elements": [{"key": e.key, "kind": docs.kind_of(type_, e.key), "text": e.text} for e in doc.elements],
    }


def restore(conn, data_dir: Path, type_: str, period: str, n: int) -> int:
    text = read_version(conn, data_dir, type_, period, n)
    try:
        docs.parse(text)
    except Invalid:
        raise Invalid("그 버전 파일을 읽을 수 없습니다") from None
    docs.refresh_one(conn, data_dir, type_, period)
    docs.write_atomic(docs.doc_path(data_dir, type_, period), text)
    doc_id, _ = docs.index_doc(conn, data_dir, type_, period)
    return new_version(conn, data_dir, doc_id, "restore")
