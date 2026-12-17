"""내보내기 섹션 글(`## 한글 내보내기`)의 읽기·쓰기.

섹션 안에서는 `### `(칸)과 `#### `(날짜·영역 아래 칸)만 쓴다. 칸 글의 줄이 `#`으로 시작하면 앞에 `\\`를 붙여 저장한다.
"""

import re
from dataclasses import dataclass, field

KEY = "한글 내보내기"
_IMAGE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")


def is_export_key(key: str) -> bool:
    return key == KEY or key.startswith(KEY + ":")


def observation_key(short_name: str) -> str:
    return f"{KEY}: {short_name}"


# ---------- 블록 ----------

def _esc(line: str) -> str:
    return "\\" + line if line.startswith("#") else line


def _unesc(line: str) -> str:
    return line[1:] if line.startswith("\\#") else line


def _body(lines: list[str]) -> str:
    return "\n".join(lines).strip("\n")


def _blocks(text: str, marker: str) -> list[tuple[str, list[str]]]:
    out: list[tuple[str, list[str]]] = []
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        if line.startswith(marker):
            out.append((line[len(marker):].strip(), []))
        elif out:
            out[-1][1].append(line)
    return out


def _split(lines: list[str]) -> tuple[str, list[tuple[str, str]]]:
    """`### ` 아래 줄들 → (바로 아래 글, [(#### 머리글, 글)])"""
    pre: list[str] = []
    subs: list[tuple[str, list[str]]] = []
    for line in lines:
        if line.startswith("#### "):
            subs.append((line[5:].strip(), []))
        elif subs:
            subs[-1][1].append(_unesc(line))
        else:
            pre.append(_unesc(line))
    return _body(pre), [(h, _body(b)) for h, b in subs]


def _put(head: str, body: str, level: str = "### ") -> list[str]:
    lines = [level + head]
    if body and body.strip():
        lines += [_esc(x) for x in body.strip("\n").split("\n")]
    return lines


# ---------- 보육 일지 ----------

@dataclass
class JournalDay:
    label: str = ""
    review: str = ""
    notes: str = ""


@dataclass
class JournalSection:
    title: str = ""
    period: str = ""
    expectation: str = ""
    special: str = ""
    toys: str = ""
    days: list[JournalDay] = field(default_factory=list)
    next_plan: str = ""
    note: str = ""


_J_FIELDS = {"제목": "title", "기간": "period", "교사의 기대": "expectation", "놀이 및 특별활동": "special",
             "놀잇감": "toys", "다음 주 예상 놀이 및 지원계획": "next_plan", "비고": "note"}
_DAY = "날짜: "
REVIEW, NOTES = "놀이 평가 및 다음날 지원계획", "반 운영 특이사항"


def parse_journal(text: str) -> JournalSection:
    sec = JournalSection()
    for head, lines in _blocks(text, "### "):
        if head.startswith(_DAY):
            _pre, subs = _split(lines)
            sub = dict(subs)
            sec.days.append(JournalDay(head[len(_DAY):].strip(), sub.get(REVIEW, ""), sub.get(NOTES, "")))
        elif head in _J_FIELDS:
            setattr(sec, _J_FIELDS[head], _split(lines)[0])
    return sec


def format_journal(sec: JournalSection) -> str:
    out: list[str] = []
    for head, attr in (("제목", "title"), ("기간", "period"), ("교사의 기대", "expectation"),
                       ("놀이 및 특별활동", "special"), ("놀잇감", "toys")):
        out += _put(head, getattr(sec, attr))
    for d in sec.days:
        out += _put(_DAY + d.label, "")
        out += _put(REVIEW, d.review, "#### ") + _put(NOTES, d.notes, "#### ")
    out += _put("다음 주 예상 놀이 및 지원계획", sec.next_plan) + _put("비고", sec.note)
    return "\n".join(out)


# ---------- 관찰 일지 ----------

@dataclass
class ObservationSection:
    title: str = ""
    class_name: str = ""
    child_name: str = ""
    teacher: str = ""
    birth: str = ""
    sex: str = ""
    date: str = ""
    photos: list[str] = field(default_factory=list)
    observation: str = ""
    areas: list[tuple[str, str]] = field(default_factory=list)
    note: str = ""


_O_FIELDS = {"제목": "title", "반 명": "class_name", "영아 명": "child_name", "관찰 교사": "teacher",
             "생년월일": "birth", "성별": "sex", "날짜": "date", "관찰내용": "observation", "비고": "note"}


def parse_observation(text: str) -> ObservationSection:
    sec = ObservationSection()
    for head, lines in _blocks(text, "### "):
        if head == "사진":
            sec.photos = _IMAGE.findall("\n".join(lines))
        elif head == "해석 및 지도방안":
            sec.areas = _split(lines)[1]
        elif head in _O_FIELDS:
            setattr(sec, _O_FIELDS[head], _split(lines)[0])
    return sec


def format_observation(sec: ObservationSection) -> str:
    out: list[str] = []
    for head, attr in (("제목", "title"), ("반 명", "class_name"), ("영아 명", "child_name"), ("관찰 교사", "teacher"),
                       ("생년월일", "birth"), ("성별", "sex"), ("날짜", "date")):
        out += _put(head, getattr(sec, attr))
    out += ["### 사진"] + [f"![사진 {i}]({p})" for i, p in enumerate(sec.photos, 1)]
    out += _put("관찰내용", sec.observation)
    out += ["### 해석 및 지도방안"]
    for head, body in sec.areas:
        out += _put(head, body, "#### ")
    out += _put("비고", sec.note)
    return "\n".join(out)


def split_observation_text(text: str) -> tuple[str, list[tuple[str, str]], str]:
    """관찰 요소 글(`engine.observation.text` 모양) → (관찰내용 글, [(영역 머리글, 해석 글)], 비고 글).
    관찰내용 줄머리 `- `는 `-`로 쓴다. 표지 줄이 없는 글은 통째로 관찰내용으로 본다."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    marks = {"관찰내용": None, "해석 및 지도방안": None, "비고": None}
    for i, line in enumerate(lines):
        if line.strip() in marks and marks[line.strip()] is None:
            marks[line.strip()] = i
    if all(v is None for v in marks.values()):
        return _obs_lines(lines), [], ""
    order = sorted((i, k) for k, i in marks.items() if i is not None)
    parts = {k: lines[i + 1:(order[n + 1][0] if n + 1 < len(order) else len(lines))] for n, (i, k) in enumerate(order)}
    areas: list[tuple[str, str]] = []
    for para in "\n".join(parts.get("해석 및 지도방안", [])).strip("\n").split("\n\n"):
        rows = [r for r in para.strip("\n").split("\n")]
        if rows and rows[0].strip():
            areas.append((rows[0].strip(), "\n".join(rows[1:]).strip()))
    return _obs_lines(parts.get("관찰내용", [])), areas, "\n".join(parts.get("비고", [])).strip()


def _obs_lines(lines: list[str]) -> str:
    out = []
    for line in lines:
        line = line.rstrip()
        if line.startswith("- "):
            line = "-" + line[2:]
        out.append(line)
    return "\n".join(out).strip("\n")


# ---------- 알림장 ----------

@dataclass
class NoticeSection:
    title: str = ""
    class_name: str = ""
    teacher: str = ""
    date: str = ""
    notices: list[tuple[str, str]] = field(default_factory=list)   # [(부르는 이름, 글)]. 글의 빈 줄을 남긴다


_N_FIELDS = {"제목": "title", "반 명": "class_name", "담임 교사": "teacher", "날짜": "date"}
NOTICE_PREFIX = "알림장: "


def parse_notice(text: str) -> NoticeSection:
    """알림장 글은 `#### `도 글로 본다(`_split`을 쓰지 않는다). 빈 줄은 그대로 두고 앞뒤 빈 줄만 뗀다."""
    sec = NoticeSection()
    for head, lines in _blocks(text, "### "):
        body = _body([_unesc(x) for x in lines])
        if head.startswith(NOTICE_PREFIX):
            sec.notices.append((head[len(NOTICE_PREFIX):].strip(), body))
        elif head in _N_FIELDS:
            setattr(sec, _N_FIELDS[head], body)
    return sec


def format_notice(sec: NoticeSection) -> str:
    out: list[str] = []
    for head, attr in (("제목", "title"), ("반 명", "class_name"), ("담임 교사", "teacher"), ("날짜", "date")):
        out += _put(head, getattr(sec, attr))
    for name, body in sec.notices:
        out += _put(NOTICE_PREFIX + name, body)
    return "\n".join(out)
