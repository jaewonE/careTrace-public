"""공개 데모. 가상 응답도 실제 문서와 같은 스키마 검사와 저장 단계를 거친다."""
import re

from ..engine.journal import codes
from .fake import FakeLLM

SCENE = "색 블록 두 개를 나란히 놓고 작은 다리를 만듦."


def chat_demo(prompt, args):
    yield {"type": "result", "result": "데모 대화입니다. 아이 관리에서 반과 가상 아이를 등록한 뒤 알림장에 놀이 메모를 적어 보세요."}


class DemoLLM:
    name = "demo"

    def available(self):
        return True

    def run(self, prompt, **kwargs):
        response = self.sample(prompt)
        result = FakeLLM([response]).run(prompt, **kwargs)
        result.cli = self.name
        return result

    @staticmethod
    def sample(prompt):
        task = prompt.splitlines()[0].removeprefix("# Demo / ")
        names = re.search(r"^- 아이 이름: (.+)$", prompt, re.M)
        kids = names[1].split(", ") if names else []
        if task == "notice":
            memo = prompt.partition("## INPUT\n")[2].strip()
            lines = ["### 단체", "오늘의 놀이 기록입니다.", " ".join(memo.splitlines())]
            for kid in kids:
                if kid in memo:
                    lines += ["### " + kid, "블록으로 다리를 만든 놀이를 소개합니다. (예시)"]
            return "\n".join(lines)
        if task == "context_extract":
            memo = prompt.partition("## MEMO\n")[2]
            actors = [kid for kid in kids if kid in memo] or ["반 전체"]
            return dict(plays=[dict(key="p1", name="다리 만들기", setting="실내",
                                    materials=["블록"], support="", cause="")],
                        observations=[dict(who=k, written=k, play="p1", kind="play", scene=SCENE)
                                      for k in actors])
        if task in ("journal_daily", "observation"):
            age = prompt.partition("## AGE\n")[2].splitlines()[0]
            by_area = {}
            for code in codes(age):
                by_area.setdefault(code.split("|")[0], code)
            if task == "journal_daily":
                return dict(paragraphs=[dict(tag="", curriculum=next(iter(by_area.values())),
                            text=SCENE + " 다음에는 길이가 다른 블록을 준비할 예정임.",
                            evidence=["T1"], change="none", compared=[])])
            scenes = prompt.partition("## OBSERVATION\n")[2].strip()
            examples = ["두 손으로 블록의 간격을 조절함.", "친구에게 다리의 모양을 설명함.", "친구와 번갈아 블록을 쌓음."]
            return dict(observation=[scenes or SCENE], note="", areas=[
                dict(code=code, text=SCENE + " " + detail +
                     " 같은 놀이를 이어 갈 수 있도록 다양한 크기의 블록을 가까이 두고, 스스로 재료를 선택하는 과정을 지켜볼 예정임.")
                for code, detail in zip(by_area.values(), examples)])
        if task == "journal_weekly":
            return dict(next_plan="길이가 다른 블록으로 길을 연결해 본다.", interests=[], followed=[],
                        expectation="여러 가지 다리를 만들어 본다.", special=[], toys=["블록"])
        if task == "card":
            return dict(areas=[], interests=[], home=[])
        if task == "block_revise":
            return dict(change=True, block="놀이를 한 문장으로 소개합니다.", explanation="공개용 예시입니다.")
        if task == "policy_review":
            return dict(samples=[], summary="예시 응답은 직접 비교해 주세요.", recommend="revise")
        if task == "voice":
            return "예시 받아쓰기 · 블록으로 다리를 만들었어요."
        return "데모 연결 확인"
