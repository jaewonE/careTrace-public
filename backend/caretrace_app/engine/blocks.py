"""프롬프트 블록: core 프롬프트 = 기본 틀(prompts/<문서>.md) + 어린이집 정책 블록 + 교사 문체 블록.

자리 표시(틀 안에 한 줄로)
- {{POLICY}}, {{STYLE}}: 틀에 제목이 있고 블록은 그 절의 본문(기본 블록이 비어 있지 않은 문서).
- {{POLICY_SECTION}}, {{STYLE_SECTION}}: 기본은 비어 있어 줄째 사라진다. 블록을 채우면 "위 규칙과 다르면 이것을 따름" 제목과 함께 절로 들어간다.
기본 블록은 prompts/blocks/<문서>.<policy|style>.md (없으면 빈 블록).

블록은 저장소(prompt_block)에서 고칠 수 있다: 정책은 어린이집 범위, 문체는 교사 범위. 교사가 고친 블록은 평가 없이 바로 쓰고
, 대신 check_block()이 길이와 기본 규칙을 뒤집는 말을 막는다.
"""
import re
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent / "prompts"

DOCS = ("notice", "journal_daily", "journal_weekly", "observation", "card")
KINDS = ("policy", "style")
LIMIT = 2500          # 블록 길이(자). 기본 블록(알림장 말투·구성)이 들어갈 만큼
LEVEL = {"notice": "#"}   # 절 제목 수준(그 밖은 ##)
HEADINGS = {
    "policy": "어린이집 방침 (원에서 정한 것. 위 규칙과 다르면 이 방침을 따릅니다)",
    "style": "교사 문체 (이 교사가 정한 것. 위의 문체·말투·길이 규칙과 다르면 이것을 따릅니다)",
}
# 블록이 기본 규칙(사실만 쓰기, 출력 형식, 이름표·코드)을 뒤집지 못하게 막는 말
FORBIDDEN = re.compile(r"지어내(도|어도)|없는 (내용|사실|말)(도|을|를)? ?(써|쓰|넣|덧붙)|JSON|출력 형식|형식을 바꾸|이름표|evidence|"
                       r"compared|`code`|\{\{|\}\}")


def default(doc: str, kind: str) -> str:
    f = PROMPTS / "blocks" / f"{doc}.{kind}.md"
    return f.read_text(encoding="utf-8").rstrip("\n") if f.exists() else ""


def fill(template: str, doc: str, policy: str | None = None, style: str | None = None) -> str:
    """틀의 블록 자리를 채운다. policy/style이 None이면 기본 블록. 자리가 없는 틀은 그대로."""
    h = LEVEL.get(doc, "##")
    for kind, body in (("policy", policy), ("style", style)):
        body = default(doc, kind) if body is None else body.rstrip("\n")
        key = kind.upper()
        template = template.replace("{{" + key + "}}", body)
        line = "{{" + key + "_SECTION}}\n"
        template = template.replace(line, f"{h} {HEADINGS[kind]}\n{body.strip()}\n\n" if body.strip() else "")
    return template


def template(doc: str, policy: str | None = None, style: str | None = None) -> str:
    """core 프롬프트(기본 틀 + 블록)."""
    return fill((PROMPTS / f"{doc}.md").read_text(encoding="utf-8"), doc, policy, style)


def check_block(doc: str, kind: str, body: str) -> list[str]:
    """교사·원이 고친 블록을 쓰기 전에 보는 것(비면 통과)."""
    bad = []
    if doc not in DOCS or kind not in KINDS:
        bad.append(f"알 수 없는 블록: {doc}.{kind}")
    if len(body) > LIMIT:
        bad.append(f"길이 {len(body)}자 (최대 {LIMIT}자)")
    m = FORBIDDEN.search(body)
    if m:
        bad.append(f"기본 규칙을 바꾸는 말은 블록에 쓸 수 없음: '{m.group(0)}'")
    return bad
