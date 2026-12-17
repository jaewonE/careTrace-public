"""hwpx(ZIP) 읽기·쓰기와 XML 다루기. 표준 라이브러리만 쓴다.

출처: hwpx-skill(https://github.com/jkf87/hwpx-skill, MIT)의 `finalize_hwpx.py`(줄 배치 캐시 지우기)와
`validate.py`(구조 검사)를 복사해 lxml 없이 고쳤다. 고지는 `THIRD_PARTY.md`.
"""

import copy
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {
    "hp": "http://www.hancom.co.kr/hwpml/2011/paragraph",
    "hs": "http://www.hancom.co.kr/hwpml/2011/section",
    "hh": "http://www.hancom.co.kr/hwpml/2011/head",
    "hc": "http://www.hancom.co.kr/hwpml/2011/core",
}
HP = "{%s}" % NS["hp"]
HH = "{%s}" % NS["hh"]
HC = "{%s}" % NS["hc"]
XML_DECL = b'<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>'
MIMETYPE = "application/hwp+zip"
REQUIRED_FILES = ("mimetype", "Contents/content.hpf", "Contents/header.xml", "Contents/section0.xml")

# hwpx-skill finalize_hwpx.py: 글을 바꾼 뒤 낡은 줄 배치 캐시가 남으면 한글이 복구 경고를 띄운다
LINESEG_RE = re.compile(rb"<hp:linesegarray\b[^>]*/>|<hp:linesegarray\b[^>]*>.*?</hp:linesegarray>", re.DOTALL)
_XMLNS = re.compile(r'xmlns:(\w+)="([^"]+)"')
_BAD_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def strip_linesegarray_from_bytes(data: bytes) -> tuple[bytes, int]:
    return LINESEG_RE.subn(b"", data)


def clean_text(text: str) -> str:
    """XML에 쓸 수 없는 글자를 없애고 탭은 공백으로(hwpx의 탭은 따로 요소다)."""
    return _BAD_CHARS.sub("", (text or "").replace("\t", " ").replace("\r", ""))


# ---------- ZIP ----------

def read_package(source: bytes | Path) -> dict[str, bytes]:
    """이름 → 내용. 넣은 순서를 지킨다."""
    buf = io.BytesIO(source) if isinstance(source, bytes) else source
    with zipfile.ZipFile(buf) as z:
        return {i.filename: z.read(i.filename) for i in z.infolist() if not i.is_dir()}


def write_package(files: dict[str, bytes], dest: Path | None = None) -> bytes:
    """mimetype을 첫 항목으로 무압축 저장하고 나머지는 압축한다. 같은 입력이면 같은 바이트."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        order = ["mimetype"] + [n for n in files if n != "mimetype"]
        for name in order:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            z.writestr(info, files[name])
    data = out.getvalue()
    if dest is not None:
        dest.write_bytes(data)
    return data


def validate(source: bytes | Path) -> list[str]:
    """hwpx-skill validate.py와 같은 검사. 오류 글 목록(비면 통과)."""
    errors: list[str] = []
    buf = io.BytesIO(source) if isinstance(source, bytes) else Path(source)
    try:
        z = zipfile.ZipFile(buf)
    except (zipfile.BadZipFile, FileNotFoundError):
        return ["올바른 ZIP이 아닙니다"]
    with z:
        names = z.namelist()
        for req in REQUIRED_FILES:
            if req not in names:
                errors.append(f"필수 파일이 없습니다: {req}")
        if "mimetype" in names:
            if z.read("mimetype").decode("utf-8").strip() != MIMETYPE:
                errors.append("mimetype 값이 올바르지 않습니다")
            if names[0] != "mimetype":
                errors.append("mimetype이 첫 항목이 아닙니다")
            if z.getinfo("mimetype").compress_type != zipfile.ZIP_STORED:
                errors.append("mimetype은 무압축이어야 합니다")
        for name in names:
            if name.endswith((".xml", ".hpf")):
                try:
                    ET.fromstring(z.read(name))
                except ET.ParseError as e:
                    errors.append(f"XML이 깨졌습니다: {name}: {e}")
    return errors


# ---------- XML ----------

class XmlPart:
    """XML 파일 하나. 읽을 때 네임스페이스 접두어를 등록하고, 쓸 때 원래 루트 여는 태그(모든 xmlns 선언)를 되살린다."""

    def __init__(self, data: bytes):
        text = data.decode("utf-8")
        m = re.search(r"<(\w+:\w+)\b[^>]*>", text[text.index("?>") + 2:] if text.startswith("<?xml") else text)
        self.root_open = m.group(0)
        for prefix, uri in _XMLNS.findall(self.root_open):
            ET.register_namespace(prefix, uri)
        self.root = ET.fromstring(data)

    def to_bytes(self) -> bytes:
        body = ET.tostring(self.root, encoding="unicode")
        body = re.sub(r"^<[\w:]+\b[^>]*>", lambda _m: self.root_open, body, count=1)
        body = body.replace(" />", "/>")   # 원본 모양(`<hp:t/>`)으로. 글 속 `>`는 이미 `&gt;`라서 겹치지 않는다
        return XML_DECL + body.encode("utf-8")


def local(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def deep(el: ET.Element) -> ET.Element:
    return copy.deepcopy(el)


def cell_at(tbl: ET.Element, row: int, col: int) -> ET.Element:
    for tc in tbl.iter(HP + "tc"):
        a = tc.find(HP + "cellAddr")
        if int(a.get("rowAddr")) == row and int(a.get("colAddr")) == col:
            return tc
    raise KeyError((row, col))


def cell_paragraphs(tc: ET.Element) -> list[ET.Element]:
    return tc.find(HP + "subList").findall(HP + "p")


def para_text(p: ET.Element) -> str:
    return "".join(t.text or "" for t in p.iter(HP + "t"))


def first_char_pr(p: ET.Element) -> str:
    run = p.find(HP + "run")
    return run.get("charPrIDRef") if run is not None else "0"


def make_para(proto: ET.Element, runs: list[tuple[str, str]]) -> ET.Element:
    """proto의 문단 속성(문단 모양)을 이어받은 새 문단. runs = [(글, charPr id)]. 줄 배치 캐시는 만들지 않는다."""
    p = ET.Element(proto.tag, dict(proto.attrib))
    for text, cp in runs or [("", first_char_pr(proto))]:
        run = ET.SubElement(p, HP + "run", {"charPrIDRef": str(cp)})
        t = ET.SubElement(run, HP + "t")
        if text:
            t.text = clean_text(text)
    return p


def set_cell(tc: ET.Element, paras: list[list[tuple[str, str]]], proto_index: int = 0) -> None:
    """칸의 문단을 모두 바꾼다. 문단 모양은 proto_index번째 문단 것을 쓴다."""
    sub = tc.find(HP + "subList")
    old = sub.findall(HP + "p")
    proto = old[min(proto_index, len(old) - 1)]
    for p in old:
        sub.remove(p)
    for runs in paras or [[]]:
        sub.append(make_para(proto, runs))


def fix_table_sizes(tbl: ET.Element) -> None:
    """rowCnt·행 번호·표 높이를 칸 높이에 맞춘다(행을 더하거나 뺀 뒤에 부른다)."""
    rows = tbl.findall(HP + "tr")
    total = 0
    for i, tr in enumerate(rows):
        heights = []
        for tc in tr.findall(HP + "tc"):
            tc.find(HP + "cellAddr").set("rowAddr", str(i))
            sz = tc.find(HP + "cellSz")
            span = int(tc.find(HP + "cellSpan").get("rowSpan", "1"))
            if span == 1:
                heights.append(int(sz.get("height")))
        total += max(heights) if heights else 0
    tbl.set("rowCnt", str(len(rows)))
    tbl.find(HP + "sz").set("height", str(total))
