"""같은 일을 하라는 글과 하지 말라는 글을 가린다. 말끝(엽니다, 열겠습니다, 여세요)과 조사가 달라도 같은 일로 본다.
글자를 견준 짐작이라 사람에게 물을 때 쓰고, 낱말까지 모두 같은 글끼리만 막는 데 쓴다."""
import re
from functools import lru_cache

from local_ai import heads

from . import facts as F

_JOSA = re.compile(r"(?<=[가-힣A-Za-z0-9])(?:에서는|에서도|에서|에게|으로는|으로|까지|부터|이나|하고|에는|에도|은|는|이|가|을|를|에|의|로|와|과|도|만)$")
# 하지 말라는 말. 앞말이 말끝을 뗀 할 일이면 !, 이름이면 ?를 붙인다. 두 번 겹치면(하지 않으면 안 된다) 하라는 말이다
_NOT = r"(?:않[가-힣]*|말(?=[\s.!?]|$|고|아|라|며|되|것)[가-힣]*(?:\s?것)?|마(?:세요|십시오|시오|라|십니다)|못\s?(?:하|합|한|해)[가-힣]*|안\s?[되됩된됨돼][가-힣]*|(?:절대\s)?(?:금지|엄금)[가-힣]*|금(?:합|한)[가-힣]*|삼가[가-힣]*|삼갑니다|삼간다)"
_BAN = re.compile(rf"(?:지|기|면|서는)(?:는|도|를|은)?\s*{_NOT}|\s*{_NOT}|\s없이")
_END = re.compile(r"(?:겠습니다|겠어요|겠다|습니다|십시오|십니다|시오|세요|으면서|면서|아야|어야|여야|려고|도록|으면|는다|아서|어서|아요|어요|았다|었다|거나|려면|던|지|고|며|면|서|기|게|자|는|어|아|다|요)$")
_OUT = {"꺼": "끄", "써": "쓰", "떠": "뜨", "켜": "켜", "펴": "펴", "해": "하", "봐": "보", "둬": "두", "줘": "주", "놔": "놓", "와": "오", "워": "우", "춰": "추"}
_VOWEL = re.compile(r"[려겨쳐져텨혀껴]$")
_LIGHT = {"안", "그냥", "바로", "직접", "꼭", "반드시", "절대", "절대로", "그", "이", "것", "수", "있", "없", "일단", "네", "예", "제", "저", "제가", "저는", "내", "내가"}


def _bare(c):
    """끝 글자의 받침 ㄴ, ㄹ, ㅂ을 뗀다. 연다, 열지, 엽니다를 한 말로 보기 위한 것이다."""
    code = (ord(c) - 0xAC00) % 28 if "가" <= c <= "힣" else 0
    return chr(ord(c) - code) if code in (4, 8, 17) else c


def _stem(word):
    """말끝을 뗀 줄기와, 말끝이 있었는가."""
    w, had = word, False
    if re.search(r"[가-힣]니다$", w) and not w.endswith(("습니다", "십니다")) and (ord(w[-3]) - 0xAC00) % 28 == 17:
        w, had = w[:-2], True
    elif re.search(r"[가-힣][다](?:음)?$", w) and len(w) > 1 and (ord(w[-2]) - 0xAC00) % 28 == 4 and not w.endswith("는다"):
        w, had = w[:-1], True
    elif re.search(r"[가-힣](?:게요|까요)$", w) and (ord(w[-3]) - 0xAC00) % 28 == 8:
        w, had = w[:-3] if w[-3] == "을" and len(w) > 3 else w[:-2], True
    elif (m := _END.search(w)) and m.start():
        w, had = w[:m.start()], True
        if w.endswith(("으", "시")) and len(w) > 1:
            w = w[:-1]
    if re.search(r"[가-힣]러$", w) and (ord(w[-2]) - 0xAC00) % 28 == 8:       # 눌러 → 누르
        w, had = w[:-2] + chr(ord(w[-2]) - 8) + "르", True
    elif w[-1] in _OUT and (len(w) > 1 or w[-1] != "와"):
        w, had = w[:-1] + _OUT[w[-1]], had or w[-1] in "꺼써해봐둬줘놔워춰켜펴"
    elif _VOWEL.search(w):
        w, had = w[:-1] + chr(ord(w[-1]) + (ord("리") - ord("려"))), True
    return (w[:-1] + _bare(w[-1]) if had else w), had


NOT = re.compile(_NOT)


def _marked(m):
    return "! " if m[0][0] in "지기면서" else "? "


@lru_cache(4096)
def acts(text):
    """[(낱말들, 할 일, 하지 말라는가)]. ‘장갑을 끼지 않고 만진다’ → [((장갑,), 끼, True), ((), 만지, False)]"""
    s = re.sub(r"^\s*(?:\(?\d{1,2}[.)]|[-•·*])\s*", "", heads.text_of(F.shape(text))).replace("!", ".").replace("?", ".").replace("#", " ")
    s = _BAN.sub(_marked, re.sub(r"(?<![가-힣])안\s+(?=[가-힣]+(?:다|요)(?![가-힣]))(?![되됩된됨돼])([가-힣]+)", r"\1#", s))
    out, near = [], []
    for w in re.findall(r"\d+(?:[.,]\d+)*\s?[^\s\d가-힣!?#]{0,3}[가-힣]{0,2}|[가-힣A-Za-z]*[!?#]|[가-힣A-Za-z]+", s):
        how, w = w[-1] if w[-1] in "!?#" else "", w.rstrip("!?#")
        if not w:                                       # ‘하지 않으면 안 됩니다’처럼 앞의 일에 걸리는 말
            if out and not near:
                out[-1] = (*out[-1][:2], not out[-1][2])
            continue
        if w[0].isdigit():
            near.append(re.sub(r"\s", "", _JOSA.sub("", w)))
            continue
        noun = _JOSA.sub("", w) if len(w) > 1 else w
        if how == "!":
            stem = w[:-1] + _bare(w[-1])
        elif how == "?":                                # 사용 금지 → 사용하
            stem = noun + "하"
        else:
            stem, verb = _stem(w) if noun == w or how else (noun, False)
            if not verb:
                near += [noun] if noun not in _LIGHT else []
                continue
        if stem == "하" and near:                       # 확인을 하지 않는다 → 확인하
            stem = near.pop() + "하"
        if stem in _LIGHT:
            near += [w] if not how and w not in _LIGHT and stem not in ("있", "없") else []      # ‘전기’의 ‘기’는 말끝이 아니다
        else:
            out.append((tuple(near), stem, bool(how)))
            near = []
    if near:
        out.append((tuple(near), "", False))
    return tuple(out)


def same(a, b):
    """두 글이 사실상 같은가. 낱말과 차례, 할 일, 하라는지 말라는지, 값이 모두 같아야 한다."""
    if F.same_key(a) == F.same_key(b):
        return True
    x, y = acts(a), acts(b)
    return bool(x) and x == y and F.amounts(a) == F.amounts(b)


def against(a, b):
    """낱말까지 모두 같은데 한쪽은 하라고 하고 다른 쪽은 하지 말라고 하는가."""
    x, y = acts(a), acts(b)
    return bool(x) and [v[:2] for v in x] == [v[:2] for v in y] and x != y and F.amounts(a) == F.amounts(b)


def crossed(a, b):
    """같은 일을 한쪽은 하라고 하고 다른 쪽은 하지 말라고 할 수 있는가. 넓게 잡는다. 사람에게 물을 때만 쓴다."""
    for near, act, ban in acts(a):
        for near2, act2, ban2 in acts(b):
            if act and act == act2 and ban != ban2:
                x, y = set(near), set(near2)
                if x and y and (x <= y or y <= x or len(x & y) >= 2) or not x and not y and len(act) > 1:
                    return True
    # 할 일을 읽어 내지 못한 글은 글자로 견준다
    if all(act for _, act, _ in (*acts(a), *acts(b))):
        return False
    (x, no), (y, no2) = _letters(a), _letters(b)
    return no != no2 and min(len(x), len(y)) >= 4 and len(x & y) >= .8 * min(len(x), len(y))


@lru_cache(4096)
def _letters(text):
    return frozenset(F.pairs(_BAN.sub(" ", text))), bool(_BAN.search(text))
