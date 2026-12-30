"""매뉴얼의 문장을 두 줄 이상 보일 때 줄의 차례를 정하는 한 곳. 이야기의 마무리와 단서, 퀴즈의 요약과 해설, 영상의 장면, 「순서 맞추기」와 「잘못된 곳 찾기」의 끝이 모두 여기를 거친다.
차례는 초안이나 모델이 늘어놓은 순서가 아니라, 저장된 근거 문장이 매뉴얼에 적힌 자리로 정한다. 차례가 있는 일에서 빠진 단계는 제자리에 매뉴얼의 문장으로 넣고 표시한다.
매뉴얼 원문이라고 부르는 글은 여기서 늘 매뉴얼의 문장(sentence)이다. 담당자나 모델이 쓴 글은 원문 자리에 들어가지 않는다."""
import re
from functools import lru_cache

from local_ai import heads
from local_ai.facts import _OPENS, numbered
from local_ai.game import _CUE, _THEN, _plain_step

from . import acts as A
from . import facts as F
from . import whens as W

SKIPPED = "이 게임에서는 놓지 않은 단계"
LEFT = "여기서 다루지 않은 단계"
OWN = "매뉴얼에 없는 단계"
_CLAIM = re.compile(r"(?:차례|순서)[^.]{0,20}(?:같|맞|그대로)|(?:모두|전부|빠짐없이|끝까지)|매뉴얼(?:에 적힌 )?(?:대로|과 같)")
_ORDERED = re.compile(r"차례|순서|절차")


@lru_cache(8192)
def _find(body, s):
    """본문에서 이 문장이 몇 번째 문장인가. 낱말 몇 개가 겹치는 앞 문장보다 똑같은 문장이 먼저다. 못 찾으면 None"""
    rows, key = F.units(body), F.same_key(heads.unmarked(s))
    return next((n for n, u in enumerate(rows) if F.same_key(heads.unmarked(u)) == key), None) if key and any(F.same_key(heads.unmarked(u)) == key for u in rows) else \
        next((n for n, u in enumerate(rows) if s.strip() and (F.within(s, u) or F.within(u, s))), None)


def seat(k, s, sections):
    """매뉴얼에서 이 문장이 적힌 자리 (절의 차례, 문장의 차례). 못 찾으면 None"""
    at = _find(sections[k], s) if k in sections else None
    return None if at is None else (list(sections).index(k), at)


def original(k, text, sections):
    """Return wording from this saved section, including literal table cells."""
    body = sections.get(k, "")
    if text and text in body:
        return text
    key = F.same_key(text)
    return next((line for line in F.units(body) if F.same_key(line) == key), "")


def chains(k, facts, sections):
    """이 절에 적힌 차례가 있는 일들 [[문장]]. 번호가 이어진 줄, 제목이 차례라고 말하는 목록, 뒤 문장이 앞일 다음이라고 적은 글이다. 규칙을 번호로 적은 목록은 정리 자료에서 단계라고 한 줄이 절반이 안 되면 차례로 보지 않는다."""
    body, only, low, kinds, groups = sections.get(k, ""), set(W.titles(sections).get(k, ())), F.under(sections).get(k, {}), {}, {}
    for f in facts:
        if f["source_section"] == k:
            kinds.setdefault(F.same_key(f["sentence"]), set()).add(f.get("kind", "step"))
    for u in dict.fromkeys(F.units(body)):
        if u not in only and not F.caption(u):
            groups.setdefault(W.time(k, u, sections), []).append(u)
    step, out = lambda u: "step" in kinds.get(F.same_key(u), {"step"}), []
    for when, rows in groups.items():
        run, last, found = [], 0, []
        for u in rows:
            if n := numbered(u, body):
                if n <= last:
                    found.append(run)
                    run = []
                run, last = [*run, u], n
        found = [r for r in [*found, run] if len(r) > 1 and sum(map(step, r)) * 2 >= len(r)]
        if not found and _ORDERED.search((when or k).split(" > ")[-1]):
            found = [[u for u in rows if u not in low and not _OPENS.search(u) and not re.search(r"[:：]$", u) and step(u)]]
        elif not found:
            for u in rows:
                bare = heads.unmarked(u)
                if found and (_CUE.match(bare) or _THEN.match(bare)):
                    found[-1].append(u)
                else:
                    found.append([u])
            found = [r for r in found if len(r) > 2]
        out += [r for r in found if len(r) > 1]
    return out


def row(k, s, facts, **more):
    """매뉴얼의 문장 하나를 보일 줄."""
    return {"item": None, "text": heads.unmarked(s), "sentence": s, "facts": [f["id"] for f in facts if f["source_section"] == k and F.same_key(f["sentence"]) == F.same_key(s)][:1], "source_section": k, **more}


def laid(lines, facts, sections, also=(), label=LEFT, need=2):
    """lines: [(값, [(절, 문장)])] 보일 줄과 그 근거. 매뉴얼의 차례로 놓고 빠진 단계를 끼운 [(값 또는 None, 매뉴얼의 문장 줄 또는 None)].
    절과 줄은 매뉴얼의 차례다. 근거를 모르는 줄은 바로 앞줄을 따라간다.
    also: 같은 콘텐츠의 다른 자리에서 다룬 문장. 빠진 단계라고 적지 않는다. 한 가지 일의 단계를 need 개 넘게 다루었을 때만 나머지를 끼운다. label 이 없으면 끼우지 않는다."""
    out, last, seen = [], (-1, -1), {}
    for n, (x, basis) in enumerate(lines):
        at = [p for k, s in basis if (p := seat(k, s, sections))]
        for k, s in basis:
            if p := seat(k, s, sections):
                seen.setdefault(k, set()).add(p[1])
        last = min(at) if at else last
        out.append(((*last, n), (x, None)))
    if label:
        far = {}
        for k, s in also:
            if p := seat(k, s, sections):
                far.setdefault(k, set()).add(p[1])
        for k in dict.fromkeys([*seen, *far]):
            for chain in chains(k, facts, sections):
                places = {_find(sections[k], u): u for u in chain}
                mine, other = seen.get(k, set()) & set(places), far.get(k, set()) & set(places)
                if not mine or len(mine | other) < need:
                    continue
                for at, u in places.items():
                    if at not in mine:
                        out.append(((list(sections).index(k), at, -1), (None, row(k, u, facts, mark="" if at in other else label))))
    return [x for _, x in sorted(out, key=lambda x: x[0])]


def cites(x, facts):
    """조각의 근거 문장 [(절, 문장)]"""
    by = {f["id"]: (f["source_section"], f["sentence"]) for f in facts}
    return [by[i] for i in x.get("facts") or [] if i in by]


def rest(cited, facts, sections):
    """한 가지 일의 단계를 둘 이상 옮긴 근거에서, 옮기지 않은 단계의 수."""
    return sum(bool(r and r["mark"]) for _, r in laid([(s, [(k, s)]) for k, s in cited], facts, sections))


def alike(text, s):
    """이 글이 그 단계를 말하는가. 반대로 고친 글은 그 단계가 아니다."""
    a, b = F.pairs(text), F.pairs(s)
    return not A.against(text, s) and (F.within(text, s) or F.within(s, text) or len(a & b) >= .6 * max(1, min(len(a), len(b))))


def _backed(text, k, s, sections):
    """카드의 글이 매뉴얼의 이 문장인가. 비슷한 것으로는 모자란다. 문장 그대로이거나 그 한 토막이거나 말끝만 달라야 한다."""
    from .truth import supported
    one = {"id": "_", "source_section": k, "sentence": s}
    return bool(text.strip()) and (F.within(text, s) or F.same_key(text) == F.same_key(_plain_step(s)) or supported(text, {"facts": ["_"], "source_section": k}, [one], sections))


def backing(items, facts, sections):
    """카드마다 그 단계를 적은 매뉴얼의 (절, 문장). 없으면 None. 근거가 없거나, 근거와 다른 글이거나, 앞의 카드가 이미 말한 단계면 매뉴얼에 없는 단계다."""
    out, used = [], []
    for x in items:
        cited = [(k, saved) for k, s in cites(x, facts) if (saved := original(k, s, sections))]
        got = next((c for c in cited if c[0] in sections and _find(sections[c[0]], c[1]) is not None and _backed(x["text"], *c, sections)
                    and not any(c == d and (F.within(t, x["text"]) or F.within(x["text"], t)) for d, t in used)), None)
        used += [(got, x["text"])] if got else []
        out.append(got)
    return out


def every(r, first, facts, sections):
    """「순서 맞추기」의 단계를 매뉴얼에 적힌 차례로. [{"item": 카드 또는 None, "text", "sentence": 매뉴얼의 문장 또는 "", "facts", "source_section", "mark"}]
    item 이 None 이면 카드에 없는 단계이고, sentence 가 비었으면 매뉴얼에 없는 단계다. first: 처음 초안에 있던 카드의 글. 정리 자료의 문장과 같은 것만 쓴다."""
    items = r.get("items") or []
    cited = backing(items, facts, sections)
    homes = {(c[0], W.time(*c, sections)) for c in cited if c}
    got = laid([(x, [c] if c else []) for x, c in zip(items, cited)], facts, sections, label=SKIPPED, need=1 if len(homes) == 1 else 2)
    out = [m or {"item": x, "text": x["text"], "sentence": c[1] if c else "", "facts": x.get("facts") or [], "source_section": c[0] if c else x["source_section"], "mark": "" if c else OWN}
           for x, m in got for c in [next((c for y, c in zip(items, cited) if y is x), None)]]
    have = lambda k, s: any(y["source_section"] == k and y["sentence"] and _find(sections[k], y["sentence"]) == _find(sections[k], s) for y in out)
    only, lost = W.titles(sections), []
    if len(homes) == 1 and not any(y["mark"] == SKIPPED for y in out) and not any(c and _find(sections[c[0]], c[1]) in {_find(sections[c[0]], u) for u in chain} for c in cited for chain in (chains(c[0], facts, sections) if c else ())):
        lost = [f for f in facts if f.get("kind") == "step" and (f["source_section"], W.time(f["source_section"], f["sentence"], sections)) in homes and f["sentence"] not in only.get(f["source_section"], ())]      # 차례를 글자로 알 수 없는 절은 정리 자료의 단계로 본다
    lost += [f for t in first or () if t.strip() for f in facts if F.same_key(t) == F.same_key(f["sentence"]) or F.within(t, f["sentence"])][:20]
    for f in lost:
        k, s = f["source_section"], f["sentence"]
        if (s := original(k, s, sections)) and _find(sections[k], s) is not None and not have(k, s):
            at = next((n for n, y in enumerate(out) if y["sentence"] and seat(y["source_section"], y["sentence"], sections) > seat(k, s, sections)), len(out))
            out.insert(at, row(k, s, facts, mark=SKIPPED))
    return out


def whole(r, rows):
    """매뉴얼의 단계가 모두 있고, 매뉴얼에 없는 단계가 없고, 놓은 차례도 매뉴얼과 같은가."""
    return [x["item"] for x in rows] == r["items"] and not any(x["mark"] for x in rows)


def honest(text, r, rows):
    """맞힌 뒤의 글. 빠진 단계나 매뉴얼에 없는 단계가 있으면 매뉴얼의 차례와 같다고 말하지 않는다."""
    if whole(r, rows):
        return text
    n, own = sum(x["item"] is None for x in rows), sum(x["mark"] == OWN for x in rows)
    kept = " ".join(s for s in re.split(r"(?<=[.!?])\s+", text) if not _CLAIM.search(s))
    return " ".join(filter(None, [kept, "놓은 단계의 차례는 맞습니다." if not own and [x["item"] for x in rows if x["item"]] == r["items"] else "",
                                  f"매뉴얼에는 이 게임에서 놓지 않은 단계가 {n}개 더 있습니다. 아래에 제자리대로 적었습니다." if n else "",
                                  f"놓은 것 가운데 {own}개는 매뉴얼에 없는 단계입니다. 아래에 표시했습니다." if own else ""]))


# ---- 초안을 받을 때 -------------------------------------------------------------
def arrange(kind, content, made, facts, sections):
    """엔진이 돌려준 초안의 줄을 매뉴얼의 차례로 다시 놓는다. 자리로 적힌 것(근거, 까닭, 사진 칸, AI가 쓴 칸)도 함께 옮긴다. 담당자는 처음부터 매뉴얼의 차례로 된 초안을 본다."""
    basis = made.get("basis") if isinstance(made.get("basis"), dict) else {}
    by = {f["id"]: (f["source_section"], f["sentence"]) for f in facts}
    of = lambda p, x: [(b["source_section"], b["sentence"]) for b in basis.get(p) or []] or [by[i] for i in (x.get("facts") or [] if isinstance(x, dict) else ()) if i in by]

    def turn(path, rows, cited):
        """목록 하나를 옮긴다."""
        ranked = [(n, sorted(c, key=lambda y: seat(*y, sections) or (len(sections), 0))) for n, c in enumerate(cited)]
        order, last = [], (-1, -1)
        for n, c in ranked:
            last = next((p for y in c if (p := seat(*y, sections))), last)
            order.append(((*last, n), n))
        order = [n for _, n in sorted(order)]
        if order == list(range(len(rows))):
            return rows
        to = {f"{path}/{old}": f"{path}/{new}" for new, old in enumerate(order)}
        head = lambda p: next((new + p[len(old):] for old, new in to.items() if p == old or p.startswith(old + "/")), p)
        for k in ("basis", "why"):
            if isinstance(made.get(k), dict):
                made[k] = {head(p): v for p, v in made[k].items()}
        for k in ("unsourced", "by_model"):
            if isinstance(made.get(k), list):
                made[k] = [head(p) for p in made[k]]
        for x in made.get("photo_slots") or []:
            if isinstance(x, dict) and x.get("path") and head(x["path"]) != x["path"]:
                old = x["path"]
                x["path"] = head(old)
                x["where"] = re.sub(r"\d+", lambda _: str(int(x["path"].split("/")[path.count("/") + 1]) + 1), x.get("where") or "", count=1)
        basis.clear()
        basis.update(made.get("basis") or {})
        made["basis"] = basis
        return [rows[n] for n in order]

    def flow(text, cited):
        """여러 문장을 이어 붙인 글. 문장들이 그대로 이어져 있을 때만 매뉴얼의 차례로 바꾼다."""
        said = [heads.unmarked(s) for _, s in cited]
        put = sorted(range(len(cited)), key=lambda n: seat(*cited[n], sections) or (len(sections), n))
        return text.replace(" ".join(said), " ".join(said[n] for n in put)) if len(said) > 1 else text
    if kind == "quiz":
        lines = F.units(content["summary"])
        cited = [of(f"summary/{n}", None) for n in range(len(lines))]
        if len(lines) > 1 and any(cited):
            content["summary"] = " ".join(turn("summary", lines, cited))
        for q in content["questions"]:
            q["explanation"] = _REST.sub(lambda m: m[1] + "".join(f" “{t}”" for t in sorted(re.findall(r"“([^”]+)”", m[2]), key=lambda t: _said_at(t, [by[i] for i in q["facts"] if i in by], sections))), q["explanation"])
    elif kind == "video":
        for n, s in enumerate(content["scenes"]):
            s["narration"] = flow(s["narration"], of(f"scenes/{n}/narration", s))
        content["scenes"] = turn("scenes", content["scenes"], [of(f"scenes/{n}/narration", s) for n, s in enumerate(content["scenes"])])
    else:
        for i, r in enumerate(content["rounds"]):
            if r.get("clues"):
                r["clues"] = turn(f"rounds/{i}/clues", r["clues"], [of(f"rounds/{i}/clues/{j}", x) for j, x in enumerate(r["clues"])])
            if r.get("play") == "sequence" and r.get("items"):
                r["items"] = turn(f"rounds/{i}/items", r["items"], [of(f"rounds/{i}/items/{j}/text", x) for j, x in enumerate(r["items"])])
            for c in r.get("choices") or []:
                c["result"]["text"] = _REST.sub(lambda m: m[1] + "".join(f" “{t}”" for t in sorted(re.findall(r"“([^”]+)”", m[2]), key=lambda t: _said_at(t, [by[x] for x in c["facts"] if x in by], sections))), c["result"]["text"])
        L = content["lesson"]
        tail = len(L["steps"])                          # 끝에 붙인 근거 없는 줄은 끝에 둔다
        while tail > 1 and not basis.get(f"lesson/steps/{tail - 1}"):
            tail -= 1
        L["steps"] = turn("lesson/steps", L["steps"][:tail], [of(f"lesson/steps/{n}", None) for n in range(tail)]) + L["steps"][tail:]
        L["rules"] = turn("lesson/rules", L["rules"], [of(f"lesson/rules/{n}", x) for n, x in enumerate(L["rules"])])
    return content


_REST = re.compile(r"((?:다른 보기는 매뉴얼에 이렇게 적혀 있습니다|함께 적힌 내용도 지켜야 합니다)\.)((?:\s*“[^”]+”)+)")


def _said_at(quote, cited, sections):
    """따온 글이 매뉴얼에 적힌 자리. 앞에 때를 붙여 따온 글도 있다."""
    return next((seat(k, s, sections) or (len(sections), 0) for k, s in cited if tells(quote, s)), (len(sections), 0))


def tells(quote, s):
    """따온 글이 이 문장인가. 앞에 붙은 때는 보지 않는다."""
    key = lambda t: F.same_key(heads.unmarked(t)).rstrip(".")
    return bool(key(s)) and key(quote).endswith(key(s))
