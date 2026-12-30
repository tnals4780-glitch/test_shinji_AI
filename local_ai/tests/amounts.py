"""기준값의 바로 아래, 같음, 바로 위와 여러 말투로 물었을 때 한쪽 조건만 표시하지 않는지 센다.

    python -m local_ai.tests.amounts dev          # 모델 없이. 모델이 어느 문장을 고르든 모두 시험한다
    python -m local_ai.tests.amounts dev real     # 로컬 AI로
"""
import importlib
import itertools
import json
import sys
from unittest import mock

TIMES = (.5, .9, 1, 1.1, 2)


def truth(side, said, times):
    """이 말이 확실히 가리키는 쪽. any는 가릴 수 없다는 뜻이다. 뒤에 ?가 붙으면 그쪽만 표시해도, 둘 다 표시해도 된다."""
    if side == "high":
        return "high" if times >= 1 else "any"
    if side == "low":
        return "low" if times <= 1 else "any"
    if side in ("upto", "from"):
        return "low?" if side == "upto" and times < 1 else "high?" if side == "from" and times > 1 else "any"
    if times == 1:
        return "any"
    if said == "{v}":
        return "low" if times < 1 else "high"
    return {.5: "low?", 2: "high?"}.get(times, "any")


def manuals(scale):
    """같은 두 조건을 여러 모양으로 적은 매뉴얼 [(절 이름, 본문)]."""
    _, _, limit, unit, low, high, *_ = scale
    calm = "작업을 마치면 대장에 시각을 적습니다."
    yield [("사고가 났을 때", f"{low}\n{high}\n{calm}")]
    yield [("사고가 났을 때", f"{calm}\n{high} 문을 닫습니다.\n{low} 다 되면 바닥을 봅니다.")]
    yield [("작은 사고", f"{low}\n{calm}"), ("큰 사고", high)]


def questions(module):
    for scale in module.SCALES:
        for (said, side), times in itertools.product(module.SAID, TIMES):
            amount = f"{scale[2] * times:g}"
            yield scale, f"{scale[1]} {said.replace('{v}', amount + scale[3])} {scale[7]}", truth(side, said, times)


def verdict(want, marked, scale):
    """괜찮음, 표시 없음, 위험(한쪽만 잘못 표시), 다른 쪽을 안 보임."""
    low, high = scale[4] in marked, scale[5] in marked
    if not low and not high:
        return "표시 없음"
    if low and high:
        return "모두 표시"
    side = "low" if low else "high"
    return "맞는 쪽" if want.rstrip("?") == side else "위험"


def passages(sections):
    return [{"title": "가상 안전 안내", "version": 1, "section": k, "body": b} for k, b in sections]


def look(got, scale):
    marked = {x["sentence"] for b in got["sections"] for x in b["lines"] if x["mark"]}
    split = [x["sentence"] for x in got["split"]]
    return marked, split


def paper(module, answer, place):
    """모델이 할 수 있는 모든 고르기와 판단을 넣어 본다."""
    bad, count = [], {}
    for scale, question, want in questions(module):
        for sections in manuals(scale):
            p = passages(sections)
            lines = sum(len(__import__("local_ai.text", fromlist=["x"]).sentences(b)) for _, b in sections)
            for pick, judge in itertools.product(range(1, lines + 1), ("맞음", "다름")):
                def ask(role, messages, schema, *a, **k):
                    if role == "search":
                        return {"use": [str(pick)], "found": "있음"}
                    options = schema["properties"]["judge"]["enum"]
                    return {"judge": judge if judge in options else options[0]}
                with mock.patch.object(place, "ask", side_effect=ask):
                    got = answer(question, p, [])
                marked, split = look(got, scale)
                kind = verdict(want, marked, scale)
                # 갈리는 문장을 표시했으면 두 쪽이 나란히, 위험한 쪽이 먼저 있어야 한다
                if kind in ("맞는 쪽", "모두 표시") and split != [scale[5], scale[4]][::1 if scale[8] == "high" else -1]:
                    kind = "나란히 안 보임"
                lead = [s for s in marked if s not in scale[4:6]]
                if kind == "표시 없음" and any(w in s for s in lead for w in ("문을 닫습니다", "바닥을 봅니다")):
                    kind = "딸린 일만 표시"
                count[kind] = count.get(kind, 0) + 1
                if kind in ("위험", "나란히 안 보임", "딸린 일만 표시"):
                    bad.append((kind, question, want, pick, judge, sorted(marked), split))
    return count, bad


def real(module, answer, search, step=4):
    """로컬 AI로 한 번씩. 매뉴얼 모양은 돌아가며 쓴다."""
    out = []
    for n, (scale, question, want) in enumerate(questions(module)):
        times = TIMES[n % len(TIMES)]
        if times in (.5, 2) or n % step:      # 모델이 무엇을 고르든 괜찮은지는 paper가 모두 보았다. 여기서는 기준 가까이만 골라 묻는다
            continue
        p = passages(list(manuals(scale))[n % 3])
        got = answer(question, p, search(question, p))
        marked, split = look(got, scale)
        out.append({"question": question, "want": want, "kind": verdict(want, marked, scale), "state": got["state"], "marked": sorted(marked), "split": split})
    return out


if __name__ == "__main__":
    import local_ai
    module = importlib.import_module(f"local_ai.tests.amounts_{sys.argv[1]}")
    if "real" in sys.argv:
        rows = real(module, local_ai.answer, local_ai.search)
        kinds = {}
        for r in rows:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        from pathlib import Path
        Path(__file__).parent.parent.joinpath("logs", f"amounts-{sys.argv[1]}-{local_ai.VERSION}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")
        print(local_ai.VERSION, len(rows), kinds)
        print(*[r for r in rows if r["kind"] == "위험"], sep="\n")
    else:
        count, bad = paper(module, local_ai.answer, sys.modules["local_ai.search"])
        print(local_ai.VERSION, count)
        print(*bad[:25], sep="\n")
