"""값과 한계를 읽는다. "1리터보다 적게 흘리면", "30도를 넘기지 않는다"의 방향을 코드가 정하므로 모델의 짐작에 기대지 않는다.

찾기에서는 질문의 값과 매뉴얼의 조건을 견주고, 퀴즈와 게임에서는 매뉴얼을 지키는 값이 오답이 되지 않게 한다.
"""
import math
import re
from dataclasses import dataclass

INF = float("inf")
_UNITS = {  # 이름: (종류, 기준 단위로 바꾸는 배수)
    **dict.fromkeys(("초",), ("시간", 1)), **dict.fromkeys(("분",), ("시간", 60)), **dict.fromkeys(("시간",), ("시간", 3600)),
    **dict.fromkeys(("일",), ("시간", 86400)), **dict.fromkeys(("주일", "주"), ("시간", 604800)), **dict.fromkeys(("개월", "달"), ("시간", 2592000)), "년": ("시간", 31536000),
    **dict.fromkeys(("ml", "mL", "ML", "cc", "씨씨", "밀리리터"), ("부피", 1)), **dict.fromkeys(("리터", "L", "l", "ℓ"), ("부피", 1000)),
    **dict.fromkeys(("mg", "밀리그램"), ("무게", .001)), **dict.fromkeys(("kg", "KG", "Kg", "킬로그램", "킬로", "키로"), ("무게", 1000)),
    **dict.fromkeys(("g", "그램", "그람"), ("무게", 1)), **dict.fromkeys(("톤", "t"), ("무게", 1e6)),
    **dict.fromkeys(("mm", "㎜", "밀리미터", "밀리", "미리"), ("길이", 1)), **dict.fromkeys(("cm", "㎝", "센티미터", "센티", "센치"), ("길이", 10)),
    **dict.fromkeys(("km", "킬로미터"), ("길이", 1e6)), **dict.fromkeys(("m", "미터"), ("길이", 1000)),
    **dict.fromkeys(("℃", "°C", "도"), ("온도", 1)), **dict.fromkeys(("℉", "°F"), ("화씨", 1)),
    **dict.fromkeys(("%", "％", "퍼센트", "프로"), ("비율", 1)), **dict.fromkeys(("명", "사람"), ("사람", 1)), **dict.fromkeys(("번", "회", "차례"), ("횟수", 1)), "시": ("시각", 1),
    **{u: (u, 1) for u in ("개", "장", "칸", "단", "통", "병", "상자", "바구니", "층", "대", "줄", "컵", "포대", "포", "권", "쪽", "단계", "배", "자루", "묶음", "벌", "켤레", "방울",
                           "N·m", "Nm", "kgf", "MPa", "kPa", "bar", "psi", "kW", "W", "kV", "V", "mA", "A", "Hz", "rpm", "dB", "ppm")}}
_UNIT = "|".join(sorted(map(re.escape, _UNITS), key=len, reverse=True))
_NATIVE = {"한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "서너": 3, "네": 4, "넷": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10, "열두": 12, "스무": 20}
_DAYS = {"하루": 1, "이틀": 2, "사흘": 3, "나흘": 4, "닷새": 5, "엿새": 6, "이레": 7, "열흘": 10, "보름": 15}
_SINO = {c: n for n, c in enumerate("일이삼사오육칠팔구", 1)}
_SIGN = r"(?:(?<![0-9A-Za-z가-힣%℃])[-−–]\s?|영하\s?|마이너스\s?)?"
_NUM = r"\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_VALUE = re.compile(
    rf"(?P<sign>{_SIGN})(?<![\d.,])(?P<num>{_NUM})(?![.,]?\d)\s?(?P<unit>{_UNIT})?(?P<half> 반(?![가-힣]))?"
    rf"|(?<![가-힣])(?!반 ?(?:장|대|단|번|개월))(?P<word>{'|'.join(sorted(_NATIVE, key=len, reverse=True))}|반|몇십|[이삼사오육칠팔구]?십[일이삼사오육칠팔구]?) ?(?P<unit2>시간|초|분|달|주일|일|리터|미터|킬로|키로|센티|센치|퍼센트|프로|도|번|명|사람|개|장|칸|단|통|병|상자|바구니|층|대|줄|컵|포대|차례|벌|켤레|자루)(?P<half2> 반(?![가-힣]))?(?![가-힣]*(?:적|구멍))"
    rf"|(?<![가-힣])(?P<day>{'|'.join(_DAYS)})(?![가-힣]{{2}}(?:하|살))")


@dataclass(frozen=True)
class Value:
    amount: float  # 기준 단위로 바꾼 값
    kind: str      # "시간", "부피" ... 단위가 없으면 빈 글
    start: int
    end: int
    raw: float     # 적힌 숫자
    scale: float
    digits: tuple = ()  # 숫자 글자의 자리. 말로 적은 수는 비어 있다


def values(text):
    out = []
    for m in _VALUE.finditer(text):
        if m["day"]:
            out.append(Value(_DAYS[m["day"]] * 86400, "시간", m.start(), m.end(), _DAYS[m["day"]], 86400))
            continue
        unit = m["unit"] or m["unit2"] or ""
        # "5m"의 m 뒤에 영어가 이어지거나, "3일"이 아니라 "3일차"처럼 낱말이 이어지면 단위가 아니다
        if unit and re.match(r"[A-Za-z]", text[m.end():]) and re.search(r"[A-Za-z]$", unit):
            unit = ""
        kind, scale = _UNITS.get(unit, ("", 1))
        if unit and (per := re.match(r"\s?/\s?(?:[A-Za-z㎡㎥²³]+\d?|시간|개월|일|회|분|초|명|주|월|년)|[²³](?![\w])", text[m.end():])):
            kind, scale = unit + per[0].replace(" ", ""), 1  # mg/L는 mg와 다른 양이다
        if m["num"]:
            n = float(m["num"].replace(",", "")) * (-1 if m["sign"].strip() else 1)
        elif m["word"] in _NATIVE:
            n = _NATIVE[m["word"]]
        elif m["word"] == "반":
            n = .5
        elif m["word"] == "몇십":
            continue
        else:
            tens, ones = m["word"].split("십")
            n = _SINO.get(tens, 1) * 10 + _SINO.get(ones, 0)
        if unit in ("번", "회") and (n >= 100 or re.search(r"(?:내선|전화|번호|제) ?$", text[:m.start()])):
            kind = "번호"
        elif not unit and m["num"] and n >= 100 and re.match(r"(?:에|로|으로|를|을)? ?(?:신고|전화|부르|부릅|부른|알리|알립|연락)|에 |를 |번", text[m.end():]) or re.search(r"내선 ?$", text[:m.start()]):
            kind = "번호"
        if (m["half"] or m["half2"]) and unit:
            n += .5
        out.append(Value(n * scale, kind, m.start(), m.end(), n, scale, (m.start("num"), m.end("num")) if m["num"] else ()))
    # "2~8도", "10대 1", "18도에서 27도": 앞의 수에 단위가 없으면 뒤의 단위를 함께 쓴다
    for n in range(len(out) - 1):
        a, b = out[n], out[n + 1]
        if not a.kind and b.kind and re.fullmatch(r"\s?[~∼～〜\-–]\s?|\s?(?:에서|부터)\s?", text[a.end:b.start]):
            out[n] = Value(a.raw * b.scale, b.kind, a.start, a.end, a.raw, b.scale, a.digits)
    return out


@dataclass(frozen=True)
class Bound:
    """값의 범위 하나. cond는 언제 하는 일인지를 적은 조건, 아니면 지켜야 할 값이다."""
    low: float
    high: float
    low_in: bool
    high_in: bool
    kind: str
    cond: bool
    only: bool     # "~일 때만": 벗어난 값도 이 문장이 답한다
    value: Value
    word: str      # 방향을 정한 말. 정확히 그 값이면 "="
    either: bool = False  # "~이거나 ~이면"의 하나
    second: Value = None  # "26도에서 28도"의 뒤 값

    def holds(self, amount):
        return (amount > self.low or self.low_in and amount == self.low) and (amount < self.high or self.high_in and amount == self.high)


_LESS = r"(?:적|낮|작|짧|가벼|얇|좁|덜|일찍|가까|미치|못)"
_MORE = r"(?:많|높|크|큰|길|긴|오래|무거|무겁|두꺼|두껍|넓|늦|더|멀|뜨거|깊|세게|빠르|빨리)"
_NOTOVER = r"(?:넘기|넘|초과하|넘겨 [가-힣]+)지 (?:않|마|말|못)|넘(?:으면|기면|어서는|겨서는) 안|안 ?넘"
_COND = re.compile(r"^[^,.]*?(?:[가-힣]면(?! 안)|때(?:는|에는|만|에만)?|경우(?:에는?|에만)?|날(?:에는|에만?))(?=[ ,.]|$)")


def _direction(after, before):
    """(아래 한계인지 위 한계인지, 경계값을 넣는지, 정한 말). 방향이 없으면 None."""
    a = after.lstrip()
    if m := re.match(r"이상|부터|(?:이 |가 )?지(?:나|난)|(?:은 |는 )?(?:넘게|되어야|이 되면|이 되어)", a):
        return ("low", m[0] != "넘게", m[0])
    if m := re.match(r"이하|이내|안에|안으로|안쪽|까지", a):
        return "high", True, m[0]
    if m := re.match(r"미만|(?:이 |가 |도 |에 )?(?:채 |아직 )?(?:안|못) ?(?:되|돼|미치)|(?:에 |을 |를 )?(?:미치지 못|밑돌|모자라)", a):
        return "high", False, m[0]
    if m := re.match(r"초과(?!하지)|(?:을 |를 )?웃돌", a):
        return "low", False, m[0]
    if m := re.match(r"(?:을 |를 |이 |가 )?(?:" + _NOTOVER + ")", a):
        return "high", True, m[0]
    if m := re.match(r"보다 (?:[가-힣]+이 |[가-힣]+가 )?(?:" + _LESS + r")(?:[가-힣]*지 (?P<no>않|마))?", a):
        return ("low", True, m[0]) if m["no"] else ("high", False, m[0])
    if m := re.match(r"보다 (?:[가-힣]+이 |[가-힣]+가 )?(?:" + _MORE + r")(?:[가-힣]*지 (?P<no>않|마))?", a):
        return ("high", True, m[0]) if m["no"] else ("low", False, m[0])
    if m := re.match(r"(?:을 |를 |이 |가 )?(?:훌쩍 )?(?:넘|초과)", a):
        return "low", False, m[0]
    if re.search(r"(?:최소|적어도|못해도)(?: 한)? ?$", before):
        return "low", True, "최소"
    if re.search(r"(?:최대|많아야|길어야|기껏해야)(?: 한)? ?$", before):
        return "high", True, "최대"
    return None


def bounds(sentence):
    """문장에 적힌 값의 범위. 방향을 적은 말이 없으면 그 값 하나만 맞는 범위다."""
    found, out, n = values(sentence), [], 0
    while n < len(found):
        v, end = found[n], found[n].end
        nxt = found[n + 1] if n + 1 < len(found) else None
        between = sentence[v.end:nxt.start] if nxt else ""
        got = _direction(sentence[v.end:nxt.start if nxt else None][:24] + ("" if not nxt else " "), sentence[:v.start])
        low, high, low_in, high_in, word, second = v.amount, v.amount, True, True, "=", None
        if nxt and nxt.kind == v.kind and (re.fullmatch(r"\s?(?:[~∼～〜\-–]|에서|부터|와|과)\s?", between) and (not re.fullmatch(r"\s?[와과]\s?", between) or re.match(r"\s?사이", sentence[nxt.end:]))):
            high, word, end, n, second = nxt.amount, "사이", nxt.end, n + 1, nxt
            low, high = min(low, high), max(low, high)
            if re.match(r"\s?미만", sentence[end:]):
                high_in = False
        elif got:
            side, inside, word = got
            low, high, low_in, high_in = (v.amount, INF, inside, False) if side == "low" else (-INF, v.amount, False, inside)
            # "0.4 이상 1.0 이하"
            if nxt and nxt.kind == v.kind and re.fullmatch(r"\s?(?:이상|초과|이하|미만)(?:에서|이고|,)?\s?", between):
                other = _direction(sentence[nxt.end:][:24], "")
                if other and other[0] != side:
                    end, n, word, second = nxt.end, n + 1, "사이", nxt
                    if other[0] == "high":
                        high, high_in = nxt.amount, other[1]
                    else:
                        low, low_in = nxt.amount, other[1]
        rest = sentence[end:]
        if re.match(r"[^,.]{0,12}지 않아도|[^,.]{0,6}(?:아니어도|안 (?:돼|되어)도)", rest):  # "3일이 지나지 않아도"
            n += 1
            continue
        cond = _COND.match(rest)
        # 조건 앞에 다른 할 일이 끝나 있으면("15분 이상 씻고 바로 ~하면") 조건 속의 값이 아니다
        inside = bool(cond) and not re.search(r"[가-힣](?:고|며|서|뒤|후|다음)(?:에)? ", rest[:cond.end()])
        # "15cm보다 좁은 나무는", "30cm 미만인 나무는", "2m가 넘는 짐을"
        adnominal = bool(re.match(r"\s?(?:이상|이하|미만|초과)(?:인|의|짜리)? (?!사이)[가-힣]+(?:은|는|을|를|이|가|에) |\s?보다 [가-힣]*(?:은|는|운|큰|긴|진) |\s?(?:이|가|을|를)? ?넘는 ", rest)) or bool(re.match(r"(?:짜리|된|인) ", rest))
        if not inside and re.match(r"(?:이 |가 )?지나기 전", rest.lstrip() if word == "=" else sentence[v.end:].lstrip()):  # "24시간이 지나기 전에는 들어가지 않는다": 24시간보다 짧은 때를 가리킨다
            low, high, low_in, high_in = -INF, v.amount, False, False
        # "15분 넘게 머물지 않습니다", "2m 이상 올라가지 않는다": 지켜야 할 쪽은 적힌 쪽의 반대다
        if not (inside or adnominal) and (low == -INF) != (high == INF) and not re.search(_NOTOVER, word) and "지 " not in word:
            clause = re.split(r"[,.]|[가-힣](?:고|며|면|뒤|후) ", rest, maxsplit=1)[0] + " "
            if re.search(r"지 (?:않|말|마)|금지|(?:면|서는) 안 ", clause) and not re.search(r"만 [^,.]*$", clause):
                low, high, low_in, high_in = (-INF, low, False, not low_in) if high == INF else (high, INF, not high_in, False)
        only = inside and bool(re.search(r"만$", cond[0]))
        out.append(Bound(low, high, low_in, high_in, v.kind, inside or adnominal, only, v, word,
                         bool(re.search(r"거나 |또는 ", rest[:cond.end() if cond else 0]) or re.search(r"(?:거나|또는) [^,.]*$", sentence[:v.start])), second))
        if re.match(r"\s?(?:사이)?(?:를|을)? ?(?:벗어나|밖)", rest):
            b = out.pop()
            out += [Bound(-INF, b.low, False, not b.low_in, b.kind, b.cond, b.only, v, "밖", True), Bound(b.high, INF, not b.high_in, False, b.kind, b.cond, b.only, v, "밖", True)]
        n += 1
    return out


# ---- 질문의 값 ----------------------------------------------------------------
# 사람은 "500ml 넘게", "반 리터쯤"처럼 말한다. 값 하나가 아니라 그 말이 가리킬 수 있는 범위로 읽는다.
_BIT = r"(?:조금|좀|약간|살짝|훨씬|훌쩍|한참|많이|아주|더|덜|채|아직|딱|이미|벌써)"
_JOSA = r"(?:을|를|이|가|은|는|도|에|에서|으로|로|까지|까지는|까지도|에도)?"
_UNDER = re.compile(rf"{_JOSA}\s*(?:보다는?\s*)?(?:{_BIT}\s*)*(?:미만|이하|이내|안에|안으로|안쪽|아래|밑|모자라|미달|(?:안|못) ?(?:되|돼|됐|된|될|미치|미쳐|넘)|미치지 (?:못|않)|(?:넘|초과하)지 ?(?:않|못)|넘기 전)|보다는?\s*(?:{_BIT}\s*)*{_LESS}|보다는?\s*(?:(?:조금|좀|약간|살짝|훨씬)\s*)?덜")
_OVER = re.compile(rf"{_JOSA}\s*(?:보다는?\s*)?(?:{_BIT}\s*)*(?:넘(?!어[지졌진]|쳤|치|친)|초과|이상(?![하해한])|웃도|웃돌|위로|지났|지나)|보다는?\s*(?:{_BIT}\s*)*{_MORE}|보다는?\s*(?:(?:조금|좀|약간|살짝|훨씬)\s*)?(?:더|많이)")
_ABOUT = re.compile(rf"{_JOSA}\s*(?:정도|쯤|가량|남짓|안팎|내외|언저리|즈음|무렵|가까|근처|전후|좌우|육박|거의|{_BIT}|보다|만큼|인가|될|되나|안 |못 |[가-힣]+(?:게|히) )")
_BEFORE = re.compile(r"(?:거의|대략|약|한|얼추|대충|어림|아마|간신히|겨우|얼마|근)\s*$")
_POURED = re.compile(r"쏟|흘|엎|새는|샜|샌|붓|부었|부어|따랐|마셨|액|리터")
_UNSURE = re.compile(r"모르|같(?:아|은|기|습|네|음|애)|는지|은지|인지|(?:을|될|일|할)까|나\?|아마|글쎄|확실|애매|헷갈|대충|어림")


def asked(question):
    """질문의 값이 가리킬 수 있는 범위 {종류: (아래, 위)}. 기준과 같은 값은 어느 쪽인지 정하지 않도록 조금 넓게 잡는다."""
    found, out = values(question), {}
    if _POURED.search(question):  # "500밀리 쏟았어요"의 밀리는 길이가 아니라 밀리리터다
        ml = _UNITS["밀리리터"]
        found = [Value(v.raw * ml[1], ml[0], v.start, v.end, v.raw, ml[1], v.digits) if re.search(r"(?:밀리|미리)$", question[v.start:v.end]) else v for v in found]
    unsure = bool(_UNSURE.search(question))
    for n, v in enumerate(found):
        after = question[v.end:found[n + 1].start if n + 1 < len(found) else None]
        before = question[found[n - 1].end if n else 0:v.start]
        hair = max(abs(v.amount), 1) * 1e-6
        wide = max(abs(v.amount) * .3, 5 if v.kind == "온도" else hair)
        under = _UNDER.match(after) or re.search(r"(?:최대|많아야|길어야|기껏해야)\s*$", before)
        over = not under and (_OVER.match(after) or re.search(r"(?:최소|적어도|못해도)\s*$", before))
        if under or over:
            strict = not re.search(r"이하|이내|안에|안으로|안쪽|이상|(?:안|못) ?넘|지 ?(?:않|못)|최|적어도|못해도|아야|해야|지나|지났", (under or over)[0])
            edge = wide if unsure else 0 if strict else hair
            low, high = (-INF, v.amount + edge) if under else (v.amount - edge, INF)
            edge or (low := low if under else math.nextafter(low, INF), high := math.nextafter(high, -INF) if under else high)
        else:
            edge = wide if unsure or _ABOUT.match(after) or _BEFORE.search(before) else hair
            low, high = v.amount - edge, v.amount + edge
        a, b = out.get(v.kind, (low, high))
        out[v.kind] = min(a, low), max(b, high)
    return out


def fits(question, sentence):
    """질문의 값이 문장의 조건에 드는지. 견줄 값이나 조건이 없거나, 값이 기준에 걸쳐 가릴 수 없으면 None."""
    told, verdicts = asked(question), []
    for b in bounds(sentence):
        if not b.cond or b.kind not in told or b.word == "=" and b.kind in ("횟수", "사람", "", "시각"):
            continue
        low, high = told[b.kind]
        inside, apart = b.holds(low) and b.holds(high) or low == b.low == -INF and b.holds(high) or high == b.high == INF and b.holds(low), high < b.low or low > b.high or high == b.low and not b.low_in or low == b.high and not b.high_in
        if b.word == "=":
            inside = not apart
        verdicts.append((True if inside else False if apart else None, b.either, b.only))
    if not verdicts:
        return None
    if any(only for *_, only in verdicts):
        return True
    all_, any_ = [ok for ok, e, _ in verdicts if not e], [ok for ok, e, _ in verdicts if e]
    if any_:
        all_.append(True if True in any_ else None if None in any_ else False)
    return False if False in all_ else None if None in all_ else True


def conditions(sentence):
    """조건으로 쓰인 범위만."""
    return [b for b in bounds(sentence) if b.cond and b.word != "="]


# ---- 바꾸면 안 되는 자리 --------------------------------------------------------
# "거꾸로 돌리지 말고"의 "거꾸로"를 "똑바로"로 바꾼 글을 틀렸다고 하면, 똑바로 돌려도 된다고 배운다. 매뉴얼에 없는 허락이다.

_FORBID = re.compile(r"지 ?(?:않(?!으면|았으면|아도|도록|게|은|을|는(?!다))|말(?!아도)|마(?=[세십시라]|$)|못(?!하면|했으면|하게|하도록|한 (?!다)))|말고(?= )|금지|금하|금한|금합|(?:면|서는|선) ?안 ?(?:된|됩|돼|되|됨)|수 없|못 (?:한다|합니다|함)|삼가|삼갑|삼간|말 것|아니라(?= )")
_IF = re.compile(r"(?:(?<![표화측단정])[가-힣]면(?! ?안)| 때(?:는|만|에만|에는|까지)?|경우(?:에는?|에만|만)?|동안(?:에는?|은)?| 날(?:에는?|에만)?)(?=[ ,])")
_CLAUSE = re.compile(r"(?:(?<![창냉재경보광])[고며]|[뒤후]에?|,) ")


def forbidden(sentence):
    """금지하는 구절이 끝나는 자리. 없으면 0. 그 앞의 말은 무엇을 금지하는지, 언제 금지하는지를 정하므로 하나도 바꾸지 않는다."""
    return max((m.end() for m in _FORBID.finditer(sentence)), default=0)


def whens(sentence):
    """[(시작, 끝)]. 언제 하는 일인지 적은 구절. "빨간 불이 켜지면 멈춘다"의 불빛을 바꾸면 노란 불에는 안 멈춰도 된다고 배운다."""
    return [(max((c.end() for c in _CLAUSE.finditer(sentence, 0, m.start())), default=0), m.end()) for m in _IF.finditer(sentence)]


# ---- 어긋난 값 만들기 ----------------------------------------------------------

# 오래 하거나 멀리 둘수록 더 잘 지키는 일. 방향을 적지 않았어도 더 큰 값을 틀렸다고 할 수 없다
_MORE_IS_FINE = re.compile(r"씻|헹구|헹굽|환기|식히|식힙|식힌|기다리|기다립|기다린|말리|말립|말린|쉬|쉽니|쉰다|떨어|띄우|띄워|띄운|물러|누르|누릅|담급|함께|같이|마다 |미리|전에|전까지")


def _nice(x):
    """5, 10, 20, 50처럼 알아보기 쉬운 크기로 내린다."""
    if x <= 0:
        return 0
    unit = 10 ** math.floor(math.log10(x) + 1e-9)
    return next(k * unit for k in (5, 2, 1) if k * unit <= x * (1 + 1e-9))


def _show(value, v, text):
    """적힌 모양(소수 자리, 쉼표, 부호)에 맞춘 글자."""
    old = text[v.digits[0]:v.digits[1]]
    places = len(old.split(".")[1]) if "." in old else 0
    out = f"{abs(value):,.{places}f}" if "," in old else f"{abs(value):.{places}f}"
    return out


def wrong_values(sentence, others=()):
    """값 하나만 매뉴얼에 어긋나게 바꾼 문장과 까닭 [(글, 까닭)]. 지키는 값이 섞이지 않는다고 증명할 수 있는 것만 낸다.

    others는 함께 적힌 예외나 다른 조건이다. 거기서 허용한 값은 쓰지 않는다.
    """
    from .flip import topic
    allowed, about = [b for s in others for b in bounds(s)], topic(sentence)
    closed = max(forbidden(sentence), 0 if re.search(r"\d\s?[가-힣A-Za-z%℃]{1,4}[은는]$", about) else len(about))  # "5kg 상자는"의 5kg은 어느 상자인지를 정한다
    for b in bounds(sentence):
        v = b.value
        if v.start < closed:
            continue
        if re.match(r"\s?(?:에|마다|당)(?: |$)", sentence[v.end:]) and any(x.start > v.end for x in values(sentence)):
            continue  # "1분에 3미터 이하", "30분에 한 번": 앞의 수가 커지면 더 천천히 하는 일이라 매뉴얼을 지킬 수 있다
        if b.low == -INF and re.search(r"(?:아래|아래로|밑|밑으로|위|위로|앞|뒤|옆|안쪽|바깥쪽|안으로|남기고|비우고)\s*$", sentence[:v.start]):
            continue  # "표시선 아래 1센티미터까지만": 2센티미터 아래도 표시선을 넘지 않으므로 틀렸다고 할 수 없다
        if b.cond or not v.digits or b.kind in ("번호", "시각") or v.raw == 0 or re.search(r"그림|사진|표 ?$|[A-Za-z]$|제 ?$", sentence[:v.start]):
            continue
        around = sentence[max(0, v.start - 12):v.start] + "|" + sentence[v.end:v.end + 18]
        per = b.kind in ("횟수",) and re.search(r"하루|매일|매주|매달|날마다|마다|한 달|일주일", sentence[:v.start])
        size, decimals = abs(v.raw), "." in sentence[v.digits[0]:v.digits[1]]
        step = _nice(size / 2) if size >= 2 or decimals else 1
        if not decimals:
            step = max(1, round(step))
        if b.kind == "비율":
            step = min(step, 10)
        up, down = [v.raw + step * k for k in (1, 2, 3)], [v.raw - step * k for k in (1, 2, 3)]
        if v.raw > 0:
            down = [x for x in down if x > 0]
            if not down and size > 1:
                down = [size / 2 if decimals else size // 2]
        if b.kind == "비율":
            up = [x for x in up if x <= 100]
        if b.second:  # 범위는 통째로 옮긴다
            w = b.second
            if not w.digits or v.raw * w.raw < 0:
                continue
            gap = max(abs(w.raw - v.raw), 10 ** -(len(sentence[v.digits[0]:v.digits[1]].split(".")[1]) if decimals else 0))
            pairs = [(v.raw + k * gap, w.raw + k * gap) for k in (2, 3, -2, 4)]
            rows = [(p, q) for p, q in pairs if p * v.raw > 0 and q * w.raw > 0 and not (b.kind == "비율" and max(p, q) > 100)
                    and not any(a.kind == b.kind and not a.cond and a.low <= q * w.scale and p * v.scale <= a.high for a in allowed)]
            made = [(sentence[:v.digits[0]] + _show(p, v, sentence) + sentence[v.digits[1]:w.digits[0]] + _show(q, w, sentence) + sentence[w.digits[1]:], f"매뉴얼은 {sentence[v.start:w.end]}입니다.") for p, q in rows]
        else:
            if b.kind == "길이" and re.match(r"\s?(?:밖|바깥|거리)", sentence[v.end:]):  # "1미터 밖으로": 2미터 밖은 더 안전하다
                values_ = down
            elif b.low == -INF or b.word == "=" and re.search(r"수 있|도 (?:된|됩|괜찮)", sentence[v.end:]):  # "두 개를 쓸 수 있다": 한 개를 써도 된다
                values_ = up
            elif b.high == INF or per or _MORE_IS_FINE.search(around):
                values_ = down
            else:
                values_ = [x for pair_ in zip(down + [None] * 3, up) for x in pair_ if x is not None]
            values_ = [x for x in values_ if not any(a.kind == b.kind and a.holds(x * v.scale) and not a.cond for a in allowed)]
            said = sentence[v.start:v.end] + re.match(r"(?: ?(?:이상|이하|미만|초과|이내|까지|안))?", sentence[v.end:])[0]
            present = {x.amount for x in values(sentence) if x.kind == b.kind}
            values_ = [x for x in values_ if x * v.scale not in present]
            made = []
            for x in values_:
                if (x < 0) != (v.raw < 0):
                    continue
                rest = sentence[v.digits[1]:]
                if b.word == "이상" and b.high == INF:  # "10분 이상 씻고"는 20분을 씻어도 맞는 말이므로 "10분만 씻고"로 적는다
                    rest = re.sub(r"^([^\d]{0,8}?) ?이상(?=[ ,.]|$)", r"\1만", rest, count=1)
                made.append((sentence[:v.digits[0]] + _show(x, v, sentence) + rest, f"매뉴얼은 {said}입니다."))
        made = [(t, why) for t, why in dict.fromkeys(made) if t != sentence]
        if made:
            return made[:3]
    return []
