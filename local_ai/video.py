"""영상 담당: 해설은 매뉴얼 원문 그대로 읽고, 화면 자막은 끝말만 바꾼다. 너무 긴 문장만 모델이 줄인다."""
import json
from contextlib import nullcontext

from .engine import data, job
from .facts import cited, company, ids, left_out, masked, placed, roots, rules, task_name, weight, within
from .links import _NEXT, bare
from .flip import condition, parse, spoken, topic
from .quiz import choose
from .photos import Slots
from .text import fill, obj, overlap, pairs, text

SCENES = 6
_SHOTS = [(data(q), json.dumps({"caption": a}, ensure_ascii=False)) for q, a in (
    ("해설: 젖은 우산은 물기를 턴 뒤 우산꽂이에 넣습니다.", "우산 물기 먼저 털기"),
    ("해설: 냉장고 문을 열어 둔 채 자리를 비우지 않습니다.", "냉장고 문 열어 두지 않기"),
    ("해설: 컵이 깨지면 담당자에게 알립니다.", "컵이 깨지면 담당자에게"))]


def short(sentence):
    """매뉴얼 문장을 자막 길이로. 끝말만 바꾸고, 길면 앞의 조건이나 주제어를 뗀다. 못 줄이면 None."""
    sentence = bare(sentence)
    act = parse(sentence)
    if not act:
        plain = sentence.rstrip(".")
        return plain if len(plain) <= 40 else None
    whole = act.doing()
    parts = [whole]
    for lead in (condition(sentence), topic(sentence)):
        if lead and whole.startswith(lead + " "):
            parts.append(whole[len(lead) + 1:])
    return next((p for p in parts if 8 <= len(p) <= (58 if p is whole else 40)), None)


def with_company(chosen, together, found, most=10):
    """고른 규칙의 예외, 허락, 다른 조건을 바로 이어지는 장면으로 넣는다. 자리가 모자라면 뒤의 규칙을 덜 넣고, 예외를 떼지는 않는다."""
    key = lambda f: (f["id"], f["sentence"])  # 표의 한 줄에서 나뉜 칸들은 번호가 같다
    order, out = {key(f): n for n, f in enumerate(found)}, []
    first = {}  # 예외만 골랐으면 그 앞의 원칙도 함께 넣는다. 예외부터 보면 무엇의 예외인지 모른다
    for a, b in zip(found, found[1:]):
        if _NEXT.search(b["sentence"]) and a["source_section"] == b["source_section"]:
            first[key(b)] = first.get(key(a), a)
    for f in dict((key(x), x) for f in chosen for x in (first.get(key(f), f), f)).values():
        if any(key(f) == key(x) for x in out):
            continue
        group = sorted([f, *together.get((f["source_section"], f["sentence"]), ())], key=lambda x: order[key(x)])
        if len(out) + len(group) <= most:
            out += group
    return sorted(out, key=lambda x: order[key(x)]) or chosen


def make_video(title, facts, *, source=None, photos=(), progress=None, use_model=True, sections=None, around=None, always=()):
    say = progress or (lambda label: None)
    found = placed(rules(facts), sections, always, title, around)
    clear = [f for f in found if spoken(bare(f["sentence"]))]
    chosen, scenes, unsourced = choose(clear if len(clear) >= min(SCENES, len(found)) else found, max(SCENES, min(9, sum(weight(f) > 0 for f in found) // 2)))[0], [], []
    basis = {}
    given, together = {(f["source_section"], f["sentence"]) for f in found}, company(found, around, sections)
    more = {k: [f for f in v if (f["source_section"], f["sentence"]) not in given] for k, v in together.items()}      # 넘겨받지 않은 예외는 장면을 따로 만들지 않고 그 규칙의 해설에 잇는다
    chosen = with_company(chosen, {k: [f for f in v if f not in more[k]] for k, v in together.items()}, found)
    album = Slots(photos, facts)
    with job(say) if use_model else nullcontext():
        for n, rule in enumerate(chosen):
            ready = short(rule["sentence"]) if use_model else None
            when = rule.get("when", "")
            if when and use_model:  # 걸린 제목은 자막과 해설에 모두 적는다. 제목이 붙은 자막은 모델이 쓰지 않는다. 칸에 다 들어가지 않으면 제목만 적는다
                act = parse(bare(rule["sentence"]))
                ready = next((c for c in (within(when, ready or act and act.doing() or ""),) if (ready or act) and len(c) <= 78), when)
            say(f"자막 쓰는 중 ({n + 1}/{len(chosen)})")

            def check(d):
                negative = any(w in rule["sentence"] for w in ("않", "금지", "마십", "안 됩"))
                if len(pairs(d["caption"]) & pairs(rule["sentence"])) < 2 or overlap(d["caption"], rule["sentence"]) < 0.5:
                    raise ValueError("해설과 다른 자막")
                if "값" in d["caption"] and "값" not in rule["sentence"]:
                    raise ValueError("가린 수치가 새어 나온 자막")
                if negative != any(w in d["caption"] for w in ("않", "금지", "말기", "안 ")):
                    raise ValueError("뜻이 뒤집힌 자막")
            got = fill("video", _SHOTS, data(f"해설: {masked(rule['text'])}"), obj(caption=text(4, 24)), check) if use_model and not ready else None
            if got:
                unsourced.append(f"scenes/{n}/caption")
            also = more.get((rule["source_section"], rule["sentence"]), [])
            scenes.append({"caption": ready or got["caption"] if ready or got else task_name(rule["source_section"])[:24] if use_model else "", "narration": within(when, " ".join(bare(f["sentence"]) for f in (rule, *also))),
                           "source_section": rule["source_section"], "facts": [rule["id"], *ids(also)]})
            basis |= {f"scenes/{n}/caption": roots([rule] if scenes[-1]["caption"] else []), f"scenes/{n}/narration": roots([rule, *also])}
            album.add(f"scenes/{n}", f"장면 {n + 1}", rule)
    return {"video": {"title": f"{title} 한눈에 보기", "scenes": scenes}, "unsourced": unsourced, "by_model": list(unsourced), "why": {}, "basis": basis, "left_out": left_out(facts, cited(scenes), sections, scenes), "photo_slots": album.slots}
