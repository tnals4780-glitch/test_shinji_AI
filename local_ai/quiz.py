"""퀴즈 담당: 정답과 해설은 매뉴얼 원문에서 자른 글이고, 오답은 원문을 뒤집어 어긋난 것이 분명한 글이다. 모델은 상황을 묻는 말만 쓴다.

문제마다 질문과 보기만으로 정답을 고를 수 있는지 다시 풀어 보고, 못 고르면 그 문제를 버리고 다른 규칙으로 만든다.
"""
import json
import random
import re
from contextlib import nullcontext

from .check import solve
from .engine import data, job
from .errors import GenerationUnavailable
from .facts import _PERSON, called, cited, company, ids, flat, job_name, heading, left_out, masked, numbered, placed, plain_job, roots, rules, told, weight, within
from .limits import conditions, forbidden, wrong_values
from .links import _NEXT, bare
from .flip import WHY, flips, condition, parse, ranked, spoken, topic, usable
from .photos import Slots
from .search import fits_question
from .text import fill, obj, overlap, text

MOST = 10  # 앱의 퀴즈가 받는 가장 많은 문제 수
_SHOTS = [(data(q), json.dumps({"prompt": a}, ensure_ascii=False)) for q, a in (
    ("작업: 사무실 생활\n규칙: 젖은 우산은 물기를 턴 뒤 우산꽂이에 넣습니다.", "비 오는 날 젖은 우산을 들고 사무실에 들어왔습니다. 우산을 어떻게 해야 할까요?"),
    ("작업: 사무실 생활\n규칙: 냉장고 문을 열어 둔 채 자리를 비우지 않습니다.", "냉장고를 정리하다가 전화를 받으러 나가야 합니다. 어떻게 해야 할까요?"),
    ("작업: 사무실 생활\n규칙: 컵이 깨지면 담당자에게 알립니다.", "설거지를 하다가 컵이 깨졌습니다. 어떻게 해야 할까요?"),
    ("작업: 사무실 생활\n규칙: 종이는 창고 열쇠를 받은 직원만 꺼냅니다.", "복사기 종이가 떨어져 창고에 가려고 합니다. 종이는 누가 꺼내야 할까요?"))]
_SCHEMA = obj(prompt=text(10, 90, ("까요?", "가요?")))


def spread(items, count):
    """절마다 돌아가며 고르게 뽑고 매뉴얼 순서로 돌려준다."""
    groups = {}
    for n, f in enumerate(items):
        groups.setdefault(f["source_section"], []).append(n)
    picked = []
    while len(picked) < min(count, len(items)):
        for g in groups.values():
            if g and len(picked) < count:
                picked.append(g.pop(0))
    return [items[n] for n in sorted(picked)]


def choose(found, count):
    """안전 규칙을 먼저, 절마다 고르게 고른다. 뒤에는 문제를 버렸을 때 대신 쓸 문장이 이어진다."""
    tiers = [[f for f in found if weight(f) == w] for w in (3, 2, 0)]
    urgent, other = spread(tiers[0], count), spread(tiers[1], count)
    first = spread([f for f in found if f in urgent or f in other], count) if len(urgent) + len(other) > count else [f for f in found if f in urgent or f in other]
    first += spread(tiers[2], count - len(first)) if len(first) < count else []
    rest = [f for t in tiers for f in t if f not in first]
    return sorted(first, key=found.index), rest


def other_numbers(sentence, others=()):
    """수치 문장의 오답 3개까지. 매뉴얼을 지키는 값은 넣지 않는다. 만들 수 없으면 None."""
    return [t for t, _ in wrong_values(sentence, others)] or None


# 무슨 일이 생겼다는 말. 규칙에 없는 일이면 정답이 그 상황의 답이 아니다("손이 더럽혀졌습니다"에 "고무장갑을 끼고 씻는다")
_STATE = re.compile(r"더럽|더러워|지저분|얼룩|묻었|묻어|젖었|다쳤|다친|베였|데었|아프|아픕|고장|망가|깨졌|깨진|쏟|흘렸|흘러|새고|샜|넘쳤|막혔|끼었|끼였|부러|떨어졌|떨어뜨|없어졌|잃어|연기|냄새|소리가|멈췄|안 됩니다|않습니다")


def situation(title, sentence, section, seed=0):
    """상황을 묻는 말. 답을 흘리거나 규칙과 상관없는 상황이면 None."""
    lead = len(condition(sentence))
    act = parse(sentence)

    def check(d):
        p = d["prompt"]
        if overlap(p, sentence[lead:]) > 0.6 or act and act.stem and len(act.stem) > 1 and act.stem in p.rsplit(".", 1)[0]:
            raise ValueError("문제에 정답이 들어 있음")
        if re.search(r"잘못|틀린|아닌|안 되는|어긋|하면 안|말아야|규칙|매뉴얼", p) or not re.search(r"[.?] ", p):
            raise ValueError("상황이 없거나 틀린 것을 고르는 문제")
        if (odd := _STATE.search(p)) and not _STATE.search(sentence) or lead and overlap(p, sentence[:lead]) < .5:
            raise ValueError("매뉴얼 문장에 없는 일이 생긴 상황")
    got = fill("quiz", _SHOTS, data(f"작업: {title}, {section}\n규칙: {masked(sentence)}") + "\n이 규칙대로 해야 하는 상황 한 문장과 묻는 말 한 문장을 쓰세요. 답은 적지 마세요.", _SCHEMA, check, seed)
    return got["prompt"] if got and fits_question(got["prompt"], title, sentence) else None


_OPEN = ("‘{t}’ 매뉴얼에 적힌 내용으로 맞는 것은 무엇일까요?", "‘{t}’ 일을 할 때 지켜야 할 내용은 무엇일까요?", "‘{t}’에 대해 바르게 설명한 것은 무엇일까요?")
_PLAIN = ("매뉴얼에 적힌 내용으로 맞는 것은 무엇일까요?", "매뉴얼을 바르게 설명한 것은 무엇일까요?", "매뉴얼대로 한 것은 무엇일까요?")
_NOT = ("‘{t}’ 일을 할 때 하면 안 되는 일은 무엇일까요?", "‘{t}’ 매뉴얼에서 하지 말라고 한 일은 무엇일까요?")
_NOT_PLAIN = ("매뉴얼에서 하지 말라고 한 일은 무엇일까요?", "다음 가운데 하면 안 되는 일은 무엇일까요?")
# 절 제목에 언제 하는 일인지 적혀 있을 때. {s}는 그 조건이다
_OPEN_IN = ("{s} 지켜야 할 내용은 무엇일까요?", "{s} 매뉴얼대로 한 것은 무엇일까요?", "{s} 할 일을 바르게 적은 것은 무엇일까요?")
_NOT_IN = ("{s} 하면 안 되는 일은 무엇일까요?", "{s} 매뉴얼에서 하지 말라고 한 일은 무엇일까요?")
# 절 제목을 그대로 적을 때. {s}는 「전원을 끄고 자물쇠를 건 다음」이다
_OPEN_AT = ("{s}의 일로 맞는 것은 무엇일까요?", "{s}의 일로 지켜야 할 내용은 무엇일까요?", "{s}의 일을 바르게 적은 것은 무엇일까요?")
_NOT_AT = ("{s}의 일로 하면 안 되는 것은 무엇일까요?", "{s}의 일 가운데 하지 말라고 한 것은 무엇일까요?")
_ABOUT = ("{n}에 대해 매뉴얼에 적힌 내용은 무엇일까요?", "{n}에 대한 설명으로 맞는 것은 무엇일까요?", "{n}에 대해 바르게 말한 것은 무엇일까요?")
_WRITTEN = ("매뉴얼에 적힌 내용은 무엇일까요?", "매뉴얼에 적힌 수치가 맞는 것은 무엇일까요?", "매뉴얼과 똑같이 적힌 것은 무엇일까요?")
_WHEN = ("{c} 어떻게 해야 할까요?", "{c} 매뉴얼에서는 어떻게 하라고 할까요?", "{c} 할 일로 맞는 것은 무엇일까요?")


def _noun(name):
    """"세탁기 한 대에는" -> "세탁기" """
    return re.sub(r" (?:한|두|세|네|\d+) ?[가-힣]{1,2}$", "", re.sub(r"(?:에서|에게|에)?[은는]$", "", name))


def nameless(lead):
    """조건에 무엇이 그런지 적혀 있지 않은지: "1리터 미만이면", "벗어나면", "그래도 안 되면"."""
    return bool(lead) and lead[-1] in "면도" and not re.search(r"[가-힣](?:이|가|은|는|을|를|에|에서|로|으로|와|과) ", re.sub(r"^\s*(?:\d[\d.,]*\s?[가-힣A-Za-z%]+(?:이|가|을|를)|이때도?|그래도|다시) ", "", lead + " "))


def ask_about(sentence, place, used, numeric=False, lead="", section=""):
    """질문을 정답과 같은 문장에서 만든다. 조건이 있으면 조건을, 없으면 무엇에 대한 규칙인지를 묻는다."""
    act, when, name = parse(sentence), condition(sentence), topic(sentence)
    rows = []
    if lead and section and nameless(lead):  # "1리터 미만이면"만으로는 무엇의 양인지 모른다
        lead = f"「{section}」 {lead}"
    if lead:  # 보기에서 조건을 뗐으므로 질문에 꼭 있어야 한다
        return min((f.format(c=lead) for f in _WHEN), key=lambda r: sum(_shape(r) == _shape(u) for u in used))
    if name and (_PERSON.search(name[:-1]) or name.endswith("에서는") and numeric and not re.match(r"(?:\d|한 |두 |세 )", name)):
        return f"{name} 어떻게 해야 할까요?"
    if when and act and not act.no and not act.who and not name:
        rows += [f.format(c=when) for f in _WHEN]
    if numeric:  # 수치가 다른 보기는 "매뉴얼에 적힌 것"을 물어야 하나만 맞다
        noun = _noun(name)
        head = "" if not name or re.match(r"(?:\d|한 |두 |세 )", noun) else f"{noun}에 대해 "
        rows = [head + f if head else (f"‘{place}’ {f}" if place else f"이 {f}") for f in _WRITTEN]
        return min(rows, key=lambda r: sum(_shape(r) == _shape(u) for u in used))
    if name and not re.match(r"(?:\d|한 |두 |세 )", name):
        noun = _noun(name)
        if act and not act.who and not re.search(r"[을를] |\d|만 $", act.head) and re.search(r"[^에서][은는]$", name):
            rows.append(f"{name} 어떻게 해야 할까요?")
        rows += [f.format(n=noun) for f in _ABOUT]
    rows += [f.format(t=place) for f in _OPEN] if place else list(_PLAIN)
    fresh = [r for r in rows if len(r) <= 90 and not any(_shape(r) == _shape(u) for u in used)]
    return (fresh or rows)[0]


def _ask_in(when, prompt, used):
    """질문에 절 제목의 조건을 넣는다. 조건 없이 물으면 아무 때나 하는 일로 배운다."""
    if not when:
        return prompt
    if prompt in _PLAIN or prompt[2:] in _WRITTEN:
        return min((f.format(s=when) for f in (_OPEN_AT if when.endswith("」") else _OPEN_IN)), key=used.count)
    return within(when, prompt)


def _named(prompt, title):
    """절 제목이 없는 문장의 질문. 무슨 일을 묻는지 알 수 있게 매뉴얼 이름을 앞에 적는다: "빈 병은 어떻게 해야 할까요?"만으로는 알 수 없다."""
    if not prompt or re.search(r"[‘「]", prompt):
        return prompt
    name = f"‘{called(title)}’"
    return f"{name} {prompt}" if prompt.startswith("매뉴얼") else f"{name} {prompt[2:]}" if prompt.startswith("이 매뉴얼") else f"{name}의 일: {prompt}"


def _shape(prompt):
    """질문의 끝 모양. 한 퀴즈 안에서 같은 모양이 되풀이되지 않게 한다."""
    return prompt.rsplit("’", 1)[-1] if "’" in prompt else " ".join(prompt.split(" ")[-3:])


def _room(others, room):
    """_also가 글에 넣는 문장의 수."""
    used = 0
    for n, s in enumerate(others):
        if used + len(s) + 3 > room:
            return n
        used += len(f" “{bare(s)}”")
    return len(others)


def _also(others, room):
    """규칙과 떼어 놓으면 위험한 예외, 허락, 다른 조건. 해설 칸(600자)에 들어가는 만큼 원문 그대로 붙인다."""
    fit = _room(others, room)
    out = "".join(f" “{bare(s)}”" for s in others[:fit])
    if fit < len(others):
        out += " 이 규칙에 딸린 내용이 매뉴얼에 더 있습니다."          # 말없이 빼지 않는다
    return f" 함께 적힌 내용도 지켜야 합니다.{out}" if out else ""


# 더 조심하는 일은 틀렸다고 하지 않는다. "1리터 미만"에서 자리를 피하고 신고하는 것을 오답으로 가르치면 위험하다
_CAREFUL = re.compile(r"119|신고|대피|피[하합한할해]|나[가간갑갈]|벗어나|물러|멈[추춥춘춰]|(?<![가-힣])[끄끕끈꺼]|중지|중단|알[리립린려]|부[르릅른]|불러|연락|보고|병원|보건실|진료|의사|씻|헹[구굽군궈]|식[히힙힌혀]|입[고는습]|착용|장갑|보안경|마스크|막[고는습]|기다[리립린려]"
                      r"|(?:대|치우|만지|다가가|열|들어가|건드리|쓰|하|타|움직이)지 ?(?:않|말|마)")


def crossed(rule, found, sections=None):
    """[(오답, 까닭)]. _crossed에서 근거를 뺀 것."""
    return [(w, why) for w, why, _ in _crossed(rule, found, sections)]


def _crossed(rule, found, sections=None):
    """[(오답, 까닭, 섞은 두 문장)]. 같은 절의 다른 규칙을 섞은 오답. 조건의 값이 겹치지 않거나 번호로 차례를 정한 단계일 때만 틀렸다고 할 수 있다."""
    sentence, out = bare(rule["sentence"]), []
    act, lead = parse(sentence), condition(sentence)
    if not act or act.no:
        return []
    body = (sections or {}).get(rule["source_section"], "")
    mine, at = conditions(sentence), numbered(rule["sentence"], body)
    for f in found:
        other = bare(f["sentence"])
        that = parse(other)
        if f is rule or f["source_section"] != rule["source_section"] or f.get("when") != rule.get("when") or not that or that.no or that.who or that.style != act.style or not spoken(other) or forbidden(sentence) or forbidden(other):
            continue
        cond = condition(other)
        if lead and cond:
            theirs, does = conditions(other), other[len(cond):].strip()
            if len(mine) != 1 or len(theirs) != 1 or mine[0].kind != theirs[0].kind:
                continue
            (a, x), (b, y) = sorted(((mine[0], sentence), (theirs[0], other)), key=lambda r: r[0].high)
            # 같은 것을 잰 값인지: 값 앞의 말이 같거나 한쪽이 비어 있어야 한다
            named = {re.sub(r"\s|[은는이가]$", "", t[:v.value.start].strip()) for v, t in ((a, x), (b, y))} - {""}
            apart = a.high < b.low or a.high == b.low and not (a.high_in and b.low_in)
            if apart and len(named) < 2 and not _CAREFUL.search(does) and overlap(does, sentence[len(lead):]) < .5:
                out.append((f"{lead} {does}", f"매뉴얼에는 ‘{cond}’에 딸린 일로 적혀 있습니다.", [rule, f]))
        elif not lead and not cond and at and not topic(sentence) and not topic(other) and "전에 " not in sentence + other:
            to = numbered(f["sentence"], body)
            step = to - at if to else 0  # 번호 없는 줄은 차례를 알 수 없다. "아래 차례를 지킨다."는 1번의 앞 단계가 아니다
            first, then, line = (act, other, sentence) if step == 1 else (that, sentence, other) if step == -1 else (None, "", "")
            if first and not re.search(r"[고면서] |뒤에? |\d", first.head) and len(line) + len(then) < 90:
                out.append((f"{first.head}{first.stem}기 전에 {then}", WHY["order"], [rule, f]))
    return out


def _story(sentence, rng, others, mixed=()):
    """(정답, [(오답, 까닭)]). 질문이 조건이나 무엇에 대한 일인지를 말하므로 보기에서는 그 부분을 뗀다."""
    rows = [*mixed, *((a.say(), WHY[k]) for k, a in ranked(sentence, rng, ("number", "excuse"), others))]
    if len(rows) < 2:
        rows += wrong_values(sentence, others)[:3 - len(rows)]
    right, wrongs, lead = _cut(sentence, rows)
    # "혼자 합니다"처럼 정답보다 훨씬 짧은 오답은 읽지 않아도 티가 난다
    long = [w for w in _cut(sentence, [r for r in rows if len(r[0]) - len(lead) >= max(9, (len(sentence) - len(lead)) * .45)])[1]]
    return right, long if len(long) > 1 else wrongs, lead


def _cut(sentence, rows):
    """질문에 적을 조건을 보기에서 뗀다. (정답, 오답들, 뗀 조건)"""
    lead = condition(sentence)
    cut = [(w[len(lead) + 1:], *more) for w, *more in rows if w.startswith(lead + " ")] if lead else []
    if len(cut) > 1 and len(sentence) - len(lead) > 5:
        return sentence[len(lead) + 1:], cut[:3], lead
    return sentence, rows[:3], ""


def _mixed(rule, found, together, rng, done, sections=None):
    """「매뉴얼을 바르게 설명한 것」을 고르는 문제. 오답은 같은 절의 다른 규칙을 뒤집은 문장이라 말투로는 가릴 수 없다."""
    whole, found = found, [f for f in found if f.get("when") == rule.get("when")]  # 다른 때에 하는 일을 섞으면 무엇이 틀렸는지 알 수 없다
    out, seen, near = [], {}, [f for f in found if f["source_section"] == rule["source_section"] and f is not rule and spoken(bare(f["sentence"]))]
    if len(near) < 2:
        near = [f for f in found if f is not rule and spoken(bare(f["sentence"]))]
    cross = len(near) < 2 and bool(rule.get("when"))
    if cross:  # 같은 제목 아래에 문장이 모자라면 보기마다 제 제목을 붙여 견준다
        found, near = whole, [f for f in whole if f is not rule and f.get("when") and spoken(bare(f["sentence"]))]
    near = [f for f in near if not _NEXT.search(f["sentence"])] if sum(not _NEXT.search(f["sentence"]) for f in near) >= 2 else near  # "다만 …"만 따로 보이면 무엇의 예외인지 모른다
    near.sort(key=lambda f: (f["id"] in done, -weight(f), rng.random()))
    for f in near:
        others = [x["sentence"] for x in together.get((f["source_section"], f["sentence"]), ())]
        sentence = bare(f["sentence"])
        rows = [(a.say(), WHY[k]) for k, a in ranked(sentence, rng, ("excuse", "number"), others)] or wrong_values(sentence, others)
        rows = [*(rng.sample(x, 1) if (x := _crossed(f, found, sections)) else []), *rows]
        rows.sort(key=lambda r: (len(r[0]) < 9, seen.get(r[1], 0)))  # 한 문제의 오답이 모두 같은 모양이 되지 않게, "혼자 합니다"처럼 짧은 것은 뒤로
        if rows and len(rows[0][0]) < 9 and len(near) > 4:
            continue
        if rows and len(rows[0][0]) <= 100:
            seen[rows[0][1]] = seen.get(rows[0][1], 0) + 1
            out.append((f, within(f["when"], rows[0][0]) if cross else rows[0][0], rows[0][1], rows[0][2] if len(rows[0]) > 2 else [f]))
        if len(out) == 3:
            break
    return out, cross


def _banned(rule, found, rng):
    """「하면 안 되는 일」을 고르는 문제. 정답은 금지한 일이고, 오답은 같은 절에서 하라고 한 일이다."""
    from dataclasses import replace
    act = parse(bare(rule["sentence"]))
    if rule["kind"] != "forbid" or not act or not act.no or condition(bare(rule["sentence"])) or re.search(r"\d", rule["sentence"]):
        return None
    does = [f for f in found if f["source_section"] == rule["source_section"] and f.get("when") == rule.get("when") and f["kind"] in ("step", "rule") and not _NEXT.search(f["sentence"]) and spoken(bare(f["sentence"]))]
    does = [f for f in does if (a := parse(s := bare(f["sentence"]))) and not a.no and not a.who and abs(len(s) - len(rule["sentence"])) < 25 and a.style == act.style]
    if len(does) < 2:
        return None
    done = [a.say() for k, a in flips(bare(rule["sentence"])) if k == "ban"]
    does = rng.sample(does, min(3, len(does)))
    # 보기로 쓴 바른 문장도 근거에 적는다. 적지 않으면 앱이 그 문장의 수를 매뉴얼에 없는 값으로 본다
    return done[0] if done else replace(act, no=False).say(), [(bare(f["sentence"]), WHY["step"]) for f in does], [(f, bare(f["sentence"]), WHY["step"]) for f in does]


def _rest(also, cross=False):
    lines = [f" “{within(f['when'], bare(f['sentence'])) if cross else bare(f['sentence'])}”" for f, *_ in also if len(f["sentence"]) <= 90]
    return " 다른 보기는 매뉴얼에 이렇게 적혀 있습니다." + "".join(lines) if lines else ""


def make_quiz(title, facts, *, source=None, photos=(), progress=None, use_model=True, sections=None, around=None, always=()):
    say, rng = progress or (lambda label: None), random.Random()
    found = placed(rules(facts), sections, always, title, around)
    together = company(found, around, sections)
    good = [f for f in found if usable(bare(f["sentence"])) or spoken(bare(f["sentence"])) and other_numbers(bare(f["sentence"]))]
    if use_model and not good and len(found) > 2:
        raise GenerationUnavailable("퀴즈로 바꿀 수 있는 문장이 매뉴얼에 부족합니다. 짧은 메모나 표가 많으면 직접 쓰는 편이 낫습니다.")
    pool = good if len(good) >= min(3, len(found)) else found
    count = min(MOST, len(pool), max(5, sum(weight(f) > 0 for f in found) * 2 // 3))
    chosen, spare = choose(pool, count)
    questions, unsourced, by_model, why, basis = [], [], [], {}, {}
    seed = rng.randrange(1 << 30)
    album = Slots(photos, facts)
    done = lambda kind: sum(q["kind"] == kind for q in questions)

    def build(rule, turn, last=False):
        """질문 하나. 질문과 정답이 맞지 않으면 None."""
        sentence, section = bare(rule["sentence"]), rule["source_section"]
        company_ = together.get((section, rule["sentence"]), ())
        others = [f["sentence"] for f in company_]
        when = rule.get("when", "")
        place, used = "" if when else job_name(section), [q["prompt"] for q in questions]
        numbers = wrong_values(sentence, others)[:3]
        right, wrongs, prompts, kind, by = sentence, [], [], "story", False
        ban = _banned(rule, found, rng) if done("ban") < 2 and use_model else None
        also, cross = [], False
        mixed = _crossed(rule, found, sections)
        mixed = rng.sample(mixed, min(2, len(mixed)))
        clear = [k for k, _ in flips(sentence, others) if k not in ("excuse", "number")] + [w for w, *_ in mixed]
        if ban and (done("ban") == 0 or len(clear) < 2):
            (right, wrongs, also), kind = ban, "ban"
            wrongs = [(*w, [f]) for w, (f, *_) in zip(wrongs, also)]
            forms = [f.format(s=when) for f in (_NOT_AT if when.endswith("」") else _NOT_IN)] if when else [f.format(t=place) for f in _NOT] if place else list(_NOT_PLAIN)
            prompts = [f for f in forms if f not in used] or forms
        elif len(numbers) > 1 and (done("number") < max(1, count // 3) or last):
            (right, wrongs, lead), kind = _cut(sentence, numbers), "number"
            prompts = [_ask_in(when, ask_about(sentence, place, used, True, lead, "" if when else heading(section)), used)]
        elif use_model and spoken(sentence) and (len(clear) < 2 or not parse(sentence)) and not last:
            if _NEXT.search(sentence):  # "다만 …"만 따로 물으면 무엇의 예외인지 모른다. 원칙을 묻는 문제의 해설에 함께 나온다
                return None
            also, cross = _mixed(rule, found, together, rng, cited(questions), sections)
            wrongs, kind = [more for _, *more in also], "mixed"
            forms = [f.format(t=place) for f in _OPEN] if place else list(_PLAIN)
            prompts = [_ask_in("" if cross else when, min(forms, key=lambda f: used.count(_named(f, title))), used)]
            right = within(when, sentence) if cross else sentence
            if len(wrongs) < 2:
                return None
        elif use_model:
            right, wrongs, lead = _story(sentence, rng, others, mixed)
            if len(wrongs) < 2 or not parse(sentence) or nameless(lead) and not re.search(r"\d", lead):  # "벗어나면 어떻게 해야 할까요?"는 무엇이 벗어나는지 알 수 없다
                return None
            made = situation(title, sentence, section, seed + 100 * turn) if plain_job(rule) and not re.search(r"\d", lead) and not nameless(lead) else None
            prompts, by = [p for p in (made and within(when, made), _ask_in(when, ask_about(sentence, place, used, lead=lead, section="" if when else heading(section)), used)) if p], bool(made)
        elif not last:
            return None
        same = {flat(within(f.get("when", ""), bare(f["sentence"])) if cross else bare(f["sentence"])) for f in found if cross or f.get("when") == rule.get("when")}
        if use_model and wrongs:
            lines = [f["sentence"] for f in found if f["source_section"] == section or f in [x for x, *_ in also]]
            lines = [within(f.get("when", ""), bare(f["sentence"])) for f in found if f is rule or f in [x for x, *_ in also]] if cross else [told(when).strip(), *lines] if when else lines
        choices = [right, *(w for w, *_ in wrongs), *([""] * (2 - len(wrongs)) if not use_model else [])]
        if len(set(map(flat, choices))) < len(choices) and use_model:  # 띄어쓰기나 마침표만 다른 보기는 같은 보기다
            return None
        if use_model and kind != "ban" and any(flat(w) in same for w, *_ in wrongs) or kind == "ban" and flat(right) in same:  # 같은 제목 아래에서 매뉴얼이 하라고 한 일을 틀렸다고 하지 않는다
            return None
        prompts = [p if when and not cross else _named(p, title) for p in prompts]
        order = rng.sample(range(len(choices)), len(choices))
        choices, answer = [choices[i] for i in order], order.index(0)
        for n, prompt in enumerate(prompts):
            asked = [*lines, "하지 말라고 한 일을 고르는 문제입니다."] if kind == "ban" else lines if use_model else []
            if not use_model or kind == "ban" or solve(asked, prompt, choices) == answer:
                break
        else:
            if prompts or use_model:
                return None
            prompt = ""
        note = {order.index(n): w[1] for n, w in enumerate(wrongs, 1)}
        made_of = {order.index(n): w[2] if len(w) > 2 else [rule] for n, w in enumerate(wrongs, 1)} | {answer: [rule]}  # 오답은 바꾸기 전의 문장. 빈 보기에는 없다
        shown = [rule, *company_[:_room(others, 240 - len(sentence))], *(f for f, *_ in also if len(f["sentence"]) <= 90)]
        return {"kind": kind, "by": by and n == 0, "why": note, "rule": rule, "made_of": made_of, "asked": [] if cross or not prompt else [rule], "shown": shown, "prompt": prompt, "choices": choices, "correct_index": answer,
                "explanation": told(when) + f"매뉴얼에 이렇게 적혀 있습니다. “{sentence}”{_also(others, 240 - len(sentence))}{_rest(also, cross)}",
                "source_section": section, "facts": [rule["id"], *ids(company_), *(f["id"] for f, *_ in also)][:20]}

    with job(say) if use_model else nullcontext():
        for turn, rule in enumerate([*chosen, *spare]):
            if len(questions) >= count or turn >= 2 * count + 4:
                break
            if rule in spare and rule["id"] and rule["id"] in cited(questions):  # 다른 문제의 해설에 이미 들어간 예외
                continue
            say(f"문제 만드는 중 ({len(questions) + 1}/{count})")
            if q := build(rule, turn, last=not use_model or len(found) < 3):
                questions.append(q)
    if not questions:
        raise GenerationUnavailable("질문과 답이 서로 맞는 문제를 만들지 못했습니다. 매뉴얼 문장이 짧은 메모이거나 표여서 그럴 수 있습니다. 직접 써 주세요.")
    questions.sort(key=lambda q: found.index(q["rule"]))
    for n, q in enumerate(questions):
        rule, made_of = q.pop("rule"), q.pop("made_of")
        album.add(f"questions/{n}", f"문제 {n + 1}", rule)
        basis |= {f"questions/{n}/prompt": roots(q.pop("asked"))} | {f"questions/{n}/choices/{i}": roots(made_of.get(i, [])) for i in range(len(q["choices"]))} | {f"questions/{n}/explanation": roots(q.pop("shown"))}
        why |= {f"questions/{n}/choices/{i}": w for i, w in q.pop("why").items() if w}
        if q.pop("by"):
            by_model.append(f"questions/{n}/prompt")
            unsourced.append(f"questions/{n}/prompt")
        q.pop("kind")
    summary = [f for f in found if spoken(bare(f["sentence"]))] or found
    summary = choose(summary, 3)[0]
    basis |= {f"summary/{n}": roots([f]) for n, f in enumerate(summary)}
    missed = left_out(facts, cited(questions), sections, questions)  # 차례를 바꾼 오답에만 나온 문장은 가르친 것이 아니다. 근거에 더하기 전에 센다
    for n, q in enumerate(questions):
        need = [i for i in dict.fromkeys(r["id"] for k, v in basis.items() if k.startswith(f"questions/{n}/") for r in v) if i]
        every = list(dict.fromkeys([*q["facts"], *need]))
        q["facts"] = every if len(every) <= 20 else [*need, *(i for i in every if i not in need)][:max(20, len(need))]
    return {"summary": " ".join(re.sub(r"(?<=[가-힣)])$", ".", within(f.get("when", ""), bare(f["sentence"]))) for f in summary), "questions": questions, "unsourced": unsourced, "by_model": by_model, "why": why, "basis": basis,
            "left_out": missed, "photo_slots": album.slots}
