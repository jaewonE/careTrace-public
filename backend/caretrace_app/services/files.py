"""채팅 에이전트가 컴퓨터의 파일을 읽는 일과, 채팅에 끌어다 놓은 파일을 보관하는 일.

- 경로 읽기: 사용자가 알려 준 경로(어디든)의 파일을 글로 바꿔 준다. 앱은 사용자 컴퓨터에서 도는 백엔드라 바로 읽을 수 있다.
  HWP·HWPX·PDF·DOCX·XLSX·이미지는 kordoc CLI(있으면 `kordoc`, 없으면 `npx -y kordoc`)로 마크다운을 만든다.
  kordoc을 못 쓰면 HWP·HWPX·DOCX는 표준 라이브러리만으로 글을 뽑는다(표 모양은 잃는다). 글 파일은 그대로 읽는다.
- 업로드: 화면은 파일 경로를 알 수 없어서(브라우저 정책) 끌어다 놓은 파일을 자료 폴더 `uploads/<YYYYMMDD>/`에 복사해 두고
  그 경로를 메시지에 붙인다. 에이전트는 같은 경로 읽기로 연다.
"""

import io
import os
import re
import struct
import subprocess
import tempfile
import uuid
import zipfile
import zlib
from datetime import date, datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from ..llm import find_exe
from .errors import Invalid, NotFound

MAX_READ_BYTES = 100 * 1024 * 1024
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_CHARS = 30000
KORDOC_TIMEOUT_S = 180
TEXT_EXTS = {"txt", "md", "markdown", "csv", "tsv", "json", "log", "xml", "html", "htm", "yaml", "yml", "ini"}
KORDOC_EXTS = {"hwp", "hwpx", "hml", "pdf", "docx", "xlsx", "xls",
               "png", "jpg", "jpeg", "webp", "tif", "tiff", "gif", "bmp", "heic"}
LIST_LIMIT = 300


# ---------- 경로 ----------

def clean_path(raw: str) -> Path:
    """사용자가 붙여 넣은 경로를 정리한다: 앞뒤 따옴표(Windows '경로로 복사'), file:// 접두, ~."""
    s = (raw or "").strip().strip('"').strip("'").strip()
    if s.startswith("file://"):
        from urllib.parse import unquote, urlparse
        u = urlparse(s)
        s = unquote(u.path)
        if re.match(r"^/[A-Za-z]:", s):   # file:///C:/...
            s = s[1:]
    if not s:
        raise Invalid("파일 경로를 알려 주세요")
    return Path(os.path.expandvars(s)).expanduser()


def _resolve(data_dir: Path, raw: str) -> Path:
    p = clean_path(raw)
    if not p.is_absolute():   # 상대 경로는 업로드 폴더 기준(예: '20261115/ab12_계획안.hwp')
        p = uploads_dir(data_dir) / p
    return p


# ---------- 읽기 ----------

def read_file(data_dir: Path, path: str, start: int = 0, max_chars: int = MAX_CHARS, pages: str | None = None) -> dict:
    """파일을 글(마크다운)로 읽는다. 길면 start부터 max_chars만 주고 next_start를 알려 준다."""
    p = _resolve(data_dir, path)
    if not p.exists():
        raise NotFound(f"파일이 없습니다: {p}")
    if p.is_dir():
        raise Invalid("폴더입니다. 폴더 안을 보려면 list_folder를 쓰세요")
    size = p.stat().st_size
    if size > MAX_READ_BYTES:
        raise Invalid(f"파일이 너무 큽니다({size // (1024 * 1024)}MB). 100MB까지 읽습니다")
    ext = p.suffix.lower().lstrip(".")
    try:
        text, how = _convert(p, ext, pages)
    except PermissionError:
        raise Invalid(f"이 파일을 읽을 권한이 없습니다: {p}")
    start = max(0, int(start or 0))
    max_chars = max(1000, min(int(max_chars or MAX_CHARS), 100000))
    part = text[start:start + max_chars]
    end = start + len(part)
    out = {"path": str(p), "name": p.name, "size": size, "reader": how, "total_chars": len(text),
           "start": start, "text": part}
    if end < len(text):
        out["next_start"] = end
        out["note"] = f"글이 길어 {start}~{end}자만 보냈습니다. 이어 읽으려면 start={end}로 다시 부르세요."
    if not text.strip():
        out["note"] = "글을 찾지 못했습니다(그림만 있거나 암호가 걸린 문서일 수 있습니다)."
    return out


def _convert(p: Path, ext: str, pages: str | None) -> tuple[str, str]:
    if ext in TEXT_EXTS:
        return _read_text(p), "text"
    if ext in KORDOC_EXTS:
        err = ""
        try:
            got = _kordoc(p, pages)
            if got is not None:
                return got, "kordoc"
        except Invalid as e:
            err = e.message
        fallback = {"hwp": _hwp_text, "hwpx": _hwpx_text, "docx": _docx_text}.get(ext)
        if fallback:
            return fallback(p), f"{ext}-text"
        raise Invalid(err or f".{ext} 파일은 kordoc이 있어야 읽을 수 있습니다(Node.js 설치 필요)")
    # 모르는 확장자: 글이면 읽고, 아니면 거절
    data = p.read_bytes()[:4096]
    if b"\x00" in data:
        raise Invalid(f".{ext or '(확장자 없음)'} 파일은 읽을 수 없는 형식입니다")
    return _read_text(p), "text"


def _read_text(p: Path) -> str:
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "cp949", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _kordoc_cmd() -> list[str] | None:
    exe = find_exe("kordoc")
    if exe:
        return [exe]
    npx = find_exe("npx")
    return [npx, "-y", "kordoc"] if npx else None


def _kordoc(p: Path, pages: str | None) -> str | None:
    """kordoc으로 마크다운. 실행 파일이 없으면 None, 실패하면 Invalid."""
    cmd = _kordoc_cmd()
    if not cmd:
        return None
    with tempfile.TemporaryDirectory(prefix="caretrace_kordoc_") as tmp:
        out = Path(tmp) / "out.md"
        args = [*cmd, str(p), "-o", str(out)]
        if pages:
            args += ["-p", str(pages)]
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            r = subprocess.run(args, cwd=tmp, capture_output=True, timeout=KORDOC_TIMEOUT_S,
                               stdin=subprocess.DEVNULL, creationflags=flags)
        except subprocess.TimeoutExpired:
            raise Invalid("문서를 읽는 데 너무 오래 걸립니다")
        except OSError:
            return None
        if out.exists():
            return out.read_text(encoding="utf-8", errors="replace")
        msg = (r.stderr or r.stdout or b"").decode("utf-8", errors="replace").strip().splitlines()
        raise Invalid("문서를 읽지 못했습니다" + (f": {msg[-1][:200]}" if msg else ""))


# ---------- kordoc 없이: HWPX·DOCX (zip 안 XML) ----------

def _xml_text(xml: bytes, text_tag: str, para_tag: str, tab_tag: str | None = None) -> str:
    out: list[str] = []
    for _, el in ET.iterparse(io.BytesIO(xml), events=("end",)):
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == text_tag and el.text:
            out.append(el.text)
        elif tab_tag and tag == tab_tag:
            out.append("\t")
        elif tag == para_tag:
            out.append("\n")
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()


def _hwpx_text(p: Path) -> str:
    with zipfile.ZipFile(p) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
                       key=lambda n: int(re.search(r"\d+", n.rsplit("/", 1)[-1]).group()))
        return "\n\n".join(_xml_text(z.read(n), "t", "p", "tab") for n in names)


def _docx_text(p: Path) -> str:
    with zipfile.ZipFile(p) as z:
        return _xml_text(z.read("word/document.xml"), "t", "p", "tab")


# ---------- kordoc 없이: HWP 5.x (OLE 복합 문서 → BodyText/Section* 레코드) ----------

class _Cfb:
    """읽기 전용 최소 OLE 복합 파일 읽개(스트림 이름 → 내용)."""

    def __init__(self, data: bytes):
        if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            raise Invalid("HWP 5 형식이 아닙니다")
        self.d = data
        self.ss = 1 << struct.unpack_from("<H", data, 0x1E)[0]
        self.mss = 1 << struct.unpack_from("<H", data, 0x20)[0]
        n_fat, dir_start = struct.unpack_from("<II", data, 0x2C)
        self.cutoff, mf_start, n_mf, difat_start, n_difat = struct.unpack_from("<IIIII", data, 0x38)
        difat = list(struct.unpack_from("<109I", data, 0x4C))
        s = difat_start
        for _ in range(n_difat):
            if s >= 0xFFFFFFFA:
                break
            vals = struct.unpack_from(f"<{self.ss // 4}I", self._sec(s))
            difat += vals[:-1]
            s = vals[-1]
        self.fat: list[int] = []
        for s in difat[:n_fat]:
            self.fat += struct.unpack_from(f"<{self.ss // 4}I", self._sec(s))
        dirs = self._chain(dir_start)
        self.entries = []
        for i in range(0, len(dirs), 128):
            e = dirs[i:i + 128]
            nlen = struct.unpack_from("<H", e, 0x40)[0]
            name = e[:max(0, nlen - 2)].decode("utf-16-le", errors="replace")
            typ = e[0x42]
            start, size = struct.unpack_from("<II", e, 0x74)
            self.entries.append((name, typ, start, size))
        root = self.entries[0]
        self.mini = self._chain(root[2]) if root[2] < 0xFFFFFFFA else b""
        self.minifat = list(struct.unpack_from(f"<{len(self._chain(mf_start)) // 4}I", self._chain(mf_start))) \
            if n_mf else []

    def _sec(self, i: int) -> bytes:
        off = (i + 1) * self.ss
        return self.d[off:off + self.ss]

    def _chain(self, start: int) -> bytes:
        out, s, seen = [], start, set()
        while s < 0xFFFFFFFA and s not in seen and s < len(self.fat) + 1:
            seen.add(s)
            out.append(self._sec(s))
            s = self.fat[s] if s < len(self.fat) else 0xFFFFFFFE
        return b"".join(out)

    def stream(self, name: str) -> bytes | None:
        for n, typ, start, size in self.entries:
            if n != name or typ != 2:
                continue
            if size < self.cutoff:
                out, s, seen = [], start, set()
                while s < 0xFFFFFFFA and s < len(self.minifat) and s not in seen:
                    seen.add(s)
                    out.append(self.mini[s * self.mss:(s + 1) * self.mss])
                    s = self.minifat[s]
                return b"".join(out)[:size]
            return self._chain(start)[:size]
        return None

    def names(self) -> list[str]:
        return [n for n, typ, _, _ in self.entries if typ == 2]


_HWP_EXT_CTRL = {1, 2, 3, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23}   # 확장 컨트롤(8칸)
_HWP_INLINE_CTRL = {4, 5, 6, 7, 8, 9, 19, 20}                           # 인라인 컨트롤(8칸)


def _hwp_para(buf: bytes) -> str:
    out, i, n = [], 0, len(buf) // 2
    while i < n:
        c = struct.unpack_from("<H", buf, i * 2)[0]
        if c in _HWP_EXT_CTRL or c in _HWP_INLINE_CTRL:
            if c == 9:
                out.append("\t")
            i += 8
            continue
        if c < 32:
            if c in (10, 13):
                out.append("\n")
            i += 1
            continue
        out.append(chr(c))
        i += 1
    return "".join(out)


def _hwp_text(p: Path) -> str:
    cfb = _Cfb(p.read_bytes())
    head = cfb.stream("FileHeader") or b""
    flags = struct.unpack_from("<I", head, 36)[0] if len(head) >= 40 else 0
    if flags & 2:
        raise Invalid("암호가 걸린 HWP 파일입니다")
    sections = sorted((n for n in cfb.names() if re.fullmatch(r"Section\d+", n)), key=lambda n: int(n[7:]))
    parts = []
    for name in sections:
        data = cfb.stream(name) or b""
        if flags & 1:
            data = zlib.decompress(data, -15)
        i, out = 0, []
        while i + 4 <= len(data):
            h = struct.unpack_from("<I", data, i)[0]
            tag, size = h & 0x3FF, h >> 20
            i += 4
            if size == 0xFFF:
                size = struct.unpack_from("<I", data, i)[0]
                i += 4
            if tag == 67:   # HWPTAG_PARA_TEXT
                out.append(_hwp_para(data[i:i + size]))
            i += size
        parts.append("".join(out))
    return re.sub(r"\n{3,}", "\n\n", "\n\n".join(parts)).strip()


# ---------- 폴더 보기 ----------

def list_folder(data_dir: Path, path: str | None = None, pattern: str | None = None) -> dict:
    """폴더 안 파일·폴더(이름순, 최대 300개). path를 비우면 업로드 폴더. pattern은 이름 일부(대소문자 무시)."""
    p = _resolve(data_dir, path) if (path or "").strip() else uploads_dir(data_dir)
    if not p.exists():
        raise NotFound(f"폴더가 없습니다: {p}")
    if not p.is_dir():
        raise Invalid("파일입니다. 읽으려면 read_file을 쓰세요")
    want = (pattern or "").strip().lower()
    items = []
    try:
        entries = sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
    except PermissionError:
        raise Invalid(f"이 폴더를 볼 권한이 없습니다: {p}")
    for e in entries:
        if e.name.startswith(".") or (want and want not in e.name.lower()):
            continue
        try:
            st = e.stat()
        except OSError:
            continue
        items.append({"name": e.name, "path": str(e), "is_dir": e.is_dir(),
                      "size": None if e.is_dir() else st.st_size,
                      "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="minutes")})
        if len(items) >= LIST_LIMIT:
            break
    return {"path": str(p), "items": items, "truncated": len(items) >= LIST_LIMIT}


# ---------- 업로드(끌어다 놓기) ----------

def uploads_dir(data_dir: Path) -> Path:
    d = Path(data_dir) / "uploads"
    d.mkdir(exist_ok=True)
    return d


def _safe_name(name: str) -> str:
    base = Path((name or "").replace("\\", "/")).name
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip(" .")
    return base[:120] or "file"


def save_upload(data_dir: Path, filename: str | None, content: bytes) -> dict:
    """끌어다 놓은 파일 하나를 `uploads/<YYYYMMDD>/<8자>_<이름>`에 저장한다."""
    if not content:
        raise Invalid("빈 파일입니다")
    if len(content) > MAX_UPLOAD_BYTES:
        raise Invalid("파일은 50MB까지 올릴 수 있습니다")
    name = _safe_name(filename or "")
    day = uploads_dir(data_dir) / date.today().strftime("%Y%m%d")
    day.mkdir(exist_ok=True)
    dest = day / f"{uuid.uuid4().hex[:8]}_{name}"
    dest.write_bytes(content)
    return {"name": name, "path": str(dest), "size": len(content)}


def attachment_lines(data_dir: Path, paths: list[str] | None) -> str:
    """메시지에 붙일 첨부 줄. 업로드 폴더 안의 있는 파일만 받는다."""
    if not paths:
        return ""
    root = uploads_dir(data_dir).resolve()
    lines = []
    for raw in paths:
        p = Path(raw).resolve()
        if root not in p.parents or not p.is_file():
            raise Invalid("첨부 파일을 찾을 수 없습니다. 다시 올려 주세요")
        shown = p.name.split("_", 1)[1] if "_" in p.name else p.name
        lines.append(f"- {shown}: {p}")
    return "[첨부 파일]\n" + "\n".join(lines)
