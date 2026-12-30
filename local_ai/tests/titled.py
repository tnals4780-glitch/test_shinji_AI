"""제목이 빠진 글을 모두 센다. 문장마다 손으로 적어 둔 제목(content_title.py)이 그 문장을 쓴 글에 드러나는지 본다.

  python -m local_ai.tests.titled [씨앗 수] [파일]     모델 없이. 모델의 답은 정해 둔 글로 대신한다
  python -m local_ai.tests.titled model [파일]             로컬 AI로 한 벌씩 만들어 세고, 글을 logs/titled-<판>.md에 남긴다
"""
import contextlib
import importlib
import json
import random
import re
import sys
from collections import Counter
from unittest import mock

import local_ai
from local_ai import facts, flip, heads, limits, links, runtime_config as here
from local_ai.tests import content_title
from local_ai.tests.manuals import SOURCE

NAMES = ("talk", "sequence", "find", "quiz", "video")


def items_of(title, sections, use_model=False):
    items = local_ai.organize(title, sections, use_model=use_model)["items"]
    return [f | {"id": f"F{n}"} for n, f in enumerate(items, 1)]


def make(name, title, items, sections, **more):
    if name in ("quiz", "video"):
        return getattr(local_ai, f"make_{name}")(title, items, sections=sections, around=items, **more)
    return local_ai.make_game(title, items, source=SOURCE, play=name, sections=sections, around=items, **more)


def places(name, made):
    """[(어디, 그 자리에 보이는 글, 근거 번호들)]. 직원이 한 번에 보는 글 단위다."""
    if name == "quiz":
        for n, q in enumerate(made["questions"], 1):
            alone = q["choices"] if q["prompt"].startswith("‘") else []  # 보기마다 제 제목을 적은 문제
            yield f"문제 {n} 질문과 보기", "\n".join([q["prompt"], *alone]), q["facts"]
            yield f"문제 {n} 해설", q["explanation"], q["facts"]
    elif name == "video":
        for n, s in enumerate(made["video"]["scenes"], 1):
            yield f"장면 {n} 자막", s["caption"], s["facts"]
            yield f"장면 {n} 해설", s["narration"], s["facts"]
    else:
        e, r = made["episode"], made["episode"]["rounds"][0]
        # 이야기의 첫마디와 물음은 고르는 규칙의 제목을 적는다. 다른 제목의 단서는 단서 글에 제 제목이 있는지 따로 본다
        every = sorted(facts.cited(r["choices"] if name == "talk" else r))
        own = {f for x in r.get("items", []) for f in x["facts"]} if name == "find" and "」" not in r["question"] and r["when"] == "작업하는 중" else set()
        for x in r["items"] if own else ():  # 보기마다 제 제목을 적은 놀이
            yield f"살펴볼 곳 {x['name']}", x["text"], x["facts"][:1]
        for where, words in () if own else (("첫마디", r["order"]["line"]), ("마지막 물음", r["question"]), ("소개", e["tagline"])):
            yield where, words, every
        for c in r.get("clues", []):
            yield f"단서 {c['name']}", c["detail"], c["facts"]
        for n, c in enumerate(r.get("choices", []), 1):
            yield f"선택지 {n}의 결과", c["result"]["text"], c["facts"]
        for n, x in enumerate(e["lesson"]["rules"], 1):
            yield f"배운 규칙 {n}", x["text"], x["facts"]


def sources(made):
    """[(자리, 글, 근거들)]. 직원이 보는 글 가운데 근거를 돌려주어야 하는 것 모두."""
    basis = made["basis"]
    out = []
    if "questions" in made:
        for n, q in enumerate(made["questions"]):
            out += [(f"questions/{n}/choices/{i}", c) for i, c in enumerate(q["choices"])] + [(f"questions/{n}/explanation", q["explanation"])]
        out += [(k, made["summary"]) for k in basis if k.startswith("summary/")]
    elif "video" in made:
        out = [(f"scenes/{n}/{k}", x[k]) for n, x in enumerate(made["video"]["scenes"]) for k in ("caption", "narration")]
    else:
        one, lesson = made["episode"]["rounds"][0], made["episode"]["lesson"]
        out = [(f"rounds/0/clues/{n}", c["card"]) for n, c in enumerate(one.get("clues", []))]
        for n, x in enumerate(one.get("pushes", [])):
            out += [(f"rounds/0/pushes/{n}/line", x["line"]), (f"rounds/0/pushes/{n}/answers/0/reply", x["answers"][0]["reply"])]
        for k in ("choices", "items"):
            for n, x in enumerate(one.get(k, [])):
                out.append((f"rounds/0/{k}/{n}/text", x["text"]))
                if "result" in x:
                    out.append((f"rounds/0/{k}/{n}/result/text", x["result"]["text"]))
                if "harm" in x:
                    out.append((f"rounds/0/{k}/{n}/harm", x["harm"]))
        out += [(f"lesson/steps/{n}", x) for n, x in enumerate(lesson["steps"])] + [(f"lesson/rules/{n}", x["text"]) for n, x in enumerate(lesson["rules"])]
    return [(k, words, basis.get(k)) for k, words in out]


def _made(root):
    """근거 문장 하나로 만들 수 있는 글 모두. 엔진이 돌려준 번호와 따로, 그 문장을 다시 바꿔 본다."""
    s = links.bare(root["sentence"])
    acts = [a for _, a in flip.flips(s)] + [a for a in (flip.parse(s),) if a]
    out = {s, *(t for t, _ in limits.wrong_values(s)), *(f() for a in acts for f in (a.say, a.will, a.doing))}
    lead = flip.condition(s)
    return {facts.flat(x) for x in out | {x[len(lead):] for x in out if lead and x.startswith(lead)}}


def grounded(where, words, roots):
    """이 글이 돌려준 근거에서 나왔는지. 나왔으면 빈 글, 아니면 까닭."""
    if roots is None:
        return "근거 자리가 없음"
    if not words:
        return "빈 글에 근거가 있음" if roots else ""
    if not roots:                                                # "정전됐을 때는 이렇게 한다.", "헷갈리면 매뉴얼을 다시 본다."
        if where.endswith("result/text") and re.search(r"(?:의 일|지킬 내용)이다\.\s*$", words):  # 담당자가 채울 빈 선택지
            return ""
        return "" if re.search(r"steps/\d+$", where) and re.search(r"이렇게 한다\.$|」$|다시 본다\.$|때$", words) else "근거가 비었음"
    text = facts.flat(words)
    if re.search(r"(?:choices|items)/\d+(?:/text)?$|caption$", where):
        when = facts.flat(roots[0]["when"])
        bodies = {text, text.removeprefix(when), text.removeprefix(when).removeprefix("의일")}
        if len(roots) == 1:
            can = _made(roots[0])
            if bodies & can or where.endswith("caption") and any(len(b) > 4 and any(b in m for m in can) for b in bodies):
                return ""
        elif len(roots) == 2:                                     # 차례를 바꾸거나 다른 조건의 일을 붙인 오답
            a, b = (links.bare(x["sentence"]) for x in roots)
            for first, then in ((a, b), (b, a)):
                act, lead, other = flip.parse(first), flip.condition(first), flip.condition(then)
                if act and facts.flat(f"{act.head}{act.stem}기 전에 {then}") in bodies or lead and other and facts.flat(lead + then[len(other):]) in bodies | {facts.flat(lead) + b for b in bodies}:
                    return ""
        return "이 문장에서 나올 수 없는 글"
    if where.endswith("line"):
        said = [facts.flat(f()) for _, a in flip.flips(links.bare(roots[0]["sentence"])) for f in (a.lets, a.shall)]
        # 재촉하는 말은 앞의 조건을 떼기도 한다. 끝에서 여섯 글자까지는 같아야 한다
        return "" if any(t[-6:] in text for t in said) else "이 문장에서 나올 수 없는 말"
    if where.endswith("harm"):
        return "" if words == roots[0]["sentence"] else "다친 일이 다름"
    lost = [x["sentence"] for x in roots if facts.flat(links.bare(x["sentence"]))[:40] not in text]
    return f"글에 없는 근거 {lost}" if lost else ""


def readable(name, made):
    """사람이 모두 읽을 글. 직원이 보는 차례대로다."""
    if name == "quiz":
        out = [f"- 요약: {made['summary']}"]
        for q in made["questions"]:
            out += [f"- Q {q['prompt']}", *(f"    - {'O' if n == q['correct_index'] else 'X'} {c}" for n, c in enumerate(q["choices"])), f"    - 해설: {q['explanation']}"]
    elif name == "video":
        out = [f"- {s['caption']} 〔{s['narration']}〕" for s in made["video"]["scenes"]]
    else:
        e, r = made["episode"], made["episode"]["rounds"][0]
        out = [f"- {e['title']} / {e['tagline']}", f"- 〔{r['when']}〕 {r['order']['line']}", *(f"- 단서: {c['detail']} 〔{c['card']}〕" for c in r.get("clues", [])),
               *(f"- 재촉: {p['line']} → {p['answers'][0]['reply']}" for p in r.get("pushes", [])), f"- 물음: {r['question']}",
               *(f"    - {'O' if c['correct'] else 'X'} {c['text']} ⇒ {c['result']['text']}" + (f" 〔{c['harm']}〕" if c.get("harm") else "") for c in r.get("choices", [])),
               *(f"    - {'X' if x.get('wrong') else 'O'} {x.get('name', '')} | {x['text']}" for x in r.get("items", [])), "- 배운 것: " + " / ".join(x["text"] for x in e["lesson"]["rules"])]
    return [*out, "- 넣지 못한 규칙: " + " / ".join(x["sentence"] for x in made["left_out"])]


def opposite(choices, right):
    """정답과 띄어쓰기나 마침표만 다른 오답."""
    flat = lambda s: re.sub(r"[\W_]+", "", s)
    return [c for n, c in enumerate(choices) if n != right and flat(c) == flat(choices[right])]


def check(name, made, items, want, never, count, bad, title, whole=""):
    for line in readable(name, made)[:-1]:
        if " | " in re.sub(r"^    - [XO] .*? \| ", "", line):
            bad.append((title, name, "표의 줄이 그대로", line))
    known = {f["id"]: f["sentence"] for f in items}
    for where, words, roots in sources(made):
        count["근거를 본 글"] += 1
        if why := grounded(where, words, roots):
            bad.append((title, name, where, why, words, roots))
        for x in roots or ():
            count["근거"] += 1
            if x["id"] and (x["id"] not in known or x["sentence"] not in known[x["id"]]):
                bad.append((title, name, where, "번호의 문장이 다름", x))
            if name == "quiz" and x["id"] and where[0] == "q" and x["id"] not in made["questions"][int(where.split("/")[1])]["facts"]:
                bad.append((title, name, where, "facts에 없는 번호", x))
            row = known.get(x["id"], x["sentence"])                # 표의 줄이면 줄 전체로 손으로 적은 제목을 찾는다
            for t in next((v for k, v in want.items() if k in row), []):
                if t != whole and not heads.shown(t, x["when"]):
                    bad.append((title, name, where, "근거의 때가 다름", t, x))
    for where, words, ids in places(name, made):
        count["살펴본 글"] += 1
        for s in {known[i] for i in ids if i in known}:
            for t in next((v for k, v in want.items() if k in s), []):
                count["견준 제목"] += 1
                if t != whole and not heads.shown(t, words):
                    bad.append((title, name, where, "제목 빠짐", t, words))
        for s in {known[i] for i in ids if i in known}:
            if any(k in s for k in never):
                bad.append((title, name, where, "가릴 수 없는 문장을 씀", s, words))
    if name == "quiz":
        for q in made["questions"]:
            if same := opposite(q["choices"], q["correct_index"]):
                bad.append((title, name, q["prompt"], "정답과 같은 오답", same, q["choices"]))
        # 요약은 근거 번호가 없으므로 문장으로 찾는다
        for s in {f["sentence"] for f in items}:
            if (b := links.bare(s).rstrip(".")) in made["summary"]:
                before = made["summary"][:made["summary"].index(b)].rsplit(". ", 1)[-1]
                for t in next((v for k, v in want.items() if k in s), []):
                    count["견준 제목"] += 1
                    if t != whole and not heads.shown(t, before + b):
                        bad.append((title, name, "요약", "제목 빠짐", t, made["summary"]))
    elif name == "talk":
        r = made["episode"]["rounds"][0]
        texts = [c["text"] for c in r["choices"]]
        if same := opposite(texts, [c["correct"] for c in r["choices"]].index(True)):
            bad.append((title, name, "선택지", "정답과 같은 오답", same, texts))


@contextlib.contextmanager
def without_model():
    """모델이 하는 일을 정해 둔 답으로 대신한다. 푸는 검사는 늘 맞히고, 상황은 제목을 말하지 않는 글이다."""
    quiet = lambda say: contextlib.nullcontext()
    mods = [sys.modules[f"local_ai.{m}"] for m in ("quiz", "game", "video")]
    with contextlib.ExitStack() as s:
        for m in mods:
            s.enter_context(mock.patch.object(m, "job", quiet))
        for m in mods[:2]:
            s.enter_context(mock.patch.object(m, "situation", return_value="일을 하려고 자리에 왔습니다. 어떻게 해야 할까요?"))
        s.enter_context(mock.patch.object(mods[0], "solve", lambda *a: sys._getframe(1).f_locals["answer"]))
        s.enter_context(mock.patch.object(sys.modules["local_ai.text"], "ask", side_effect=ValueError))
        yield


class Chosen(content_title.Sections):
    """담당자가 고른 것까지 든 절. marks는 {절: {줄: True/False}}다."""
    marks = {}


def prepared(body, more):
    """(절, 늘 지키는 일로 고른 절들). more는 매뉴얼 다섯째 칸의 {"marks": …, "always": …}다. 일부러 잘못 고른 것도 넣는다."""
    plain = content_title.sections(body)
    out = Chosen(plain)
    out.levels, out.marks = plain.levels, more.get("marks", {})
    for k in [*out.marks, *more.get("always", ())]:
        assert k in out, k
    assert all(any(x.strip() == s for x in out[k].split("\n")) for k, v in out.marks.items() for s in v), out.marks
    return out, more.get("always", ())


def run(seeds=20, manuals=content_title.MANUALS):
    count, bad = Counter(), []
    with without_model():
        for title, body, want, never, *more in manuals:
            sections, always = prepared(body, *more or [{}])
            items = items_of(title, sections)
            if whole := heads.common(sections, title):  # 문장마다 되풀이하지 않는 매뉴얼 이름. 때나 상태가 섞였는지 사람이 본다
                count[f"되풀이하지 않은 제목 {whole}"] += 1
            for k in want:  # 손으로 적은 말이 매뉴얼에 있는지
                assert any(k in f["sentence"] for f in items), (title, k)
            for name in NAMES:
                for seed in range(seeds):
                    random.seed(f"{title}{name}{seed}")
                    try:
                        made = make(name, title, items, sections, always=always)
                    except local_ai.GenerationUnavailable:
                        count[f"{name} 만들지 않음"] += 1
                        continue
                    count[f"{name} 만듦"] += 1
                    check(name, made, items, want, never, count, bad, title, whole)
    return count, bad


def main(mode="20", which="content_title"):
    """which는 매뉴얼이 든 파일 이름이다. content_title은 고치면서 쓴 것이다."""
    rows = importlib.import_module(f"local_ai.tests.{which}").MANUALS
    if mode != "model":
        count, bad = run(int(mode), rows)
    else:
        from local_ai.evaluate import _forbid_external
        from local_ai.tests import final
        sys.addaudithook(_forbid_external)
        engine = sys.modules["local_ai.engine"]
        final.ready(engine)
        count, bad, raw, lines = Counter(), [], [], [f"# {local_ai.VERSION}"]
        for title, body, want, never, *more in rows:
            sections, always = prepared(body, *more or [{}])
            items = items_of(title, sections, True)
            tell = lambda made: [f"  [{k}] {words}  ◀ " + (" + ".join(f"{x['id'] or '번호 없음'} {x['sentence']} ({x['when'] or '때 없음'})" for x in roots or ()) or "근거 없음") for k, words, roots in sources(made)]
            whole = heads.common(sections, title)
            lines.append(f"\n## {title}" + (f" (되풀이하지 않은 제목: {whole})" if whole else ""))
            for name in NAMES:
                try:
                    made = make(name, title, items, sections, always=always)
                except local_ai.GenerationUnavailable as e:
                    count[f"{name} 만들지 않음"] += 1
                    lines.append(f"\n### {name}: 만들지 않음. {e}")
                    continue
                count[f"{name} 만듦"] += 1
                check(name, made, items, want, never, count, bad, title, whole)
                raw.append({"title": title, "kind": name, "made": made})
                lines += [f"\n### {name}", *readable(name, made), "- 자리마다 돌려준 근거", *tell(made)]
        engine.QUEUE.drop()
        (here.LOGS / f"titled-{local_ai.VERSION}-{which}.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
        (here.LOGS / f"titled-{local_ai.VERSION}-{which}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(local_ai.VERSION, dict(count))
    print("잘못", len(bad), dict(Counter((b[1], b[3]) for b in bad)))
    for b in list(dict.fromkeys(map(str, bad)))[:25]:
        print(" ", b[:400])
    return bad


if __name__ == "__main__":
    sys.exit(bool(main(*sys.argv[1:])))
