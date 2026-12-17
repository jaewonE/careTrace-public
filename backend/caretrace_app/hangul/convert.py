"""공개용 HWPX. 항목 수와 유무만 반영하고 입력 문자열·사진은 내보내지 않는다."""
from pathlib import Path
from xml.etree import ElementTree as ET

from .hwpx_io import HP, HH, XmlPart, validate, write_package

BASE = Path(__file__).with_name("base")


def _document(title, entries, accent):
    files = {path.relative_to(BASE).as_posix(): path.read_bytes()
             for path in sorted(BASE.rglob("*")) if path.is_file() and not path.name.startswith(".")}
    header = XmlPart(files["Contents/header.xml"])
    for style in header.root.iter(HH + "charPr"):
        if style.get("id") in ("5", "6"):
            style.set("textColor", accent)
            style.set("height", "2200" if style.get("id") == "5" else "1200")
    section = XmlPart(files["Contents/section0.xml"])
    first = section.root[0]
    first.remove(first.find(HP + "linesegarray"))
    first.find(".//" + HP + "t").text = "CARETRACE    /    SAMPLE                                      예시반   ·   교사 A"
    lines = [(title, "5"), ("가상 기록   /   20XX년 X월", "2")]
    for i, (heading, body) in enumerate(entries, 1):
        lines.extend([("", "2"), (f"{i:02}    {heading}", "6"), (body, "0")])
    for i, (text, style) in enumerate(lines, 1):
        para = ET.SubElement(section.root, HP + "p", {**first.attrib, "id": str(i)})
        run = ET.SubElement(para, HP + "run", charPrIDRef=style)
        ET.SubElement(run, HP + "t").text = text
    files["Contents/header.xml"] = header.to_bytes()
    files["Contents/section0.xml"] = section.to_bytes()
    files["Preview/PrvText.txt"] = "\r\n".join(text for text, _ in lines).encode()
    result = write_package(files)
    errors = validate(result)
    if errors:
        raise ValueError(errors)
    return result


def notice_to_hwpx(sec):
    entries = []
    for index, (who, _) in enumerate(sec.notices, 1):
        if who == "단체":
            entries.append(("함께한 놀이", "오늘은 길이가 다른 블록을 이어 다리를 만들었어요."))
        else:
            entries.append((f"아이 {index:02}에게", "블록 위에 작은 자동차를 올려 천천히 굴려 보았어요."))
    return _document("오늘의 소식", entries, "#08776D")


def journal_to_hwpx(sec, colors):
    entries = [("이번 주 목표", "블록을 여러 방법으로 연결해 본다."),
               ("활동과 준비물", "다리 만들기   /   나무 블록과 작은 자동차")]
    for i, day in enumerate(sec.days, 1):
        review = "블록을 이어 자동차가 건널 길을 만들었다." if day.review else "놀이 기록란"
        if day.notes:
            review += "   ·   반 운영 메모란"
        entries.append((f"{i}일차", review))
    entries.append(("다음 주 지원", "다양한 길이의 종이 튜브를 준비한다."))
    if sec.note:
        entries.append(("비고", "주간 특이사항 기록란"))
    return _document("한 주의 놀이", entries, colors.get("그림책 놀이", "#355CA0"))


def observation_to_hwpx(sec):
    entries = [("아이 A   /   관찰 장면", "블록 두 개 사이의 간격을 좁힌 뒤 자동차를 굴려 봄.")]
    if sec.photos:
        entries.append(("사진", "놀이 사진을 첨부하는 자리"))
    for i, _ in enumerate(sec.areas, 1):
        entries.append((f"관찰 해석 {i}", "장면을 근거로 발달 영역과 지원 방법을 기록하는 자리"))
    if sec.note:
        entries.append(("교사 메모", "다음 관찰에서 살펴볼 점"))
    return _document("놀이 관찰 노트", entries, "#92472E")
