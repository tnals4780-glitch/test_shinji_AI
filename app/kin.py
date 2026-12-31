"""같은 물건이나 일을 다루는 다른 곳. 찾은 글만 보면 때가 다른 글(「기계가 도는 동안」)을 놓친다.
두 글이 반대인지는 가리지 않는다. 같은 매뉴얼에서 그 물건의 이름이 나오는 줄이면 모두 알리고, 하지 말라는 말은 보이는 차례를 정하는 데만 쓴다."""
import re
from functools import lru_cache

from . import acts as A
from . import facts as F
from . import truth
from . import whens as W

SIDE = 12           # 검수자에게 한 근거마다 나란히 보일 줄의 수. 넘으면 몇 줄이 더 있는지 적는다
FULL = 3            # 원문을 바로 펼칠 절의 수. 넘는 절은 제목과 수를 보인다
_PLAIN = {"언제", "무엇", "무얼", "뭐", "뭘", "어디", "어떻게", "어떤", "어느", "누구", "누가", "얼마", "얼마나", "왜", "며칠", "몇", "때", "경우", "동안", "다음", "전", "뒤", "후", "안", "밖", "위", "아래", "옆", "앞", "날", "일", "곳", "쪽",
          "중", "사이", "매뉴얼", "지금", "오늘", "먼저", "다시", "모두", "모든", "각", "해", "건", "되나", "하나", "하나요", "되나요", "한", "두", "세", "네", "나", "우리", "이번", "내용", "아래로", "위로", "까지", "부터", "또는", "및", "그리고"}


@lru_cache(20000)
def _words(text):
    return tuple(dict.fromkeys(A._JOSA.sub("", w) if len(w) > 1 else w for w in re.findall(r"[가-힣]+|[A-Za-z]+", text)))


@lru_cache(20000)
def things(text):
    """글에 나온 물건 이름. 할 일(말끝이 있는 말)과 묻는 말은 뺀다."""
    return tuple(dict.fromkeys(w for near, _, _ in A.acts(text) for w in near if w not in _PLAIN and not w[0].isdigit()))


def meets(thing, text):
    """덮개 = 칼날덮개. 한 글자 이름은 똑같을 때만."""
    return any(thing == w or len(thing) > 1 and thing in w or len(w) > 1 and w not in _PLAIN and thing.endswith(w) for w in _words(text))


@lru_cache(20000)
def _root(w):
    """‘열어(도 되나요)’의 열어처럼 활용한 꼴에서 있을 수 있는 줄기들. 잠가 → 잠그, 눌러 → 누르, 버려 → 버리"""
    c, out = w[-1], {w}
    if c in "어아여" and len(w) > 1:
        out = {w[:-1]}
    elif c == "러" and len(w) > 1 and (ord(w[-2]) - 0xAC00) % 28 == 8:
        out = {w[:-2] + chr(ord(w[-2]) - 8) + "르"}
    elif c in A._OUT:
        out.add(w[:-1] + A._OUT[c])
    elif A._VOWEL.search("." + w):
        out.add(w[:-1] + chr(ord(c) + (ord("리") - ord("려"))))
    elif (ord(c) - 0xAC00) % 28 == 0 and (ord(c) - 0xAC00) // 28 % 21 in (0, 4):      # 으가 빠진 꼴. 그런 말이 없으면(들어가 → 들어그) 어느 문장과도 맞지 않아 해가 없다
        out.add(w[:-1] + chr(ord(c) + (18 - (ord(c) - 0xAC00) // 28 % 21) * 28))
    return out


def _does(text):
    """할 일의 줄기. ‘열어도’, ‘연다’, ‘열지’가 모두 한 말이 되게 한다. ㄹ, ㅅ처럼 활용에서 빠지는 받침은 떼고 견준다."""
    out = {act for _, act, _ in A.acts(text) if act}
    for w in re.findall(r"[가-힣]+", text):
        w = re.sub(r"(?:도|서|야|요)$", "", w)
        if len(w) > 1 and w[-1] in "어아여":
            out.add(w[:-1])
    for w in re.findall(r"([가-힣]+)도\s*(?:되|돼|됩|괜찮|좋)", text):
        out |= _root(w)
    for w in re.findall(r"([가-힣]+)\s수\s*(?:있|없)", text):
        out.add(w[:-1] if w[-1] == "을" else w)
    return {_same(w) for w in out if w} - _NONE


_NONE = {"", "하", "되", "되나", "하나", "돼", "있나", "없나"}


def _same(w):
    return w[:-1] + (chr(ord(w[-1]) - 19) if (ord(w[-1]) - 0xAC00) % 28 == 19 else A._bare(w[-1]))


def bans(text, lead="", heads=()):
    return any(A._BAN.search(x) for x in (text, lead, *heads) if x)


def _table(passages, i):
    """[(줄, 이끄는 말)]"""
    under = passages[i].get("under") or {}
    return [(s, next((v for k, v in under.items() if k in s), "")) for s in F.rows(passages[i]["body"])]


def when(p, sentence):
    """본문 속 제목(■, [ ])으로 적힌 때. 절 제목은 따로 보이고, 매뉴얼 전체의 제목은 때를 묻히게 하므로 뺀다."""
    whole = p.get("whole")
    return [n for n in W.inner(p["section"], sentence, whole)[0] if n != W.cover(whole)] if whole is not None and p["section"] in whole else []


def _asked(question, passages, own):
    """질문에 나온 말 가운데 이 매뉴얼에서 물건 이름으로 쓰인 것."""
    named = {t for i in own for s in (passages[i]["section"], *F.rows(passages[i]["body"])) for t in things(s)}
    return [w for w in _words(question) if w not in _PLAIN and w not in A._LIGHT and any(w == t or len(w) > 1 and w in t or len(t) > 1 and w.endswith(t) for t in named)]


def _bare(question):
    return re.sub(r"\d[\d.,]*\s?\S*", " ", question)


_IF = re.compile(r"[가-힣]+(?:지\s*않으|으)?면(?![가-힣])(?!\s*안\s?[되됩된됨돼])|[가-힣]+지\s않은(?=\s)")      # 조건과 꾸미는 말. 시키는 일이 아니다


def varies(passages, question, blocks):
    """물은 일을 하라는 글과 하지 말라는 글이 때에 따라 갈리면 그 줄들. 하지 말라는 쪽이 먼저다. [{"index", "sentence", "when", "ban"}]
    물건과 할 일이 모두 같아야 한다. ‘넘게 쏟으면 손대지 말고’처럼 다른 일을 하지 말라는 글은 갈리는 것이 아니다."""
    told, best = _does(question), {}
    for book in dict.fromkeys([passages[b["index"]]["manual_id"] for b in blocks] or [p["manual_id"] for p in passages]):
        own = [i for i, p in enumerate(passages) if p["manual_id"] == book]
        ask, rows = _asked(_bare(question), passages, own), []
        for i in own:
            p = passages[i]
            only = W.titles({p["section"]: p["body"]}).get(p["section"], ())
            for s, lead in _table(passages, i):
                if s in only or not (hits := sum(meets(t, s) or bool(lead) and meets(t, lead) for t in ask)):
                    continue
                at = W.time(p["section"], s, p["whole"]) if p.get("whole") is not None and p["section"] in p["whole"] else p["section"]
                over = bans("", lead, (*p.get("heads", ()), p["section"], *when(p, s)))
                rows.append((hits, {_same(act): over or no for _, act, no in A.acts(_IF.sub(" ", s)) if act}, {"index": i, "sentence": s, "when": at, "if": truth.conditions(s)}))
        found = set().union(*(_does(s["sentence"]) for b in blocks if b["index"] in own for s in b["lines"] if s["mark"]))
        for does in (told, found - told):               # 물은 일이 먼저다. 들어가도 되냐고 물었는데 ‘내려가지 않는다’로 적혀 있으면 찾은 글의 할 일로 본다
            for act in sorted(does - _NONE):
                same = [(h, x | {"ban": acts[act]}) for h, acts, x in rows if act in acts]
                most = max((h for h, _ in same), default=0)
                no, yes = ([x for h, x in same if h == most and x["ban"] == b][:FULL] for b in (True, False))
                if no and yes and {(x["when"], *x["if"]) for x in no} != {(x["when"], *x["if"]) for x in yes}:      # 때가 절 제목이 아니라 문장 속에 적혀 있어도 본다
                    best.setdefault(most, no + yes)
            if best:
                break
    return best[max(best)] if best else []


def find(passages, question, blocks):
    """blocks: 찾은 절(엔진과 originals 의 모양). 같은 매뉴얼에서 같은 물건을 다루는데 화면에 없는 줄.
    [{"index", "lines": [줄], "words": [물건], "ban", "close", "act"}] act: 할 일까지 같은가, close: 찾은 일과 할 일까지 같은 하지 말라는 글. 차례만 바꾼다"""
    out, seen = [], {(b["index"], s["sentence"]) for b in blocks for s in b["lines"]}
    asked_does, question = _does(question), _bare(question)
    books = list(dict.fromkeys([passages[b["index"]]["manual_id"] for b in blocks] or [p["manual_id"] for p in passages]))      # 찾은 절이 없으면 책장 전체에서 그 이름이 나오는 곳을 알린다
    asks = {m: _asked(question, passages, [i for i, p in enumerate(passages) if p["manual_id"] == m]) for m in books}
    for book in books:
        if not asks[book] and any(asks.values()):      # 물은 물건이 없는 매뉴얼. ‘확인’ 같은 말만 겹쳐 딸려 온 것이라, 배전반을 물었는데 화물차 금지 사항이 맨 위에 오게 된다
            continue
        own = [i for i, p in enumerate(passages) if p["manual_id"] == book]
        tables = {i: _table(passages, i) for i in own}
        found = [s["sentence"] for b in blocks if b["index"] in tables for s in b["lines"] if s["mark"]]
        ask = asks[book]
        have = [t for s in found for t in things(s)]
        does = asked_does.union(*(_does(s) for s in found))
        first = ask or have
        for i in own:
            p, lines, words, ban, close, act = passages[i], [], set(), False, False, False
            heads = [*p.get("heads", ()), p["section"]]
            for s, lead in tables[i]:
                if (i, s) in seen:
                    continue
                hit = [t for t in first if meets(t, s) or lead and meets(t, lead)]
                same = bool(does & _does(s))
                if not hit and same:                    # 묻지 않은 물건은 찾은 글과 할 일까지 같을 때만
                    hit = [t for t in have if meets(t, s)]
                if hit:
                    no = bans(s, lead, (*heads, *when(p, s)))
                    lines.append(s)
                    words.update(hit)
                    ban, close, act = ban or no, close or no and same, act or same
            if not lines and not any(b["index"] == i for b in blocks) and (hit := [t for t in first if any(meets(t, h) for h in heads)]):      # 제목에만 물건 이름이 있는 절
                lines, words = [s for s, _ in tables[i]], set(hit)
                ban = any(bans(s, lead, heads) for s, lead in tables[i])
                close = any(bans(s, lead, heads) and does & _does(s) for s, lead in tables[i])
                act = any(does & _does(s) for s, _ in tables[i])
            if lines:
                out.append({"index": i, "lines": lines, "words": sorted(words), "ban": ban, "close": bool(close), "act": act})
    return sorted(out, key=lambda x: (not x["close"], not blocks and not x["act"], not x["ban"], -len(x["words"]), x["index"]))


def beside(kind, content, facts, sections, asked=()):
    """만든 글의 근거와 같은 물건을 다루는 다른 때의 문장. 묻지 않고 검수자에게 나란히 보인다. asked: 이미 하나씩 묻는 글
    [{"names": [어느 문제나 장면], "sentence", "when", "words", "rows": [{"sentence", "when", "ban"}], "over": [다 못 보인 줄 수]}] ban: 한쪽만 하지 말라는 글"""
    from .content import parts, path_name
    where, by, low = {}, {f["id"]: f for f in facts}, F.under(sections)
    only = W.titles(sections)
    lines = [(k, s, W.time(k, s, sections), low.get(k, {}).get(s, "")) for k, b in sections.items() for s in F.sentences(b) if s not in only.get(k, ())]
    for path, x in parts(kind, content):
        for i in x.get("facts") or []:
            if i in by:
                where.setdefault((by[i]["source_section"], by[i]["sentence"]), []).append(path_name(path))
    out = []
    for (k, s), names in where.items():
        time, mine, no = W.time(k, s, sections), things(s), bans(s, low.get(k, {}).get(s, ""))
        rows = []
        for k2, s2, time2, lead in lines:
            if time2 == time and k2 == k or s2 == s and k2 == k or any(s2[:120] in t for t in asked):
                continue
            if words := [t for t in mine if meets(t, s2) or meets(t, time2) or lead and meets(t, lead)]:      # 제목에만 이름이 있는 절도
                rows.append({"sentence": s2, "lead": lead, "when": time2, "ban": bans(s2, lead) != no, "words": words, "same": bool(_does(s) & _does(s2))})
        if rows:
            rows.sort(key=lambda x: (not x["ban"], not x["same"], -len(x["words"])))
            out.append({"names": list(dict.fromkeys(names)), "sentence": s, "when": time, "words": list(dict.fromkeys(w for x in rows for w in x["words"])), "rows": (kept := [x for b in (True, False) for x in [r for r in rows if r["ban"] == b][:SIDE]]),
                        "over": [sum(r["ban"] == b for r in rows) - sum(r["ban"] == b for r in kept) for b in (False, True)]})
    return sorted(out, key=lambda x: not x["rows"][0]["ban"])
