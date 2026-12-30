"""언제의 일인지: 문장에 걸린 절 제목, 윗제목, 본문 속 제목(■, [ ], 콜론)을 직원이 답을 고르기 전에 늘 보인다.
제목이 조건인지 알아맞히지 않는다. 담당자가 무엇을 골라도 매뉴얼에 적힌 제목은 지워지지 않는다. 고친 말과 「늘 지키는 일」은 제목 옆에 덧붙을 뿐이다. 제목을 읽는 규칙은 로컬 AI와 같은 파일(local_ai/heads.py)을 쓴다.

담당자가 정한 것은 Sections.whens 에 있다. {절: {"always": True, "text": 고친 말, "lines": {줄: 제목인가}, "says": {문장: 언제}, "drop": [빼기로 한 줄]}}
"""
from functools import lru_cache

from local_ai import heads

from . import facts as F

PREAMBLE = "들어가며"          # 첫 제목 앞에 적힌 글. 매뉴얼 전체에 걸리는 주의일 수 있다
MOST = 120


ALWAYS, WHOLE, OUTER = "늘 지키는 일", "전체 제목: ", "바깥 제목: "


@lru_cache(512)
def _titles(body, marks):
    """{문장: 제목들}. 앱은 ‘가.’ 같은 번호를 뗀 글을 근거로 쓰므로 번호를 뗀 모양으로도 찾는다."""
    known = heads.titles(body, dict(marks))
    return {heads.unmarked(s): names for s, names in known.items()} | known


def _marks(own):
    return tuple(sorted((own.get("lines") or {}).items()))


def _own(section, sections):
    return (getattr(sections, "whens", None) or {}).get(section) or {}


def candidates(section, sentence, sections):
    """어느 제목 아래인지 가릴 수 없는 문장에 걸릴 수 있는 본문 속 제목. 가까운 것이 앞이다."""
    out, top = [], cover(sections)

    def near():
        """가까운 것부터. ‘탱크 안내 > 환기 완료’와 ‘환기 완료’처럼 같은 제목은 하나만 남긴다."""
        found = {}
        for x in reversed(out):
            x = " > ".join([n for n in x.split(" > ") if n != top] or [x])
            found[F.same_key(x.split(" > ")[-1])] = max(found.get(F.same_key(x.split(" > ")[-1]), ""), x, key=len)
        return list(found.values())
    for s, names, head in heads.scan(sections.get(section, ""), _own(section, sections).get("lines")):
        if s == sentence or heads.unmarked(s) == sentence:
            return near()
        if head:
            out.append(" > ".join([*(names or ()), heads.mark(s)[1] if heads.mark(s) else s.strip()]))
        elif names:
            out.append(" > ".join(names))
    return near()


def inner(section, sentence, sections):
    """(본문 속 제목들, 확실한가)"""
    body, own = sections.get(section, ""), _own(section, sections)
    if not body:
        return [], True
    known = _titles(body, _marks(own))
    if not sentence:                                    # 절 전체가 근거다
        return list(dict.fromkeys(n for names in known.values() for n in names or ())), True
    out, sure = [], True
    for s in [sentence] if sentence in known else F.units(sentence):
        names = known[s] if s in known else heads.path(section, s, {section: body})
        names = names[1:] if s not in known and names and names[0] == heads.name_of(section) else names
        if names is None and (said := (own.get("says") or {}).get(s)) is not None:      # 앱이 읽어 낸 제목은 담당자의 답으로 지우지 않는다
            out += [said] if said else [f"앞에 적힌 줄 「{x}」" for x in candidates(section, s, sections)[:1]]
            continue
        if names is None:                               # 확실하지 않아도 보이는 쪽. 담당자에게는 따로 묻는다
            sure = False
            names = candidates(section, s, sections)[:1] or []
        out += names
    return list(dict.fromkeys(out)), sure


def name(key, sections):
    """매뉴얼에 적힌 절 제목. 담당자가 고친 말은 그 뒤에 덧붙는다."""
    text, head = _own(key, sections).get("text", ""), "" if key.strip() == PREAMBLE else heads.name_of(key)      # 등록한 매뉴얼 이름과 같아도 뺄 수 없다. 「정전됐을 때 작업 안내」에는 때가 들어 있다
    return text if not head or F.same_key(head) in F.same_key(text) else f"{head} ({text})" if text else head


def over(section, sentence, sections):
    """(이 문장에 걸린 제목 모두. 바깥 것부터, 확실한가)"""
    top = [name(k, sections) for k in ([*F.frame(sections, section, getattr(sections, "levels", {})), section] if section in sections else [section])]
    more, sure = inner(section, sentence, sections)
    return [n for n in dict.fromkeys([*top, *more]) if n], sure


@lru_cache(64)
def _cover(rows, levels, marks, title):
    class Plain(dict):
        pass
    sections = Plain(rows)
    sections.levels, sections.title, sections.whens = dict(levels), title, {k: {"lines": dict(v)} for k, v in marks}
    above = lambda k: [n for x in [*F.frame(sections, k, sections.levels), k] if (n := name(x, sections))]
    paths = [[*above(k), *names] for k, body in rows for _, names, head in heads.scan(body, dict(dict(marks).get(k, ()))) if not head and names is not None]      # 어느 제목 아래인지 모르는 문장은 빼고 본다
    first = {p[0] if p else "" for p in paths}
    return first.pop() if len(first) == 1 and len({tuple(p) for p in paths}) > 1 else ""


def book(sections):
    """번호 없는 첫 제목이고 나머지 절은 모두 번호가 있으면 문서에 적힌 매뉴얼 이름으로 본다. 언제의 일인지로 미리 채우지 않는다."""
    keys = [k for k in sections if k.strip() != PREAMBLE]
    return keys[0] if len(keys) > 1 and next(iter(sections)) == keys[0] and heads._style(keys[0]) is None and all(heads._style(k) is not None for k in keys[1:]) else ""


def cover(sections):
    """모든 문장에 똑같이 걸리는 가장 바깥 제목이나 문서에 적힌 매뉴얼 이름. 때와 섞이면 때가 묻히므로 뒤에 한 번만 보인다. 이름인지 조건인지 알아맞히지 않으므로 지우지는 않는다."""
    whens = getattr(sections, "whens", None) or {}
    if key := book(sections):
        return heads.name_of(key)
    return _cover(tuple(sections.items()), tuple((getattr(sections, "levels", None) or {}).items()), tuple((k, tuple(sorted(v["lines"].items()))) for k, v in whens.items() if v.get("lines")), getattr(sections, "title", ""))


def time(section, sentence, sections):
    """화면에 보일, 이 문장 하나의 때. 매뉴얼 전체의 제목은 빼되 그것밖에 없으면 그대로 보인다.
    때를 말하는 제목이 안팎으로 겹치면 어긋나 보일 수 있어 문장에 가까운 것을 앞에, 바깥 것을 뒤에 적는다. 지우지는 않는다."""
    names, top, always = over(section, sentence, sections)[0], cover(sections), _own(section, sections).get("always")
    mark = lambda n: f"{n} ({ALWAYS})" if always and n == name(section, sections) else n
    out = [n for n in names if n != top]
    if len(at := [i for i, n in enumerate(out) if heads._OPEN.search(n)]) > 1:
        return f"{' > '.join(map(mark, out[at[-1]:]))} ({OUTER}{' > '.join(map(mark, out[:at[-1]]))})"
    return " > ".join([mark(n) for n in out] or [WHOLE + n for n in names])


def split(text):
    """(가까운 제목, 바깥 제목이 든 뒷말). 바깥 것을 작게 그릴 때 쓴다."""
    near, mark, rest = text.partition(f" ({OUTER}")
    return near, mark[2:] + rest[:-1] if mark else ""


def lasting(section, sentence, sections):
    """담당자가 늘 지키는 일이라고 한 글인가. 첫 제목 앞의 글에 고른 것은 그 안의 소제목 아래까지 걸리지 않는다."""
    return bool(_own(section, sections).get("always")) and (bool(name(section, sections)) or not [n for n in inner(section, sentence, sections)[0] if n != cover(sections)])


def _cited(x, facts):
    if x.get("sentence"):                               # 매뉴얼의 문장을 바로 가리키는 줄(steps.row)
        return [(x["source_section"], x["sentence"])]
    return [(f["source_section"], f["sentence"]) for f in facts if f["id"] in (x.get("facts") or [])] or [(x["source_section"], "")]


def every(x, facts, sections):
    """콘텐츠 한 조각에 걸린 때 모두. 서로 견줄 때 쓴다. 빈 글은 늘 지키는 일이다."""
    return list(dict.fromkeys(w for k, s in _cited(x, facts) for w in [" > ".join(over(k, s, sections)[0]), *([""] if lasting(k, s, sections) else [])]))


def of(x, facts, sections):
    """콘텐츠 한 조각이 언제의 일인지 화면에 보일 글. 근거가 여럿이면 모두. ‘정전됐을 때 > 바로 할 일’"""
    return together([x], facts, sections, False)


def together(xs, facts, sections, whole=True):
    """한 화면에 함께 보일 때. whole: 매뉴얼 전체의 제목을 끝에 한 번 덧붙인다."""
    cited = list(dict.fromkeys(c for x in xs for c in _cited(x, facts)))
    out, top = list(dict.fromkeys(w for k, s in cited if (w := time(k, s, sections)))), cover(sections)
    if len(out) > 1:                                    # 전체 제목은 아래에서 한 번만 적는다
        out = [w for w in out if not whole or not w.startswith(WHOLE)]
    return out + ([WHOLE + top] if whole and top and not any(w.startswith(WHOLE) for w in out) else [])


def open_(x, facts, sections):
    """언제의 일인지 담당자가 아직 정하지 않은 근거. 이런 것이 남아 있으면 검수를 요청할 수 없다. 제목 줄은 묻지 않으므로 여기서도 세지 않는다."""
    only = titles(sections)
    return [s or k for k, s in _cited(x, facts) if not over(k, s, sections)[1] and s not in only.get(k, ()) or untold(k, sections)]


def untold(key, sections):
    """제목 없이 적힌 글이 있는데 언제의 일인지 담당자가 정하지 않은 절. 첫 제목 앞의 글과 매뉴얼 이름 바로 아래의 글이다."""
    if key not in sections or not sections[key] or key.strip() != PREAMBLE and key != book(sections) or _own(key, sections).get("always") or _own(key, sections).get("text"):
        return False
    top, own = cover(sections), _own(key, sections)
    return any(not head and not [n for n in names or () if n != top] for _, names, head in heads.scan(sections[key], own.get("lines")))


def titles(sections):
    """본문에서 제목으로만 쓰인 줄. {절: [줄]}. 번호를 뗀 모양도 넣는다."""
    return {k: list(dict.fromkeys(x for s, _, head in heads.scan(b, _own(k, sections).get("lines")) if head for x in (s, heads.unmarked(s), heads.mark(s)[1] if heads.mark(s) else s))) for k, b in sections.items() if b}


def within(section, sections):
    """{제목 줄: 그 제목을 거느린 본문 속 제목들}. 번호를 뗀 모양으로도 찾는다."""
    top, out = cover(sections), {}
    for s, names, head in heads.scan(sections.get(section, ""), _own(section, sections).get("lines")):
        if head:
            out |= dict.fromkeys((s, heads.unmarked(s)), [n for n in names or () if n != top])
    return out


def unsure(sections):
    """제목인지, 할 일이나 금지를 적은 글인지 모양으로 알 수 없는 줄. {절: [줄]}. 담당자가 정하기 전에는 처리한 것으로 세지 않는다."""
    return {k: list(dict.fromkeys(x for s in heads.unsure(b, _own(k, sections).get("lines")) for x in (s, heads.unmarked(s)))) for k, b in sections.items() if b}


def ask(items, sections):
    """정리 자료를 확정하기 전에 담당자가 정할 것. missing: 정리에서 빠진 줄, torn: 어느 제목 아래인지 가릴 수 없는 문장, untold: 제목이 없는 절"""
    only, open_lines, rows, torn = titles(sections), unsure(sections), [], {}
    for x in F.uncovered(items, sections):
        own = _own(x["section"], sections)
        kind = "" if x["sentence"] in open_lines.get(x["section"], ()) and x["sentence"] not in (own.get("drop") or ()) else "title" if x["sentence"] in only.get(x["section"], ()) else "drop" if x["sentence"] in (own.get("drop") or ()) else ""
        rows.append(x | {"done": kind, "line": next((s for s in map(str.strip, sections[x["section"]].split("\n")) if x["sentence"] in (s, heads.unmarked(s))), "")})      # line: 제목이라고 정할 때 쓸, 번호까지 든 줄 전체
    for f in items:
        for s in F.units(f["sentence"]):
            if (f["source_section"], s) not in torn and f["source_section"] in sections and s not in only.get(f["source_section"], ()) and not inner(f["source_section"], s, sections)[1]:
                torn[f["source_section"], s] = {"section": f["source_section"], "sentence": s, "choices": candidates(f["source_section"], s, sections)[:4]}
    return {"missing": rows, "torn": list(torn.values()), "untold": [k for k in sections if untold(k, sections) and any(f["source_section"] == k for f in items)], "titles": only, "unsure": open_lines}


def clean(raw, sections):
    """화면에서 온 값을 다듬는다. 이 매뉴얼에 없는 절과 줄은 버린다."""
    out = {}
    for k, v in (raw if isinstance(raw, dict) else {}).items():
        if k not in sections or not isinstance(v, dict):
            continue
        body = {x.strip() for x in sections[k].split("\n") if x.strip()} | set(F.units(sections[k]))
        pick = lambda name, kind: {s: x for s, x in (v.get(name) if isinstance(v.get(name), dict) else {}).items() if s in body and type(x) is kind}
        text = " ".join(str(v.get("text") or "").split())[:MOST]
        new = {"always": True} if v.get("always") is True else {"text": text} if text and text != heads.name_of(k) else {}
        new |= {n: x for n, x in (("lines", pick("lines", bool)), ("says", {s: " ".join(x.split())[:MOST] for s, x in pick("says", str).items()}),
                                  ("drop", sorted({s for s in (v.get("drop") if isinstance(v.get("drop"), list) else []) if isinstance(s, str) and s in body}))) if x}
        if new:
            out[k] = new
    return out


def carry(old, new):
    """새 판으로 옮길 것. 절의 제목과 글이 그대로인 것만 옮기고, 나머지는 제목이 그대로 보이는 처음으로 돌린다."""
    return {k: v for k, v in (getattr(old, "whens", None) or {}).items() if k in new and new[k] == old.get(k)}


def told(key, sections):
    """두 판을 견줄 때 쓰는, 이 절과 윗절에 보이는 제목과 담당자가 정한 것."""
    own = _own(key, sections)
    return [name(key, sections), own.get("always", False), own.get("lines") or {}, own.get("says") or {}]


def changed(sections):
    """담당자가 바꾼 것. 검수자에게 따로 보인다. [{key, always, text, lines, says, drop}]"""
    return [{"key": k, "always": bool(v.get("always")), "text": v.get("text", ""), "lines": v.get("lines") or {}, "says": v.get("says") or {}, "drop": v.get("drop") or []}
            for k in sections if (v := _own(k, sections))]
