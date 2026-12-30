"""PDF에서 꺼낸 줄을 문장으로 다시 잇는다. PDF에는 줄이 끊긴 까닭이 남지 않아, 줄 너비와 번호 차례로 가리고 가릴 수 없는 곳은 담당자에게 묻는다."""
import re

GANADA = "가나다라마바사아자차카타파하"
BULLET = re.compile(r"[-•·○●□■▪◦▶◆*※]\s")
TITLE = re.compile(r"#{1,4}\s|제\s*\d+\s*[장절조](?!\s?[에의를을와과은는로가-힣])|\d+(\.\d+)+[.)]?\s")
LABEL = re.compile(r"(?P<a>\d{1,3})[.](?=\s|[가-힣A-Za-z])|(?P<b>\d{1,3})\)|\((?P<c>\d{1,3})\)|(?P<d>[%s])\.(?=\s|[가-힣])|(?P<e>[%s])\)|\((?P<f>[%s])\)|(?P<g>[A-Z])[.)]\s|(?P<h>[a-z])[.)]\s|\((?P<i>[A-Za-z])\)|(?P<j>[①-⑳])|(?P<k>[㉠-㉻])|(?P<l>[ⓐ-ⓩ])|(?P<m>[⑴-⒇])" % ((GANADA,) * 3))
ENDED = re.compile(r"[.!?。:：][\"'”’)\]]*$")
FINAL = re.compile(r"(다|요|오|것|음|함|됨|임|금지|확인|주의|착용|보고|차단|정지|중지|연락|금물|불가)$")                # 마침표 없이 끝난 항목일 수도 있는 말
GOES_ON = re.compile(r"([,、(]|[가-힣](을|를|은|는|의|에|에서|에게|으로|와|과|고|며|면|서|하여|해야|여야|어야|아야|려면|거나|지만|도록|때|및|또는)|\b(및|또는|그리고))$")
SPLIT_WORD = re.compile(r"(니|습니|합니|됩니|입니|십시|하십|있습|없습)$")
TAIL = re.compile(r"(를|은|는|을|에|의|에서|에게|까지|부터|와|과|으로|로|면|며|지|니다|습니다|합니다|됩니다|십시오|시오|하고|하며|하여|고)[.,]?$")
ALONE = set("및등수것때이그저각더꼭잘안못한두세네약곧또즉손물불문전후위옆앞뒤안밖중개번분초명장회")
PAGE_NO = re.compile(r"[-–\s]*(\d+|\d+\s*/\s*\d+|[Pp]age\s*\d+|\d+\s*쪽)[-–\s]*$")


def wide(line):
    """화면에서 차지하는 너비. 한글 한 글자를 2로 친다."""
    return sum(2 if c >= "\u1100" else .65 if c == " " else .6 if c in ".,:;'!|()[]" else 1.1 for c in line)


def label(line):
    """줄 앞의 번호. (모양, 몇째)이고, 차례를 셀 수 없는 제목이나 글머리 기호면 (모양, None), 번호가 없으면 None"""
    if TITLE.match(line) or BULLET.match(line):
        return "title", None
    if not (m := LABEL.match(line)):
        return None
    kind, x = m.lastgroup, m[m.lastgroup]
    n = int(x) if x.isdecimal() else GANADA.index(x) + 1 if x in GANADA else ord(x) - ord({"j": "①", "k": "㉠", "l": "ⓐ", "m": "⑴"}[kind]) + 1 if kind in "jklm" else ord(x.lower()) - 96
    return kind, n


def _gap(last, line, words, whole):
    """이을 때 사이에 넣을 것과 그것이 분명한가. whole: 낱말 가운데서는 끊지 않는 문서"""
    a, b = last.split()[-1], line.split()[0]
    if a[-1].isdigit() and b[0].isdigit():              # 1 5 와 15 는 다른 수다
        return " ", False
    if SPLIT_WORD.search(a):
        return "", True
    if whole:
        return " ", True
    if re.search(r"[,.:;)\]]$", a):
        return " ", True
    stem = re.sub(r"(을|를|은|는|이|가|에|의|에서|에게|으로|로|와|과|도|만|까지|부터)?[.,]?$", "", a + b, count=1)
    joined, apart = a + b in words or len(stem) > max(1, len(a)) and any(w.startswith(stem) for w in words), a in words and b in words
    if joined != apart:
        return ("" if joined else " "), True
    if TAIL.fullmatch(b):
        return "", True
    if re.search(r"[가-힣](을|를|은|는|에서|에게|으로|하고|하며|거나|까지|부터)$", a) and len(b) > 1:
        return " ", True
    return ("" if len(a) == 1 and a not in ALONE or len(b.strip(".,")) == 1 and b[0] not in ALONE else " "), False


def join(pages, limits=()):
    """pages: 쪽마다 줄 목록. limits: 쪽마다 한 줄에 들어갈 너비(모르면 0).
    (쪽마다 이은 줄 목록, 물어볼 곳). 물어볼 곳은 {"ways": [붙임, 띄움, 나눔], "now": 지금 본문에 있는 것, "small": 띄어쓰기만 모름}"""
    pages = [[x for line in p if (x := " ".join(line.split()))] for p in pages]
    widest = max((wide(x) for p in pages for x in p), default=0)
    fulls = []
    for n, p in enumerate(pages):
        own, limit = max(map(wide, p), default=0), limits[n] if n < len(limits) else 0
        full = widest if own < widest * .8 else own
        fulls.append((full, full >= .78 * limit if limit else full >= 60))      # 뒤의 것이 거짓이면 글이 쪽을 채우지 않아 너비로 가리기 어렵다(표, 여러 단)
    need = lambda line: wide(line.split()[0]) + .65
    words, tight = set(), []
    for n, p in enumerate(pages):
        for i, x in enumerate(p):
            t = x.split()
            words.update(w.strip(".,()") for w in t[1:-1])
            room = fulls[n][0] - wide(x)
            if i + 1 < len(p) and fulls[n][1] and not ENDED.search(x) and not label(p[i + 1]) and room < need(p[i + 1]) + 2:
                tight.append(room)
    whole = max(tight, default=0) > 2.5 + widest * .03  # 한글 한 글자가 들어가고도 남는데 끊었으면 낱말 단위로 끊는 문서다
    out, asks, seen = [], [], {}
    last, item, before, between = None, None, (0, True), ""     # 앞 줄, 앞 줄이 들어간 항목, 앞 줄이 있던 쪽의 너비, 그 뒤에 지나친 쪽 번호와 쪽 표시
    for n, p in enumerate(pages):
        out.append([])
        for i, line in enumerate(p):
            if len(p) > 1 and i in (0, len(p) - 1) and PAGE_NO.match(line):       # 쪽 번호는 문장을 끊지 않는다
                out[n].append([line])
                between += f"\n{line}"
                continue
            mark, how, asking, gap = label(line), "split", False, ""
            if last is not None:
                how, asking = _way(last, line, mark, seen, *before, need(line))
                gap, plain = _gap(last, line, words, whole)
                small = not asking and how == "join" and not plain and not between and not (last[-1].isdigit() and line[0].isdigit())
                asking = asking or how == "join" and (not plain or bool(between))
            old = last
            if how == "join":
                item[0] += gap + line
            else:
                item = [line]
                out[n].append(item)
                if mark and mark[1]:
                    seen[mark[0]] = mark[1]
            if asking:
                asks.append((old, line, between, item, len(item[0]), 2 if how == "split" else 1 if gap else 0, small))
            last, before = line, fulls[n]
            between = "" if how == "split" else between
        between += f"\n[쪽 {n + 2}]"
    done = []
    for old, line, between, item, end, now, small in asks:
        rest = item[0][end:]
        ask = {"ways": [old + line + rest + between, f"{old} {line}{rest}{between}", f"{old}{between}\n{line}{rest}"] if between else [old + line, f"{old} {line}", f"{old}\n{line}"], "now": now, "small": small}
        if ask not in done:
            done.append(ask)
    return [[x[0] for x in p] for p in out], done


def _way(last, line, mark, seen, full, sure, need):
    """("join" 또는 "split", 물어볼까)"""
    room = full - wide(last)
    wrapped, near = room < need, abs(room - need) < full * .05
    if mark:
        kind, n = mark
        if kind == "d" and SPLIT_WORD.search(last) and wide(last) >= full * .6:      # ‘…합니 / 다. 그리고’
            return "join", False
        if ENDED.search(last) or not wrapped:
            return "split", False
        if n is None:
            return "split", bool(GOES_ON.search(last))
        turn = n == 1 or n == seen.get(kind, 0) + 1
        if turn:
            return "split", bool(GOES_ON.search(last)) and n != 1
        return ("join" if GOES_ON.search(last) else "split"), True
    if ENDED.search(last):
        return "split", bool(re.search(r"\d\.$", last) and line[0].isdigit())
    goes = bool(GOES_ON.search(last) or SPLIT_WORD.search(last))
    if wrapped and sure:
        return "join", bool(FINAL.search(last))
    if wrapped:
        return ("join", False) if goes else ("split", True)
    if goes and wide(last) >= full * .6:
        return "join", True
    return "split", near and sure
