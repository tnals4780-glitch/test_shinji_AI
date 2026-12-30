"""제목 담당: 어느 줄이 제목이고, 문장마다 어떤 제목이 걸리는지 읽는다. 앱과 엔진이 함께 쓴다. 이 파일은 다른 파일에 기대지 않는다.

제목이 조건인지 알아맞히지 않는다. 걸린 제목은 모두 돌려주고, 어디까지 걸리는지 가릴 수 없으면 None이라고 한다.
None인 문장은 콘텐츠로 만들지 않고 넣지 못한 규칙에 남긴다.
"""
import re
from functools import lru_cache

SYMBOLS = "■□●○◆◇▶▷►★☆◎◈▣❖※"
_PAIRS = {"[": "]", "【": "】", "<": ">", "〈": "〉", "《": "》", "［": "］", "＜": "＞", "〔": "〕"}
_ITEM = re.compile(r"\s*(?:([-•*·▪◦])(?!\d)|(\(?\d{1,3}[.)])(?!\d)|(\(?[가-하][.)])|([①-⑳㉠-㉻]))\s*")
_FIGURE = re.compile(r"\s*(?:(?:쪽|그림|사진|표|예)\s*)?[\d.\-~\s]*$")                       # [1], [쪽 3], <그림 2>, [ ]
# 바로 앞 문장에 이어지는 말. 앞 문장에 걸린 제목이 그대로 걸린다
_NEXT = re.compile(r"\s*(?:[-•*·]\s*)?(?:다만|단,|단 |이때|이 때|이 경우|그 경우|그때|그래도|그러나|하지만|예외로|아니면|안 되면|부득이|어쩔 수 없)")
_THING = re.compile(r"(?:단추|버튼|키|스위치|표시|램프|메뉴|화면|탭|창|칸|표지|아이콘)")         # "[정지] 단추를 누른다"의 [정지]는 제목이 아니다
# 끝맺은 문장. 기호로 시작해도 제목이 아니라 할 일이나 금지를 적은 줄이다
_DONE = re.compile(r"(?:[가-힣]다|[가-힣]요|시오|금지|엄금|[할말] ?것|않(?:음|기)|말(?:기|자|라)|지 ?(?:마|마라|말라)|안 ?(?:됨|돼|되)|못 ?함|불가|금물|없음|있음|(?<!보관)(?<!점검)(?<!공구)(?<![가-힣])함|[을를] [가-힣]*[함됨끔켬씀둠음기])[.!)~]*$")
# 할 일이 아니라 어떤 상태인지를 적은 줄: "배가 묶여 있음", "전원이 꺼져 있다". 아래 문장이 언제의 일인지 알려 준다
_STATE = re.compile(r"(?:있|없)(?:음|다|습니다)$")
_BAN = re.compile(r"않|금지|엄금|불가|금물|지 ?(?:말|마)|안 ?(?:됨|된|됩|돼|되)|못 ?(?:함|한|합)")


def _done(text):
    return bool(_DONE.search(text)) and not _STATE.search(text)


# 뒷말이 있어야 뜻이 통하는 줄: "전원을 끈 다음", "비가 오는 날". 표시가 없어도 아랫줄에 걸린다
_OPEN = re.compile(r"(?: 때|경우|[가-힣]면|[가-힣]고| (?:다음|다음 날|뒤|후|전|동안|중|도중|상황|상태|날|직후|직전|즉시))(?:에는|에만|에|는|만)?[ ,]*$")
_CHAPTER = re.compile(r"\s*(?:제\s*)?\d+\s*[장절조](?=[\s.)]|$)")
_LABEL = re.compile(r"(?:주의|참고|비고|준비물|담당자?|책임자|연락처|전화|문의|장소|시간|작성자?|작성일|예|목적|대상|기타)$")   # "준비물: 장갑"은 그 줄에만 걸린다
LONG = 45


# 제목인지 할 일이나 금지를 적은 줄인지 모양으로 알 수 없는 줄. "날개 만지면 큰일남", "감전 주의". 콜론을 붙이면 제목이다
_EITHER = re.compile(r"\s.*(?:[가-힣]+[라마요다]|주의|조심|위험|경고|절대|[xX])[.!~]*$|(?<![화측표벽옆앞뒷윗랫닥])면 |지 ?(?:않|말|마|못)")
_BAR = re.compile(r"\s\|\s|^\||\|$")


def _noun_end(text):
    """끝 글자의 받침이 ㅁ인가: "꺼짐", "안됨", "큰일남"."""
    return bool(text) and "가" <= text[-1] <= "힣" and text[-1] not in "검험품람침템램감점담" and not re.search(r"(?:기|이|구)름$|처음$|모임$", text) and (ord(text[-1]) - 0xAC00) % 28 == 16


def _either(line):
    text = re.sub(r"[\s.!~]+$", "", unmarked(line).strip(SYMBOLS + " "))
    text = text[1:-1].strip() if text[:1] in _PAIRS and text[-1:] == _PAIRS[text[:1]] else text
    return bool(not re.search(r"[:：]$", text) and not _OPEN.search(text) and (_EITHER.search(text) or " " in text and _noun_end(text)))


# ---- 표의 한 줄 ----------------------------------------------------------------

def cells(line):
    """[(칸 이름, 칸의 글)]. "신호등: 노란불 | 밸브: 밸브를 연다" -> [("신호등", "노란불"), ("밸브", "밸브를 연다")]. 표의 줄이 아니면 빈 목록."""
    if not _BAR.search(line.strip()):
        return []
    out = []
    for c in filter(None, (x.strip() for x in line.split("|"))):
        m = re.match(r"([^:：.]{1,20}?)\s*[:：](?!\d)\s*(\S.*)$", c)
        out.append((m[1], m[2]) if m else ("", c))
    return out


def _does(words):
    """할 일이나 금지를 끝맺어 적은 칸인가. "없음", "30분", "8바 이상"은 언제인지나 얼마인지를 적은 칸이다."""
    return bool(" " in words and _done(words) and not re.search(r"(?:있음|없음|있다|없다|이다|입니다)[.]?$", words))


def deeds(line):
    """표의 줄에서 할 일을 적은 칸들."""
    return [c for c in cells(line) if _does(c[1])]


def _row(line):
    """표의 줄에 걸리는 말: 첫 칸과, 할 일이 아닌 다른 칸 모두. 첫 칸이 번호나 할 일이면 무엇의 줄인지 알 수 없어 None.
    할 일을 적은 칸이 없으면 첫 칸만 건다. 나머지 칸은 때가 아니라 물어볼 값이다: "약: 가 | 물: 20리터"."""
    got = cells(line)
    whole = [f"{h}: {c}" if h else c for h, c in got]
    if not got or _does(got[0][1]) or not re.search(r"[가-힣A-Za-z]", whole[0]):
        return None
    return [w for w, (_, c) in zip(whole, got) if not _does(c)] if any(_does(c) for _, c in got) else whole[:1]


def mark(line):
    """줄 하나가 제목 후보면 (모양, 제목, 같은 줄에 이어진 본문). 아니면 None. 앞뒤 줄은 보지 않는다."""
    if _BAR.search(line.strip()):
        return None
    at = 0
    kind = ""
    if m := _ITEM.match(line):
        at, kind = m.end(), m[1] or (m[2] and "1" + m[2][-1]) or (m[3] and "가" + m[3][-1]) or "①"
    text = line[at:].strip()
    symbol = text[0] if text and text[0] in SYMBOLS else ""
    if symbol:
        text = text.lstrip(SYMBOLS + " ").strip()
    if not text:
        return None
    end = _PAIRS.get(text[0])
    if end and 0 < (to := text.find(end)) <= LONG and not _FIGURE.match(text[1:to]):
        rest = re.sub(r"^\s*[:：]\s*", "", text[to + 1:])
        if not rest.strip():
            return symbol or text[0], text[1:to].strip(), ""
        if not re.match(r"[가-힣]", text[to + 1:]) and not _THING.match(rest.strip()):   # "[정지]를 누른다"
            return symbol or text[0], text[1:to].strip(), rest.strip()
    if m := re.match(r"([^:：]{1,45}?)\s*[:：](?!\d|//)\s*(.*)$", text):
        name, rest = m[1].strip(), m[2].strip()
        if not rest or len(name) <= 40 and not _done(name) and not re.search(r"[.!?。]\s", name):
            return symbol or kind + ":", name, rest
    if symbol and len(text) <= 60 and not _done(text):
        return symbol, text, ""
    if len(text) <= LONG and _OPEN.search(text) and not _done(text):
        return symbol or kind + "~", text.rstrip(" ,"), ""
    return None


def text_of(sentence):
    """줄 안에 적힌 제목과 기호를 뗀 문장: "■ 전원을 끈 다음: 덮개를 연다" -> "덮개를 연다"."""
    m = mark(sentence)
    if m and m[2]:
        return m[2]
    out = sentence.strip()
    return out.lstrip(SYMBOLS + " ") if out[:1] in SYMBOLS and len(out) > 1 else sentence


def _split(line):
    return [s.strip() for s in re.split(r"(?<=[.!?。])\s+", line) if s.strip()]


def _item_of(line):
    m = _ITEM.match(line)
    return (m[1] or m[2] and "1" + m[2][-1] or m[3] and "가" + m[3][-1] or "①") if m else line[0] if line[0] in SYMBOLS else ""


def unmarked(line):
    """줄 앞의 번호나 표시를 뗀 글. 끝의 "다."를 번호 "다."로 보지 않게 앞에서만 뗀다."""
    m = _ITEM.match(line)
    return line[m.end():] if m else line


def _open_line(line):
    """끝맺지 않은 짧은 줄인가: "비탈길", "야간 근무", "2장 운반". 끝말은 보지 않는다. 제목인지는 아랫줄을 보고 정한다."""
    text = unmarked(line).strip()
    return bool(0 < len(text) <= LONG and not _BAR.search(line) and re.search(r"[가-힣]{2}|[가-힣]$", text) and not re.search(r"[.!?。]$", text) and not _done(text)
                and not _NEXT.match(line) and text[0] not in SYMBOLS and text[0] not in _PAIRS and not re.search(r"[:：]", text))


def _plain(lines, marks):
    """표시 없이 한 줄로 적은 제목을 앞뒤 줄로 찾는다. {줄 번호: 값}.
    True는 제목, False는 제목인지 알 수 없는 줄(아래 문장을 쓰지 않는다), None은 줄이 바뀌어 끊긴 문장(바로 아랫줄만 쓰지 않는다)."""
    able = [m is None and _open_line(x) for x, m in zip(lines, marks)]
    out, long = {}, sum(a and len(x) > 25 for a, x in zip(able, lines))
    for n in range(len(lines) - 1):
        item, below = _item_of(lines[n]), _item_of(lines[n + 1])
        if able[n] and (re.search(r"(?:[을를은는]|,)$|[.!?。]\s", unmarked(lines[n])) or len(lines[n]) > 25 and long > 1):
            out[n] = None
            continue
        if not able[n] or item and item == below or able[n + 1] and item in tuple("-•*·▪◦") and item or able[n + 1] and item == below and not _CHAPTER.match(lines[n]):
            continue
        listed = n and able[n - 1] and n - 1 not in out and _item_of(lines[n - 1]) == item
        out[n] = not listed and len(lines[n]) <= 25
    return out


def scan(body, marks=None):
    """[(문장, 본문 속 제목들 또는 None, 제목 줄인지)]. 절의 본문을 위에서부터 읽는다.
    marks는 담당자가 정한 것이다. {줄: True}면 제목이다. {줄: False}면 그 줄도 문장으로 쓴다. 잘못 골라도 조건이 사라지지 않게, 아래 문장에는 계속 제목으로 건다."""
    fixed = {k.strip(): v for k, v in (marks or {}).items()}
    lines = [x.strip() for x in body.split("\n") if x.strip()]
    marks, out, stack, loose = [_fixed(x) if fixed.get(x) else mark(x) for x in lines], [], [], False
    plain = _plain(lines, marks)
    for n, x in enumerate(lines[:-1]):  # "■ 전원을 끈다" 아래에 기호 없는 줄이 이어지면 제목이면서 할 일이다. 둘 다로 읽는다
        if marks[n] is None and x[0] in SYMBOLS and lines[n + 1][0] not in SYMBOLS and re.search(r"[다요음함]$", x) and not _BAN.search(x) and len(x) <= LONG and not _BAR.search(x):
            marks[n] = x[0], x.lstrip(SYMBOLS + " "), ""
    for n, line in enumerate(lines):
        got, item = marks[n], _item_of(line)
        after = lines[n + 1] if n + 1 < len(lines) else ""
        if plain.get(n) is not None:
            got = _item_of(line) + "~", unmarked(line).strip(), ""
        # 항목 제목 아래의 문장이 나온 뒤에 표시 없는 제목이 오면, 그 항목에 딸린 것인지 알 수 없다
        doubt = plain.get(n) is False or plain.get(n) and not item and not _CHAPTER.match(line) and any(x["weak"] and x["item"] and x["used"] for x in stack)
        strong = bool(got) and got[0] in SYMBOLS or bool(got) and got[0] in _PAIRS
        if got and not fixed.get(line) and got[0] in SYMBOLS and not got[2] and not _OPEN.search(got[1]):
            top = stack[-1] if stack else None
            if top and top["kind"] == got[0] and not top["used"] and _OPEN.search(top["name"]):
                got = None                                          # "■ 전원을 끈 다음" 바로 아래의 "■ 덮개 열기"
            elif not after or after[0] == got[0] and (mark(after) or ("", "", "x"))[2] == "" and mark(after) and not _OPEN.search(mark(after)[1]):
                got = None                                          # 물건이나 이름을 늘어놓은 목록: "● 장갑", "● 보안경"
                out.append((line, [x["name"] for x in stack], False))
                continue
        if got:
            kind, name, rest = got
            if rest and (kind == "※" or not strong):                # 그 줄에만 걸리는 제목
                stack = [x for x in stack if not (x["weak"] and x["item"] == item and (item or x["used"]))]
                for s in _split(rest):
                    out.append((_whole(line, s, rest), [*(x["name"] for x in stack), name], False))
                loose = not item and not _LABEL.search(name)        # 표시 없이 이어지는 다음 줄에도 걸리는지 알 수 없다
                continue
            loose = False
            if any(x["kind"] == kind for x in stack):
                while stack.pop()["kind"] != kind:
                    pass
            elif not strong and not item:
                stack = stack if doubt else [x for x in stack if not x["weak"]]
            elif not strong:
                first = next((i for i, x in enumerate(stack) if x["weak"] and x["item"] == item), len(stack))
                stack = [x for i, x in enumerate(stack) if not x["weak"] or i < first]   # "나."가 나오면 "가."와 그 아래 제목은 끝났다
            else:
                # 본문이 나온 뒤의 다른 괄호는 새 제목이다. 다른 기호는 딸린 제목일 수 있어 앞 제목도 남긴다
                stack = [x for x in stack if not x["used"] or not (x["weak"] or kind in _PAIRS and x["kind"] in _PAIRS)]
            stack.append({"kind": kind, "name": name, "weak": not strong, "item": item, "inside": None, "used": bool(rest), "doubt": doubt})
            if not rest:
                out.append((line, [x["name"] for x in stack[:-1]], fixed.get(line) is not False and not _done(line)))
            for s in _split(rest):
                out.append((_whole(line, s, rest), [x["name"] for x in stack], False))
            continue
        sure = not any(x["doubt"] for x in stack)
        while stack and stack[-1]["weak"]:
            top = stack[-1]
            if item and item == top["item"]:                        # 같은 표시의 다음 항목이면 앞 제목은 끝났다
                sure = sure and top["used"]
                stack.pop()
            elif top["inside"] and not item:                        # 목록이 끝났다. 뒤의 줄에도 걸리는지 알 수 없다
                sure = False
                break
            else:
                break
        if stack and not stack[-1]["weak"] and item and item == stack[-1]["kind"] and stack[-1]["used"]:
            sure = False                                            # 제목과 같은 기호로 적은 문장. 앞 제목 아래인지 알 수 없다
        for x in stack:
            x["used"] = True
            x["inside"] = item if x["inside"] is None else x["inside"]
        if item:
            loose = False
        if out and not out[-1][2] and _NEXT.match(line):
            out += [(s, out[-1][1], False) for s in _split(line)]
            continue
        row = _row(line) if _BAR.search(line) else []
        for s in _split(line):
            out.append((s, [*(x["name"] for x in stack), *row] if sure and not loose and row is not None and plain.get(n - 1, 0) is not None else None, False))
    return out


def _fixed(line):
    """담당자가 제목이라고 정한 줄."""
    got = mark(line)
    return got if got and not got[2] else (line[0] if line[0] in SYMBOLS else "■", unmarked(line).strip(SYMBOLS + " :：") or line, "")


def _whole(line, sentence, rest):
    """문장 나누기는 줄 단위다. 줄의 첫 문장에는 제목까지 든 글자 그대로를 돌려준다."""
    first = _split(line)[0]
    return first if first.endswith(sentence) and rest.startswith(sentence) else sentence


def titles(body, marks=None):
    """{문장: 본문 속 제목들}. 가릴 수 없거나, 같은 문장이 서로 다른 제목 아래에 있으면 None. 제목 줄은 들어 있지 않다."""
    return _titles(body, tuple(sorted((marks or {}).items())))


@lru_cache(256)
def _titles(body, marks):
    out = {}
    for s, names, head in scan(body, dict(marks)):
        if not head:
            out[s] = None if s in out and out[s] != names else names
    return out


def headings(body, marks=None):
    """본문에서 제목으로만 쓰인 줄들. 문장 나누기가 "가."를 떼므로 번호를 뗀 모양도 넣는다."""
    return {x for s, _, head in scan(body, marks) if head for x in (s, unmarked(s))}


def unsure(body, marks=None):
    """제목으로 읽었지만 금지나 할 일일 수 있는 줄들. 담당자에게 물어야 한다. 담당자가 정한 줄(marks)은 빠진다."""
    fixed = {k.strip() for k in marks or {}}
    return [s for s, _, head in scan(body, marks) if head and s not in fixed and _either(s)]


def leading(body, marks=None):
    """할 일로 내지 않을 제목 줄들. 담당자가 본문이라고 정했어도 "환풍기 멈춤"이 아래 줄에 제목으로 걸려 있으면 "환풍기 멈추기"로 내지 않는다.
    "날개 만지면 큰일남"처럼 금지나 주의일 수 있는 줄은 담당자가 정한 대로 본문으로도 쓴다."""
    own = marks or {}
    return {x for x in headings(body, {k: v for k, v in own.items() if v}) if own.get(x) is not False or not _EITHER.search(x) or _STATE.search(x)}


# ---- 절 제목 ------------------------------------------------------------------

def _style(key):
    """제목의 번호 모양. 작은 수가 큰 수를 거느린다: 장 > 절 > 조 > 1. > 1.1 > 가."""
    for n, unit in enumerate("장절조"):
        if re.match(rf"(제\s*)?\d+\s*{unit}(\W|$)", key):
            return n
    if m := re.match(r"(\d+(?:\.\d+)*)([.)]\s|(?<=\d\.\d)\s)", key):
        return 3 + m[1].count(".")
    return 20 if re.match(r"[가나다라마바사아자차카타파하][.)]\s", key) else None


def above(key, sections):
    """이 절을 거느린 윗 제목들. 앱의 facts.frame과 같은 규칙이다. 앱이 넘기는 sections에는 제목마다 # 개수(levels)가 있다."""
    if key not in (sections or {}):
        return []
    levels = getattr(sections, "levels", None) or {}

    def over(x, y):
        a, b = levels.get(x), levels.get(y)
        if a and b and a != b:
            return a < b
        a, b = _style(x), _style(y)
        return a is not None and b is not None and a < b
    keys, out, now, grouped = list(sections), [], key, False
    for i in range(keys.index(key) - 1, -1, -1):
        x, alike = keys[i], _style(keys[i]) is not None and _style(keys[i]) == _style(now)
        group = not sections[x] and not over(x, keys[i + 1]) and not alike and not over(now, x) and (not grouped or keys[i + 1] == now)
        if over(x, now) or group:
            out.append(x)
            now, grouped = x, grouped or group
    return out[::-1]


_ORDER = re.compile(r"^\s*(?:제\s*\d+\s*[장절조항]?|\d+\s*[장절조항](?=[\s.)]|$)|\d+(?:[.\-]\d+)*[.)](?!\d)|\d+(?:[.\-]\d+)+(?=\s)|\d+(?=\s+(?!(?:리터|도|분|시|시간|초|개|명|번|kg|cm|mm|m|L|%)(?![가-힣]{2})))|[가-하][.)]|[①-⑳])[.)]?\s*")


def name_of(title):
    """앞의 번호와 기호, 앱이 겹친 제목에 붙인 (2)를 뗀 제목. "3리터 넘게 샜을 때"의 3이나 "2.5리터"의 "2."는 번호가 아니다."""
    out = title.strip()
    if out[:1] in SYMBOLS or out[:1] in _PAIRS and out[-1:] == _PAIRS[out[:1]]:
        got = mark(out)
        out = got[1] if got and not got[2] else out.lstrip(SYMBOLS + " ")
    out = re.sub(r"(?<=\S) \(\d{1,2}\)$", "", out)
    return (_ORDER.sub("", out).strip() or out).rstrip(" :：")


def path(section, sentence, sections=None, always=(), title=""):
    """이 문장에 걸린 제목 전부. 바깥 것부터. 가릴 수 없으면 None.
    always는 담당자가 「늘 지키는 일」이라고 정한 절 이름들이다. 덧붙는 표시일 뿐이라 제목을 빼지 않는다. 잘못 골라도 조건이 사라지지 않는다.
    sections.marks가 있으면 {절: {줄: True/False}}로 담당자가 정한 제목 줄과 본문 줄을 읽는다(scan).
    매뉴얼 이름과 똑같은 제목, 앱이 제목 없는 글에 붙인 「들어가며」는 제목으로 세지 않는다."""
    out = [k for k in [*above(section, sections), section] if k.strip() not in ("", "들어가며") and k.strip() != title.strip()]
    body = (sections or {}).get(section, "")
    inner = titles(body, (getattr(sections, "marks", None) or {}).get(section))
    if sentence in inner:
        mine = inner[sentence]
    elif body and any(inner.values()) or None in inner.values():     # 담당자가 고친 문장이다. 본문 어느 줄에서 왔는지 본다
        near = [v for s, v in inner.items() if text_of(s) in sentence or sentence in s]
        mine = near[0] if near and all(v == near[0] for v in near) else None
    else:
        mine = (m := mark(sentence)) and m[2] and [m[1]] or []
    return None if mine is None else [n for n in dict.fromkeys(map(name_of, [*out, *mine])) if n]


def common(sections, title=""):
    """모든 문장에 똑같이 걸리는 가장 바깥 제목. "가상 노을섬조선 밀폐 탱크 안내"처럼 매뉴얼의 이름일 뿐이라 문장마다 되풀이하지 않는다. 없으면 빈 글.
    때나 상태일 수 있는 제목("전원을 끈 다음", "전원 꺼짐")은 모든 문장에 걸려도 여기에 들지 않는다."""
    first = set()
    for key, body in (sections or {}).items():
        for s in titles(body, (getattr(sections, "marks", None) or {}).get(key)):
            names = path(key, s, sections, title=title)
            if names is None:                                       # 본문 속 제목만 가릴 수 없다. 절 제목은 안다
                names = [name_of(k) for k in [*above(key, sections), key] if k.strip() not in ("", "들어가며", title.strip())]
            first.add(names[0] if names else "")
            if len(first) > 1 or "" in first:
                return ""
    name = next(iter(first), "")
    return "" if not name or _OPEN.search(name) or _STATE.search(name) or _either(name) or _noun_end(name) or re.search(r"(?:때|중|시|상황|상태|이상|이하)$", name) else name


# ---- 글에 드러나는지 ------------------------------------------------------------

# 제목 끝에 붙어도 뜻이 달라지지 않는 말. "정전됐을 때 할 일"은 "정전됐을 때"로 적어도 된다
TAIL = re.compile(r"(?:\s*(?:할|하는|해야 할|지킬|취할) (?:일|것))$|(?<=\S)\s+(?:대응|대처|조치|처리|행동)?\s*(?:방법|요령|절차|순서)$|(?<=\S)\s*(?:대응|대처)$")


def _flat(words):
    return re.sub(r"[\W_]+", "", words).lower()


def shown(title, words):
    """글에 이 제목이 드러나는가. 번호, 띄어쓰기, 부호와 뜻 없는 끝말만 달라도 된다. 비슷한 말은 드러난 것으로 보지 않는다."""
    name, there = name_of(title), _flat(words)
    if " " not in name:                                             # 「보관」은 "세워서 보관하기"에도 들어 있다. 한 낱말 제목은 제목으로 적었을 때만 드러난 것이다
        one = re.escape(TAIL.sub("", name))
        return bool(re.search(rf"[「『‘“\[<【][^」』’”\]>】\n]*{one}|「[^」\n]*> {one}|(?<![가-힣]){one}(?:의 일|에서|에 대|할 때|일 때| 때| 중|:| 상황)", words)) or name[-1:] in "때면" and _flat(name) in there
    short = re.sub(r"(?<=[가-힣] [때전후뒤날중])(?:에는|에만|에|는|만|의)$|(?<= 경우)(?:에는|에|의)$", "", TAIL.sub("", name))
    return _flat(name) in there or len(_flat(short)) > 1 and _flat(short) in there


def split(lines, page=lambda line: False):
    """앱이 본문을 절로 나눌 때 쓰는 규칙. 줄마다 절 제목이면 그 이름, 본문이면 None.
    # 제목과 번호 제목만 절로 나눈다. ■, [ ], 콜론 제목은 본문에 두고 titles()가 읽는다."""
    rows = []                       # [이름, 번호 모양, 번호]
    for line in lines:
        if page(line):
            continue
        m = _HEADING.fullmatch(line)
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


_HEADING = re.compile(r"#{1,4}\s+(?P<a>\S.*)|(?P<b>제\s*\d+\s*[장절조]\b.*|\d+(?:\.\d+)*[.)]\s+\S.*)")
