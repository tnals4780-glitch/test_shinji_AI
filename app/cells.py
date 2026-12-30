"""초안의 칸마다 처음 글과, 그 글을 만든 매뉴얼 문장. 초안을 만들 때 한 번 적고, 줄을 옮기거나 빼면 따라간다. 화면이 보낸 값으로는 바뀌지 않는다.
때는 이 기록으로만 붙인다. 글자가 비슷한 문장을 찾아 붙이지 않는다. 처음 글과 달라진 칸은 알아챈 까닭이 있든 없든 모두 두 사람이 확인한다."""
import copy
import difflib
import json
import re

from local_ai import heads

from . import acts as A
from . import facts as F
from . import shown
from . import whens as W
BLANK = "(담당자가 채울 칸)"


def texts(kind, content):
    """직원에게 보이는 글 칸 모두 {자리: 글}. 목록은 shown.FIELDS 하나뿐이라 새 칸이 빠지지 않는다."""
    return {p: s for p, s in shown._all(content) if shown.rule(kind, p) != shown.FREE}


# ---- 글이 아닌 것 -------------------------------------------------------------
HIDDEN = {"id"}                                         # 직원에게 뜻이 없는 값. 이것과 서버가 적는 source 말고는 새로 생긴 값도 저절로 견준다
_OWNER = ("prompt", "question", "text", "narration", "line", "card", "name", "reply", "title")      # 묶음의 값이 바뀌면 이 칸의 확인에 합친다


def marks(kind, content):
    """글이 아닌 값 모두 {자리: {이름: 값}}. 정답 표시, 근거, 사진, 말하는 사람, 그림 따위다. 이름을 골라 적지 않고 있는 대로 훑는다. 목록에는 놓인 차례(#)와 처음 있던 것([])도 적는다."""
    out = {}

    def label(x):
        return x if isinstance(x, str) else next((x[k] for k in ("prompt", "text", "caption", "name", "line", "question") if isinstance(x.get(k), str)), "") if isinstance(x, dict) else str(x)

    def go(v, p, mine):
        if isinstance(v, dict):
            for k, x in v.items():
                q = f"{p}/{k}" if p else k
                if q == "source" or k in HIDDEN or kind == "quiz" and k == "correct_index":
                    continue
                if k == "photo":
                    mine |= {f"photo/{n}": y for n, y in (x or {}).items() if n != "ask"}
                elif k == "facts":
                    mine[k] = list(x or [])
                elif isinstance(x, (dict, list)):
                    go(x, q, {})
                elif not isinstance(x, str) or shown.rule(kind, q) == shown.FREE:
                    mine[k] = x
        elif isinstance(v, list):
            mine["[]"] = [label(x)[:600] for x in v]
            right = _at(content, p.rsplit("/", 1)[0]).get("correct_index") if kind == "quiz" and p.endswith("/choices") else None
            for j, x in enumerate(v):
                go(x, f"{p}/{j}", {"#": j} | ({"correct": j == right} if right is not None else {}))
        out[p] = mine
    go(content, "", {})
    return out


def _at(value, path):
    for k in path.split("/") if path else ():
        value = value[int(k)] if isinstance(value, list) else value[k]
    return value


def _entry(b):
    return {k: str(b.get(k) or "")[:600] for k in ("id", "source_section", "sentence", "when")}


def start(kind, content, basis=None):
    """새 초안의 기록 {자리: {"first": 처음 글, "basis": [근거 문장]}}. 요약의 근거는 문장마다 따로라 lines 에 둔다."""
    basis, out = basis if isinstance(basis, dict) else {}, {}
    for p, s in texts(kind, content).items():
        got = basis.get(p, basis.get("/".join(p.split("/")[:4])) if "/clues/" in p else None)      # 단서는 카드 하나가 한 문장이다
        out[p] = {"first": s} | ({"basis": [_entry(b) for b in got]} if isinstance(got, list) else {})
    if "summary" in out and isinstance(content.get("summary"), str):
        lines = [basis.get(f"summary/{n}") for n in range(len(F.units(content["summary"])))]
        if all(isinstance(x, list) for x in lines):
            out["summary"]["lines"] = [[_entry(b) for b in x] for x in lines]
    return _mark(out, kind, content)


def _mark(cells, kind, content):
    """글이 아닌 값의 처음 모습을 at 에 적는다."""
    for p, x in marks(kind, content).items():
        cells[p] = cells.get(p, {}) | {"at": x}
    return cells


# ---- 자리 따라가기 -----------------------------------------------------------
def clock(cells, facts, sections):
    """초안을 만든 때에 항목마다 언제의 일이었는지. 나중에 정리 자료에서 때를 바꾸면 견준다."""
    cells[""] = cells.get("", {}) | {"whens": {f["id"]: W.time(f["source_section"], f["sentence"], sections) or "" for f in facts}}
    return cells


def _match(old, new):
    """두 목록에서 같은 것끼리 {새 차례: 옛 차례}. 번호(id)가 있으면 번호로, 없으면 똑같은 것부터 짝짓고 남은 것은 놓인 차례로 본다."""
    if all(isinstance(x, dict) and x.get("id") for x in [*old, *new]):
        at = {x["id"]: i for i, x in enumerate(old)}
        return {j: at.pop(x["id"]) for j, x in enumerate(new) if x["id"] in at}      # 같은 번호가 또 있으면 새로 더한 것이다
    key = lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True)
    left, out = {i: key(x) for i, x in enumerate(old)}, {}
    for j, x in enumerate(new):
        if (i := j if left.get(j) == key(x) else next((i for i, k in left.items() if k == key(x)), None)) is not None:
            out[j] = i
            del left[i]
    rest = [j for j in range(len(new)) if j not in out]
    if len(rest) == len(left):
        return out | dict(zip(rest, left))
    near = sorted(((difflib.SequenceMatcher(None, left[i], key(new[j]), autojunk=False).ratio(), j, i) for j in rest for i in left), key=lambda x: (-x[0], x[1], x[2]))
    for score, j, i in near:
        if score >= .5 and j not in out and i in left:
            out[j] = i
            del left[i]
    return out


def _pairs(old, new, a="", b=""):
    """(새 자리, 옛 자리) 글과 묶음 모두."""
    if isinstance(old, dict) and isinstance(new, dict):
        yield b, a
        for k in new:
            if k in old:
                yield from _pairs(old[k], new[k], f"{a}/{k}" if a else k, f"{b}/{k}" if b else k)
    elif isinstance(old, list) and isinstance(new, list):
        yield b, a
        for j, i in _match(old, new).items():
            yield from _pairs(old[i], new[j], f"{a}/{i}", f"{b}/{j}")
    elif isinstance(old, str) and isinstance(new, str):
        yield b, a


def _cite(ids, facts):
    by = {f["id"]: f for f in facts}
    return [{"id": i, "source_section": by[i]["source_section"], "sentence": by[i]["sentence"], "when": ""} for i in ids if i in by]


def follow(kind, old, new, cells, facts, picked=None):
    """저장한 뒤의 기록. 담당자가 글을 고쳐도 근거는 그대로다. 글을 고치고 그 근거 문장까지 뺐으면 근거를 다시 골라야 한다. picked: 담당자가 보기마다 고른 근거 {자리: 항목 번호}"""
    from .content import parts
    at, now = dict(_pairs(old, new)), texts(kind, new)
    out = {p: dict(cells[at[p]]) for p in dict.fromkeys([*now, *marks(kind, new)]) if at.get(p) in cells}
    was = dict(parts(kind, old))
    for p, x in parts(kind, new):
        gone = set((was.get(at.get(p)) or {}).get("facts") or []) - set(x.get("facts") or [])
        for q in out:                                   # 퀴즈의 보기는 문제와 근거가 다를 수 있어, 처음 글 그대로면 그 글을 만든 문장도 그대로다
            if q.startswith(p + "/") and ("/choices/" not in q or kind != "quiz" or now[q] != out[q].get("first")) and any(b["id"] in gone for b in out[q].get("basis") or []):
                out[q].setdefault("basis0", out[q]["basis"])
                del out[q]["basis"]
    pieces = dict(parts(kind, new))
    for p, i in (picked if isinstance(picked, dict) else {}).items():
        home = next((x for q, x in pieces.items() if str(p).startswith(q + "/")), {})
        if p not in now or kind != "quiz":
            continue
        mine = dict(out.get(p, {}))
        was_ = mine.get("basis0", mine.get("basis", []))
        if i == FIRST and "basis0" in mine or i in (home.get("facts") or []) and (got := _cite([i], facts)):      # 그 문제의 근거로 넣은 문장만 고를 수 있다
            got = was_ if i == FIRST else got
            if _same(got, was_):                        # 처음 근거로 되돌렸다
                mine.pop("basis0", None), mine.pop("basis", None)
                out[p] = mine | ({"basis": was_} if was_ else {})
            else:
                out[p] = mine | {"basis": got, "basis0": was_}
    return out


FIRST = "처음"                                           # 화면에서 처음 근거로 되돌릴 때 보내는 값


def _same(a, b):
    """같은 근거인가. 문장과 절로 견준다."""
    key = lambda x: sorted((F.same_key(b["source_section"]), F.same_key(b["sentence"])) for b in x)
    return key(a) == key(b)


def known(row):
    """이 콘텐츠의 기록. 기록하기 전에 만든 콘텐츠는 앱이 쓴 글(지문이 남은 글)만 처음 글로 본다. 나머지는 직접 쓴 글이다."""
    from .content import by_hand
    if isinstance(got := row["fields"].get("cells"), dict):
        return got if "" in got else _mark(copy.deepcopy(got), row["kind"], row["content"])      # 글이 아닌 값을 적기 전의 기록이면 지금 모습부터 견준다
    return _mark({p: {"first": s} for p, s in texts(row["kind"], row["content"]).items() if not by_hand(s, row["fields"].get("made"))}, row["kind"], row["content"])


def renew(row, content, facts, wrote=()):
    """새 판으로 옮긴 콘텐츠의 기록. 앱이 새로 쓴 글은 그 글이 처음 글이고, 사람이 고쳤던 글은 고치기 전 글을 그대로 둔다. 근거 문장이 새 판에서 바뀌었으면 새 문장을 가리킨다.
    row: 옛 콘텐츠의 줄, wrote: [(새로 만든 콘텐츠, 그 기록)]"""
    from .content import remap
    kind, old, was = row["kind"], known(row), texts(row["kind"], row["content"])
    moved = remap(kind, copy.deepcopy(row["content"]), row["facts"], facts)
    same = {(f["source_section"], f["sentence"]): f["id"] for f in facts}

    def turn(b):
        f = moved.get(b["id"])
        return b | {"id": f["id"], "source_section": f["source_section"], "sentence": f["sentence"], "when": ""} if f else b | {"id": same.get((b["source_section"], b["sentence"]), "")}
    leaf, made, out = lambda p: re.sub(r"\d+", "", p), {}, {}
    for new, record in wrote:
        for p, s in texts(kind, new).items():
            made.setdefault((leaf(p), s), record.get(p, {}))
    for p, s in texts(kind, content).items():
        mine = old.get(p)
        if (new := made.get((leaf(p), s))) is not None and was.get(p) != s:
            out[p] = new | {"first": s}
        elif mine:
            out[p] = mine | {k: [turn(b) for b in mine[k]] for k in ("basis", "basis0") if k in mine} | ({"lines": [[turn(b) for b in x] for x in mine["lines"]]} if "lines" in mine else {})
            if was.get(p) != s:                         # 매뉴얼의 새 문장으로 앱이 바꾼 글
                out[p]["first"] = s
        elif was.get(p) != s:
            out[p] = {"first": s}
    # 글이 아닌 값: 새 판에 맞추느라 앱이 바꾼 것은 바뀐 것이 처음 값이고, 사람이 바꿨던 것은 바꾸기 전 값을 그대로 둔다
    before, swap = marks(kind, row["content"]), lambda v: [moved[i]["id"] if moved.get(i) else i for i in v] if isinstance(v, list) else v
    for p, now in marks(kind, content).items():
        first, had = (old.get(p) or {}).get("at"), before.get(p, {})
        out[p] = out.get(p, {}) | {"at": now if first is None else {k: first[k] if k in ("#", "[]") else now.get(k) if first.get(k) == had.get(k) else swap(first[k]) if k == "facts" and k in first else first.get(k)
                                                                    for k in {**first, **now} if k in first or k not in ("#", "[]")}}
        if first is None and p not in old and p in before:      # 사람이 더한 것은 처음 모습이 없다
            del out[p]["at"]
    return {p: x for p, x in out.items() if x}


# ---- 때 ---------------------------------------------------------------------
def at(b, sections):
    """근거 문장 하나의 때. 새 판에서 그 문장을 찾을 수 없으면 None. 모르는 때를 지어내지 않는다."""
    k, s = b["source_section"], b["sentence"]
    has = lambda key: any(F.same_key(x) == F.same_key(s) for x in [*F.sentences(sections[key]), *F.units(sections[key])])
    home = [x for x in sections if x == k and has(x)] or [x for x in sections if F.same_key(x) == F.same_key(k) and has(x)] or [x for x in sections if has(x)]
    if len(home) == 1 or home and home[0] == k:
        return W.time(home[0], s, sections)
    if k in sections and F.same_key(s) in F.same_key(sections[k]):      # 표의 한 칸이나 한 줄의 일부. 칸의 때는 엔진이 적어 준 것이다
        name, own = W.time(k, s, sections), b.get("when", "").strip("「」 ")
        return own if own and F.same_key(name.split(" > ")[-1]) in F.same_key(own) else " > ".join(x for x in (name, own) if x)
    return None


def times(entries, sections):
    """근거 문장들의 때. 하나라도 모르면 None"""
    got = [at(b, sections) for b in entries]
    return None if None in got or not got else list(dict.fromkeys(w for w in got if w and not w.startswith(W.WHOLE)))


def own_times(path, x, cells, facts, sections):
    """이 글에 걸린 때 [글]. 적어 둔 근거로만 정한다. 기록이 없으면 담당자가 고른 조각의 근거가 모두 같은 때일 때만 그 때이고, 아니면 None"""
    if got := ((cells or {}).get(path) or {}).get("basis"):
        return times(got, sections)
    cited = _cite(x.get("facts") or [], facts)
    whens = {tuple(times([b], sections) or ()) for b in cited}
    if not cited and x.get("source_section") in sections:      # 문장이 아니라 절을 근거로 고른 옛 콘텐츠
        whens = {(w,) if (w := W.time(x["source_section"], s, sections)) else () for s in F.sentences(sections[x["source_section"]])}
    return list(next(iter(whens))) if len(whens) == 1 else None


def _near(w):
    return re.sub(r" \([^()]*\)$", "", W.split(w)[0].split(" > ")[-1])


def said(w, text):
    """글에 이 때가 같은 말로 그대로 적혀 있는가. 바깥 제목까지 모두 있어야 한다. 두 번 보이는 것이 빠지는 것보다 낫다.
    「섞는 통」 아래의 ‘섞는 통 손잡이를 돌린다’처럼 제목과 같은 말로 시작하는 글이 있어, 묶음표 안이나 쌍점 앞에 따로 적은 것만 때로 본다. 쉼표로 끊은 것은 때를 말하는 제목일 때만이다."""
    near, outer = W.split(w)
    names = [n for x in (near, outer.removeprefix(W.OUTER)) for n in re.sub(rf" \({W.ALWAYS}\)", "", x).split(" > ") if n]
    found = lambda n: re.search(r"(?:[「‘\[(]|[>」] |^)" + r"\s*".join(map(re.escape, re.sub(r"\s", "", n))) + (r"(?:[」’\])]| >|[:,])" if heads._OPEN.search(n) else r"(?:[」’\])]| >|:)"), text)
    return bool(names) and all(map(found, names))


NO_WHEN = "매뉴얼에 때가 적혀 있지 않음"


def labels(ask, choices, right, whens):
    """(문제 위에 보일 때, 보기마다 붙일 때, 근거를 골라야 할 보기의 번호, 담당자에게 알릴 것)
    질문에 옳은 답의 때가 적혀 있고 때가 다른 보기가 없으면 그 때를 문제 위에 적는다. 때가 모두 같으면 문제 위에 한 번만 적는다.
    그 밖에는 때를 그대로 적지 않은 보기가 하나라도 있으면 모든 보기에 똑같은 모양으로 붙인다. 한 보기만 붙거나 빠지면 그것이 답의 귀띔이 된다."""
    none, full = [[] for _ in choices], [n for n, c in enumerate(choices) if c.strip() and BLANK not in c]
    if not full:
        return [], none, [], ""
    if None not in (some := [whens[n] for n in full]) and all(w == some[0] for w in some):
        return some[0], none, [], ""
    apart = any(x not in (whens[right] or []) for n in full for x in whens[n] or []) if right in full else False      # 옳은 답과 때가 다른 보기가 있으면 질문에 적힌 때만으로는 그 보기의 때를 알 수 없다
    if right in full and not apart and (any(F.same_key(_near(w)) in F.same_key(ask) for w in whens[right] or []) or whens[right] == [] and re.search(r"늘 |항상|언제나", ask)):
        return whens[right], none, [], ""
    lack = [n for n in full if whens[n] is None]
    bare = any(w and not all(said(x, choices[n]) for x in w) for n, w in enumerate(whens) if n in full)
    each = [(w or [NO_WHEN]) if bare and n in full and w is not None else [] for n, w in enumerate(whens)]
    rest = [each[n] for n in full if n != right]
    plain = right in full and bare and len(rest) > 1 and not lack and all(w == rest[0] for w in rest) and each[right] != rest[0]
    return [], each, lack, f"옳은 답의 때 「{', '.join(whens[right]) or NO_WHEN}」만 다른 보기와 다릅니다. 때만 보고 답을 고를 수 있으니, 다른 때의 보기를 더 넣거나 문제를 나누면 좋습니다." if plain else ""


def _ask(text, sections):
    """질문에서 매뉴얼 이름을 뺀 글. 이름에 절 제목과 같은 말이 들어 있어도 질문에 때를 적은 것이 아니다."""
    name = (getattr(sections, "title", "") or "").strip()
    text = re.sub(r"[‘'「“\"][^’'」”\"]*[’'」”\"]\s*매뉴얼", "", text)
    return re.sub(rf"(?<!「){re.escape(name)}(?!」)", "", text) if name else text


def asked(kind, content, cells, facts, sections):
    """때를 붙여야 하는 문제와 현장마다 (자리, labels 의 결과). 직원 화면과 검수 전 점검이 함께 쓴다."""
    if kind == "quiz":
        for n, q in enumerate(content["questions"]):
            yield f"questions/{n}", labels(_ask(q["prompt"], sections), q["choices"], q["correct_index"], [own_times(f"questions/{n}/choices/{i}", q, cells, facts, sections) for i in range(len(q["choices"]))])
    elif kind == "game":
        for n, r in enumerate(content["rounds"]):
            if not r.get("play"):
                right = next((i for i, c in enumerate(r["choices"]) if c["correct"]), 0)
                yield f"rounds/{n}", labels(_ask(f"{r['question']} {r['when']}", sections), [c["text"] for c in r["choices"]], right, [own_times(f"rounds/{n}/choices/{i}/text", c, cells, facts, sections) for i, c in enumerate(r["choices"])])


def chosen(row, facts, sections):
    """때가 갈리는 퀴즈 문제의 보기마다 지금 근거 {자리: 항목 번호}. 근거를 모르면 빈 글, 정리 항목이 아닌 문장이면 ‘-’. 담당자가 여기서 고른다."""
    if row["kind"] != "quiz":
        return {}
    cells, ids, out = known(row), {f["id"] for f in facts}, {}
    for p, (_, each, lack, _) in asked("quiz", row["content"], cells, facts, sections):
        for n in range(len(each)):
            mine = cells.get(f"{p}/choices/{n}") or {}
            if not (lack or any(each) or mine.get("basis0")):      # 근거를 바꾼 보기는 때가 갈리지 않아도 되돌릴 수 있게 보인다
                continue
            got = mine.get("basis") or []
            out[f"{p}/choices/{n}"] = "" if n in lack else next((b["id"] for b in got if b["id"] in ids), "-")
    return out


def _core(s):
    """앞에 적힌 「때」의 일을 뺀 글. 견줄 때만 쓴다."""
    return re.sub(r"「[^」]*」의 일(?::|입니다\.?|이다\.?)?\s*", "", s) or s


def _like(was, now):
    """고쳤어도 같은 문장이라고 할 만한가. 통째로 새로 쓴 문장에 옛 문장의 때를 붙이지 않는다. 앞에 적힌 때만 지운 것은 같은 문장이다."""
    was, now = _core(was), _core(now)
    return difflib.SequenceMatcher(None, was, now, autojunk=False).ratio() >= .5


def lines(content, cells):
    """요약의 문장마다 [(글, 근거 또는 None)]"""
    now, mine = F.units(content["summary"]), (cells or {}).get("summary") or {}
    was, basis = F.units(mine.get("first", "")), mine.get("lines")
    if not basis or len(was) != len(basis):
        return [(s, None) for s in now]
    pair = _match([*map(_core, was)], [*map(_core, now)])
    return [(s, basis[pair[n]] if n in pair and _like(was[pair[n]], s) else None) for n, s in enumerate(now)]


def line_times(kind, content, cells, facts, sections):
    """끝 화면에 보일 글의 문장마다 때 {자리: [(글, 때 목록 또는 모르면 None)]}. 근거를 적어 두지 않은 글은 콘텐츠의 근거가 모두 한 때일 때만 그 때다."""
    from .content import parts
    base = own_times("", {"facts": [i for _, x in parts(kind, content) for i in x.get("facts") or []]}, {}, facts, sections)
    if kind == "quiz":
        return {"summary": [(s, times(b, sections) if b else base) for s, b in lines(content, cells)]}
    out = {}
    for n, s in enumerate(content["lesson"]["steps"] if kind == "game" else ()):
        mine = (cells or {}).get(f"lesson/steps/{n}") or {}
        out[f"lesson/steps/{n}"] = [(s, times(mine["basis"], sections) if mine.get("basis") and _like(mine.get("first", s), s) else base)]
    return out


# ---- 고친 칸 -----------------------------------------------------------------
def _diff(a, b):
    """달라진 말 표시. [[어느 쪽인가, 글]] 같음 '', 처음 글에만 '-', 고친 글에만 '+'"""
    cut = lambda s: re.findall(r"\s+|[0-9.,]+|[^\s0-9.,]+|[.,]", s)
    x, y, out = cut(a), cut(b), []
    for tag, i, j, k, m in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        out += [["", "".join(x[i:j])]] if tag == "equal" else [[c, t] for c, t in (("-", "".join(x[i:j])), ("+", "".join(y[k:m]))) if t]
    return out


def proof(kind, content, path, cells, facts, sections, text=""):
    """이 칸과 나란히 놓을 매뉴얼 원문 [{"when", "section", "text"}]. 적어 둔 근거, 조각의 근거, 현장의 근거, 콘텐츠의 근거 차례로 본다."""
    from .content import parts
    from .steps import original
    pieces, mine = dict(parts(kind, content)), (cells.get(path) or {})
    rows = [(b["source_section"], b["sentence"]) for b in mine.get("basis") or [] if at(b, sections) is not None]
    if not rows and path == "summary":
        rows = [(b["source_section"], b["sentence"]) for _, basis in lines(content, cells) for b in basis or [] if at(b, sections) is not None]
    if not rows:
        p = path.split("/")
        home = next((q for n in (4, 2) if (q := "/".join(p[:n])) in pieces), "")
        near = [pieces[home]] if home else [x for q, x in pieces.items() if p[0] == "rounds" and q.startswith("/".join(p[:2]) + "/")] or list(pieces.values())
        rows = list(dict.fromkeys(c for x in near for c in W._cited(x, facts)))
        if not home and len(rows) > 4:                  # 제목이나 도입처럼 콘텐츠 전체를 말하는 칸. 글과 말이 겹치는 문장부터 보이고 붙이는 때에는 쓰지 않는다
            rows = sorted(rows, key=lambda c: -len(F.pairs(text) & F.pairs(c[1])))[:4]
    return [{"when": W.time(k, s, sections), "section": k, "text": saved}
            for k, s in dict.fromkeys(rows) if (saved := original(k, s, sections) if s else sections.get(k, "")[:600])]


def _notes(was, now, rows):
    """달라진 말 가운데 크게 적을 까닭."""
    from .truth import conditions
    from .wrongs import limits
    cut = lambda text: list(dict.fromkeys([c for c in conditions(text)] + [n for r in rows for w in [r["when"]] if w and not w.startswith(W.WHOLE) for n in [_near(w)] if F.same_key(n) in F.same_key(text)]))
    same = lambda c, L: any(F.same_key(c) in F.same_key(x) or F.same_key(x) in F.same_key(c) for x in L)
    a, b, out = cut(was), cut(now), []
    gone, new = [c for c in a if not same(c, b)], [c for c in b if not same(c, a)]
    if gone and new:
        out.append(f"때나 조건이 바뀌었습니다: 「{'」, 「'.join(gone)}」 → 「{'」, 「'.join(new)}」")
    elif gone:
        out.append(f"앞의 조건을 지웠습니다: 「{'」, 「'.join(gone)}」")
    elif new:
        out.append(f"처음 글에 없던 조건입니다: 「{'」, 「'.join(new)}」")
    old, mine = shown.values(was), shown.values(now)
    if old != mine:
        out.append(f"수가 바뀌었습니다: {shown._show(old - mine) or '없음'} → {shown._show(mine - old) or '없음'}")
    if (x := limits(was)) != (y := limits(now)):
        out.append(f"기준이 바뀌었습니다: {', '.join(map(' '.join, x)) or '없음'} → {', '.join(map(' '.join, y)) or '없음'}")
    if shown.flipped(now, was):
        out.append("하라는 말과 하지 말라는 말이 뒤집혔습니다.")
    return out


def _bare(path, was, now, seen):
    """앞에 적힌 「때」의 일만 지우고 나머지 글은 그대로이며, 지운 때가 직원 화면에 그대로 붙는가. seen: 직원 화면이 실제로 받는 때 (위, 옆)"""
    gone, rest = re.findall(r"「([^」]*)」의 일:\s*", was), re.sub(r"「[^」]*」의 일:\s*", "", was)
    if not seen or not (path == "summary" or re.fullmatch(r"questions/\d+/(choices/\d+|explanation)", path)) or not gone or rest.split() != now.split():
        return False
    top, own = seen
    there = lambda s, whens: all(any(F.same_key(w) in F.same_key(x) for x in whens) for w in re.findall(r"「([^」]*)」의 일:", s))
    if path != "summary":
        return there(was, [*top, *own])
    old = F.units(was)                                  # 요약은 줄마다 그 줄에 붙는 때와 견준다
    return len(old) == len(own) and all(there(s, [*top, *w]) for s, w in zip(old, own))


def view_line(path, now, seen):
    """확인할 칸에 적을, 직원 화면에 실제로 보일 때."""
    top, own = seen
    q = lambda L: ", ".join(f"「{w}」" for w in L)
    where = "문제 위에" if path.startswith(("questions/", "rounds/")) else "맨 위에"
    rows = [f"{where} {q(top)}"] if top else []
    if path == "summary":
        rows += [f"‘{s[:40]}’ 옆에 {q(w)}" for s, w in zip(F.units(now), own) if w]
    elif own:
        rows.append(f"이 글 옆에 {q(own)}")
    return ", ".join(rows) or "때를 따로 붙이지 않음"


_NAMES = {"correct": "옳은 답 표시", "wrong": "매뉴얼에 어긋나는 상황 표시", "speaker": "말하는 사람", "scene": "배경", "image": "그림", "cover": "표지 그림", "spot": "숨긴 자리", "facts": "근거 문장과 때", "source_section": "근거 절",
          "photo/key": "사진", "photo/what": "사진 이름", "choice": "이어지는 선택지", "clue": "막을 때 쓰는 단서", "effect": "그림 효과", "severe": "크게 다치는 결과", "play": "놀이 방식", "minutes": "걸리는 시간", "basis": "이 보기의 근거 문장과 때"}


def cite_line(b, sections):
    when = at(b, sections)
    return f"{'「' + when + '」의 일: ' if when else '(때가 적혀 있지 않음) '}{b['sentence']}"


def _value(kind, content, path, k, v, facts, sections):
    """글이 아닌 값을 사람이 읽을 말로."""
    from .content import CATALOG
    if k == "facts":
        return "\n".join(cite_line(b, sections) for b in _cite(v or [], facts)) or "없음"
    if k in ("correct", "wrong"):
        return {"correct": ("틀린 답", "옳은 답"), "wrong": ("맞는 상황", "어긋나는 상황")}[k][bool(v)]
    if k == "speaker":
        return "해설(직원에게 직접 알려 주는 말)" if v == "narration" else f"{CATALOG['people'].get(v, {}).get('name', v)}(등장인물)" if v else "없음"
    if k in ("choice", "clue") and kind == "game" and path.startswith("rounds/"):
        r = _at(content, "/".join(path.split("/")[:2]))
        return next((x.get("text") or x.get("name") for x in [*r.get("choices", []), *r.get("clues", [])] if x["id"] == v), "없음")
    if k == "scene":
        return CATALOG["scenes"].get(v, {}).get("name", v) or "없음"
    if k == "spot":
        return next((s["spots"][v]["name"] for s in CATALOG["scenes"].values() if v in s.get("spots", {})), v) or "없음"
    if k in ("image", "cover"):
        return CATALOG["images"].get(v, v) or "없음"
    if k == "photo/key":
        return "사진 있음" if v else "사진 없음"
    return "예" if v is True else "아니요" if v is False else "없음" if v in (None, "") else json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list, float)) else str(v)


def altered(row, facts, sections):
    """글이 아닌 것 가운데 처음과 달라진 것 {확인할 칸: [{"key", "name", "was", "now", "pics"}]}"""
    from .content import path_name
    kind, content, cells = row["kind"], row["content"], known(row)
    now, written, out = marks(kind, content), texts(kind, content), {}
    for p, mine in now.items():
        first = (cells.get(p) or {}).get("at")
        if first is None:
            continue
        home = p if p in written else next((q for k in _OWNER if (q := f"{p}/{k}" if p else k) in written), p)
        for k in dict.fromkeys([*first, *mine]):
            a, b = first.get(k), mine.get(k)
            if k in ("#", "[]") or (a or None) == (b or None) or k == "facts" and set(a or ()) == set(b or ()):
                continue
            if k == "source_section" and set(first.get("facts") or ()) != set(mine.get("facts") or ()):
                continue                                # 근거 문장이 바뀐 것과 한 가지 일이다
            x, y = (_value(kind, content, p, k, v, facts, sections) for v in (a, b))
            if k == "photo/key" and a and b:
                x, y = "처음 사진", "바꾼 사진"
            out.setdefault(home, []).append({"key": k, "name": _NAMES.get(k, k), "was": x, "now": y, "pics": [a, b] if k == "photo/key" else []})
        if "[]" in first and p:                         # 차례를 바꾸거나 뺀 것
            size = len(mine.get("[]") or [])
            seat = [n for j in range(size) if (n := ((cells.get(f"{p}/{j}") or {}).get("at") or {}).get("#")) is not None]
            lost = [n for n, s in enumerate(first["[]"]) if n not in seat and s.strip() and BLANK not in s]
            more = size > len(seat)
            if lost or more or seat != sorted(seat):
                rows = lambda L: "\n".join(f"{n}. {s or '(빈 칸)'}" for n, s in enumerate(L, 1)) or "없음"
                out.setdefault(p, []).append({"key": "#", "name": ", ".join(t for t, on in (("뺀 것", lost), ("더한 것", more), ("차례", seat != sorted(seat))) if on), "was": rows(first["[]"]), "now": rows(mine["[]"]), "pics": []})
    clocks, by = (cells.get("") or {}).get("whens") or {}, {f["id"]: f for f in facts}
    for p, mine in now.items():                         # 근거는 그대로인데 정리 자료에서 그 문장의 때가 바뀐 것
        cited = [i for i in dict.fromkeys(mine.get("facts") or []) if i in by and i in clocks]
        turned_ = [(by[i]["sentence"], clocks[i], w) for i in cited if (w := W.time(by[i]["source_section"], by[i]["sentence"], sections) or "") != clocks[i]]
        if turned_:
            x, y = ("\n".join(f"{f'「{t[n]}」의 일: ' if t[n] else '(때가 적혀 있지 않음) '}{t[0]}" for t in turned_) for n in (1, 2))
            home = next((q for k in _OWNER if (q := f"{p}/{k}") in written), p)
            out.setdefault(home, []).append({"key": "when", "name": "언제의 일", "was": x, "now": y, "pics": []})
    for p, mine in cells.items():
        if p in written and "basis0" in mine and not _same(mine["basis0"], mine.get("basis") or []):
            x, y = ("\n".join(cite_line(b, sections) for b in L) or "정하지 않음" for L in (mine["basis0"], mine.get("basis") or []))
            out.setdefault(p, []).append({"key": "basis", "name": _NAMES["basis"], "was": x, "now": y, "pics": []})
    return out


_HEAD = re.compile(r"「[^」]*」(?:의 일:?|에서는|에서|에는|에)?\s*|[가-힣]*니다")


def _far(text, sentence):
    """두 글이 말하는 것이 확실히 다른가. 겹치는 말이 거의 없을 때만이다."""
    mine = F.pairs(_HEAD.sub(" ", text))
    return len(mine) > 1 and len(mine & F.pairs(_HEAD.sub(" ", sentence))) < max(2, len(mine) * .3)


def loose(kind, content, cells, facts):
    """([(자리, 까닭)] 막을 것, {자리: [까닭]} 크게 알릴 것). 글은 처음 그대로인데 근거 문장만 다른 것으로 바꾼 곳이다. 근거가 바뀌면 직원에게 보이는 때도 바뀐다."""
    from .content import parts
    from .wrongs import _FORBIDS
    cells, stop, tell = cells or {}, [], {}
    odd = {n for n, x in enumerate(content.get("questions") or content.get("rounds") or []) if _FORBIDS.search(x.get("prompt") or x.get("question") or "")}
    written, picks = texts(kind, content), []           # (자리, 처음 근거, 지금 근거)
    for p, x in parts(kind, content):
        first = ((cells.get(p) or {}).get("at") or {}).get("facts")
        now = x.get("facts") or []
        for q in written:
            mine = cells.get(q) or {}
            if not q.startswith(p + "/") or q.endswith("/photo/ask"):
                continue
            if kind == "quiz" and "/choices/" in q:
                if "basis0" in mine and mine.get("basis") and not _same(mine["basis0"], mine["basis"]):
                    picks.append((q, mine["basis0"], mine["basis"]))
            elif first and now and not set(first) & set(now):
                picks.append((q, _cite(first, facts), _cite(now, facts)))
    for q, was, now in picks:
        how, text = shown.rule(kind, q), written[q]
        right = (shown._side(kind, content, q, odd) if isinstance(how, tuple) else how == shown.RULE)
        if not text.strip() or BLANK in text or not isinstance(how, tuple) and how != shown.RULE:
            continue
        said, still = "\n".join(b["sentence"] for b in now), text == (cells.get(q) or {}).get("first")
        if q.endswith(("/caption", "/name", "/title", "/sound_word")) or not still and not right:       # 짧은 이름표와, 일부러 틀리게 새로 쓴 글은 문장과 겹치지 않을 수 있다
            continue
        quote = "‘" + "’, ‘".join(b["sentence"][:80] for b in now) + "’"
        far = all(_far(text, b["sentence"]) for b in now)
        if far and (right and isinstance(how, tuple) and kind == "quiz" or any(not _far(text, b["sentence"]) for b in was)):      # 처음 근거와도 말이 겹치지 않던 상투어는 막지 않고 알리기만 한다
            stop.append((q, f"고른 근거 문장 {quote}이 이 글과 다른 일을 말합니다. 직원에게 틀린 때가 보이니, 이 글을 말하는 근거 문장을 골라 주세요."))
        elif right and shown.flipped(text, said):
            stop.append((q, f"고른 근거 문장 {quote}이 이 글과 반대로 말합니다. 근거를 다시 고르거나 글을 고쳐 주세요."))
        elif right and shown.off(text, said)[1]:
            stop.append((q, f"고른 근거 문장 {quote}과 이 글의 수가 다릅니다. 근거를 다시 고르거나 글을 고쳐 주세요."))
        elif still and not any(F.same_key(b["sentence"]) == F.same_key(c["sentence"]) for b in now for c in was):
            tell[q] = [f"글은 처음 그대로인데 근거 문장만 바뀌었습니다. 이 글은 처음 근거{(' ‘' + was[0]['sentence'][:80] + '’') if was else ''}로 만든 글이라, 지금 고른 근거와 맞지 않을 수 있습니다."]
    return stop, tell


def changes(row, facts, sections):
    """처음과 달라졌거나 처음 글이 없는(직접 쓴) 칸 모두. [{"path", "name", "was", "now", "diff", "attrs", "proof", "notes"}] was 가 None 이면 직접 쓴 글이다. attrs 는 글이 아닌 것 가운데 바뀐 것이다."""
    from .content import listed, path_name, seen_whens
    attrs, (_, warn) = altered(row, facts, sections), loose(row["kind"], row["content"], known(row), facts)
    kind, content, cells, out = row["kind"], row["content"], known(row), []
    for p, why in turned(kind, content, cells, facts, sure=False):
        warn.setdefault(p, []).append(why)
    unknown, seen = line_times(kind, content, cells, facts, sections), None

    def view(p, now):
        """직원 화면의 때. 바뀐 칸이 있을 때만 한 번 계산한다."""
        nonlocal seen
        if seen is None:
            try:
                seen = seen_whens(kind, content, facts, sections, cells)
            except (KeyError, IndexError, TypeError, StopIteration):      # 아직 형식이 맞지 않는 초안은 다른 검사가 막는다
                seen = {}
        return view_line(p, now, seen[p]) if p in seen else ""
    for p, now in texts(kind, content).items():
        was = cells.get(p, {}).get("first", "")
        mine = attrs.pop(p, [])
        if (not now.strip() or BLANK in now or was == now) and not mine:
            continue
        if was == now or not now.strip() or BLANK in now:      # 글은 그대로이고 글이 아닌 것만 바뀌었다
            out.append({"path": p, "name": path_name(p), "was": now, "now": now, "diff": [], "attrs": mine, "proof": proof(kind, content, p, cells, facts, sections, now), "notes": warn.get(p, []), "bare": False, "view": view(p, now)})
            continue
        fresh = not was.strip() or BLANK in was
        rows = proof(kind, content, p, cells, facts, sections, now)
        lost = [t for t, w in unknown.get(p, ()) if w is None]
        shown_ = view(p, now)
        bare = not fresh and not lost and not mine and _bare(p, was, now, seen.get(p))
        notes = warn.get(p, []) + ([] if fresh else _notes(was, now, rows)) + ([f"언제의 일인지 몰라 직원 화면에 때를 붙이지 않는 문장입니다: 「{'」, 「'.join(lost)}」. 때가 있는 일이면 글에 적어 주세요."] if lost else [])
        out.append({"path": p, "name": path_name(p), "was": None if fresh else was, "now": now, "diff": [] if fresh else _diff(was, now), "attrs": mine, "proof": rows, "notes": notes[:1] if bare else notes, "bare": bare, "view": shown_})
    for p, mine in attrs.items():                       # 글 칸이 아닌 자리. 목록의 차례나 뺀 것이다
        rows, notes = [], []
        if any(a["key"] == "#" for a in mine):          # 매뉴얼의 차례 전체. 뺀 것의 문장도 남긴다
            rows, own = listed(content, p, cells, facts, sections)
            rows = rows or proof(kind, content, p, cells, facts, sections, "\n".join(cells[p]["at"]["[]"]))
            notes = [f"매뉴얼에 없는 단계: ‘{'’, ‘'.join(own)}’"] if own else []
            if rows and p in ("lesson/steps", "lesson/rules", "scenes") or p.endswith("/clues"):
                notes.append("여기서 자리를 바꾸어도 직원에게는 매뉴얼에 적힌 차례로 보입니다.")
        out.append({"path": p, "name": path_name(p), "was": "", "now": "", "diff": [], "attrs": mine, "proof": rows, "notes": notes, "bare": False, "view": ""})
    return out


_UP = {"이상", "초과"}


def turned(kind, content, cells, facts, sure=True):
    """[(자리, 까닭)] 맞는 말을 적는 칸에서 기준의 방향만 뒤집은 것. 「60도 이하」를 「60도 이상」으로. 나머지 글이 그대로라 뜻이 확실히 반대일 때만이다. sure 가 거짓이면 나머지 글도 달라 확실하지 않은 것을 준다. 그것은 막지 않고 나란히 보이고 묻는다."""
    from .content import parts
    from .wrongs import _FORBIDS, limits, unbound
    pieces, out = dict(parts(kind, content)), []
    odd = {n for n, x in enumerate(content.get("questions") or content.get("rounds") or []) if _FORBIDS.search(x.get("prompt") or x.get("question") or "")}
    for p, now in texts(kind, content).items():
        was, how = (cells or {}).get(p, {}).get("first", ""), shown.rule(kind, p)
        if not was or was == now or (how[0] if isinstance(how, tuple) and shown._side(kind, content, p, odd) else how) != shown.RULE:
            continue
        bits = p.split("/")
        cited = [f["sentence"] for n in (4, 2) for f in _cite((pieces.get("/".join(bits[:n])) or {}).get("facts") or [], facts)]
        fine = [x for s in cited for x in limits(s)]
        for (v, a), (w, b) in ((x, y) for x in limits(was) for y in limits(now)):
            if v == w and (a in _UP) != (b in _UP) and [w, b] not in fine:
                x, y = unbound(was), unbound(now)
                if sure != (bool(A.NOT.search(x)) == bool(A.NOT.search(y)) and len(F.pairs(x) & F.pairs(y)) >= .8 * len(F.pairs(x) | F.pairs(y))):
                    break
                if not sure:
                    out.append((p, f"처음 글은 「{v} {a}」이고 고친 글은 「{w} {b}」로 읽힙니다. 뜻이 같은지 매뉴얼 원문과 견주어 봐 주세요."))
                    break
                out.append((p, f"매뉴얼은 「{v} {a}」인데 「{w} {b}」{'로' if b in ('이하', '초과') else '으로'} 바꾸었습니다. 매뉴얼대로 고쳐 주세요."))
                break
    return out
