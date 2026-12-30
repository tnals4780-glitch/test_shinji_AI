"""비워 둔 칸 나누기: 꼭 채울 칸과, 비우면 그 부분을 빼고 만들 수 있는 칸을 가른다."""
import copy
import re

from .content import BLANK, holes, walk

MIN = {"choices": 2, "questions": 1, "clues": 2, "pushes": 1, "intro": 2, "scenes": 1, "steps": 2, "rules": 1, "rounds": 1, "actions": 0, "items": 3}
NAME = {"choices": "이 선택지를", "questions": "이 문제를", "clues": "이 단서를", "pushes": "이 재촉을", "intro": "이 만화 컷을", "scenes": "이 장면을", "steps": "이 줄을", "rules": "이 규칙을", "actions": "이 행동을", "items": "이 항목을"}
DEFAULT_RESULT = {"title": "매뉴얼과 다른 선택", "text": "이렇게 하면 매뉴얼을 지키지 않은 것입니다. 아래 문장을 읽고 다시 골라 보세요."}

DEFAULT_GOOD = {"title": "매뉴얼대로 했습니다", "text": "매뉴얼에 적힌 대로 맞혔습니다. 실제로 일할 때도 아래 문장을 떠올려 주세요."}


def _drop(content, fields, where, i):
    """목록에서 하나를 빼고 뒤 순서를 가리키던 표시를 당긴다."""
    box = content
    for k in where.split("/"):
        box = box[int(k)] if isinstance(box, list) else box[k]
    del box[i]

    def move(p):
        m = re.fullmatch(re.escape(where) + r"/(\d+)(.*)", p)
        return p if not m or int(m[1]) < i else None if int(m[1]) == i else f"{where}/{int(m[1]) - 1}{m[2]}"
    if fields is not None:
        fields["unsourced"] = [q for p in fields.get("unsourced") or [] if (q := move(p))]
        fields["read"] = {q: v for p, v in (fields.get("read") or {}).items() if (q := move(p))}
        fields["changed"] = {q: v for p, v in (fields.get("changed") or {}).items() if (q := move(p))}
        fields["photo_slots"] = [s | {"path": q} for s in fields.get("photo_slots") or [] if (q := move(s["path"]))]


def trim(kind, content, fields=None):
    """(내용, 표시) 빈 부분을 뺀 것. 넣은 것은 바꾸지 않는다."""
    content, fields = copy.deepcopy(content), copy.deepcopy(fields) if isinstance(fields, dict) else None

    def cut(where, may_go=lambda i, x: True):
        box = content
        for k in where.split("/"):
            box = box[int(k)] if isinstance(box, list) else box[k]
        gone = []
        for i in sorted((i for i, x in enumerate(box) if holes(x) and may_go(i, x)), key=lambda i: (-holes(box[i]), -i)):
            if len(box) - len(gone) > MIN[where.rsplit("/", 1)[-1]]:
                gone.append(i)
        for i in sorted(gone, reverse=True):
            _drop(content, fields, where, i)
            yield i
    if kind == "quiz":
        for n, q in enumerate(content["questions"]):
            for i in cut(f"questions/{n}/choices", lambda i, _: i != q["correct_index"]):
                q["correct_index"] -= i < q["correct_index"]
        list(cut("questions"))
    elif kind == "video":
        list(cut("scenes"))
    else:
        list(cut("intro"))
        for n, r in enumerate(content["rounds"]):
            at = f"rounds/{n}"
            if r.get("play"):
                for k, text in DEFAULT_GOOD.items():
                    r["good"][k] = r["good"][k] if r["good"][k].strip() else text
                for side in ((True, False) if r["play"] == "find" else (None,)):      # 어긋나는 것과 맞는 것이 하나씩은 남아야 한다
                    same = [x for x in r["items"] if x.get("wrong") is side]
                    if side is None or len(same) > 1:
                        spared = min(same, key=holes)["id"] if side is not None else None
                        list(cut(f"{at}/items", lambda i, x: x.get("wrong") is side and x["id"] != spared))
                continue
            for c in r["choices"]:                      # 결과 글은 지어내지 않고 어느 매뉴얼에나 맞는 말로 채운다
                for k, text in DEFAULT_RESULT.items():
                    if not c["correct"] and not c["result"][k].strip():
                        c["result"][k] = text
            for c in r["clues"]:                        # 비우면 매뉴얼 문장을 그대로 보여 준다
                if not c["detail"].strip():
                    c["detail"] = c["card"]
            list(cut(f"{at}/actions")) if r.get("actions") else None
            clues = {c["id"] for c in r["clues"]}
            wrong = [c for c in r["choices"] if not c["correct"]]
            list(cut(f"{at}/choices", lambda i, x: not x["correct"] and len(wrong) > 1))
            list(cut(f"{at}/pushes"))
            list(cut(f"{at}/clues", lambda i, x: not any([a["clue"] for a in p["answers"]] == [x["id"]] for p in r["pushes"])))
            gone = clues - {c["id"] for c in r["clues"]}
            for p in r["pushes"]:
                p["answers"] = [a for a in p["answers"] if a["clue"] not in gone] or p["answers"]
            have = {c["id"] for c in r["choices"]}
            for i in reversed([i for i, a in enumerate(r.get("actions") or []) if a["choice"] not in have]):
                _drop(content, fields, f"{at}/actions", i)
        for k in ("lesson/steps", "lesson/rules"):
            list(cut(k))
    return content, fields


def spare(kind, content):
    """{경로: 비우면 어떻게 되는지} 지금 비어 있지만 꼭 채우지 않아도 되는 칸."""
    try:
        empty = [p for p, s in walk(content) if not s.strip() or BLANK in s]
        # 빈칸마다 이름표를 붙여 빼 보고, 그래도 비어 있는 것만 꼭 채울 칸으로 본다
        after, fields = trim(kind, content, {"changed": {p: p for p in empty}})
        still, now, out = {p for p, s in walk(after) if not s.strip() or BLANK in s}, {v: k for k, v in fields["changed"].items()}, {}
        for p in empty:
            if p not in now:
                part = next((k for k in reversed(p.split("/")) if k in NAME), None)
                out[p] = f"비우면 {NAME.get(part, '이 부분을')} 빼고 만듭니다"
            elif now[p] not in still:
                out[p] = "비우면 앱이 정해진 글로 채웁니다"
        return out
    except (KeyError, TypeError, IndexError, AttributeError):
        return {}
