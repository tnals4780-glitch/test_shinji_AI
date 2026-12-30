"""정답과 오답이 매뉴얼과 맞는지. 초안을 만들 때 어느 보기가 매뉴얼대로이고 어느 것이 일부러 바꾼 오답인지 적어 두고, 사람이 고친 정답은 근거 문장과 견준다.
어긋나면 막고, 가릴 수 없으면 정답과 근거 원문을 나란히 놓고 담당자와 검수자에게 각각 묻는다."""
import re

from . import acts as A
from . import facts as F
from . import shown
from . import whens as W

# 문장 안에 적힌 때와 조건. ‘바늘이 0이 아니면’, ‘기계가 멈춘 뒤’, ‘전원을 끄고 자물쇠를 건 다음’
_CLAUSE = re.compile(rf"[^,.;\n]*?[가-힣](?:으면|면(?!\s*{A._NOT}|\s*안\s?[되됩된])|\s때(?:에는|는|에|만)?|\s경우(?:에는|에|는)?|\s동안(?:에는|에)?|\s중에는?|\s?전(?:에는|에|까지)|\s(?:뒤|후|다음)(?:에는|에야|에|에만)?|까지)(?=[\s,]|$)")


def conditions(text):
    """문장 속에 적힌 때와 조건의 글."""
    return [m[0].strip() for m in _CLAUSE.finditer(F.shape(text)) if len(m[0].strip()) > 2]


def answers(kind, content):
    """[(자리, 물음, 글, 옳은 답인가, 조각, 하지 말라는 일을 고르는 문제인가)] 마지막 값은 물음을 읽어 낼 수 없으면 None"""
    from .wrongs import _FORBIDS, _PICK_BANNED
    turn = lambda ask: True if _PICK_BANNED.search(ask) else None if _FORBIDS.search(ask) else False
    if kind == "quiz":
        for i, q in enumerate(content["questions"]):
            for j, c in enumerate(q["choices"]):
                yield f"questions/{i}/choices/{j}", q["prompt"], c, j == q["correct_index"], q, turn(q["prompt"])
    for i, r in enumerate(content.get("rounds") or [] if kind == "game" else []):
        for j, x in enumerate(r.get("items") or []):
            yield f"rounds/{i}/items/{j}", "", x["text"], not x.get("wrong"), x, False
        for j, c in enumerate(r.get("choices") or []):
            yield f"rounds/{i}/choices/{j}", r["question"], c["text"], c["correct"], c, turn(r["question"])


def _cited(x, facts):
    return [f["sentence"] for f in facts if f["id"] in (x.get("facts") or [])]


def born(kind, content, facts):
    """초안의 보기마다 옳은 답으로 만든 것인지 일부러 바꾼 오답인지."""
    return [{"text": t, "ask": ask, "right": right, "turn": turn, "basis": _cited(x, facts)} for _, ask, t, right, x, turn in answers(kind, content) if t.strip()]


def swapped(kind, content, marks, facts):
    """[(자리, 까닭)] 초안의 오답을 정답으로, 정답을 오답으로 바꾼 것. 물음을 바꿨으면 바꾼 물음에 맞게 본다."""
    out = []
    for path, ask, t, right, x, turn in answers(kind, content):
        cited = set(_cited(x, facts))
        mine = [b for b in (marks if isinstance(marks, list) else ()) if (cited & set(b["basis"]) or not cited and not b["basis"]) and A.same(t, b["text"])]
        mine = [b for b in mine if F.same_key(ask) == F.same_key(b["ask"])] or [b | {"right": (b["right"] != b["turn"]) != turn} for b in mine if None not in (turn, b["turn"])]      # 물음이 다르면 하라는 일인지로 견준다
        if mine and all(right != b["right"] for b in mine):
            made = "매뉴얼대로 적은" if (not right) != bool(turn) else "일부러 매뉴얼과 다르게 바꾼"
            out.append((path, f"초안을 만들 때 {made} 글입니다. 이 물음의 {'옳은' if right else '틀린'} 답으로 쓸 수 없습니다. 근거는 ‘{' '.join(mine[0]['basis'])[:120]}’입니다. 처음대로 돌리거나 글을 고쳐 주세요."))
    return out


def lost(text, proof):
    """근거 문장 속의 때와 조건 가운데 글에 없는 것."""
    mine = F.pairs(text)
    return [c for c in conditions(proof) if len(F.pairs(c) & mine) < .6 * len(F.pairs(c))]


_LABEL = re.compile(r"「([^」]*)」의 일(?::|이다\.?)?\s*")


def supported(text, x, facts, sections, ask=""):
    """글자만 견주어 근거에 적힌 말이라고 할 수 있는가. 새 낱말이나 빠진 조건이 있으면 아니다."""
    from .wrongs import strange
    said = _cited(x, facts) or F.sentences(sections.get(x["source_section"], ""))
    names = " ".join(n for c in W._cited(x, facts) for n in W.over(*c, sections)[0])
    if any(F.same_key(n) not in F.same_key(names) for label in _LABEL.findall(text) for n in label.split(" > ")):
        return False                                    # 글에 적은 때가 근거의 제목에 없다
    text = _LABEL.sub("", text)
    if any(A.same(text, s) or F.same_key(text.rstrip(".")) == F.same_key(s.rstrip(".")) for s in said):
        return True
    near = [s for s in said if not strange(text, f"{s} {names}") and not shown.off(text, f"{s}\n{names}")[0] and not shown.flipped(text, s) and bool(A.NOT.search(text)) == bool(A.NOT.search(s))]
    return any(not lost(f"{ask} {text}", s) for s in near)      # 물음에 적힌 조건은 답에 되풀이하지 않아도 된다


def judge(kind, content, facts, sections):
    """([(자리, 까닭)] 막을 것, [(자리, 글, 물을 말, 맞으면 누를 말)] 가릴 수 없어 물을 것)"""
    from .content import BLANK
    from .wrongs import fitting
    stop, ask = [], []
    manual = [s for b in sections.values() for s in F.sentences(b)]
    banned = [s for s in manual if A.NOT.search(s)] + [s for rows in F.under(sections).values() for s in rows]
    for path, prompt, t, right, x, turn in answers(kind, content):
        if not t.strip() or BLANK in t:
            continue
        said, play = _cited(x, facts) or F.sentences(sections.get(x["source_section"], "")), "/items/" in path
        if not right and turn is False and (why := next((w for s in said if s not in banned and (w := fitting(t, s))), "")):
            stop.append((path, why))
            continue
        once = len({W.time(*c, sections) for c in W._cited(x, facts)}) < 2
        if right and turn is False:
            if not supported(t, x, facts, sections, prompt):
                gone = [c for s in said for c in lost(f"{prompt} {t}", s)] if any(len(F.pairs(t) & F.pairs(s)) > .5 * len(F.pairs(t)) for s in said) else []
                ask.append((path, t, "앱이 이 정답을 근거 원문과 같은 말이라고 확인하지 못했습니다." + (f" 근거에 있는 조건 「{'」, 「'.join(gone[:3])}」이 정답에 없습니다." if gone else ""), "정답이 근거 원문과 같은 뜻이고, 빠지거나 달라진 조건이 없습니다."))
        elif right and turn:
            if any(A.same(t, s) for s in said if s not in banned) and not shown.flipped(t, "\n".join(said)):
                stop.append((path, f"하면 안 되는 일을 묻는 문제인데, 이 정답은 매뉴얼에서 하라고 한 일입니다(‘{t[:60]}’). 정답을 다시 골라 주세요."))
            elif not any(shown.flipped(t, s) or A.same(t, s) for s in banned):
                ask.append((path, t, "앱이 이 정답을 매뉴얼에서 하지 말라고 한 일이라고 확인하지 못했습니다.", "이 정답은 근거 원문에서 하지 말라고 한 일입니다."))
        elif right:
            ask.append((path, t, "앱이 이 문제가 해야 할 일을 묻는지 하지 말아야 할 일을 묻는지 읽어 내지 못했습니다.", "이 물음에 이 정답이 맞고, 근거 원문과 어긋나지 않습니다."))
        elif turn and any(shown.flipped(t, s) for s in said):
            stop.append((path, f"하면 안 되는 일을 묻는 문제인데, 매뉴얼에서 하지 말라고 한 일(‘{t[:60]}’)이 틀린 답입니다. 정답을 다시 골라 주세요."))
        elif turn is False and once and not play and any(A.same(t, s) for s in said):
            stop.append((path, f"근거 문장과 같은 글(‘{t[:60]}’)이 틀린 답입니다. 옳은 답인지 다시 봐 주세요."))
        elif play and any(A.same(t, s) for s in said if s not in banned) and once:
            stop.append((path, f"근거 문장과 같은 글(‘{t[:60]}’)이 매뉴얼에 어긋나는 것으로 표시되어 있습니다."))
    for i, r in enumerate(content.get("rounds") or [] if kind == "game" else []):
        if r.get("play") == "sequence" and all(x["text"].strip() and BLANK not in x["text"] for x in r["items"]) and len({x["source_section"] for x in r["items"]}) == 1:
            rows = F.rows(sections.get(r["items"][0]["source_section"], ""))
            at = [next((n for n, s in enumerate(rows) if any(F.within(c, s) or F.within(s, c) for c in _cited(x, facts))), -1) for x in r["items"]]
            if -1 not in at and at != sorted(at):
                stop.append((f"rounds/{i}/items", "매뉴얼에 적힌 차례와 다릅니다. 차례를 되돌려 주세요."))
    return stop, ask
