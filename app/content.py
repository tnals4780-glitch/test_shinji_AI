"""매뉴얼 개정본, 콘텐츠(게임·퀴즈·영상 대본)의 초안과 검수, 직원 학습 기록."""
import copy
import difflib
import functools
import hashlib
import json
import re
import shutil

from psycopg.types.json import Jsonb

from episode_format import CATALOG, SCHEMA, validate_episode
from local_ai import heads

from . import facts as F
from . import kin as K
from . import acts, photos, steps
from . import cells as B
from . import told as T
from . import truth
from . import whens as W
from . import wrongs
from .photos import seen
from .db import Problem, one

KINDS = {"game": "게임", "quiz": "퀴즈", "video": "영상 대본"}
STATES = {"generating": "초안 만드는 중", "draft": "초안", "review": "검수 중", "published": "공개됨", "held": "개정으로 멈춤", "retired": "닫힘"}
BLANK = B.BLANK
CLIP = {None: "대본 승인됨, 영상 없음", "rendering": "대본 승인됨, 영상 만드는 중", "review": "영상 확인 필요", "failed": "영상 만들기 실패", "published": "영상 공개됨"}


def state_name(kind, state, clip=None):
    """영상은 대본이 승인되어도 영상 파일이 공개되기 전에는 직원에게 보이지 않는다."""
    return CLIP[clip] if kind == "video" and state == "published" else STATES[state]


ALLOWED = "(cardinality(m.departments) = 0 OR %(dept)s = ANY(m.departments))"
LIVE = f"""FROM courses c JOIN manual_versions v ON v.id = c.version_id JOIN manuals m ON m.id = v.manual_id
  WHERE c.state = 'published' AND {ALLOWED}"""
CLOSED = "지금은 볼 수 없습니다. 매뉴얼이 바뀌어 다시 확인하는 중이거나, 다른 부서 자료입니다."
HEADING = re.compile(r"#{1,4}\s+(?P<a>\S.*)|(?P<b>제\s*\d+\s*[장절조]\b.*|\d+(?:\.\d+)*[.)]\s+\S.*)")
PAGE = re.compile(r"\[쪽 (\d{1,4})\]")
LABEL = {"summary": "매뉴얼 요약", "title": "제목", "tagline": "표지 글", "cover": "표지 그림", "minutes": "걸리는 시간(분)", "image": "그림", "caption": "때와 장소",
         "speaker": "말하는 사람", "line": "대사", "when": "언제", "place": "장소 이름", "scene": "현장 그림", "question": "마지막에 묻는 말", "spot": "숨길 자리",
         "name": "이름표", "detail": "조사하면 보이는 글", "card": "단서 카드 문장", "source_section": "근거", "clue": "답이 되는 단서", "reply": "내 대답",
         "comeback": "막혔을 때 반응", "button": "버튼 글", "choice": "이어지는 선택지", "text": "글", "effect": "화면 효과", "sound_word": "그림 위 소리말",
         "prompt": "질문", "explanation": "해설", "narration": "설명 자막", "order": "첫마디", "result": "결과 장면", "lesson": "마무리", "intro": "도입 만화 컷",
         "rounds": "현장", "clues": "단서", "pushes": "재촉", "answers": "통하는 대답", "actions": "바로 저지를 수 있는 행동", "choices": "선택지", "steps": "기억할 순서",
         "rules": "배운 규칙", "questions": "문제", "scenes": "영상 장면", "items": "항목", "good": "모두 맞혔을 때", "harm": "이러면 무슨 일이 생기나요?", "play": "놀이", "wrong": "매뉴얼에 어긋남"}
PLAYS = {"talk": "이야기", "sequence": "순서 맞추기", "find": "잘못된 곳 찾기"}      # 게임 현장의 놀이 방식. 콘텐츠에 play 가 없으면 이야기다


# 저장소가 키 순서를 지키지 않으므로 화면과 목록은 이야기 순서로 다시 놓는다
ORDER = ["summary", "title", "tagline", "cover", "minutes", "intro", "when", "place", "scene", "labels", "order", "spot", "name", "detail", "card", "image", "speaker",
         "caption", "narration", "prompt", "line", "clue", "reply", "answers", "comeback", "clues", "pushes", "actions", "question", "text", "harm", "items", "good", "choices", "result",
         "explanation", "effect", "sound_word", "button", "choice", "steps", "rules", "rounds", "lesson", "questions", "scenes"]
_RANK = {k: n for n, k in enumerate(ORDER)}


def sha(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


# ---- 매뉴얼 ------------------------------------------------------------------

class Sections(dict):
    """{절 제목: 본문}. title 은 매뉴얼 제목, levels 는 제목마다 # 개수. 옛 판에는 # 개수가 남아 있지 않다(None).
    whens 는 담당자가 언제의 일인지 정한 것이다(whens.py). marks 와 always 는 그것을 로컬 AI가 읽는 모양으로 바꾼 것이다."""
    def __init__(self, rows=(), title="", levels=None, whens=None):
        super().__init__(rows)
        self.title, self.levels, self.whens = title, levels or {}, whens or {}

    @property
    def marks(self):
        return {k: v["lines"] for k, v in self.whens.items() if v.get("lines")}

    @property
    def always(self):
        return tuple(k for k, v in self.whens.items() if v.get("always"))


def split_manual(text):
    """제목 줄로 절을 나눈다. ({절 제목: 본문}, {절 제목: [[본문 위치, 쪽], ...]})"""
    text = text.replace("\r\n", "\n").replace("\x00", "").strip()
    if not 20 <= len(text) <= 60000:
        raise Problem(400, "매뉴얼 본문은 20자에서 60,000자까지 넣을 수 있습니다.")
    sections, pages, key, page = Sections(), {}, None, None
    lines = [x for line in text.split("\n") if (x := line.strip())]
    heads = _heads(lines)
    for line in lines:
        if m := PAGE.fullmatch(line):
            page = int(m[1])
            continue
        head = next(heads)
        if head:
            key, n = head, 2
            if key in sections:             # 같은 제목이 되풀이되는 문서가 흔하다
                while f"{key} ({n})" in sections:
                    n += 1
                key = f"{key} ({n})"
            sections[key], pages[key] = "", []
            sections.levels[key] = len(line) - len(line.lstrip("#")) or 1
        else:
            if key is None:
                key = "들어가며"
                sections[key], pages[key], sections.levels[key] = "", [], 1
            sections[key] += ("\n" if sections[key] else "")
            if page and (not pages[key] or pages[key][-1][1] != page):
                pages[key].append([len(sections[key]), page])
            sections[key] += line
    if not any(sections.values()):
        raise Problem(400, "본문을 찾지 못했습니다. 절 제목 아래에 내용을 적어 주세요.")
    if (n := sum(map(bool, sections.values()))) > 60:
        raise Problem(400, f"절이 {n}개입니다. 60개까지 한 번에 다룰 수 있으니 장별로 나누어 등록해 주세요.")
    return sections, pages          # 아래에 글이 없는 장 제목도 빈 절로 남긴다. 원문의 줄은 하나도 버리지 않는다


def _heads(lines):
    """줄마다 절 제목이면 그 이름, 본문이면 None. ‘1. 전원 차단’처럼 번호로 시작하는 줄은 제목일 수도 작업 순서일 수도 있어 앞뒤를 보고 정한다."""
    rows = []                       # [이름, 번호 모양, 번호]
    for line in lines:
        if PAGE.fullmatch(line):
            continue
        m = HEADING.fullmatch(line)
        if not m or len(line) > 80 or line.endswith(("다.", "요.", "오.")):
            rows.append((None, None, 0))
        else:
            n = re.match(r"((?:\d+\.)*)(\d+)([.)])\s", line)
            rows.append(((m["a"] or m["b"]).strip(), (n[1], n[3]) if n else None, int(n[2]) if n else 0))
    listing = False                 # 바로 앞 줄이 작업 순서의 한 줄이었나
    for i, (name, style, number) in enumerate(rows):
        after = rows[i + 1] if i + 1 < len(rows) else (None, None, 0)
        if style:
            follows = listing and rows[i - 1][1:] == (style, number - 1)
            alone = i + 1 == len(rows) or after[0] and (not after[1] or after[1:] == (style, number + 1))
            listing = bool(follows or alone)
        else:
            listing = False
        yield None if listing else name


def manual_text(sections, pages):
    """고치기 화면에 다시 넣을 본문. 쪽 표시를 되살린다."""
    out, last = [], None
    for key, body in sections.items():
        out.append(f"{'#' * (getattr(sections, 'levels', {}).get(key) or 1)} {key}")
        at = 0
        for line in body.split("\n"):
            for start, page in pages.get(key) or []:
                if start == at and page != last:
                    out.append(f"[쪽 {page}]")
                    last = page
            out.append(line)
            at += len(line) + 1
        out.append("")
    return "\n".join(out).strip()


def _add_version(db, user_id, manual_id, version, title, note, departments, file, sections, pages):
    vid = db.execute("""INSERT INTO manual_versions(manual_id, version, title, change_note, departments, source_file, content_sha256, created_by, whens)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                     (manual_id, version, title, note.strip()[:300], departments, file[:120], sha(list(sections.items())), user_id, Jsonb(getattr(sections, "whens", {})))).fetchone()["id"]
    for i, (key, body) in enumerate(sections.items()):
        db.execute("INSERT INTO sections(version_id, position, key, body, pages, level) VALUES (%s,%s,%s,%s,%s,%s)",
                   (vid, i, key, body, Jsonb(pages.get(key) or []), getattr(sections, "levels", {}).get(key, 1)))
    return vid


def clean_departments(raw):
    names = list(dict.fromkeys(" ".join(d.split()) for d in re.split(r"[,\n]", raw) if d.strip()))
    if len(names) > 20 or any(len(d) > 40 or d == "-" for d in names):
        raise Problem(400, "부서는 20개까지, 이름은 40자까지 넣을 수 있습니다.")
    return names


def _title(db, title, manual_id=None):
    title = " ".join(title.split())
    if seen(title) < 2 or len(title) > 120:
        raise Problem(400, "매뉴얼 제목은 2자에서 120자까지입니다.")
    db.execute("SELECT pg_advisory_xact_lock(hashtext('academy.title'))")          # 같은 제목을 동시에 올려도 하나만 통과한다
    if db.execute("""SELECT 1 FROM manuals m JOIN manual_versions v ON v.manual_id = m.id AND v.version = m.latest_version
            WHERE %s IN (m.title, v.title) AND m.id IS DISTINCT FROM %s""", (title, manual_id)).fetchone():      # 새 판을 새 매뉴얼로 올리면 옛 판이 계속 공개된 채 남는다
        raise Problem(409, "제목이 같은 매뉴얼이 이미 있습니다. 새 판이라면 그 매뉴얼을 열어 ‘개정본 등록’를 눌러 주세요. 다른 매뉴얼이라면 제목을 다르게 적어 주세요.")
    return title


def add_manual(db, user_id, title, departments, text, file=""):
    title = _title(db, title)
    sections, pages = split_manual(text)
    mid = db.execute("INSERT INTO manuals(title, departments, created_by) VALUES (%s,%s,%s) RETURNING id",
                     (title, departments, user_id)).fetchone()["id"]
    return mid, _add_version(db, user_id, mid, 1, title, "", departments, file, sections, pages)


def lock_manual(db, manual_id):
    """매뉴얼 한 줄만 먼저 잠근다. 조인한 채로 잠그면 기다리는 사이 버전이 바뀌었을 때 0행이 된다."""
    return one(db, "SELECT * FROM manuals WHERE id = %s FOR UPDATE", (manual_id,), "매뉴얼이 없습니다.")


def _narrow(old, new):
    """검수 전에는 볼 수 있는 부서를 좁히기만 한다. 넓히는 것은 승인할 때 적용한다."""
    return old if not new else new if not old else [d for d in old if d in new] or ["-"]


def revise(db, user_id, manual_id, expected, title, note, departments, text, file=""):
    """새 판을 등록한다. 제목과 넓힌 부서는 검수자가 승인할 때 직원에게 적용한다."""
    sections, pages = split_manual(text)
    manual = lock_manual(db, manual_id)
    if manual["latest_version"] != expected:
        raise Problem(409, f"그사이 v{manual['latest_version']} 개정본이 먼저 등록되었습니다. 새로 고쳐 최신 본문에서 다시 고쳐 주세요.")
    if len(note.strip()) < 2:
        raise Problem(400, "무엇이 바뀌었는지 한 줄로 적어 주세요. 직원에게 가는 개정 편지에 쓰입니다.")
    old = one(db, "SELECT * FROM manual_versions WHERE manual_id = %s AND version = %s", (manual_id, expected))
    before = get_sections(db, old["id"])
    title = sections.title = _title(db, title, manual_id)
    sections.whens = W.carry(before, sections)
    if list(before.items()) == list(sections.items()) and before.levels in (sections.levels, dict.fromkeys(sections)) and old["departments"] == departments and old["title"] == title:
        raise Problem(400, "이전 개정본과 내용이 같습니다.")
    version = expected + 1
    db.execute("UPDATE manuals SET latest_version = %s, departments = %s WHERE id = %s",
               (version, _narrow(manual["departments"], departments), manual_id))
    vid = _add_version(db, user_id, manual_id, version, title, note, departments, file, sections, pages)
    every = past(db, manual_id, version)
    for c in db.execute("""SELECT c.*, v.facts FROM courses c JOIN manual_versions v ON v.id = c.version_id
            WHERE v.manual_id = %s AND c.state NOT IN ('retired','held') ORDER BY c.id""", (manual_id,)).fetchall():
        hit = affected(c["kind"], c["content"], every + c["facts"], get_sections(db, c["version_id"]), sections)
        if c["state"] == "published":
            if hit and not still_sure(db, c):           # 바뀐 글이 앞의 행동을 뒤집는지 앱은 가리지 못한다. 먼저 멈추고 검수자가 보고 연다
                db.execute("UPDATE courses SET state = 'held' WHERE id = %s", (c["id"],))
                event(db, c["id"], user_id, "공개 멈춤", f"v{version}에서 근거로 쓴 절이나 그 윗절, 하위 절, 제목, 첫머리의 글이 바뀜({len(hit)}곳)", c["content"])
        else:                                   # 만들던 초안은 새 판으로 옮겨 다시 확인하게 한다. 늦게 온 AI 결과는 edit_no 가 달라 버려진다
            making = c["state"] == "generating"
            db.execute("""UPDATE courses SET version_id = %s, state = 'draft', origin = %s, progress = '', edit_no = edit_no + 1, problem = %s, content = %s, fields = %s WHERE id = %s""",
                       (vid, "manual" if making else c["origin"], f"v{F.josa(version, '이/가')} 등록되어 초안으로 돌아왔습니다. " + (f"근거로 쓴 절이 바뀐 곳이 {len(hit)}곳 있으니 확인해 주세요." if hit else "바뀐 근거는 없습니다.")
                        + (" AI가 만들던 것은 멈췄습니다. 새 정리 자료를 확정한 뒤 ‘다시 하기’를 누르거나 직접 써 주세요." if making else ""),
                        Jsonb(stamp(c["content"], version_info(db, vid))), Jsonb({**c["fields"], "changed": {**c["fields"].get("changed", {}), **hit}}), c["id"]))
            event(db, c["id"], user_id, "새 판으로 옮김", f"v{version}", c["content"])
    return vid


def still_sure(db, row):
    """검수자가 앞서 그대로 맞다고 확인했고, 그때 본 글이 지금 새 판에서도 같은가."""
    mark = row["fields"].get("confirmed")
    return bool(mark) and mark["seen"] == look_again(db, row["id"])[5]


def would_stop(db, manual_id, title, text):
    """이 글로 새 판을 올리면 바로 멈출 콘텐츠. 올리기 전에 담당자에게 보여 준다."""
    sections = split_manual(text)[0]
    sections.title = " ".join(title.split())
    top, out = one(db, "SELECT latest_version FROM manuals WHERE id = %s", (manual_id,), "매뉴얼이 없습니다.")["latest_version"], []
    every = past(db, manual_id, top + 1)
    last = get_sections(db, one(db, "SELECT id FROM manual_versions WHERE manual_id = %s AND version = %s", (manual_id, top))["id"])
    sections.whens = W.carry(last, sections)
    for c in db.execute("""SELECT c.*, v.facts, v.title AS manual_title FROM courses c JOIN manual_versions v ON v.id = c.version_id
            WHERE v.manual_id = %s AND c.state = 'published' ORDER BY c.id""", (manual_id,)).fetchall():
        known = every + c["facts"]
        hit = affected(c["kind"], c["content"], known, get_sections(db, c["version_id"]), sections)
        if hit and not (c["fields"].get("confirmed") and not affected(c["kind"], c["content"], known, last, sections)):
            out.append({"id": c["id"], "name": f"{KINDS[c['kind']]}: {course_title(c)}", "changes": list({(x["old"], x["new"]): {"old": x["old"], "new": x["new"]} for x in hit.values()}.values())[:5]})
    return out


def get_sections(db, version_id):
    rows = db.execute("SELECT s.key, s.body, s.level, v.title, v.whens FROM sections s JOIN manual_versions v ON v.id = s.version_id WHERE s.version_id = %s ORDER BY s.position", (version_id,)).fetchall()
    return Sections([(r["key"], r["body"]) for r in rows], rows[0]["title"] if rows else "", {r["key"]: r["level"] for r in rows}, rows[0]["whens"] if rows else {})


def get_pages(db, version_id):
    return {r["key"]: r["pages"] for r in db.execute("SELECT key, pages FROM sections WHERE version_id = %s ORDER BY position", (version_id,))}


def past(db, manual_id, version):
    """앞선 모든 판의 정리 항목. 항목 번호는 매뉴얼 전체에서 다시 쓰지 않으므로, 옛 번호가 어느 문장이었는지 언제나 찾을 수 있다."""
    return [f for r in db.execute("SELECT facts FROM manual_versions WHERE manual_id = %s AND version < %s ORDER BY version", (manual_id, version)) for f in r["facts"]]


def previous(db, info, filled=False):
    """바로 앞 판. filled 면 정리 항목이 있는 가장 가까운 앞 판(중간 판의 정리가 실패했거나 비어 있을 수 있다)."""
    return db.execute("SELECT * FROM manual_versions WHERE manual_id = %s AND version < %s AND (facts <> '[]' OR NOT %s) ORDER BY version DESC LIMIT 1",
                      (info["manual_id"], info["version"], filled)).fetchone()


def approve_version(db, user_id, version_id):
    """개정본을 직원에게 보인다. 영향받지 않은 콘텐츠와 검수자가 바뀐 곳을 확인한 콘텐츠는 새 판으로 이어 주고, 나머지는 멈춘다."""
    info = version_info(db, version_id)
    manual = lock_manual(db, info["manual_id"])
    info = version_info(db, version_id)
    if info["version"] != manual["latest_version"]:
        raise Problem(409, "이미 더 새로운 개정본이 있습니다.")
    if info["facts_state"] != "confirmed":
        raise Problem(409, "담당자가 정리 자료를 확정한 뒤에 공개할 수 있습니다.")
    if info["published_at"]:
        return
    if user_id == info["created_by"]:
        raise Problem(403, "자기가 등록한 개정본은 승인할 수 없습니다.")
    for c in db.execute("""SELECT c.id FROM courses c JOIN manual_versions v ON v.id = c.version_id
            WHERE v.manual_id = %s AND v.id <> %s AND c.state IN ('published','held') AND c.fields ? 'confirmed' ORDER BY c.id""", (info["manual_id"], version_id)).fetchall():
        row, _, content, _, why, now = look_again(db, c["id"])
        if confirmed(row, why, now):
            _carry(db, user_id, row, info, content)
    db.execute("UPDATE manual_versions SET published_at = now(), approved_by = %s WHERE id = %s", (user_id, version_id))
    db.execute("UPDATE manuals SET current_version = %s, departments = %s, title = %s WHERE id = %s", (info["version"], info["departments"], info["title"], info["manual_id"]))
    where = lambda f: (F.same_key(f["source_section"]), F.same_key(f["sentence"]))
    now, sections = {where(f): f["id"] for f in info["facts"]}, get_sections(db, version_id)
    for c in db.execute("""SELECT c.*, v.facts FROM courses c JOIN manual_versions v ON v.id = c.version_id
            WHERE v.manual_id = %s AND c.state = 'published' AND v.id <> %s""", (info["manual_id"], version_id)).fetchall():
        if is_sample(c):
            stop_sample(db, user_id, c)
            continue
        old = get_sections(db, c["version_id"])
        if hit := affected(c["kind"], c["content"], c["facts"], old, sections):
            db.execute("UPDATE courses SET state = 'held' WHERE id = %s", (c["id"],))
            event(db, c["id"], user_id, "공개 멈춤", f"v{info['version']}에서 근거로 쓴 절이 바뀌었고 검수자가 확인하지 않음({len(hit)}곳)", c["content"])
            continue
        known, names = {f["id"]: now.get(where(f)) for f in c["facts"]}, renamed(old, sections)
        was = film(c["content"], c["facts"], old) if c["kind"] == "video" else None
        for _, x in parts(c["kind"], c["content"]):     # 빠진 항목의 번호는 나중에 다른 문장에 다시 쓰일 수 있다
            if cited := [known[i] for i in x.pop("facts", None) or [] if known.get(i)]:
                x["facts"] = list(dict.fromkeys(cited))
            x["source_section"] = names.get(x["source_section"], x["source_section"])
        content = stamp(c["content"], info)
        db.execute("UPDATE courses SET version_id = %s, content = %s WHERE id = %s", (version_id, Jsonb(content), c["id"]))
        if c["kind"] == "video":
            _keep_film(db, user_id, c["id"], content, was, film(content, info["facts"], sections))
        event(db, c["id"], user_id, "이어서 공개", f"v{info['version']}에서 근거로 쓴 절이 바뀌지 않음", content)


# ---- 정리 자료 ---------------------------------------------------------------

def save_facts(db, version_id, facts_no, items, whens=None):
    """whens: 언제의 일인지와 빠진 줄을 어떻게 할지 담당자가 정한 것. 보내지 않으면 저장된 것을 그대로 둔다."""
    info = lock_facts(db, version_id, facts_no)
    if not isinstance(items, list) or len(items) > 3000 or not all(isinstance(f, dict) for f in items):
        raise Problem(400, "정리 자료의 형식이 맞지 않습니다.")
    sections = get_sections(db, version_id)
    items = F.tidy(items, sections, get_pages(db, version_id), past(db, info["manual_id"], info["version"]) + info["facts"])
    was = {f["id"]: f for f in info["facts"]}           # 사람이 고치거나 더한 항목을 적어 둔다. 다시 정리해도 되돌리지 않는다
    items = [f | {"own": True} if not (o := was.get(f["id"])) or o.get("own") or (o["text"], o["kind"]) != (f["text"], f["kind"]) else f for f in items]
    sections.whens = sections.whens if whens is None else W.clean(whens, sections)
    db.execute("UPDATE manual_versions SET facts = %s, whens = %s, facts_no = facts_no + 1, facts_state = 'draft' WHERE id = %s", (Jsonb(items), Jsonb(sections.whens), version_id))
    return items, F.problems(items, sections), sections


def lock_facts(db, version_id, facts_no=None):
    info = version_info(db, version_id)
    lock_manual(db, info["manual_id"])
    info = version_info(db, version_id)
    if info["version"] != info["latest_version"]:
        raise Problem(409, "지난 개정본의 정리 자료는 고칠 수 없습니다. 최신 개정본에서 고쳐 주세요.")
    if facts_no is not None:
        if info["facts_state"] == "running":
            raise Problem(409, "AI가 정리하는 중입니다. 끝난 뒤에 고쳐 주세요.")
        if info["facts_no"] != facts_no:
            raise Problem(409, "그사이 다른 사람이 정리 자료를 고쳤습니다. 새로 고쳐 확인해 주세요.")
        used = db.execute("SELECT 1 FROM courses WHERE version_id = %s AND state IN ('generating','review','published') LIMIT 1", (version_id,)).fetchone()
        if info["facts_state"] == "confirmed" and used:
            raise Problem(409, "이 정리 자료로 만든 콘텐츠가 검수 중이거나 공개되어 있어 고칠 수 없습니다. 내용이 틀렸다면 매뉴얼 개정본을 등록해 주세요.")
    return info


def confirm_facts(db, user_id, version_id, facts_no, emergency=(), none=False, rest=False):
    """emergency: 담당자가 고른 응급 절의 이름, none: 응급 절이 없다고 표시했는지. 둘 가운데 하나는 꼭 정한다.
    rest: 고르지 않은 절에는 다쳤을 때 할 일이 없다고 확인했는지. 앱이 낱말로 짐작해 표시한 것이 전부로 보이지 않게 한다."""
    info = lock_facts(db, version_id, facts_no)
    sections = get_sections(db, version_id)
    if bool(emergency) == bool(none) or set(emergency) - set(sections):
        raise Problem(400, "응급 상황 안내을 고르거나, 없으면 ‘응급 절이 없습니다’에 표시해 주세요. 고친 정리 자료는 저장되어 있습니다.")
    if not info["facts"]:
        raise Problem(400, "정리된 항목이 없습니다.")
    if not rest and set(filter(sections.get, sections)) - set(with_below(sections, emergency)):
        raise Problem(400, "표시하지 않은 절에 다쳤거나 사고가 났을 때 할 일이 없는지 읽어 보고 확인해 주세요. 고친 정리 자료는 저장되어 있습니다.")
    bad = F.problems(info["facts"], get_sections(db, version_id))
    if bad:
        raise Problem(400, f"원문과 맞지 않는 항목이 {len(bad)}개 있어 확정할 수 없습니다. 빨간 표시를 고치거나 빼 주세요.")
    if todo := undecided(info["facts"], sections):
        raise Problem(400, f"확정하기 전에 정할 것이 있습니다. {' '.join(todo)} 고친 정리 자료는 저장되어 있습니다.")
    db.execute("UPDATE manual_versions SET facts_state = 'confirmed', facts_confirmed_by = %s, facts_problem = '', emergency = %s WHERE id = %s", (user_id, with_below(sections, emergency), version_id))
    old = past(db, info["manual_id"], info["version"])
    for c in db.execute("SELECT id, kind, content FROM courses WHERE version_id = %s AND state = 'draft'", (version_id,)).fetchall() if old else ():
        remap(c["kind"], c["content"], old + info["facts"], info["facts"])     # 새 판으로 옮겨 온 초안. 중간 판의 항목이 비어 있어도 처음 근거를 따라간다
        db.execute("UPDATE courses SET content = %s, edit_no = edit_no + 1 WHERE id = %s", (Jsonb(c["content"]), c["id"]))


def undecided(items, sections):
    """담당자가 아직 정하지 않은 것. 빠진 줄, 어느 제목 아래인지 모르는 문장, 제목이 없는 절은 앱이 대신 정하지 않는다."""
    ask = W.ask(items, sections)
    lost = [x["sentence"] for x in ask["missing"] if not x["done"]]
    return [f"{text}(“{found[0][:40]}”{f' 외 {len(found) - 1}줄' if len(found) > 1 else ''})." for text, found in (
        ("정리에서 빠진 줄이 제목인지, 본문인지, 빼도 되는지 골라 주세요", lost), ("어느 제목 아래의 일인지 골라 주세요", [x["sentence"] for x in ask["torn"]]),
        ("적용 상황을 입력하거나 ‘늘 지키는 일’을 선택하세요", ask["untold"])) if found]


def with_below(sections, names):
    """고른 절과 그 아래에 딸린 절. 윗 제목만 고르고 딸린 절의 조치가 빠지지 않게 한다."""
    out, top = [], None
    for k in sections:
        level = sections.levels.get(k) or 1
        if k in names:
            top = level if top is None or level <= top else top
        elif top is not None and level <= top:
            top = None
        if top is not None:
            out.append(k)
    return out


_JOSA = r"(?:에서는|에서|에게|으로|까지|부터|이랑|하고|은|는|이|가|을|를|에|의|로|와|과|도|만)"
_NOT_THING = re.compile(r"^(?:(?:물|불|피|일|안|못|안쪽|바깥|밖|위|아래|앞|뒤|옆|바닥|물건|약|작업|현장|회사|매뉴얼|상황|사고|담당자|안전)(?:에서는|에서|으로|에게|은|는|이|가|을|를|에|로|와|과|도)?$|어떻|어떡|무엇|뭐|언제|어디|누구|누가|얼마|지금|갑자기|방금|아까|너무|조금|많이|계속|정말|빨리|사람|직원|동료|제가|저희|우리|여기|저기|거기|하나|합니|해요|했어|있어|없어|같아|돼요|되나|하나요|나요|나와|살려|도와)")


def _about(question, passages):
    """물음의 물건이나 장소가 적힌 매뉴얼 하나. 다친 곳과 사고를 뜻하는 말은 어느 매뉴얼에나 있어 빼고 견준다. 가릴 수 없으면 None."""
    words = {}
    for w in re.findall(r"[가-힣A-Za-z0-9]+", question):
        bare = re.sub(_JOSA + "$", "", w) or w
        if not (F.hurt(w) or F.hurt(bare) or _NOT_THING.search(w) or re.fullmatch(r"\d+\D{0,4}", w) or len(bare) == 1 and bare == w):
            words[bare] = re.compile(rf"(?<![가-힣]){bare}(?={_JOSA}|[^가-힣]|$)" if len(bare) == 1 else re.escape(bare))
    texts, titles = {}, {}
    for p in passages:
        texts[p["manual_id"]] = texts.get(p["manual_id"], p["title"]) + f"\n{p['section']}\n{p['body']}"
        titles[p["manual_id"]] = p["title"]
    score = dict.fromkeys(texts, 0)
    for w, form in words.items():
        has = [m for m, t in texts.items() if form.search(t)]
        for m in has:
            score[m] += (1 + bool(form.search(titles[m]))) / len(has)
    best = sorted(score, key=lambda m: -score[m])
    return best[0] if len(best) == 1 or best and score[best[0]] > score[best[1]] + 1e-6 else None


_FIRST = re.compile(r"119|신고|혼자 (?:들어|하지|가지)|들어가지|만지지|다가가지|대피|밖으로|피하|끄고|끕|차단|멈추|부르|알리")


def urgent(body, question, most=3):
    """긴 절에서 먼저 보일 줄. 물음과 말이 겹치거나 먼저 할 일(신고, 대피, 들어가지 않기)을 적은 줄이다. 원문은 그 아래에 빠짐없이 그대로 둔다."""
    rows, near = F.rows(body), F.pairs(question)
    if len(rows) <= 4:
        return []
    score = [2 * len(near & F.pairs(s)) + 3 * len(set(_FIRST.findall(s))) for s in rows]
    best = sorted((n for n in range(len(rows)) if score[n] >= 3), key=lambda n: (-score[n], n))[:most]
    return [rows[n] for n in sorted(best)]


def rescue(passages, question=""):
    """모델을 기다리지 않고 보여 줄 응급 절 전체. 물음의 물건이나 장소가 든 매뉴얼을 맨 위에 펼치고(open), 나머지는 제목만 접어 둔다. 하나도 빼지 않는다."""
    mine, near = [i for i, p in enumerate(passages) if p["section"] in (p["emergency"] or ())], F.pairs(question)
    held = [p for p in passages if p["emergency"]]
    best = _about(question, passages) if question else None
    if len({p["manual_id"] for p in held}) == 1 and len({p["manual_id"] for p in passages}) == 1:
        best = held[0]["manual_id"]
    close = lambda i: len(near & F.pairs(passages[i]["section"] + " " + passages[i]["body"]))
    at = sorted(mine, key=lambda i: (passages[i]["manual_id"] != best, -close(i) if passages[i]["manual_id"] == best else 0))
    blocks = [{"index": i, "before": 0, "after": 0, "lines": [{"sentence": s, "mark": False, "skipped": 0} for s in F.rows(passages[i]["body"])]} for i in at]
    named = lambda state: list(dict.fromkeys(p["title"] for p in passages if state(p["emergency"])))
    first = {i: urgent(passages[i]["body"], question) for i in at if question and passages[i]["manual_id"] == best}
    return {"sections": [x | {"open": x["manual_id"] == best, "first": first.get(b["index"], [])} for x, b in zip(shown(passages, blocks), blocks)], "none": named(lambda e: e == []), "unset": named(lambda e: e is None)}


def recheck(db):
    """옛 기준으로 이어서 공개한 콘텐츠를 지금 기준(근거로 쓴 절이 통째로 같아야 함)으로 다시 본다. 판을 올릴 때 한 번 한다. 멈춘 콘텐츠 수를 돌려준다."""
    stopped = 0
    for c in db.execute("SELECT id, kind, content FROM courses WHERE state NOT IN ('retired','generating')").fetchall():
        if misfit(c["content"], SHAPE[c["kind"]]) is not None:      # 옛 판이 받아 준 깨진 초안. 그대로 두면 화면도 새 판 등록도 멈춘다
            db.execute("UPDATE courses SET state = 'retired' WHERE id = %s", (c["id"],))
            event(db, c["id"], None, "닫음", "내용의 형식이 깨져 있어 열 수 없음", c["content"])
    for m in db.execute("SELECT id, latest_version FROM manuals ORDER BY id").fetchall():
        versions = {v["version"]: v for v in db.execute("SELECT * FROM manual_versions WHERE manual_id = %s", (m["id"],))}
        last = versions[m["latest_version"]]
        sections = get_sections(db, last["id"])
        if last["facts_state"] == "confirmed" and (bad := F.problems(last["facts"], sections)):
            db.execute("UPDATE manual_versions SET facts_state = 'draft', facts_no = facts_no + 1, facts_problem = %s WHERE id = %s",
                       (f"문장 단위로 다시 맞춰 보니 원문과 다른 항목이 {len(bad)}개 있습니다. 고친 뒤 다시 확정해 주세요.", last["id"]))
        for c in db.execute("""SELECT c.*, v.version, v.facts, (SELECT e.note FROM course_events e WHERE e.course_id = c.id AND e.action IN ('승인하고 공개', '확인하고 다시 공개', '확인하고 이어서 공개') ORDER BY e.id DESC LIMIT 1) AS seen
                FROM courses c JOIN manual_versions v ON v.id = c.version_id WHERE v.manual_id = %s AND c.state = 'published'""", (m["id"],)).fetchall():
            n = re.search(r"매뉴얼 v(\d+)", c["seen"] or "")
            first = versions.get(int(n[1]) if n else c["version"], versions[c["version"]])       # 검수자가 실제로 읽고 승인한 판
            if first["version"] == last["version"]:
                continue
            old = get_sections(db, first["id"])
            hit = affected(c["kind"], c["content"], c["facts"], old, sections)
            if not hit or c["version"] != last["version"] and still_sure(db, c):
                continue
            # 멈춘 콘텐츠는 승인받은 판에 붙여 둔다. 그래야 어디가 바뀌었는지 보여 주고 새 판으로 옮길 수 있다
            back, known = {(f["source_section"], f["sentence"]): f["id"] for f in first["facts"]}, {f["id"]: (f["source_section"], f["sentence"]) for f in c["facts"]}
            for _, x in parts(c["kind"], c["content"]):
                if cited := [back[known[i]] for i in x.pop("facts", None) or [] if known.get(i) in back]:
                    x["facts"] = cited
            content = stamp(c["content"], version_info(db, first["id"]))
            db.execute("UPDATE courses SET state = 'held', version_id = %s, content = %s WHERE id = %s", (first["id"], Jsonb(content), c["id"]))
            event(db, c["id"], None, "공개 멈춤", f"다시 점검: v{last['version']}에서 근거로 쓴 절이 v{F.josa(first['version'], '과/와')} 다름({len(hit)}곳)", content)
            stopped += 1
    return stopped


# ---- 콘텐츠의 근거 ------------------------------------------------------------

def parts(kind, content):
    """근거가 달린 조각. (경로, 조각)"""
    if kind == "game":
        for i, r in enumerate(content["rounds"]):
            for name in ("clues", "choices", "items"):
                yield from ((f"rounds/{i}/{name}/{j}", x) for j, x in enumerate(r.get(name) or []))
        yield from ((f"lesson/rules/{j}", x) for j, x in enumerate(content["lesson"]["rules"]))
    else:
        name = {"quiz": "questions", "video": "scenes"}[kind]
        yield from ((f"{name}/{i}", x) for i, x in enumerate(content[name]))


PREAMBLE = W.PREAMBLE


def children(sections, key):
    """이 절 아래에 딸린 절들."""
    levels = getattr(sections, "levels", {})
    return [k for k in sections if k != key and key in F.frame(sections, k, levels)]


def renamed(old, new):
    """제목의 띄어쓰기만 바뀐 절. {옛 제목: 새 제목}"""
    fresh, out = {}, {}
    for k in new:
        if k not in old:
            fresh.setdefault(F.same_key(k), []).append(k)
    for k in old:
        if k not in new and len(now := fresh.get(F.same_key(k), ())) == 1:
            out[k] = now[0]
    return out


def placed(old, new):
    """{옛 절: 새 절}. 새 판에서 같은 절이라고 볼 수 있는 것만 담는다. 제목이 그대로이거나 띄어쓰기만 다른 절,
    또는 제목만 바뀌고 글이 모두 같으며 바로 앞뒤의 절도 그대로 이어지는 절이다."""
    out, a, b = {k: k for k in old if k in new} | renamed(old, new), list(old), list(new)
    bare = lambda body: [F.same_key(s) for s in F.pieces(body)]
    after = {}
    for n, k in enumerate(a):
        if k in out or not old[k]:
            continue
        fit = [m for m, x in enumerate(b) if x not in old and x not in out.values() and bare(new[x]) == bare(old[k])]
        beside = lambda i, j: (out.get(a[i]) if 0 <= i < len(a) else None) == (b[j] if 0 <= j < len(b) else None) and (0 <= i < len(a)) == (0 <= j < len(b))
        if len(fit) == 1 and beside(n - 1, fit[0] - 1) and beside(n + 1, fit[0] + 1):
            after[k] = b[fit[0]]
    return out | after


def lined_up(old, new):
    """띄어쓰기만 바뀐 제목을 옛 제목으로 맞춘 새 판."""
    back = {b: a for a, b in renamed(old, new).items()}
    return Sections([(back.get(k, k), b) for k, b in new.items()], getattr(new, "title", ""), *({back.get(k, k): v for k, v in getattr(new, name, {}).items()} for name in ("levels", "whens")))


def turned(old, new, key):
    """근거로 쓴 절의 제목, 문장, 순서, 번호, 표 머리글이나 윗절의 제목과 글, 딸린 절이 달라졌으면 (전, 후). 같은 절인지 가릴 수 없어도 달라진 것으로 본다.
    띄어쓰기와 문서 번호, 판 번호, 날짜만 바뀐 것은 달라진 것이 아니다."""
    if key not in old or key not in new:
        return f"절: {key}" if key in old else "", f"절: {key}" if key in new else ""
    if change := F.gap(old[key], new[key], loose=True):
        return change
    for k in F.frame(old, key, getattr(old, "levels", {})):
        if k in new and (change := F.gap(old[k], new[k], loose=True)):
            return f"{k}: {change[0]}", f"{k}: {change[1]}"
    under = [{k: x[k] for k in children(x, key)} for x in (old, new)]
    same = lambda bodies: [(k, [F.same_key(s) for s in F.pieces(F.matter(b))]) for k, b in bodies.items()]
    if same(under[0]) != same(under[1]):
        rows = [(f"{k}: {change[0]}", f"{k}: {change[1]}") if k in under[0] and k in under[1] else (f"{k}: {under[0][k]}" if k in under[0] else "", f"{k}: {under[1][k]}" if k in under[1] else "")
                for k in dict.fromkeys([*under[0], *under[1]]) if (change := F.gap(under[0].get(k, ""), under[1].get(k, ""), loose=True)) or (k in under[0]) != (k in under[1])]
        return tuple("\n".join(filter(None, x)) for x in zip(*rows)) if rows else ("딸린 절의 차례: " + " / ".join(under[0]), "딸린 절의 차례: " + " / ".join(under[1]))
    for k in [*F.frame(new, key, getattr(new, "levels", {})), key]:       # 글은 같아도 담당자가 언제의 일인지를 다르게 정했으면 직원에게 다르게 보인다
        if k in old and (a := W.told(k, old))[1:] != (b := W.told(k, new))[1:] or k in old and F.same_key(a[0]) != F.same_key(b[0]) and (getattr(old, "whens", {}).get(k) or getattr(new, "whens", {}).get(k)):
            say = lambda t: f"{k}: 언제의 일인가: {t[0] or '늘 지키는 일'}" + "".join(f" / {s}: {'제목' if v is True else '본문' if v is False else v or '제목 없음'}" for x in t[2:] for s, v in x.items())
            return say(a), say(b)
    levels = [getattr(x, "levels", {}) for x in (old, new)]
    known = all(x.levels.get(k) for x in (old, new) if isinstance(x, Sections) for k in x)
    a, b = (F.frame(x, key, y if known else {}) for x, y in zip((old, new), levels))
    if not known and (fresh := [x for x in F.frame(new, key, levels[1]) if x not in old]):      # 옛 판의 제목 단계를 모르면 새 판의 윗 제목이 옛 판에도 있었는지 본다
        b = [*dict.fromkeys([*b, *fresh])]
    a, b = ([" ".join(t.split()) for t in (getattr(x, "title", ""), *names)] for x, names in ((old, a), (new, b)))
    return None if (F.matter_title(a[0]), a[1:]) == (F.matter_title(b[0]), b[1:]) else ("윗 제목: " + " > ".join(filter(None, a)), "윗 제목: " + " > ".join(filter(None, b)))


def used_sections(x, known):
    """조각이 근거로 쓴 절."""
    return list(dict.fromkeys([x["source_section"], *(known[i]["source_section"] for i in x.get("facts") or [] if i in known)]))


def affected(kind, content, old_facts, old_sections, sections):
    """새 판에서 다시 봐야 할 조각. {경로: {"old": 바뀌기 전, "new": 바뀐 뒤}}. 근거 문장이 그대로여도 그 절의 다른 글이 바뀌면 뜻이 달라질 수 있어 넣는다."""
    sections = lined_up(old_sections, sections)
    exact = lambda b: set(map(F.same_key, F.units(b)))
    known, out, whole = {f["id"]: f for f in old_facts}, {}, {k: exact(b) for k, b in sections.items()}
    home = placed(old_sections, sections)
    everything = [{"sentence": s, "key": k} for k, b in sections.items() for s in F.sentences(b)]
    changes, order = {}, []
    for path, x in parts(kind, content):
        keys = used_sections(x, known)
        order += [k for k in keys if k not in order]
        lost = [f for i in x.get("facts") or [] if (f := known.get(i)) and (not (mine := exact(f["sentence"])) or not mine <= whole.get(f["source_section"], set()))]
        if lost:
            to = home.get(lost[0]["source_section"])            # 다른 절에 옛 문장이 남아 있어도 인용한 절에서 바뀐 글을 보인다
            near = F.closest(lost[0]["sentence"], [e for e in everything if e["key"] == to], .5) or F.closest(lost[0]["sentence"], everything)
            old, new = " ".join(f["sentence"] for f in lost), near["sentence"] if near else ""
            if new == old:                              # 문장은 그대로인데 절이 바뀌었다
                old, new = f"절: {keys[-1]}. {old}", f"절: {near['key']}. {new}"
        else:
            for k in keys:
                if k not in changes:
                    changes[k] = turned(old_sections, sections, k)
            old, new = next((changes[k] for k in keys if changes[k]), (None, None))
        if old is not None:
            out[path] = {"old": old[:600], "new": new[:600]}
    if top := F.gap(old_sections.get(PREAMBLE, ""), sections.get(PREAMBLE, ""), loose=True, top=True):       # 첫 제목 앞의 글은 매뉴얼 전체에 걸린다
        for path, _ in parts(kind, content):
            out.setdefault(path, {"old": f"{PREAMBLE}: {top[0]}"[:600], "new": f"{PREAMBLE}: {top[1]}"[:600]})
    rank = lambda names: sorted((k for k in order), key=list(names).index)
    if not out and all(k in sections and k in old_sections for k in order) and (a := rank(old_sections)) != (b := rank(sections)):     # 여러 절을 이어 쓴 콘텐츠에서 절의 앞뒤가 바뀜
        out = {path: {"old": ("절 순서: " + " / ".join(a))[:600], "new": ("절 순서: " + " / ".join(b))[:600]} for path, _ in parts(kind, content)}
    return out


def close_by(cited, keys, before, after, change):
    """바뀐 곳이 이 조각의 근거 문장 가까이(앞뒤 두 문장)에 있거나 같은 말을 하는가. 가리지 못하면 가까운 것으로 본다."""
    if not cited:
        return True
    grams = set().union(*map(F.pairs, cited))
    if len(grams & (F.pairs(change["old"]) ^ F.pairs(change["new"]))) >= 3:
        return True
    for key in keys:
        if key not in before or key not in after:
            return True
        a, b = F.pieces(before[key]), F.pieces(after[key])
        ops = [x for x in difflib.SequenceMatcher(None, a, b, False).get_opcodes() if x[0] != "equal"]
        for rows, spots in ((a, [x[1:3] for x in ops]), (b, [x[3:5] for x in ops])):
            for s in {u for c in cited for u in F.units(c)}:
                if any(lo - 2 <= n <= hi + 1 for n, row in enumerate(rows) if s in row for lo, hi in spots):
                    return True
    own = lambda x, k: F.frame(x, k, getattr(x, "levels", {}))
    return any(own(before, k) != own(after, k) for k in keys)      # 윗 제목이 바뀌면 문장이 그대로여도 뜻이 달라진다


def changed_sections(before, after):
    """두 판에서 달라진 절 모두. 새로 생기거나 없어진 절도 넣는다."""
    out = []
    for k in dict.fromkeys([*before, *after]):
        if k not in before or k not in after:
            out.append({"key": k, "old": before.get(k), "new": after.get(k)})
        elif change := F.gap(before[k], after[k]):
            out.append({"key": k, "old": change[0], "new": change[1]})
    return out


def evidence(x, facts, sections):
    """직원에게 보여 줄 근거. 항목이 있으면 그 문장만 매뉴얼에 적힌 차례로, 없으면 절 전체. when 은 그 문장에 걸린 제목 모두다. 문장만 보면 늘 하는 일로 읽힌다."""
    cited, when = [f for f in facts if f["id"] in (x.get("facts") or [])], W.of(x, facts, sections)
    if x.get("sentence"):
        k, s = x["source_section"], x["sentence"]
        cited = [next((f for f in facts if f["source_section"] == k and f["sentence"] == s), {"source_section": k, "sentence": s, "page": None})]
    cited = [f | {"sentence": saved} for f in cited if (saved := steps.original(f["source_section"], f["sentence"], sections))]
    cited = [f for f, _ in steps.laid([(f, [(f["source_section"], f["sentence"])]) for f in cited], facts, sections, label="")]
    if cited:
        pages = sorted({f["page"] for f in cited if f["page"]})
        text, leads = "\n".join(dict.fromkeys(f["sentence"] for f in cited)), [F.lead_of(f["sentence"], sections.get(f["source_section"], "")) for f in cited]
        return {"section": x["source_section"], "when": when, "lead": " ".join(dict.fromkeys(s for s in leads if s and s not in text and not any(w in s for w in when))), "text": text, "page": pages[0] if pages else None}
    return {"section": x["source_section"], "when": when, "lead": "", "text": sections.get(x["source_section"], ""), "page": None}


def closeness(text, proof, loose):
    """검수자에게 보일 표시. 매뉴얼 문장 그대로인지는 저장된 표시가 아니라 글끼리 견줘 정한다."""
    lines = [x for x in proof.split("\n") if re.search(r"[0-9A-Za-z가-힣]", x)]
    if any(F.within(text, x) for x in lines):
        return ""
    if loose:
        return "매뉴얼에 없는 말"
    return "매뉴얼 문장에 덧붙인 글" if any(F.within(x, text) for x in lines) else "매뉴얼 문장과 다른 글"


def holes(content):
    return sum(not s.strip() or BLANK in s for _, s in walk(content))


def walk(value, path=""):
    if isinstance(value, dict):
        for k, v in sorted(value.items(), key=lambda x: _RANK.get(x[0], 99)):
            if k not in ("source", "labels", "facts", "photo", "area", "spot", "play") and (k != "harm" or v):
                yield from walk(v, f"{path}/{k}" if path else k)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from walk(v, f"{path}/{i}")
    elif isinstance(value, str):
        yield path, value


def piece(content, path):
    try:
        for p in path.split("/"):
            content = content[int(p)] if isinstance(content, list) else content[p]
        return content if isinstance(content, dict) else None
    except (KeyError, IndexError, ValueError):
        return None


def path_name(path):
    out = []
    for p in path.split("/"):
        if p.isdigit() and out:
            out[-1] += f" {int(p) + 1}"
        else:
            out.append(LABEL.get(p, p))
    return " > ".join(out)


def number_notes(kind, content, sections, title):
    """근거 절에 없는 숫자. 장소 번호처럼 지어낸 숫자일 수 있어 막지 않고 알려만 준다."""
    out = []
    for path, x in parts(kind, content):
        key = x["source_section"]                       # 절 제목에만 적힌 수(‘10분 넘게 걸릴 때’)도 근거다
        above = F.frame(sections, key, getattr(sections, "levels", {})) if key in sections else []
        allowed = "\n".join([sections.get(key, ""), key, *above, title])
        extra = {n for p, s in walk({k: v for k, v in x.items() if k not in ("id", "source_section", "spot")}) if not p.endswith("image") for n in F.strange_amounts(s, allowed)}
        if extra:
            out.append({"path": path, "name": path_name(path), "numbers": ", ".join(sorted(extra))})
    return out


# ---- 초안과 검수 -------------------------------------------------------------

def version_info(db, version_id):
    return one(db, """SELECT v.*, m.title AS live_title, m.departments AS live_departments, m.latest_version, m.current_version
        FROM manual_versions v JOIN manuals m ON m.id = v.manual_id WHERE v.id = %s""", (version_id,), "개정본이 없습니다.")


def stamp(content, info):
    """게임의 근거 정보는 모델이나 작성자가 아니라 서버 값으로 쓴다."""
    if "rounds" in content:
        content["source"] = {"manual_title": info["title"], "version": info["version"],
                             "departments": info["departments"], "content_sha256": info["content_sha256"]}
    return content


def places(title, text):
    """매뉴얼의 말과 어울리는 장소. [(장면 번호, 겹치는 말)] 많이 겹치는 차례"""
    out = []
    for n, (key, s) in enumerate(CATALOG["scenes"].items()):
        found = {}
        for w in s["words"]:                            # ‘물’이 ‘물건’에 걸리지 않게 한 글자는 조사가 붙은 것만 센다
            form = re.compile(rf"(?<![가-힣]){w}(?=[은는이가을를에로과와도의]|[^가-힣]|$)" if len(w) == 1 else w)
            if hits := 3 * len(form.findall(title)) + len(form.findall(text)):
                found[w] = hits
        if found:
            out.append((-sum(min(v, 6) for v in found.values()), -len(found), n, key, sorted(found, key=lambda w: -found[w])[:4]))
    return [(key, words) for *_, key, words in sorted(out)]


_ROLE = re.compile("|".join({p["short"] for p in CATALOG["people"].values() if len(p["short"]) > 1} | {p["name"] for p in CATALOG["people"].values()} | {"반장", "대리", "검사원", "기사님"}))


def cast(content, title, facts):
    """게임 초안의 장소와 인물을 매뉴얼에 맞춰 권한다. 권한 것일 뿐이라 담당자가 모두 바꿀 수 있다. (콘텐츠, 새로 채운 칸)"""
    known, filled, rounds = {f["id"]: f for f in facts}, [], content["rounds"]
    every = " ".join(f"{f['source_section']} {f['sentence']}" for f in facts)
    for n, r in enumerate(rounds):
        cited = {i for p, x in parts("game", {"rounds": [r], "lesson": {"rules": []}}) for i in x.get("facts") or []}
        near = " ".join(f"{known[i]['source_section']} {known[i]['sentence']}" for i in cited if i in known)
        fit = (places(title, near) or places(title, every) or [("workplace", [])])[0][0]
        r["scene"], r["labels"] = fit, {}
        if r["place"].strip() in ("", "일하는 자리"):      # 엔진이 늘 쓰는 말 대신 고른 그림의 이름. 같은 말이 겹치면 직원이 자리를 가릴 수 없다
            if not r["place"].strip():
                filled.append(f"rounds/{n}/place")
            r["place"] = CATALOG["scenes"][fit]["name"]
    if _ROLE.search(" ".join(s for _, s in walk({k: content[k] for k in ("title", "tagline", "intro", "rounds")}))):
        return content, filled                          # 글에 직함이 나오면 사람을 바꿨을 때 말이 어긋난다
    lead, turn = CATALOG["scenes"][rounds[0]["scene"]]["person"], int(sha(title)[:6], 16)      # 첫 현장에 서 있는 사람이 일을 맡긴다
    others = [p for p in ("minsu", "park", "stock", "vet") if p != lead]
    swap = {"park": lead, "minsu": others[turn % len(others)]}
    rest = iter([p for p in CATALOG["people"] if p not in ("rookie", *swap.values())])
    swap |= {p: next(rest) for p in CATALOG["people"] if p not in ("rookie", "park", "minsu")}

    def each(v):
        if isinstance(v, dict):
            return {k: swap.get(x, x) if k == "speaker" else re.sub(r"^say_(\w+?)(_ok)?$", lambda m: f"say_{swap.get(m[1], m[1])}{m[2] or ''}", x) if k in ("image", "cover") else each(x) for k, x in v.items()}
        return [each(x) for x in v] if isinstance(v, list) else v
    content = each(content)
    for r in content["rounds"]:
        r["order"]["speaker"] = CATALOG["scenes"][r["scene"]]["person"]      # 그림에 서 있는 사람이 말한다
    for c in content["intro"]:
        if c["image"] == "workplace":
            c["image"] = content["rounds"][0]["scene"]
    return content, filled


def shots(content, title, facts, slots):
    """영상 장면마다 어울리는 그림을 권하고, 담당자의 사진을 넣을 칸을 장면마다 둔다. 같은 그림이 이어지지 않게 한다."""
    known, turn = {f["id"]: f for f in facts}, int(sha(title)[:6], 16)
    people, used = [p for p in CATALOG["people"] if p != "rookie"], []
    every = places(title, " ".join(f["sentence"] for f in facts)) or [("workplace", [])]
    for n, s in enumerate(content["scenes"]):
        cited = [known[i] for i in s.get("facts") or [] if i in known]
        text, kinds = " ".join(f["sentence"] for f in cited), {f["kind"] for f in cited}
        near = places("", " ".join(f"{f['source_section']} {f['sentence']}" for f in cited))
        person = people[(turn + n) % len(people)]
        wish = [*(["stop", "stop_vet"] if "forbid" in kinds else []), *(["gear"] if re.search(r"안전모|보안경|보호구|안전화|안전조끼", text) else []), *(["ask", "record"] if "person" in kinds else []),
                *(k for k, _ in near[:2]), *([every[0][0]] if n % 2 == 0 else []), f"say_{person}_ok", f"say_{person}", *(k for k, _ in every)]
        s["image"] = next(k for k in wish if k not in used[-3:])
        used.append(s["image"])
        if not any(x["path"] == f"scenes/{n}" for x in slots):
            slots.append({"path": f"scenes/{n}", "where": path_name(f"scenes/{n}"), "what": (text or s["caption"])[:120], "how": "문장에 나온 물건이나 자리가 한눈에 보이게 가까이에서 찍어 주세요.",
                          "kind": "", "required": False, "click": False, "facts": s.get("facts") or [], "candidates": []})
    return content, clean_slots(slots)


def blank_round(play, facts):
    """매뉴얼에서 그대로 옮길 수 있는 글만 채운 「순서 맞추기」와 「잘못된 곳 찾기」. 순서는 엔진이 차례를 가려내지 못했을 때 여는 양식이라, 정답 차례를 지어내지 않고 모두 비워 둔다."""
    runs = {}
    for f in facts:
        if f["kind"] in ("step", "number", "caution", "rule", "tool", "part"):
            runs.setdefault(f["source_section"], []).append(f)
    most = max(runs.values(), key=lambda v: (len({f["sentence"] for f in v}), sum(f["kind"] == "step" for f in v)), default=facts)
    cited = list({f["sentence"]: f for f in most if len(f["sentence"]) <= 120}.values())[:6 if play == "sequence" else 4]
    cited += [facts[0]] * (3 - len(cited))
    out = {"play": play, "when": "", "place": "", "scene": "workplace", "order": {"speaker": "park", "line": ""}, "labels": {},
           "question": "어떤 순서로 해야 할까요?" if play == "sequence" else "매뉴얼에 어긋나는 것을 모두 고르세요.", "items": [], "good": {"image": "result_good", "title": "", "text": ""}}
    seen_text = set()
    for n, f in enumerate(cited):
        wrong = play == "find" and n % 2 == 0
        text = "" if wrong or f["sentence"] in seen_text or play == "sequence" else f["sentence"][:120]
        seen_text.add(f["sentence"])
        out["items"].append({"id": f"item{n + 1}", "text": text, "source_section": f["source_section"], "facts": [f["id"]],
                             **({"spot": "", "name": "", "wrong": wrong, "harm": ""} if play == "find" else {})})
    return out


def blank_content(kind, facts, play="talk"):
    """로컬 AI 모듈이 전혀 없을 때도 열리는 빈 양식."""
    if play != "talk":
        base = blank_content(kind, facts)
        return base | {"rounds": [blank_round(play, facts)]}
    near = lambda n: {"source_section": facts[n % len(facts)]["source_section"], "facts": [facts[n % len(facts)]["id"]]}
    if kind == "quiz":
        return {"summary": "", "questions": [{"prompt": "", "choices": ["", "", ""], "correct_index": 0, "explanation": "", **near(n)} for n in range(3)]}
    if kind == "video":
        return {"title": "", "scenes": [{"caption": "", "narration": "", "image": k, **near(n)} for n, k in enumerate(("plain", "plain", "plain"))]}
    choice = lambda i, good, image, n: {"id": i, "text": "", "correct": good, **near(n), "result": {"image": image, "title": "", "text": "", "effect": "none"}}
    return {"schema_version": 1, "title": "", "tagline": "", "cover": "plain", "minutes": 3, "source": {},
            "intro": [{"image": "plain", "caption": "", "speaker": "park", "line": ""}, {"image": "plain", "caption": "", "speaker": "minsu", "line": ""}],
            "rounds": [{"when": "", "place": "", "scene": "workplace", "order": {"speaker": "park", "line": ""}, "labels": {},
                        "clues": [{"id": f"clue{n + 1}", "spot": "", "name": "", "detail": "", "card": "", **near(n)} for n in range(2)],
                        "pushes": [{"speaker": "park", "line": "", "answers": [{"clue": "clue1", "reply": ""}], "comeback": ""}],
                        "actions": [], "question": "", "choices": [choice("choice1", False, "plain", 0), choice("choice2", True, "plain", 0)]}],
            "lesson": {"title": "", "steps": ["", ""], "rules": [{"text": f["sentence"][:240], "source_section": f["source_section"], "facts": [f["id"]]} for f in list({f["sentence"]: f for f in facts}.values())[:2]]}}


class Trouble(str):
    """고칠 곳 한 줄. path 는 편집 화면에서 데려갈 자리다."""
    def __new__(cls, text, path=""):
        self = super().__new__(cls, text)
        self.path = path
        return self


def episode_errors(content, sections, pictures):
    out = []
    for x in validate_episode(content, sections, pictures):
        path, _, text = x.partition(": ")
        known = "/" in path or path in LABEL
        round_no = re.match(r"(\d+)번째 현장", path)
        out.append(Trouble(f"{path_name(path) if known else path}: {text}", path if known else f"rounds/{int(round_no[1]) - 1}" if round_no else ""))
    return out


def pictured(value, path=""):
    """콘텐츠에 넣은 모든 사진. (자리, 사진 번호)"""
    if isinstance(value, dict):
        if isinstance(value.get("photo"), dict):
            yield path, value["photo"].get("key")
        value = {k: v for k, v in value.items() if k != "photo"}.items()
    elif isinstance(value, list):
        value = enumerate(value)
    else:
        return
    for k, v in value:
        yield from pictured(v, f"{path}/{k}" if path else str(k))


# 저장할 수 있는 초안의 모양. 글이 비어 있는 것은 괜찮지만 칸이 빠지거나 종류가 다르면 화면과 새 판 등록이 멈춘다
_BASIS = {"source_section": str, "?facts": [str], "?photo": {"key": str, "?what": str, "?ask": str, "?area": [float]}}
SHAPE = {
    "quiz": {"summary": str, "questions": [{"prompt": str, "choices": [str], "correct_index": int, "explanation": str, **_BASIS}]},
    "video": {"title": str, "scenes": [{"caption": str, "narration": str, "image": str, **_BASIS}]},
    "game": {"?schema_version": int, "?source": {"?manual_title": str, "?version": int, "?departments": [str], "?content_sha256": str}, "title": str, "tagline": str, "cover": str, "?minutes": int, "intro": [{"image": str, "caption": str, "speaker": str, "line": str}],
             "rounds": [{"when": str, "place": str, "scene": str, "order": {"speaker": str, "line": str}, "?labels": {"*": str}, "question": str,
                         "clues": [{"id": str, "spot": str, "name": str, "detail": str, "card": str, **_BASIS}],
                         "pushes": [{"speaker": str, "line": str, "answers": [{"clue": str, "reply": str}], "comeback": str}],
                         "?actions": [{"spot": str, "name": str, "detail": str, "button": str, "choice": str}],
                         "choices": [{"id": str, "text": str, "correct": bool, "result": {"image": str, "title": str, "text": str, "?effect": str, "?sound_word": str, "?severe": bool}, "?harm": str, **_BASIS}]}],
             "lesson": {"title": str, "steps": [str], "rules": [{"text": str, **_BASIS}]}}}


_STORY = SHAPE["game"]["rounds"][0]
_PLAY = {"play": str, **{k: _STORY[k] for k in ("when", "place", "scene", "order", "?labels", "question")}, "good": {"image": str, "title": str, "text": str}}
_ROUNDS = {None: _STORY, "sequence": _PLAY | {"items": [{"id": str, "text": str, **_BASIS}]},
           "find": _PLAY | {"items": [{"id": str, "spot": str, "name": str, "text": str, "wrong": bool, "?harm": str, **_BASIS}]}}
SHAPE["game"]["rounds"] = [lambda r: _ROUNDS.get(r.get("play") if isinstance(r, dict) and isinstance(r.get("play"), (str, type(None))) else "", {"play": None})]


def misfit(value, shape, path="", strict=False):
    """모양이 다른 첫 자리. 맞으면 None. strict 면 정해지지 않은 이름의 칸도 다른 것으로 본다(저장할 때)."""
    if type(shape) is type(misfit):                     # 현장의 모양은 놀이 방식(play)에 따라 다르다
        shape = shape(value)
    if isinstance(shape, dict):
        if not isinstance(value, dict):
            return path or "전체"
        if "*" in shape:                                # 이름이 정해지지 않은 칸들
            return next((bad for k, x in value.items() if (bad := misfit(x, shape["*"], f"{path}/{k}", strict)) is not None), None)
        if strict and (odd := next((k for k in value if k not in shape and "?" + k not in shape), None)) is not None:
            return f"{path}/{odd[:40]}".strip("/")
        for k, inner in shape.items():
            name = k.lstrip("?")
            if value.get(name) is None and k[0] == "?":
                continue
            if name not in value:
                return f"{path}/{name}".strip("/")
            if (bad := misfit(value[name], [*inner, "?"] if k[0] == "?" and isinstance(inner, list) else inner, f"{path}/{name}".strip("/"), strict)) is not None:
                return bad
        if "correct_index" in shape and not 0 <= value["correct_index"] < len(value["choices"]):
            return f"{path}/correct_index"
        return None
    if isinstance(shape, list):                         # 끝의 "?" 는 비어 있어도 되는 목록
        if not isinstance(value, list) or not value and shape[-1] != "?":
            return path
        return next((bad for i, x in enumerate(value) if (bad := misfit(x, shape[0], f"{path}/{i}", strict)) is not None), None)
    good = isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 100 if shape is float else type(value) is shape
    return None if good else path


def limits(kind):
    """칸마다 쓸 수 있는 글자 수. 편집 화면의 안내와 공개 검사가 함께 쓴다. 게임은 형식 파일(episode.schema.json)의 것이다."""
    if kind == "quiz":
        return {"summary": [1, 1000], "questions/prompt": [1, 400], "questions/choices": [1, 300], "questions/explanation": [1, 600]}
    if kind == "video":
        return {"title": [1, 100], "scenes/caption": [1, 80], "scenes/narration": [1, 400]}
    out = {}

    def look(node, path):
        if "$ref" in node:
            node = SCHEMA["$defs"][node["$ref"].rsplit("/", 1)[1]]
        if "maxLength" in node:
            out[path] = [node.get("minLength", 1), node["maxLength"]]
        for k, v in node.get("properties", {}).items():
            look(v, f"{path}/{k}" if path else k)
        if isinstance(node.get("items"), dict):
            look(node["items"], path)
        for k in ("then", "else"):                      # 놀이 방식마다 다른 현장
            if k in node:
                look(node[k], path)
    look(SCHEMA, "")
    return out


def check_course(kind, content, info, sections, pictures=(), fields=None):
    """공개를 막는 문제 목록."""
    try:
        empty = [p for p, s in walk(content) if not s.strip() or BLANK in s]
        errors = [Trouble(f"{path_name(p)}: 채우지 않은 칸입니다.", p) for p in empty]
        for s in (fields or {}).get("photo_slots") or []:
            photo, name = (piece(content, s["path"]) or {}).get("photo"), f"사진 칸 ‘{s['where']}, {s['what']}’"
            say = lambda text: errors.append(Trouble(f"{name}: {text}", "slot:" + s["path"]))
            if photo and photo["key"] not in pictures:
                say("없는 사진입니다. 다시 넣어 주세요.")
            elif photo:                                 # 할 일이 여럿이면 한 번에 모두 알린다
                if s["click"] and not photo.get("area"):
                    say("사진에서 직원이 누를 곳을 표시해 주세요.")
                if not s.get("ok"):
                    say("사진과 글이 맞는지 확인하고 표시해 주세요.")
            elif s["required"]:
                say("꼭 필요한 사진이 비어 있습니다.")
        errors += [Trouble(f"{path_name(p)}: 매뉴얼에서 바뀐 곳입니다. 읽어 보고 맞으면 ‘지금 글 그대로 두기’를 누르고, 아니면 고쳐 주세요.", p) for p in ((fields or {}).get("changed") or {})]
        for path, key in pictured(content):             # 사진 칸 목록에 없는 사진도 모두 본다. 다른 매뉴얼의 사진이나 파일 경로를 가리킬 수 없다
            if key not in pictures and not any(e.path == "slot:" + path for e in errors):
                errors.append(Trouble(f"{path_name(path)}: 이 매뉴얼에 없는 사진입니다. 다시 넣어 주세요.", path))
        stale = F.problems(info["facts"], sections)     # 원문에서 바뀐 문장을 붙들고 있는 항목은 근거가 되지 못한다
        ids = {f["id"] for f in info["facts"]} - set(stale)
        for path, x in parts(kind, content):
            if x["source_section"] not in sections or not set(x.get("facts") or []) <= ids:
                errors.append(Trouble(f"{path_name(path)}: 지금 정리 자료에 없는 근거입니다. 근거를 다시 골라 주세요.", path))
        errors += [Trouble(f"{path_name(path)}: 근거로 쓴 “{open_[0][:60]}”이 언제의 일인지 정해지지 않았습니다. 정리 자료에서 ‘적용 상황’를 먼저 정해 주세요.", path)
                   for path, x in parts(kind, content) if (open_ := W.open_(x, info["facts"], sections))]
        errors += [Trouble(text, path) for path, text in wrongs.clashes(kind, content, info["facts"], sections)[0]]
        for path, (_, _, lack, _) in B.asked(kind, content, (fields or {}).get("cells"), info["facts"], sections):      # 때는 짐작해서 붙이지 않는다. 근거를 모르는 보기는 담당자가 고르게 한다
            errors += [Trouble(f"{path_name(q)}: 언제의 일인지 알 수 없습니다. 이 보기의 근거 문장을 골라 주세요.", q) for n in lack for q in [f"{path}/choices/{n}"]]
        errors += [Trouble(f"{path_name(path)}: {why}", path) for path, why in B.turned(kind, content, (fields or {}).get("cells"), info["facts"])]
        errors += [Trouble(f"{path_name(path)}: {why}", path) for path, why in B.loose(kind, content, (fields or {}).get("cells"), info["facts"])[0]]
        errors += [Trouble(f"{path_name(path)}: {why}", path) for path, why in unwritten(kind, content, info["facts"], sections)]
        errors += [Trouble(f"{path_name(path)}: {why}", path) for path, why in truth.swapped(kind, content, (fields or {}).get("born"), info["facts"])]
        if kind == "game":                              # 빈칸이나 사진처럼 이미 알린 자리는 다시 적지 않는다
            told = {e.path.removeprefix("slot:") for e in errors}
            for i, r in enumerate(content["rounds"]):   # 이름이나 글이 같은 단서는 직원이 가려 고를 수 없다
                box, one_of = ("items", "항목") if r.get("play") else ("clues", "단서")
                for k, what in (("name", "이름"), ("text", "글") if r.get("play") else ("card", "카드 글")):
                    first = {}
                    for j, c in enumerate(r[box]):
                        if c.get(k, "").strip() and BLANK not in c[k] and (same := first.setdefault(F.same_key(c[k]), j)) != j:
                            errors.append(Trouble(f"{path_name(f'rounds/{i}/{box}/{j}')}: {one_of} {same + 1}과 {what}이 같습니다. 서로 다르게 써 주세요.", f"rounds/{i}/{box}/{j}/{k}"))
                ids, words = set(), set()
                for k in ("clues", "items", "choices"):     # 같은 조각을 두 번 넣으면 직원이 무엇을 골랐는지 가릴 수 없다
                    for j, x in enumerate(r.get(k) or []):
                        same = x["id"] in ids or k == "choices" and x["text"].strip() and F.same_key(x["text"]) in words
                        ids.add(x["id"]), words.add(F.same_key(x["text"])) if k == "choices" else None
                        errors += [Trouble(f"{path_name(f'rounds/{i}/{k}/{j}')}: 앞의 것과 똑같습니다. 하나를 빼거나 다르게 써 주세요.", f"rounds/{i}/{k}/{j}")] if same else []
            return errors + [e for e in episode_errors(content, sections, pictures) if not any(e.path == t or e.path.startswith(t + "/photo") for t in told if t)]
        room = limits(kind)
        errors += [Trouble(f"{path_name(p)}: {most}자까지 쓸 수 있습니다. 지금 {len(s)}자입니다.", p) for p, s in walk(content) if len(s) > (most := room.get(re.sub(r"/\d+", "", p), (0, 9999))[1])]
        if kind == "quiz":
            if set(content) != {"summary", "questions"} or not 1 <= len(content["questions"]) <= 10:
                errors.append("문제는 1개에서 10개까지입니다.")
            for n, q in enumerate(content["questions"], 1):
                if not 2 <= len(q["choices"]) <= 5 or len(set(full := [F.same_key(c) for c in q["choices"] if c.strip()])) != len(full):
                    errors.append(Trouble(f"문제 {n}: 서로 다른 보기를 2개에서 5개까지 넣으세요.", f"questions/{n - 1}"))
                if type(q["correct_index"]) is not int or not 0 <= q["correct_index"] < len(q["choices"]):
                    errors.append(Trouble(f"문제 {n}: 정답을 고르세요.", f"questions/{n - 1}"))
        else:
            if set(content) != {"title", "scenes"} or not 1 <= len(content["scenes"]) <= 10:
                errors.append("영상 장면은 1개에서 10개까지입니다.")
            for n, s in enumerate(content["scenes"], 1):
                if s.get("image") not in CATALOG["images"]:
                    errors.append(Trouble(f"영상 장면 {n}: 그림을 고르세요.", f"scenes/{n - 1}"))
        return errors
    except (KeyError, TypeError, AttributeError, IndexError):
        return ["내용의 형식이 맞지 않습니다."]


def unwritten(kind, content, facts, sections):
    """[(자리, 까닭)] 「순서 맞추기」의 매뉴얼에 없는 단계. 차례를 매뉴얼로 확인할 수 없어 공개를 막는다."""
    return [(f"rounds/{i}/items/{j}", f"{F.josa('‘' + x['text'][:60] + '’', '은/는')} {steps.OWN}입니다. 순서 맞추기에는 매뉴얼에 적힌 단계만 넣을 수 있습니다. 매뉴얼의 문장대로 적고 그 문장을 근거로 고르거나, 이 항목을 빼 주세요.")
            for i, r in enumerate(content["rounds"] if kind == "game" else []) if r.get("play") == "sequence" and "" not in [x["text"].strip() for x in r["items"]] and not any(BLANK in x["text"] for x in r["items"])
            for j, (x, c) in enumerate(zip(r["items"], steps.backing(r["items"], facts, sections))) if not c]


def check_row(db, row):
    return check_course(row["kind"], row["content"], version_info(db, row["version_id"]), get_sections(db, row["version_id"]),
                        photos.keys(db, row["manual_id"]), row["fields"])


def wrong_rows(db, row, user_id=None):
    return wrongs.rows(row, version_info(db, row["version_id"])["facts"], get_sections(db, row["version_id"]), user_id)


def answer_checks(db, row, user_id=None):
    """화면에 보낼 답과, 한 번에 확인할 묶음."""
    return judging(row, version_info(db, row["version_id"])["facts"], get_sections(db, row["version_id"]), user_id)


def judging(row, facts, sections, user_id=None):
    if row["state"] not in ("draft", "review"):
        return {"wrongs": [], "groups": [], "around": {}, "fix": {}, "solved": [], "pairs": [], "orders": [], "basis": {}}
    items = wrongs.rows(row, facts, sections, user_id)
    return {"wrongs": items, "groups": wrongs.groups(row, items, facts, sections, user_id), "around": around(items, sections), "fix": row["fields"].get("fix") or {}, "solved": tried_by(row, user_id),
            "pairs": wrongs.clashes(row["kind"], row["content"], facts, sections)[2], "orders": orders(row["kind"], row["content"], B.known(row), facts, sections), "basis": B.chosen(row, facts, sections)}


def around(items, sections):
    """답 확인에 함께 보일 근거 절의 글 전체. 예외나 조건을 앱이 낱말로 가려 보인 것에 빠진 줄이 있을 수 있다."""
    return {k: F.rows(sections[k]) for x in items for k in x["proof"]["section"].split(" / ") if k in sections}


def check_wrong(db, user, course_id, path, key, said, ok, fix=False):
    """담당자는 초안에서, 검수자는 검수 중에 직접 풀어 본 뒤 묶음마다 확인한다. fix 는 검수자가 「고쳐야 함」을 고른 것이다."""
    row = lock_course(db, course_id)
    want = {"author": "draft", "reviewer": "review"}.get(user["role"], row["state"] if row["state"] in ("draft", "review") else "draft")      # 운영자는 초안에서는 작성자, 검수 중에는 검수자로 확인한다
    if row["state"] != want:
        raise Problem(409, "지금은 답을 확인할 때가 아닙니다. 새로 고쳐 상태를 확인해 주세요.")
    now = answer_checks(db, row, user["id"])
    if want == "review" and str(path).startswith(("questions/", "rounds/")) and str(path).split("/")[-1] not in map(str, now["solved"]):
        raise Problem(400, "먼저 직접 풀어 본 뒤 확인해 주세요. ‘해 보기’에서 이 자리를 풀면 표시할 수 있습니다.")
    row["fields"] = wrongs.mark(row, now["wrongs"], now["groups"], user, path, key, said, ok)
    row["fields"]["fix"] = {k: v for k, v in now["fix"].items() if k != path} | ({path: user["name"]} if fix and not ok else {})
    db.execute("UPDATE courses SET fields = %s WHERE id = %s", (Jsonb(row["fields"]), course_id))
    return answer_checks(db, row, user["id"])


def event(db, course_id, actor_id, action, note, content, limit=1000):
    db.execute("INSERT INTO course_events(course_id, actor_id, action, note, content_sha256) VALUES (%s,%s,%s,%s,%s)",
               (course_id, actor_id, action, note[:limit], sha(content)))


def new_course(db, user_id, version_id, kind, origin, state, content, fields=None, replaces=None):
    if kind not in KINDS:
        raise Problem(400, "만들 것을 골라 주세요.")
    info = version_info(db, version_id)
    lock_manual(db, info["manual_id"])
    info = version_info(db, version_id)
    if info["version"] != info["latest_version"]:
        raise Problem(409, "이미 더 새로운 개정본이 있습니다. 최신 개정본에서 만들어 주세요.")
    if info["facts_state"] != "confirmed":
        raise Problem(409, "정리 자료를 먼저 확정해 주세요.")
    if replaces and db.execute("SELECT 1 FROM courses WHERE replaces = %s AND state IN ('generating','draft','review')", (replaces,)).fetchone():
        raise Problem(409, "이 콘텐츠를 고치는 초안이 이미 있습니다.")
    content = stamp(content, info)
    cid = db.execute("""INSERT INTO courses(version_id, kind, state, origin, content, fields, replaces, created_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                     (version_id, kind, state, origin, Jsonb(content), Jsonb(fields or {}), replaces, user_id)).fetchone()["id"]
    event(db, cid, user_id, "초안 시작", {"local_ai": "AI", "manual": "직접 작성", "sample": "설치 예시"}[origin], content)
    return cid


def lock_course(db, course_id):
    """항상 매뉴얼 → 콘텐츠 순서로 잠가 개정 등록과 엇갈려도 교착이나 빈 결과가 생기지 않게 한다."""
    row = one(db, "SELECT v.manual_id FROM courses c JOIN manual_versions v ON v.id = c.version_id WHERE c.id = %s", (course_id,))
    lock_manual(db, row["manual_id"])
    return course(db, course_id)


def course(db, course_id):
    return one(db, """SELECT c.*, v.version, v.manual_id, v.facts, v.content_sha256 AS manual_sha, v.title AS manual_title, v.departments,
            m.latest_version, m.current_version, cu.name AS creator, ru.name AS reviewer
        FROM courses c JOIN manual_versions v ON v.id = c.version_id JOIN manuals m ON m.id = v.manual_id
        LEFT JOIN users cu ON cu.id = c.created_by LEFT JOIN users ru ON ru.id = c.reviewed_by
        WHERE c.id = %s""", (course_id,))


def course_title(row):
    return row["content"].get("title") or (f"{row['manual_title']} 퀴즈" if row["kind"] == "quiz" else f"제목 없는 {KINDS[row['kind']]}")


def _expect(row, state, edit_no):
    if row["state"] != state:
        raise Problem(409, f"그사이 상태가 ‘{F.josa(STATES[row['state']] + '’', '으로/로')} 바뀌었습니다. 새로 고쳐 확인해 주세요.")
    if row["edit_no"] != edit_no:
        raise Problem(409, "그사이 다른 사람이 내용을 고쳤습니다. 새로 고쳐 최신 내용을 확인해 주세요.")


def clean_fields(fields):
    if not isinstance(fields, dict):
        return {}
    changed = fields.get("changed")
    unsourced = [p[:120] for p in _list(fields.get("unsourced")) if isinstance(p, str)][:300]
    changed = {str(k)[:120]: {"old": str(v.get("old", ""))[:600], "new": str(v.get("new", ""))[:600]}
               | ({"fresh": v["fresh"]} if isinstance(v.get("fresh"), dict) and len(json.dumps(v["fresh"])) < 12_000 else {})
               for k, v in list((changed if isinstance(changed, dict) else {}).items())[:200] if isinstance(v, dict)}
    read = {str(k)[:120]: str(v)[:600] for k, v in list((fields.get("read") if isinstance(fields.get("read"), dict) else {}).items())[:300]}
    return {"unsourced": unsourced, "read": read, "changed": changed, "photo_slots": clean_slots(fields.get("photo_slots"))}


def still_open(row, sent, raw, content):
    """화면이 표시를 빠뜨리고 보내도, 글이 그대로면 ‘AI가 지어낸 글’과 ‘매뉴얼이 바뀜’ 표시를 되살린다. 지운 까닭은 글을 고쳤거나 그대로 두기를 누른 것이어야 한다."""
    leaf = lambda p: re.sub(r"/\d+", "", p)
    was, now, mine = dict(walk(row["content"])), dict(walk(content)), row["fields"]
    made = {(leaf(p), was[p]) for p in mine.get("unsourced") or [] if was.get(p, "").strip()}
    sent["unsourced"] = list(dict.fromkeys([*sent["unsourced"], *(p for p, s in now.items() if (leaf(p), s) in made)]))
    kept = {str(x) for x in _list(raw.get("kept") if isinstance(raw, dict) else None)}
    here = {(v["old"], v["new"]) for v in sent["changed"].values()}
    look = lambda c, p: piece(c, p) or dict(walk(c)).get(p)
    for path, v in (mine.get("changed") or {}).items():
        if (v["old"], v["new"]) in here or f"{v['old']}\n{v['new']}" in kept or (old := look(row["content"], path)) is None:
            continue
        if at := next((p for p in dict.fromkeys([path, *(q for q, _ in parts(row["kind"], content)), *now]) if leaf(p) == leaf(path) and look(content, p) == old), None):
            sent["changed"][at] = v
    return sent


def keep_slots(row, fields, content):
    """저장된 꼭 필요한 사진 칸은 화면이 빠뜨리고 보내도 남긴다. 화면에서 ‘이 칸 없애기’를 누른 자리(dropped)와 부분째 뺀 자리만 없어진다. 꼭 필요한지는 화면에서 바꿀 수 있다."""
    fields = fields if isinstance(fields, dict) else {}
    try:
        old, new = dict(_bare_parts(row["kind"], row["content"])), dict(_bare_parts(row["kind"], content))
    except (KeyError, TypeError, AttributeError, IndexError):
        return fields                                   # 모양이 다른 내용은 저장할 때 막힌다
    slots, gone = [s for s in _list(fields.get("photo_slots")) if isinstance(s, dict)], {str(p) for p in _list(fields.get("dropped"))}
    have = {s.get("path") for s in slots}
    for s in clean_slots(row["fields"].get("photo_slots")):
        was = old.get(s["path"])
        if not s["required"]:
            continue
        if was is None:                                 # 근거가 달린 조각이 아닌 자리는 그 자리가 남아 있는지만 본다
            at = s["path"] if piece(content, s["path"]) is not None else None
        elif new.get(s["path"]) == was or s["path"] in new and new[s["path"]] not in old.values():
            at = s["path"]                              # 그대로이거나 그 자리에서 글만 고쳤다
        else:
            at = next((p for p, x in new.items() if x == was), None)
        if at and at not in have and at not in gone:
            slots.append(s | {"path": at, "where": s["where"] if at == s["path"] else path_name(at)})
            have.add(at)
    return fields | {"photo_slots": slots}


def _bare_parts(kind, content):
    """사진을 뺀 조각의 글. 자리가 바뀌었는지 견줄 때 쓴다."""
    for path, x in parts(kind, content):
        yield path, json.dumps({k: v for k, v in x.items() if k != "photo"}, ensure_ascii=False, sort_keys=True)


def _list(value):
    return value if isinstance(value, list) else []


def clean_slots(slots):
    """사진 칸: 어느 장면에 무엇을 어떻게 찍어 넣을지. 넣은 사진은 콘텐츠의 그 자리(path)에 있다."""
    return [{"id": f"slot{n}", **{k: str(x.get(k) or "")[:300] for k in ("path", "where", "what", "how", "kind", "ask")},
             **{k: bool(x.get(k)) for k in ("required", "click", "ok", "again")},
             "facts": [str(i)[:8] for i in _list(x.get("facts"))][:20], "candidates": [str(i)[:20] for i in _list(x.get("candidates"))][:20]}
            for n, x in enumerate([x for x in _list(slots) if isinstance(x, dict)][:60], 1)]


def save_draft(db, user_id, course_id, edit_no, content, fields, slots=True):
    row = lock_course(db, course_id)
    _expect(row, "draft", edit_no)
    if not isinstance(content, dict) or len(json.dumps(content)) > 300_000 or set(content) - set(row["content"]) - {"minutes"}:
        raise Problem(400, "내용의 형식이 맞지 않습니다.")
    if (bad := misfit(content, SHAPE[row["kind"]], strict=True)) is not None:
        raise Problem(400, f"내용의 형식이 맞지 않아 저장하지 않았습니다({path_name(bad)}). 화면을 새로 고친 뒤 다시 해 주세요.")
    album = photos.keys(db, row["manual_id"])
    if row["kind"] == "game" and (odd := next((f"rounds/{n}/labels" for n, r in enumerate(content["rounds"])
                                               if set(r.get("labels") or {}) - {k for s in CATALOG["scenes"].values() for k in s["labels"]}), None)):
        raise Problem(400, f"{path_name(odd)}: 그림에 없는 표지판입니다.")
    if lost := next((path for path, key in pictured(content) if key not in album), None):
        raise Problem(400, f"{path_name(lost)}: 이 매뉴얼에 없는 사진이라 저장하지 않았습니다. 그 자리의 사진을 빼거나 다른 사진으로 바꿔 주세요.")
    info, asked = version_info(db, row["version_id"]), {s["path"]: s for s in row["fields"].get("photo_slots") or [] if s["required"]}
    fields = keep_slots(row, fields, content) if slots else fields
    was, cells = row["content"], B.known(row)
    row |= {"content": stamp(content, info), "fields": still_open(row, clean_fields(fields), fields, content) | {k: row["fields"][k] for k in ("checks", "rejected", "made", "left_out", "why", "quoted", "born") if k in row["fields"]}}
    row["fields"]["cells"] = B.follow(row["kind"], was, content, cells, info["facts"], fields.get("basis") if isinstance(fields, dict) else None)
    db.execute("UPDATE courses SET content = %s, fields = %s, edit_no = edit_no + 1 WHERE id = %s", (Jsonb(content), Jsonb(row["fields"]), course_id))
    eased = [s["where"] or path_name(p) for p, s in asked.items() if any(x["path"] == p and not x["required"] for x in row["fields"]["photo_slots"]) or p in [str(x) for x in _list(fields.get("dropped") if isinstance(fields, dict) else None)]]
    event(db, course_id, user_id, "고침", f"꼭 필요한 사진 칸을 없애거나 선택으로 바꿈: {', '.join(eased)}" if eased else "", content)
    return check_row(db, row) + unread(row)


def submit(db, user_id, course_id, edit_no):
    row = lock_course(db, course_id)
    _expect(row, "draft", edit_no)
    errors = check_row(db, row) + unread(row)
    if errors:
        raise Problem(400, f"검수를 요청하기 전에 고칠 곳이 {len(errors)}개 있습니다. " + " / ".join(errors[:5]))
    items = answer_checks(db, row)["groups"]
    if n := wrongs.left(items):
        raise Problem(400, f"답을 확인하지 않은 곳이 {n}군데 있습니다. ‘답 확인’에서 매뉴얼 문장과 맞춰 봐 주세요.")
    db.execute("UPDATE courses SET state = 'review', submitted_by = %s, problem = '' WHERE id = %s", (user_id, course_id))
    event(db, course_id, user_id, "검수 요청", f"답을 {len(items)}군데로 나누어 확인함" if items else "", row["content"])


def reject(db, user_id, course_id, edit_no, reason):
    reason = reason.strip()
    if len(reason) < 5:
        raise Problem(400, "무엇을 고쳐야 하는지 5자 이상 적어 주세요.")
    row = lock_course(db, course_id)
    _expect(row, "review", edit_no)
    # 다시 올라왔을 때 무엇을 고쳤는지 보이게 돌려보낸 때의 내용을 남긴다
    db.execute("UPDATE courses SET state = 'draft', problem = %s, fields = fields || %s WHERE id = %s",
               ("반려: " + reason[:1000], Jsonb({"rejected": {"reason": reason[:1000], "content": row["content"]}}), course_id))
    event(db, course_id, user_id, "반려", reason, row["content"])


def withdraw(db, user_id, course_id, edit_no):
    """담당자가 검수 요청을 되돌린다."""
    row = lock_course(db, course_id)
    _expect(row, "review", edit_no)
    db.execute("UPDATE courses SET state = 'draft' WHERE id = %s", (course_id,))
    event(db, course_id, user_id, "검수 요청 되돌림", "", row["content"])


def tried(db, course_id, user_id, item, seen):
    """해 보기에서 푼 자리를 적는다. seen 은 푼 사람이 화면에서 본 글의 지문이다. 글이 바뀌면 처음부터 다시 해 봐야 한다."""
    row = lock_course(db, course_id)
    if sha(row["content"]) != seen:
        raise Problem(409, REOPEN)
    if row["state"] not in ("draft", "review"):
        return
    every, now = row["fields"].get("played") or {}, sha(row["content"])
    mine = every.get(str(user_id)) or {}
    done = mine["done"] if mine.get("sha") == now else []
    if item not in done:
        db.execute("UPDATE courses SET fields = fields || %s WHERE id = %s", (Jsonb({"played": {**every, str(user_id): {"sha": now, "done": sorted([*done, item])}}}), course_id))


REOPEN = "해 보는 사이에 글이 바뀌었습니다. 이 화면을 새로 고쳐 바뀐 글로 다시 해 보세요."


def tried_by(row, user_id):
    """이 사람이 지금 내용에서 풀어 본 자리."""
    mine = (row["fields"].get("played") or {}).get(str(user_id)) or {}
    return mine["done"] if mine.get("sha") == sha(row["content"]) else []


def played(row, user_id):
    """이 사람이 지금 내용을 끝까지 해 보았는가. 영상 대본은 해 볼 화면이 없어 묻지 않는다."""
    if row["kind"] == "video":
        return True
    return set(range(len(row["content"]["rounds" if row["kind"] == "game" else "questions"]))) <= set(tried_by(row, user_id))


def unread(row):
    """로컬 AI가 지어낸 글 가운데 담당자가 아직 그 자리를 열어 보지 않은 것."""
    seen = row["fields"].get("read") or {}
    texts = dict(walk(row["content"]))
    return [Trouble(f"{path_name(p)}: AI가 지어낸 글입니다. 열어서 읽어 보고, 맞지 않으면 고쳐 주세요.", p)
            for p in row["fields"].get("unsourced") or [] if (t := texts.get(p, "").strip()) and BLANK not in t and seen.get(p) != texts[p][:600]]


def publish(db, user_id, course_id, edit_no, seen_sha):
    row = lock_course(db, course_id)
    _expect(row, "review", edit_no)
    if user_id in (row["created_by"], row["submitted_by"]):
        raise Problem(403, "자기가 만들거나 제출한 초안은 승인할 수 없습니다. 다른 검수자에게 요청하세요.")
    if sha(row["content"]) != seen_sha:
        raise Problem(409, "화면에서 확인한 내용과 저장된 내용이 다릅니다. 새로 고쳐 다시 확인해 주세요.")
    errors = check_row(db, row)
    if errors or row["version"] != row["latest_version"]:
        raise Problem(409, "지금 매뉴얼과 맞지 않아 공개할 수 없습니다. " + " / ".join(errors[:3]))
    if not played(row, user_id):
        raise Problem(400, "직원이 보는 화면으로 끝까지 해 본 기록이 없습니다. ‘해 보기’를 눌러 마지막까지 해 본 뒤 승인해 주세요.")
    items = answer_checks(db, row, user_id)["groups"]
    if n := wrongs.left(items, user_id):
        raise Problem(400, f"검수자가 답을 확인하지 않은 곳이 {n}군데 있습니다. 매뉴얼 문장과 맞춰 본 뒤 승인해 주세요.")
    approve_version(db, user_id, row["version_id"])
    _go_live(db, user_id, row)
    event(db, course_id, user_id, "승인하고 공개", f"매뉴얼 v{row['version']} ({row['manual_sha'][:12]})" + (f", 답을 {len(items)}군데로 나누어 확인함" if items else ""), row["content"])


def _go_live(db, user_id, row):
    if row["replaces"]:
        for old in db.execute("UPDATE courses SET state = 'retired' WHERE id = %s AND state IN ('published','held') RETURNING id, content",
                              (row["replaces"],)).fetchall():
            event(db, old["id"], user_id, "닫음", "새 내용으로 바꿈", old["content"])
    db.execute("UPDATE courses SET state = 'published', reviewed_by = %s, published_at = now() WHERE id = %s", (user_id, row["id"]))


def unpublish(db, user_id, course_id, reason):
    if len(reason.strip()) < 5:
        raise Problem(400, "공개를 멈추는 이유를 5자 이상 적어 주세요.")
    row = lock_course(db, course_id)
    if row["state"] != "held":
        _expect(row, "published", row["edit_no"])
    db.execute("UPDATE courses SET state = 'retired' WHERE id = %s", (course_id,))
    event(db, course_id, user_id, "공개 중단", reason.strip(), row["content"])


def discard(db, user_id, course_id, edit_no):
    row = lock_course(db, course_id)
    _expect(row, "draft", edit_no)
    db.execute("UPDATE courses SET state = 'retired' WHERE id = %s", (course_id,))
    event(db, course_id, user_id, "초안 버림", "", row["content"])


def is_sample(row):
    """승인한 사람 없이 설치 때 들어온 예시. 이 예외는 그때의 판과 내용에만 있고 어디로도 이어지지 않는다(approval.sql)."""
    return row["origin"] == "sample" and row["reviewed_by"] is None


def stop_sample(db, user_id, row):
    db.execute("UPDATE courses SET state = 'held' WHERE id = %s", (row["id"],))
    event(db, row["id"], user_id, "공개 멈춤", "설치 예시는 승인한 사람이 없어 고치거나 새 판으로 옮긴 채로 공개할 수 없음", row["content"])


def install_sample(db, manual, items, clip, folder):
    """시작 절차 전용. 가상 예시를 넣고 사람이 검수한 기록이 아님을 이력에 남긴다. items: {kind: content}, clip: 미리 만들어 둔 예시 영상(확장자 없이)"""
    mid = db.execute("INSERT INTO manuals(title, departments) VALUES (%s,%s) RETURNING id", (manual["title"], manual["departments"])).fetchone()["id"]
    vid = _add_version(db, None, mid, 1, manual["title"], "", manual["departments"], "", manual["sections"], {})
    items_facts = F.tidy(F.split(manual["sections"]), manual["sections"], {})
    db.execute("UPDATE manual_versions SET facts = %s, facts_state = 'confirmed', emergency = '{}', published_at = now() WHERE id = %s", (Jsonb(items_facts), vid))
    db.execute("UPDATE manuals SET current_version = 1 WHERE id = %s", (mid,))
    for kind, content in items.items():
        cid = new_course(db, None, vid, kind, "sample", "draft", content)
        name = f"course-{cid}-{sha(content)[:12]}"
        db.execute("INSERT INTO samples(course_id, version_id, content, clip) SELECT id, version_id, content, %s FROM courses WHERE id = %s", (name + ".webm" if kind == "video" else "", cid))
        row = course(db, cid)
        if errors := check_row(db, row):
            raise SystemExit("\n".join(errors))
        _go_live(db, None, row)
        event(db, cid, None, "설치 예시 공개", "시작 절차가 넣은 가상 예시입니다. 사람이 검수한 기록이 아닙니다.", content)
        if kind == "video":
            mark = sha(row["content"])
            folder.mkdir(parents=True, exist_ok=True)
            for x in (".webm", ".vtt"):
                shutil.copyfile(clip.with_suffix(x), folder / (name + x))
            seconds = json.loads(clip.with_suffix(".json").read_text("utf-8"))["seconds"]
            db.execute("INSERT INTO videos(course_id, state, file, seconds, content_sha256) VALUES (%s,'published',%s,%s,%s)", (cid, name + ".webm", seconds, mark))


# ---- 바뀐 부분만 다시 만들기 ---------------------------------------------------

def _fit(words, high):
    return words if len(words) <= high else words[:high - 1].rsplit(" ", 1)[0] + "…"


def prints(*values):
    """글마다의 지문. 앱이나 로컬 AI가 쓴 글을 적어 두면, 나중에 사람이 고친 글을 가려 지킬 수 있다."""
    return sorted({sha(s.strip())[:12] for v in values for _, s in walk(v) if s.strip()})


def by_hand(text, made):
    """사람이 쓴 글인가. 적어 둔 것이 없는 옛 콘텐츠는 모두 사람이 쓴 것으로 본다."""
    return bool(text.strip()) and (made is None or sha(text.strip())[:12] not in made)


def remap(kind, content, old_facts, facts):
    """옛 항목을 가리키는 근거를 새 정리 자료로 옮긴다. {옛 항목 id: 새 항목 또는 None}"""
    known, by_sentence, moved = {f["id"]: f for f in old_facts}, {}, {}
    for f in facts:
        by_sentence.setdefault((f["source_section"], f["sentence"]), f)
    ids = {(f["id"], f["sentence"]) for f in facts}
    for _, x in parts(kind, content):
        out = []
        for i in x.pop("facts", None) or []:
            old = known.get(i)
            if not old:
                continue
            if (i, old["sentence"]) in ids:
                out.append(i)
                continue
            new = by_sentence.get((old["source_section"], old["sentence"]))
            if not new:                                 # 인용한 절에서 바뀐 문장이 먼저다. 다른 절의 같은 문장은 그런 문장이 없을 때만 권한다
                same = [f for f in facts if F.same_key(f["source_section"]) == F.same_key(old["source_section"])]
                new = moved[i] = F.closest(old["sentence"], same, .5) or F.closest(old["sentence"], facts)
            if new:
                out.append(new["id"])
                x["source_section"] = new["source_section"]
        if out:
            x["facts"] = list(dict.fromkeys(out))
    return moved


def settle(kind, content, old_facts, facts, before, after):
    """콘텐츠의 근거를 새 판의 같은 절, 같은 자리의 같은 문장으로만 옮긴다. 하나라도 그 자리에 없으면 까닭을 돌려준다.
    다른 절에 같은 문장이 남아 있어도 그 절의 일이 다를 수 있어 잇지 않는다."""
    known, home, whys = {f["id"]: f for f in old_facts}, placed(before, after), []
    low = F.under(before), F.under(after)
    count = lambda s, body: sum(F.same_key(s) == F.same_key(u) for u in F.units(body))
    for path, x in parts(kind, content):
        out, to = [], home.get(x["source_section"])
        if to is None:
            whys.append(f"근거로 쓴 절 ‘{x['source_section']}’이 없어졌거나 제목과 글이 함께 바뀌었습니다.")
            continue
        if not x.get("facts") and F.gap(before.get(x["source_section"], ""), after[to], loose=True):
            whys.append(f"근거로 쓴 절 ‘{x['source_section']}’의 글이 바뀌었습니다.")
        for i in x.pop("facts", None) or []:
            old = known.get(i)
            if not old:
                whys.append("근거로 쓴 항목을 찾지 못했습니다.")
                continue
            key, s = old["source_section"], old["sentence"]
            here, say = home.get(key), f"(“{s[:80]}”)"
            mine = F.units(s)
            if here is None or not mine or any(count(u, after[here]) < max(1, count(u, before.get(key, ""))) for u in mine):
                whys.append(f"근거로 쓴 문장이 바뀌었습니다{say}.")
            elif [F.same_key(n) for n in W.inner(key, s, before)[0]] != [F.same_key(n) for n in W.inner(here, s, after)[0]]:
                whys.append(f"근거로 쓴 문장이 다른 제목 아래로 옮겨졌습니다{say}.")
            elif any(low[0].get(key, {}).get(u) != low[1].get(here, {}).get(u) for u in mine):
                whys.append(f"근거로 쓴 문장을 이끄는 글이 바뀌었습니다{say}.")
            else:
                same = [f for f in facts if f["source_section"] == here and F.same_key(f["sentence"]) == F.same_key(s)]
                new = next((f for f in same if f["id"] == i), None) or next((f for f in same if f["kind"] == old["kind"]), None) or next(iter(same), None)
                if new:
                    out.append(new["id"])
                else:
                    whys.append(f"근거로 쓴 문장이 새 정리 자료에 없습니다{say}.")
        x["source_section"] = to
        if out:
            x["facts"] = list(dict.fromkeys(out))
    return list(dict.fromkeys(whys))


def renew(old, facts):
    """멈춘 콘텐츠를 새 판으로 옮긴다. 원문을 그대로 옮긴 글은 새 원문으로 바꾸고, 사람이 볼 곳은 표시한다.
    사람이 고친 글은 바꾸지 않고, 새 문장을 넣은 글을 나란히 보이게 표시에 담는다.
    old: 콘텐츠 줄에 hit(바뀐 조각)를 더한 것. (콘텐츠, 표시, 사진 칸, 새로 쓸 근거 항목, 앱이 쓴 글의 지문)"""
    made, offers = old["fields"].get("made"), {}
    kind, content, hit = old["kind"], copy.deepcopy(old["content"]), old["hit"]
    moved = remap(kind, content, old["facts"], facts)
    known = {f["id"]: f for f in old["facts"]}
    swaps = {known[i]["sentence"]: f["sentence"] if f else "" for i, f in moved.items()}

    def swap(text):
        for before, after in swaps.items():
            if after and before in text:            # ‘15분 …’ 안의 ‘5분 …’은 바꾸지 않는다
                text = F.whole(before).sub(lambda _: after, text)
            elif after and text.endswith("…") and len(text) > 8 and before.startswith(text[:-1]):
                text = _fit(after, max(len(text), 60))
        return text

    def each(value, path=""):
        if isinstance(value, dict):
            return {k: v if k in ("source", "facts", "source_section", "id") else each(v, f"{path}/{k}" if path else k) for k, v in value.items()}
        if isinstance(value, list):
            return [each(v, f"{path}/{i}") for i, v in enumerate(value)]
        new = swap(value) if isinstance(value, str) else value
        if new != value and value.strip() not in swaps and by_hand(value, made):
            offers[path] = new
            return value
        return new

    content = each(content)
    made = made if made is None else sorted({*made, *prints(content)} - {sha(s.strip())[:12] for _, s in walk(old["content"]) if by_hand(s, made)})
    if kind == "quiz":                                  # 새 정답이 오답 보기에 이미 있었으면, 이제 틀린 값이 된 옛 정답과 맞바꾼다
        for q, before in zip(content["questions"], old["content"]["questions"]):
            right = q["correct_index"]
            q["choices"] = [before["choices"][right] if i != right and c.strip() and c == q["choices"][right] else c
                            for i, c in enumerate(q["choices"])]
    now = {f["id"]: f for f in facts}
    changed = {}
    for path, x in parts(kind, content):
        if path in hit:
            new = " ".join(now[i]["sentence"] for i in x.get("facts") or [] if now[i]["sentence"] in swaps.values())
            if not (path.startswith("lesson/rules/") and x["text"] in swaps.values()):
                changed[path] = {"old": hit[path]["old"], "new": new or hit[path]["new"]}
    # 근거가 달리지 않은 글에 옛 숫자가 남았는지 본다
    amounts = {n for f in facts for n in F.amounts(f["sentence"])}
    stale = {n for o in swaps for n in F.amounts(o)} - amounts
    stale |= {(s, n, "") for s, n, _ in stale if not any((s, n) == x[:2] for x in amounts)}
    wrong = {f"questions/{n}/choices/{i}" for n, q in enumerate(content.get("questions") or []) for i in range(len(q["choices"])) if i != q["correct_index"]}
    for path, text in walk(content):
        if path not in wrong and stale & F.amounts(text) and not any(path.startswith(p + "/") for p in changed):
            changed[path] = {"old": text[:600], "new": "바뀐 매뉴얼에서 없어진 숫자가 들어 있습니다."}
    texts = dict(walk(content))
    for path, new in offers.items():                    # 고친 글 옆에 놓을 새 글
        home = next((p for p, _ in parts(kind, content) if path.startswith(p + "/")), None)
        if home not in changed:
            home = home if home and home in hit else path
            changed.setdefault(home, {"old": texts[path][:600], "new": new[:600]})
        top = path[len(home):].strip("/").split("/")[0]
        fresh = changed[home].setdefault("fresh", {})
        if top and top not in fresh:
            fresh[top] = copy.deepcopy(piece(content, home)[top])
        if path == home:
            fresh[""] = new
        else:
            box, rest = fresh, path[len(home):].strip("/").split("/")
            for k in rest[:-1]:
                box = box[int(k) if isinstance(box, list) else k]
            box[int(rest[-1]) if isinstance(box, list) else rest[-1]] = new
    slots = clean_slots(old["fields"].get("photo_slots"))
    for s in slots:                                     # 부품, 도구, 수치가 바뀐 칸만 다시 찍게 한다
        x, gone = piece(content, s["path"]), [i for i in s["facts"] if not any(f["id"] == i and f["sentence"] == known.get(i, {}).get("sentence") for f in facts)]
        if not gone:
            continue
        text = " ".join(f["sentence"] for i in gone if (f := moved.get(i) or F.closest(known.get(i, {}).get("sentence", ""), facts)))
        same = all(w.strip() in text for w in s["what"].split(",")) and not F.strange_amounts(s["how"], text)
        s |= {"facts": (x or {}).get("facts") or [], "ok": False, "again": not same and bool(s["again"] or (x or {}).get("photo")),
              **{k: s[k] if by_hand(s[k], made) else swap(s[k]) for k in ("what", "how")}}
        if x and not same:
            x.pop("photo", None)
    story = {i for p, x in parts(kind, content) if "/items/" not in p for i in x.get("facts") or []}      # 순서와 찾기의 항목은 새 문장을 옆에 보이고 사람이 고친다
    focus = {f["id"]: f for f in moved.values() if f and f["id"] in story}
    return content, changed, slots, list(focus.values()), made


def graft(kind, content, changed, slots, fresh, unsourced, fresh_unsourced, fresh_slots, made=None):
    """새로 만든 조각을 바뀐 자리에만 끼운다. 끼운 자리는 표시를 지운다. 새 근거 없는 칸 목록을 돌려준다.
    사람이 고친 조각에는 끼우지 않고, 고르게 새 글을 표시에 담아 둔다."""
    hand = lambda x, names: any(by_hand(s, made) for n in names for q, s in walk({n: x.get(n)}) if not q.endswith(("image", "effect", "clue")))
    pool = [(p, x) for p, x in parts(kind, fresh)]

    def take(path, x):
        for n, (p, y) in enumerate(pool):
            if set(x.get("facts") or []) & set(y.get("facts") or []) and p.split("/")[-2] == path.split("/")[-2] \
                    and x.get("correct") == y.get("correct"):
                return pool.pop(n)
        return None

    def put(path, p, *names):
        nonlocal unsourced
        unsourced = [u for u in unsourced if not any(u == f"{path}/{n}" or u.startswith(f"{path}/{n}/") for n in names)] + \
            [path + u[len(p):] for u in fresh_unsourced if any(u == f"{p}/{n}" or u.startswith(f"{p}/{n}/") for n in names)]
        changed.pop(path, None)

    for path, x in list(parts(kind, content)):
        if path not in changed or path.startswith("lesson/") or not (got := take(path, x)):
            continue
        p, y = got
        names = {"game": ("name", "detail", "card") if "card" in x else ("text", "result"),
                 "quiz": ("prompt", "choices", "correct_index", "explanation"), "video": ("caption", "narration")}[kind]
        if kind == "game" and "result" in x:            # 결과 그림은 담당자가 고른 것을 둔다
            y["result"] = y["result"] | {"image": x["result"]["image"]}
        if any(not s.strip() for n in names for _, s in walk({n: y[n]})):
            continue                                    # 모델이 못 쓴 조각은 끼우지 않고 표시를 남긴다
        if hand(x, names):
            changed[path]["fresh"] = {n: y[n] for n in names}
            continue
        x |= {n: y[n] for n in names}
        if kind != "game":                              # 새 해설에 이어 적은 예외의 근거도 함께 옮긴다
            x["facts"] = y["facts"]
        put(path, p, *names)
        for new in clean_slots(fresh_slots):            # 사진 칸의 안내도 새 내용으로. 넣어 둔 사진은 남아 있으면 그대로 둔다
            if new["path"] == p:
                mine = next((s for s in slots if s["path"] == path), None)
                if mine:
                    mine |= {k: new[k] for k in ("what", "how", "kind", "required", "click", "facts", "candidates") if k not in ("what", "how") or not by_hand(mine[k], made)}
                else:
                    slots.append(new | {"path": path, "where": path_name(path), "again": True})
        if "card" in x:                                 # 이 단서로 막는 재촉도 함께 바꾼다
            r, mine = path.split("/")[1], content["rounds"][int(path.split("/")[1])]
            for k, push in enumerate(fresh["rounds"][0]["pushes"]):
                for j, old in enumerate(mine["pushes"]):
                    if push["line"] and push["answers"][0]["clue"] == y["id"] and [a["clue"] for a in old["answers"]] == [x["id"]] \
                            and not hand(old, ("line", "answers")):
                        old["line"], old["answers"][0]["reply"] = push["line"], push["answers"][0]["reply"]
                        put(f"rounds/{r}/pushes/{j}", f"rounds/0/pushes/{k}", "line", "answers")
    return list(dict.fromkeys(unsourced))


ROOM = {"game": ("rounds", 3), "quiz": ("questions", 10), "video": ("scenes", 10)}


def left_out(row, sections):
    """콘텐츠 어디에도 근거로 쓰이지 않은 매뉴얼 문장 모두. 갈래와 상관없이 세고, 안전에 가까운 것(safe)을 앞에 둔다. 정리 자료에도 없는 문장은 번호(id)가 비어 있다."""
    used = {i for _, x in parts(row["kind"], row["content"]) for i in x.get("facts") or []}
    turn, known = {i: n for n, i in enumerate(row["fields"].get("left_out") or [])}, {f["id"]: f for f in row["facts"]}      # 엔진이 넘긴 차례. 안전에 가까운 것이 앞이다
    said = {known[i]["sentence"] for i in used if i in known}
    low, out = F.under(sections), {}
    for f in row["facts"]:
        if f["sentence"] not in said:
            safe = f["kind"] in ("caution", "forbid") or bool(F.risky(f["sentence"]))
            out.setdefault((f["source_section"], f["sentence"]), f | {"barred": bool(F.barred(f, low)), "safe": safe})
    for x in F.uncovered(row["facts"], sections):
        out.setdefault((x["section"], x["sentence"]), {"id": "", "sentence": x["sentence"], "source_section": x["section"], "barred": False, "safe": bool(F.risky(x["sentence"]))})
    return sorted((f | {"when": W.time(f["source_section"], f["sentence"], sections)} for f in out.values()), key=lambda f: (not f["safe"], turn.get(f["id"], len(turn))))


def append(kind, content, fields, fact, fresh, unsourced, slots, cells=None):
    """새로 만든 문제나 현장 하나를 끝에 붙인다. (콘텐츠, 바뀐 표시)"""
    name = ROOM[kind][0]
    before = B.known({"kind": kind, "content": content, "fields": fields})
    content, at = copy.deepcopy(content), len(content[name])
    one = next((i for i, x in enumerate(fresh[name]) if fact["id"] in json.dumps(x)), 0)
    content[name].append(fresh[name][one])
    old, new = f"{name}/{one}/", f"{name}/{at}/"
    move = lambda p: new + p[len(old):] if p.startswith(old) else name + f"/{at}" if p + "/" == old else None
    wanted = [s | {"path": q, "where": path_name(q)} for s in slots if (q := move(s["path"]))]
    out = {"unsourced": [*(fields.get("unsourced") or []), *(q for p in unsourced if (q := move(p)))], "photo_slots": clean_slots([*(fields.get("photo_slots") or []), *wanted]),
           "cells": before | {q: v for p, v in (cells if cells is not None else B.start(kind, fresh)).items() if (q := move(p))}}
    whole, spot = out["cells"][name]["at"], f"{name}/{at}"      # 앱이 더한 것이라 처음부터 있던 것으로 센다
    out["cells"][name] = out["cells"][name] | {"at": whole | {"[]": [*whole["[]"], B.marks(kind, content)[name]["[]"][at]]}}
    out["cells"][spot] = out["cells"].get(spot, {}) | {"at": out["cells"][spot]["at"] | {"#": len(whole["[]"])}}
    return content, out | ({"made": sorted({*fields["made"], *prints(fresh[name][one], wanted)})} if "made" in fields else {})


def differences(old, new):
    """지난 공개본과 달라진 글. 검수자가 먼저 볼 곳이다."""
    before = dict(walk(old))
    say = lambda p, s: CATALOG["images"].get(s, s) if p.endswith(("image", "cover")) else CATALOG["people"].get(s, {}).get("short", s) if p.endswith("speaker") else s
    out = [{"path": p, "name": path_name(p), "old": say(p, before.get(p, "")), "new": say(p, s)} for p, s in walk(new)
           if before.get(p, "") != s and p.rsplit("/", 1)[-1] not in ("id", "clue", "choice", "effect", "scene")]
    was = dict(parts("game", old)) if "rounds" in old else {}
    out += [{"path": p, "name": f"{path_name(p)} > 매뉴얼에 어긋남", "old": "예" if was[p]["wrong"] else "아니요", "new": "예" if x["wrong"] else "아니요"}
            for p, x in (parts("game", new) if "rounds" in new else ()) if "wrong" in x and "wrong" in was.get(p, {}) and was[p]["wrong"] != x["wrong"]]
    for n, (a, b) in enumerate(zip(old.get("questions") or [], new.get("questions") or [])):
        if a["choices"][a["correct_index"]] != b["choices"][b["correct_index"]]:
            out.append({"path": f"questions/{n}", "name": f"문제 {n + 1} > 옳은 답", "old": a["choices"][a["correct_index"]], "new": b["choices"][b["correct_index"]]})
    kind = "game" if "rounds" in new else "quiz" if "questions" in new else "video"
    photo = lambda x: (x.get("photo") or {}).get("key")
    had = dict(parts(kind, old))
    out += [{"path": p, "name": f"{path_name(p)} > 사진", "old": "", "new": "사진을 바꾸거나 넣거나 뺐습니다."} for p, x in parts(kind, new) if p in had and photo(had[p]) != photo(x)]
    gone = {p.rsplit("/", 1)[0] for p, _ in walk(old)} - {p.rsplit("/", 1)[0] for p, _ in walk(new)}
    return out + [{"path": p, "name": path_name(p), "old": before.get(f"{p}/text") or before.get(f"{p}/name") or before.get(f"{p}/prompt") or before.get(f"{p}/line") or "내용", "new": "뺐습니다."}
                  for p in sorted(gone) if p.rsplit("/", 1)[-1].isdigit()]


def held(db, course_id):
    """새 판에서 멈췄거나 멈출 콘텐츠와, 최신 개정본에서 바뀐 조각."""
    row = course(db, course_id)
    if row["state"] != "held" and (row["state"] != "published" or row["version"] == row["latest_version"]):
        raise Problem(409, "매뉴얼이 바뀌어 다시 볼 콘텐츠만 새 판으로 옮길 수 있습니다. 새로 고쳐 상태를 확인해 주세요.")
    info = version_info(db, one(db, "SELECT id FROM manual_versions WHERE manual_id = %s AND version = %s",
                                (row["manual_id"], row["latest_version"]))["id"])
    row["hit"] = affected(row["kind"], row["content"], row["facts"], get_sections(db, row["version_id"]), get_sections(db, info["id"]))
    return row, info


def look_again(db, course_id):
    """근거로 쓴 절이 바뀐 콘텐츠를 그대로 써도 되는지 검수자가 볼 자료.
    (콘텐츠 줄, 최신 판, 새 판에 맞춘 내용, 볼 곳, 이 길로 갈 수 없는 까닭, 지문)"""
    row, info = held(db, course_id)
    before, after = get_sections(db, row["version_id"]), get_sections(db, info["id"])
    known, now = ({f["id"]: f for f in x["facts"]} for x in (row, info))
    content = copy.deepcopy(row["content"])
    # 근거 문장이 그 절, 그 자리에 그대로 있어야 한다. 앞뒤만 바뀐 것만 그대로 쓸 수 있다
    lost = settle(row["kind"], content, row["facts"], info["facts"], before, after)
    row["cells"] = B.renew(row, content, info["facts"])
    old, new, items = dict(parts(row["kind"], row["content"])), dict(parts(row["kind"], content)), []
    for path, change in row["hit"].items():
        x = old[path]
        keys = used_sections(x, known)
        right = f"{path}/choices/{x['correct_index']}" if row["kind"] == "quiz" else None
        cited = [known[i]["sentence"] for i in x.get("facts") or [] if i in known]
        first = [PREAMBLE] if (before.get(PREAMBLE) or "") != (after.get(PREAMBLE) or "") else []
        wide = lambda s: list(dict.fromkeys([*first, *(n for k in keys if k in s for n in (k, *children(s, k)))]))
        items.append({"path": path, "name": path_name(path), **change, "far": not close_by(cited, keys, before, after, change), "correct": x.get("correct"),
                      "cited": cited,
                      "lines": [{"name": path_name(p), "text": t, "right": f"{path}/{p}" == right}
                                for p, t in walk({k: v for k, v in x.items() if k not in ("id", "source_section", "spot", "image", "effect")}) if t and not p.endswith(("image", "effect"))],
                      "before": [(k, before[k]) for k in wide(before) if k in before],
                      "after": [(k, after[k]) for k in dict.fromkeys([*wide(after), *used_sections(new[path], now)]) if k in after]})
    stamp(content, info)
    if is_sample(row):
        why = "설치할 때 들어온 예시라 승인한 사람이 없습니다. 새 판으로 이어 쓸 수 없으니 담당자가 새 초안을 열어 검수를 받아야 합니다."
    elif info["facts_state"] != "confirmed":
        why = "담당자가 새 판의 정리 자료를 확정한 뒤에 확인할 수 있습니다."
    elif lost:
        why = f"{lost[0]} 그대로 쓸 수 없으니 담당자가 새 초안에서 고쳐 검수를 받아야 합니다."
    else:
        bad = check_course(row["kind"], content, info, after, photos.keys(db, row["manual_id"]), {**row["fields"], "changed": {}, "cells": row["cells"]})
        why = "새 판과 맞지 않는 곳이 있어 그대로 쓸 수 없습니다. " + " / ".join(bad[:3]) if bad else ""
    # 지문은 확인할 때 보는 글로만 만든다. 그 뒤의 판에서 관계없는 절이나 띄어쓰기, 문서 정보만 바뀌었으면 확인이 그대로 남는다
    bare = lambda rows: [[F.same_key(k), [F.same_key(s) for s in F.pieces(F.matter(b, k == PREAMBLE))]] for k, b in rows]
    seen = sha([row["content"], [[x["path"], F.same_key(x["old"]), F.same_key(x["new"]), bare(x["before"]), bare(x["after"])] for x in items]])
    return row, info, content, items, why, seen


def confirmed(row, why, seen):
    """검수자가 지금 이 판, 이 내용을 보고 남긴 확인. 그 뒤에 무엇이든 바뀌었으면 없는 것으로 본다."""
    mark = row["fields"].get("confirmed")
    return mark if mark and mark["seen"] == seen and not why else None


def bring_back(db, user_id, course_id, checked, seen_sha):
    """검수자가 바뀐 곳을 하나씩 보고 그대로 맞다고 확인하면 멈춘 콘텐츠를 다시 연다. 새 판이 공개되기 전이면
    지금 공개된 판에 붙여 열고, 새 판을 승인할 때 새 판으로 잇는다. 만들거나 제출한 사람은 할 수 없다."""
    lock_course(db, course_id)
    row, info, content, items, why, seen = look_again(db, course_id)
    if user_id in (row["created_by"], row["submitted_by"], info["created_by"]):
        raise Problem(403, "자기가 만들거나 제출한 콘텐츠, 자기가 올린 새 판은 확인할 수 없습니다. 다른 검수자에게 요청하세요.")
    if why:
        raise Problem(409, why)
    if seen != seen_sha:
        raise Problem(409, "그사이 매뉴얼이나 콘텐츠가 바뀌었습니다. 새로 고쳐 바뀐 곳을 다시 확인해 주세요.")
    if n := len({"far" if x["far"] else x["path"] for x in items} - set(checked)):        # 바뀐 곳과 먼 문장은 콘텐츠마다 한 번에 확인한다
        raise Problem(400, f"아직 확인하지 않은 곳이 {n}곳 있습니다. 바뀐 곳마다 전과 후를 보고 표시해 주세요.")
    if confirmed(row, why, seen):
        return
    name = one(db, "SELECT name FROM users WHERE id = %s", (user_id,))["name"]
    row["fields"]["confirmed"] = {"seen": seen, "by": user_id, "name": name,
                                  "at": one(db, "SELECT to_char(now(), 'YYYY-MM-DD HH24:MI') AS at")["at"]}
    db.execute("UPDATE courses SET fields = %s WHERE id = %s", (Jsonb(row["fields"]), course_id))
    event(db, course_id, user_id, "바뀐 곳 확인", f"매뉴얼 v{info['version']} (v{F.josa(row['version'], '과/와')} 견줌), {sum(not x['far'] for x in items)}곳을 하나씩, 먼 문장 {sum(x['far'] for x in items)}곳을 묶어 확인함\n"
          + "\n".join(f"{x['name']}\n  전: {x['old']}\n  후: {x['new']}\n  콘텐츠: {' / '.join(t['text'] for t in x['lines'])[:300]}" for x in items), content, 60_000)
    if info["published_at"]:
        _carry(db, user_id, row, info, content)
    elif row["state"] == "held" and row["version"] == row["current_version"]:
        db.execute("UPDATE courses SET state = 'published' WHERE id = %s", (course_id,))
        event(db, course_id, user_id, "확인하고 다시 열기", f"v{info['version']}의 바뀐 글을 보고 그대로 맞다고 확인함. 새 판을 승인하면 새 판으로 이어짐", row["content"])


def film(content, facts, sections):
    """영상에 나올 차례 [{"scene": 장면 번호 또는 None, "when": 언제의 일인지, "missed": 장면에 없는 매뉴얼의 단계}]. 장면은 매뉴얼의 차례로 놓고, 빠진 단계는 제자리에 글로만 보인다. 영상 그림과 자막에 앱이 넣는다."""
    out, scenes = [], content["scenes"]
    for n, m in steps.laid([(n, steps.cites(s, facts)) for n, s in enumerate(scenes)], facts, sections):
        when = T.when([m or scenes[n]], facts, sections)
        if m and out and out[-1]["scene"] is None and out[-1]["when"] == when and len(out[-1]["missed"]) < 4:
            out[-1]["missed"].append(m["text"])
        else:
            out.append({"scene": n if m is None else None, "when": when, "missed": [m["text"]] if m else []})
    return out


def _keep_film(db, user_id, course_id, content, was, now):
    """대본은 그대로이므로 만든 영상도 그대로 쓴다. 다만 영상에 적힌 때(제목)가 달라졌으면 옛 제목이 든 영상을 내린다."""
    db.execute("UPDATE videos SET content_sha256 = %s WHERE course_id = %s", (sha(content), course_id))
    if was != now and db.execute("UPDATE videos SET state = 'failed', problem = %s WHERE course_id = %s AND state IN ('published','review') RETURNING 1", (OLD_FILM, course_id)).fetchone():
        event(db, course_id, user_id, "영상 내림", OLD_FILM, content)


OLD_FILM = "영상에 적힌 ‘언제의 일인가요?’나 단계의 차례가 지금 매뉴얼과 다르거나 없습니다. 다시 만들어 주세요."


def recheck_shown(db, timed=False):
    """판을 올릴 때 한 번. 정답과 오답이 같은 문장이거나 매뉴얼에 없는 단계로 순서를 맞추는 공개 콘텐츠를 멈추고, 언제의 일인지나 빠진 단계가 적혀 있지 않은 옛 영상을 내린다. 멈춘 콘텐츠 수를 돌려준다.
    timed: 옛 영상에 언제의 일인지가 이미 적혀 있는가"""
    stopped = 0
    for c in db.execute("SELECT c.*, v.facts FROM courses c JOIN manual_versions v ON v.id = c.version_id WHERE c.state = 'published' AND c.reviewed_by IS NOT NULL ORDER BY c.id").fetchall():
        if misfit(c["content"], SHAPE[c["kind"]]) is not None:
            continue
        sections = get_sections(db, c["version_id"])
        if bad := [*wrongs.clashes(c["kind"], c["content"], c["facts"], sections)[0], *unwritten(c["kind"], c["content"], c["facts"], sections)]:
            db.execute("UPDATE courses SET state = 'held' WHERE id = %s", (c["id"],))
            event(db, c["id"], None, "공개 멈춤", "다시 점검: " + bad[0][1], c["content"])
            stopped += 1
        plan = film(c["content"], c["facts"], sections) if c["kind"] == "video" else []
        if not bad and plan and ([x["scene"] for x in plan] != list(range(len(c["content"]["scenes"]))) or not timed and any(x["when"] for x in plan)):
            _keep_film(db, None, c["id"], c["content"], None, True)
    return stopped


def _carry(db, user_id, row, info, content):
    """확인한 콘텐츠를 새 판에 붙여 공개한다. 이미 공개 중이면 끊기지 않는다."""
    mark = row["fields"].pop("confirmed")
    if "cells" in row["fields"]:
        row["fields"]["cells"] = B.clock(B.renew(row, content, info["facts"]), info["facts"], get_sections(db, info["id"]))
    db.execute("UPDATE courses SET state = 'published', version_id = %s, content = %s, fields = %s, reviewed_by = %s WHERE id = %s",
               (info["id"], Jsonb(content), Jsonb(row["fields"]), mark["by"], row["id"]))
    if row["kind"] == "video":
        _keep_film(db, user_id, row["id"], content, film(row["content"], row["facts"], get_sections(db, row["version_id"])), film(content, info["facts"], get_sections(db, info["id"])))
    event(db, row["id"], user_id, "확인하고 이어서 공개" if row["state"] == "published" else "확인하고 다시 공개",
          f"매뉴얼 v{info['version']}. {mark['name']} 검수자가 {mark['at']}에 바뀐 곳을 확인함", content)


# ---- 직원이 보는 것 ----------------------------------------------------------

def _shown(photo):
    """직원에게 보낼 사진 값. 담당자만 보는 설명(what)은 뺀다."""
    return {k: photo[k] for k in ("key", "area", "ask") if k in photo} if photo else None


def _dealt(choices):
    """직원에게 보낼 때의 선택지 순서. 번호나 놓인 순서로 정답을 짐작하지 못하게 글자 순서로 놓고 차례를 번호로 쓴다."""
    if any(re.search(r"위의|위 (모두|보기)|모두 (맞|옳|정답)|보기 \d|[①-⑤]", c["text"]) for c in choices):      # game.js 의 shuffled 와 같은 규칙
        return choices
    return sorted(choices, key=lambda c: (c["text"], c["id"]))


def _laid(r):
    """「순서 맞추기」와 「잘못된 곳 찾기」의 항목을 직원에게 놓는 차례. 글의 지문 차례라 정답과 상관이 없다. 정답과 같으면 바꾸는 식으로 하면, 그 규칙을 아는 사람이 답을 좁힐 수 있다."""
    return sorted(r["items"], key=lambda x: (sha(x["text"]), x["id"]))


def _spots(r):
    """「잘못된 곳 찾기」의 항목마다 그림의 자리 하나. 담당자가 정한 자리는 그대로 두고, 나머지는 남은 자리에 차례로 놓는다. 자리 차례는 정답과 상관없다."""
    taken = {x["spot"] for x in r["items"] if x["spot"]}
    free = iter(k for k in CATALOG["scenes"][r["scene"]]["spots"] if k not in taken and k != "colleague")
    return {x["id"]: x["spot"] or next(free, "") for x in _laid(r)}


def play_view(content, facts, sections, cells=None):
    """게임 화면으로 보내는 내용. 정답, 결과, 재촉을 막는 단서, 마무리의 배운 규칙은 풀기 전에 보내지 않는다.
    언제의 일인지(whens)는 현장의 근거 모두에서 앱이 가져와 답을 고르기 전부터 보인다. 초안의 글에 적혀 있는지는 보지 않는다."""
    episode = json.loads(json.dumps(content))
    del episode["lesson"]
    asked = dict(B.asked("game", content, cells, facts, sections))
    for i, r in enumerate(episode["rounds"]):
        if r.get("clues"):                              # 단서 카드도 매뉴얼의 차례로 놓고, 빠진 단계의 수를 알린다
            cited = [steps.cites(x, facts) for x in r["clues"]]
            r["clues"], r["rest"] = [x for x, _ in steps.laid(list(zip(r["clues"], cited)), facts, sections, label="")], steps.rest([c for b in cited for c in b], facts, sections)
        r["whens"] = T.when([*r.get("clues", []), *r.get("choices", []), *(r.get("items") or [])], facts, sections)
        for x in [*r.get("clues", []), *(r["items"] if r.get("play") == "find" and len(r["whens"]) > 1 else [])]:      # 단서 카드는 따로 꺼내 읽으므로 늘 적는다. 찾을 곳은 때가 여럿일 때만. 선택지와 순서에는 답의 귀띔이 되므로 현장 전체에만 적는다
            x["when"] = T.when([x], facts, sections)
        if r.get("play"):
            at = _spots(r) if r["play"] == "find" else {}
            r["items"] = [{"id": str(n), "text": x["text"], **({"when": x["when"]} if "when" in x else {}), **({"name": x["name"], "spot": at[x["id"]]} if r["play"] == "find" else {}), **({"photo": _shown(x["photo"])} if x.get("photo") else {})}
                          for n, x in enumerate(_laid(r))]
            del r["good"]
            continue
        top, each, _, _ = asked[f"rounds/{i}"]
        r["whens"], own = T.whole(top, sections) if top else r["whens"], {c["id"]: w for c, w in zip(r["choices"], each)}
        r["choices"] = [{"id": str(n), "text": c["text"], **({"when": own[c["id"]]} if own[c["id"]] else {})} for n, c in enumerate(_dealt(r["choices"]))]
        r["pushes"] = [{"speaker": p["speaker"], "line": p["line"]} for p in r["pushes"]]
        for x in [*r["clues"], *(r.get("actions") or [])]:
            x.pop("choice", None)                       # 어느 선택지로 이어지는지 보면 남은 하나가 정답이 된다
            if x.get("photo"):
                x["photo"] = _shown(x["photo"])
    return episode


def quiz_view(content, facts, sections, cells=None):
    """때는 문제 위에 한 번이나, 보기마다 다르면 보기 옆에 적는다. 보기의 근거를 적어 두지 않은 옛 퀴즈는 문제의 근거에 걸린 때를 위에 모두 적는다."""
    asked, out = dict(B.asked("quiz", content, cells, facts, sections)), []
    for n, q in enumerate(content["questions"]):
        top, each, lack, _ = asked[f"questions/{n}"]
        out.append({"when": T.when([q], facts, sections) if lack or not any(c.strip() for c in q["choices"]) else T.whole(top, sections), "prompt": q["prompt"], "choices": q["choices"], "times": each if any(each) else [], "photo": _shown(q.get("photo"))})
    return out


def seen_whens(kind, content, facts, sections, cells):
    """직원 화면이 실제로 받는 때 {칸: (위에 한 번 보일 때, 이 글 옆에 붙을 때)}. 직원에게 보내는 바로 그 함수로 만들어, 확인 문구와 직원 화면이 어긋날 수 없다."""
    out = {}
    if kind == "quiz":
        for n, x in enumerate(quiz_view(content, facts, sections, cells)):
            out |= {f"questions/{n}/choices/{i}": (x["when"], (x["times"] or [[]] * len(x["choices"]))[i]) for i in range(len(x["choices"]))}
            out[f"questions/{n}/explanation"] = (list(dict.fromkeys(w for y in T.quotes(content["questions"][n], facts, sections) for w in y["when"])), [])
        top, rows = T.summary_rows(content, cells, facts, sections)
        out["summary"] = (top, [x["when"] for _, x in sorted(((n, x) for n, x in rows if n is not None), key=lambda x: x[0])])
    elif kind == "game":
        for n, (r, x) in enumerate(zip(content["rounds"], play_view(content, facts, sections, cells)["rounds"])):
            if not r.get("play"):
                at = {c["id"]: y for c, y in zip(_dealt(r["choices"]), x["choices"])}
                out |= {f"rounds/{n}/choices/{i}/text": (x["whens"], at[c["id"]].get("when", [])) for i, c in enumerate(r["choices"])}
        rows, more = all_steps(content, cells, facts, sections)
        got = T.steps(rows, more, content, cells, facts, sections)
        out |= {home: (got["when"], x[0]["when"]) for (_, home, _), x in zip([*rows, *more], [*got["steps"], *got["head"], *got["more"]]) if isinstance(home, str)}
    return out


def world(db, user):
    who = {"dept": user["department"], "uid": user["id"]}
    live = db.execute(f"""SELECT c.id, c.content AS e, m.id AS manual_id, m.title AS manual_title, v.version, p.completed_at, p.updated_at, p.cleared_rounds, p.state
        {LIVE.replace("WHERE", "LEFT JOIN progress p ON p.course_id = c.id AND p.user_id = %(uid)s WHERE", 1)}
        AND c.kind = 'game' ORDER BY c.published_at, c.id""", who).fetchall()
    held = db.execute(f"""SELECT c.content->>'title' AS title FROM courses c JOIN manual_versions v ON v.id = c.version_id JOIN manuals m ON m.id = v.manual_id
        WHERE c.state = 'held' AND c.kind = 'game' AND {ALLOWED} ORDER BY c.id""", who).fetchall()
    films = db.execute(f"""SELECT c.id, c.content->>'title' AS title, c.content->'scenes'->0->>'image' AS image, m.title AS manual_title, v.version
        {LIVE.replace("WHERE", "JOIN videos d ON d.course_id = c.id AND d.state = 'published' WHERE", 1)} AND c.kind = 'video' ORDER BY c.id DESC""", who).fetchall()
    return {"closed": held, "films": films, "quizzes": quizzes(db, user), "episodes": [{
        "id": r["id"], "title": r["e"]["title"], "tagline": r["e"]["tagline"], "cover": r["e"]["cover"],
        **_site(r), "sites": _sites(r), "total": len(r["e"]["rounds"]), "cleared": 0 if r["completed_at"] else r["cleared_rounds"] or 0,
        "opening": {"speaker": r["e"]["intro"][0]["speaker"], "line": r["e"]["intro"][0]["line"]},
        "status": _status(r)} for r in live]}


def _status(r):
    """between: 앞 현장은 옳게 마쳤고 다음 현장은 아직 열지 않았다. 결과를 본 뒤 단추를 누르지 않고 나가도 마친 것으로 본다."""
    if r["completed_at"]:
        return "done"
    if not r["updated_at"]:
        return "new"
    at = (r["state"] or {}).get("r")
    return "between" if r["cleared_rounds"] and (at if type(at) is int else 0) < r["cleared_rounds"] else "playing"


def _sites(r):
    """기계실 표지판과 전체 목록에 하나씩 보일 현장들. 앞 현장을 마쳐야 다음 현장이 열린다."""
    done, cleared = bool(r["completed_at"]), r["cleared_rounds"] or 0
    note = lambda i: "완료" if done or i < cleared else "앞 현장 완료 후 열림" if i > cleared else "이어서 하기" if r["updated_at"] else "시작하기"
    return [{"place": x["place"], "scene": x["scene"], "machine": quiz_machine(x["place"], (r["manual_title"], json.dumps(x, ensure_ascii=False))), "open": done or i <= cleared, "note": note(i)} for i, x in enumerate(r["e"]["rounds"])]


def _site(r):
    """회사 화면에 보일 현장. 앞 현장을 마쳤으면 다음 현장이다."""
    x = r["e"]["rounds"][0 if r["completed_at"] else min(r["cleared_rounds"] or 0, len(r["e"]["rounds"]) - 1)]
    return {"scene": x["scene"], "place": x["place"], "labels": x.get("labels", {})}


def next_game(db, user, course_id):
    """이 게임을 끝낸 뒤 이어서 할 게임."""
    return next(({"id": e["id"], "title": e["title"]} for e in world(db, user)["episodes"] if e["status"] != "done" and e["id"] != course_id), None)


def live_course(db, user, course_id, kind):
    return one(db, f"SELECT c.*, v.version, v.manual_id, v.facts, m.title AS manual_title {LIVE} AND c.id = %(id)s AND c.kind = %(kind)s",
               {"dept": user["department"], "id": course_id, "kind": kind}, CLOSED)


# 기계실에서 퀴즈와 현장 자리에 세울 기계. 이름은 static/room/room3d.js 의 topics 와 같다.
QUIZ_MACHINES = (
    ("forklift", "지게차 팔레트 파렛트 운반차"),
    ("truck", "상차 하차 하역 화물 적재 짐칸 트럭 택배"),
    ("conveyor", "컨베이어 콘베이어 벨트 포장 선별 라인작업"),
    ("crane", "크레인 호이스트 인양 줄걸이 와이어 슬링 권상"),
    ("robot", "로봇 자동화 자동설비"),
    ("press", "프레스 절단 절곡 사출 금형 선반 연삭 그라인더 끼임 협착 가공"),
    ("weld", "용접 용단 불티 아크"),
    ("ladder", "사다리 비계 고소 추락 작업발판 지붕"),
    ("gas", "가스 고압용기 충전 질식 밀폐 LPG 산소 질소"),
    ("chemical", "화학 약품 세척제 용제 유해물질 MSDS 산성 도료 페인트 폐기물"),
    ("electric", "배전반 전기 정전 감전 차단기 분전반 전원 누전 충전부 배선"),
    ("fire", "화재 소화 소방 대피 비상구 피난"),
    ("pump", "펌프 배관 밸브 압력 보일러 냉동기 압축기 콤프레서 컴프레서 급수 유압"),
    ("gear", "보호구 안전모 안전화 장갑 보안경 귀마개"))


def quiz_machine(title, text=""):
    """기계실에서 퀴즈와 현장 자리에 세울 기계. 제목에 나온 말로 먼저 정하고, 제목으로 알 수 없으면 문제에 가장 자주 나온 말로 정한다. 그래도 모르면 보호구 보관함."""
    for body in (title, *([text] if isinstance(text, str) else text)):
        low = re.sub(r"\s+", "", body).lower()
        n, name = max(((sum(low.count(w.lower()) for w in words.split()), name) for name, words in QUIZ_MACHINES), key=lambda x: x[0])
        if n:
            return name
    return "gear"


def quizzes(db, user, manual_id=None):
    """직원에게 공개한 퀴즈. manual_id를 주면 그 매뉴얼 것만."""
    rows = db.execute(f"""SELECT c.id, m.title, c.content->>'questions' AS text, jsonb_array_length(c.content->'questions') AS count,
            (SELECT count(DISTINCT d.item) FROM decisions d WHERE d.user_id = %(uid)s AND d.course_id = c.id AND d.kind = 'quiz') >= jsonb_array_length(c.content->'questions') AS done {LIVE} AND c.kind = 'quiz'
        AND (%(mid)s::bigint IS NULL OR m.id = %(mid)s) ORDER BY m.title, c.id""",
                      {"dept": user["department"], "mid": manual_id, "uid": user["id"]}).fetchall()
    names = [r["title"] for r in rows]        # 한 매뉴얼에 퀴즈가 여럿이면 번호를 붙여 가려낸다
    return [{**r, "machine": quiz_machine(r["title"], r.pop("text")), "title": f"{r['title']} ({names[:i + 1].count(r['title'])})" if names.count(r["title"]) > 1 else r["title"]} for i, r in enumerate(rows)]


def my_progress(db, user, course_id):
    row = db.execute("SELECT state, cleared_rounds, completed_at FROM progress WHERE user_id = %s AND course_id = %s",
                     (user["id"], course_id)).fetchone()
    state = dict(row["state"] or {}) if row else {}
    return {"n": (state.pop("save", None) or {}).get("n", 0), "state": state, "cleared": row["cleared_rounds"] if row else 0, "done": bool(row) and row["completed_at"] is not None}


def _newer(old, new):
    """같은 게임을 두 탭에서 열어 두면 늦게 저장한 옛 탭이 앞선 기록을 지운다. 찾은 단서와 막은 재촉은 많은 쪽을 남긴다.
    일부러 처음부터 다시 하면 화면이 again 을 하나 올리므로 그때는 새 값을 쓴다."""
    a, b = old.get("clues"), new.get("clues")
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(isinstance(x, list) for x in (*a, *b)):
        new["clues"] = [y + [c for c in x if c not in y] for x, y in zip(a, b)]
    a, b = old.get("duel"), new.get("duel")
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(isinstance(x, dict) for x in (*a, *b)):
        far = lambda x: tuple(x.get(k) if type(x.get(k)) is int else 0 for k in ("again", "i", "miss"))
        new["duel"] = [x if far(x) > far(y) else y for x, y in zip(a, b)]
    return new


def save_progress(db, user, course_id, state, tab="", seq=0, base=0):
    """진행 저장. (저장했는가, 지금 진행). tab 은 화면을 열 때마다 다른 이름, seq 는 그 화면이 보낸 차례, base 는 그 화면이 마지막으로 안 변경 번호다.
    같은 화면이 보낸 것은 더 나중 것만, 다른 화면이 보낸 것은 지금 번호를 알고 보낸 것만 받는다. 늦게 도착한 옛 저장은 새 배치를 덮지 못한다."""
    live_course(db, user, course_id, "game")
    if not isinstance(state, dict) or len(json.dumps(state)) > 8000 or not isinstance(tab, str) or len(tab) > 40 or type(seq) is not int or type(base) is not int:
        raise Problem(400, "저장할 진행 상태가 올바르지 않습니다.")
    db.execute("INSERT INTO progress(user_id, course_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (user["id"], course_id))
    row = one(db, "SELECT state, completed_at FROM progress WHERE user_id = %s AND course_id = %s FOR UPDATE", (user["id"], course_id))
    old, state = dict(row["state"] or {}), {k: v for k, v in state.items() if k != "save"}
    last = old.pop("save", None) or {"n": 0, "tab": "", "seq": 0}
    fresh = seq > last["seq"] if tab and tab == last["tab"] else base == last["n"]
    if row["completed_at"] is None:                     # 거절해도 찾은 단서와 막은 재촉은 어느 화면에서 했든 남긴다
        state = _newer(old, state) if fresh else old | {k: v for k, v in _newer(old, state).items() if k in ("clues", "duel") and k in old}
    elif not fresh:
        state = old
    mark = {"n": last["n"] + 1, "tab": tab, "seq": seq} if fresh else last
    db.execute("UPDATE progress SET state = %s, updated_at = now() WHERE user_id = %s AND course_id = %s", (Jsonb(state | {"save": mark}), user["id"], course_id))
    return fresh, my_progress(db, user, course_id)


def find_choice(content, round_no, choice, action=None):
    """직원이 고른 선택지. action 은 현장에서 바로 저지른 행동의 차례다. 순서와 찾기에서는 choice 가 놓은 차례나 고른 것의 목록이다."""
    rounds = content["rounds"]
    if type(round_no) is int and 0 <= round_no < len(rounds):
        r = rounds[round_no]
        if r.get("play"):
            laid = _laid(r)
            if not isinstance(choice, list) or not all(isinstance(c, str) and c in map(str, range(len(laid))) for c in choice) or len(set(choice)) != len(choice) \
                    or not choice or r["play"] == "sequence" and len(choice) != len(laid):
                raise Problem(400, "없는 항목이거나 다 고르지 않았습니다. 화면을 새로 고쳐 주세요.")
            mine = [laid[int(c)] for c in choice]
            good = [x["text"] for x in mine] == [x["text"] for x in r["items"]] if r["play"] == "sequence" else {x["id"] for x in mine} == {x["id"] for x in laid if x["wrong"]}
            return {"id": ",".join(x["id"] for x in mine), "correct": good, "items": mine}
        if type(action) is int and 0 <= action < len(r.get("actions") or []):
            return next(c for c in r["choices"] if c["id"] == r["actions"][action]["choice"])
        dealt = _dealt(r["choices"])
        if isinstance(choice, str) and choice in map(str, range(len(dealt))):
            return dealt[int(choice)]
    raise Problem(400, "없는 선택입니다. 화면을 새로 고쳐 주세요.")


def push_back(content, round_no, push_no, clue, tries, key, cleared=None, turn=None):
    """단서로 재촉을 막았는지. 두 번 틀리면 답이 되는 단서를 귀띔한다. 틀린 횟수는 서버가 세고 누구에게도 보이거나 저장하지 않는다.
    turn: 화면이 센 몇 번째 물음인지. 답이 늦어 다시 묻거나 빠르게 두 번 눌러도 같은 물음은 한 번만 센다."""
    rounds = content["rounds"]
    r = rounds[round_no] if type(round_no) is int and 0 <= round_no < len(rounds) else None
    if not r or r.get("play") or type(push_no) is not int or not 0 <= push_no < len(r["pushes"]) or clue not in [c["id"] for c in r["clues"]]:
        raise Problem(400, "없는 단서입니다. 화면을 새로 고쳐 주세요.")
    if cleared is not None and round_no > cleared:
        raise Problem(409, "앞 현장을 먼저 해결해야 합니다.")
    push, key = r["pushes"][push_no], (*key, round_no, push_no)
    if got := next((a for a in push["answers"] if a["clue"] == clue), None):
        tries.pop(key, None)
        return {"ok": True, "reply": got["reply"], "comeback": push["comeback"]}
    if len(tries) > 5000:
        tries.clear()
    asked = tries.setdefault(key, [])
    if type(turn) is not int or turn not in asked:
        asked.append(turn)
    return {"ok": False} | ({"hint": [a["clue"] for a in push["answers"]]} if len(asked) > 1 else {})


def _harm(x, sections):
    """틀렸을 때 벌어지는 일. 적어 둔 것이 없으면 지어내지 않는다."""
    text = (x.get("harm") or "").strip()
    return {"harm": text, "harm_from": "manual" if any(F.within(text, s) for b in sections.values() for s in F.sentences(b)) else "staff"} if text else {}


def _judged(row, r, choice, sections, tell, order=()):
    """「순서 맞추기」와 「잘못된 곳 찾기」의 판정. 놓은 것마다 맞았는지와 매뉴얼 문장을 준다. 아직 고르지 않은 답은 개수만 알린다."""
    laid, mine, good = _laid(r), choice["items"], choice["correct"]
    number = lambda x: str(next(n for n, y in enumerate(laid) if y is x))
    proof = lambda x: {"version": row["version"], **T.quote(x, row["facts"], sections)}
    if r["play"] == "sequence":
        at = next((n for n, (x, y) in enumerate(zip(mine, r["items"])) if x["text"] != y["text"]), len(mine))
        of = lambda x: {"source": proof(x)} if x["sentence"] else {}      # 매뉴얼의 문장이 없는 단계에는 원문을 붙이지 않는다
        by = lambda y: next(x for x in order if x["item"] is y)
        shown = [{"id": number(x["item"]) if x["item"] else "", "ok": True, **of(x), **({"skipped": x["mark"], "text": x["text"]} if x["mark"] else {})} for x in (order if good else map(by, mine[:at]))]
        return {"marks": shown, **({} if good else {"at": at} | (of(by(r["items"][at])) if tell else {}))}
    order = steps.laid([(x, steps.cites(x, row["facts"])) for x in (laid if good else mine)], row["facts"], sections, label=steps.LEFT if good else "")
    marks = [{"id": "", "ok": False, "skipped": m["mark"], "text": m["text"], "source": proof(m)} if m else {"id": number(x), "ok": x["wrong"], "source": proof(x), **(_harm(x, sections) if x["wrong"] else {})} for x, m in order]
    return {"marks": marks, "left": sum(x["wrong"] for x in laid) - sum(x["wrong"] for x in mine)}


TRIES = 3       # 순서 맞추기에서 이만큼 틀리면 다음에 올 일을 매뉴얼로 보여 준다


def slips(round_no, choice, tries, key):
    """이 자리에서 이어서 틀린 횟수가 답을 보여 줄 만큼 되었는지. 귀띔에만 쓰고 저장하거나 보이지 않는다."""
    key = (*key, round_no, "순서")
    if choice["correct"]:
        tries.pop(key, None)
        return True
    if len(tries) > 5000:
        tries.clear()
    tries.setdefault(key, []).append(1)
    return len(tries[key]) >= TRIES


def taught(content, facts):
    """콘텐츠의 다른 자리에서 다룬 매뉴얼 문장. 끝에 보일 줄에 없어도 빠진 단계라고 적지 않는다."""
    if "questions" in content:
        return [c for q in content["questions"] for c in steps.cites(q, facts)]
    return [c for x in [*content["lesson"]["rules"], *(y for r in content["rounds"] for y in [*(r.get("clues") or []), *(z for z in r.get("choices") or [] if z["correct"])])] for c in steps.cites(x, facts)]


def all_steps(content, cells, facts, sections):
    """마무리에 보일 (「기억할 순서」, 차례가 아닌 나머지 줄). [(글, 대본의 자리 또는 매뉴얼의 줄, 표시)]. 늘 매뉴얼에 적힌 차례이고, 빠진 단계는 매뉴얼의 문장으로 제자리에 넣는다."""
    lines, cells, key = content["lesson"]["steps"], cells or {}, F.same_key
    basis = {i: [(b["source_section"], b["sentence"]) for b in (cells.get(f"lesson/steps/{i}") or {}).get("basis") or []] for i in range(len(lines))}

    def own(i, mark=""):
        """대본의 줄. 칸에 맞추느라 끝이 잘린 처음 글은 매뉴얼의 문장으로 보인다."""
        cut = lines[i].endswith(("…", "...")) and len(basis[i]) == 1 and (cells.get(f"lesson/steps/{i}") or {}).get("first") == lines[i]
        x = steps.row(*basis[i][0], facts, mark=mark) if cut else None
        return (x["text"], x, mark) if cut else (lines[i], f"lesson/steps/{i}", mark)
    if not any(r.get("play") == "sequence" for r in content["rounds"]):
        if not any(basis.values()):                     # 근거를 적어 두지 않은 글은 담당자가 쓴 차례 그대로다
            return [own(i) for i in basis], []
        got = steps.laid([(i, b) for i, b in basis.items() if b], facts, sections, taught(content, facts))
        return [own(i) if m is None else (m["text"], m, m["mark"]) for i, m in got], [own(i) for i, b in basis.items() if not b]
    rows = [x for n, r in enumerate(content["rounds"]) if r.get("play") == "sequence" for x in step_rows(content, n, cells, facts, sections)]

    def like(i, x):
        """대본의 줄이 이 단계인가. 글자가 비슷한 다른 일과 짝짓지 않게, 적어 둔 근거 문장이 같거나 글이 그대로 들어 있을 때만이다. 카드에 없는 단계의 자리에는 매뉴얼의 문장만 둔다."""
        s = lines[i]
        if acts.against(s, x["text"]):
            return 0
        cut = key(re.sub(r"(?:…|\.\.\.)$", "", s))
        if key(x["text"]) == key(s) or cut and cut != key(s) and key(x["text"]).startswith(cut):
            return 3
        return x["item"] is not None and (2 if F.within(x["text"], s) else steps.alike(s, x["text"]) and any(key(t) == key(x["sentence"]) for _, t in basis[i]) or F.within(s, x["text"]) and len(F.pairs(s)) >= .6 * len(F.pairs(x["text"])))
    mine = {}
    for score, i, j in sorted(((like(i, x), i, j) for i in range(len(lines)) for j, x in enumerate(rows)), key=lambda x: (-x[0], x[1], x[2])):
        if score and i not in mine.values() and j not in mine:
            mine[j] = i
    left = steps.laid([(i, b) for i, b in basis.items() if i not in mine.values()], facts, sections, label="")
    return ([own(mine[j], x["mark"]) if x["item"] and j in mine and not lines[mine[j]].endswith(("…", "...")) else (x["text"], x, x["mark"]) for j, x in enumerate(rows)], [own(i) for i, _ in left])


def step_rows(content, n, cells, facts, sections):
    """순서 맞추기 현장 하나의 단계를 매뉴얼의 차례로. 처음 초안에 있던 카드와도 견준다."""
    return steps.every(content["rounds"][n], (((cells or {}).get(f"rounds/{n}/items") or {}).get("at") or {}).get("[]"), facts, sections)


def listed(content, path, cells, facts, sections):
    """목록 하나를 직원이 보는 차례로 [{"when", "section", "text": 매뉴얼의 문장, "n", "mark"}]와 매뉴얼에 없는 줄 [글]. 확인할 칸의 「매뉴얼 원문」이다. 적힌 글이 아니라 저장된 근거 문장에서만 만든다."""
    at, first = path.split("/"), [t for t in (((cells or {}).get(path) or {}).get("at") or {}).get("[]") or [] if t.strip() and BLANK not in t]
    r = content["rounds"][int(at[1])] if at[0] == "rounds" and len(at) > 1 else {}
    if r.get("play") == "sequence" and path.endswith("/items"):
        rows = step_rows(content, int(at[1]), cells, facts, sections)
        got, own = [(x["source_section"], x["sentence"], "카드에 없는 단계" if x["item"] is None else "") for x in rows if x["sentence"]], [x["text"] for x in rows if x["mark"] == steps.OWN]
    else:
        value = functools.reduce(lambda v, k: v[int(k)] if isinstance(v, list) else v[k], at, content)
        basis = [[(b["source_section"], b["sentence"]) for b in ((cells or {}).get(f"{path}/{n}") or {}).get("basis") or []] or (steps.cites(x, facts) if isinstance(x, dict) else []) for n, x in enumerate(value)]
        basis = [[(k, saved) for k, s in group if (saved := steps.original(k, s, sections))] for group in basis]
        if not any(basis):
            return [], []
        have = {F.same_key(s) for b in basis for _, s in b}
        gone = [(f["source_section"], f["sentence"]) for f in {(f["source_section"], f["sentence"]): f for f in facts if F.same_key(f["sentence"]) not in have and any(F.within(f["sentence"], t) for t in first)}.values()]
        got = [(*c, "") if m is None else (m["source_section"], m["sentence"], "" if m["mark"] == "" else "글에 없는 단계") for c, m in steps.laid([(c, [c]) for c in dict.fromkeys(c for b in basis for c in b)], facts, sections)]
        got, own = [*got, *((*c, "뺀 줄의 문장") for c in gone if c not in [x[:2] for x in got])], []
    got = [(k, saved, mark) for k, s, mark in got if (saved := steps.original(k, s, sections))]
    got.sort(key=lambda x: steps.seat(*x[:2], sections) or (len(sections), 0))
    return [{"when": W.time(k, s, sections), "section": k, "text": heads.unmarked(s), "n": n, "mark": mark} for n, (k, s, mark) in enumerate(got, 1)], own


def orders(kind, content, cells, facts, sections):
    """직원에게 두 줄 이상 보이는 목록 가운데 매뉴얼의 단계가 빠졌거나 매뉴얼에 없는 단계가 든 것 [{"name", "rows": [{"text", "mark"}]}]. 담당자와 검수자에게 직원이 보는 그대로 보인다."""
    out = []
    if kind == "quiz":
        out = [("끝 화면의 요약", [(x["text"], x.get("skipped", "")) for x in T.summary(content, cells, facts, sections)["lines"]])]
    elif kind == "video":
        out = [("영상의 장면", [y for x in film(content, facts, sections) for y in ([(content["scenes"][x["scene"]]["narration"], "")] if x["scene"] is not None else [(t, steps.LEFT) for t in x["missed"]])])]
    else:
        out = [("끝 화면의 기억할 순서", [(t, mark) for t, _, mark in all_steps(content, cells, facts, sections)[0]])]
    return [{"name": name, "rows": [{"text": t, "mark": mark} for t, mark in rows]} for name, rows in out if any(mark for _, mark in rows)]


def reveal(db, row, choice, round_no, tell=True):
    """고른 뒤에 보여 줄 것. 마지막 현장을 맞히면 마무리도 함께 보낸다."""
    rounds = row["content"]["rounds"]
    r, sections = rounds[round_no], get_sections(db, row["version_id"])
    lesson = row["content"]["lesson"]
    cells = B.known(row)
    last = {"lesson": lesson | T.steps(*all_steps(row["content"], cells, row["facts"], sections), row["content"], cells, row["facts"], sections) | {"rules": [x | {"when": T.when([x], row["facts"], sections)} for x, _ in steps.laid([(x, steps.cites(x, row["facts"])) for x in lesson["rules"]], row["facts"], sections, label="")]}} if choice["correct"] and round_no == len(rounds) - 1 else {}
    if r.get("play"):
        return last | {"correct": choice["correct"], **({"result": r["good"] | {"text": steps.honest(r["good"]["text"], r, step_rows(row["content"], round_no, cells, row["facts"], sections))} if r["play"] == "sequence" else r["good"]} if choice["correct"] else {}), **_judged(row, r, choice, sections, tell, step_rows(row["content"], round_no, cells, row["facts"], sections) if r["play"] == "sequence" else ())}
    source = T.quote(choice, row["facts"], sections)
    clues = steps.laid([(x["id"], steps.cites(x, row["facts"])) for x in r["clues"]], row["facts"], sections) if choice["correct"] else []
    clue_order = ([{"text": m["text"], "when": T.when([m], row["facts"], sections), "skipped": m["mark"]} if m else {"id": cid} for cid, m in clues]
                  if any(m for _, m in clues) else [])
    return last | {"choice": str(_dealt(r["choices"]).index(choice)), "correct": choice["correct"], "result": choice["result"] | {"text": T.once(choice["result"]["text"], source["text"])}, "photo": _shown(choice.get("photo")),
            **({"clue_order": clue_order} if clue_order else {}), **({} if choice["correct"] else _harm(choice, sections)), "source": {"version": row["version"], **source}}


def decide(db, user, course_id, round_no, choice_id, action=None, tries=None):
    row = live_course(db, user, course_id, "game")
    choice = find_choice(row["content"], round_no, choice_id, action)
    total = len(row["content"]["rounds"])
    db.execute("INSERT INTO progress(user_id, course_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (user["id"], course_id))
    cleared = one(db, "SELECT cleared_rounds FROM progress WHERE user_id = %s AND course_id = %s FOR UPDATE",
                  (user["id"], course_id))["cleared_rounds"]
    if round_no > cleared:
        raise Problem(409, "앞 현장을 먼저 해결해야 합니다.")
    db.execute("INSERT INTO decisions(user_id, course_id, kind, item, choice, correct) VALUES (%s,%s,'round',%s,%s,%s)",
               (user["id"], course_id, round_no, choice["id"], choice["correct"]))
    if choice["correct"] and round_no == cleared:       # 옳은 선택을 해야만 다음 현장이 열리고, 마지막까지 풀어야 완료다
        cleared += 1
        db.execute("""UPDATE progress SET cleared_rounds = %s, updated_at = now(),
            completed_at = CASE WHEN %s THEN coalesce(completed_at, now()) ELSE completed_at END
            WHERE user_id = %s AND course_id = %s""", (cleared, cleared >= total, user["id"], course_id))
    return reveal(db, row, choice, round_no, slips(round_no, choice, tries, (user["id"], course_id))) | {"cleared": cleared, "done": cleared >= total}


def quiz_answer(db, user, row, index, choice, record=True):
    questions = row["content"]["questions"]
    if type(index) is not int or type(choice) is not int or not 0 <= index < len(questions) \
            or not 0 <= choice < len(questions[index]["choices"]):
        raise Problem(400, "없는 문제나 보기입니다. 화면을 새로 고쳐 주세요.")
    q = questions[index]
    good = choice == q["correct_index"]
    if record:
        db.execute("INSERT INTO decisions(user_id, course_id, kind, item, choice, correct) VALUES (%s,%s,'quiz',%s,%s,%s)",
                   (user["id"], row["id"], index, str(choice), good))
    # 요약에는 정답 문장이 들어 있다. 모든 문제에 한 번씩 답한 뒤에만 보낸다
    seen = {r["item"] for r in db.execute("SELECT DISTINCT item FROM decisions WHERE user_id = %s AND course_id = %s AND kind = 'quiz'", (user["id"], row["id"]))} if record else {index}
    ended = set(range(len(questions))) <= seen if record else index == len(questions) - 1
    sections = get_sections(db, row["version_id"])
    cells = B.known(row)
    first = [b["id"] for b in cells.get(f"questions/{index}/choices/{q['correct_index']}", {}).get("basis") or []]      # 옳은 답의 근거를 먼저 보인다
    sources = [{"version": row["version"], **x} for x in T.quotes(q, row["facts"], sections, first)]
    return {"correct": good, "correct_index": q["correct_index"], "explanation": T.plain(q["explanation"], [w for x in sources for w in x["when"]], "\n".join(x["text"] for x in sources)), "source": sources[0], "sources": sources,
            **({"summary": T.summary(row["content"], cells, row["facts"], sections)} if ended else {})}


_CURRENT = f"""FROM manuals m JOIN manual_versions v ON v.manual_id = m.id AND v.version = m.current_version WHERE {ALLOWED}"""


def manuals(db, user):
    return db.execute(f"""SELECT m.id, m.title, v.version, m.departments, m.latest_version > m.current_version AS revising,
        v.published_at::date::text AS published {_CURRENT} ORDER BY m.title""", {"dept": user["department"]}).fetchall()


def waited(seconds):
    m = max(0, seconds) // 60
    return f"{m // 1440}일 {m % 1440 // 60}시간째" if m >= 1440 else f"{m // 60}시간 {m % 60}분째" if m >= 60 else f"{m}분째"


def readable_sections(db, manual_id, version_id):
    """직원이 볼 수 있는 절. {절: (공개된 글, 새 판에서 달라지는가)}. 승인하지 않은 새 글은 내보내지 않는다."""
    now = get_sections(db, version_id)
    latest = get_sections(db, one(db, """SELECT v.id FROM manuals m JOIN manual_versions v ON v.manual_id = m.id AND v.version = m.latest_version
        WHERE m.id = %s""", (manual_id,))["id"])
    return {k: (b, latest.get(k) != b) for k, b in now.items()}


def manual(db, user, manual_id):
    row = one(db, f"SELECT m.id, m.title, v.version, v.id AS vid, m.departments, v.published_at::date::text AS published {_CURRENT} AND m.id = %(id)s",
              {"dept": user["department"], "id": manual_id}, CLOSED)
    vid = row.pop("vid")
    pages = get_pages(db, vid)
    return row | {"quizzes": quizzes(db, user, manual_id), "book": T.book(get_sections(db, vid)), "sections": [{"key": k, "body": b, "pending": later, "page": pages[k][0][1] if pages.get(k) else None}
                                                                       for k, (b, later) in readable_sections(db, manual_id, vid).items()]}


def in_view(db, user):
    """지금 이 직원이 볼 수 있는 매뉴얼의 판. 새 판이 올라와 확인을 기다리는 것도 화면에 알리므로 함께 본다."""
    return [tuple(r.values()) for r in db.execute(f"SELECT m.id, v.version, m.latest_version, m.title {_CURRENT} ORDER BY m.id", {"dept": user["department"]})]


def passages(db, user):
    """검색 대상. 부서 제한과 현행 판을 여기서 먼저 거른다."""
    out = []
    for m in db.execute(f"SELECT m.id, m.title, v.version, v.id AS vid, v.facts, v.emergency {_CURRENT} ORDER BY m.id", {"dept": user["department"]}).fetchall():
        pages, whole = get_pages(db, m["vid"]), get_sections(db, m["vid"])
        low = F.under(whole)
        banned = {}
        for f in m["facts"]:                            # 되느냐고 묻는 말에 ‘하면 안 된다’고 알릴 수 있는 문장. 담당자가 금지로 확정한 것뿐이다
            if f["kind"] == "forbid" and F.units(f["sentence"]):
                banned.setdefault(f["source_section"], []).append(F.units(f["sentence"])[-1])
        out += [{"manual_id": m["id"], "title": m["title"], "version": m["version"], "section": k, "heads": F.frame(whole, k, whole.levels) if k in whole else [], "body": b, "pages": pages.get(k), "under": low.get(k, {}), "forbid": banned.get(k, []), "emergency": m["emergency"], "pending": later, "whole": whole}
                for k, (b, later) in readable_sections(db, m["id"], m["vid"]).items() if b]
    return out


def originals(passages, hits, whole=12, near=3):
    """찾은 문장이 든 절의 원문. 짧은 절은 통째로, 긴 절은 찾은 문장의 앞뒤만 담고 뺀 문장 수를 적는다."""
    out, marks = [], {}
    for h in hits:
        marks.setdefault(h["index"], set()).add(h["sentence"])
    for i, found in marks.items():
        rows = F.rows(passages[i]["body"])
        at = [n for n, s in enumerate(rows) if any(f in s for f in found)]
        keep = [n for n in range(len(rows)) if len(rows) <= whole or any(abs(n - a) <= near for a in at)] or list(range(min(len(rows), whole)))
        out.append({"index": i, "before": keep[0] if keep else 0, "after": len(rows) - 1 - keep[-1] if keep else 0,
                    "lines": [{"sentence": rows[n], "mark": n in at, "skipped": n - keep[j - 1] - 1 if j else 0} for j, n in enumerate(keep)]})
    return out


def widen(passages, blocks):
    """긴 절을 줄였을 때, 찾은 줄과 같은 본문 속 제목 아래의 글은 제목까지 모두 보인다. 때가 적힌 줄이 줄인 문장에 숨지 않게 한다."""
    out = []
    for x in blocks:
        p, at, keep, marks = passages[x["index"]], x["before"], [], set()
        rows = F.rows(p["body"])
        for line in x["lines"]:
            at += line["skipped"]
            keep.append(at)
            marks |= {at} if line["mark"] else set()
            at += 1
        heads = W.within(p["section"], p["whole"]) if p.get("whole") is not None else {}
        times = [heads[s] if s in heads else K.when(p, s) for s in rows]
        blocks_ = [times[n] for n in marks if n < len(rows) and times[n] and rows[n] not in heads]
        more = [n for n, s in enumerate(rows) if s not in heads and times[n] in blocks_ or s in heads and any(W.heads.name_of(s) == b[len(times[n])] and times[n] == b[:len(times[n])] for b in blocks_ if len(b) > len(times[n]))]
        keep = sorted({n for n in keep if n < len(rows)} | set(more[:30]))
        out.append(x if not more or not keep else {"index": x["index"], "before": keep[0], "after": len(rows) - 1 - keep[-1], "lines": [{"sentence": rows[n], "mark": n in marks, "skipped": n - keep[j - 1] - 1 if j else 0} for j, n in enumerate(keep)]})
    return out


def whole(passages, blocks, most=60):
    """하면 안 되는 일이라고 알릴 때는 절을 줄이지 않는다. 해도 되는 때가 문장 속에 적혀 있을 수 있다."""
    out = []
    for x in blocks:
        rows, marks, at = F.rows(passages[x["index"]]["body"]), set(), x["before"]
        for line in x["lines"]:
            at += line["skipped"]
            marks |= {at} if line["mark"] else set()
            at += 1
        out.append(x if len(rows) > most else {"index": x["index"], "before": 0, "after": 0, "lines": [{"sentence": s, "mark": n in marks, "skipped": 0} for n, s in enumerate(rows)]})
    return out


def shown(passages, sections):
    """화면에 보일 원문. 하지 말라는 목록에서 줄만 남으면 해야 할 일로 읽히므로 이끄는 말을 함께 준다."""
    out = []

    def told(p, x, n):
        """앞줄을 줄여 본문 속 제목이 화면에서 빠졌으면 그 제목. 언제의 일인지 모른 채 읽지 않게 한다."""
        line = x["lines"][n]
        if n and not line["skipped"] or not n and not x["before"]:
            return ""
        missing = [w for w in K.when(p, line["sentence"]) if w not in line["sentence"]]
        return " > ".join(missing)
    for x in sections:
        p, seen = passages[x["index"]], [s["sentence"] for s in x["lines"]]
        leads = {s: lead for s, lead in p["under"].items() if not lead.startswith("[") and lead not in "\n".join(seen)}
        head = f"{p['title']}: {_fit(next(iter(F.rows(p['body'])), ''), 40)}" if p["section"] == PREAMBLE else " > ".join([*p.get("heads", ()), p["section"]])      # ‘들어가며’나 ‘바로 할 일’만으로는 무엇이, 언제의 일인지 알 수 없다
        out.append({k: p[k] for k in ("manual_id", "title", "version", "section", "pending")} | {"head": head, "book": T.book(p.get("whole")), "before": x["before"], "after": x["after"],
                    "page": F.page_of(p["pages"], p["body"], next((s["sentence"] for s in x["lines"] if s["mark"]), seen[0] if seen else "")),
                    "lines": [{"text": s["sentence"], "mark": s["mark"], "skipped": s["skipped"], "when": told(p, x, n), "lead": next((v for k, v in leads.items() if k in s["sentence"]), "")} for n, s in enumerate(x["lines"])]})
    return out


def related(passages, question, blocks, hurt=False):
    """찾은 절과 같은 물건을 다루는 같은 매뉴얼의 다른 줄. first: 찾은 글보다 먼저 보일 하지 말라는 글, also: 그 밖의 원문, more: 제목만 알릴 절.
    급한 일이면 원문을 펼치지 않고 있다는 것만 알린다. 찾은 절이 없으면 물은 일까지 같은 절만 펼친다."""
    found = K.find(passages, question, blocks)
    full = [] if hurt else [x for x in found if blocks or x["act"]][:K.FULL]
    card = lambda x: shown(passages, widen(passages, originals(passages, [{"index": x["index"], "sentence": s} for s in x["lines"]], near=0)))[0]
    sides = [{k: passages[x["index"]][k] for k in ("manual_id", "title", "version", "section", "pending")} | {"text": x["sentence"], "when": x["when"], "book": T.book(passages[x["index"]].get("whole")), "ban": x["ban"]} for x in K.varies(passages, question, blocks)]
    name = lambda x: {k: passages[x["index"]][k] for k in ("manual_id", "title", "section")} | {"head": " > ".join([*passages[x["index"]].get("heads", ()), passages[x["index"]]["section"]]), "book": T.book(passages[x["index"]].get("whole")), "count": len(x["lines"]), "ban": x["ban"]}
    return {"varies": sides, "words": list(dict.fromkeys(w for x in found for w in x["words"]))[:4], "first": [card(x) for x in full if x["close"]], "also": [card(x) for x in full if not x["close"]], "more": [name(x) for x in found[len(full):]]}


def split(passages, lines):
    """양이나 시간에 따라 할 일이 갈릴 때 나란히 보일 원문. 질문에 맞지 않는 쪽은 mark가 거짓이다."""
    return [{k: passages[x["index"]][k] for k in ("manual_id", "title", "version", "section", "pending")} | {"text": x["sentence"], "mark": x["mark"], "book": T.book((p := passages[x["index"]]).get("whole")), "when": W.time(p["section"], x["sentence"], p["whole"]) if p.get("whole") is not None and p["section"] in p["whole"] else p["section"]} for x in lines]


def _changed(old, new):
    """바뀐 절만. 새 문장에서 달라진 낱말을 표시하고, 바뀌기 전 문장을 함께 준다."""
    out = []
    for key, body in new.items():
        if old.get(key) == body:
            continue
        before, after = re.findall(r"\s+|\S+", old.get(key, "")), re.findall(r"\s+|\S+", body)
        spans = [{"text": "".join(after[j1:j2]), "new": tag != "equal"}
                 for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, before, after, False).get_opcodes() if j2 > j1]
        now, was = set(F.units(body)), F.units(old.get(key, ""))
        out.append({"key": key, "added": key not in old, "parts": spans, "before": [s for s in was if s not in now]})
    return {"changes": out, "removed": [k for k in old if k not in new]}


def letters(db, user):
    """개정 우편함: 승인된 현행 개정본(v2 이상)마다 편지 한 통."""
    rows = db.execute(f"""SELECT v.id, m.id AS manual_id, m.title, v.version, v.change_note, v.published_at::date::text AS published,
            r.at IS NOT NULL AS read, o.id AS old_id, cardinality(o.departments) = 0 OR %(dept)s = ANY(o.departments) AS knew
        {_CURRENT.replace("WHERE", """LEFT JOIN letter_reads r ON r.version_id = v.id AND r.user_id = %(uid)s
          JOIN LATERAL (SELECT * FROM manual_versions x WHERE x.manual_id = m.id AND x.version < v.version AND x.published_at IS NOT NULL ORDER BY x.version DESC LIMIT 1) o ON true WHERE""", 1)}
          AND v.version > 1 AND m.latest_version = m.current_version ORDER BY v.published_at DESC""",
                      {"dept": user["department"], "uid": user["id"]}).fetchall()
    out = []
    for r in rows:
        old = r.pop("old_id")
        # 옛 판이 다른 부서 전용이었으면 옛 문장, 없어진 절, 어디가 달라졌는지, 무엇을 고쳤다는 말을 모두 보내지 않는다
        out.append(r | {"book": T.book(get_sections(db, r["id"]))} | (_changed(get_sections(db, old), get_sections(db, r["id"])) if r["knew"] else {"changes": [], "removed": [], "change_note": ""}))
    return out


def news(db, user):
    """아직 확인하지 않은 매뉴얼 개정. 화면이 1분마다 물으므로 절을 견주지 않고 이름만 준다. 고르는 조건은 letters 와 같다."""
    return db.execute(f"""SELECT v.id, m.title, v.version
        {_CURRENT.replace("WHERE", "LEFT JOIN letter_reads r ON r.version_id = v.id AND r.user_id = %(uid)s WHERE", 1)}
          AND v.version > 1 AND m.latest_version = m.current_version AND r.at IS NULL
          AND EXISTS (SELECT 1 FROM manual_versions x WHERE x.manual_id = m.id AND x.version < v.version AND x.published_at IS NOT NULL)
        ORDER BY v.published_at DESC""", {"dept": user["department"], "uid": user["id"]}).fetchall()


def letter_status(db):
    """운영자가 보는 개정 확인 현황: 공개된 개정본마다 볼 수 있는 재직 직원과 확인한 때."""
    rows = db.execute("""SELECT v.id, m.title, v.version, v.change_note, v.published_at, m.departments, m.latest_version > m.current_version AS revising
        FROM manuals m JOIN manual_versions v ON v.manual_id = m.id AND v.version = m.current_version
        WHERE v.version > 1 AND EXISTS (SELECT 1 FROM manual_versions x WHERE x.manual_id = m.id AND x.version < v.version AND x.published_at IS NOT NULL)
        ORDER BY v.published_at DESC""").fetchall()
    for r in rows:
        people = db.execute("""SELECT u.name, u.department, u.login, l.at FROM users u LEFT JOIN letter_reads l ON l.user_id = u.id AND l.version_id = %s
            WHERE u.retired_at IS NULL AND u.role = 'employee' AND (cardinality(%s::text[]) = 0 OR u.department = ANY(%s::text[]))
            ORDER BY l.at IS NOT NULL, u.department, u.name""", (r["id"], r["departments"], r["departments"])).fetchall()
        r["people"], r["done"] = people, sum(p["at"] is not None for p in people)
    return rows


def read_letter(db, user, version_id):
    if version_id not in [x["id"] for x in letters(db, user)]:
        raise Problem(404, CLOSED)
    db.execute("INSERT INTO letter_reads(user_id, version_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (user["id"], version_id))
