"""새 판과 이전 판을 같은 매뉴얼, 같은 씨앗으로 나란히 돌리고 만들어진 글을 그대로 남긴다.

  python -m local_ai.tests.final <new | old> <held | held2 | dev> [씨앗 ...]

held와 held2는 봉인해 둔 매뉴얼 3개씩(tests/heldout.py, heldout2.py)이다. held를 재고 나서 고친 것이 있어 마지막 점수는 held2로 잰다. dev는 고칠 때 쓴 매뉴얼이다.
결과는 logs/final-<판>-<묶음>.md(읽는 글)와 .json(원본)이다.
"""
import importlib.util
import json
import random
import sys
import time

from local_ai import runtime_config as here
from local_ai.evaluate import _forbid_external
from local_ai.tests import heldout, heldout2, manuals


def load(which):
    OLD = here.ROOT / "versions" / (which if which != "old" else "1.1-007fe83b")
    if which == "new":
        import local_ai
        return local_ai
    spec = importlib.util.spec_from_file_location("local_ai_old", OLD / "__init__.py", submodule_search_locations=[str(OLD)])
    package = sys.modules["local_ai_old"] = importlib.util.module_from_spec(spec)
    # 옛 판도 지금 폴더의 모델과 실행 파일을 쓴다
    sub = importlib.util.spec_from_file_location("local_ai_old.runtime_config", OLD / "runtime_config.py")
    settings = sys.modules["local_ai_old.runtime_config"] = importlib.util.module_from_spec(sub)
    sub.loader.exec_module(settings)
    for name in ("MODELS", "SERVER", "CACHE", "LOGS", "TMP"):
        setattr(settings, name, getattr(here, name))
    spec.loader.exec_module(package)
    return package


def ready(engine, patience=600):
    """앱이 모델을 쓰고 있으면 끝날 때까지 기다린다."""
    end = time.monotonic() + patience
    while True:
        try:
            return engine.ask("judge", [{"role": "user", "content": "준비"}], {"type": "string", "enum": ["예"]})
        except Exception as e:
            if "다른 프로그램" not in str(e) or time.monotonic() > end:
                raise
            time.sleep(2)


def texts(game, quiz, video):
    """(자리, 글) 사람이 읽을 순서대로. 매뉴얼 원문만 들어가는 칸은 빼지 않고 함께 적는다."""
    e = game["episode"]
    r = e["rounds"][0]
    yield "게임 제목", e["title"]
    yield "게임 소개", e["tagline"]
    yield "첫마디", r["order"]["line"]
    for c in r["clues"]:
        yield "단서", f"{c['name']} | {c['detail']}  〔카드: {c['card']}〕"
    for p in r["pushes"]:
        yield "재촉→대답→반응", f"{p['line']} → {p['answers'][0]['reply']} → {p['comeback']}"
    for c in r["choices"]:
        yield "선택 " + ("O" if c["correct"] else "X"), f"{c['text']} ⇒ {c['result']['title']}: {c['result']['text']}"
    for q in quiz["questions"]:
        yield "퀴즈", q["prompt"] + "".join(f"\n    - {'(정답) ' if n == q['correct_index'] else ''}{c}" for n, c in enumerate(q["choices"]))
    for s in video["video"]["scenes"]:
        yield "자막", f"{s['caption']}  〔해설: {s['narration']}〕"


def blanks(game, quiz, video):
    r = game["episode"]["rounds"][0]
    cells = [c[k] for c in r["clues"] for k in ("name", "detail")] + [p["line"] for p in r["pushes"]]
    cells += [v for c in r["choices"] for v in (c["text"], c["result"]["title"], c["result"]["text"])]
    cells += [v for q in quiz["questions"] for v in (q["prompt"], *q["choices"])] + [s["caption"] for s in video["video"]["scenes"]]
    return sum(not c.strip() for c in cells)


def verbatim(game, quiz, video, sections):
    """원문이어야 하는데 원문과 다른 칸의 수."""
    body, r = "\n".join(sections.values()), game["episode"]["rounds"][0]
    must = [c["card"] for c in r["clues"]] + [x["text"] for x in game["episode"]["lesson"]["rules"]] + [s["narration"] for s in video["video"]["scenes"]]
    must += [q["choices"][q["correct_index"]] for q in quiz["questions"]]
    must += [q["explanation"].split("“")[1].rstrip("”") for q in quiz["questions"]] + [p["answers"][0]["reply"].split("“")[1].split("”")[0] for p in r["pushes"]]
    return sum(m.rstrip("…") not in body for m in must)


def main(which, group, *seeds):
    sys.addaudithook(_forbid_external)
    ai = load(which)
    engine = sys.modules[ai.__name__ + ".engine"]
    chosen = {"held": heldout, "held2": heldout2}[group].HELDOUT if group != "dev" else [manuals.MANUALS[n][:2] for n in (5, 1, 2)]
    ready(engine)
    from episode_format import validate_episode
    original, rows, lines = random.Random, [], [f"# {ai.VERSION} · {group}\n"]
    for seed in map(int, seeds or ("1", "2")):
        for title, sections, *_ in chosen:
            clock = [time.monotonic()]
            facts = ai.organize(title, sections)["items"]
            for n, f in enumerate(facts, 1):
                f["id"] = f"F{n}"
            clock.append(time.monotonic())
            made = []
            random.Random = lambda *a: original(seed)
            try:
                for name in ("make_game", "make_quiz", "make_video"):
                    made.append(getattr(ai, name)(title, facts, source=manuals.SOURCE))
                    clock.append(time.monotonic())
            finally:
                random.Random = original
            row = {"title": title, "seed": seed, "blanks": blanks(*made), "mismatch": verbatim(*made, sections), "seconds": [round(b - a, 1) for a, b in zip(clock, clock[1:])],
                   "format_errors": validate_episode(made[0]["episode"], sections, []), "marked": [m.get("unsourced") for m in made], "made": made}
            rows.append(row)
            print(title, seed, "빈칸", row["blanks"], "원문과 다름", row["mismatch"], "형식 오류", len(row["format_errors"]), "초", row["seconds"], round(sum(row["seconds"])), flush=True)
            lines.append(f"\n## {title} (씨앗 {seed})\n빈칸 {row['blanks']}, 걸린 시간 {round(sum(row['seconds']))}초, 표시한 칸 {row['marked'] if which == 'new' else '-'}\n")
            lines += [f"- {where}: {words}" for where, words in texts(*made)]
    engine.QUEUE.drop()
    path = here.LOGS / f"final-{which}-{group}"
    here.Path(f"{path}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    here.Path(f"{path}.json").write_text(json.dumps({"engine": ai.VERSION, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
