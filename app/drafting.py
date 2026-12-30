"""로컬 AI에게 정리와 초안을 맡긴다. 실패하면 이유를 남기고 매뉴얼 원문만 채운 양식을 연다. 가짜 초안으로 대신하지 않는다."""
import inspect
import re
import secrets
import threading
import time

from psycopg.types.json import Jsonb

from . import content as C
from . import cells as B
from . import facts as F
from . import steps
from . import truth
from . import wrongs
from . import photos
from .db import LOST, Problem, trace


# 찾기의 한도. 엔진은 한 번에 하나씩 답하므로 둘을 보내 두면 앞의 것이 끝나자마자 다음 것이 이어진다.
WORKERS, MOST_WAITING, PATIENCE = 2, 30, 90     # 엔진에 보내 두는 찾기 수, 기다릴 수 있는 사람 수, 시작하지 못하면 그만두는 시간(초)
# 응급 찾기의 앞자리. 응급 절의 원문은 줄과 상관없이 바로 보이므로, 여기서 밀려도 AI의 덧붙이는 답만 늦는다.
MOST_HURT, IN_A_ROW, OFTEN = 10, 2, 3           # 따로 둔 응급 자리 수, 이어서 먼저 할 수 있는 응급 찾기 수, 한 사람이 10분에 앞자리를 받는 횟수


def _why(e, log, what):
    if type(e).__name__ == "GenerationUnavailable" or isinstance(e, Problem):
        return str(getattr(e, "message", e))[:300]
    if isinstance(e, ImportError):
        return "로컬 AI가 설치되어 있지 않습니다."
    trace(log, f"{what} 실패", e)
    return f"예상하지 못한 문제입니다 ({type(e).__name__})."


class Drafting:
    def __init__(self, database, log, engine=None, pin=None):
        self.pin = pin
        self.database, self.log, self._engine, self.answers, self.lock = database, log, engine, {}, threading.Lock()
        self.one = threading.Lock()                        # 초안은 하나씩 쓴다. 모델은 어차피 하나이고, 여러 초안의 준비 계산이 겹치면 다른 화면이 몇 초씩 늦게 열린다
        self.waiting, self.workers = {}, 0              # {직원: 아직 시작하지 않은 찾기}. 온 차례대로 있다
        self.hurry, self.jumped, self.row = set(), {}, 0        # 앞자리를 받은 직원, {직원: 앞자리를 받은 때}, 이어서 한 응급 찾기 수

    @property
    def engine(self):
        if self._engine is None:
            if self.pin:
                self.pin.ready()
            import local_ai
            self._engine = local_ai
        return self._engine

    def _spawn(self, work, *args):
        threading.Thread(target=work, args=args, daemon=True).start()

    def _teller(self, query, *key):
        """진행 글을 적는다. DB가 잠깐 꺼져도 AI가 하던 일은 멈추지 않는다."""
        def say(text):
            try:
                with self.database.tx() as db:
                    db.execute(query, (str(text)[:200], *key))
            except LOST:
                pass
        return say

    # ---- 정리 --------------------------------------------------------------

    def organize(self, version_id, use_model=True):
        with self.database.tx() as db:
            info = C.version_info(db, version_id)
            # AI를 기다리다 그만두고 바로 나누는 것은 정리하는 중에도 할 수 있다. 늦게 온 AI 결과는 facts_no 가 달라 버려진다.
            info = C.lock_facts(db, version_id, None if info["facts_state"] == "running" and not use_model else info["facts_no"])
            db.execute("UPDATE manual_versions SET facts_state = 'running', facts_no = facts_no + 1, facts_progress = '', facts_problem = '' WHERE id = %s", (version_id,))
            sections, pages = C.get_sections(db, version_id), C.get_pages(db, version_id)
            prev, known = C.previous(db, info, filled=True), C.past(db, info["manual_id"], info["version"])
            before = C.get_sections(db, prev["id"]) if prev else {}
        job = (info | {"facts_no": info["facts_no"] + 1}, sections, pages, prev["facts"] if prev else [], before, use_model, known)
        self._spawn(self._organize, *job) if use_model else self._organize(*job)

    def _organize(self, info, sections, pages, old, before, use_model, known):
        vid, problem, items = info["id"], "", None

        say = self._teller("UPDATE manual_versions SET facts_progress = %s WHERE id = %s AND facts_state = 'running' AND facts_no = %s", vid, info["facts_no"])
        try:
            kept, changed = F.carry_over(old, before, sections) if old else ([], sections)
            own = F.edited(info["facts"], sections)             # 이 판에서 사람이 고친 문장은 다시 정리해도 그대로 둔다
            mine = {(f["source_section"], f["sentence"]) for f in own}
            kept = [f for f in kept if (f["source_section"], f["sentence"]) not in mine] + own
            if own:
                changed = sections
            was = {k: set(F.sentences(b)) for k, b in before.items()}          # 앞 판에서 사람이 뺀 문장은 다시 넣지 않는다. 화면에는 「정리에서 빠짐」으로 보인다
            have = {(f["source_section"], s) for f in kept for s in F.units(f["sentence"])}
            todo = {k: "\n".join(s for s in F.sentences(b) if (k, s) not in have and F.units(s) and not F.titled(k, s) and not (old and s in was.get(k, ()))) for k, b in changed.items()}
            todo = {k: b for k, b in todo.items() if b}         # 새 판에서는 바뀐 문장만 다시 정리한다
            if not todo:
                fresh = []
            elif use_model:
                fresh = self.engine.organize(info["title"], C.Sections(todo, sections.title, sections.levels, sections.whens), source={"version": info["version"], "departments": info["departments"]}, progress=say)["items"]
            else:
                fresh = F.split(todo)
            place = {k: n for n, k in enumerate(sections)}
            items = F.leads([f for f in [*kept, *fresh] if f["source_section"] in place and F.units(f["sentence"])], sections)
            items.sort(key=lambda f: (place[f["source_section"]], sections[f["source_section"]].find(F.units(f["sentence"])[-1])))
            hand = {(f["source_section"], f["sentence"], f["text"]) for f in items if f.get("own")}
            items = [f | {"own": True} if (f["source_section"], f["sentence"], f["text"]) in hand else f for f in F.tidy(items, sections, pages, [*known, *info["facts"]])]
        except Exception as e:
            problem = "로컬 AI가 정리하지 못했습니다. 이유: " + _why(e, self.log, "정리")
        def keep(db):
            if items is None:
                db.execute("UPDATE manual_versions SET facts_state = CASE WHEN facts = '[]' THEN 'none' ELSE 'draft' END, facts_problem = %s WHERE id = %s AND facts_state = 'running' AND facts_no = %s",
                           (problem, vid, info["facts_no"]))
            else:
                db.execute("UPDATE manual_versions SET facts = %s, facts_state = 'draft', facts_progress = '' WHERE id = %s AND facts_state = 'running' AND facts_no = %s", (Jsonb(items), vid, info["facts_no"]))
        self.database.patiently(keep)

    # ---- 만들기 -------------------------------------------------------------

    def _call(self, kind, info, facts, say=None, use_model=True, play="talk"):
        """(콘텐츠, 근거 없는 칸, 사진 칸, {left_out: 넣지 못한 규칙의 항목 번호, why: 틀린 까닭, quoted: 모델이 쓴 글이 없음})"""
        album, body = self.database.patiently(lambda db: (photos.usable(db, info["manual_id"]), C.get_sections(db, info["id"])))
        low = F.under(body)
        able = lambda items: [{k: v for k, v in f.items() if k != "own"} for f in items if not F.barred(f, low)]
        facts, around = able(facts), able(info["facts"])      # around: 규칙 하나만 넘길 때 엔진이 그 규칙의 예외를 찾는 자리. 하지 말라는 목록의 문장은 떼어 읽으면 할 일이 된다. 담당자가 직접 쓰게 둔다
        if not facts:
            raise Problem(400, "초안에 쓸 수 있는 정리 항목이 없습니다. 남은 것은 ‘하지 않을 일’ 목록이라 직접 써야 합니다.")
        source = {"version": info["version"], "departments": info["departments"]}
        make = getattr(self.engine, f"make_{kind}")
        takes = inspect.signature(make).parameters
        if play != "talk" and "play" not in takes:
            raise Problem(409, f"지금 설치된 로컬 AI는 「{C.PLAYS[play]}」 초안을 쓰지 못합니다. 매뉴얼 문장만 넣은 양식에 직접 써 주세요.")
        made = make(info["title"], facts, source=source, photos=album, progress=say, use_model=use_model, **({"play": play} if play != "talk" else {}), **({"sections": body} if "sections" in takes else {}),
                    **({"around": around} if "around" in takes else {}), **({"always": body.always} if "always" in takes else {}))
        if kind == "quiz":
            content = {k: made[k] for k in ("summary", "questions")}
        else:
            content = made["episode" if kind == "game" else "video"]
        content = steps.arrange(kind, content, made, facts, body)      # 모델이 늘어놓은 차례가 아니라 매뉴얼에 적힌 차례로 연다
        for r in content.get("rounds") or []:           # 엔진은 그림을 보지 않고 자리를 차례로 붙인다. 엉뚱한 물건을 가리키지 않게 담당자가 정하기 전에는 비워 둔다
            for x in [*r.get("clues", []), *(r.get("actions") or []), *(r.get("items") or [])]:
                if "spot" in x:
                    x["spot"] = ""
            for x in [*r.get("choices", []), *(r.get("items") or [])]:
                if x.get("harm") == "" or x.get("correct") or x.get("wrong") is False:
                    x.pop("harm", None)
        content, filled = C.cast(content, info["title"], facts) if kind == "game" else (content, [])
        slots = C.clean_slots(made.get("photo_slots"))
        if kind == "video":
            content, slots = C.shots(content, info["title"], facts, slots)
        left, told, more = made.get("left_out"), made.get("why") or {}, {}
        if isinstance(left, list):
            more["left_out"] = [str(x["id"]) for x in left]
        if told:                                        # 코드로 증명된 오답과 그 까닭. 글의 지문으로 적어 두어, 글이나 근거가 바뀌면 저절로 쓰이지 않는다
            more["why"] = {x["key"]: str(told[x["path"]])[:300] for x in wrongs.listing(kind, content, facts, body) if x["path"] in told}
        more["born"] = truth.born(kind, content, facts)      # 어느 보기를 옳은 답으로, 어느 것을 일부러 틀리게 만들었는지. 나중에 정답을 잘못 바꾸면 막는다
        more["cells"] = B.clock(B.start(kind, content, made.get("basis")), info["facts"], body)      # 칸마다 처음 글과 그 근거 문장. 때는 이것으로만 붙이고, 처음 글과 달라진 칸은 모두 확인하게 한다
        if made.get("by_model") == []:
            more["quoted"] = True                       # 모델이 쓴 글이 없다. 이력에 AI가 쓴 것으로 적지 않는다
        return content, [*(made.get("unsourced") or []), *filled], slots, more

    def _by_hand(self, kind, info, play="talk"):
        """모델 없이: 매뉴얼에서 그대로 옮길 수 있는 칸만 채운다."""
        try:
            return self._call(kind, info, info["facts"], use_model=False, play=play)
        except Exception as e:
            if not isinstance(e, (ImportError, Problem)):
                self.log.warning("빈 양식으로 대신함: %s", type(e).__name__)
            content = C.blank_content(kind, info["facts"], play)
            content, filled = C.cast(content, info["title"], info["facts"]) if kind == "game" else (content, [])
            return content, filled, [], {"cells": B.start(kind, content)}

    def make(self, user_id, version_id, kind, use_model=True, play="talk"):
        if kind not in C.KINDS or play not in C.PLAYS or kind != "game" and play != "talk":
            raise Problem(400, "만들 것을 골라 주세요.")
        with self.database.tx() as db:
            info = C.version_info(db, version_id)
        if info["facts_state"] != "confirmed":
            raise Problem(409, "정리 자료를 먼저 확정해 주세요.")
        content, unsourced, slots, extra = self._by_hand(kind, info, play)
        with self.database.tx() as db:
            cid = C.new_course(db, user_id, version_id, kind, "local_ai" if use_model else "manual", "generating" if use_model else "draft",
                               content, {"unsourced": unsourced, "photo_slots": slots, "made": C.prints(content, slots), **extra})
            turn = C.course(db, cid)["edit_no"]
        if use_model:
            self._spawn(self._work, cid, turn, info, self._whole(kind, info, play))
        return cid

    def retry(self, user_id, course_id):
        """실패했거나 마음에 들지 않는 초안을 처음부터 다시 만든다."""
        with self.database.tx() as db:
            row = C.lock_course(db, course_id)
            if row["state"] != "draft":
                raise Problem(409, "초안일 때만 다시 만들 수 있습니다.")
            info = C.version_info(db, row["version_id"])
            if info["facts_state"] != "confirmed" or info["version"] != info["latest_version"]:
                raise Problem(409, "최신 개정본의 정리 자료를 먼저 확정해 주세요.")
            old = info2 = None
            first = C.course(db, row["replaces"]) if row["replaces"] else None
            if first and (first["state"] == "held" or first["state"] == "published" and first["version"] != first["latest_version"]):
                old, info2 = C.held(db, row["replaces"])
            db.execute("UPDATE courses SET state = 'generating', edit_no = edit_no + 1, problem = '', progress = '' WHERE id = %s", (course_id,))
            C.event(db, course_id, user_id, "다시 만들기", "로컬 AI", row["content"])
        self._spawn(self._work, course_id, row["edit_no"] + 1, info, self._renewal(old, info2) if old else
                    self._whole(row["kind"], info, (row["content"].get("rounds") or [{}])[0].get("play") or "talk"))

    def _whole(self, kind, info, play="talk"):
        def work(say):
            content, unsourced, slots, extra = self._call(kind, info, info["facts"], say, play=play)
            return content, {"unsourced": unsourced, "photo_slots": slots, "changed": {}, "made": C.prints(content, slots), "quoted": False, **extra}, ""
        return work

    def more(self, user_id, course_id, edit_no, fact_id):
        """콘텐츠에 들어가지 않은 규칙 하나로 문제나 현장을 하나 더 만든다. 쓰던 글은 그대로 둔다."""
        with self.database.tx() as db:
            row = C.lock_course(db, course_id)
            C._expect(row, "draft", edit_no)
            info, kind = C.version_info(db, row["version_id"]), row["kind"]
            fact = next((f for f in C.left_out(row, C.get_sections(db, info["id"])) if fact_id and f["id"] == fact_id), None)
            if not fact or info["facts_state"] != "confirmed":
                raise Problem(409, "이미 넣었거나 정리 자료에서 빠진 규칙입니다. 새로 고쳐 확인해 주세요.")
            name, most = C.ROOM[kind]
            if len(row["content"][name]) >= most:
                raise Problem(409, f"{C.KINDS[kind]}에는 {C.LABEL[name]}을 {most}개까지만 넣을 수 있습니다. 하나를 빼거나 퀴즈로 따로 만들어 주세요.")
            db.execute("UPDATE courses SET state = 'generating', edit_no = edit_no + 1, problem = '', progress = '', fields = fields || '{\"adding\": true}' WHERE id = %s", (course_id,))
            C.event(db, course_id, user_id, "규칙 더하기", fact["sentence"][:300], row["content"])

        def work(say):
            why = ""
            try:
                made = self._call(kind, info, [fact], say)
            except Exception as e:
                made, why = self._by_hand(kind, info | {"facts": [fact]}), "규칙을 넣을 자리는 더했지만 로컬 AI가 글을 쓰지 못했습니다. 빈칸을 직접 채워 주세요. 쓰던 글은 그대로 있습니다. 이유: " + _why(e, self.log, "규칙 더하기")
            content, fields = C.append(kind, row["content"], row["fields"], fact, *made[:3], made[3].get("cells"))
            return content, fields | {"why": (row["fields"].get("why") or {}) | made[3].get("why", {}), "born": [*(row["fields"].get("born") or []), *made[3].get("born", [])], "quoted": bool(row["fields"].get("quoted") and made[3].get("quoted"))}, why
        self._spawn(self._work, course_id, row["edit_no"] + 1, info, work)

    def stop(self, user_id, course_id):
        """AI를 기다리지 않고 지금 양식에 직접 쓴다."""
        with self.database.tx() as db:
            row = C.lock_course(db, course_id)
            if row["state"] == "generating":
                db.execute("UPDATE courses SET state = 'draft', origin = CASE WHEN fields ? 'adding' THEN origin ELSE 'manual' END, fields = fields - 'adding', progress = '', edit_no = edit_no + 1 WHERE id = %s", (course_id,))
                C.event(db, course_id, user_id, "AI 기다리기 그만둠", "", row["content"])

    def renew(self, user_id, course_id, use_model=True):
        """새 판에서 멈췄거나 멈출 콘텐츠에서 바뀐 부분만 새로 만든 초안을 연다."""
        with self.database.tx() as db:
            old, info = C.held(db, course_id)
            if info["facts_state"] != "confirmed":
                raise Problem(409, "새 개정본의 정리 자료를 먼저 확정해 주세요.")
            content, changed, slots, focus, made = C.renew(old, info["facts"])
            use_model = use_model and bool(focus)
            cells = B.clock(B.renew(old, content, info["facts"]), info["facts"], C.get_sections(db, info["id"]))
            cid = C.new_course(db, user_id, info["id"], old["kind"], "local_ai" if use_model else "manual", "generating" if use_model else "draft",
                               content, {**{k: v for k, v in old["fields"].items() if k not in ("rejected", "confirmed", "left_out", "made")}, "changed": changed, "photo_slots": slots, "cells": cells, **({"made": made} if made is not None else {})}, course_id)     # 옛 반려 이유는 새 초안의 것이 아니다
            turn = C.course(db, cid)["edit_no"]
        if use_model:
            self._spawn(self._work, cid, turn, info, self._renewal(old, info))
        return cid

    def _renewal(self, old, info):
        def work(say):
            content, changed, slots, focus, made = C.renew(old, info["facts"])
            kind, unsourced = old["kind"], old["fields"].get("unsourced", [])
            proven, marks = dict(old["fields"].get("why") or {}), list(old["fields"].get("born") or [])
            wrote = []
            size = 3 if kind == "game" else 5           # 한 번에 만들 수 있는 근거 수
            for at in range(0, len(focus), size):
                fresh, more, wanted, extra = self._call(kind, info, focus[at:at + size], say)
                unsourced = C.graft(kind, content, changed, slots, fresh, unsourced, more, wanted, made)
                wrote.append((fresh, extra.get("cells") or {}))
                proven |= extra.get("why", {})
                marks += extra.get("born", [])
                made = made if made is None else sorted({*made, *C.prints(fresh, wanted)})
            return content, {"unsourced": unsourced, "photo_slots": slots, "changed": changed, "why": proven, "born": marks, "quoted": False, "cells": B.clock(B.renew(old, content, info["facts"], wrote), info["facts"], self.database.patiently(lambda db: C.get_sections(db, info["id"]))), **({"made": made} if made is not None else {})}, ""
        return work

    def _work(self, cid, turn, info, work):
        """turn: 이 일을 맡긴 순간의 edit_no. 그사이 그만두고 다시 맡겼으면 번호가 달라, 옛 일은 진행 글도 결과도 남기지 못한다."""
        say = self._teller("UPDATE courses SET progress = %s WHERE id = %s AND state = 'generating' AND edit_no = %s", cid, turn)
        content, fields, problem = None, {}, ""
        if self.one.locked():
            say("앞에 맡긴 초안을 쓰고 있습니다. 차례가 되면 바로 시작합니다.")
        try:
            with self.one:
                if not self.database.patiently(lambda db: db.execute("SELECT 1 FROM courses WHERE id = %s AND state = 'generating' AND edit_no = %s", (cid, turn)).fetchone()):
                    return                                  # 기다리는 사이에 그만두었다
                content, fields, problem = work(say)
            content = C.stamp(content, info)
        except Exception as e:
            content, problem = None, "로컬 AI가 초안을 만들지 못했습니다. ‘다시 하기’를 누르거나 아래 양식에 직접 써 주세요. 이유: " + _why(e, self.log, "초안 생성")

        def keep(db):
            row = db.execute("SELECT content FROM courses WHERE id = %s AND state = 'generating' AND edit_no = %s FOR UPDATE", (cid, turn)).fetchone()
            if not row:
                return
            if content is None:
                db.execute("UPDATE courses SET state = 'draft', origin = 'manual', problem = %s, progress = '', edit_no = edit_no + 1 WHERE id = %s", (problem, cid))
                C.event(db, cid, None, "초안 생성 실패", problem, row["content"])
            else:
                db.execute("""UPDATE courses SET state = 'draft', origin = CASE WHEN %s <> '' THEN origin ELSE 'local_ai' END, content = %s, fields = (fields || %s) - 'adding', problem = %s, progress = '', edit_no = edit_no + 1
                    WHERE id = %s""", (problem, Jsonb(content), Jsonb(fields), problem, cid))
                C.event(db, cid, None, "초안 생성", "매뉴얼 문장을 정해진 틀에 넣음. AI가 쓴 글 없음" if fields.get("quoted") else "로컬 AI 출력", content)
        self.database.patiently(keep)

    def recover(self):
        """앱이 꺼져 멈춘 작업을 정리한다."""
        stopped = "만들던 중 앱이 꺼졌습니다. ‘다시 하기’를 누르거나 직접 써 주세요."
        with self.database.pool.connection() as db:         # 직원에게 열기 전에 한다
            for c in db.execute("""UPDATE courses SET state = 'draft', edit_no = edit_no + 1, fields = fields - 'adding',
                    origin = CASE WHEN fields ? 'adding' THEN origin ELSE 'manual' END, problem = CASE WHEN fields ? 'adding' THEN '규칙을 더하던 중 앱이 꺼졌습니다. 쓰던 글은 그대로 있습니다.' ELSE %s END
                    WHERE state = 'generating' RETURNING id, content""", (stopped,)).fetchall():
                C.event(db, c["id"], None, "초안 생성 중단", "앱 재시작", c["content"])
            db.execute("""UPDATE manual_versions SET facts_state = CASE WHEN facts = '[]' THEN 'none' ELSE 'draft' END,
                facts_problem = '정리하던 중 앱이 꺼졌습니다. 다시 정리해 주세요.' WHERE facts_state = 'running'""")
            db.execute("UPDATE videos SET state = 'failed', problem = '영상을 만들던 중 앱이 꺼졌습니다.' WHERE state = 'rendering'")

    # ---- 검색 ---------------------------------------------------------------

    def hurt(self, question):
        """다쳤거나 위험하다는 말인가. 모델 없이 가리므로 바로 안다."""
        return F.hurt(question) or bool(getattr(self._engine, "hurt", lambda q: False)(question))

    def _line(self):
        """기다리는 직원을 할 차례대로. 응급 찾기가 먼저지만 몇 개를 이어서 하면 다른 찾기를 하나 한다."""
        fast, slow = [u for u in self.waiting if u in self.hurry], [u for u in self.waiting if u not in self.hurry]
        out, row = [], self.row
        while fast and slow:
            out.append(fast.pop(0) if row < IN_A_ROW else slow.pop(0))
            row = row + 1 if row < IN_A_ROW else 0
        return out + fast + slow

    def _jumps(self, user_id, now):
        """이 응급 찾기에 앞자리를 줄지. 이미 앞자리에서 기다리면 그 자리를 그대로 쓴다."""
        if user_id in self.hurry and user_id in self.waiting:
            return True
        self.jumped = {u: k for u, v in self.jumped.items() if (k := [t for t in v if now - t < 600])}
        if len(self.jumped.get(user_id, ())) >= OFTEN or sum(u in self.hurry for u in self.waiting) >= MOST_HURT:
            return False
        self.jumped.setdefault(user_id, []).append(now)
        return True

    def search(self, user_id, question, passages, seen=None):
        """글자 검색은 바로 돌려주고, 문장 답은 줄을 세워 뒤에서 만든다. 질문은 어디에도 적지 않는다.
        한 사람이 기다리게 할 수 있는 찾기는 하나다. 새로 찾으면 시작하지 않은 앞의 것과 자리를 바꾼다.
        seen: 찾기 시작할 때 이 직원이 볼 수 있던 판. 답을 줄 때와 다르면 버린다."""
        hits = F.search(question, passages)
        if not passages:
            return hits, None
        hurt = self.hurt(question)
        ticket, now = secrets.token_urlsafe(12), time.monotonic()       # 낱말이 달라 글자 검색에 안 걸려도 모델이 찾을 수 있다
        with self.lock:
            self.answers = {k: v for k, v in self.answers.items() if now - v["at"] < 600 and v["user"] != user_id}
            jump = hurt and self._jumps(user_id, now)
            full = not jump and user_id not in self.waiting and sum(u not in self.hurry for u in self.waiting) >= MOST_WAITING
            self.answers[ticket] = {"user": user_id, "at": now, "state": "busy" if full else "waiting", "found": "", "urgent": False, "hurt": hurt, "banned": "", "sections": [], "split": [], "kin": None, "seen": seen}
            if not full:
                self.waiting[user_id] = (ticket, now, question, passages, hits)
                self.hurry = {u for u in self.hurry if u in self.waiting and u != user_id} | ({user_id} if jump else set())
                if self.workers < WORKERS:
                    self.workers += 1
                    self._spawn(self._answer_all)
        return hits, ticket

    def _answer_all(self):
        """기다리는 찾기를 차례대로 하나씩 한다. 남은 것이 없으면 끝난다."""
        while True:
            with self.lock:
                if not self.waiting:
                    self.workers -= 1
                    return
                user = self._line()[0]
                ticket, at, *job = self.waiting.pop(user)
                self.row = self.row + 1 if user in self.hurry else 0
                self.hurry.discard(user)
                late = time.monotonic() - at > PATIENCE
                if late and ticket in self.answers:
                    self.answers[ticket]["state"] = "busy"
            if not late:
                self._answer(ticket, *job)

    def _answer(self, ticket, question, passages, hits):
        try:
            got = self.engine.answer(question, passages, hits)      # 문장으로 지은 답은 받지 않는다. 엔진이 고른 절의 원문만 보인다
            if "sections" not in got:                               # 1.3 까지의 엔진은 문장만 골라 준다
                got = {"sections": C.originals(passages, [*(hits[n] for n in got["hits"]), *(got.get("extra") or [])] if got["answer"] else [])}
                got["state"] = "found" if got["sections"] else "none"
            got["sections"] = C.whole(passages, got["sections"]) if got.get("banned") else C.widen(passages, got["sections"])
            done = {"state": "done", "found": got["state"], "urgent": bool(got.get("urgent")), "banned": got.get("banned") or "", "sections": C.shown(passages, got["sections"]), "split": C.split(passages, got.get("split") or ()),
                    "kin": C.related(passages, question, got["sections"], bool(got.get("urgent")) or self.hurt(question)) if got["sections"] else None}
        except Exception as e:
            known = isinstance(e, (Problem, ImportError)) or type(e).__name__ == "GenerationUnavailable" and not re.search(r"제시간|끊겼|처리", str(e))      # 쓸 수 없는 것과 답하다 멈춘 것은 다르게 알린다
            done = {"state": "off" if known else "error", "why": _why(e, self.log, "검색 답변")}
        with self.lock:
            if ticket in self.answers:
                self.answers[ticket] |= done

    def answer(self, user_id, ticket, now=lambda: None):
        """now(): 지금 이 직원이 볼 수 있는 판. 찾는 사이에 개정되거나 부서가 바뀌었으면 결과를 버리고 다시 찾게 한다."""
        with self.lock:
            a = self.answers.get(ticket)
            if not a or a["user"] != user_id:
                raise Problem(404, "지난 검색입니다. 다시 검색해 주세요.")
            line = self._line()
            ahead = line.index(user_id) if a["state"] == "waiting" and user_id in line else 0
            out = {k: a[k] for k in ("state", "found", "urgent", "hurt", "banned", "sections", "split", "kin")} | {"ahead": ahead}
        if out["state"] != "waiting" and now() != a["seen"]:
            with self.lock:
                self.answers.pop(ticket, None)
            return {"state": "stale", "hurt": out["hurt"]}
        return out
