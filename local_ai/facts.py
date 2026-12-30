"""정리 담당: 매뉴얼 문장을 종류별 항목으로 나눈다. 내용은 모두 원문 글자 그대로다."""
import json
import re

from . import heads
from .engine import ROLES, ask, data, job
from .errors import GenerationUnavailable
from .text import list_of, obj, sentences

_UNIT = (r"(?:N·m|Nm|㎜|㎝|㎏|㎖|ℓ|℉|°F|％|ppm|dB|kgf|MPa|kPa|bar|psi|mm|cm|km|kg|mg|ml|mL|kW|Hz|rpm|℃|°C|°|%|m|g|L|V|A|W|"
         r"시간|개월|퍼센트|밀리리터|밀리그램|그램|미터|리터|도|개|대|명|회|번|일(?! ?때)|시|분|초|단|층|호|장|칸|줄|주|년|단계|배|인|톤|킬로그램|센티미터|밀리미터)")
_NUMBER = re.compile(rf"(?:[MØφ#]|±|(?<![0-9A-Za-z가-힣%℃)])[-−–+]|영하 ?|영상 ?)?\d+(?:[.,:]\d+)*(?:\s?[~∼～〜–-]\s?[-−–+]?\d+(?:[.,]\d+)*|\s?±\s?\d+(?:[.,]\d+)*)?(?:\s?__UNIT__)?(?:\s?(?:이상|이하|미만|초과|이내))?")

_UNIT = rf"(?:(?:{_UNIT[3:-1]}|kPa|회|방울|대|명)(?:\s?/\s?(?:㎡|㎥|m²|m³|m2|m3|cm²|kWh|min|sec|hr|kg|mg|mL|ml|[smhLlg일회분초명]|시간|개월|주|월|년))(?![A-Za-z])|㎡|㎥|m²|m³|cm²|cm³|{_UNIT[3:-1]})"
_NUMBER = re.compile(_NUMBER.pattern.replace("__UNIT__", _UNIT))

_SHOT = (
    "[1] 필터를 끼우기 전에 고무링에 물을 바릅니다.\n[2] 고무링은 맨손으로 당기지 않습니다.\n"
    "[3] 이상이 있으면 정수기 담당에게 알립니다.\n[4] 집게로 호스를 빼냅니다.\n[5] 하루에 한 번 확인합니다.",
    json.dumps({
        "s1": {"parts": ["필터", "고무링"], "tools": [], "people": []},
        "s2": {"parts": ["고무링"], "tools": [], "people": []},
        "s3": {"parts": [], "tools": [], "people": ["정수기 담당"]},
        "s4": {"parts": ["호스"], "tools": ["집게"], "people": []},
        "s5": {"parts": [], "tools": [], "people": []}}, ensure_ascii=False))


def task_name(section):
    return heads.name_of(section) or section


# ---- 절 제목에 적힌 조건 --------------------------------------------------------
# "2. 유압유가 3리터 넘게 샜을 때" 아래의 "주 스위치를 내린다"만 떼어 가르치면, 아무 때나 내리는 줄 안다.

_WHEN = re.compile(r"^(.*(?: 때|[가-힣]면|경우|[가-힣]\)? (?:전|후|이전|이후|직전|직후|시|즉시)|[가-힣]기 전|(?:[은난간한된운친린낸든춘진킨]) 뒤| 동안|[은는] 날"
                   r"|(?:발생|정전|누출|화재|고장|사고|감전|부상|이상|비상|초과|미만|이하|종료|시작|출근|퇴근|교체|사용|작업|점검|이동)시"
                   r"|(?:하는|운전|작업|가동|사용|이동|근무|점검|교대|공사|주행|운반|청소|영업|수업|세척|충전|조리) 중))(?:에는|에만|에|는|만|의)?(?:[ :,].*)?$")
_NOT_IF = re.compile(r"(?:^| )[수화장정측단전후양지도라가]면$|(?:바닥|작업|접촉|절단|벽|옆|앞|뒷|윗|아랫|표|겉|안쪽|바깥|[화도측단정장]|반대|양|마감|설치|부착)면$|\d ?시$|화면 뒤$|단면 뒤$")
_EVENT = re.compile(r"^(.*(?:정전|단전|화재|누출|누수|침수|단수|감전|고장|사고|비상|응급|부상|화상|대피|지진|파손|이상|이하|미만|초과)(?: ?발생)?(?: ?상황)?)(?: ?(?:시 )?(?:대응|대처|조치|처리|행동)?(?: ?(?:방법|요령|절차|순서))?)$")


def _whenever(name):
    """제목이나 이끄는 줄에 적힌 조건. 없으면 빈 글."""
    name = re.sub(r"\s*\(\d{1,2}\)\s*$", "", name.strip().strip("[]<>「」‘’'\"■□●○▶◆ ")).rstrip(" :.,")
    while m := _WHEN.match(name):
        if not _NOT_IF.search(m[1]):
            return m[1]
        name = m[1][:-1]  # "화면"처럼 조건이 아닌 말이었다. 그 앞을 다시 본다
    m = _EVENT.match(name)
    return f"‘{m[1]}’{'' if m[1].endswith('상황') else ' 상황'}에서" if m else ""


# 조건 뒤에 붙어도 뜻이 달라지지 않는 말. 다른 말이 남으면("정전됐을 때 2층 창고") 제목을 그대로 적는다
_REST = re.compile(r"(?:에는|에만|에|는|만|의)?(?: ?(?:할|하는|해야 할|지킬|취할) (?:일|것))?(?: ?(?:대응|대처|조치|처리|행동))?(?: ?(?:방법|요령|절차|순서))?")
MOST = 60  # 제목이 이보다 길면 질문 칸(90자)과 자막에 다 적을 수 없다


def _natural(name):
    """제목을 고치지 않고 문장 앞에 이을 수 있는 말. 없으면 빈 글. 제목에서 빠지는 말이 있으면 잇지 않는다."""
    said = _whenever(name)
    if not said:
        return ""
    kept = said.removeprefix("‘").split("’")[0]
    return said if name.startswith(kept) and _REST.fullmatch(name[len(kept):]) else ""


def phrase(names):
    """제목들을 글 앞에 적는 말. 조건이면 "정전됐을 때", 아니면 「전원을 끄고 자물쇠를 건 다음」처럼 제목 그대로다."""
    out, plain = [], []
    for n, name in enumerate(names, 1):
        said = _natural(name) if n == len(names) else ""  # 둘을 이으면 "중독됐을 때, 살에 묻었을 때"처럼 어색하다. 맨 안쪽만 잇는다
        if said and plain:
            out.append(f"「{' > '.join(plain)}」")
            plain = []
        out += [said] if said else []
        plain += [] if said else [name]
    if plain:
        out.append(f"「{' > '.join(plain)}」")
    return re.sub(r"」, ", "」 ", ", ".join(out))


def flat(words):
    """띄어쓰기와 부호만 다른 글은 같은 글이다."""
    return re.sub(r"[\W_]+", "", words)


_BUT = re.compile(r"(?:지 ?(?:않|말|마)|금지|안 ?(?:된|됩|돼|됨)|못 ?(?:한|합)|엄금)")


def _deed(sentence):
    """(하는 일의 낱말들, 하지 말라는 말인지). 조건과 끝말은 뗀다. 같은 일을 두고 갈리는 두 문장을 찾는 데 쓴다."""
    from .flip import condition, parse
    from .links import bare
    s = bare(sentence)
    act, no = parse(s), bool(_BUT.search(s))
    s = s[len(condition(s)):]
    verb = act.stem if act else re.sub(r"(?:을|를)? ?(?:금지|엄금).*$|(?:으면|면|서는|지 ?(?:않|말|마)).*$|(?:기|는다|니다|다)?[.!]*$", "", s).split(" ")[-1]
    head = act.head[len(condition(act.head + ".")):] if act else s
    words = {re.sub(r"(?:에서|에게|으로|은|는|이|가|을|를|에|로|와|과|도|만)$", "", w) if len(w) > 1 else w for w in re.findall(r"[가-힣A-Za-z0-9]+", head)}
    words -= {verb, "절대", "절대로", "꼭", "반드시", "함부로", "바로", "먼저", "직접", "그냥", "일", "것"}
    return frozenset(w for w in words if not (len(w) > 1 and flat(verb)[:2] == w[:2])), flat(verb)[:2], no


def _against(a, b):
    """같은 일을 한쪽은 하라고, 다른 쪽은 하지 말라고 하는지."""
    (x, v, no), (y, w, yes) = a, b
    return no != yes and (v == w or bool(v and w) and (v[0] == w[0] and min(len(v), len(w)) == 1)) and bool(x and y and (x <= y or y <= x))


def _cells(f, names):
    """[(항목, 걸린 제목들)]. 표의 줄은 할 일을 적은 칸마다 하나로 나누고, 칸 이름도 제목으로 적는다. 끝맺은 문장이 아닌 칸이 있으면 그 줄은 쓰지 않는다."""
    from .flip import spoken
    if not heads.cells(f["sentence"]):
        return [(f, names)]
    does = heads.deeds(f["sentence"])
    if names is None or not does or not all(spoken(c) for _, c in does):
        return [(f, None)]
    return [(f | {"sentence": c, "text": c, "kind": kind_of(c)}, [*names, h] if h else names) for h, c in does]


_LISTING = re.compile(r"(?:순서|차례|절차|단계|번호|항목|목록|방법)(?:을|를|대로|에 따라|로|에 맞| |$)|(?:아래|다음)(?:의|와|과|를|을|대로|처럼| 일| 내용| 사항)|하나씩")


def opens_list(sentence, body):
    """"아래 차례를 지킨다."처럼 바로 뒤의 목록을 여는 줄인가. 목록 없이는 뜻이 통하지 않아 콘텐츠에 쓰지 않는다. 목록 앞에 있어도 "장갑을 낀다."는 규칙이다."""
    at = body.find(sentence)
    after = body[at + len(sentence):] if at >= 0 else ""
    return bool(re.match(r"\s*(?:\(?1[.)]|①|가[.)]|[-•*·○▪] )", after) and not _GEAR.search(sentence) and _LISTING.search(sentence)) and not re.match(r"\s*(?:[-•*·○▪]|\(?\d+[.)])", sentence)


def placed(found, sections=None, always=(), title="", around=None):
    """항목마다 "when"에 그 문장에 걸린 제목을 글 앞에 적을 말로 붙인다. 모든 문장에 걸린 매뉴얼 이름(heads.common)은 다른 제목이 있으면 되풀이하지 않는다.
    제목이 너무 길거나, 어느 문장까지 걸리는지 알 수 없거나, 같은 일을 하라는 문장과 하지 말라는 문장을 가릴 수 없으면 뺀다(넣지 못한 규칙에 남는다)."""
    from .flip import condition
    from .links import bare, tied
    out, heads_of, names_of = [], {}, {}
    whole = heads.common(sections, title)
    for key in dict.fromkeys(f["source_section"] for f in found):
        heads_of[key] = heads.leading((sections or {}).get(key, ""), (getattr(sections, "marks", None) or {}).get(key))
    for f in found:
        key, s = f["source_section"], f["sentence"]
        if s in heads_of[key] or opens_list(s, (sections or {}).get(key, "")):
            continue
        for g, names in _cells(f, heads.path(key, s, sections, always, title)):
            if names is not None and len(when := phrase(names[1:] if whole and len(names) > 1 and names[0] == whole else names)) <= MOST:
                out.append(g | {"when": when} if when else g)
                names_of[id(out[-1])] = names
    # 같은 일을 하라는 문장과 하지 말라는 문장. 넘겨받지 않은 문장도 매뉴얼에서 찾는다
    rows = {}                                                      # {(절, 문장, 걸린 제목들): 하는 일}
    for k, s in dict.fromkeys([*((k, s) for k, body in (sections or {}).items() for s in sentences(body)), *((f["source_section"], f["sentence"]) for f in [*found, *(around or [])])]):
        for g, names in _cells({"sentence": s}, heads.path(k, s, sections, always, title)):
            rows[k, g["sentence"], None if names is None else tuple(names)] = _deed(g["sentence"])
    bad = set()
    for f in out:
        me = f["source_section"], f["sentence"]
        deed, here = _deed(me[1]), names_of[id(f)]
        for other in rows:
            if other[:2] == me and other[2] == tuple(here) or not _against(deed, rows[other]):
                continue
            if other[0] == me[0]:                                 # "다만 …"처럼 한 규칙과 그 예외로 묶인 두 문장은 늘 함께 나온다
                lines = [s for k, s, _ in rows if k == me[0]] if not sections else sentences(sections.get(me[0], "")) or [me[1], other[1]]
                if me[1] in lines and other[1] in lines and lines.index(other[1]) in tied(lines)[lines.index(me[1])]:
                    continue
            mine, theirs = condition(bare(me[1])), condition(bare(other[1]))
            there = other[2]
            if not (mine or here) or there is None or (flat(mine), tuple(here)) == (flat(theirs), there):
                bad.add(id(f))
    kept = [f for f in out if id(f) not in bad]
    if not kept:
        raise GenerationUnavailable("제목이 길거나, 어느 문장까지 걸리는 제목인지 분명하지 않거나, 같은 일을 하라는 말과 하지 말라는 말이 함께 있어 만들지 못했습니다. 직접 써 주세요.")
    return kept


def _raw(when):
    return when.endswith("」")


def during(when):
    """"정전됐을 때" -> "정전됐을 때는", 「전원을 끈 다음」 -> 「전원을 끈 다음」의 일은"""
    if _raw(when):
        return when + "의 일은"
    end = when.rsplit(" ", 1)[-1]
    return when + ("는" if end.endswith(("때", "에서")) else "" if end.endswith(("면", "즉시")) else "에는")


def among(when):
    """"하면 안 되는 것", "할 일" 앞에 오는 말."""
    return when + "의 일 가운데" if _raw(when) else during(when)


def told(when, end="입니다"):
    """해설과 결과의 첫 문장."""
    return f"{when}의 일{end}. " if _raw(when) else f"{when} 지킬 내용{end}. " if when else ""


def called(title):
    """매뉴얼을 부르는 이름: "가상 돌담 승강기 메모" -> "가상 돌담 승강기"."""
    return re.sub(r"\s*\(.*?\)|\s*(?:매뉴얼|안내서|안내|메모|지침서?|요령)$", "", title).strip() or title


def plain_job(f):
    """제목이 「세탁기 돌리기」처럼 짧은 일 이름 하나뿐인지. 이때만 모델에게 상황을 쓰게 한다. 다른 제목의 조건은 모델이 어길 수 있다. 제목은 어느 쪽이든 글 앞에 적는다."""
    name = task_name(f["source_section"])
    return not f.get("when") or f["when"] == f"「{name}」" and bool(job_name(f["source_section"])) and len(name) <= 14 and name.count(" ") <= 1


def within(when, sentence):
    """제목을 앞에 붙인 문장. 문장이 이미 그 말로 시작할 때만 다시 붙이지 않는다."""
    if not when or (when in sentence if _raw(when) else flat(sentence).startswith(flat(when))):
        return sentence
    return f"{when}의 일: {sentence}" if _raw(when) else f"{when}, {sentence}"


def kind_of(sentence):
    """문장 종류는 끝말로 정한다. 모델에게 맡겼을 때보다 가상 매뉴얼에서 정확했다(README의 측정 참고)."""
    # "연락이 오지 않으면 전화합니다", "떨어지지 않도록 묶습니다"는 할 일이다. 조건이나 까닭에 든 부정은 금지가 아니다
    if re.search(r"(?:지|서는) (?:않(?!으면|을|아도|도록|게|은|는 (?!다))|마|말|안 됩|안 된)|지 ?(?:말|마)|금지|안 ?(?:됩니다|된다|돼|됨)|못 ?(?:합니다|한다|함)|엄금|금물", re.sub(r"지나도 ", "", sentence)):
        return "forbid"
    if re.search(r"주의|조심|위험|다칠|화상|감전", sentence):
        return "caution"
    if re.search(r"(?:입니다|이다|있습니다|있다)[.!]?$|까지만|만 합니다|(?:에게|께) .*(?:알|보고|연락|맡|요청|부)|서명|승인", sentence):
        return "rule"
    return "step"


_L_DROPPED = {"만듭": "만들", "듭": "들", "엽": "열", "겁": "걸", "답": "달", "넙": "널", "텁": "털", "썹": "썰", "밉": "밀", "붑": "불", "뭅": "물"}


def promise(sentence, people=()):
    """매뉴얼 문장의 끝말만 바꿔 신입의 다짐으로 만든다("알립니다" → "알리겠습니다"). 못 바꾸는 문장은 원문 그대로."""
    m = re.fullmatch(r"(.*?[가-힣])(니다|다|세요|십시오)[.!]?", sentence)
    if (not m or re.search(r"(?:(?<![조붙높줄직끓녹울])입|됩|있습|없습|된|있|없|이)(?:니다|다)[.!]?$|만 (?:합니다|한다)", sentence)
            or any(f"{p}{j} " in sentence for p in people for j in "이가만은는")):  # 다른 사람이 할 일
        return sentence
    stem, end = m.groups()
    last = ord(stem[-1]) - 0xAC00
    if end == "니다" and stem.endswith("습"):
        stem = stem[:-1]
    elif end == "니다" and last % 28 == 17:  # ㅂ 받침
        for dropped, whole in _L_DROPPED.items():
            if re.search(rf"(?:^|\s|[어아]){dropped}$|만듭$", stem) and stem.endswith(dropped):
                stem = stem[:-len(dropped)] + whole
                break
        else:
            stem = stem[:-1] + chr(ord(stem[-1]) - 17)
    elif end == "다" and stem.endswith("는"):
        stem = stem[:-1]
    elif end == "다" and last % 28 == 4:  # ㄴ 받침
        stem = stem[:-1] + chr(ord(stem[-1]) - 4)
    elif end in ("세요", "십시오"):
        stem = stem.removesuffix("으")
    else:
        return sentence
    return stem + "겠습니다."


def heading(section):
    """무엇에 대한 말인지 알려 주는 절 제목. 「들어가며」, 「하지 말 것」처럼 알려 주지 않으면 빈 글."""
    name = task_name(section)
    return "" if re.search(r"들어가|머리말|본문|하지 ?말|금지|주의|지킬|기타|참고|알림|내용", name) or len(name) < 2 else name


_JOB = re.compile(r"(?:기|작업|청소|점검|세척|소독|조립|보관|정리|충전|교체|관리|포장|운반|접수|예약|확인|맞이|안내|반납|적재|담기|마감|검사|측정|배송|입고|출고|교육|운전|조리|보충|출입|준비|처리|응대|대응|쓰는 법|하는 법)$")


def job_name(section, title=""):
    """title을 주면 절 제목이 마땅치 않을 때 매뉴얼 제목을 쓴다. ‘’ 안에 넣어 일 이름으로 부를 수 있는 말. 「들어가며」, 「하지 말 것」 같은 절 제목은 일 이름이 아니다. 없으면 빈 글."""
    for name in (task_name(section), title and re.sub(r"\s*\(.*?\)|\s*(?:매뉴얼|안내서|안내|메모|지침서?|요령)$", "", title).strip()):
        if len(name) <= 24 and _JOB.search(name) and not re.search(r"들어가|하지 ?말|금지|주의|지킬|사고|문제|이야기|알림", name):
            return name
    return ""


# 사람을 가리키는 말로 끝나면 부품이나 도구가 아니다
_PERSON = re.compile(r"(?:담당자?|책임자|관리자|조장|반장|팀장|점장|소장|실장|과장|부장|대리|직원|사원|손님|고객|기사|요원|작업자|근무자|동료|사람|신입|어린이|보호자|방문객|이용객|의사|간호사)님?(?:들)?$")
# 매뉴얼이 무엇인지 알리는 말. 콘텐츠로 가르칠 일이 아니다
_INFO = re.compile(r"시험용|가상(?:의)? (?:자료|매뉴얼|문서)|^\W*(?:이|본) ?(?:매뉴얼|문서|안내서?|자료|글|지침)[은는에]|(?:함께|같이) (?:봅|본다|보세요)|^\W*(?:작성(?:자|일)|개정(?:일|판)?|문서 번호|제정|시행일|배포|문의)(?:\s|:|$)|(?:매뉴얼|문서|안내문|자료)입니다")
_GEAR = re.compile(r"장갑|보안경|마스크|안전모|안전화|앞치마|장화|보호구|보호복|방한복|귀마개|안전띠|안전조끼|토시|방진|방독|고글")
_ACCIDENT = re.compile(r"다치|다쳤|다친|베이|베면|베였|베인|데면|데었|데인|찔려|끼면|끼었|끼여|어지러|어지럽|숨쉬기|숨을 (?:못|쉬기)|숨이|호흡|메스꺼|구토|토하면|두통|통증|아프면|따가|따갑|가려우|기절|의식|경련|밖으로 나[가간갑오온옵]|구급|구조대|보건실|신고|화상|찔리|끼이|감전|쓰러|삼키|튀면|묻으면|들어가면|닿으면|쏟|흘리면|새면|누출|불이|불꽃|연기|화재|경보|대피|119|병원|응급|비상")


_TELL = re.compile(r"(?:에게|에|한테|로) (?:[가-힣]+ )?(?:알리|알린|알립|알릴|알려|보고하|보고한|보고합|연락하|연락한|연락합|전화하|전화한|전화합|도움을)")
_OPENS = re.compile(r"[가-힣] ?(?:면|때|경우|전에|뒤에)[ :,]*$")


def weight(f):
    """안전 규칙이면 1 이상. 사고 대처와 금지가 3, 보호구, 먼저 받을 허락, 주의, 값의 한계가 2다. 콘텐츠는 이 값이 큰 문장부터 쓴다."""
    from .limits import bounds
    from .links import asks_first
    s = f["sentence"]
    if f["kind"] == "forbid" or _ACCIDENT.search(s):
        return 3
    if f["kind"] == "caution" or _GEAR.search(s) or asks_first(s) or _TELL.search(s) or any(b.word != "=" and b.kind not in ("번호", "시각") for b in bounds(s)):
        return 2
    return 0


_CAREFUL = re.compile(r"[때뒤]에?만 |전에|확인|잠그|잠근|끄고|끈다|끕니|뽑|[일할는된] 때|만 |함께|둘이|꼭|반드시|절대|[xX](?:[ .!]|$)|스위치|밸브|전원|압력|온도")


def left_out(facts, used, sections=None, content=None):
    """콘텐츠 어디에도 근거로 쓰지 않은 매뉴얼 문장 모두. 정리에서 무엇으로 나뉘었든 넣고, 안전에 가까운 것을 앞에 둔다.
    문서 정보와 제목 줄만 뺀다. used는 콘텐츠에 적힌 항목 번호다."""
    text = flat(json.dumps(content, ensure_ascii=False)) if content is not None else ""
    # 표의 줄은 할 일을 적은 칸이 모두 나왔을 때만 쓴 것이다
    said = {(f["source_section"], f["sentence"]) for f in facts if f["id"] in used and (content is None or all(flat(c) in text for _, c in heads.deeds(f["sentence"])))}
    rows, titled = {}, {}
    for k, b in (sections or {}).items():  # 제목인지 금지인지 아직 모르는 줄은 담당자가 정할 때까지 남긴다
        own = (getattr(sections, "marks", None) or {}).get(k)
        ask = set(heads.unsure(b, own))
        titled[k] = heads.headings(b, own) - ask - {heads.unmarked(s) for s in ask}
    for f in facts:
        key = f["source_section"], f["sentence"]
        if len(heads.cells(key[1])) == 1 and not heads.deeds(key[1]):  # 표의 줄에서 마침표 뒤에 남은 "| 매주". 제목으로 적었다
            continue
        if key not in said and key[1] not in titled.get(key[0], ()) and (weight(f) == 3 or not _INFO.search(f["sentence"]) and not _OPENS.search(f["sentence"])):
            near = max(weight(f), 1 if _CAREFUL.search(f["sentence"]) else 0)
            if key not in rows or near > rows[key][0]:
                rows[key] = near, f
    return [{"id": f["id"], "sentence": f["sentence"], "source_section": f["source_section"]} for _, f in sorted(rows.values(), key=lambda x: -x[0])]


def cited(value):
    """콘텐츠에 적힌 항목 번호를 모두 모은다."""
    if isinstance(value, dict):
        return set(value.get("facts") or ()).union(*(cited(v) for v in value.values()))
    return set().union(*(cited(v) for v in value)) if isinstance(value, list) else set()


_HARM = re.compile(r"(?:다칠|다칩|다친|베일|베입|데일|찔릴|끼일|미끄러|넘어질|넘어집|떨어질|폭발|불이 (?:날|납|붙)|감전|화상|유독|가스가|고장|망가|상합|상할|부서|깨질|깨집|터질|터집|녹습|썩|넘칠|넘칩|샐 수|새어|위험합|위험하|중독|질식).{0,14}(?:다|다\.|음|요\.?)$")


def harm(rule, found):
    """그 규칙을 어기면 어떻게 되는지 매뉴얼에 적힌 문장. 없으면 None. 지어내지 않는다."""
    from .links import _words
    name = _words(rule["sentence"])
    near = [f for f in found if f["source_section"] == rule["source_section"] and _HARM.search(f["sentence"]) and "지 않" not in f["sentence"] and len(f["sentence"]) <= 300]
    if any(f["sentence"] == rule["sentence"] for f in near):
        return rule
    at = [f["sentence"] for f in found].index(rule["sentence"]) if rule["sentence"] in [f["sentence"] for f in found] else -9
    near = [f for f in near if len(name & _words(f["sentence"])) >= 2 or name & _words(f["sentence"]) and found.index(f) == at + 1]
    return near[0] if near else None


def masked(sentence):
    """모델에게 보여 줄 문장. 수치를 가려 모델이 숫자를 옮기거나 바꾸지 못하게 한다."""
    return _NUMBER.sub("정해진 값", sentence)


def _check_input(title, sections):
    if not isinstance(title, str) or not title.strip():
        raise GenerationUnavailable("매뉴얼 제목이 비어 있습니다.")
    if not isinstance(sections, dict) or not any(isinstance(v, str) and v.strip() for v in sections.values()):
        raise GenerationUnavailable("매뉴얼에서 읽은 글이 없습니다. 글자가 들어 있는 파일인지 확인해 주세요.")


def organize(title, sections, *, source=None, progress=None, use_model=True):
    """{"items": [...]}. source는 앱이 판 번호와 부서를 붙여 관리하므로 여기서는 쓰지 않는다."""
    _check_input(title, sections)
    say = progress or (lambda label: None)
    rows = [(section, s) for section, body in sections.items() for s in sentences(body)]
    size = ROLES["organize"]["sentences_per_call"]
    found = {}
    if use_model:
        with job(say):
            for at in range(0, len(rows), size):
                say(f"매뉴얼 정리 중 ({min(at + size, len(rows))}/{len(rows)}문장)")
                found |= _read(title, rows[at:at + size], at)
    items, order = [], {}
    for n, (section, sentence) in enumerate(rows):
        got = found.get(n) or {"parts": [], "tools": [], "people": []}
        base = {"id": "", "task": task_name(section), "order": None, "source_section": section,
                "sentence": sentence, "page": None}
        kind = kind_of(sentence)  # 문장 자체가 첫 항목이다
        if kind == "step":
            order[section] = order.get(section, 0) + 1
        items.append(base | {"kind": kind, "text": sentence, "order": order[section] if kind == "step" else None})
        for name, key in (("part", "parts"), ("tool", "tools"), ("person", "people")):
            # 모델이 옮긴 말이 원문에 글자 그대로 없으면 버린다.
            if name != "person":
                got["people"] = [*got["people"], *(w for w in got[key] if _PERSON.search(w))]
                got[key] = [w for w in got[key] if not _PERSON.search(w)]
            items += [base | {"kind": name, "text": w} for w in dict.fromkeys(got[key]) if w.strip() and w in sentence]
        # 수치는 모델을 거치지 않고 원문에서 바로 뽑는다.
        items += [base | {"kind": "number", "text": w}
                  for w in dict.fromkeys(m[0].strip() for m in _NUMBER.finditer(sentence))]
    return {"items": items}


def _read(title, rows, at):
    word = {"type": "string", "minLength": 1, "maxLength": 20}
    row = obj(parts=list_of(word, 0, 4), tools=list_of(word, 0, 3), people=list_of(word, 0, 3))
    request = "\n".join(f"[{n}] {s}" for n, (_, s) in enumerate(rows, 1))
    messages = [{"role": "user", "content": data(_SHOT[0])}, {"role": "assistant", "content": _SHOT[1]},
                {"role": "user", "content": data(request)}]
    try:
        reply = ask("organize", messages, obj(**{f"s{n}": row for n in range(1, len(rows) + 1)}), max_tokens=1500)
    except ValueError:  # 이 묶음은 문장과 수치만 정리한다
        return {}
    return {at + n: reply[f"s{n + 1}"] for n in range(len(rows))}


def company(found, around=None, body=None):
    """{(절, 문장): 같은 절에서 함께 보여야 할 항목들}. 예외, 먼저 받을 허락, 다른 조건을 규칙에서 떼어 놓지 않는다.
    around는 확정된 항목 모두, body는 매뉴얼 원문이다. 규칙 몇 개만 받아 만들 때 넘겨받지 않은 예외를 여기서 찾는다. 확정하지 않은 예외는 번호가 비어 있다."""
    from .links import _NEXT, tied
    sections, out = {}, {}
    for f in rules([*found, *(around or [])]) if around else found:
        sections.setdefault(f["source_section"], []).append(f)
    for key, rows in sections.items():
        lines = sentences((body or {}).get(key, ""))
        if around:
            rows.sort(key=lambda f: lines.index(f["sentence"]) if f["sentence"] in lines else len(lines))
        for n, s in enumerate(lines):
            have = [f["sentence"] for f in rows]
            if n and _NEXT.search(s) and s not in have and lines[n - 1] in have:
                at = have.index(lines[n - 1])
                rows.insert(at + 1, rows[at] | {"id": "", "kind": kind_of(s), "text": s, "sentence": s})
        rows = [f for f in rows if not heads.cells(f["sentence"])]
        under = [heads.path(key, f["sentence"], body) for f in rows]  # 본문 속 제목이 다르면 한 규칙의 예외가 아니다. 제목 없이 이어 붙이면 때가 섞인다
        for n, others in tied([f["sentence"] for f in rows]).items():
            out[key, rows[n]["sentence"]] = [rows[m] | ({"when": rows[n]["when"]} if rows[n].get("when") else {}) for m in others if under[m] == under[n] and under[n] is not None]
    return out


def ids(items):
    return [f["id"] for f in items if f["id"]]


def roots(found):
    """글 하나를 만들 때 쓴 문장들. 결과의 basis에 넣는다. 표의 칸들은 번호가 같으므로 칸의 글과 때를 함께 적는다."""
    return [{"id": f["id"], "source_section": f["source_section"], "sentence": f["sentence"], "when": f.get("when", "")} for f in found]


def rules(facts):
    """콘텐츠의 중심이 될 수 있는 문장 항목만, 같은 문장은 한 번만."""
    seen, out = set(), []
    for f in facts:
        if f["kind"] in ("step", "caution", "forbid", "rule") and (f["source_section"], f["sentence"]) not in seen:
            seen.add((f["source_section"], f["sentence"]))
            out.append(f)
    out = [f for f in out if not _OPENS.search(f["sentence"])] or out  # "회의 끝나면"처럼 아래 목록을 여는 줄
    out = [f for f in out if not _INFO.search(f["sentence"]) or weight(f) == 3] or out
    if not out:
        raise GenerationUnavailable("확정된 정리 자료에 순서, 주의, 금지, 규칙 항목이 없습니다. 정리 자료를 먼저 확인해 주세요.")
    return out


def numbered(sentence, body):
    """매뉴얼에서 이 문장 앞에 붙은 목록 번호. 없으면 0."""
    if m := re.match(r"\s*(\d{1,2})[.)]\s", sentence):
        return int(m[1])
    at = body.find(sentence)
    m = re.search(r"(?:^|\s)(\d{1,2})[.)]\s*$", body[:at]) if at > 0 else None
    return int(m[1]) if m else 0
