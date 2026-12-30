"""찾기 담당. 답을 짓지 않는다. 질문에 맞는 문장이 있는 절을 매뉴얼 원문 그대로 돌려주고, 맞는 문장에 표시만 한다.

모델은 문장을 고르고 그 문장이 질문의 일에 맞는지 다시 본다. 값의 크고 작음과 다친 곳은 코드가 견준다.
맞는지 확실하지 않으면 표시 없이 가까운 절이나 응급 절을 통째로 보인다.
"""
import json
import math
import re
from collections import Counter

from .engine import ask, data
from .facts import _whenever, task_name
from .flip import PLACE, parse, topic
from .limits import asked, bounds, conditions, fits, values
from .links import _words, plain as bare, tied
from .text import list_of, obj, one_of, pairs, sentences

HITS = 8
READ = 50      # 모델에게 한 번에 보여 줄 문장 수
TURNS = 2      # 책장이 클 때 나누어 읽는 횟수
WHOLE = 12     # 이보다 긴 절은 관련된 묶음만 보이고, 뺀 문장의 수를 함께 준다
_COMMON = pairs("어떻게 하나요 해야 되나요 무엇 언제 어디 누구 있나요 합니다 습니다 인가요 할까요 하면 되죠 알려 주세요 뭐예요 했어요 돼요 인데 어떡해요")


def search(question, passages):
    """[{"index", "sentence", "score"}] 점수순. index는 passages의 번호다. 부서와 판은 앱이 먼저 거른다."""
    rows = [(i, s, pairs(s), pairs(f"{p['title']} {p['section']}"))
            for i, p in enumerate(passages) for s in sentences(p["body"])]
    wanted = pairs(question) - _COMMON
    seen = Counter(w for _, _, words, head in rows for w in words | head)
    weight = {w: math.log(1 + len(rows) / seen[w]) for w in wanted if seen[w]}
    hits = []
    for i, s, words, head in rows:
        score = sum(weight[w] * (1 if w in words else 0.3) for w in weight if w in words or w in head)
        if any(w in words for w in weight):
            hits.append({"index": i, "sentence": s, "score": round(score / (1 + len(words) / 60), 3)})
    return sorted(hits, key=lambda h: -h["score"])[:HITS]


# ---- 모델에게 묻기 ------------------------------------------------------------

_SHELF = """■ 우산 빌리기 > 쓰는 법
[1] 젖은 우산은 물기를 턴 뒤 우산꽂이에 넣습니다.
[2] 빌린 우산은 3일 넘게 가지고 있지 않습니다.
[3] 대여장은 접수대 서랍에 넣습니다.
■ 우산 빌리기 > 문제가 생겼을 때
[4] 우산살에 손을 찔리면 소독하고 접수대에 알립니다.
[5] 우산을 잃어버리면 접수대에 적습니다.
■ 우산꽂이 관리 > 지킬 일
[6] 우산꽂이는 건드리지 말고 그대로 둡니다.
[7] 우산꽂이가 가득 차면 옆 칸을 씁니다."""
_SHOTS = [m for question, found, use in (
    ("우산꽂이 언제 비워요?", "없음", []), ("우산 5일 빌려도 되나요?", "있음", ["2"]), ("대여장은 어디에 보관해요?", "있음", ["3"]), ("우산꽂이 좀 옮겨도 되나요?", "있음", ["6"]),
    ("우산살에 찔렸어요", "있음", ["4"]), ("우산을 쓰다가 눈을 다쳤어요", "없음", []))
    for m in ({"role": "user", "content": f"{data(_SHELF)}\n질문: {question}"},
              {"role": "assistant", "content": json.dumps({"use": use, "found": found}, ensure_ascii=False)})]
_SAME = [m for question, line, got in (
    ("우산살에 손을 찔렸어요", "우산살에 손을 찔리면 소독하고 접수대에 알립니다.", "맞음"),
    ("우산을 쓰다가 눈을 다쳤어요", "우산살에 손을 찔리면 소독하고 접수대에 알립니다.", "다름"),
    ("우산 5일 빌려도 되나요?", "빌린 우산은 3일 넘게 가지고 있지 않습니다.", "맞음"),
    ("우산은 어디서 사요?", "빌린 우산은 3일 넘게 가지고 있지 않습니다.", "다름"),
    ("우산꽂이가 넘어졌는데요", "젖은 우산은 물기를 턴 뒤 우산꽂이에 넣습니다.", "다름"),
    ("비 맞은 우산 그냥 꽂아도 돼요?", "젖은 우산은 물기를 턴 뒤 우산꽂이에 넣습니다.", "맞음"),
    ("우산꽂이에 과자 넣어도 돼요?", "우산꽂이에 먹을 것을 넣지 마세요.", "맞음"),
    ("우산꽂이 좀 옮겨도 되나요?", "우산꽂이는 건드리지 말고 그대로 둡니다.", "맞음"),
    ("우산 잠깐 바닥에 놔도 되죠", "꼭 내려놓아야 하면 벽에 세워 둡니다.", "맞음"),
    ("우산 끝에 뭐가 묻었어요", "우산살에 손을 찔리면 소독하고 접수대에 알립니다.", "다름"))
    for m in ({"role": "user", "content": f"{data('우산 빌리기: ' + line)}\n질문: {question}"},
              {"role": "assistant", "content": json.dumps({"judge": got}, ensure_ascii=False)})]
_URGENT = [m for question, got in (
    ("손을 베였어요", "예"), ("종이 어디 있어요?", "아니오"), ("연기가 나는데요", "예"), ("물 온도는 몇 도예요?", "아니오"), ("약품이 옷에 튀었는데 어떡해요", "예"),
    ("약품 쏟았어요", "예"), ("5분 넘게 켜 둬도 돼요?", "아니오"), ("창고 열쇠 누가 갖고 있어요?", "아니오"))
    for m in ({"role": "user", "content": f"질문: {question}"}, {"role": "assistant", "content": json.dumps({"judge": got}, ensure_ascii=False)})]


def _yes(role, shots, request, options, default):
    try:
        return ask(role, [*shots, {"role": "user", "content": request}], obj(judge=one_of(options)), max_tokens=20)["judge"]
    except (ValueError, KeyError):
        return default


def _pick(question, passages, rows):
    """모델이 고른 (절, 문장) 목록."""
    lines, last = [], None
    for n, (i, s) in enumerate(rows, 1):
        if i != last:
            lines.append(f"■ {passages[i]['title']} > {passages[i]['section']}")
            last = i
        lines.append(f"[{n}] {_said(passages[i], s)}")
    schema = obj(use=list_of(one_of(str(n + 1) for n in range(len(rows))), 0, 3), found=one_of(["있음", "없음"]))
    try:
        got = ask("search", [*_SHOTS, {"role": "user", "content": data("\n".join(lines)) + f"\n질문: {question}"}], schema, max_tokens=60)
    except ValueError:
        return []
    return [rows[int(n) - 1] for n in dict.fromkeys(got["use"])] if got["found"] == "있음" else []


def _said(p, sentence):
    """하지 말라는 목록의 문장은 이끄는 말과, 표의 줄은 머리글과 함께 읽어야 뜻이 통한다."""
    if " | " in sentence:
        rows = [s for s in sentences(p["body"]) if s.count(" | ") == sentence.count(" | ")]
        if rows and rows[0] != sentence:
            return ", ".join(f"{a.strip()}: {b.strip()}" for a, b in zip(rows[0].split(" | "), sentence.split(" | ")))
    lead = (p.get("under") or {}).get(sentence)
    return f"{lead} {bare(sentence)}" if lead else bare(sentence)


# ---- 코드가 견주기 ------------------------------------------------------------

# 다친 곳. 둘 다 적혀 있는데 서로 다르면 다른 처치다. 모델의 판단에 더해 한 번 더 막는 것이고, 여기에 없는 말은 모델이 가린다.
_PARTS = {"눈": r"(?<![가-힣])눈(?:에|을|이|도|은|알|동자|꺼풀)?(?![가-힣]{2})|안구|시야", "피부": r"피부|손등|손목|손가락|(?<![가-힣])손(?:에|을|이|도|은|바닥)?(?![가-힣]{2})|팔(?:에|을|이|뚝|목)|얼굴|다리(?:에|를|가)|허벅지|목에|(?<![가-힣])발(?:에|을|이|등|목)|살에|살갗|몸에",
          "입": r"삼키|삼켰|삼킨|마시면|마셨|마신|먹었|먹으면|입에|들이켰", "숨": r"들이마|들이쉬|흡입|냄새를 맡|코로", "옷": r"옷|바지|소매|신발|작업복|앞치마에|양말"}


# 무슨 일이 났는지. 다친 곳과 같은 방법으로 견준다.
_EVENTS = {"쏟음": r"쏟|흘리면|흘렸|흘린|흘림|엎질|엎었|새면|새는데|새요|샌다|샜|샌 |누출", "정전": r"정전|단전|전기가 (?:나[가갔]|끊)|전기[가 ]*안 ?들", "묻음": r"묻으면|묻었|묻음|튀면|튀었|튐|닿으면|닿았|들어가면|들어갔|들어간|들어감", "불": r"불이|불났|불붙|불꽃|화재", "연기": r"연기",
           "베임": r"베이|베였|베임|찔리|찔렸", "데임": r"데면|데었|데인|데임|화상|덴 ", "잘림": r"잘리면|잘렸", "끼임": r"끼면|끼이|끼었|끼였|말려", "감전": r"감전", "쓰러짐": r"쓰러|기절", "삼킴": r"삼키|삼켰|마시면(?!.*공기)|마셨",
           "경보": r"(?:경보|사이렌|경고음)[가-힣]{0,2} ?(?:울|나|났|들)"}


def _events(words):
    return {k for k, rx in _EVENTS.items() if re.search(rx, words)}


def _parts(words):
    found = {k for k, rx in _PARTS.items() if re.search(rx, words)}
    return found - {"입"} if "숨" in found else found


def _when(sentence):
    """어떤 일이 생겼을 때인지 적은 앞부분."""
    m = re.match(r".{1,60}?(?:면|때는?|경우(?:에는?)?|사람은)(?=[ ,])", bare(sentence))
    return m[0] if m else ""


# 무엇 하나에 대한 양인지: "상자 하나", "한 칸에는"
_ONE = r"([가-힣]+) 하나(?![가-힣]*씩)|(?<![가-힣])한 (?!번|달|시간|사람|주|명|시|손|쪽|해|줄로)([가-힣]+?)(?:에|에는|에서|의|마다|당)(?![가-힣])"


def _clash(question, sentence):
    """다친 곳이 서로 다른 처치인지."""
    one, per = set(re.findall(_ONE, question)), set(re.findall(_ONE, sentence))
    if re.search(r"몇|얼마", question) and one and per and not {n for x in one for n in x if n} & {n for x in per for n in x if n} and not any(n in question for x in per for n in x if n):
        return True  # "상자 하나 무게"를 물었는데 "한 칸에는 200kg"이다
    when = _when(sentence)
    a, b, x, y = _parts(question), _parts(when), _events(question), _events(when)
    return bool(a and b and not a & b or x and y and not x & y)


def _alike(question, sentence):
    """질문과 같은 곳, 같은 사고를 적은 문장인지."""
    when = _when(sentence)
    return not _clash(question, sentence) and bool(_parts(when) & _parts(question) or _events(when) & _events(question))


def _cond(p):
    """절 제목과 윗절 제목에 적힌 조건. 없으면 빈 글."""
    return "·".join(dict.fromkeys(filter(None, (_whenever(task_name(h)) for h in (*(p.get("heads") or ()), p["section"])))))


def _title(p):
    """절 제목을 조건으로 읽을 수 있게 한다: "눈에 들어갔을 때,", "화상이면," """
    # heads는 앱이 넘기면 쓰는 윗절 제목들이다. "정전됐을 때" 아래의 "바로 할 일"은 정전 때의 일이다
    name = _cond(p) or p["section"].strip()
    return name + ("," if re.search(r"(?:면|때|경우)$", name) else "이면,")


def _headed(question, p):
    """절 제목이 질문과 같은 사고인지. "세척액이 눈에 들어갔을 때"처럼 조건을 제목에만 적고 본문에는 할 일만 적은 매뉴얼이 많다."""
    things, page, name = _things(question), f"{p['title']} {p['section']} {p['body']}", _title(p)
    # "펌프 온도가 70도 이상일 때"와 "펌프 온도가 85도인데": 사고 이름이 없어도 같은 것을 잰 값이면 된다
    same = any(b.kind in asked(question) and _words(name[:b.value.start]) & _words(question) for b in conditions(name)) and not _clash(question, name)
    # "가스 냄새가 나면"과 "가스 냄새가 나요": 조건의 글자가 거의 다 질문에 있다
    said, no = pairs(_whenever(task_name(p["section"]))), r"(?<![가-힣])[안못] |지 (?:않|못)"
    same = same or len(said) > 2 and len(said & pairs(question)) >= .6 * len(said) and bool(re.search(no, name)) == bool(re.search(no, question)) and not _clash(question, name)
    return (same or _alike(question, name)) and fits(question, _title(p)) is not False and (not things or any(t in page for t in things))


def _scenes(sentence):
    return _when(sentence).endswith("면")


# 다친 방식. 마신 것과 눈에 들어간 것은 처치가 다르므로 같은 방식을 적은 문장만 답이 된다
_ROUTES = {"입": r"삼키|삼켰|삼킨|마시면|마셨|마신|마셔|먹었|먹으면|먹은|들이켰", "눈": _PARTS["눈"], "숨": r"들이마|들이쉬|들이켜|흡입|(?:연기|가스|증기|냄새|김|가루)[가-힣]{0,2} ?(?:많이 |조금 )?(?:마[시셨신셔]|맡)", "끼임": _EVENTS["끼임"] + r"|끼여|끼인|끼는",
           "베임": _EVENTS["베임"] + r"|베어|베인|찔려|찔린", "데임": _EVENTS["데임"] + r"|동상", "잘림": _EVENTS["잘림"] + r"|잘린", "감전": r"감전"}
# 몸에 나타난 증상. 무엇을 마셨든 같은 증상을 적은 문장은 답이 된다
_SYMPTOMS = ("어지러|어지럽", "토하|토했|구토|메스꺼", "머리가 아|두통", "기침", "숨이|숨쉬|숨을 (?:못|안)|호흡", "쓰러|기절|의식", "따가|따갑|쓰라", "가려")
_ANY_HURT = re.compile(r"다치|다쳤|다친|부상|사고가|응급|몸이 이상|아프면|아플 때")


def _routes(words):
    out = {k for k, rx in _ROUTES.items() if re.search(rx, words)}
    return out - {"입"} if "숨" in out else out


def _same_harm(question, p, sentence):
    """다친 방식이 질문과 같은 문장인지. 질문에 다친 방식이 없으면 참이다."""
    want = _routes(question) if hurt(question) else set()
    if not want:
        return True
    when, lines = _when(sentence), sentences(p["body"])
    if any(re.search(rx, question) and re.search(rx, when or sentence) for rx in _SYMPTOMS):
        return True
    if not when:  # 조건이 없는 문장은 바로 앞의 조건이나 사고에 딸린 일이거나 절 제목의 조건을 따른다
        before = next((_when(s) or s for s in reversed(lines[:lines.index(sentence)]) if _when(s) or _routes(s)), "") if sentence in lines else ""
        when = f"{before} {bare(sentence)}" if not _routes(p["section"]) else bare(sentence)
    here = _routes(when) or _routes(p["section"])
    # "다쳤을 때" 아래라도 "어지러우면"처럼 다른 조건을 스스로 적은 문장은 그 조건만 본다
    return bool(here & want) if here else bool(_ANY_HURT.search(when if _when(sentence) else f"{p['section']} {when}"))


def _verb_in(question, stem):
    """"열"과 "열어도", "쓰"와 "써도", "만지"와 "만져도"처럼 같은 동사가 질문에 있는지."""
    first, code = stem[0], ord(stem[0]) - 0xAC00
    if not 0 <= code < 11172:
        return False
    lead, vowel = code // 588, code % 588 // 28
    turned = {18: 4, 13: 14, 20: 6, 8: 9}.get(vowel)  # ㅡ-ㅓ, ㅜ-ㅝ, ㅣ-ㅕ, ㅗ-ㅘ
    for w in re.findall(r"[가-힣]+", question):
        c = ord(w[0]) - 0xAC00
        if len(stem) > 1 and w.startswith(stem[:-1]) or w.startswith(first) or len(stem) == 1 and c // 588 == lead and c % 588 // 28 in (vowel, turned):
            return True
    return False


def _forbids(question, passages, near):
    """해도 되는지 묻는 일을 바로 금지하는 문장들. 같은 물건에 같은 동사를 쓰고, 절 제목의 조건도 질문과 맞아야 한다."""
    out = []
    for i in near if _PERMIT.search(question) else ():
        p = passages[i]
        if _cond(p) and not _headed(question, p):
            continue
        for s in sentences(p["body"]):
            act = parse(bare(s))
            if act and act.no and not _when(s) and fits(question, s) is not False and not _clash(question, s) and _verb_in(question, act.stem.rsplit(" ", 1)[-1]):
                things = re.findall(r"([가-힣A-Za-z]{2,})(?:[을를은는]|에는?) ", act.head)
                if things and things[-1] in question:
                    out.append((i, s))
    return out


def _by_title(question, passages, owners):
    """절 제목의 조건에 질문이 분명히 드는 절의 할 일들. 모델이 다른 절을 골랐을 때 쓴다. 기준과 같거나 애매한 값이면 고르지 않는다."""
    if _PERMIT.search(question) or _WHERE.search(question) or re.search(r"몇|얼마|언제|누[가구]|왜|무슨", question):
        return []
    rows = [i for i, p in enumerate(passages) if (not owners or i in owners) and _cond(p) and _headed(question, p) and (not conditions(_title(p)) or fits(question, _title(p)))]
    if len({passages[i]["title"] for i in rows}) != 1:
        return []
    return [(i, s) for i in rows[:1] for s in sentences(passages[i]["body"]) if not _when(s) and not conditions(s) and parse(bare(s))][:6]


_PERMIT = re.compile(r"(?:도|두) ?(?:되|돼|될|된|됨|괜찮|상관)|(?:하면|으면|[가-힣]면) (?:되|돼|될|안 ?되|안 ?돼)|해도 ?되|괜찮(?:나|아|은|을)|가능|(?:될|할)까요|되(?:나|는)요?|돼요\?")
_WHERE = re.compile(r"어디.*(?:보관|두|둬|둘|놓|놔|넣|있|치워|치우|반납|버)|(?:보관|두는|놓는|넣는).*어디")


def _place(question, rows):
    """둔 곳을 묻는 질문에, 물건 이름이 같고 둘 곳이 적힌 문장. 매뉴얼은 흔히 "보관" 대신 "끼웁니다", "겁니다"로 적는다."""
    asked = re.sub(r"\s", "", question)
    for i, s in rows:
        act, name = parse(bare(s)), re.sub(r"[은는]$", "", topic(bare(s)))
        if act and not act.no and name and name.replace(" ", "") in asked and PLACE.search(act.stem) and re.search(r"에 ", act.head[len(name):]):
            return [(i, s)]
    return []


def _rank(question, passages):
    """절을 질문과 가까운 순서로. [(점수, 절 번호, 문장들)]"""
    rows = [(i, sentences(p["body"]), pairs(f"{p['title']} {p['section']}")) for i, p in enumerate(passages)]
    rows = [(i, lines, head, [pairs(s) for s in lines]) for i, lines, head in rows if lines]
    wanted = pairs(question) - _COMMON
    seen = Counter(w for _, _, head, words in rows for w in head.union(*words))
    weight = {w: math.log(1 + len(rows) / seen[w]) for w in wanted if seen[w]}
    scored, asked = [], {v.kind for v in values(question) if v.kind not in ("", "횟수", "번호")}
    for i, lines, head, words in rows:
        best = max(sum(weight[w] for w in weight if w in x) for x in words)
        # 같은 단위의 한도나 조건이 있는 절을 조금 앞에 세운다("3도인데 칠해도 되나요?"와 "기온이 5도 이하이면")
        same = asked and any(b.kind in asked for x in lines for b in bounds(x))
        scored.append((best + .5 * sum(weight[w] for w in weight if w in head) + 1.5 * bool(same), i, lines))
    return sorted(scored, key=lambda x: -x[0])


# ---- 어느 매뉴얼의 물건인지 ----------------------------------------------------

# 어느 매뉴얼에나 나오거나 물건 이름이 아닌 말. 이런 말로는 매뉴얼을 가리지 않는다
_PLAIN = re.compile(r"^(?:물건|마저|옮[기겨김긴]|바닥|사람|직원|온도|시간|습도|전원|뚜껑|냄새|옆사람|동료|작업|매뉴얼|지금|오늘|어제|아까|방금|조금|정도|많이|그냥|혼자|아직|어떻게|어떡|어디|언제|누가|누구|무엇|얼마|얼굴|피부|손등|손목|손가락|손끝|다리|허리|머리|무릎|발목|발가락|온몸|정신|의식|숨쉬|먼저|바로|계속|다시|이거|저거|그거|여기|저기|거기|관련|경우|상태|문제|사고|안전|양은|양이|모르|괜찮|같은|같아|이상|이하|미만|초과|넘게|보다|적게|많이|거의|대략|대충|훨씬|가능|필요|혹시|제가|저희|우리)")
_NOT_A_THING = re.compile(r"(?:요|죠|까|나|니다|[어아해]|들어가|데리|[가-힣]고|짜리|마다|는데|는지|어서|아서|았어|었어|려고|해도|도록|면서|지만|은데|인데|했음|됐음|하고|하면|되면|으면|려면|어도|아도|[가-힣]게|[가-힣]지|[았었였했됐왔갔났졌겼렸셨]\S*|음|함|됨|임|듯|중|안|못|잘|왜|더|덜|좀|꼭|한|된|난|할|될|쯤)$")
_ONE_WORD = set("솥톱칼컵문통병약")
_TAIL = re.compile(r"(?:에서는|에서|에게|한테|으로|이랑|까지|부터|이나|이라|에는|에도|하고|은|는|이|가|을|를|에|의|로|와|과|도|만|랑|나)$")


def _things(question):
    """질문에 나온 물건 이름. 다친 곳, 사고, 값, 묻는 말은 뺀다."""
    words = question
    for v in reversed(values(question)):
        words = words[:v.start] + " " + words[v.end:]
    out = []
    for w in re.findall(r"[가-힣]+|[A-Za-z]{2,}", words):
        bare_ = _TAIL.sub("", w) if len(w) > 1 else w
        if (len(bare_) > 1 or bare_ in _ONE_WORD) and not _PLAIN.search(w) and not _NOT_A_THING.search(w if bare_ == w else bare_ + "#") and not any(re.search(rx, w) for rx in _EVENTS.values()):
            out.append(bare_)
    return list(dict.fromkeys(out))


def _book(p):
    return p.get("manual_id", p["title"])


def about(question, passages):
    """질문에 나온 물건이 그 절의 매뉴얼에 얼마나 나오는지, passages와 같은 차례의 점수. 모델을 쓰지 않는다.

    0이면 그 물건이 없는 매뉴얼이고, 모두 0이면 질문에 물건 이름이 없거나 어느 매뉴얼에도 없는 것이다. 한 매뉴얼의 절은 점수가 같다.
    """
    books = {}
    for p in passages:
        name, body = books.get(_book(p), (p["title"].replace(" ", ""), ""))
        books[_book(p)] = (name, body + " " + p["section"] + "\n" + p["body"])
    score = dict.fromkeys(books, 0.0)
    for t in _things(question):
        rx = re.compile(rf"(?<![가-힣A-Za-z]){re.escape(t)}")
        found = {}
        for k, (name, body) in books.items():
            n = len(rx.findall(body))
            if n or t in name:
                found[k] = 1.5 if t in name and len(t) > 1 else 1 if n > 1 else .5
        for k, w in found.items():  # 여러 매뉴얼에 나오는 말일수록 덜 가른다
            score[k] += w * math.log(1 + len(books) / len(found))
    return [round(score[_book(p)], 3) for p in passages]


def _owners(question, passages):
    """물은 물건을 다루는 매뉴얼의 절 번호들. 가릴 수 없으면 빈 집합."""
    score = about(question, passages)
    best = max(score, default=0)
    return {i for i, s in enumerate(score) if s >= .3 * best} if best > 0 else set()


def _correct(question, passages, picked):
    """모델이 고른 문장에서 값과 다친 곳이 어긋나는 것을 빼고 조건이 맞는 문장으로 바꾼다. [(함께 맞거나 함께 틀리는 문장들, 갈림길)]

    양이나 시간에 따라 할 일이 갈리면 문장 하나만 내놓지 않는다. 확실히 아닌 쪽만 빼고, 가릴 수 없으면 모두 표시한다.
    """
    out = []
    for i, s in picked:
        lines = sentences(passages[i]["body"])
        if not _when(s) and (_clash(question, _title(passages[i])) or conditions(_title(passages[i])) and not fits(question, _title(passages[i]))):
            continue  # 제목에 적힌 다친 곳이나 양이 다르다. 양을 가릴 수 없으면 _nearest가 갈리는 절을 함께 보인다
        if _clash(question, s):
            found = [x for x in lines if _scenes(x) and _alike(question, x) and fits(question, x) is not False]
        elif _HURT.search(question) and not _TROUBLE.search(passages[i]["section"] + s):  # 급한 질문에 평소 작업의 문장을 내세우지 않는다
            continue
        else:
            found = [s]
        for x in found:
            fork = _fork(question, passages, i, x)
            keep = [(j, y) for j, y, ok in fork if ok is not False]
            if (i, x) not in [f[:2] for f in fork] and fits(question, x) is not False and not _under_other(lines, x, {y for j, y, ok in fork if j == i and ok is False}):
                keep.insert(0, (i, x))
            if keep and keep not in [k for k, _ in out]:
                out.append((keep, fork))
    return out


# 앞 문장의 기준을 받아 "넘으면", "그보다 많으면"처럼 적은 조건과, 값 없이 적은 양
_REST = re.compile(r"^(?:만약 |만일 |단,? ?|다만,? ?)?(?:이를 |그 양을 |기준을 )?(?:그보다|이보다|그 ?이상|그 ?이하|그 ?미만|그 ?밖|그 ?외|넘으면|넘기면|넘을 때|초과하면|초과 ?시|아니면|그렇지 않으면|더 [가-힣]+면|많으면|적으면|높으면|낮으면|길면|길어지면|무거우면|가벼우면|멀면|가까우면|나머지)")
_ROUGH = re.compile(r"소량|다량|대량|조금|많이|많은|많으면|적은|적게|적으면|심하|심한|가볍|가벼|크게|작은|작게|살짝|잠깐|오래")


def _fork(question, passages, i, sentence):
    """이 문장과 값을 두고 할 일이 갈리는 문장들 [(절, 문장, 질문의 값에 맞는지)]. 같은 매뉴얼의 다른 절에 있어도 찾는다. 갈리지 않으면 빈 목록."""
    rows, ties = [], {}
    for j, p in enumerate(passages):
        if p["title"] != passages[i]["title"]:
            continue
        lines = sentences(p["body"])
        ties = tied(lines)
        for n, s in enumerate(lines):
            when, cs = _when(s) or bare(s)[:40], conditions(s)
            rest = not cs and n and bool(_REST.search(bare(s)))
            if cs or rest or _ROUGH.search(when) and _scenes(s):
                rows.append({"at": (j, n), "s": s, "cs": cs, "rest": rest, "ties": {(j, m) for m in ties[n]}, "ok": fits(question, s) if cs else None, "about": _words(when), "events": _events(when)})
    for r, before in zip(rows[1:], rows):
        if r["rest"] and before["at"][0] == r["at"][0]:
            r["ok"] = None if before["ok"] is None else not before["ok"]
    here = (i, sentences(passages[i]["body"]).index(sentence))
    group = [r for r in rows if r["at"] == here]
    if not group:  # 조건이 없는 문장이라도 물은 값이나 사고를 두고 갈리는 곳이 그 절에 있으면 함께 본다
        kinds, seen = {k for k in asked(question) if k not in ("", "횟수", "번호")}, _events(question)
        group = [r for r in rows if r["at"][0] == i and (kinds & {c.kind for c in r["cs"]} or seen & r["events"])]
    grown = True
    while grown and group:
        new = [r for r in rows if r not in group and any(_parted(r, g) for g in group)]
        group, grown = group + new, bool(new)
    return [(r["at"][0], r["s"], r["ok"]) for r in sorted(group, key=lambda r: r["at"])] if len(group) > 1 else []


def _parted(a, b):
    """두 조건이 같은 갈림길의 다른 쪽인지."""
    same, near = a["at"][0] == b["at"][0], a["at"][0] == b["at"][0] and abs(a["at"][1] - b["at"][1]) == 1
    if a["rest"] or b["rest"]:
        return near or b["at"] in a["ties"]
    if not a["cs"] or not b["cs"]:
        return same and bool(a["events"] & b["events"])
    if not {c.kind for c in a["cs"]} & {c.kind for c in b["cs"]}:
        return False
    if b["at"] in a["ties"] or near:
        return True
    edges = lambda r: {(c.kind, round(x, 6)) for c in r["cs"] for x in (c.low, c.high) if abs(x) != math.inf}
    # "3리터 미만이면"과 "3리터 이상이면"처럼 같은 값에서 갈린다
    return bool(edges(a) & edges(b)) and (same or bool(a["about"] & b["about"] or a["events"] & b["events"]))


def _under_other(lines, sentence, others):
    """"넘으면 나갑니다. 문을 닫습니다."의 뒤 문장처럼, 맞지 않는 조건에 딸린 일인지."""
    n = lines.index(sentence)
    if _when(sentence):
        return False
    return next((x in others for x in reversed(lines[:n]) if conditions(x) or _REST.search(bare(x)) or _scenes(x)), False)


_GRAVE = ((4, r"119|대피|나가|나갑|나온|나옵|빠져나|비우|피하|피합|물러|병원|구급|신고"), (2, r"(?:만지|건드리|손대|들|켜|끄|들어가|다가가|쓰)지 ?(?:않|말|마)|멈추|멈춥|중지|정지|금지|즉시|바로"), (1, r"알리|알립|알린|부르|부릅|부른|호출|연락|전화"))


def _grave(sentence):
    """얼마나 위험할 때 하는 일인지. 갈림길에서 더 위험한 쪽을 먼저 보일 때만 쓴다."""
    return sum(w for w, rx in _GRAVE if re.search(rx, sentence)), max((c.low for c in conditions(sentence)), default=0)


def _block(i, passages, marked, whole, question=""):
    lines = sentences(passages[i]["body"])
    keep, before = set(range(len(lines))), 0
    if len(lines) > WHOLE and not whole:
        ties, keep = tied(lines), set()
        for n in (n for n, s in enumerate(lines) if s in marked):
            for m in (n, *ties[n]):
                keep |= set(range(max(0, m - 2), min(len(lines), m + 3)))
        if not keep:  # 표시할 문장이 없으면 질문과 글자가 가장 겹치는 곳의 앞뒤를 보인다
            wanted = pairs(question) - _COMMON
            at = max(range(len(lines)), key=lambda n: len(wanted & pairs(lines[n])))
            first = max(0, min(at - WHOLE // 2, len(lines) - WHOLE))
            keep = set(range(first, first + WHOLE))
    rows, skipped = [], 0
    for n, s in enumerate(lines):
        if n in keep:
            rows.append({"sentence": s, "mark": s in marked, "skipped": skipped if rows else 0})
            before = skipped if len(rows) == 1 else before
            skipped = 0
        else:
            skipped += 1
    return {"index": i, "before": before, "lines": rows, "after": skipped}


def _banned(question, passages, marked):
    """질문한 일을 막는 문장이 정리 자료에서 금지로 확정되어 있는지. 된다는 말은 하지 않는다."""
    if not _PERMIT.search(question):
        return ""
    for i, s in marked:
        if s not in (passages[i].get("forbid") or ()):
            continue
        if _blocks(question, s):
            lines = sentences(passages[i]["body"])
            return "except" if any(not re.search(r"지 (?:않|말|마)|금지", lines[m]) for m in tied(lines)[lines.index(s)]) else "yes"
    return ""


_BANS = [m for rule, question, got in (
    ("우산꽂이에 쓰레기를 버리지 않습니다.", "우산꽂이에 휴지 버려도 돼요?", "막음"), ("우산꽂이에 쓰레기를 버리지 않습니다.", "우산꽂이에 우산 넣어도 돼요?", "막지 않음"),
    ("빌린 우산은 3일 넘게 가지고 있지 않습니다.", "우산 5일 빌려도 되나요?", "막음"), ("빌린 우산은 3일 넘게 가지고 있지 않습니다.", "우산 하루 빌려도 되나요?", "막지 않음"))
    for m in ({"role": "user", "content": f"{data(rule)}\n질문한 일: {question}\n이 문장이 질문한 일을 하지 말라고 막는지 고르세요."},
              {"role": "assistant", "content": json.dumps({"judge": got}, ensure_ascii=False)})]
# 사고를 다루는 절을 앞에 세우는 데만 쓴다. 급한 질문인지, 어느 절이 맞는지는 모델이 고른다.
_TROUBLE = re.compile(r"다치|베이|데면|화상|찔리|끼이|끼면|감전|쓰러|삼키|다쳤|다친|다칠|베였|베인|데었|데인|찔렸|찔린|끼였|끼인|잘렸|잘린|삼켰|삼킨|마셨|튀었|튄|묻었|묻은|닿았|들어갔|쏟았|쏟은|흘렸|흘린|샜|새는|누전|튀면|묻으면|들어가면|닿으면|쏟|흘리면|새면|누출|불이|불꽃|연기|화재|경보|대피|119|병원|보건실|응급|비상|사고|긴급|문제가 생")


# 물어보지 않아도 급한 말. 여기에 없는 말은 모델이 가린다.
_HURT = re.compile(r"베였|샜|베임|베어서|데었|데였|데임|데인|화상|동상|찔렸|찔림|찔려|끼었|끼였|끼임|끼여|말려 ?들어[갔가]|잘렸|잘림|감전|쓰러[졌지져]|넘어졌|떨어져서 다|삼켰|삼킨|마셨|마셔 ?버|튀었|튀어서|튐|묻었|들이마"
                   r"|눈에.{0,8}(?:들어[갔간]|튀|맞)|쏟았|쏟음|쏟아졌|쏟[은는아]|흘렸|엎질|엎었|새는데|새요|새고 있|샌다|누출|불났|불이 [났나붙]|불붙|불꽃|화재|폭발|터졌|연기|타는 냄새|가스 ?냄새|피[가나 ]*(?:나|난|멈)|다쳤|다침|다친|부러[졌진]|골절"
                   r"|(?:경보|사이렌|경고음)[가-힣]{0,2} ?(?:울|났|나[고는요]|들)|비상벨[이가]? ?울|기절|의식|정신을 잃|숨을 (?:안|못)|숨이|숨쉬기|질식|중독|토했|토하|어지러|경련|발작|응급|119|구급|심폐|심장|물에 빠|따가워|따갑|아파요|감각이 ?없|감각이 안|저려|저리|물집|갇[혔힌힘혀]|먹었는데|(?:약|액|제|세제|시너|락스)[가-힣]{0,2}[을를]? ?(?:먹|마[셨시])|드러[갔간]|흘린|묻으면|튀면|데면|베이면|찔리면|삼키면")


def _is_urgent(question):
    return _yes("match", _URGENT, f"질문: {question}\n사람이 다치거나 아프거나, 물질이 묻거나 쏟아지거나, 불이나 기계 사고처럼 바로 손을 써야 하는 일인지 고르세요.", ["예", "아니오"], "아니오") == "예"


def hurt(question):
    """다치거나 쏟거나 불이 난 질문인지 낱말로만 바로 본다. 앱이 이런 질문을 줄의 맨 앞에 세운다. 놓치는 말이 있을 수 있다."""
    return bool(_HURT.search(question))


def answer(question, passages, hits, *, progress=None):
    """{"state", "urgent", "banned", "sections", "split"} 과 앱이 바뀌는 동안만 쓰는 옛 칸 {"answer", "hits", "extra"}.

    split은 양이나 시간에 따라 할 일이 갈리는 위험한 일의 문장들이다. 맞지 않는 쪽도 mark 없이 함께 주고, 더 위험할 때의 일을 앞에 둔다.
    state: found는 맞는 문장을 찾아 표시한 것, near는 표시 없이 가까운 절만 보이는 것, none은 보일 절이 없는 것.
    """
    ranked = _rank(question, passages)
    if not ranked:
        return _result("none", False, "", [], hits)
    if progress:
        progress("답변 차례를 기다리는 중")
    trouble = lambda x: -(x[0] + 2 * bool(_TROUBLE.search(passages[x[1]]["section"] + " ".join(x[2]))))
    owners = _owners(question, passages)
    urgent = hurt(question) or None  # None은 아직 모른다는 뜻이다. 필요할 때만 모델에게 묻는다
    if urgent:
        ranked.sort(key=trouble)
    ranked.sort(key=lambda x: x[1] not in owners)  # 물은 물건을 다루는 매뉴얼부터 읽는다
    named = sum(x[1] in owners for x in ranked)
    marked, forks, wrong, at = [], [], [], 0
    for turn in range(TURNS):
        rows, first = [], at
        while at < len(ranked) and (at == first or (at < named) == (first < named) and len(rows) + len(ranked[at][2]) <= READ):
            rows += [(ranked[at][1], s) for s in ranked[at][2][:READ]]
            at += 1
        if not rows:
            break
        rows.sort(key=lambda r: r[0])  # 같은 매뉴얼의 절이 이어지게
        picked = _pick(question, passages, rows)
        if not picked and _WHERE.search(question):
            picked = _place(question, rows)
        if named and first >= named:  # 다른 매뉴얼의 처치나 연락처를 답으로 내세우지 않는다
            score = about(question, passages)
            picked = [(i, s) for i, s in picked if score[i] > 0 and not hurt(question)]
        wrong += [i for i, _ in picked]
        marked, forks = _checked(question, passages, _correct(question, passages, picked))
        if marked:
            break
        if urgent is None:
            urgent = _is_urgent(question)
            if urgent:
                ranked[at:] = sorted(ranked[at:], key=lambda x: (x[1] not in owners, trouble(x)))
    marked = [(i, s) for i, s in marked if _same_harm(question, passages[i], s)]
    titled = [(i, s) for i, s in _by_title(question, passages, owners) if _same_harm(question, passages[i], s)]
    if titled and (not marked or any(i == titled[0][0] for i, _ in marked)):  # 모델은 세 문장까지만 고른다. "119에 신고한다"가 표시에서 빠지지 않게 그 절의 할 일을 모두 짚는다
        marked = [*titled, *(x for x in marked if x not in titled)]
    if marked or _PERMIT.search(question):  # 해도 되는지 물으면 옆 문장만 짚지 않고 금지 문장을 함께 짚는다
        marked += [x for x in _forbids(question, passages, sorted(owners) or [i for _, i, _ in ranked[:3]]) if x not in marked]
    if urgent is None:
        urgent = any(_TROUBLE.search(passages[i]["section"] + s) for i, s in marked) and _is_urgent(question)
    if marked:
        forks = [f for f in forks if urgent or hurt(question) or all((i, s) in marked for i, s, _ in f) or any(_TROUBLE.search(s) or _grave(s)[0] > 1 for _, s, _ in f)]
        if forks:
            marked.sort(key=lambda x: _grave(x[1]), reverse=True)
        order = list(dict.fromkeys(i for i, _ in marked))
        order += [j for i in order[:1] if conditions(_title(passages[i])) for j, p in enumerate(passages)  # 양에 따라 절이 갈리면 반대쪽 절도 표시 없이 함께 보인다
                  if j not in order and p["title"] == passages[i]["title"] and conditions(_title(p)) and _events(_title(p)) & _events(_title(passages[i]))]
        blocks = [_block(i, passages, {s for j, s in marked if j == i}, urgent) for i in order]
        split = sorted(dict.fromkeys((i, s, (i, s) in marked) for f in forks for i, s, _ in f), key=lambda x: _grave(x[1]), reverse=True)
        return _result("found", urgent, _banned(question, passages, marked), blocks, hits, passages) | {"split": [{"index": i, "sentence": s, "mark": m} for i, s, m in split]}
    near = _nearest(question, passages, ranked[:named] if urgent and named else ranked, wrong, urgent)
    mine = [i for _, i, _ in ranked if i in owners or not owners]
    if hurt(question) and not near:  # 모델이 고르지 못해도 같은 사고를 적은 절은 보인다
        near = [i for i in mine if any(_alike(question, s) for s in sentences(passages[i]["body"]))][:2]
    if hurt(question) and (want := _routes(question)):  # 마셨는데 눈에 들어갔을 때의 절을 펼치지 않는다. 다친 방식이 다르면 없다고 한다
        same = lambda i, strict: any(_same_harm(question, passages[i], s) and (not strict or _routes(f"{passages[i]['section']} {s}") & want) for s in sentences(passages[i]["body"]))
        near = [i for i in mine if same(i, True)][:2] or [i for i in near if same(i, False)]
    near.sort(key=lambda i: bool(owners) and i not in owners)
    return _result("near" if near else "none", urgent, "", [_block(i, passages, set(), urgent, question) for i in near], hits)


def _checked(question, passages, picked):
    """고른 문장이 정말 질문한 일에 관한 문장인지 다시 묻는다. 한 묶음은 하나가 맞으면 모두 맞다(같은 일의 다른 조건이다). 묶음을 쪼개 한쪽만 남기지 않는다."""
    out, forks = [], []
    for group, fork in picked:
        if any(x in out for x in group) or any(_proved(question, passages[i], s, fork) for i, s in group) or any(_match(question, passages[i], s) for i, s in group[:3]):
            out += group
            if fork:
                forks.append(fork)
    return list(dict.fromkeys(out)), forks


def _proved(question, p, sentence, fork=()):
    """같은 물질의 같은 사고이고 값도 조건에 들면 모델에게 다시 묻지 않는다."""
    if _WHERE.search(question) and _place(question, [(0, sentence)]):
        return True
    if _counted(question, sentence) or _hands_off(question, sentence):
        return True
    if not _when(sentence) and not conditions(sentence) and _headed(question, p):
        return True
    rest = pairs(re.sub("|".join(_EVENTS.values()), " ", question)) - _COMMON
    ok = fits(question, sentence)
    return bool((ok or ok is None and (fork or not conditions(sentence))) and _alike(question, sentence) and rest & pairs(p["title"] + " " + p["body"]))


def _counted(question, sentence):
    """"상자에 컵 몇 개까지 넣어요?"와 "한 상자에 컵 6개를": 묻는 단위의 수가 적혀 있고 물건 이름도 같다."""
    m = re.search(r"몇 ?(개월|시간|리터|킬로|개|명|대|번|회|분|초|도|층|단|장|병|통|줄|일|kg|cm|mm|m|L)", question)
    return bool(m and re.search(rf"\d ?{m[1]}", sentence) and _words(question) & _words(sentence))


def _hands_off(question, sentence):
    """"시료를 옮겨도 되나요?"와 "시료는 만지지 말고 그대로 둠": 아예 손대지 말라는 물건을 어떻게 해도 되는지 묻는다."""
    name = re.sub(r"[은는]$", "", topic(bare(sentence)))
    return bool(_PERMIT.search(question) and name and name in question and re.search(r"(?:만지|건드리|손대|옮기)지 ?(?:않|말|마)", sentence))


def _match(question, p, sentence):
    lines = sentences(p["body"])
    n = lines.index(sentence)
    before = bare(lines[n - 1]) + " " if n and not topic(bare(sentence)) and not _scenes(sentence) else ""  # 무엇에 대한 말인지 앞 문장에 있다
    return _yes("match", _SAME, f"{data(p['title'] + ': ' + before + _said(p, sentence))}\n질문: {question}", ["맞음", "다름"], "다름") == "맞음" or (
        bool(_PERMIT.search(question) and re.search(r"지 ?(?:않|말|마)|금지|면 안 ", sentence)) and _blocks(question, sentence))


def _blocks(question, sentence):
    """이 금지 문장이 질문한 일을 막는지."""
    return _yes("match", _BANS, f"{data(bare(sentence))}\n질문한 일: {question}\n이 문장이 질문한 일을 하지 말라고 막는지 고르세요.", ["막음", "막지 않음"], "막지 않음") == "막음"


def fits_question(question, title, sentence):
    """퀴즈의 상황이 이 문장이 다루는 일인지."""
    return not _clash(question, sentence) and _yes("match", _SAME, f"{data(title + ': ' + bare(sentence))}\n질문: {question}", ["맞음", "다름"], "다름") == "맞음"


def _nearest(question, passages, ranked, wrong, urgent):
    """확실한 문장이 없을 때 통째로 보일 절. 급하면 사고를 다루는 절에서, 아니면 글자가 겹치는 절에서 고른다."""
    if (_HURT.search(question) or asked(question)) and (same := [i for _, i, _ in ranked if _headed(question, passages[i])]):  # 절 제목이 바로 그 사고다
        first = [i for i in same if passages[i]["title"] == passages[same[0]]["title"]]  # 양에 따라 절이 갈리면 모두, 더 위험한 쪽부터
        return sorted(first, key=lambda i: max((_grave(s) for s in sentences(passages[i]["body"])), default=(0, 0)), reverse=True)[:3]
    close = [i for i in dict.fromkeys(wrong) if not urgent or _TROUBLE.search(passages[i]["section"] + passages[i]["body"])]
    if close:
        # 고른 절이 틀렸을 수 있으므로 글자가 비슷하게 겹치는 절도 함께 보인다
        return list(dict.fromkeys([close[0], *(i for score, i, _ in ranked[:2] if not urgent and score > max(1.5, .8 * ranked[0][0])), *close[1:]]))[:2]
    if not urgent:
        return [i for score, i, _ in ranked[:1] if score > 1.5]
    calm = [] if _HURT.search(question) else list(dict.fromkeys(wrong))[:1]  # 급한 일로 잘못 읽은 보통 질문일 수 있다
    pool = [x for x in ranked if _TROUBLE.search(passages[x[1]]["section"] + " ".join(x[2]))][:12]
    if not pool:
        return calm
    listing = "\n".join(f"[{n}] {passages[i]['title']} > {passages[i]['section']}: {' '.join(map(bare, lines))[:160]}" for n, (_, i, lines) in enumerate(pool, 1))
    got = _yes("match", (), f"{data(listing)}\n질문: {question}\n이 일이 생겼을 때 펼쳐 볼 절의 번호를 하나 고르세요. 없으면 없음을 고르세요.", [*(str(n + 1) for n in range(len(pool))), "없음"], "없음")
    return [pool[int(got) - 1][1]] if got != "없음" else calm


def _result(state, urgent, banned, blocks, hits, passages=None):
    """옛 칸(answer, hits, extra)에는 보이는 문장을 모두 넣는다. 옛 화면에서도 조건이나 예외가 빠지지 않는다."""
    shown = [{"index": b["index"], "sentence": x["sentence"]} for b in blocks for x in b["lines"]] if state == "found" else []
    known = {(h["index"], h["sentence"]): n for n, h in enumerate(hits)}
    return {"state": state, "urgent": urgent, "banned": banned, "sections": blocks, "split": [],
            "answer": " ".join(h["sentence"] for h in shown) or None,
            "hits": [known[k] for h in shown if (k := (h["index"], h["sentence"])) in known],
            "extra": [h for h in shown if (h["index"], h["sentence"]) not in known]}
