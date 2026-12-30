"""직원에게 보이는 모든 글 칸의 목록과, 칸마다 매뉴얼과 어떻게 견주는지.
콘텐츠의 모양(content.SHAPE)에 글 칸이 새로 생기면 여기에도 적어야 한다. 빠지면 시험이 실패하고, 실행 중에는 가장 엄한 규칙으로 본다."""
import re
from functools import lru_cache

from . import acts as A
from . import facts as F
from . import whens as W

RULE, SCENE, LURE, TALK, GUIDE, FREE = "맞는 말", "꾸민 상황", "틀린 말", "인물의 말", "설명하는 말", "글 아님"
HOW = {RULE: "근거와 수, 단위, 하라는지 말라는지가 다르면 공개를 막는다",
       SCENE: "지어낸 상황이나 대사다. 근거와 같은 단위로 다른 수를 말하거나 반대로 읽히면 사람이 하나씩 확인해야 공개된다",
       LURE: "일부러 틀리게 쓴 글이다. 근거에도 그 틀린 답에도 없는 다른 수를 말하거나, 틀린 답의 결과로 매뉴얼과 반대인 일을 시키면 사람이 하나씩 확인해야 공개된다",
       TALK: "인물이 하는 말이라 일부러 틀리게 쓸 수 있다. 근거와 다른 수를 말하거나 반대로 시키면 그 줄과 근거를 나란히 놓고 사람이 확인해야 공개된다. 말하는 사람이 설명(해설)이면 GUIDE 로 본다",
       GUIDE: "직원에게 직접 알려 주는 말이다. 근거와 다른 수를 말하거나 반대로 시키면 공개를 막는다",
       FREE: "고르는 값이거나 앱이 쓰는 이름이다"}
# 옳은 답과 틀린 답에 함께 쓰는 칸은 둘 다 적는다. 앞의 것이 옳은 쪽이다
_BASIS = {"source_section": FREE, "facts": FREE, "photo/key": FREE, "photo/what": FREE, "photo/ask": RULE}
_ROUND = {"play": FREE, "when": SCENE, "place": SCENE, "scene": FREE, "order/speaker": FREE, "order/line": TALK, "labels/*": SCENE, "question": SCENE,
          "good/image": FREE, "good/title": RULE, "good/text": RULE,
          **{f"items/{k}": v for k, v in {"id": FREE, "spot": FREE, "name": (RULE, LURE), "text": (RULE, LURE), "harm": LURE, **_BASIS}.items()},
          **{f"clues/{k}": v for k, v in {"id": FREE, "spot": FREE, "name": RULE, "detail": SCENE, "card": RULE, **_BASIS}.items()},
          "pushes/speaker": FREE, "pushes/line": TALK, "pushes/answers/clue": FREE, "pushes/answers/reply": RULE, "pushes/comeback": SCENE,
          "actions/spot": FREE, "actions/name": (RULE, LURE), "actions/detail": (SCENE, LURE), "actions/button": (RULE, LURE), "actions/choice": FREE,
          **{f"choices/{k}": v for k, v in {"id": FREE, "text": (RULE, LURE), "result/image": FREE, "result/title": (RULE, LURE), "result/text": (RULE, LURE), "result/effect": FREE,
                                            "result/sound_word": (RULE, LURE), "harm": LURE, **_BASIS}.items()}}
FIELDS = {"quiz": {"summary": RULE, "questions/prompt": SCENE, "questions/choices": (RULE, LURE), "questions/explanation": RULE, **{f"questions/{k}": v for k, v in _BASIS.items()}},
          "video": {"title": RULE, "scenes/caption": RULE, "scenes/narration": RULE, "scenes/image": FREE, **{f"scenes/{k}": v for k, v in _BASIS.items()}},
          "game": {"source/manual_title": FREE, "source/departments": FREE, "source/content_sha256": FREE, "title": RULE, "tagline": SCENE, "cover": FREE,
                   "intro/image": FREE, "intro/caption": SCENE, "intro/speaker": FREE, "intro/line": TALK, **{f"rounds/{k}": v for k, v in _ROUND.items()},
                   "lesson/title": RULE, "lesson/steps": RULE, **{f"lesson/rules/{k}": v for k, v in {"text": RULE, **_BASIS}.items()}}}


# ---- 수 --------------------------------------------------------------------
_ONE = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10, "스무": 20}
_COUNT = r"번|개|명|시간|시|장|대|칸|줄|단계|층|배|걸음|바퀴|방울|사람|달"
_SMALL, _TEN = dict(zip("일이삼사오육칠팔구", range(1, 10))), {"십": 10, "백": 100, "천": 1000}
_SAME = {"°C": "도", "퍼센트": "%", "프로": "%", "미터": "m", "센티미터": "cm", "밀리미터": "mm", "킬로그램": "kg", "리터": "L", "l": "L", "회": "번"}
_WORDS = re.compile(rf"(?<!다시 )(?<![가-힣])({'|'.join(_ONE)}) ?({_COUNT})(?!에 |만 더|\s?더\b| 돌아보)")
_SINO = re.compile(r"(?<![가-힣])((?=[일이삼사오육칠팔구]*[십백천])[일이삼사오육칠팔구십백천]+) ?(도|분|초|퍼센트|프로|미터|센티미터|밀리미터|킬로그램|리터)(?!전|량)")
_NAMED = re.compile(r"(?<![0-9.,])([0-9]+) ?호(?!흡|출|스)")          # 2호기처럼 이름에 붙은 번호
_NOT_THIS = re.compile(r"\d+단계 가운데 [\d~, ]+단계만|[^\s,.‘’“”\"']+[이가] 아니(?:라|고)|[^\s,.‘’“”\"']+(?:이|가) 아닌")      # ‘20도가 아니라 -20도’의 앞쪽은 틀렸다고 알려 주는 값이다


def _sino(m):
    total = part = 0
    for c in m[1]:
        if c in _TEN:
            total, part = total + (part or 1) * _TEN[c], 0
        else:
            part = _SMALL[c]
    return f"{total + part}{m[2]}"


def digits(text):
    """말로 적은 수를 숫자로. ‘영하 20도’는 ‘-20도’, ‘세 번’은 ‘3번’, ‘삼십 초’는 ‘30초’"""
    s = re.sub(r"(?:영하|마이너스)\s?(?=[0-9일이삼사오육칠팔구십])", " -", re.sub(r"(?:영상|플러스)\s(?=[0-9일이삼사오육칠팔구십])", " ", text))
    return _WORDS.sub(lambda m: f"{_ONE[m[1]]}{m[2]}", re.sub(r"(?<=-)([일이삼사오육칠팔구십백천]+) ?(도)", _sino, _SINO.sub(_sino, s)))


@lru_cache(8192)
def values(text):
    """{(부호, 수, 단위)}. ‘영하 20도’는 ‘-20℃’와, ‘세 번’은 ‘3회’와, ‘삼십 초’는 ‘30초’와 같다."""
    s = digits(text)
    named, s = set(_NAMED.findall(s)), _NAMED.sub(" ", s)
    return frozenset({("", n, "호") for n in named} | {(a.strip("+"), re.sub(r"(\.\d*?)0+$", r"\1", n).rstrip(".") if "." in n else n, _SAME.get(u, u)) for a, n, u in F.amounts(s)})


_show = lambda xs: ", ".join(sorted(f"{a}{n}{u}" for a, n, u in xs))
_in = lambda x, have: any(x[:2] == y[:2] and (x[2] == y[2] or not x[2] or not y[2]) for y in have)


def off(text, base):
    """(근거에 없는 수, 그 가운데 근거가 다른 수를 말하는 것). 단위를 적지 않은 수는 근거의 어느 수와도 견준다."""
    have = values(base)
    odd = {x for x in values(_NOT_THIS.sub(" ", text)) if not _in(x, have)}
    return odd, {x for x in odd if any(x[2] == y[2] or not x[2] and y[2] != "호" for y in have)}


def apart(a, b):
    """나란히 보이는 두 글이 같은 단위로 겹치지 않는 수를 말하는가."""
    x, y = values(_NOT_THIS.sub(" ", a)), values(_NOT_THIS.sub(" ", b))
    return any((mine := {v for v in x if v[2] == u}) and (other := {v for v in y if v[2] == u}) and not mine & other for u in {v[2] for v in x})


# ---- 하라는 말과 하지 말라는 말 -----------------------------------------------
# ‘열면 다칩니다’, ‘벗는 실수’, ‘만질까요?’는 하라는 말이 아니다
_ASIDE = re.compile(rf"[가-힣]+(?:으면|면|려면|려고|다가)(?!\s*{A._NOT}|\s*안\s)(?=[\s,.]|$)|[가-힣]+(?:는|은|ㄴ|던|을|ㄹ)\s(?:것|일|실수|행동|사람|때|동안|순간|중|경우|채로?|곳|이유|까닭|전|뒤|후|방법)(?=[은는이가을를에도의로만,.\s]|$)|[^.!?\n“”\"]*\?")

_MAY = re.compile(r"([가-힣])도 (?:됩니다|된다|돼요?|되[가-힣]*|괜찮[가-힣]*|좋[가-힣]*)")      # 해도 된다는 말은 하라는 쪽으로 본다


_NAME = re.compile(r"「[^」]*」(?:의 일:?|에서|에는|에)?")      # 절 이름 「자르기」는 자르라는 말이 아니다


def _acts(text):
    out = []
    for near, act, ban in A.acts(_ASIDE.sub(" ", _MAY.sub(r"\1", _NOT_THIS.sub(" ", _NAME.sub(" ", text))))):
        if not act and near:                            # ‘보호안경 착용’은 착용하라는 말이다
            near, act = near[:-1], near[-1] + "하"
        if act:
            out.append((set(near), act, ban))
    return out


def flipped(a, b, close=False):
    """a 가 b 에서 하라는 일을 하지 말라고 하거나 그 반대인가. 같은 쪽으로 말한 곳이 하나라도 있으면 아니다. close: 바로 곁에 보이는 글이라 ‘무엇을’을 어느 쪽에서 빼고 말했어도 견준다."""
    turn = False
    for x, act, ban in _acts(a):
        ways = {ban2 for y, act2, ban2 in _acts(b) if act == act2 and ((x <= y or y <= x or len(x & y) > 1) if x and y else close or not x and len(act) > 1)}
        if ban in ways:
            return False
        turn = turn or bool(ways)
    return turn


def _along(a, b):
    """a 가 b 에 적힌 일을 같은 쪽(하라거나 하지 말라거나)으로 말하는가."""
    return any(act == act2 and ban == ban2 and (x <= y or y <= x or len(x & y) > 1) for x, act, ban in _acts(a) for y, act2, ban2 in _acts(b))


# ---- 칸 훑기 ----------------------------------------------------------------
def rule(kind, path):
    """이 자리의 칸을 보는 법. 목록에 없는 칸은 맞는 말로 보고 가장 엄하게 견준다."""
    key = re.sub(r"/\d+", "", path)
    return FIELDS[kind].get(key) or (FIELDS[kind].get("rounds/labels/*") if key.startswith("rounds/labels/") else None) or RULE


def _all(value, path=""):
    """모든 글. content.walk 가 건너뛰는 사진 글과 표지판까지 본다."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _all(v, f"{path}/{k}" if path else k)
    elif isinstance(value, list):
        for n, v in enumerate(value):
            yield from _all(v, f"{path}/{n}")
    elif isinstance(value, str):
        yield path, value


def voice(content, path):
    """말하는 사람이 등장인물이 아니라 설명(해설)인가."""
    x = content
    for k in path.split("/")[:-1]:
        x = x[int(k)] if isinstance(x, list) else x[k]
    return GUIDE if x.get("speaker") == "narration" else TALK


def _tells(s):
    """결과를 그리는 지난 일(‘덮개를 열었습니다’, ‘열려 있다’)이 아니라 무엇을 하라고 알려 주는 말로 끝나는가."""
    m = re.search(r"([가-힣])(?:습니다|다|어요)[.!”’\"]*$", s)
    past = m and (ord(m[1]) - 0xAC00) % 28 == 20
    return not past and bool(re.search(r"(?:요|다|오|것|음|기)[.!”’\"]*$", s))


def _side(kind, content, path, turned):
    """이 글이 옳은 쪽에 있는가."""
    p = path.split("/")
    if kind == "quiz":
        q = content["questions"][int(p[1])]
        return (int(p[3]) == q["correct_index"]) and int(p[1]) not in turned
    r = content["rounds"][int(p[1])]
    x = r[p[2]][int(p[3])]
    if p[2] == "items":
        return not x.get("wrong")
    if p[2] == "actions":
        x = next((c for c in r["choices"] if c["id"] == x["choice"]), {})
    return bool(x.get("correct")) and int(p[1]) not in turned


def look(kind, content, facts, sections, turned=()):
    """([(자리, 까닭)] 공개를 막을 것, [(묶음, 자리, 글, 까닭[, 나란히 볼 근거 (절, 문장)들])] 사람에게 물을 것). turned: 하지 말라는 일을 고르는 문제의 번호. 그 문제의 정답은 일부러 틀린 말이다"""
    from .content import BLANK, evidence, parts
    from .truth import conditions
    pieces, stop, ask = dict(parts(kind, content)), [], []
    blank = lambda s: not s.strip() or BLANK in s
    title = getattr(sections, "title", "")

    every = [s for b in sections.values() for s in F.sentences(b)]

    def turned_over(text, said, where):
        """문장마다 본다. 앞 문장이 맞다고 뒤 문장까지 맞는 것은 아니다. 제목, 요약, 마무리는 근거로 달지 않은 문장도 말할 수 있어 매뉴얼 전체와 견준다."""
        said = said if where else "\n".join([said, *every])
        return any(flipped(s, said) for s in F.units(text) or [text])

    def timed(text):
        """근거와 반대로 들리는 문장마다, 매뉴얼에 그렇게 적힌 다른 때가 있고 그 때를 글에 함께 적었는가."""
        for s in F.units(text) or [text]:
            if flipped(s, proof("")[1]):
                same = [n for k, b in sections.items() for t in F.sentences(b) if _along(s, t) for n in (*W.over(k, t, sections)[0], *conditions(t))]
                if not any(len(F.same_key(n)) > 1 and F.same_key(n) in F.same_key(s) for n in same):
                    return False
        return True

    def rivals(text, where, unit=()):
        """이 글과 나란히 놓고 볼 근거 문장 [(절, 문장)]. 반대로 말하는 것, 없으면 같은 단위의 수를 적은 것."""
        mine = [pieces[where]] if where in pieces else [x for p, x in pieces.items() if not where or p.startswith(where + "/")]
        rows = list(dict.fromkeys(c for x in mine for k, s in W._cited(x, facts) for c in ([(k, s)] if s else [(k, t) for t in F.sentences(sections.get(k, ""))])))
        near = [c for c in rows if any(flipped(s, c[1]) for s in F.units(text) or [text])] or [c for c in rows if any(v[2] in unit for v in values(c[1]))]
        return tuple((near or rows)[:3])

    @lru_cache(None)
    def proof(where):
        """(견줄 글 전부, 근거 문장). 조각이면 그 근거, 현장이면 그 현장의 근거 모두, 그 밖에는 콘텐츠의 근거 모두."""
        mine = [pieces[where]] if where in pieces else [x for p, x in pieces.items() if p.startswith(where + "/")] if where else list(pieces.values())
        got = [evidence(x, facts, sections) for x in mine]
        above = [n for x in mine for c in W._cited(x, facts) for n in W.over(*c, sections)[0]]
        rest = [] if where else [s for k, b in sections.items() for s in (k, b)]      # 제목, 요약, 마무리는 매뉴얼 전체를 말하는 글이라 근거로 달지 않은 문장의 수도 쓸 수 있다
        return "\n".join(dict.fromkeys([s for e in got for s in (e["text"], e["lead"], e["section"], *e["when"])] + above + [title] + rest)), "\n".join(dict.fromkeys(e["text"] for e in got))

    def home(path):
        p = path.split("/")
        for n in (4, 2):
            if (where := "/".join(p[:n])) in pieces:
                return where
        return "/".join(p[:2]) if kind == "game" and p[0] == "rounds" else ""

    def group(path):
        p = path.split("/")
        return "/".join(p[:2]) if p[0] in ("rounds", "questions", "scenes") else ""

    for path, text in _all(content):
        how = rule(kind, path)
        if how is FREE or how == FREE or blank(text):
            continue
        if isinstance(how, tuple):
            how = how[0] if _side(kind, content, path, turned) else how[1]
        base, said = proof(home(path))
        if how == TALK:
            how = voice(content, path)
        if how in (TALK, GUIDE):
            own = "" if how == GUIDE or path.endswith("order/line") else " ".join(c["text"] for r in ([content["rounds"][int(path.split("/")[1])]] if path.startswith("rounds") else content["rounds"]) for c in r.get("choices") or [])
            odd, against = off(text, f"{base}\n{own}")
            turn = any(flipped(s, said) for s in F.units(text) or [text])
            lines = rivals(text, home(path), {v[2] for v in against or odd})
            if how == GUIDE and (against or turn and not timed(text)):
                stop.append((path, (f"설명하는 글이 매뉴얼과 다른 수를 말합니다({_show(against)})." if against else "설명하는 글이 근거와 반대로 말합니다.") + f" 근거는 ‘{' '.join(s for _, s in lines)[:120]}’입니다. 매뉴얼대로 고쳐 주세요. 다른 때의 일이면 그 때를 함께 적고, 일부러 틀리게 말하는 장면이면 말하는 사람을 등장인물로 바꿔 주세요."))
            elif against or turn:
                ask.append((group(path), path, text, f"매뉴얼의 값과 다른 수({_show(against)})를 말합니다." if against else "근거 문장과 반대로 말합니다.", lines))
            elif how == GUIDE and (bad := {v for v in odd if v[2]}):
                ask.append((group(path), path, text, f"설명하는 글에 매뉴얼에 없는 수({_show(bad)})가 있습니다.", lines))
            continue
        if how == LURE:                                 # 틀린 답 자체의 수는 답 확인에서 사람이 본다
            p = path.split("/")
            if p[-1] in ("text", "name") and p[2] in ("choices", "items") and len(p) == 5 or kind == "quiz":
                continue
            near = [content["rounds"][int(p[1])]] if p[0] == "rounds" else content["rounds"]
            own = pieces.get(home(path), {}).get("text", "") or " ".join(c["text"] for r in near for c in r.get("choices") or [])
            if bad := off(text, f"{base}\n{own}")[1]:
                ask.append((group(path), path, text, f"매뉴얼에도 틀린 답에도 없는 수({_show(bad)})가 있습니다."))
            elif any(_tells(s) and flipped(s, said) for s in F.units(text) or [text]):
                ask.append((group(path), path, text, "틀린 답의 결과나 이름이 매뉴얼과 반대인 일을 시키는 말로 읽힐 수 있습니다.", rivals(text, home(path))))
            continue
        odd, against = off(text, base)
        if how == RULE:
            if bad := {x for x in odd | against if x[2] != "호" and (x[2] or x in against)}:
                stop.append((path, f"근거 문장에 없는 수입니다({_show(bad)}). 매뉴얼에 적힌 값과 단위로 고치거나, 그 값이 적힌 문장을 근거로 골라 주세요."))
            elif turned_over(text, said, home(path)):
                stop.append((path, f"근거 문장과 반대로 말합니다. 근거는 ‘{said[:80]}’입니다. 하라는지 하지 말라는지 맞춰 주세요."))
            elif odd:                                   # 2호기 같은 이름 번호와, 근거에 아무 수도 없을 때의 단위 없는 수
                ask.append((group(path), path, text, f"매뉴얼에 없는 번호나 수({_show(odd)})가 있습니다."))
        elif against:
            ask.append((group(path), path, text, f"매뉴얼의 값과 다른 수({_show(against)})가 있습니다.", rivals(text, home(path), {v[2] for v in against})))
        elif any(flipped(s, said) for s in F.units(text) or [text]):      # 다른 절에 같은 말이 있어도 이 콘텐츠의 근거와 반대이면 묻는다
            ask.append((group(path), path, text, "근거 문장과 반대로 읽힐 수 있습니다.", rivals(text, home(path))))

    def side(a, b, x, y, hard):
        """곁에 함께 보이는 두 글."""
        if blank(x) or blank(y) or any(p == a for p, _ in stop):
            return
        if why := "수나 단위가 서로 다릅니다" if apart(x, y) else "한쪽은 하라고 하고 다른 쪽은 하지 말라고 합니다" if flipped(x, y, hard) else "":
            if hard:
                stop.append((a, f"같은 장면의 두 글이 어긋납니다. {why}(‘{x[:60]}’, ‘{y[:60]}’). 하나로 맞춰 주세요."))
            else:
                ask.append((group(a), a, x, f"함께 보이는 글 ‘{y[:80]}’과 {why}."))
    for n, s in enumerate(content.get("scenes") or []):
        side(f"scenes/{n}/caption", f"scenes/{n}/narration", s.get("caption", ""), s["narration"], True)
        side(f"scenes/{n}/photo/ask", f"scenes/{n}/narration", (s.get("photo") or {}).get("ask", ""), s["narration"], True)
    for n, q in enumerate(content.get("questions") or []):
        if n not in turned:
            side(f"questions/{n}/explanation", "", q.get("explanation", ""), q["choices"][q["correct_index"]], False)
    for n, r in enumerate(content.get("rounds") or []):
        for j, c in enumerate(r.get("clues") or []):
            side(f"rounds/{n}/clues/{j}/name", "", c["name"], c["card"], True)
            side(f"rounds/{n}/clues/{j}/detail", "", c["detail"], c["card"], False)
        cards = {c["id"]: c["card"] for c in r.get("clues") or []}
        for j, p in enumerate(r.get("pushes") or []):
            for k, a in enumerate(p["answers"]):
                side(f"rounds/{n}/pushes/{j}/answers/{k}/reply", "", a["reply"], cards.get(a["clue"], ""), False)
        for j, c in enumerate(r.get("choices") or []):
            if c["correct"] and n not in turned:
                for k in ("title", "text"):
                    side(f"rounds/{n}/choices/{j}/result/{k}", "", c["result"][k], c["text"], False)
    return stop, list(dict.fromkeys(ask))
