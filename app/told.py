"""직원에게 매뉴얼 글을 보일 때 언제의 일인지를 붙이는 한 곳. 매뉴얼 글이 든 응답은 모두 여기의 함수로 만든다(tests/retest.py 의 test_titled 가 지킨다).
때는 초안을 만들 때 적어 둔 근거 문장(app/cells.py)이나 담당자가 고른 근거의 것이다. 글이 비슷한 문장을 찾아 붙이지 않는다. 근거를 모르면 붙이지 않는다."""
import re

from . import cells as B
from . import facts as F
from . import whens as W
from . import steps as S


def when(xs, facts, sections):
    """콘텐츠 조각들의 때. 매뉴얼 전체에 걸리는 바깥 제목도 끝에 한 번 붙는다. 다른 이름으로 등록한 매뉴얼도 본문의 제목이 보인다."""
    return W.together(xs, facts, sections)


def whole(whens, sections):
    """때 뒤에 매뉴얼 전체의 제목을 한 번 붙인다."""
    top = W.cover(sections)
    return [*whens, *([W.WHOLE + top] if top else [])]


def quote(x, facts, sections):
    """근거 원문과 그 때."""
    from .content import evidence
    cited = [] if x.get("sentence") else S.cites(x, facts)
    order = S.laid([(s, [(k, s)]) for k, s in dict.fromkeys(cited)], facts, sections)
    more = sum(m is not None for _, m in order)
    rows = [{"text": m["text"], "skipped": m["mark"]} if m else {"text": s} for s, m in order]
    return evidence(x, facts, sections) | {"when": when([x], facts, sections)} | ({"rest": more, "rows": rows} if more else {})


def quotes(x, facts, sections, first=()):
    """근거 원문을 때마다 한 덩어리로. 덩어리 안은 매뉴얼의 차례다. 여러 때의 문장을 한데 묶으면 어느 문장이 언제의 일인지 알 수 없다. first: 앞에 놓을 근거의 항목 번호"""
    ids = [i for i in x.get("facts") or [] if any(f["id"] == i for f in facts)]
    groups = {}
    for i in ids:
        f = next(f for f in facts if f["id"] == i)
        groups.setdefault((W.time(f["source_section"], f["sentence"], sections), f["source_section"]), []).append(i)
    out = [quote({"facts": v, "source_section": k}, facts, sections) for (_, k), v in sorted(groups.items(), key=lambda x: not set(x[1]) & set(first))] or [quote(x, facts, sections)]
    return [out[0], *(y | {"when": [w for w in y["when"] if not w.startswith(W.WHOLE)]} for y in out[1:])]      # 전체 제목은 한 번만


_LABEL = re.compile(r"^「([^」]*)」의 일(?::|입니다\.?|이다\.?)?\s*")


_AGAIN = re.compile(r"^(?P<when>[^.“”]{1,80}?)\s?(?:지킬|해야 할|할) (?:내용|일)입니다\.\s*")
_QUOTED = re.compile(r"^매뉴얼에(?:는)? 이렇게 적혀 있습니다\.\s*“([^“”]+)”\.?\s*$")


def plain(text, whens, source=""):
    """바로 위에 보인 때와 원문을 되풀이하지 않는 해설. 때만 적은 첫머리와, 원문을 그대로 옮기기만 한 문장을 뺀다."""
    seen = [k for w in whens for k in (F.same_key(w), F.same_key(W.split(w)[0]))]
    for m in (_LABEL.match(text), _AGAIN.match(text)):
        if m and any(k and (k in F.same_key(m[1]) or F.same_key(m[1]) in k) for k in seen):
            text = text[m.end():]
            break
    text = once(text, source)
    m = _QUOTED.match(text)
    return "" if m and F.same_key(m[1]) in F.same_key(source) else text


def once(text, source):
    """아래에 매뉴얼의 차례로 보일 문장을 따로 늘어놓은 부분을 뺀다. 따온 글이 모두 아래의 원문에 있을 때만이다."""
    rows = source.split("\n")
    return S._REST.sub(lambda m: "" if all(any(S.tells(q, s) for s in rows) for q in re.findall(r"“([^”]+)”", m[2])) else m[0], text).strip()


def _lines(rows, sections):
    """[(글, 때 목록 또는 None)] → (위에 한 번 보일 때, [{"text", "when"}]). 모두 같은 때면 위에만 적고, 글에 이미 적힌 때는 다시 붙이지 않는다."""
    one = rows[0][1] if rows and rows[0][1] and all(w == rows[0][1] for _, w in rows) else []
    return whole(one, sections), [{"text": t, "when": [] if one else [x for x in w or [] if not B.said(x, t)]} for t, w in rows]


def _of(row, sections):
    """매뉴얼의 문장으로 채운 줄의 때"""
    return B.times([{"source_section": row["source_section"], "sentence": row["sentence"]}], sections)


def summary_rows(content, cells, facts, sections):
    """(위에 한 번 보일 때, [(요약의 몇 번째 문장인가 또는 None, 줄)])"""
    from .content import taught
    known = B.line_times("quiz", content, cells, facts, sections)["summary"]
    got = S.laid([(n, [(b["source_section"], b["sentence"]) for b in basis or []]) for n, (_, basis) in enumerate(B.lines(content, cells))], facts, sections, taught(content, facts))
    top, out = _lines([known[n] if m is None else (m["text"], _of(m, sections)) for n, m in got], sections)
    return top, [(n, x | ({"skipped": m["mark"]} if m and m["mark"] else {})) for (n, m), x in zip(got, out)]


def summary(content, cells, facts, sections):
    """퀴즈의 끝 화면. 매뉴얼의 차례로 놓고 문장마다 적어 둔 근거의 때를 붙인다."""
    top, out = summary_rows(content, cells, facts, sections)
    return {"when": top, "lines": [x for _, x in out]}


def steps(rows, more, content, cells, facts, sections):
    """끝 화면의 기억할 순서(steps)와 차례가 아닌 줄(more). 앱이 쓴 첫머리는 차례 위에 둔다(head). rows, more: [(글, 대본의 자리 또는 매뉴얼의 줄, 표시)]"""
    known, opens = B.line_times("game", content, cells, facts, sections), lambda y: y[1] == "lesson/steps/0" and (cells.get(y[1]) or {}).get("first") == y[0]
    top, lines = _lines([(t, _of(home, sections) if home["sentence"] else B.own_times("", home, {}, facts, sections)) if isinstance(home, dict) else known[home][0] for t, home, _ in [*rows, *more]], sections)
    lines = [[x | ({"skipped": mark} if mark else {})] for x, (_, _, mark) in zip(lines, [*rows, *more])]
    return {"when": top, "steps": lines[:len(rows)], "head": [x for x, y in zip(lines[len(rows):], more) if opens(y)], "more": [x for x, y in zip(lines[len(rows):], more) if not opens(y)]}


def book(sections):
    """찾기와 책장의 절마다 함께 보일 바깥 제목."""
    return W.cover(sections) if sections is not None else ""
