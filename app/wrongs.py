"""답 확인: 옳은 답과 틀린 보기를 매뉴얼 문장과 나란히 놓고 사람이 문제나 현장마다 한 번 확인한다. 의심스러운 것만 따로 묻는다.
앱이 붙이는 표시는 글자를 견준 귀띔일 뿐이다. 정말 틀린 답인지는 담당자와 검수자가 정한다."""
import json
import re
import unicodedata

from local_ai import heads

from . import acts as A
from . import facts as F
from . import shown, steps, truth
from . import whens as W
from .cells import asked as labelled, at as home_of, changes, known
from .db import Problem

NOT = re.compile(r"않|안 |말고|말 것|없이|금지|못 |못하|지 마|맨손")
HURT = re.compile(r"다치|다쳤|다친|부상|골절|부러|화상|데었|출혈|피가|베였|베이|찔리|찔렸|감전|폭발|터졌|터져|불이 (?:나|붙|났)|화재|쓰러|기절|사망|숨지|숨졌|병원|응급|중독|질식")
LIMIT = re.compile(r"함께|같이|동시에|한꺼번에")
PLAIN = {"그냥", "바로", "먼저", "나중에", "이번", "이번만", "오늘", "오늘만", "빨리", "일단", "계속", "직접", "다시", "모두", "합니다", "하고", "하지", "하겠습니다", "할게요", "않고", "않습니다", "않겠습니다",
         "않은", "않아도", "않으면", "안", "못", "그대로", "둡니다", "두고", "두겠습니다", "됩니다", "있습니다", "없습니다", "채", "뒤", "후", "전에", "때", "것", "수", "더", "그", "이", "및", "또는"}
RIEUL = {"여": "열", "거": "걸", "드": "들", "미": "밀", "푸": "풀", "파": "팔", "노": "놀", "무": "물", "도": "돌", "떠": "떨", "이끄": "이끌"}
flat = lambda s: re.sub(r"[^0-9A-Za-z가-힣]", "", s)


def _stem(word):
    """끝말이 달라도 같은 낱말로 보기 위한 앞부분. 받침이 있으면 첫 글자, 없으면 다음 글자의 모음까지."""
    if m := re.match(r"([가-힣])(니다|지|고|며|면|거나)$", word):      # 씁니다, 쓰지, 쓰고
        last = (ord(m[1]) - 0xAC00) % 28
        if last == 17 and m[2] == "니다" or not last and m[2] != "니다":
            return "~" + chr(ord(m[1]) - last)
    first = unicodedata.normalize("NFD", word[0])
    return first if len(first) == 3 or len(word) == 1 else unicodedata.normalize("NFD", word)[:4]


def _words(text):
    return re.findall(r"[가-힣]+|[A-Za-z]+", text)


def strange(text, proof):
    """근거 문장에 없는 말."""
    have = {_stem(w) for w in _words(proof)}
    return list(dict.fromkeys(w for w in _words(text) if w not in PLAIN and _stem(w) not in have))


def notes(text, result, proof, cited, manual, when=""):
    """[(세기, 표시, 설명)] 세기: bad 는 근거 없음, soft 는 살펴볼 것. when: 근거에 걸린 제목. 제목에 적힌 말과 값은 없는 말이 아니다"""
    out, mine = [], F.pairs(text)
    shared, new = mine & F.pairs(proof), strange(text, f"{proof} {when}")
    if not cited:
        out.append(["bad", "매뉴얼에 근거가 없는 오답", "근거 문장을 고르지 않았습니다. 이 답이 왜 틀린지 보여 줄 문장을 골라 주세요."])
    elif len(shared) < 2:
        out.append(["bad", "매뉴얼에 근거가 없는 오답", "근거 문장과 겹치는 말이 거의 없습니다. 고치거나 매뉴얼 문장으로 바꿔 주세요."])
    else:
        numbers = F.strange_amounts(text, f"{proof}\n{when}")
        lost = [w for w in LIMIT.findall(proof) if w not in text]
        if new or lost or not (numbers or bool(NOT.search(text)) != bool(NOT.search(proof))):
            out.append(["soft", "매뉴얼 문장만으로는 틀렸다고 하기 어려울 수 있음",
                        f"근거 문장에 없는 말: {', '.join(new[:6])}" if new else f"근거 문장의 조건이 빠졌습니다: {', '.join(dict.fromkeys(lost))}" if lost else "매뉴얼 문장과 반대되는 곳이 뚜렷하지 않습니다."])
    if len(flat(text)) > 5 and any(F.within(text, s) for s in manual):
        out.append(["bad", "매뉴얼에 그대로 있는 말", "이 질문의 답이 될 수도 있는지 확인해 주세요."])
    if why := _permits(text, proof):
        out.append(["bad", BANNED, why])
    if hurt := [w for w in dict.fromkeys(HURT.findall(result)) if w not in " ".join(manual)]:
        out.append(["soft", "매뉴얼에 없는 사고", f"결과 글의 ‘{F.josa(', '.join(hurt) + '’', '은/는')} 매뉴얼에 없습니다. 사실처럼 읽히지 않는지 봐 주세요."])
    return out


BANNED = "하지 말라는 말 안을 바꿈"
_BAN = re.compile(r"[가-힣]+지\s?(?:않|말|마|못)[가-힣]*|[가-힣]*\s?(?:금지|금합|금한|삼가)[가-힣]*|[가-힣]+\s말\s?것|[가-힣]+\s없이|맨손[가-힣]*|안\s?[됩된되]")
_CUT = re.compile(r"[,;]\s*|(?<=[가-힣](?:고|며|서|뒤|후))\s+|(?<=다음)\s+")


def _bans(sentence):
    """문장에서 하지 말라는 구절마다의 글. ‘손이 끼었을 때 날개를 거꾸로 돌리지 말고’"""
    out = []
    for m in _BAN.finditer(sentence):
        start = max((c.end() for c in _CUT.finditer(sentence) if c.end() <= m.start()), default=0)
        out.append(sentence[start:m.end()])
    return out


def _permits(text, proof):
    """하지 말라는 구절은 남긴 채 그 안의 말이나 값을 바꾼 오답인가. 이런 글을 틀렸다고 배우면 바뀐 쪽은 해도 되는 일로 읽힌다."""
    for ban in _bans(proof):
        mine = max(_bans(text), key=lambda s: len(F.pairs(s) & F.pairs(ban)), default="")
        if not mine or len(F.pairs(mine) & F.pairs(ban)) < max(2, len(F.pairs(ban)) * .4):
            continue
        new, lost = strange(mine, ban), strange(ban, mine)
        if new and lost or F.strange_amounts(mine, ban):
            other = ", ".join(new[:3] or F.strange_amounts(mine, ban))
            return f"근거 문장은 ‘{F.josa(ban + '’', '이라고/라고')} 합니다. 이 글을 틀렸다고 배우면 ‘{F.josa(other + '’', '은/는')} 해도 되는 일로 읽힐 수 있습니다. 매뉴얼에 없는 허락이니 다른 오답으로 바꿔 주세요."
    return ""


def _with(syllable, tail):
    """받침 없는 글자에 받침을 넣는다."""
    return chr(ord(syllable) + tail)


def _deny(sentence):
    """매뉴얼 문장의 끝말을 뒤집는다. 규칙이 확실하지 않으면 만들지 않는다."""
    s = sentence.rstrip(". ")
    if _LET.search(s):                                  # 해도 된다는 말을 뒤집으면 매뉴얼에 없는 금지나 허락이 된다
        return ""
    if m := re.search(r"([가-힣])지 않습니다$", s):
        c, code = m[1], (ord(m[1]) - 0xAC00) % 28
        end = _with(c, 17) + "니다" if not code else _with(c, 17 - 8) + "니다" if code == 8 else c + "습니다"
        return s[:m.start()] + end + "."
    if re.search(r"만 |이상|이하|이내|까지", s) or s.endswith(("입니다", "있습니다", "없습니다", "됩니다")):
        return ""
    if m := re.search(r"([가-힣])습니다$", s):
        return s[:m.start()] + m[1] + "지 않습니다." if (ord(m[1]) - 0xAC00) % 28 else ""
    if (m := re.search(r"([가-힣])니다$", s)) and (ord(m[1]) - 0xAC00) % 28 == 17:
        c = _with(m[1], -17)
        return s[:m.start()] + RIEUL.get(c, c) + "지 않습니다."
    return ""


_LET = re.compile(r"^(?:\W*)(?:단|다만|그러나|하지만|예외)[,\s]|예외|제외|외에|(?:해|아|어|여)도 (?:됩|된|되|괜찮)|수 있")
_IF = re.compile(r"^\S{0,6}\s?(?:이상|초과|이하|미만|넘|못 미치|지나|되|보다)[가-힣]*(?:\s[가-힣]+){0,2}?(?:면|때|경우)")      # ‘80도가 넘으면’, ‘10분 넘게 걸리면’
_AT_LEAST = re.compile(r"떨어져|떨어진|물러|기다|씻|헹구|식히|식힌|말리|말린|환기|지난|지나|거리|이상")


def _numbers(sentence):
    """숫자 하나만 매뉴얼에 어긋나는 쪽으로 바꾼다. 범위와 시각의 분, 2.1.3 같은 절 번호와 날짜는 건드리지 않는다.
    하지 말라는 말, 예외, 조건의 값은 바꾸지 않는다. 틀렸다고 배우면 매뉴얼에 없는 허락이 된다. 더 조심하는 쪽의 값도 권하지 않는다."""
    if _bans(sentence) or _LET.search(sentence):
        return
    for m in F.NUMBER.finditer(sentence):
        near, after = sentence[max(0, m.start() - 1):m.end() + 1], sentence[m.end():m.end() + 14]
        if re.search(r"[~∼～〜–−-]", near) or "," in m[0] or m[0].count(".") > 1 or float(m[0]) == 0 or re.search(r"시 ?$", sentence[:m.start()]):
            continue
        if _IF.search(after):
            continue
        n = float(m[0])
        half = n // 2 if n == int(n) and n > 1 else n / 2
        show = lambda v: f"{v:.10f}".rstrip("0").rstrip(".")
        if re.match(r"시(?!간)", after):
            values = [n + 1 if n < 12 else n - 1, n - 1 if n > 1 else n + 2]
            values = values[:1] if re.match(r"시\s?(?:까지|전)", after) and n < 12 else values[1:] if re.match(r"시\s?(?:부터|이후|뒤|후)", after) and n > 1 else values
        elif re.search(r"이상|초과|넘게|\s전에", after):
            values = [half]
        elif re.search(r"이하|이내|까지|안에|넘기지|넘지|미만|마다|에 (?:한|\d+)\s?번", after):
            values = [n * 2]
        elif _AT_LEAST.search(sentence) or re.match(r"\s?명", after):
            values = [half]
        else:
            values = [n * 2, n / 2]
        for v in values:
            if v == int(v) or "." in m[0]:
                yield sentence[:m.start()] + show(v) + sentence[m.end():]


def flips(sentence):
    """매뉴얼 문장을 거꾸로 해 만든 오답 후보. 문장 그대로는 맞는 말이라 오답이 될 수 없다."""
    if " | " in sentence:                               # 표의 한 줄은 어느 칸이 바뀌었는지 읽는 사람이 알기 어렵다
        return []
    return [s for s in dict.fromkeys([_deny(sentence), *_numbers(sentence)]) if s][:4]


_BOUND = re.compile(r"([-+±]?\d+(?:[.,]\d+)*\s?(?:[^\s\d.,()]{1,4}?)?)\s?(?:을|를|이|가|은|는|보다)?\s?(이상|이하|미만|초과|이내|넘|못 미치)")
_WORD = {"넘": "초과", "못 미치": "미만"}
_UNLESS = re.compile(r"^(단|다만|그러나|하지만)[,\s]|예외|제외|(경우|때)에는|(경우|때)는|않아도 됩니다|해도 됩니다|상관없")


# ‘70도를 넘지 않게’와 ‘70도를 넘으면 안 된다’는 모두 70도 이하라는 말이다
_NOT_BOUND = re.compile(r"^(?:하|되|이 되|가 되|기)?(?:지\s?(?:는\s?)?(?:않|말|못|마)|(?:어서는|어선|해서는|해선|아서는|으면|면|하면|기면|겨서는|되면|이 되면)\s?안\s?[되됩된돼])[가-힣]*")
_TURN = {"초과": "이하", "이상": "미만", "이하": "초과", "이내": "초과", "미만": "이상"}


def _bounds(text):
    """글에 나온 기준마다 (값, 방향, 글에서 놓인 자리)"""
    text = F.shape(text)
    for m in _BOUND.finditer(text):
        way, no = _WORD.get(m[2], m[2]), _NOT_BOUND.match(text[m.end():])
        yield " ".join(m[1].split()), _TURN[way] if no else way, (m.start(), m.end() + (no.end() if no else 0))


def limits(text):
    """글에 나온 기준. [(값, 이상/이하/미만/초과/이내)]"""
    return [[v, w] for v, w, _ in _bounds(text)]


def unbound(text):
    """기준을 뺀 나머지 글. 두 글이 기준만 다른지 볼 때 쓴다."""
    out = F.shape(text)
    for _, _, (i, j) in reversed(list(_bounds(text))):
        particle = re.match(r"(?:으)?로(?=\s|[,.!?]|$)", out[j:])
        if particle:
            j += particle.end()
        out = out[:i] + " " + out[j:]
    return out


_RANGE = re.compile(r"(-?\d+(?:\.\d+)?)\s?[^\s\d~∼～〜–.,]{0,3}\s?[~∼～〜–]\s?(-?\d+(?:\.\d+)?)\s?([가-힣%A-Za-z℃]{1,3}?)(?=[로에의을를,.\s]|$)")
_KEEP = {"이상": lambda v, n: v >= n, "초과": lambda v, n: v > n, "이하": lambda v, n: v <= n, "이내": lambda v, n: v <= n, "미만": lambda v, n: v < n}
_WAY = {"이상": 1, "초과": 1, "이하": -1, "이내": -1, "미만": -1}


def fitting(text, sentence):
    """근거 문장에서 값만 바꾼 글인데, 바꾼 값도 매뉴얼의 기준에 맞는가. 맞으면 틀린 답으로 쓸 수 없는 까닭의 글. 「15분 이상」이면 20분도 매뉴얼대로 한 것이다.
    ‘10분 넘게 걸리면’처럼 조건에 든 기준은 보지 않는다. 그 값을 바꾸면 하는 때가 달라진다."""
    s, t = shown.digits(sentence), shown.digits(text)
    if _bans(sentence) or _bans(text) or not _revalued(t, s):
        return ""
    inside = " ".join(truth.conditions(s))
    one = lambda v: next(((float(a + n), u) for a, n, u in shown.values(v)), None)
    bounds = [(got[0], got[1], w, f"{v} {w}") for v, w in limits(s) if v not in inside and (got := one(v))]
    bounds += [(float(n), u, w, m[0]) for m in _RANGE.finditer(s) if m[0] not in inside for v, w in ((m[1], "이상"), (m[2], "이하")) for n, u in [one(v + m[3]) or (float(v), "")]]
    new = [(float(a + n), u) for a, n, u in shown.values(t) - shown.values(s)]
    ways = [w for _, w in limits(t)]
    for v, u in new:
        mine = [b for b in bounds if b[1] == u]
        if not mine or not all(_KEEP[w](v, n) for n, _, w, _ in mine) or any(_WAY[a] != _WAY[b[2]] for a in ways for b in mine):
            return ""
    return f"매뉴얼은 「{' '.join(dict.fromkeys(b[3] for b in bounds if b[1] == new[0][1]))}」이라 이 글(‘{text[:60]}’)의 값도 매뉴얼에 맞습니다. 틀린 답으로 쓸 수 없습니다. 매뉴얼에 어긋나는 값이나 다른 오답으로 바꿔 주세요." if new else ""


_ASKING = re.compile(r"(?:무엇|무슨|어떻|어떤|어디|언제|누구|누가|얼마|몇|왜|어느|맞는|맞을|옳은|올바른|알맞|바른|틀린|잘못|아닌|해야|하나|할까|합니까|인가|일까|되나|될까|하면|한다|하는|할|일은|것은|것을|먼저|가장|다음|방법|순서|행동|말라|말아야|안 되|매뉴얼|적힌|나온|기준|상황|현장|우리|직원|신입|선배|동료|지금|이때|그때|질문|문제|고르|골라)[가-힣]*$")
_FORBIDS = re.compile(r"하지 말|말라고|말아야|해서는 안|하면 안|안 되는|안 될|금지|하지 않아야|틀린 (?:것|말|행동)|잘못(?:된|한) (?:것|일|행동)|아닌 것|어긋나는")


# ‘하면 안 되는 일은 무엇일까요?’: 정답이 매뉴얼에서 막은 일이고 다른 보기가 하라고 한 일이다. 이 꼴이 아니면 뒤집지 않고 사람에게 묻는다.
_PICK_BANNED = re.compile(r"(?:하지 말라고 한|말아야 (?:할|하는)|해서는 안 되는|하면 안 되는|안 되는|금지(?:한|된|하는)) (?:것|일|말|행동)(?:은|는)\s*(?:무엇|어느|어떤|뭐|\?|$)")


def _said(text, manual):
    """매뉴얼에 있는 말인가. 말끝이나 조사만 다른 것도 있는 말로 본다."""
    mine = F.pairs(text)
    return len(flat(text)) > 5 and any(F.within(text, s) or mine and len(mine & F.pairs(s)) >= len(mine) * .85 and not F.strange_amounts(text, s) and bool(NOT.search(text)) == bool(NOT.search(s)) for s in manual)


def _revalued(text, proof):
    """근거 문장에서 값만 바꾼 글인가."""
    bare = lambda s: F.pairs(F.NUMBER.sub(" ", s))
    return bool(F.strange_amounts(text, proof)) and any(len(bare(text) & bare(s)) >= len(bare(text)) * .8 for s in proof.split("\n"))


def fits(ask, text, proof, cited, about=""):
    """옳은 답을 볼 때의 귀띔. 질문에 맞는 답인지는 글자로 가릴 수 없어 사람이 정한다."""
    out, plain = [], {w for w in _words(ask) if len(w) > 1 and w not in PLAIN and not _ASKING.match(w)}
    if not cited:
        out.append(["bad", "근거가 없는 옳은 답", "근거 문장을 고르지 않았습니다."])
    if odd := F.strange_amounts(text, f"{proof}\n{about}"):
        out.append(["bad", "매뉴얼과 다른 수치", f"근거 문장에 없는 수치입니다: {', '.join(odd)}"])
    if plain and not F.pairs(" ".join(plain)) & (F.pairs(text) | F.pairs(proof) | F.pairs(about)):
        out.append(["soft", "질문과 답이 다른 일을 말할 수 있음", "질문의 말이 답에도 근거 문장에도 절 제목에도 없습니다. 이 질문의 답이 맞는지 봐 주세요."])
    return out


def listing(kind, content, facts, sections, cells=None):
    """답 하나에 한 줄. 틀린 답의 귀띔은 그 답을 만들 때 적어 둔 근거 문장(cells)과 견주고, 없으면 문제의 근거와 견준다. good 은 옳은 답이다. key 는 이 줄에 보이는 글 전부의 지문이라, 글이 바뀌면 확인이 저절로 풀린다."""
    from .content import evidence, path_name, sha
    only = W.titles(sections)
    out, manual = [], [s for k, b in sections.items() for s in F.sentences(b) if s not in only.get(k, ())]
    barred = [s for rows in F.under(sections).values() for s in rows]          # 하지 말라는 목록의 줄. 매뉴얼에 적혀 있어도 바른 일이 아니다

    done = [s for s in manual if s not in barred and not A.NOT.search(s) and not NOT.search(s)]      # 하라고 적힌 문장. 「잘못된 곳 찾기」의 어긋나는 항목은 하지 말라는 일이므로 여기에 들지 않는다
    against = clashes(kind, content, facts, sections)[1]
    titles = lambda x: " ".join(n for k, s in W._cited(x, facts) for n in W.over(k, s, sections)[0])      # 근거에 걸린 제목의 말

    def add(path, x, ask, text, right, result="", good=False, play=""):
        if not text.strip():
            return
        proof, cited = evidence(x, facts, sections), [f for f in facts if f["id"] in (x.get("facts") or [])]
        mine, sides = F.pairs(text), {"mine": limits(text), "proof": limits(proof["text"])}
        unless = [s for s in F.rows(sections.get(proof["section"], "")) if _UNLESS.search(re.sub(r"^\W+", "", s)) and s not in proof["text"]][:6]
        more = ({"limits": sides} if any(sides.values()) else {}) | ({"unless": unless} if unless else {})
        others = sorted((s for s in manual if s not in proof["text"]), key=lambda s: -len(mine & F.pairs(s)))[:2]
        above, turned_ = " ".join([proof["section"], *(F.frame(sections, proof["section"], getattr(sections, "levels", {})) if proof["section"] in sections else [])]), not good and not play and bool(_FORBIDS.search(ask))
        above = f"{above} {titles(x)}"
        kept = ((cells or {}).get(path) or (cells or {}).get(f"{path}/text") or {}).get("basis") or []
        base = "\n".join(b["sentence"] for b in kept) if kept and not good and all(home_of(b, sections) is not None for b in kept) else ""
        said = [["soft", OTHERS, "하지 말라는 일을 묻는 문제라, 매뉴얼에 하라고 적힌 일이 틀린 답이 됩니다."]] if turned_ and any(A.same(text, s) or F.within(text, s) for s in done) and not NOT.search(text) and not any(shown.flipped(text, s) for s in [*manual, *barred] if A.NOT.search(s)) else None
        out.append(more | {"good": good, "path": path, "name": path_name(path), "ask": ask, "text": text, "right": right, "result": result, "proof": proof,
                    "others": [s for s in others if len(mine & F.pairs(s)) >= max(3, len(mine) * .3)], "strange": strange(text, f"{proof['text']} {base} {above}") if cited else [], "base": base,
                    "crossed": (crossed := against.get(path, [])), "notes": fits(ask, text, proof["text"], cited, above) if good else said or notes(text, result, base or proof["text"], cited, manual, above),
                    "flips": [] if good else list(dict.fromkeys(s for f in cited for s in flips(f["sentence"])))[:5],
                    "key": sha([ask, text, right, result, proof["section"], proof["text"], *([unless] if unless else []), *(["옳은 답"] if good else []), ["언제", *proof["when"]], *crossed])[:32]})
    proof_when = lambda x: W.of(x, facts, sections)
    tips = {p: x[3] for p, x in labelled(kind, content, cells, facts, sections) if x[3]}      # 때만 보고 답을 고를 수 있는 문제. 막지 않고 알리기만 한다

    def tip(group):
        if out and group in tips and out[-1]["good"]:
            out[-1]["notes"].append(["tell", "때가 답의 귀띔이 됨", tips[group]])
    if kind == "quiz":
        for i, q in enumerate(content["questions"]):
            add(f"questions/{i}/choices/{q['correct_index']}", q, q["prompt"], q["choices"][q["correct_index"]], "", good=True)
            _told(out, proof_when(q), [c for j, c in enumerate(q["choices"]) if j != q["correct_index"]])
            tip(f"questions/{i}")
            for j, c in enumerate(q["choices"]):
                if j != q["correct_index"]:
                    add(f"questions/{i}/choices/{j}", q, q["prompt"], c, q["choices"][q["correct_index"]])
            _long([x for x in out if not x["good"] and x["path"].startswith(f"questions/{i}/")], q["choices"][q["correct_index"]], [c for j, c in enumerate(q["choices"]) if j != q["correct_index"]])
    elif kind == "video":                               # 영상은 고를 답이 없다. 매뉴얼에 반대로 적힌 글이 있는 장면만 묻는다
        for i, x in enumerate(content["scenes"]):
            if against.get(f"scenes/{i}"):
                add(f"scenes/{i}", x, x["caption"], x["narration"], "", good=True, play="scene")
                if x["narration"].strip():
                    out[-1] |= {"play": "scene", "notes": []}
    elif kind == "game":
        for i, r in enumerate(content["rounds"]):
            if r.get("play") == "sequence":
                out.append(_order(i, r, facts, sections, against.get(f"rounds/{i}/items", []), (((cells or {}).get(f"rounds/{i}/items") or {}).get("at") or {}).get("[]") or ()))
                continue
            for j, x in enumerate(r["items"] if r.get("play") else ()):
                add(f"rounds/{i}/items/{j}", x, f"{r['question']} 이름표: {x['name']}", x["text"], "", x.get("harm", ""), not x["wrong"], "find")
                if x["text"].strip():
                    out[-1] |= {"play": "find", "notes": [n for n in out[-1]["notes"] if not n[1].startswith("질문과 답")]}
            if r.get("play"):
                continue
            right = " / ".join(c["text"] for c in r["choices"] if c["correct"])
            for j, c in enumerate(r["choices"]):
                if c["correct"]:
                    add(f"rounds/{i}/choices/{j}", c, r["question"], c["text"], "", _after(c), good=True)
                    _told(out, proof_when(c), [x["text"] for x in r["choices"] if not x["correct"]])
                    tip(f"rounds/{i}")
            for j, c in enumerate(r["choices"]):
                if not c["correct"]:
                    add(f"rounds/{i}/choices/{j}", c, r["question"], c["text"], right, _after(c))
            _long([x for x in out if not x["good"] and x["path"].startswith(f"rounds/{i}/")], min((c["text"] for c in r["choices"] if c["correct"]), key=len, default=""), [c["text"] for c in r["choices"] if not c["correct"]])
    return out


def _after(c):
    return " ".join(filter(None, [f"{c['result']['title']}. {c['result']['text']}", "" if c["correct"] else c.get("harm", "")]))


def _order(i, r, facts, sections, crossed=(), first=()):
    """「순서 맞추기」는 차례 전체가 답이다. 매뉴얼에 적힌 차례와 견줘 한 줄로 확인한다."""
    from .content import evidence, path_name, sha
    proofs, out = [evidence(x, facts, sections) for x in r["items"]], []
    order = steps.every(r, first, facts, sections)
    gone, own = [x["text"] for x in order if not x["item"]], [x["text"] for x in order if x["mark"] == steps.OWN]
    rows = [{"n": n, "text": heads.unmarked(x["sentence"]), "mark": "" if x["item"] else "카드에 없는 단계"} for n, x in enumerate([x for x in order if x["sentence"]], 1)]      # 매뉴얼의 문장만 든다
    when = W.together(r["items"], facts, sections)
    text, proof = "\n".join(f"{n}. {x['text']}" for n, x in enumerate(r["items"], 1)), "\n".join(x["text"] for x in rows)
    spots = [(p["section"], F.rows(sections.get(p["section"], ""))) for p in proofs]
    at = [next((n for n, s in enumerate(rows) if F.within(p["text"], s) or F.within(s, p["text"])), -1) for (_, rows), p in zip(spots, proofs)]
    if len({k for k, _ in spots}) > 1:
        out.append(["soft", "여러 절의 문장을 섞음", "절이 다르면 매뉴얼에 차례가 적혀 있지 않을 수 있습니다. 정말 이 차례로 하는 일인지 봐 주세요."])
    elif -1 not in at and at != sorted(at):
        out.append(["bad", "매뉴얼에 적힌 차례와 다름", "근거 문장이 매뉴얼에 놓인 차례와 다릅니다. 차례를 고쳐 주세요."])
    elif len(set(at)) != len(at):
        out.append(["soft", "같은 문장을 두 번 씀", "한 문장에서 나온 항목끼리는 차례를 매뉴얼로 확인할 수 없습니다."])
    if own:
        out.append(["bad", steps.OWN, f"‘{'’, ‘'.join(own)}’. 매뉴얼의 문장과 다른 글이거나 앞의 카드와 같은 단계입니다. 매뉴얼에 적힌 단계만 순서 맞추기에 넣을 수 있습니다."])
    if gone:
        out.append(["soft", "매뉴얼의 단계가 카드에 없음", f"‘{'’, ‘'.join(gone)}’. 직원에게는 맞힌 뒤와 끝 화면에서 제자리에 ‘놓지 않은 단계’라고 보입니다. 이 단계 없이 순서를 익혀도 되는지 봐 주세요."])
    where = f"rounds/{i}/items"
    return {"good": True, "play": "sequence", "path": where, "name": f"{path_name(f'rounds/{i}')}의 순서", "ask": r["question"], "text": text, "right": "", "result": "",
            "proof": {"section": " / ".join(dict.fromkeys(k for k, _ in spots)), "when": when, "lead": " ".join(dict.fromkeys(p["lead"] for p in proofs if p["lead"])), "text": proof, "rows": rows, "page": proofs[0]["page"]}, "others": [], "strange": [], "flips": [], "crossed": list(crossed), "notes": out,
            "key": sha([r["question"], text, [[x["text"], x["mark"]] for x in rows], own, [k for k, _ in spots], ["언제", *when], *crossed])[:32]}


def _told(out, when, wrong):
    """언제의 일인지로 보이는 제목에 옳은 답이 그대로 드러나면 담당자에게 알린다. 제목은 그래도 보인다."""
    title = " ".join(when)
    if out and title and out[-1]["good"] and len(flat(out[-1]["text"])) > 2 and not strange(out[-1]["text"], title) and all(strange(w, title) for w in wrong if w.strip()):
        out[-1]["notes"].append(["soft", "제목에 답이 보임", f"문제 위에 늘 보이는 제목 ‘{title}’만 읽어도 답을 고를 수 있습니다. 질문이나 답을 바꾸는 것이 좋습니다."])


class Ask(str):
    """사람에게 물을 글과, 그 물음이 나온 칸들(paths)."""
    def __new__(cls, text, paths=()):
        self = super().__new__(cls, text)
        self.paths = tuple(paths)
        return self


def clashes(kind, content, facts, sections):
    """([(자리, 글)] 공개를 막을 것, {자리: [따로 물을 것]}, [묻지 않고 보일 것]).
    막는 것: 한 문제에서 옳은 답과 틀린 답이 말끝만 다른 같은 문장일 때, 함께 쓰는 때가 있는데 한 곳에서는 옳고 다른 곳에서는 틀리거나 서로 반대인 글이 모두 옳을 때.
    묻는 것: 어느 한쪽의 때가 적혀 있지 않거나 때가 겹쳐서 앱이 가릴 수 없는 것. 때가 뚜렷이 다른 것은 직원에게도 때가 늘 보이므로 묻지 않고 나란히 보이기만 한다."""
    from .content import BLANK, path_name
    rows, by = [], {f["id"]: f for f in facts}          # (묶음, 자리, 글, 매뉴얼대로 한 일인가, 언제, 근거 문장, 금지한 일을 고르는 문제인가, 이 글과 가장 가까운 근거)

    def add(group, path, text, right, x, banned=False):
        if text.strip() and BLANK not in text:
            cited, mine = [(by[i]["source_section"], by[i]["sentence"]) for i in x.get("facts") or [] if i in by], F.pairs(text)
            rows.append((group, path, text, right, W.every(x, facts, sections), [s for _, s in cited], banned, max(cited, key=lambda c: (F.within(c[1], text), len(mine & F.pairs(c[1])), -len(c[1])), default=(x["source_section"], ""))))
    for i, q in enumerate(content.get("questions") or []):
        turn = bool(_PICK_BANNED.search(q["prompt"]))
        for j, c in enumerate(q["choices"]):
            add(f"questions/{i}", f"questions/{i}/choices/{j}", c, (j == q["correct_index"]) != turn, q, turn or bool(_FORBIDS.search(q["prompt"])))
    for i, x in enumerate(content.get("scenes") or []):
        for k in ("narration", "caption"):              # 오른쪽 설명도 매뉴얼의 다른 문장과 견준다. 자막과 같은 글이면 한 번만
            if k == "narration" or not A.same(x["caption"], x["narration"]):
                add(f"scenes/{i}", f"scenes/{i}", x[k], True, x)
    for i, r in enumerate(content.get("rounds") or []):
        for j, x in enumerate(r.get("items") or []):
            add(f"rounds/{i}", f"rounds/{i}/items" + (f"/{j}" if r["play"] == "find" else ""), x["text"], not x.get("wrong"), x)
        for j, c in enumerate(r.get("choices") or []):
            add(f"rounds/{i}", f"rounds/{i}/choices/{j}", c["text"], c["correct"], c)
    nested = lambda x, y: x == y or x.startswith(y + " > ") or y.startswith(x + " > ")

    def named(t, when):
        """글에 때를 적어 두었으면 그때만 본다."""
        return [x for x in when if x and F.same_key(x.split(" > ")[-1]) in F.same_key(t)] or when

    def common(t, a, t2, b):
        """두 글이 함께 쓰는 때. 윗제목의 일은 아래 제목의 일이기도 하다."""
        return any(nested(x, y) for x in named(t, a) for y in named(t2, b))
    raw = lambda c: " > ".join(W.over(*c, sections)[0])
    clear = lambda t, when, c, other: len(named(t, when)) == 1 and raw(c) and raw(other) and not nested(raw(c), raw(other)) and not W.lasting(*c, sections) and not W.lasting(*other, sections)      # 두 글의 때가 뚜렷이 다른가

    def line(c, text=None):
        """문장 하나와 그 문장이 적힌 절의 제목. 여러 절의 때를 한데 묶지 않는다."""
        at = W.time(*c, sections)
        return f"{'「' + at + '」' if at else '(때가 적혀 있지 않음)'} {(text or c[1] or '절 전체')[:120]}"
    stop, ask, seen = [], {}, []

    def tell(path, *text, about=None):
        """about: 이 물음이 나온 칸들. 담당자가 고친 칸이면 그 칸의 확인에 합친다."""
        if (one := Ask("\n".join(text), about or [path])) not in ask.setdefault(path, []):
            ask[path].append(one)

    def show(path, t, c, other, where):
        x = {"path": path, "name": path_name(path), "text": t, "when": W.time(*c, sections), "other": other[1], "other_when": W.time(*other, sections), "where": where}
        if x not in seen:
            seen.append(x)
    for n, (g, p, t, right, when, _, banned, c) in enumerate(rows):
        for g2, p2, t2, right2, when2, _, banned2, c2 in rows[:n]:
            alike, turned = right != right2 and A.same(t, t2), right and right2 and A.against(t, t2)
            if not alike and not turned:
                continue
            if alike and g == g2 and "/items/" not in p:
                stop.append((p, f"{path_name(g)}: 옳은 답과 틀린 답이 사실상 같은 문장입니다(‘{t2[:60]}’, ‘{t[:60]}’). 둘 중 하나를 다른 글로 바꿔 주세요."))
            elif (shared := common(t, when, t2, when2)) and g != g2 and (banned or banned2):          # 묻는 말을 글자로 읽은 것이라 막지 않고 묻는다
                tell(p, f"{F.josa(path_name(p2), '과/와')} 견주어 봐 주세요(‘{t2[:60]}’, ‘{t[:60]}’). 두 문제에서 묻는 말이 달라 답이 서로 어긋나지 않습니다.")
            elif shared:
                what = "한 곳에서는 맞고 다른 곳에서는 틀린 글" if alike else "서로 반대인데 둘 다 맞는 글"
                stop.append((p, f"{path_name(p)}: {F.josa(path_name(p2), '과/와')} 함께 보면 {what}이 됩니다(‘{t2[:60]}’, ‘{t[:60]}’). 하나를 고치거나 빼 주세요."))
            elif clear(t, when, c, c2) and clear(t2, when2, c2, c):
                show(p, t, c, (c2[0], t2), path_name(p2)) if raw(c2) else None
            else:
                tell(p, f"{F.josa(path_name(p2), '과/와')} 반대로 읽힐 수 있습니다.", f"이 글의 근거: {line(c)}", f"{path_name(p2)}의 근거: {line(c2)}", "두 근거의 때가 서로 다르고, 답이 어긋나지 않습니다.")
    only = W.titles(sections)
    lines = [(k, s) for k, b in sections.items() for s in F.sentences(b) if s not in only.get(k, ())]      # 제목 줄은 할 일이 아니다
    for g, p, t, right, when, cited, banned, c in rows:
        if right:
            for o in lines:
                if o[1] not in cited and (A.crossed(t, o[1]) or c[1] and A.crossed(c[1], o[1])):
                    show(p, t, c, o, "매뉴얼") if clear(t, when, c, o) else tell(p, "매뉴얼에 이 글과 반대로 읽힐 수 있는 문장이 있습니다.", f"이 글: {t[:120]}", f"이 글의 근거: {line(c)}", f"다른 문장: {line(o)}", "이 글은 근거에 적힌 대로 맞습니다.")
        elif not any(A.same(t, s) for s in cited):
            for o in lines:
                if A.same(t, o[1]) and not F.within(t, o[1]):
                    show(p, t, c, o, "매뉴얼") if clear(t, when, c, o) else tell(p, f"{'하면 안 되는 일로 적은 글' if banned else '틀린 답'}과 같은 일이 매뉴얼에 적혀 있습니다.", f"이 글: {t[:120]}", f"이 글의 근거: {line(c)}", f"같은 일을 적은 문장: {line(o)}", f"이 문제에서는 {'하면 안 되는 일이' if banned else '틀린 답이'} 맞습니다.")
    barred = {i for i, x in enumerate(content.get("questions") or content.get("rounds") or []) if _FORBIDS.search(x.get("prompt") or x.get("question") or "")}
    bad, doubt = shown.look(kind, content, facts, sections, barred)
    stop += [(p, f"{path_name(p)}: {why}") for p, why in bad]
    bad, doubtful = truth.judge(kind, content, facts, sections)
    stop += [(p, f"{path_name(p)}: {why}") for p, why in bad]
    at = {p: x for p, _, _, _, x, _ in truth.answers(kind, content)}
    halted = {p for p, _ in stop}
    for p, t, why, claim in doubtful:                   # 정답과 근거 원문을 나란히 놓고 두 사람에게 각각 묻는다
        if p not in halted:
            cited = list(dict.fromkeys((by[i]["source_section"], by[i]["sentence"]) for i in at[p].get("facts") or [] if i in by)) or [(at[p]["source_section"], "")]
            tell(re.sub(r"(/items)/\d+$", r"\1", p) if "/items/" in p and _seat(content, "/".join(p.split("/")[:2])).endswith("/items") else p, why, f"정답: {t[:200]}", *(f"근거 원문: {line(c, sections.get(c[0], '') if not c[1] else None)}" for c in cited[:4]), claim, about=[p])
    same = {}                                           # 도입과 재촉에 똑같이 나오는 대사는 한 번에 묻는다
    for g, p, t, why, *near in doubt:                   # 답 확인에 줄이 있는 자리에 붙여야 화면에 보인다
        said = p.endswith("/line") and shown.voice(content, p) == shown.TALK
        same.setdefault((_seat(content, g), t, why, tuple(near[0]) if near else (), said), []).append(p)
    for (seat, t, why, near, said), at in same.items():
        tell(seat, f"{', '.join(map(path_name, at))}: {why}", f"이 글: {t[:200]}", *(f"매뉴얼 근거: {line(c)}" for c in near),
             "이 인물이 일부러 틀리게 하는 말이고, 직원이 맞는 말로 잘못 알지 않게 뒤에서 바로잡습니다." if said else "지어낸 상황일 뿐이고, 직원이 매뉴얼의 값이나 할 일로 잘못 알 글이 아닙니다.", about=at)
    return stop, ask, seen


def _seat(content, group):
    """답 확인에서 이 묶음의 글을 물을 자리."""
    name, n = (group.split("/") + ["0"])[:2] if group else (next(k for k in ("questions", "scenes", "rounds") if content.get(k)), "0")
    x = content[name][int(n)]
    if name == "scenes":
        return f"scenes/{n}"
    if name == "questions":
        return f"questions/{n}/choices/{x['correct_index']}"
    if x.get("play"):
        return f"rounds/{n}/items" + ("/0" if x["play"] == "find" else "")
    return f"rounds/{n}/choices/{next((j for j, c in enumerate(x['choices']) if c['correct']), 0)}"


def _telling(right, wrong):
    """정답만 눈에 띄게 길면 읽지 않고도 고를 수 있다."""
    most = max((len(flat(s)) for s in wrong if s.strip()), default=0)
    return bool(most) and len(flat(right)) >= most * 1.6 and len(flat(right)) - most >= 8


def _long(out, right, wrong):
    if out and _telling(right, wrong):
        out[-1]["notes"].append(["soft", "정답만 길어서 티가 남", "직원이 읽지 않고 가장 긴 글을 고를 수 있습니다. 오답을 비슷한 길이로 늘리거나 정답을 줄여 주세요."])


def rows(row, facts, sections, user_id=None):
    """화면에 보낼 줄. mine 은 지금 보는 사람이, by 는 누가 확인했는지."""
    checks = row["fields"].get("checks") or {}
    try:
        items = listing(row["kind"], row["content"], facts, sections, known(row))
    except (KeyError, TypeError, IndexError, AttributeError):
        return []                                       # 형식이 깨진 초안은 다른 검사가 막는다
    for x in items:                                     # 까닭이 코드로 증명된 오답에는 어려울 수 있다는 귀띔을 달지 않는다. 사람은 그래도 확인한다
        if why := (row["fields"].get("why") or {}).get(x["key"]):
            x["notes"] = [["proven", "틀린 까닭", why], *(n for n in x["notes"] if n[1] not in ("매뉴얼 문장만으로는 틀렸다고 하기 어려울 수 있음", "매뉴얼에 그대로 있는 말"))]
    return [x | {"mine": str(user_id) in checks.get(x["key"], {}), "by": list(checks.get(x["key"], {}).values())} for x in items]


OTHERS = "매뉴얼에 하라고 적힌 일"
WEAK = {"매뉴얼 문장만으로는 틀렸다고 하기 어려울 수 있음", "매뉴얼에 근거가 없는 오답", "매뉴얼에 그대로 있는 말", "매뉴얼에 없는 사고"}


def _near_unless(x, sections):
    """근거 문장에 바로 이어지는 예외. 같은 절의 먼 예외는 화면에 보이기만 하고 따로 묻지 않는다."""
    lines = F.rows(sections.get(x["proof"]["section"], ""))
    at = [n for n, s in enumerate(lines) if s in x["proof"]["text"]]
    return [s for s in x.get("unless", ()) if s in lines and any(0 < lines.index(s) - n <= 2 for n in at)]


REST = {"summary": "요약", "lesson": "마무리", "title": "제목과 도입"}


def _place(path):
    """한 번에 확인할 묶음의 자리. 문제, 현장, 장면마다 하나이고 나머지 칸은 요약, 마무리, 제목과 도입으로 묶는다."""
    p = path.split("/")
    return "/".join(p[:2]) if len(p) > 1 and p[0] in ("questions", "rounds", "scenes") else p[0] if p[0] in REST else "title"


def groups(row, items, facts, sections, user_id=None):
    """한 번에 확인할 묶음. 퀴즈는 문제마다, 게임은 현장마다, 영상은 장면마다 하나다.
    doubts 는 따로 하나씩 물을 것이다. 고친 칸은 앱이 알아챈 까닭이 있든 없든 칸마다 하나를 묻고, 그 칸에 관한 다른 물음은 모두 거기에 notes 로 합친다.
    처음부터 직접 쓴 칸은 묶음마다 하나로 나란히 놓는다. 하나도 없으면 묶음에 한 번만 묻는다."""
    from .content import path_name, sha
    checks, by, cells = row["fields"].get("checks") or {}, {}, {}
    for x in items:
        by.setdefault(_place(x["path"]), []).append(x)
    for c in changes(row, facts, sections):
        cells.setdefault(_place(c["path"]), []).append(c)
    out, kept, seen = [], known(row), dict(labelled(row["kind"], row["content"], known(row), facts, sections))
    for path in sorted({**by, **cells}, key=lambda p: (["title", "questions", "rounds", "scenes", "summary", "lesson"].index(p.split("/")[0]), int((p.split("/") + ["0"])[1]))):
        mine, ask, mended = by.get(path, []), [], []
        wrong, edited = [x for x in mine if not x["good"]], cells.get(path, [])
        if fresh := [c for c in edited if c["was"] is None]:
            same = lambda a: json.dumps(a, ensure_ascii=False)
            mended.append({"id": "직접", "text": "직접 쓴 글이 매뉴얼 원문과 그 때에 맞습니다. 일부러 틀리게 쓴 답은 원문에 어긋납니다.", "notes": [],
                           "cells": [_cell(c) for c in fresh], "proof": list({same(r): r for c in fresh for r in c["proof"]}.values())})
        if len(bare := [c for c in edited if c["bare"]]) > 1:        # 한 문제에서 때만 똑같이 지운 칸들은 모두 나란히 놓고 한 번 묻는다
            mended.append({"id": "때 지움", "text": f"때만 지운 {len(bare)}칸: 남은 글이 처음 글과 같고, 직원 화면에 붙는 때가 아래 매뉴얼의 때와 맞습니다. 칸마다 직원 화면에 붙는 때를 적었습니다.", "notes": list(dict.fromkeys(n for c in bare for n in c["notes"])),
                           "cells": [_cell(c) for c in bare], "proof": list({json.dumps(r, ensure_ascii=False): r for c in bare for r in c["proof"]}.values())})
        else:
            bare = []
        mended += [{"id": f"칸:{c['path']}", "text": _asks(row, c), "notes": list(c["notes"]), "cells": [_cell(c)], "proof": c["proof"]}
                   for c in edited if c["was"] is not None and c not in bare]
        home = {c["path"]: d for d in mended for c in d["cells"]}

        def at(paths, near=False):
            """이 자리들에 걸린 고친 칸의 확인. near: 답의 귀띔이면 질문을 고친 것도 본다."""
            ask_ = [f"{path}/prompt", f"{path}/question"] if near else []
            return next((d for p in [*paths, *ask_] for q, d in home.items() if q == p or q.startswith(p + "/")), None)

        def put(paths, text, one, near=False):
            if d := at(paths, near):
                if d["id"] == "때 지움" and (name := next((c["name"] for c in d["cells"] for p in paths if c["path"] == p or c["path"].startswith(p + "/")), "")):
                    text = f"{name}: {text}"            # 여러 칸을 묶은 상자에서는 어느 칸의 까닭인지 적는다
                d["notes"] += [text] if text not in d["notes"] else []
            else:
                ask.append(one)
        for n, text in enumerate(dict.fromkeys(t for x in mine for t in x["crossed"])):
            put(getattr(text, "paths", ()), text, {"id": f"반대{n or ''}", "text": text})
        if rest := [x for x in wrong if x["notes"] and x["notes"][0][1] == OTHERS]:
            ask.append({"id": "묻는 일", "text": f"틀린 답 {len(rest)}개({', '.join('‘' + x['text'] + '’' for x in rest)})는 매뉴얼에 하라고 적힌 일이고, 이 질문이 묻는 하지 말라는 일이 아닙니다."})
        value = [x for x in wrong if x not in rest and _revalued(x["text"], x["proof"]["text"]) and not any(n[1] == BANNED or n[0] == "bad" for n in x["notes"])]
        if asked := [x for x in value if not at([x["path"]])]:
            ask.append({"id": "값", "text": f"값이 바뀐 오답 {len(asked)}개({', '.join('‘' + x['text'] + '’' for x in asked)})는 매뉴얼에 적힌 값과 다르고, 그대로 하면 매뉴얼에 어긋납니다."})
        if near := list(dict.fromkeys(s for x in mine for s in _near_unless(x, sections))):
            ask.append({"id": "예외", "text": f"이어지는 예외 ‘{' '.join(near)}’까지 따져도 옳은 답과 틀린 답이 그대로입니다."})
        for x in mine:
            weak = sorted((n for n in x["notes"] if n[0] == "bad" or n[1] in WEAK or x["good"] and n[0] == "soft"), key=lambda n: n[1] != BANNED)
            if not weak and not x["good"] and x not in rest and x not in value and (odd := F.strange_amounts(x["text"], "\n".join([x["proof"]["text"] if not x.get("base") else x["base"], *x["proof"]["when"]]))):
                weak = [["soft", f"근거 문장에 없는 값 {', '.join(odd)}", ""]]
            if weak and x not in value:
                put([x["path"]], f"{weak[0][1]}. {weak[0][2]}".strip(), {"id": x["path"], "text": f"‘{x['text'][:80]}’ {'맞는 답입니다' if x['good'] else '정말 틀린 답입니다'}. 앱의 귀띔: {weak[0][1]}."}, x["good"])
        key = sha([_under(row, path), sorted((p, x.get("basis"), x.get("basis0")) for p, x in kept.items() if _place(p) == path and ("basis" in x or "basis0" in x)), seen.get(path)] + [x["key"] for x in mine] + [d["text"] for d in ask] + ([[d["id"], d["cells"], d["proof"], d["notes"]] for d in mended]))[:32]
        who = checks.get(key, {})
        out.append({"path": path, "name": "문제의 차례" if path == "title" and row["kind"] == "quiz" else REST.get(path) or path_name(path), "items": [x["path"] for x in mine], "doubts": [*mended, *ask], "key": key, "mine": str(user_id) in who, "by": sorted(who.values())})
    return out


_cell = lambda c: {k: c[k] for k in ("path", "name", "was", "now", "diff", "attrs", "view")}


def _asks(row, c):
    """고친 칸 하나에 묻는 말."""
    what = ", ".join(dict.fromkeys(x["name"] for x in c["attrs"]))
    if c["was"] != c["now"]:
        return f"고친 {c['name']}: 달라진 {'말과 ' + what + '이' if what else '말이'} 매뉴얼 원문과 그 때에 {_AIM[_aim(row, c['path'])]}"
    if any(x["key"] in ("basis", "facts", "source_section", "when") for x in c["attrs"]):
        return f"바뀐 {c['name']} ({what}): 지금 고른 근거가 이 글의 일을 말하고, 직원에게 보일 때가 맞습니다."
    return f"바뀐 {c['name']} ({what}): 지금 것이 맞고, 직원이 할 일을 잘못 알지 않습니다."


def _under(row, path):
    """이 묶음에 든 모든 값. 하나라도 바뀌면 확인이 풀린다."""
    c = row["content"]
    if "/" in path:
        a, n = path.split("/")
        return c[a][int(n)]
    return c.get(path) if path in ("summary", "lesson") else {k: v for k, v in c.items() if k not in ("source", "questions", "rounds", "scenes", "summary", "lesson")}


_AIM = {True: "맞습니다.", False: "어긋나고, 일부러 틀리게 쓴 답이 맞습니다.", None: "어긋나지 않습니다. 꾸민 상황이면 직원이 할 일을 잘못 알지 않습니다."}


def _aim(row, path):
    """이 칸이 매뉴얼에 맞아야 하는 글인가(True), 일부러 틀리게 쓰는 글인가(False), 꾸민 상황인가(None)."""
    kind, content = row["kind"], row["content"]
    how = shown.rule(kind, path)
    if isinstance(how, tuple):
        odd = {n for n, x in enumerate(content.get("questions") or content.get("rounds") or []) if _FORBIDS.search(x.get("prompt") or x.get("question") or "")}
        how = how[0] if shown._side(kind, content, path, odd) else how[1]
    return {shown.RULE: True, shown.LURE: False}.get(how)


def left(found, user_id=None):
    """아직 확인하지 않은 묶음 수. user_id 를 주면 그 사람이 직접 확인한 것만 센다."""
    return sum(not (x["mine"] if user_id else x["by"]) for x in found)


def mark(row, items, found, user, path, key, said, ok):
    """한 묶음의 확인을 적은 새 fields. 한 번에 여러 묶음을 받지 않고, 따로 물은 것에 모두 답해야 한다."""
    group = next((x for x in found if x["path"] == path), None)
    if not isinstance(key, str) or not group or group["key"] != key:
        raise Problem(409, "그사이 글이나 근거가 바뀌었습니다. 새로 고쳐 다시 확인해 주세요.")
    if ok and (not isinstance(said, list) or sorted(map(str, said)) != sorted(d["id"] for d in group["doubts"])):
        raise Problem(400, "따로 물은 것을 하나씩 읽고 확인해 주세요.")
    checks, me = {k: dict(v) for k, v in (row["fields"].get("checks") or {}).items()}, str(user["id"])
    for x in items:
        if x["path"] in group["items"]:
            one = checks.setdefault(x["key"], {})
            one.update({me: user["name"]}) if ok else one.pop(me, None)
    one = checks.setdefault(key, {})
    one.update({me: user["name"]}) if ok else one.pop(me, None)
    return row["fields"] | {"checks": {k: v for k, v in checks.items() if v}}
