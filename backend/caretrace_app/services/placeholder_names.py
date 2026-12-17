"""교사가 아이 이름 대신 쓰는 'OO'·'00'(아무개)를 아이 이름으로 펼친다.

알림장 단계가 결과를 저장하기 직전, 기록 뽑기가 장면을 저장하기 직전, 시작 때의 이관(migrate_placeholder_names)이
모두 여기를 지난다. `○○`(동그라미, 따옴표 속에서 친구를 부르는 말)는 바꾸지 않는다.
"""

import re

NOTICE_KEYS = ("알림장: OO", "알림장: 00")
SAID_NAMES = ("OO", "00")

# OO·00 자리: 앞뒤가 숫자·영문자가 아니고(2000, GOOD), 시각·소수 속(10:00, 3.00)이 아니며, 단위 글자(00시, 00원)가 아닐 때.
# 바로 뒤의 이름 조사(이·아·가·는·를·와·랑 …)는 함께 잡아 이름 받침에 맞춘다.
PLACEHOLDER = re.compile(
    r"(?<![0-9A-Za-z])(?<![0-9][:.,])(?:OO|00)(?![0-9A-Za-z])(?![:.,][0-9])(?![시분초원개명년월일번세살층호쪽])"
    r"(?P<j>이랑|랑|이|아|야|가|는|은|를|을|와|과)?")

# 조사 → (받침 있는 이름 뒤, 받침 없는 이름 뒤)
_JOSA = {"이": ("이", ""), "이랑": ("이랑", "랑"), "랑": ("이랑", "랑"), "아": ("아", "야"), "야": ("아", "야"),
         "가": ("이", "가"), "는": ("은", "는"), "은": ("은", "는"), "를": ("을", "를"),
         "을": ("을", "를"), "와": ("과", "와"), "과": ("과", "와")}


def has_placeholder(text: str) -> bool:
    return bool(PLACEHOLDER.search(text or ""))


def has_batchim(name: str) -> bool:
    last = ord(name.strip()[-1]) - 0xAC00 if name.strip() else -1
    return 0 <= last < 11172 and last % 28 != 0


def fill_name(text: str, short_name: str) -> str:
    """글 속 OO·00 자리를 성을 뺀 이름으로 바꾼다. 조사는 이름 받침에 맞춘다(달빛 → 달빛을, 나래 → 나래를)."""
    batchim = has_batchim(short_name)

    def put(m: re.Match) -> str:
        j = m.group("j")
        return short_name + (_JOSA[j][0 if batchim else 1] if j else "")

    return PLACEHOLDER.sub(put, text or "")


def present_children(conn, term_id: int, day: str) -> list[tuple[int, str]]:
    """그날 텀 명단(활성) 중 결석·가정보육이 아닌 아이 [(child_id, short_name)]. 명단 순서."""
    away = {r["child_id"] for r in conn.execute("SELECT child_id FROM absence WHERE date = ?", (day,))}
    return [(r["id"], r["short_name"]) for r in conn.execute(
        "SELECT c.id, c.short_name FROM term_child tc JOIN child c ON c.id = tc.child_id "
        "WHERE tc.term_id = ? AND tc.joined_on <= ? AND (tc.left_on IS NULL OR tc.left_on >= ?) ORDER BY tc.rowid",
        (term_id, day, day)) if r["id"] not in away]


def expand_notices(items: list[tuple[str, str]], children: list[tuple[int, str]]) -> list[tuple[str, str]]:
    """알림장 결과 [(요소 key, 글)]에서 `알림장: OO`/`00` 요소를 아이별 알림장으로 펼친다.

    children: 대상 후보 [(child_id, short_name)](결석·가정보육 뺀 명단). 같은 결과에 이미 자기 알림장이 있는 아이는 건너뛴다.
    OO/00 요소는 남기지 않는다. 공통(`알림장: 단체`)과 다른 요소는 그대로 둔다.
    """
    source = next((t for k, t in items if k in NOTICE_KEYS and t.strip()), None)
    rest = [(k, t) for k, t in items if k not in NOTICE_KEYS]
    if source is None:
        return rest
    have = {k for k, _ in rest}
    out = list(rest)
    for _cid, short in children:
        key = f"알림장: {short}"
        if key not in have:
            have.add(key)
            out.append((key, fill_name(source, short)))
    return out


def expand_observations(conn, term_id: int, day: str, observations: list[dict]) -> list[dict]:
    """기록 뽑기 장면 중 said_name이 OO/00인 unresolved 장면을 그날 대상 아이마다 child 장면으로 복사한다.
    대상이 없으면(모두 결석 등) 그대로 둔다."""
    kids = None
    out: list[dict] = []
    for o in observations:
        if o.get("subject") == "unresolved" and (o.get("said_name") or "").strip() in SAID_NAMES:
            if kids is None:
                kids = present_children(conn, term_id, day)
            if kids:
                out.extend({**o, "subject": "child", "child_id": cid, "said_name": None} for cid, _ in kids)
                continue
        out.append(o)
    return out


def space_uri(text: str, names: list[str]) -> str:
    """'우리나래'처럼 '우리' 뒤에 아이 이름(부르는 이름·전체 이름)이 붙어 있으면 '우리 나래'로 띄운다.
    메모를 모델에 넣기 전에 쓴다(저장된 메모는 그대로). 이름이 '우리'인 아이가 있으면 '우리우리'도 띄워지지만 그대로 둔다."""
    names = sorted({n.strip() for n in names if n and n.strip()}, key=len, reverse=True)
    if not names or not text:
        return text or ""
    return re.sub("우리(?=(?:" + "|".join(map(re.escape, names)) + "))", "우리 ", text)
