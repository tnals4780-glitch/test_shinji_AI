"""모델이 쓴 글을 모델에게 다시 물어 거르는 검사."""
import json

from .engine import data
from .text import fill, obj, one_of


# 할 일은 자료 밖에 다시 적는다. 자료 안에만 있으면 자료에 섞인 지시와 구분되지 않는다.
_TASK = "\n매뉴얼에 맞는 보기의 번호를 고르세요."
_ASK = "\n이 행동이 규칙에 적힌 작업 방법을 지키는지 고르세요."


def _shots(task, *rows):
    return [(data(q) + task, json.dumps({"judge": a}, ensure_ascii=False)) for q, a in rows]


_ACTION = _shots(
    _ASK,
    ("규칙: 우산은 물기를 턴 뒤 우산꽂이에 넣습니다.\n행동: 젖은 우산을 그대로 우산꽂이에 넣겠습니다.", "어김"),
    ("규칙: 냉장고 문을 열어 둔 채 자리를 비우지 않습니다.\n행동: 냉장고 문을 닫고 자리를 비우겠습니다.", "지킴"),
    ("규칙: 화분은 창가에 둡니다.\n행동: 바닥을 먼저 쓸겠습니다.", "무관"),
    ("규칙: 컵이 깨지면 담당자에게 알립니다.\n행동: 깨진 컵을 제가 조용히 치우겠습니다.", "어김"),
    ("규칙: 문을 닫기 전에 안에 사람이 있는지 봅니다.\n행동: 안을 살펴본 뒤 문을 닫겠습니다.", "지킴"))
_PICK = _shots(
    _TASK,
    ("매뉴얼:\n젖은 우산은 물기를 턴 뒤 우산꽂이에 넣습니다.\n우산꽂이는 매주 금요일에 비웁니다.\n질문: 젖은 우산은 어떻게 해야 할까요?\n"
     "1) 젖은 우산은 아무 데나 둡니다.\n2) 젖은 우산은 물기를 턴 뒤 우산꽂이에 넣습니다.", "2"),
    ("매뉴얼:\n컵이 깨지면 담당자에게 알립니다.\n질문: 컵이 깨지면 어떻게 해야 할까요?\n1) 컵이 깨지면 담당자에게 알립니다.\n"
     "2) 컵이 깨지면 아무에게도 알리지 않습니다.", "1"))


def _judge(shots, request, options):
    reply = fill("judge", shots, request, obj(judge=one_of(options)))
    return reply and reply["judge"]


def verdict(rule, action):
    return _judge(_ACTION, data(f"규칙: {rule}\n행동: {action}") + _ASK, ["지킴", "어김", "무관"])


def solve(lines, prompt, choices):
    """질문과 보기만으로 매뉴얼에 맞는 보기를 하나로 고를 수 있는지. 고른 보기의 번호를 돌려준다."""
    listing = "\n".join(f"{n}) {c}" for n, c in enumerate(choices, 1))
    got = _judge(_PICK, data("매뉴얼:\n" + "\n".join(lines) + f"\n질문: {prompt}\n{listing}") + _TASK,
                 [str(n) for n in range(1, len(choices) + 1)])
    return int(got) - 1 if got else None
