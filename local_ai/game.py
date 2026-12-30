"""게임 담당: 고정된 놀이 틀과 말 틀에 매뉴얼 문장을 넣는다. 단서, 재촉, 오답은 그 문장을 뒤집은 행동이다.

놀이는 세 가지다. talk는 재촉에 맞서는 이야기, sequence는 순서 맞추기, find는 잘못된 곳 찾기다.
모델은 마지막 결정의 상황을 묻는 말만 쓴다. 나머지는 틀이므로 by_model에 적지 않는다.
"""
import random
import re
from contextlib import nullcontext

from .engine import job
from .errors import GenerationUnavailable
from .facts import _ACCIDENT, _GEAR, _INFO, _PERSON, among, called, cited, company, during, flat, harm, heading, ids, job_name, kind_of, left_out, placed, plain_job, promise, roots, rules, told, weight, within, numbered
from .flip import WHY, condition, parse, ranked, spoken, topic, usable
from .limits import wrong_values
from .links import _BULLET, _words, bare
from .photos import _NOT_SHOWN, Slots
from .quiz import _also, _room, nameless, situation
from .text import sentences

# 모델이 쓰던 대사를 바꾼 틀이다. 한 이야기 안에서 같은 틀을 두 번 쓰지 않는다. {x}는 뒤집은 행동, {s}는 매뉴얼 원문.
_CLUES = (
    ("작업 일지", "오늘 칸이 비어 있다. 아래쪽에 매뉴얼 한 줄이 옮겨 적혀 있다."),
    ("인수인계 쪽지", "앞 근무자가 매뉴얼 한 줄을 적어 두고 갔다."),
    ("화이트보드", "반쯤 지워진 글씨 옆에 매뉴얼 한 줄이 남아 있다."),
    ("점검표", "한 칸에 표시가 없다. 그 칸에 매뉴얼 한 줄이 적혀 있다."),
    ("업무 게시판", "맨 위에 매뉴얼 한 줄이 붙어 있다. 읽은 사람이 거의 없다."),
    ("구겨진 메모", "펴 보니 누군가 매뉴얼에서 베껴 둔 한 줄이 있다."),
    ("붙임쪽지", "떨어지려는 종이에 매뉴얼 한 줄이 적혀 있다."),
    ("업무 보고서", "맨 아랫줄에 매뉴얼 한 줄이 밑줄 쳐져 있다."))
_BOSS = ("{x}. 지금 그럴 시간이 없어.", "{x}. 여태 그렇게 해 왔어.", "{x}. 하나하나 따지다간 오늘 못 끝내.", "{x}. 괜찮아, 내가 책임질게.",
         "{x}. 빨리 끝내고 쉬어야지.", "{x}. 뭘 그렇게 따져?")
_BOSS_OPEN = ("다들 그렇게 하니까 {x}.", "오늘은 바쁘니까 {x}.")
_PEER = ("{x}. 아무도 안 볼 거예요.", "{x}. 다들 그렇게 하던데요?", "{x}. 이 정도는 괜찮잖아요.", "{x}. 지금까지 아무 일 없었어요.",
         "{x}. 꼼꼼히 하면 너무 늦어요.", "{x}. 저도 늘 그렇게 해요.")
_PEER_OPEN = ("이번만 {x}. 다음부터 잘하면 되잖아요.", "바쁜데 {x}.")
_REPLY = ("매뉴얼에는 “{s}”{라고} 적혀 있습니다.", "그러면 안 됩니다. 매뉴얼에 “{s}”{라고} 되어 있습니다.", "잠깐만요. 단서 카드에 이렇게 적혀 있습니다. “{s}”",
          "저는 매뉴얼대로 하겠습니다. “{s}”", "매뉴얼을 확인했습니다. “{s}”", "그건 매뉴얼과 다릅니다. “{s}”")
_YIELD = (("그래? 그럼 매뉴얼대로 하자.", "어, 그런 규칙이 있었어? 알았어.", "음, 적혀 있으면 지켜야지.", "알았어. 내가 너무 서둘렀네.", "맞는 말이야. 그대로 하자."),
          ("아, 저는 몰랐어요. 그대로 할게요.", "그렇네요. 제가 잘못 알고 있었어요.", "아, 매뉴얼에 있었군요. 알겠습니다.", "미안해요. 제가 너무 서둘렀네요.", "알려 줘서 고마워요. 매뉴얼대로 해요."))
_BAD = (("매뉴얼과 다른 선택", "매뉴얼에는 “{s}”{라고} 적혀 있다. 하던 일을 멈추고 다시 해야 한다."),
        ("여기서 멈춤", "이대로 계속하면 안 된다. 매뉴얼에 “{s}”{라고} 적혀 있다."),
        ("다시 확인할 일", "매뉴얼에 적힌 “{s}”{와} 어긋난다. 멈추고 처음부터 확인해야 한다."),
        ("잠깐, 다시 보기", "매뉴얼을 펴 보니 “{s}”{라고} 적혀 있다. 다시 해야 한다."))
_GOOD = (("매뉴얼대로 했다", "서두르지 않고 매뉴얼을 따랐다. “{s}”"), ("제대로 지켰다", "매뉴얼에 적힌 그대로 했다. “{s}”"),
         ("흔들리지 않았다", "다들 서둘러도 매뉴얼을 지켰다. “{s}”"))
# {t}는 일 이름이다. 절 제목이 일 이름이 아니면("들어가며", "하지 말 것") 뒤의 이름 없는 틀을 쓴다
_TITLE = (("{t}, 그냥 넘어가도 될까?", "{t}, 이대로 괜찮을까?", "바쁜 날의 {t}"), ("그냥 넘어가도 될까?", "이대로 괜찮을까?", "바쁜 날의 매뉴얼"))
_TAG = (("다들 서두른다. ‘{t}’ 매뉴얼은 뭐라고 했을까?", "‘{t}’ 일을 하던 자리에 남은 흔적을 살피고 매뉴얼대로 골라 보자."),
        ("다들 서두른다. 매뉴얼은 뭐라고 했을까?", "남은 흔적을 살피고 매뉴얼대로 골라 보자."))
_ORDER = (("오늘은 ‘{t}’부터 하자. 빨리 끝내자고.", "‘{t}’ 할 차례야. 서두르자."), ("자, 시작하자. 오늘 좀 바빠.", "오늘은 일이 많아. 서두르자."))
_LATE = ("일이 생겼을 때는 어떻게 하더라? 빨리 정하고 움직이자.", "이런 일이 생기면 어떻게 해야 하지? 시간 없어, 서두르자.")
# {s}는 절 제목에 적힌 조건이다: "정전됐을 때는"
_LATE_IN = ("{s} 어떻게 하더라? 빨리 정하자.", "{s} 어떻게 해야 하지? 서두르자.")
_ASK_IN = ("{s} 어떻게 할 건데?", "그래서 {s} 어떻게 하려고?", "좋아, {s} 어떻게 할래?")
_DOUBT = ("정말 그렇게 해도 되는 걸까?", "매뉴얼에도 그렇게 적혀 있을까?", "뭔가 이상한데. 매뉴얼을 찾아봐야겠다.")
_ASK = ("그럼 어떻게 할 건데?", "그래서 어떻게 하려고?", "좋아, 이제 어떻게 할래?")
MOST_RULES = 5  # 앱의 형식이 받는 가장 많은 수


def _said(frame, sentence):
    """매뉴얼 문장을 따옴표에 넣는다. 문장이 "둠", "금지"로 끝나면 "라고"가 아니라 "이라고"다."""
    end = sentence.rstrip(" .!?…”")[-1:]
    closed = "가" <= end <= "힣" and (ord(end) - 0xAC00) % 28 > 0
    whole = end in "다요오"
    return frame.format(s=sentence, 라고="라고" if whole or not closed else "이라고", 와="과" if closed else "와")


def _pick(frames, name, rng):
    return rng.choice(frames[0]).format(t=name) if name else rng.choice(frames[1])


def _face(speaker):
    """말하는 사람의 그림. 그림 속 사람과 말하는 사람이 달라지지 않게 한다."""
    try:
        from episode_format import CATALOG
    except ImportError:
        CATALOG = {}
    return f"say_{speaker}" if f"say_{speaker}" in CATALOG.get("images", {}) else "plain"


# 이미 일이 벌어진 뒤에 하는 일. "작업 시작 전"의 이야기로 쓰면 때가 맞지 않는다
_HAPPENED = re.compile(r"다치|베이|베였|데면|데었|찔리|끼이|끼면|잘리|감전|쓰러|삼키|마시면|튀면|묻으면|닿으면|들어가면|쏟|흘리|흘렸|흘렀|새면|새는|누출|불이 |불꽃이|연기가|경보|냄새가|소리가|고장|멈추면|깨지|터지|어지러|아프|물집|감각|피가|화재|정전")


def _happened(f):
    s = bare(f["sentence"])
    return bool(_HAPPENED.search(condition(s) or s if _ACCIDENT.search(s) or condition(s) else ""))


def common_art():
    """어느 공정에나 맞는 공통 그림. 앱이 관리하는 목록의 common만 쓰고, 다른 그림은 고르지 않는다."""
    try:
        from episode_format import CATALOG
    except ImportError:
        CATALOG = {}
    art = {"cover": "plain", "workplace": "plain", "hurry": "p2", "shrug": "p3", "doubt": "plain",
           "good": "plain", "bad": ["plain"]} | CATALOG.get("common", {})
    spots = list(CATALOG.get("scenes", {}).get(art["workplace"], {}).get("spots", ()))
    return art | {"spots": spots if len(spots) >= 3 else ["p10", "p11", "p12"]}


def _mine(sentence):
    """신입이 자기 말로 다짐할 수 있는 문장인지. 다른 사람이 할 일이면 아니다."""
    act = parse(sentence)
    who = topic(sentence)  # "교육을 받지 않은 직원은 만지지 않는다"
    return bool(act) and not act.who and not act.head.endswith("만 ") and not (who and _PERSON.search(who[:-1]))


def _bans(f):
    act = parse(bare(f["sentence"]))
    return bool(act and act.no)


def pick_rules(found, rng):
    """이야기 하나에 쓸 문장 3개. 안전 규칙이 많고 되도록 한 절에서 고르며, 첫 번째가 중심 규칙이다."""
    good = [f for f in found if usable(bare(f["sentence"]))]
    pool = good if len(good) >= 3 else [f for f in found if spoken(bare(f["sentence"]))]
    pool = pool if len(pool) >= min(3, len(found)) else found
    groups = {}
    for f in pool:  # 절 제목의 조건이 다르면 한 이야기에 섞지 않는다. 정전 때 할 일과 매일 할 일이 섞이면 언제 하는 일인지 알 수 없다
        groups.setdefault(f.get("when", ""), []).append(f)
    windows = [g[i:i + 3] for g in groups.values() for i in range(max(len(g) - 2, 1))]
    for f in pool:  # 같은 절의 안전 규칙끼리
        near = sorted((x for x in pool if x is not f and x["source_section"] == f["source_section"] and x.get("when") == f.get("when")), key=lambda x: -weight(x))[:2]
        if len(near) == 2:
            windows.append([f, *near])
    windows = [w for w in windows if len({bare(f["sentence"]) for f in w}) == len(w)] or windows

    def cost(w):  # 신입이 할 수 있는 일과 안전 규칙이 많고, 수치는 적은 묶음에서 고른다. 수치는 이야기보다 퀴즈에 어울린다
        # 금지만 모으면 "않겠습니다"가 늘 정답이 된다
        return (3 * (3 - len(w)) + 4 * (len({_happened(f) for f in w}) - 1) + 2 * (len({f["source_section"] for f in w}) - 1) + 3 * all(_bans(f) for f in w) + sum(any(c.isdigit() for c in f["sentence"]) + 2 * (not _mine(bare(f["sentence"]))) - weight(f) / 2 for f in w))
    least = min(map(cost, windows))
    chosen = list(rng.choice([w for w in windows if cost(w) <= least + .5]))
    rng.shuffle(chosen)
    chosen.sort(key=lambda f: (not _mine(bare(f["sentence"])), _bans(f)))  # 중심 규칙은 신입이 할 일이어야 한다
    return chosen


class _Flips:
    """문장마다 뒤집은 행동을 차례로 내준다. 다 쓰면 처음부터 다시 쓴다."""

    def __init__(self, rng, others, same=()):
        self.rng, self.used, self.others, self.same = rng, set(), others, same  # same: 같은 제목 아래에서 매뉴얼이 하라고 한 일

    def take(self, sentence, fits, skip=(), prefer=()):
        """매뉴얼을 어긴 것이 분명한 (행동, 종류). 아직 쓰지 않은 것이 먼저다. 없으면 (None, "")."""
        if parse(sentence) and (parse(sentence).no or re.search(r"이하|이내|미만|까지|안에|넘", sentence)):
            skip = (*skip, "number")  # "20분 넘게 머물지 않겠습니다"처럼 말로 하면 더 좁게 지키는 뜻으로 읽힌다
        rows = [(a, k) for k, a in ranked(sentence, self.rng, skip, self.others.get(sentence, ())) if fits(a) and flat(a.say()) not in self.same]
        # 단서를 뒤집기만 한 말("넣지 않는다" -> "넣자")보다 값, 순서, 빠뜨린 단계를 어기는 말이 먼저다. 카드를 읽어야 답할 수 있다
        rows.sort(key=lambda x: ((sentence, x[0].say()) in self.used, x[1] == "excuse", bool(prefer) and x[1] not in prefer))
        if rows:
            self.used.add((sentence, rows[0][0].say()))
        return rows[0] if rows else (None, "")


def _brief(act, kind):
    """재촉하는 말에서는 조건, 무엇에 대한 말인지, 앞 단계를 뗀다. 말이 짧아지고, 단서 카드를 읽어야 어느 규칙인지 안다."""
    from dataclasses import replace
    head = act.head
    lead = max(condition(head + "."), topic(head + "."), key=len)
    if kind == "ban" and not act.no or re.search(r"(?:면|때는?|동안|경우에?는?)$", lead):  # "보상은 말하고 연결하자"에서 "보상은"을 떼면 무엇을 어겼는지 모른다
        return act  # "45도 이상이면"을 떼면 언제 틀린 일인지 알 수 없다
    if lead and kind not in ("order", "ignore", "who") and len(head[len(lead):].split()) >= 2:
        head = head[len(lead):].lstrip()
    if kind == "omit" and "고 " in head and len(head.rsplit("고 ", 1)[1].split()) >= 2:
        head = head.rsplit("고 ", 1)[1]
    return replace(act, head=head)


def make_game(title, facts, *, source, photos=(), progress=None, use_model=True, play="talk", sections=None, around=None, always=()):
    """play가 sequence나 find면 그 놀이 하나를 만든다. sections(매뉴얼 원문)를 주면 목록의 번호도 순서의 근거로 쓴다.
    around(확정된 항목 모두)를 주면 facts에 없는 예외도 찾아 붙인다.
    만든 글에는 문장에 걸린 제목이 늘 나온다. always(담당자가 「늘 지키는 일」이라고 정한 절 이름들)는 덧붙는 표시일 뿐이라 제목을 빼지 않는다."""
    if play not in ("talk", "sequence", "find"):
        raise ValueError(f"없는 놀이입니다: {play}")
    found, rng = placed(rules(facts), sections, always, title, around), random.Random()
    if play == "sequence":
        return _sequence(title, facts, found, source, photos, rng, sections)
    together = company(found, around, sections)
    if play == "find":
        return _find(title, facts, found, source, photos, rng, together, sections)
    return _talk(title, facts, found, source, photos, progress or (lambda label: None), use_model, rng, sections, together, always)


def _label(section, title):
    """제목에 넣을 말. 무슨 일의 게임인지 늘 알 수 있어야 한다. 일 이름이 없으면 매뉴얼이나 절의 이름이다."""
    return job_name(section, title) or _fit(called(title) or heading(section), 24)


def _wrap(title, source, name, rng, art, rounds, lesson, lines):
    """놀이를 감싸는 표지, 도입, 마무리."""
    all_ = {f.get("when", "") for f in lesson}
    when, name = lesson[0].get("when", "") if len(all_) == 1 else "", name or _label(lesson[0]["source_section"], title)
    steps = [_fit(bare(f["sentence"]), 60) for f in lesson[:3]] if len(lesson) > 1 else [_fit(bare(lesson[0]["sentence"]), 60)]
    if len(all_) > 1:
        steps = [_fit(within(f.get("when", ""), bare(f["sentence"])), 60) for f in lesson[:3]]
    if when:  # 배운 것을 모은 자리에도 언제 하는 일인지 적는다
        steps = [first if len(first := f"{during(when)} 이렇게 한다.") <= 60 else when, *steps]
    return {"schema_version": 1, "title": _fit(_pick(_TITLE, name, rng), 40), "tagline": _fit(f"{during(when)} 어떻게 해야 할까? 매뉴얼대로 골라 보자." if when else _pick(_TAG, name, rng), 160), "cover": art["cover"],
            "source": {"manual_title": title, "version": source["version"], "departments": source["departments"]},
            "intro": [{"image": image, "caption": caption, "speaker": who, "line": line} for image, caption, who, line in lines],
            "rounds": rounds,
            "lesson": {"title": "서두를 때일수록 매뉴얼부터",
                       "steps": steps if len(steps) > 1 else [*steps, "헷갈리면 매뉴얼을 다시 본다."],
                       "rules": [{"text": _fit(within(f["when"], bare(f["sentence"])) if f.get("when") else f["sentence"], 240), "source_section": f["source_section"], "facts": ids([f])} for f in lesson[:MOST_RULES]]}}


def _taught(episode, lesson):
    """마무리(lesson)의 자리마다 근거. _wrap이 적은 차례와 같다. "정전됐을 때는 이렇게 한다."처럼 문장이 아닌 줄은 빈 목록이다."""
    when = len({f.get("when", "") for f in lesson}) == 1 and lesson[0].get("when")
    steps = [[]] * bool(when) + [[f] for f in lesson[:3]]
    steps += [[]] * (len(episode["lesson"]["steps"]) - len(steps))
    return {f"lesson/steps/{n}": roots(x) for n, x in enumerate(steps)} | {f"lesson/rules/{n}": roots([f]) for n, f in enumerate(lesson[:MOST_RULES])}


def _harm(rule, found):
    """(매뉴얼에 적힌 결과 문장, 그 항목 번호들). 적혀 있지 않으면 빈칸이다."""
    got = harm(rule, found)
    return (got["sentence"], [got["id"]] if got["id"] != rule["id"] else []) if got else ("", [])


def _beside(rule, sections, always=(), title=""):
    """규칙 하나로 만들고 예외도 없을 때 둘째 단서로 쓸, 같은 절의 옆 문장. 넘겨받은 항목이 아니므로 번호는 비워 둔다."""
    lines = sentences((sections or {}).get(rule["source_section"], ""))
    if rule["sentence"] not in lines:
        return None
    at = lines.index(rule["sentence"])
    near = sorted(range(len(lines)), key=lambda n: abs(n - at))
    text = next((lines[n] for n in near if n != at and lines[n] != rule["sentence"] and spoken(bare(lines[n])) and not _INFO.search(lines[n])), None)
    try:
        if text and placed([{**rule, "sentence": text}], sections, always, title)[0].get("when") != rule.get("when"):
            return None
    except GenerationUnavailable:
        return None
    return text and {**rule, "id": "", "sentence": text, "text": text, "kind": kind_of(text)}


def _elsewhere(rule, found):
    """옆 문장도 없을 때 둘째 단서로 쓸, 다른 제목의 문장. 단서에는 그 문장의 제목을 적는다. 제목이 없는 문장은 가릴 수 없어 쓰지 않는다."""
    return next((f for f in found if f.get("when") and f["when"] != rule.get("when") and spoken(bare(f["sentence"])) and not _INFO.search(f["sentence"])), None)


def _talk(title, facts, found, source, photos, say, use_model, rng, sections, together, always=()):
    able = [f for f in found if usable(bare(f["sentence"])) and ranked(bare(f["sentence"]), rng, ("number", "excuse"))]
    if use_model and len(found) > 2 and len(able) < 2:
        raise GenerationUnavailable("이야기로 바꿀 수 있는 규칙이 매뉴얼에 부족합니다. 퀴즈로 만들거나 직접 써 주세요.")
    pool = able if use_model and len(able) >= 2 else found
    chosen = pick_rules(pool, rng)
    core, art = chosen[0], common_art()
    tied = together.get((core["source_section"], core["sentence"]), [])
    last = next((f for f in reversed(chosen[1:]) if _mine(bare(f["sentence"]))), core)
    # 단서와 재촉의 차례를 따로 섞는다. 몇째 단서인지로 재촉의 답이나 옳은 선택을 짐작할 수 없어야 한다.
    clue_rules, single = (chosen, False) if len(chosen) > 1 else ([core, *(tied[:len(art["spots"]) - 1] or [_beside(core, sections, always, title) or _elsewhere(core, found) or core])], True)
    rng.shuffle(clue_rules)
    pushed = rng.sample(range(len(clue_rules)), len(clue_rules))  # n번째 재촉의 답이 되는 단서. 둘은 되도록 다른 문장이다
    if single:  # 규칙 하나로 만들 때 판단할 규칙은 그 규칙뿐이다. 옆 문장은 단서로만 쓴다
        pushed = [next(n for n, r in enumerate(clue_rules) if r is core)]
    album, deck = Slots(photos, facts), _Flips(rng, {s: [f["sentence"] for f in v] for (_, s), v in together.items()}, _same(found, core))
    name = job_name(core["source_section"], title)
    steps, done, why, by_model = len(clue_rules) + 5, 0, {}, []

    def step(label):
        nonlocal done
        done += 1
        say(f"{label} ({done}/{steps})")

    def draw(pool, count):
        return rng.sample(pool, count)

    with job(say) if use_model else nullcontext():
        basis = {}
        clues, unsourced, frames = [], [], draw(_CLUES, len(clue_rules))
        for n, rule in enumerate(clue_rules):
            step("단서 쓰는 중")
            label, detail = frames[n][0], f"{frames[n][1]} {told(rule.get('when', ''), '이다')}".strip()  # 틀린 말을 단서에 적지 않는다. 카드에는 매뉴얼 문장만 있다
            clues.append({"id": f"clue{n + 1}", "spot": art["spots"][n], "name": label, "detail": detail, "card": _fit(bare(rule["sentence"]), 80),
                          "source_section": rule["source_section"], "facts": [rule["id"]] if rule["id"] else []})
            basis[f"rounds/0/clues/{n}"] = roots([rule])
            album.add(f"rounds/0/clues/{n}", f"단서 {n + 1}", rule, game=True)
        pushes, replies = [], draw(_REPLY, 2)
        for n, who in enumerate(("park", "minsu")[:len(pushed)]):
            step("재촉하는 말 쓰는 중")
            rule, line = clue_rules[pushed[n]], ""
            sentence = bare(rule["sentence"])
            if use_model:
                said = lambda a: a.shall() if n else a.lets()
                act, kind = deck.take(sentence, lambda a: len(said(a)) <= 90, prefer=("number", "order", "skip", "tell", "word", "place", "limit"))
                if act:
                    act = act if _happened(rule) else _brief(act, kind)  # 다친 뒤의 일은 무슨 일이 났는지 함께 말해야 뜻이 통한다
                    # 조건이나 주제어로 시작하는 말 앞에는 "이번만" 같은 말을 붙이지 않는다.
                    lead = condition(act.head + ".") or topic(act.head + ".") or act.head.startswith("맨 나중에") or "고 " in act.head
                    line = rng.choice((_PEER if n else _BOSS) + (() if lead else (_PEER_OPEN if n else _BOSS_OPEN))).format(x=said(act))
            reply = _said(replies[n], sentence)
            pushes.append({"speaker": who, "line": line,
                           "answers": [{"clue": f"clue{pushed[n] + 1}", "reply": reply if len(reply) <= 160 else _fit(f"매뉴얼 문장입니다. “{sentence}”", 160)}],
                           "comeback": rng.choice(_YIELD[n])})
            basis |= {f"rounds/0/pushes/{n}/line": roots([rule] if line else []), f"rounds/0/pushes/{n}/answers/0/reply": roots([rule])}
        # 정답은 원문 문장의 끝말만 바꾼다. 오답과 말투가 같아야 읽지 않고 고를 수 없다.
        people = [f["text"] for f in facts if f["kind"] == "person"]
        centre = bare(core["sentence"])
        right = parse(centre).will() if _mine(centre) else promise(centre, people)
        good, bad = rng.choice(_GOOD), draw(_BAD, 2)
        choices, reasons = [_choice(core, True, _fit(right, 120), good, art["good"])], [""]
        room, more = 370 - len(choices[0]["result"]["text"]), [f["sentence"] for f in tied]
        used = [([core], [core, *tied[:_room(more, room)]], [])]          # 선택지마다 (글, 결과, 다친 일)의 근거
        choices[0]["result"]["text"] += _also(more, room)  # 단서 카드는 80자에서 끊기므로 예외의 전문은 여기에 남긴다
        choices[0]["facts"] += ids(tied)
        for n, rule in enumerate((core, last)):
            step("오답과 결과 쓰는 중")
            words, kind = "", ""
            if use_model and _mine(bare(rule["sentence"])):
                act, kind = deck.take(bare(rule["sentence"]), lambda a: len(a.will()) <= 120 and flat(a.will()) not in [flat(c["text"]) for c in choices], skip=("who", "excuse"))
                words = act.will() if act else ""
            choices.append(_choice(rule, False, words, bad[n] if words else ("", ""), art["bad"][n % len(art["bad"])], _harm(rule, found)))
            reasons.append(WHY.get(kind, ""))
            hurt = harm(rule, found)
            used.append(([rule] if words else [], [rule] if words else [], [hurt] if hurt else []))
        if use_model:
            choices, reasons, used = zip(*((c, w, u) for c, w, u in zip(choices, reasons, used) if c["text"]))
            if len(choices) < 2:
                raise GenerationUnavailable("틀렸다고 할 수 있는 답을 만들지 못했습니다. 퀴즈로 만들거나 직접 써 주세요.")
        step("상황 쓰는 중")
        question = situation(title, centre, core["source_section"], rng.randrange(1 << 30)) if use_model and plain_job(core) and not re.search(r"\d", condition(centre)) else None
        if question and len(question := within(core.get("when", ""), question)) > 90:
            question = None
        if question:
            by_model.append("rounds/0/question")
            unsourced.append("rounds/0/question")
    turns = rng.sample(range(len(choices)), len(choices))
    choices = [choices[i] | {"id": f"choice{n + 1}"} for n, i in enumerate(turns)]
    why = {f"rounds/0/choices/{n}/text": reasons[i] for n, i in enumerate(turns) if reasons[i]}
    for n, i in enumerate(turns):
        basis |= {f"rounds/0/choices/{n}/{k}": roots(x) for k, x in zip(("text", "result/text", "harm"), used[i]) if k in choices[n] or "/" in k}
    late = any(map(_happened, chosen))
    order, when = (rng.choice(_LATE), "일이 생긴 뒤") if late else (_fit(_pick(_ORDER, name, rng), 90), "작업 시작 전")
    ask = question or rng.choice(_ASK)
    if core.get("when"):  # 절 제목에 적힌 조건을 때, 첫마디, 마지막 물음에 모두 적는다
        when, order, ask = _short(core["when"]), rng.choice(_LATE_IN).format(s=during(core["when"])), question or rng.choice(_ASK_IN).format(s=during(core["when"]))
    # 배운 규칙에는 예외, 먼저 받을 허락, 다른 조건도 함께 적는다
    whole = list({(f["id"], f["sentence"]): f for c in chosen for f in (c, *together.get((c["source_section"], c["sentence"]), ()))}.values())
    lines = ((_face("park"), when, "park", order), (_face(pushes[-1]["speaker"]), "현장", pushes[-1]["speaker"], _fit(pushes[-1]["line"], 90)), (art["doubt"], "현장", "rookie", rng.choice(_DOUBT)))
    basis |= {"rounds/0/question": roots([core]), "intro/1/line": basis[f"rounds/0/pushes/{len(pushes) - 1}/line"]}
    episode = _wrap(title, source, name, rng, art, [{"when": when, "place": "일하는 자리", "scene": art["workplace"], "order": {"speaker": "park", "line": order},
                                                    "clues": clues, "pushes": pushes, "question": ask, "choices": choices}], whole, lines)
    return {"episode": episode, "unsourced": unsourced, "by_model": by_model, "why": why, "basis": basis | _taught(episode, whole), "left_out": left_out(facts, cited(episode), sections, episode), "photo_slots": album.slots}


def _same(found, rule):
    """같은 제목 아래에서 매뉴얼에 적힌 그대로인 글들. 틀린 답으로 쓰지 않는다."""
    return {flat(bare(f["sentence"])) for f in found if f.get("when") == rule.get("when")}


def _choice(rule, correct, words, frame, image, hurt=("", [])):
    return {"text": words, "correct": correct, "source_section": rule["source_section"], "facts": [rule["id"], *hurt[1]],
            "result": {"image": image, "title": frame[0], "text": _fit(told(rule.get("when", ""), "이다") + _said(frame[1], bare(rule["sentence"])), 400)}} | ({} if correct else {"harm": hurt[0]})


# ---- 순서 맞추기 ---------------------------------------------------------------

# 앞 문장 다음에 하는 일이라고 적은 말. 차례를 알려 주므로 항목에서는 뗀다
_CUE = re.compile(r"^(?:맨 |가장 )?(?:먼저|우선|첫째로?|둘째로?|셋째로?|처음에는?|그 ?다음(?:에|으로)?|그런 다음|그리고(?: 나서)?|이어서|다음으로|마지막으로|끝으로|그 뒤(?:에)?|그 후(?:에)?|이후)[ ,]+")
_THEN = re.compile(r"^[^,]{2,30}?(?:(?<!때)(?<!때는)(?<!분)(?<!시간)(?<!일)(?<!개월)(?<!\d번) (?:뒤|후|다음)(?:에)?|(?:끝나|마치|완료되|(?<![가-힣])다 [가-힣]{1,3})면|고 나면|고 나서)(?=[ ,])[ ,]+")


def _plain_step(sentence):
    """차례를 알려 주는 말을 뗀 할 일."""
    out = _CUE.sub("", bare(sentence))
    if (m := _THEN.match(out)) and len(out) - m.end() >= 8:
        out = out[m.end():]
    return _CUE.sub("", out)


def _apart(before, sentence):
    """기호 목록의 첫 줄 "상자를 편 뒤 테이프를 붙인다"가 기호 없는 앞줄의 일을 받지 않는가. 받지 않으면 앞줄은 목록의 안내다.
    "그다음"처럼 앞일을 가리키거나 앞줄이 "먼저"로 시작하면 앞줄도 단계다."""
    act = _THEN.match(bare(sentence))
    return bool(act) and not _CUE.match(bare(sentence)) and not _CUE.match(bare(before)) and not _words(act[0]) & _words(bare(before))


def _runs(found, sections):
    """차례가 분명한 이어진 단계 묶음. 번호가 이어지거나, 뒤 문장이 앞 일 다음이라고 적은 것만이다.
    번호나 기호가 붙은 줄이 이어지면 그 줄만 단계다. 그 앞의 "아래 차례를 지킨다."는 1번 앞에 있으므로 단계가 아니다."""
    out, run, last, seen = [], [], None, set()
    for f in found:
        s, body = f["sentence"], (sections or {}).get(f["source_section"], "")
        act = parse(bare(s))
        number = numbered(s, body)
        cue = bool(_CUE.match(bare(s)) or _THEN.match(bare(s)))
        if run and run[-1][1] and not number and last["source_section"] == f["source_section"]:
            continue  # "5. 솔로 닦는다. 쇠 수세미는 쓰지 않는다."의 뒤 문장은 5번에 딸린 말이다. 차례를 끊지 않는다
        step = bool(act) and not act.no and f["kind"] in ("step", "rule") and not (re.search(r"[가-힣]면(?=[ ,])", condition(bare(s))) and not _THEN.match(bare(s))) and len(_plain_step(s)) <= 120
        first = bool(re.match(r"(?:맨 |가장 )?(?:먼저|우선|처음)", bare(s)))
        if number and run and not run[-1][1]:
            follows = number == 2 and len(run) == 1 and f["source_section"] not in seen and not re.search(r"(?:^|\s)1[.)]\s", body)  # 첫 일에만 번호를 빼고 적은 목록이다. 1번 앞의 줄은 안내다
        elif number:
            follows = run and number == run[-1][1] + 1
        else:
            follows = cue and not first and not (run and _BULLET.match(s) and not _BULLET.match(run[-1][0]["sentence"]) and _apart(run[-1][0]["sentence"], s))
        if number:
            seen.add(f["source_section"])
        joined = run and last["source_section"] == f["source_section"] and follows
        if step and joined and run[-1][0].get("when") == f.get("when"):
            run.append((f, number))
        else:
            out.append([x for x, _ in run])
            run = [(f, number)] if step else []
        last = f
    out.append([x for x, _ in run])
    return [r for r in out if len(r) >= 3 and len({_plain_step(f["sentence"]) for f in r}) == len(r)]


def _total(run, sections):
    """그 절의 목록이 모두 몇 단계인지. 번호가 없으면 이어진 문장의 수다."""
    body, count = (sections or {}).get(run[0]["source_section"], ""), 0
    if numbered(run[1]["sentence"], body):
        count = 0 if numbered(run[0]["sentence"], body) else 1  # 첫 일에만 번호가 없는 목록
        for n in re.findall(r"(?:^|\s)(\d{1,2})[.)]\s", body):
            count = max(count, int(n)) if int(n) == count + 1 else count
    return max(count, len(run))


def _sequence(title, facts, found, source, photos, rng, sections):
    runs = _runs(found, sections)
    if not runs:
        raise GenerationUnavailable("매뉴얼에 차례가 분명한 단계가 세 개 넘게 이어진 곳이 없어 「순서 맞추기」를 만들 수 없습니다. 다른 형식을 고르거나 직접 써 주세요.")
    most = max(sum(weight(f) for f in r) + min(len(r), 6) for r in runs)
    run = rng.choice([r for r in runs if sum(weight(f) for f in r) + min(len(r), 6) == most])
    # 앱의 칸은 여섯이다. 넘치면 이어진 여섯 단계만 쓰고, 몇째 단계인지 화면에 적는다
    whole, at = _total(run, sections), 0
    if len(run) > 6:
        at = max(range(len(run) - 5), key=lambda n: (sum(weight(f) for f in run[n:n + 6]), -n))
        run = run[at:at + 6]
    first = numbered(run[0]["sentence"], (sections or {}).get(run[0]["source_section"], "")) or at + 1
    part = f"{whole}단계 가운데 {first}~{first + len(run) - 1}단계" if whole > len(run) else ""
    name, art, album = job_name(run[0]["source_section"], title), common_art(), Slots(photos, facts)
    items = []
    for n, f in enumerate(run):
        items.append({"id": f"item{n + 1}", "text": _plain_step(f["sentence"]), "source_section": f["source_section"], "facts": [f["id"]]})
        album.add(f"rounds/0/items/{n}", f"단계 {n + 1}", f)
    line = _pick((("‘{t}’ 순서 기억하지? 하나라도 바뀌면 안 돼.", "‘{t}’ 할 차례야. 순서대로 해 보자."), ("순서 기억하지? 하나라도 바뀌면 안 돼.", "자, 순서대로 해 보자.")), name, rng)
    when, ask, moment = run[0].get("when", ""), "어떤 순서로 해야 할까요?", "작업 시작 전"
    if when:
        moment, line, ask = _short(when), f"{during(when)} 순서가 중요해. 하나씩 놓아 보자.", f"{during(when)} {ask}"
        if part and len(f"{ask} (매뉴얼의 {part})") > 90:  # 물음 칸이 모자라면 몇째 단계인지는 첫마디에 적는다
            line, part = f"{during(when)} 순서가 중요해. 매뉴얼의 {part}만 놓아 보자.", ""
    one = {"play": "sequence", "when": moment, "place": "일하는 자리", "scene": "workplace", "order": {"speaker": "vet", "line": _fit(line, 120)},
           "question": f"{ask} (매뉴얼의 {part})" if part else ask, "items": items,
           "good": {"image": "result_good", "title": "순서대로 했다", "text": f"매뉴얼에 적힌 차례와 같다. 여기서는 {part}만 다뤘다. 나머지는 매뉴얼에서 확인한다." if part else "매뉴얼에 적힌 차례와 같다."}}
    lines = ((_face("vet"), moment, "vet", _fit(line, 90)), (art["doubt"], "현장", "rookie", "무엇부터 해야 하더라? 매뉴얼을 떠올려 보자."))
    episode = _wrap(title, source, name, rng, art, [one], run, lines)
    name = name or _label(run[0]["source_section"], title)
    episode |= {"title": _fit(f"{name}, 순서대로", 40), "tagline": _fit(((f"{when}의 일을" if when.endswith("」") else f"{during(when)} 할 일을") + " 매뉴얼의 차례대로 놓아 보자." if when else f"‘{name}’ 단계를 매뉴얼의 차례대로 놓아 보자."), 160)}
    episode["lesson"]["title"] = "순서를 지키는 것도 규칙"
    return {"episode": episode, "unsourced": [], "by_model": [], "why": {}, "basis": {"rounds/0/question": roots(run)} | {f"rounds/0/items/{n}/text": roots([f]) for n, f in enumerate(run)} | _taught(episode, run), "left_out": left_out(facts, cited(episode), sections, episode), "photo_slots": album.slots}


# ---- 잘못된 곳 찾기 -------------------------------------------------------------

def _name(rule, facts, taken, words=""):
    """항목의 이름표. 그 문장에 나온 도구나 부품, 없으면 무엇에 대한 문장인지."""
    names = [f["text"] for k in ("tool", "part") for f in facts if f["kind"] == k and (f["source_section"], f["sentence"]) == (rule["source_section"], rule["sentence"])]
    about = re.sub(r"(?:에서|에게|에)?[은는]$", "", topic(bare(rule["sentence"])))
    objects = re.findall(r"(?<![가-힣])([가-힣A-Za-z]{2,10})[을를](?= )", bare(rule["sentence"]))
    return next((n for n in (*names, about, *objects) if n and len(n) <= 14 and n not in taken and n in (words or n) and not _NOT_SHOWN.search(n) and not re.fullmatch(r"(?:밀리|센티|킬로)?(?:리터|미터|그램)", n)
                 and re.search(rf"(?<![가-힣]){re.escape(n)}(?=[^가-힣]|[을를이가은는에로으와과의도]|$)", rule["sentence"])), "")


def _find(title, facts, found, source, photos, rng, together, sections):
    """걸린 제목이 같은 문장끼리 한자리에 놓는다. 모자라면 글마다 제 제목을 붙여 함께 놓는다. 만들 수 있는 묶음 가운데 안전 규칙이 많은 것을 고른다."""
    groups = {}
    for f in found:
        groups.setdefault(f.get("when", ""), []).append(f)
    trouble = None
    for g in sorted(groups.values(), key=lambda g: -sum(weight(f) for f in g)):
        try:
            return _find_in(title, facts, g, source, photos, rng, together, sections)
        except GenerationUnavailable as e:
            trouble = trouble or e
    if len(groups) > 1:
        return _find_in(title, facts, found, source, photos, rng, together, sections, True)
    raise trouble


def _find_in(title, facts, found, source, photos, rng, together, sections, cross=False):
    put = lambda f, words: within(f.get("when", ""), words) if cross else words
    safe, plain, taken = [], [], set()
    for f in sorted(found, key=lambda f: (-weight(f), rng.random())):
        s = bare(f["sentence"])
        act = parse(s)
        if not act or not spoken(s) or len(s) > 120 or nameless(condition(s)):
            continue
        others = [x["sentence"] for x in together.get((f["source_section"], f["sentence"]), ())]
        broken = [(t, w) for t, w in wrong_values(s, others) if len(t) <= 120]
        # 금지는 한 일로, 보호구는 쓰지 않은 것으로, 값은 한계를 넘긴 것으로 어긴다
        kinds = ("ban", "limit") if act.no else ("ban", "omit", "skip", "limit") if _GEAR.search(s) else ("ban", "limit")
        broken = [(a.say(), WHY[k]) for k, a in ranked(s, rng, others=others) if k in kinds and len(a.say()) <= 120] + broken
        broken = [(put(f, t), w) for t, w in broken if flat(t) not in _same(found, f) and len(put(f, t)) <= 120]
        if len(put(f, s)) > 120:
            continue
        (safe if weight(f) and broken else plain).append((f, broken))
    # 지킨 항목은 하라고 한 일이 먼저다. 금지 문장을 그대로 두면 "않습니다"만 보고 고를 수 있다
    keep = sorted(plain + safe, key=lambda x: (parse(bare(x[0]["sentence"])).no, weight(x[0]) == 0))
    picked = []
    for f, broken in safe:
        if sum(1 for x in picked if x[2]) >= 3:
            break
        if (name := _name(f, facts, taken, broken[0][0])) and (not picked or f["source_section"] == picked[0][0]["source_section"] or len(safe) < 4 or len(picked) > 1 or cross):
            taken.add(name)
            picked.append((f, name, broken[0]))
    bad = len(picked)
    for f, _ in keep:
        if len(picked) - bad >= min(3, max(2, bad)) or len(picked) >= 6:
            break
        if all(f is not x[0] for x in picked) and (name := _name(f, facts, taken)):
            taken.add(name)
            picked.append((f, name, None))
    if not bad or len(picked) - bad < 1 or len(picked) < 3:
        raise GenerationUnavailable("금지, 보호구, 값의 한계를 적은 문장이 모자라 「잘못된 곳 찾기」를 만들 수 없습니다. 다른 형식을 고르거나 직접 써 주세요.")
    rng.shuffle(picked)
    name, art, album, items, why = job_name(picked[0][0]["source_section"], title), common_art(), Slots(photos, facts), [], {}
    basis = {"rounds/0/question": roots([] if cross else [f for f, *_ in picked])}
    for n, (f, label, broken) in enumerate(picked):
        hurt = _harm(f, found) if broken else ("", [])
        items.append({"id": f"item{n + 1}", "spot": "", "name": label, "text": broken[0] if broken else put(f, bare(f["sentence"])), "wrong": bool(broken), "harm": hurt[0],
                      "source_section": f["source_section"], "facts": [f["id"], *hurt[1]]})
        caused = harm(f, found) if broken else None
        basis |= {f"rounds/0/items/{n}/text": roots([f]), f"rounds/0/items/{n}/harm": roots([caused] if caused else [])}
        if broken:
            why[f"rounds/0/items/{n}/text"] = broken[1]
        album.add(f"rounds/0/items/{n}", f"살펴볼 곳 {n + 1}", f, game=True)
    line, moment, ask = "한 바퀴 돌아보고 매뉴얼과 다른 곳을 찾아 줘.", "작업하는 중", f"‘{called(title)}’ 매뉴얼에 어긋나는 것을 모두 고르세요."
    ask = ask if len(ask) <= 90 else "매뉴얼에 어긋나는 것을 모두 고르세요."
    if when := "" if cross else found[0].get("when", ""):
        line, moment, ask = f"{during(when)} 이렇게 했대. 매뉴얼과 다른 곳을 찾아 줘.", _short(when), f"{among(when)} 하면 안 되는 것을 모두 고르세요."
    one = {"play": "find", "when": moment, "place": "일하는 자리", "scene": "workplace", "order": {"speaker": "vet", "line": line},
           "question": ask, "items": items, "good": {"image": "result_good", "title": "모두 찾았다", "text": "매뉴얼에 어긋난 곳을 모두 찾았다. 이제 매뉴얼대로 바로잡으면 된다."}}
    lines = ((_face("vet"), moment, "vet", _fit(line, 90)), (art["doubt"], "현장", "rookie", "겉보기에는 괜찮아 보이는데. 매뉴얼과 하나씩 견줘 보자."))
    lesson = [f for f, _, broken in picked if broken]
    lesson = list({f["id"] or f["sentence"]: f for c in lesson for f in (c, *together.get((c["source_section"], c["sentence"]), ()))}.values())
    episode = _wrap(title, source, name, rng, art, [one], lesson, lines)
    name = name or _label(picked[0][0]["source_section"], title)
    episode |= {"title": _fit(f"{name}, 어디가 잘못됐을까?", 40), "tagline": (f"{during(when)} 어떻게 했는지" if when else "일하는 모습을") + " 살펴보고 매뉴얼에 어긋나는 곳을 모두 찾아보자."}
    return {"episode": episode, "unsourced": [], "by_model": [], "why": why, "basis": basis | _taught(episode, lesson), "left_out": left_out(facts, cited(episode), sections, episode), "photo_slots": album.slots}


def _short(when):
    """때를 적는 칸(40자)에 들어가는 조건. 길면 "매뉴얼에 적힌 그때"로 적고 첫마디와 질문이 조건을 말한다."""
    return when if len(when) <= 40 else "매뉴얼에 적힌 그때"


def _fit(words, high):
    """칸보다 긴 원문은 낱말 사이에서 끊고 줄임표를 단다. 뜻이 잘릴 수 있어 검수 대상이다."""
    if len(words) <= high:
        return words
    return words[:high - 1].rsplit(" ", 1)[0] + "…"
