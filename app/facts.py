"""정리 자료: 매뉴얼을 항목으로 나눈 것. 콘텐츠는 담당자가 확정한 항목만 근거로 쓴다."""
import difflib
import re
import unicodedata
from functools import lru_cache

from local_ai import heads

KINDS = {"step": "순서", "part": "부품", "tool": "도구", "number": "수치", "caution": "주의", "forbid": "금지", "person": "확인할 사람", "rule": "그 밖의 규칙"}
_GUESS = [("forbid", r"금지|않는다|않습니다|말 것|안 된다|마십시오|마세요|하지 마"), ("person", r"(담당자|관리자|책임자|반장|팀장|감독).{0,20}(확인|승인|보고|알리|알린|부르|부른|요청|연락)"),
          ("number", r"\d+(\.\d+)?\s*(mm|cm|m|kg|g|t|℃|도|분|초|시간|개|단|번|회|%|퍼센트|미터|센티|킬로|볼트|V|A|bar)"),
          ("caution", r"주의|위험|조심|반드시|경고"), ("step", r"^\s*(\d+[.)]|먼저|다음으로|그다음|이어서|마지막)")]
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


# 따로 떨어진 목록 번호. 1. 가. A. (1) 1) ①
_MARK = r"\(?(?:\d{1,3}|[가나다라마바사아자차카타파하]|[A-Za-z])[.)]|[①-⑳㉠-㉻ⓐ-ⓩ]"


# 글자 모양만 다르고 뜻이 같은 것이 분명한 기호. 여기 없는 기호는 모두 다른 글자로 본다
_SHAPES = str.maketrans({**{chr(c): chr(c - 0xFEE0) for c in range(0xFF01, 0xFF5F)}, **{chr(c): unicodedata.normalize("NFKC", chr(c)) for c in range(0x3380, 0x33E0)},
                         "℃": "°C", "℉": "°F", "∼": "~", "〜": "~", "“": '"', "”": '"', "‘": "'", "’": "'", "µ": "μ", "\u200b": "", "\u2060": "", "\ufeff": ""})
_NUM = "0-9.,:/±+\\-−–×^"             # 이 글자들 사이의 띄어쓰기는 다른 수로 읽힐 수 있다


@lru_cache(8192)
def shape(text):
    """모양만 다른 같은 기호를 하나로 맞춘 글. 뜻이 달라질 수 있는 것(–, ×, ² 등)은 건드리지 않는다."""
    text = unicodedata.normalize("NFC", text).translate(_SHAPES)
    return " ".join(re.sub(r"(?<![0-9])−(?=[0-9])", "-", text).split())


@lru_cache(8192)
def same_key(text):
    """같은 문장인지 볼 때 쓰는 글. 띄어쓰기와 줄바꿈만 무시한다. 숫자와 기호 사이의 띄어쓰기는 ‘1 5’와 ‘15’처럼 다른 수가 될 수 있어 남긴다."""
    return re.sub(rf"(?<![{_NUM}]) (?![-−+±][0-9])| (?![{_NUM}])", "", shape(text))


def amounts(text):
    """글에 나온 수를 (부호, 수, 단위)로. ‘-20℃’와 ‘20℃’, ‘5분’과 ‘5초’는 다르다."""
    found = lambda s: {(m["sign"] or "", m["n"], re.sub(r"\s", "", m["unit"] or "")) for m in _AMOUNT.finditer(shape(s))}
    plain = re.sub(r"(?m)^\s*[-−–]\s+(?=[0-9])", "• ", text)      # 줄 맨 앞의 ‘- 10분’은 목록 표시다. 온도는 영하일 수도 있어 두 가지로 읽는다
    return found(plain) | {x for x in found(text) if x[0] and x[2] in ("도", "°C", "°F")} if plain != text else found(text)


_AMOUNT = re.compile(r"(?:(?<![0-9A-Za-z가-힣)\]°%-])(?P<sign>[-+±]) ?)?(?P<n>[0-9]+(?:[.,][0-9]+)*)"
                     r"(?P<unit> ?(?:%|‰|°[CF]?|[A-Za-zμΩ]+(?:[²³]|/[A-Za-z]+[²³]?)?|시간|개월|퍼센트|미터|리터|킬로그램|센티미터|밀리미터|단계|도|분|초|시|개|대|명|회|번|일|단|층|장|칸|줄|주|년|배|톤))?")


def strange_amounts(text, base):
    """text 에는 있고 base 에는 없는 수. 어느 한쪽이 단위를 적지 않았으면 수와 부호만 맞으면 된다."""
    have = amounts(base)
    return sorted({f"{s}{n}{u}" for s, n, u in amounts(text) if not any((s, n) == (a, b) and (u == c or not u or not c) for a, b, c in have)})


def units(body):
    """원문의 모든 문장. 따로 떨어진 목록 번호만 뺀다."""
    return [s.strip() for line in body.split("\n") for s in re.split(r"(?<=[.!?。])\s+", line) if not re.fullmatch(rf"\s*(?:{_MARK})?\s*", s)]


def rows(body):
    """화면에 차례대로 보일 원문. 문장마다 한 줄이고 목록 번호는 그 문장 앞에 둔다."""
    out, mark = [], ""
    for line in body.split("\n"):
        for s in re.split(r"(?<=[.!?。])\s+", line.strip()):
            if re.fullmatch(rf"(?:{_MARK})", s):
                mark = s + " "
            elif s:
                out.append(mark + s)
                mark = ""
    return out


# 위의 _MARK와 아래 셋은 local_ai/text.py와 같아야 한다. 엔진은 앱 없이도 돌아야 해서 따로 두고, 엔진 시험이 두 결과를 견준다
_LABEL = r"\s*[\[<(]?\s*(?:그림|사진|표)\s*\d+(?:[-.]\d+)*\s*[\])>.:]*"
# 이름으로 끝나는 말. 여기에 들지 않으면 할 일을 적은 줄일 수 있어 남긴다("그림 2. 전원 차단", "표 3 초과 시 정지")
_NAME = re.compile(r"(?:(?<!스)위치|자리|모습|모양|구조|구조도|구성|구성품|구성도|배치|배치도|명칭|이름|[앞뒤옆윗밑겉안]면|아랫면|단면|단면도|정면|측면|내부|외부|전경|전체|부분|부위|예|예시|보기|목록|종류|일람|일람표|현황|흐름도|순서도|"
                   r"약도|도면|설계도|사진|그림|표|기준|기준표|규격|치수|명단|연락처|비교|비교표|안내도|평면도|회로도|개요)$")


def josa(word, pair):
    """앞말의 받침에 맞춘 조사를 붙인다. josa("꼬리표", "으로/로") → "꼬리표로". 숫자와 영어 글자는 읽는 소리로 가린다. game.js 의 josa 와 같다."""
    closed, open_ = pair.split("/")
    c = (re.findall(r"[가-힣A-Za-z0-9]", str(word)) or [""])[-1]
    end = (ord(c) - 0xAC00) % 28 if c >= "가" else 21 if c == "0" else 8 if c and c in "178lrLR" else 16 if c and c in "36mnMN" else 0
    return f"{word}{closed if end and not (end == 8 and open_ == '로') else open_}"


def caption(line):
    """"그림 1. 필터의 앞면"처럼 그림이나 표의 이름만 적힌 줄인지. 가릴 수 없는 줄은 이름이 아니라고 보고 남긴다."""
    m = re.match(_LABEL, line)
    if not m or re.match(r"[가-힣]", line[m.end():]) and line[m.end() - 1].isdigit():  # "그림 1의", "표 2개를"
        return False
    rest = re.sub(r"\([^)]*\)\s*$|[^가-힣A-Za-z0-9)]+$", "", line[m.end():]).strip()
    return not rest or bool(_NAME.search(rest)) and not re.search(r"[.!?。]\s|초과|이상|이하|미만|(?<![가-힣])시(?![가-힣])|[을를] |[가-힣](?:면|때|고) ", rest)


def sentences(body):
    """근거로 쓸 문장. 그림과 표의 이름만 적힌 줄은 뺀다. local_ai/text.py 의 sentences 와 같은 결과여야 한다."""
    return [s.strip() for line in body.split("\n") if not caption(line) for s in re.split(r"(?<=[.!?。])\s+", line) if not re.fullmatch(rf"\s*(\d+\.|{_MARK})?\s*|{_LABEL}\s*", s)]


def listed(body):
    """정리 화면에서 빠짐을 살필 문장. 그림이나 표의 이름으로 보고 뺀 줄도 할 일을 적은 것일 수 있어 모두 넣는다. ‘그림 1.’처럼 번호뿐인 것만 뺀다."""
    return [s for s in units(body) if not re.fullmatch(rf"{_LABEL}\s*", s)]


def named(sentence, body):
    """그림이나 표의 이름으로 보고 근거 후보에서 뺀 줄인가."""
    return sentence not in sentences(body)


def holds(sentence, body):
    """본문에 똑같은 문장이 있는가. 글자만 찾으면 ‘15분 기다립니다’ 안의 ‘5분 기다립니다’를 그대로라고 잘못 본다."""
    mine = units(sentence)
    return bool(mine) and set(mine) <= set(units(body))


def pieces(body):
    """두 판을 견줄 조각. 문장, 목록 번호, 표의 줄을 놓인 순서대로 모두 넣는다. 줄이 이어지거나 끊긴 것과 겹친 띄어쓰기만 무시한다."""
    return [" ".join(s.split()) for line in body.split("\n") for s in re.split(r"(?<=[.!?。])\s+", line) if s.strip()]


# 문서 정보만 적힌 줄. 문서 번호, 판 번호, 날짜. 줄 전체가 이 모양일 때만이고, 할 일이 한 낱말이라도 섞이면 본문으로 본다
_DAY = r"\d{2,4}\s*[./년-]\s*\d{1,2}\s*(?:[./월-]\s*(?:\d{1,2}\s*[.일]?)?)?"
_REV = r"(?:제\s*)?v?\d+(?:\.\d+)*\s*(?:판|차)?"
_INFO = (rf"(?:(?:문서|관리|양식|서식|매뉴얼|지침서?|규정|표준)\s*(?:번호|코드)|document\s+no\.?|doc\.?\s*no\.?)\s*[:：|]?\s*[A-Za-z가-힣]{{0,10}}[-_ ]?\d[0-9A-Za-z._-]*"
         rf"|(?:(?:개정|문서|매뉴얼)\s*)?(?:판\s*번호|차수|버전|판)\s*[:：|]?\s*{_REV}|개정\s*번호\s*[:：|]?\s*{_REV}|(?:rev(?:ision)?|ver(?:sion)?)\.?\s*[:：|]?\s*{_REV}"
         rf"|(?:(?:최초|최종|최근)\s*)?(?:제정|개정|작성|수정|시행|승인|발행|배포|등록)\s*(?:일자|날짜|연월일|일)\s*[:：|]?\s*{_DAY}")
_INFO_LINE = re.compile(rf"\W*(?:{_INFO})(?:[\s,/|·]+(?:{_INFO}))*\W*", re.I)
_INFO_TOP = re.compile(rf"\W*(?:날짜\s*[:：]?\s*)?(?:{_DAY}|제\s*\d+\s*판|v\s*\d+(?:\.\d+)*)\W*", re.I)       # 첫 제목 앞에서만 문서 정보로 본다
_INFO_TAIL = re.compile(rf"[\s,(\[-]+(?:(?:v|ver\.?|rev\.?|버전|개정|제)\s*\d+(?:\.\d+)*\s*(?:판|차)?|\d+(?:\.\d+)*\s*(?:판|차)|{_DAY})[)\]]*$", re.I)


def matter(body, top=False):
    """판끼리 견줄 글. 문서 번호, 판 번호, 날짜만 적힌 줄을 뺀다. 가릴 수 없는 줄은 남겨 바뀐 것으로 본다."""
    return "\n".join(s for s in body.split("\n") if not (_INFO_LINE.fullmatch(s) or top and _INFO_TOP.fullmatch(s)))


def matter_title(title):
    """매뉴얼 제목에서 끝에 붙은 판 번호와 날짜를 뺀 것."""
    while (short := _INFO_TAIL.sub("", title)) != title and short.strip():
        title = short
    return same_key(title)


def gap(old, new, loose=False, top=False):
    """바뀐 곳의 전과 후. 앞뒤 한 조각씩을 함께 보여 준다. 같으면 None. loose 면 띄어쓰기와 문서 정보만 다른 것은 같은 것으로 본다."""
    a, b = (pieces(matter(x, top) if loose else x) for x in (old, new))
    x, y = ([same_key(s) for s in rows] if loose else rows for rows in (a, b))
    if x == y:
        return None
    ops = [x for x in difflib.SequenceMatcher(None, x, y, False).get_opcodes() if x[0] != "equal"]

    def cut(rows, start, end):
        while end < len(rows) - 1 and re.fullmatch(_MARK, rows[end]):      # "3."만 덩그러니 남기지 않고 그 문장까지 보여 준다
            end += 1
        return " ".join(rows[max(0, start - 1):end + 1])
    return cut(a, ops[0][1], ops[-1][2]), cut(b, ops[0][3], ops[-1][4])


# 제목의 번호 모양. 앞의 것이 뒤의 것을 거느린다: 장 > 절 > 조 > 1. > 1.1 > 가.
@lru_cache(20000)
def _style(key):
    for n, unit in enumerate("장절조"):
        if re.match(rf"(제\s*)?\d+\s*{unit}(\W|$)", key):
            return n
    if m := re.match(r"(\d+(?:\.\d+)*)([.)]\s|(?<=\d\.\d)\s)", key):
        return 3 + m[1].count(".")
    return 20 if re.match(r"[가나다라마바사아자차카타파하][.)]\s", key) else None


def frame(sections, key, levels):
    """이 절을 거느린 윗 제목들. # 개수와 번호 모양으로 가리고, 아래에 글이 없는 제목은 뒤따르는 절들의 묶음 이름으로 본다."""
    def above(x, y):
        a, b = levels.get(x), levels.get(y)
        if a and b and a != b:
            return a < b
        a, b = _style(x), _style(y)
        return a is not None and b is not None and a < b
    keys, out, now, grouped = list(sections), [], key, False
    for i in range(keys.index(key) - 1, -1, -1):
        x, alike = keys[i], _style(keys[i]) is not None and _style(keys[i]) == _style(now)
        group = not sections[x] and not above(x, keys[i + 1]) and not alike and not above(now, x) and (not grouped or keys[i + 1] == now)
        if above(x, now) or group:
            out.append(x)
            now, grouped = x, grouped or group
    return out[::-1]


_NOT = r"않|금지|금합니다|금한다|말 것|말아야|마십시오|마세요|마시오|안 됩니다|안 된다|안 되는|안 됨|하면 안|못 합니다|삼가"
# 줄이 이런 말로 끝나야 이끄는 줄이다. ‘지키지 않으면 위험합니다’는 하라는 말이다
_STOP = re.compile(r"((않습니다|않는다|않음|않기|않을 것|않아야 합니다|않아야 한다|금지|금지합니다|금지한다|금지됩니다|금합니다|금한다|말 것|말아야 합니다|말아야 한다|마십시오|마세요|마시오|안 됩니다|안 된다|안 됨|못 합니다|삼가십시오|삼갑니다)"
                   r"|(않|안 되|안 될|금지|말아야).{0,14}(입니다|이다|행동|일|것|사항|행위|경우|같습니다|같다))\W*$")
_ITEM = re.compile(rf"\s*(?:{_MARK}|[-•·○●□■▪◦▶*※])\s*\S")


def _negative(line):
    """아래 줄들을 하지 말라고 이끄는 줄인가. ‘다음 행동을 하지 않습니다.’, ‘하지 말 것:’"""
    return bool(_STOP.search(line) and (re.search(r"(다음|아래)(의|과|와|에|은|을|는|\s)", line) and not re.search(r"(다음|아래)[^.]{0,20}(순서|방법|절차)[^.]{0,6}대로", line) or re.search(r"[:：]\s*$", line)))


def under(sections):
    """하지 말라고 이끄는 줄이나 제목 아래에 놓인 문장. {절: {문장: 이끄는 말}}. 그 문장만 떼어 읽으면 해야 할 일로 보인다."""
    out = {}
    for key, body in sections.items():
        heads = [k for k in [*frame(sections, key, getattr(sections, "levels", {})), key] if re.search(r"금지|하지 않|하지 말|말아야|안 되는|안 될|해서는 안", k)]
        top = f"[{heads[-1]}]" if heads else ""
        rows, lead, marked, first = {}, top, False, False
        for line in body.split("\n"):
            if _negative(line) and not _ITEM.match(line):
                lead, first = units(line)[-1] if units(line) else line.strip(), True
                continue
            if lead != top:
                item = bool(_ITEM.match(line))
                if first:
                    marked, first = item, False
                elif marked and not item or re.search(r"(다음|아래)(의|과|와|에|은|을|는|\s)|[:：]\s*$", line):       # 목록이 끝났거나 다른 목록이 시작됨
                    lead = top
            if lead:
                rows |= {s: lead for s in units(line) if not re.search(_NOT, s)}
        if rows:
            out[key] = rows
    return out


def lead_of(sentence, body):
    """목록의 한 줄을 이끄는 바로 앞의 목록 아닌 줄. ‘아래는 피해야 할 일입니다’처럼 하지 말라는 말인지 앱이 모를 수 있어, 가리지 않고 근거와 함께 보인다."""
    lead = ""
    for line in body.split("\n"):
        if not line.strip():
            continue
        if not _ITEM.match(line):
            lead = line.strip()
        elif sentence in units(line):
            return lead
    return ""


def barred(f, low):
    """하지 말라는 목록에서 온 항목인가. low 는 under() 의 결과. 이런 항목은 게임, 퀴즈, 영상의 ‘할 일’로 바꾸지 않는다."""
    rows = low.get(f["source_section"], {})
    return any(s in rows or s in rows.values() for s in units(f["sentence"]))


def leads(items, sections):
    """하지 말라는 목록의 항목은 이끄는 문장과 함께 적고 ‘금지’로 둔다. 낱말만 떼어 낸 항목은 뺀다."""
    low, out, done = under(sections), [], set()
    for f in items:
        mine, body = low.get(f["source_section"], {}), units(f["sentence"])
        last = body[-1] if body else ""
        if last not in mine:
            out.append(f)
            continue
        if f["text"] not in (last, f["sentence"]) and f["kind"] in ("part", "tool", "number", "person") or (f["source_section"], last) in done:
            continue
        done.add((f["source_section"], last))
        whole = f"{mine[last]} {last}" if not mine[last].startswith("[") else last
        out.append({**f, "kind": "forbid", "order": None, "sentence": whole, "text": f"{mine[last]} {last}"[:600]})
    return out


def titled(key, sentence):
    """첫 장의 문서 이름이나 날짜로 보이는 줄. 저절로 항목으로 만들지 않고 ‘정리에서 빠짐’으로 보여 준다."""
    return key == "들어가며" and len(sentence) < 40 and not re.search(r"([.!?。:]|[다요오것])$", sentence) and not any(re.search(p, sentence) for _, p in _GUESS)


def split(sections):
    """모델 없이 문장마다 한 항목으로 나눈다. 종류는 낱말로 짐작한 값이라 담당자가 확인한다."""
    out = []
    for key, body in sections.items():
        only = heads.headings(body)                     # 제목으로만 쓰인 줄은 할 일이 아니다. 화면에는 ‘제목’으로 보인다
        for s in sentences(body):
            if titled(key, s) or not units(s) or s in only:
                continue
            kind = next((k for k, p in _GUESS if re.search(p, s)), "rule")
            out.append({"kind": kind, "task": re.sub(r"^[\d.\s)#]+", "", key)[:60], "order": None, "text": s, "source_section": key, "sentence": s})
    return out


def page_of(pages, body, sentence):
    """절 본문에서 문장이 시작하는 쪽. pages 는 [[본문 위치, 쪽], ...]"""
    if sentence not in body and units(sentence):        # 이끄는 문장과 항목을 이어 적은 것
        sentence = units(sentence)[-1]
    m = re.search(r"(?<!\S)" + re.escape(sentence), body)
    at, page = m.start() if m else body.find(sentence), None
    for start, n in pages or []:
        if start <= at:
            page = n
    return page


def tidy(items, sections, pages, old=()):
    """형식을 맞추고 id 와 쪽을 채운다. 같은 절의 같은 문장에서 온 같은 종류 항목은 앞 판의 id 를 이어 쓴다.
    old 는 이 매뉴얼의 앞선 모든 판의 항목. 한 번 쓴 번호는 다른 문장에 다시 붙이지 않는다."""
    ident = lambda f: (f["source_section"], f["sentence"], f["kind"], f["text"])
    known, used = {ident(f): f["id"] for f in old}, set()
    owner = {f["id"]: (f["source_section"], f["sentence"]) for f in old}
    top = max([int(f["id"][1:]) for f in [*old, *items] if re.fullmatch(r"F\d+", str(f.get("id") or ""))] or [0])
    out = []
    for f in items:
        key, sentence = str(f.get("source_section", "")), str(f.get("sentence", "")).strip()
        order = f.get("order")
        new = {"kind": f.get("kind") if f.get("kind") in KINDS else "rule", "task": str(f.get("task") or "").strip()[:80],
               "order": order if type(order) is int and 0 < order < 1000 else None,
               "text": str(f.get("text") or "").strip()[:600], "source_section": key, "sentence": sentence}
        fid = str(f.get("id") or known.get(ident(new)) or "")
        if not re.fullmatch(r"F\d{1,6}", fid) or fid in used or owner.get(fid, (key, sentence)) != (key, sentence):
            top += 1
            fid = f"F{top}"
        used.add(fid)
        out.append({"id": fid, **new, "page": page_of(pages.get(key), sections.get(key, ""), sentence)})
    return out


def problems(items, sections):
    """원문과 글자 그대로 대조한 결과. {항목 id: 이유}"""
    out, whole = {}, {k: set(units(b)) for k, b in sections.items()}
    for f in items:
        body = whole.get(f["source_section"])
        head = re.match(r"\[(.+?)\] ", f["text"])          # leads() 가 붙인 절 제목의 번호는 사람이 적은 수가 아니다
        extra = strange_amounts(f["text"][head.end():] if head and head[1] in sections else f["text"], f["sentence"])
        if body is None:
            out[f["id"]] = "매뉴얼에 없는 절입니다."
        elif not f["text"]:
            out[f["id"]] = "내용이 비어 있습니다."
        elif not (mine := units(f["sentence"])) or not set(mine) <= body:
            out[f["id"]] = "근거 문장이 매뉴얼 원문과 글자가 다릅니다."
        elif extra:
            out[f["id"]] = f"근거 문장과 다른 수치입니다(부호와 단위도 맞아야 합니다): {', '.join(extra)}"
    return out


def carry_over(old_items, old_sections, sections):
    """새 판에 원문이 그대로 남은 항목과, 다시 정리해야 할 절."""
    whole = {k: set(units(b)) for k, b in sections.items()}
    kept = [f for f in old_items if (mine := units(f["sentence"])) and set(mine) <= whole.get(f["source_section"], set())]
    return kept, {k: b for k, b in sections.items() if old_sections.get(k) != b}


def edited(items, sections):
    """사람이 고친 문장에서 나온 항목 모두. 한 문장에서 나온 항목은 함께 지킨다."""
    mine = {(f["source_section"], f["sentence"]) for f in items if f.get("own")}
    return [f for f in items if (f["source_section"], f["sentence"]) in mine and f["source_section"] in sections]


def rewrites(old, items, sections):
    """앞 판에서 사람이 고쳐 쓴 글 가운데 원문이 바뀌어 새로 정리된 것. {새 항목 id: 앞 판의 문장과 글}"""
    here = {k: set(units(b)) for k, b in sections.items()}
    now, out = {(f["source_section"], f["sentence"]) for f in old}, {}
    fresh = [f for f in items if (f["source_section"], f["sentence"]) not in now]
    for f in old:
        if f.get("own") and not set(units(f["sentence"])) <= here.get(f["source_section"], set()) and (new := closest(f["sentence"], fresh)):
            out.setdefault(new["id"], {"sentence": f["sentence"], "text": f["text"]})
    return out


def uncovered(items, sections):
    """어느 항목에도 쓰이지 않은 원문 문장. 정리에서 빠진 것이 없는지 담당자가 본다."""
    taken = {}
    for f in items:
        taken.setdefault(f["source_section"], set()).update(units(f["sentence"]))
    return [{"section": k, "sentence": s, "name": named(s, b)} for k, b in sections.items() for s in listed(b) if s not in taken.get(k, ())]


@lru_cache(8192)
def _tokens(text):
    """낱말과 기호. 문장을 끝내거나 묶는 부호는 빼되, 숫자 사이의 점과 쉼표, 부호와 단위 기호는 남긴다."""
    text = re.sub(r"^[-•·○●□■▪◦▶◆*※]\s+", "", shape(text))
    text = re.sub(r"(?<![0-9])[.,:;!?。·…]|[.,:;!?。·…](?![0-9])|[\"'()\[\]「」『』]", " ", text)
    return tuple(re.findall(r"[0-9A-Za-z가-힣]+|[^\s0-9A-Za-z가-힣]", text))


def within(text, line):
    """text 가 line 안에 낱말째 그대로 있는가. 띄어쓰기와 문장 부호는 보지 않되 ‘5분’을 ‘15분’이나 ‘3.5분’, ‘-5분’ 안에서 찾지는 않는다."""
    a, b = _tokens(text), _tokens(line)
    mark = lambda i: 0 <= i < len(b) and not re.match(r"[0-9A-Za-z가-힣]", b[i])
    return bool(a) and any(b[i:i + len(a)] == a and not (a[0][0].isdigit() and mark(i - 1)) and not (a[-1][-1].isdigit() and mark(i + len(a)))
                           for i in range(len(b) - len(a) + 1))


def whole(sentence):
    """글 안에서 이 문장을 찾는 식. ‘15분’, ‘3.5분’, ‘-5분’ 안의 ‘5분’은 다른 말이다."""
    return re.compile((r"(?<![0-9A-Za-z가-힣.,:/~±+−–<>≤≥-])" if sentence[:1].isdigit() else r"(?<![0-9A-Za-z가-힣])") + re.escape(sentence))


def pairs(text):
    return {w[i:i + 2] for w in re.findall(r"[가-힣A-Za-z0-9]+", text.lower()) for i in range(len(w) - 1)}


def closest(sentence, items, least=.3):
    """바뀐 문장과 가장 비슷한 새 항목. 비슷한 것이 없으면 None"""
    mine = pairs(sentence)
    best = max(items, key=lambda f: (len(mine & pairs(f["sentence"])), f["sentence"] == sentence), default=None)
    return best if best and len(mine & pairs(best["sentence"])) >= max(2, len(mine) * least) else None


_HURT = re.compile(r"응급|비상|사고|위급|위험해|살려|다쳤|다친|다쳐|다치|부상|베였|베이|베임|베인|베면|베었|베거나|데었|데였|데임|화상|찔렸|찔려|끼었|끼였|끼임|잘렸|절단|감전|쓰러|기절|의식|숨을|숨이|호흡|질식|삼켰|삼킨|마셨|들이마|튀었|튀어|튄|묻었|묻은|묻음|묻으|쏟|"
                   r"흘렸|흘렀|흘러나|엎질|엎었|누출|유출|새는|새요|새고|새면|새어|샌다|샜|넘쳤|넘친|가스|불났|불이 [났나붙]|불붙|화재|연기|폭발|터졌|피나|피가|부러|골절|삐었|넘어졌|미끄러졌|물렸|물에 빠|떨어졌|추락|깔렸|부딪|아파|아프|어지러|어지럽|숨쉬|숨 쉬|토했|토할|토하|메스꺼|울렁|가렵|두드러기|발진|반응이 없|반응을 안|안 일어나|못 일어나|정신을|정신이|움직이지 (?:않|못)|타는 냄새|탄내|스파크|불꽃이 튀|구토|경련|발작|중독|대피|119|눈에 (?:들어|튀|묻)|따가|부었")
_AID = re.compile(r"응급|비상|사고|다쳤|다치|부상|누출|유출|새거나|새면|튀었|튀면|튀거나|묻으면|묻었|들어가면|화재|불이 [나났]|감전|쓰러|대피|119|병원")


# 위에 없는 일과 느낌. 사고를 모두 적을 수는 없으므로 아래의 몸, 사람 규칙과 늘 보이는 ‘다쳤거나 위험해요’ 단추가 함께 받친다
_MORE_HURT = re.compile(r"떨어[졌짐]|뒤집어[썼쓴]|스며|찔[렸림려]|굴[렀러]|구름$|추락|기침|눈물|열이 (?:펄펄|나|높|안)|젖었|넘어[갔졌]|엎[어질]|쏟|새(?:요|고 있|어 나)|불꽃|스파크|타는 냄새|(?:안에|속에|밑에) 사람|사람[이가]? (?:안에|속에|밑에)|흘린|흘려|흐르고|흘러|묻어|들어[갔간]|드러[갔간]|먹었|먹어 ?버|먹은|마심|마신|삼킴|갇[혔힌힘혀]|감각|저리|저려|마비|찌릿|짜릿|따끔|화끈|쓰라|쓰려|욱신|얼얼|시큰|물집|부어올|부풀|붓고|벗겨|찢[어겼]|긁[혔힌힘]|찍[혔힌힘]|박[혔힌힘]|까졌|멍들|접질|삐끗|삔 |쏘[였인임]|치[였인임]|찧|빨려|감[겼김]|깔[린림려]|덮[쳤친침]|떨어트[렸려]|떨어뜨[렸려]|굴러|무너|불똥|불길|불티|펑|쾅|멍하|식은땀|비틀|휘청|창백|답답|메슥|어질|현기증|몽롱|졸도|오한|떨려|떨고|쥐가 나|힘이 (?:안|없|빠)|힘들어요|도와|구해 ?주|위험(?:해|한 것)|못 (?:나[오와]|일어|움직|걷|걸|빠져|내려|빼|뜨|숨)|안 (?:떠|움직|깨|멈[추춰])|(?:연락|대답|말)[이을]? (?:안|없|못)")
# 몸의 부위. ‘손잡이’, ‘눈금’, ‘손으로 옮기다’처럼 몸 이야기가 아닌 말은 뺀다
_BODY = re.compile(r"(?<![가-힣])(?:양 ?|왼 ?|오른 ?)?(?:손(?=[이에을은도가 ]|$)|눈(?=[이에을은도앞알 ]|$)|귀(?=[가에를는도 ]|$)|코(?=[가에를는도 ]|$)|입(?=[이에을은도 ]|$)|목(?=[이에을은도 ]|$)|팔(?=[이에을은도 ]|$)|발(?=[이에을은도 ]|$)|등(?=[이에을은 ])|배(?=가 )|이(?=가 )|살(?=[이에을 ])|몸|혀|턱|뼈|머리(?=[가에를는 ])|다리|허리|어깨|가슴|심장|무릎|얼굴|이마|입술|피부|살갗|눈동자|눈꺼풀)|손(?:가락|목|등|바닥|톱|끝|까락)|발(?:가락|목|등|바닥|톱|뒤꿈치)|팔(?:뚝|꿈치|목)|허벅지|종아리|갈비|목구멍|옆구리|관절")
# 몸을 말해도 평소에 지킬 일을 묻는 말
_CALM = re.compile(r"씻|소독|장갑|보안경|보호|마스크|귀마개|안전화|안전모|토시|묶|머리(?:망|카락)|모자|높이|길이|크기|치수|넣어도|대도|올려도|손 ?대|비누|크림|언제|몇 ")
_PERSON = re.compile(r"(?:사람|분|동료|직원|작업자|신입|선배|후배|친구|기사|손님|누가|누군가)[^?]{0,14}(?:밑에|깔|갇|안에서 (?:안|못)|이상|못 [가-힣]+[고어요]|안 (?:나|깨|일|움)|쓰러|누[웠워]|주저|떨|맞[았은]|걸렸|빠[졌진]|붙[었은])")


def risky(sentence):
    """안전에 가까운 문장인가. 빠진 문장을 보여 줄 때 앞에 놓는 데만 쓴다."""
    return _HURT.search(sentence) or _AID.search(sentence) or re.search(r"증상|신고|보건실|의무실|지 (?:않|말|마)|금지|절대|반드시|꼭 |때만|만 (?:한다|합니다|연다|엽니다|쓴다|씁니다)|먼저|확인|끄|끕|차단|잠그|잠급|장갑|보안경|보호|마스크|안전|위험|주의|이상이면|넘으면|이하", sentence)


def hurt(question):
    """다쳤거나 위험하다는 말이 든 물음. 넓게 잡는다. 아닌데 급한 안내가 나오는 것보다 급한데 나오지 않는 것이 위험하다.

    몸의 부위나 사람의 상태를 말하는데 급한지 가릴 수 없으면 급한 것으로 본다."""
    return bool(_HURT.search(question) or _MORE_HURT.search(question) or _PERSON.search(question) or _BODY.search(question) and not _CALM.search(question))


# 절 제목에 있으면 사고나 뜻밖의 일을 다룬 절로 보는 말
_TROUBLE = re.compile(r"흘[렸리린림]|흘러|엎질|엎[었어]|쏟|누출|유출|누수|누전|샜|새[는면] |샐 때|정전(?!기)|단전|전기가 (?:나가|나갔|끊)|화재|불이? ?[났난나붙]|경보|고장|이상이 |이상한|[이가] 넘[었는]|를 넘[었는]|터[졌지진]|갇[혔히힌힘]|끼[었이인임]|끼였|말려 ?들|넘어[졌지]|쓰러|추락|떨어졌|다[쳤치친]|베[였이인]|데[었이인]|찔[렸리린]|감전|폭발|질식|중독|대피|삼켰|마셨|튀었")


def aid(sections):
    """응급 절로 보이는 절의 이름. 담당자가 확정할 때 미리 표시해 두는 것일 뿐이다."""
    return [k for k, b in sections.items() if _AID.search(k) or _TROUBLE.search(k) or hurt(k) or _AID.search(b)]


def unsure(sections):
    """때를 적은 제목인데 응급 절로 짐작하지 못한 절. 낱말 목록에 없어 놓친 것일 수 있어 화면에서 봐 달라고 한다."""
    return [k for k in sections if re.search(r"(?:때|경우|직후|다음|뒤|후|면|날)$", k.strip()) and k not in aid({k: sections[k]})]


def search(question, passages, limit=5):
    """모델 없는 글자 검색. 물음과 겹치는 두 글자 묶음이 드문 것일수록 높게 친다."""
    ask = pairs(re.sub(r"(인가요|하나요|되나요|나요|까요|어떻게|무엇|뭐|언제|어디|누구|얼마나|해야|해요|하면|할 때|은|는|이|가|을|를)(?=\s|\?|$)", " ", question))
    more = set(re.findall(r"(?<![가-힣A-Za-z0-9])[가-힣][은는이가을를](?=\s|\?|$)", question)) - ask       # ‘문을’처럼 한 글자 낱말은 조사를 떼면 남지 않으므로, 맞을 때만 더 쳐 준다
    rows = [(i, s, pairs(f"{p['section']} {s}")) for i, p in enumerate(passages) for s in sentences(p["body"])]
    seen = {g: sum(g in r[2] for r in rows) for g in ask | more}
    known = {g: 1 / (1 + n) ** .5 for g, n in seen.items() if n}
    out = []
    for i, s, grams in rows:
        hit = (ask | more) & grams
        score = sum(known[g] for g in hit) / (sum(known.get(g, .7) for g in ask) or 1)
        if hit and len(hit) >= min(2, len(ask)) and score >= .22:      # 낱말 하나뿐인 물음은 하나만 맞아도 된다
            out.append({"index": i, "sentence": s, "score": round(score, 3)})
    return sorted(out, key=lambda x: -x["score"])[:limit]
