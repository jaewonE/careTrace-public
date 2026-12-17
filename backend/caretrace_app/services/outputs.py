"""생성 준비(`Prepared`)와 저장된 출력 → 요소 글. 생성 단계와 정책 시험(`policy.py`)이 같이 쓴다.

`prepare_*`(daily·weekly·observation)는 프롬프트를 조립만 하고 모델을 부르지 않는다. 생성 단계는 그 결과로 모델을 부르고 쓴다.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial

from ..engine import journal
from ..engine import observation as obs_engine
from . import formats


@dataclass
class Prepared:
    """prompt: 모델에 줄 글. schema: 구조화 출력 스키마(알림장은 None). to_text(output): 출력 → 요소 글.
    input: generation.input에 남길 값. blocks: generation.blocks에 남길 판 번호. ctx: 단계가 쓰는 자료(텀·문서 등)."""
    prompt: str
    schema: dict | None
    to_text: Callable
    input: dict = field(default_factory=dict)
    blocks: dict = field(default_factory=dict)
    ctx: dict = field(default_factory=dict)


def load_output(task: str, raw):
    """저장된 generation.output → 출력. 알림장은 글, 나머지는 JSON(`{"out": …}`로 싼 것도, 가져온 것처럼 바로 출력인 것도)."""
    if task == "notice":
        return raw if isinstance(raw, str) else str(raw or "")
    obj = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    if isinstance(obj, dict) and isinstance(obj.get("out"), dict) and "paragraphs" not in obj:
        return obj["out"]
    return obj


def week_text(items: list[tuple[str, str]]) -> str:
    """주간 요소들을 `### 키\\n글`로 이은 것."""
    return "\n\n".join(f"### {k}\n{t}" for k, t in items)


def output_text(task: str, output, *, extra_tags=(), expectation: str = "", toys=()) -> str:
    """출력(또는 저장된 generation.output) → 그 단계가 요소로 쓰는 글.
    notice = 알림장 전문, journal_day = `일지` 글(core day_text), journal_week = 요소들, observation = core observation.text."""
    out = load_output(task, output)
    if task == "notice":
        return out.strip()
    if task == "journal_day":
        return journal.day_text(journal.clean_tags(out, extra_tags)[0])
    if task == "journal_week":
        return week_text(formats.week_elements(journal.assemble_weekly(out, expectation, toys)))
    if task == "observation":
        return obs_engine.text(out)
    raise ValueError(f"알 수 없는 작업: {task}")


def to_text_for(task: str, **ctx) -> Callable:
    return partial(output_text, task, **ctx)
