"""워드(.docx)의 글을 보이는 순서대로 읽는다. 자동으로 매긴 번호, 글상자, 표 안의 표, 각주까지 넣고 읽지 못한 것은 알린다. 머리말과 바닥글은 본문에 넣지 않고 담당자가 고르게 따로 준다."""
import re

from . import facts as F

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
SKIP = {W + "txbxContent", W + "del", W + "moveFrom", W + "pPr", W + "rPr", "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"}
GANADA, CHOSUNG = "가나다라마바사아자차카타파하", "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ"


def _roman(n):
    out = ""
    for v, s in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        out, n = out + s * (n // v), n % v
    return out


def _again(letters, n):
    return letters[(n - 1) % len(letters)] * ((n - 1) // len(letters) + 1) if n > 0 else str(n)


SHAPES = {"decimal": str, "decimalZero": lambda n: f"{n:02d}", "ganada": lambda n: _again(GANADA, n), "chosung": lambda n: _again(CHOSUNG, n),
          "upperLetter": lambda n: _again("ABCDEFGHIJKLMNOPQRSTUVWXYZ", n), "lowerLetter": lambda n: _again("abcdefghijklmnopqrstuvwxyz", n),
          "upperRoman": lambda n: _roman(n).upper(), "lowerRoman": _roman, "none": lambda n: "",
          "decimalEnclosedCircle": lambda n: chr(0x2460 + n - 1) if 0 < n < 21 else f"({n})", "decimalEnclosedParen": lambda n: f"({n})", "decimalFullWidth": str}


def _val(node, name, attr="val"):
    x = node.find(W + name) if node is not None else None
    return x.get(W + attr) if x is not None else None


class Numbers:
    """목록 번호를 워드가 보여 주는 대로 센다."""
    def __init__(self, doc):
        self.styles = {s.get(W + "styleId"): s for s in doc.styles.element.iter(W + "style")}
        self.nums, self.levels, self.count, self.begun, self.odd = {}, {}, {}, set(), set()
        try:
            root = doc.part.numbering_part.element
        except (KeyError, NotImplementedError):         # 목록이 없는 문서
            return
        same = {}
        for a in root.iter(W + "abstractNum"):
            aid = a.get(W + "abstractNumId")
            self.levels[aid] = {int(x.get(W + "ilvl")): x for x in a.findall(W + "lvl")}
            same[aid] = _val(a, "numStyleLink")
        for n in root.iter(W + "num"):
            self.nums[n.get(W + "numId")] = (_val(n, "abstractNumId"), {int(o.get(W + "ilvl")): o for o in n.findall(W + "lvlOverride")})
        for aid, style in same.items():                 # 목록 모양을 다른 목록 스타일에서 빌려 쓰는 경우
            num = self._style(style)[0] if style else None
            if num in self.nums and self.nums[num][0] != aid:
                self.levels[aid] = self.levels[aid] or self.levels.get(self.nums[num][0], {})

    def _style(self, sid):
        """스타일에 걸린 (번호 목록, 단계)"""
        num = level = None
        for _ in range(20):
            s = self.styles.get(sid)
            if s is None:
                break
            pr = s.find(f"{W}pPr/{W}numPr")
            num, level = num or _val(pr, "numId"), level or _val(pr, "ilvl")
            sid = _val(s, "basedOn")
        return num, level

    def __call__(self, p):
        """문단 앞에 보이는 번호. 없거나 글머리 기호면 빈 글"""
        pr = p.find(W + "pPr")
        own = pr.find(W + "numPr") if pr is not None else None
        style = _val(pr, "pStyle") or next((k for k, s in self.styles.items() if s.get(W + "type") == "paragraph" and s.get(W + "default") in ("1", "true")), None)
        num, level = self._style(style)
        linked = _val(own, "numId") is None
        num, level = _val(own, "numId") or num, _val(own, "ilvl") or level
        if num not in self.nums:
            return ""
        aid, over = self.nums[num]
        levels = self.levels.get(aid) or {}
        if level is None and linked:                    # 제목 스타일은 목록 쪽에 단계가 적혀 있기도 하다
            level = next((n for n, x in levels.items() if _val(x, "pStyle") == style), 0)
        level = int(level or 0)
        pick = lambda n: over[n].find(W + "lvl") if n in over and over[n].find(W + "lvl") is not None else levels.get(n)
        if pick(level) is None:
            return ""
        counts = self.count.setdefault(aid, {})
        if num not in self.begun:                       # 새로 시작하라고 적힌 목록만 다시 1부터 센다
            self.begun.add(num)
            for n, o in over.items():
                if (first := _val(o, "startOverride")) is not None:
                    counts[n] = int(first) - 1
        start = lambda n: int(_val(pick(n), "start") or 1) if pick(n) is not None else 1
        for n in range(level):
            counts.setdefault(n, start(n))
        counts[level] = counts.get(level, start(level) - 1) + 1
        for n in [n for n in counts if n > level]:
            restart = _val(pick(n), "lvlRestart") if pick(n) is not None else None
            if restart is None or 0 < int(restart) and level < int(restart):
                del counts[n]
        shape = _val(pick(level), "numFmt") or "decimal"
        if shape == "bullet":
            return ""

        def one(m):
            n = int(m[1]) - 1
            kind = (_val(pick(n), "numFmt") if pick(n) is not None else None) or "decimal"
            if pick(level).find(W + "isLgl") is not None:
                kind = "decimal"
            if kind not in SHAPES:
                self.odd.add(kind)
            return SHAPES.get(kind, str)(counts.get(n, start(n)))
        return re.sub(r"%(\d)", one, _val(pick(level), "lvlText") or "").strip()


class Reader:
    def __init__(self, doc):
        self.doc, self.number, self.signs, self.toc, self.math = doc, Numbers(doc), 0, [], 0
        self.notes = {name: self._notes(name) for name in ("footnotes", "endnotes", "comments")}
        self.hidden, self.last, self.carry = [], "", ""     # 화면에 보이지 않는 글, 바로 앞에 읽은 줄, 문단 표시를 지워 다음 문단에 붙을 글

    def _notes(self, name):
        from docx.oxml import parse_xml
        for rel in self.doc.part.rels.values():
            if not rel.is_external and rel.reltype.endswith("/" + name):
                part = rel.target_part
                root = getattr(part, "element", None)
                root = parse_xml(part.blob) if root is None else root
                return {n.get(W + "id"): n for n in root if n.get(W + "type") in (None, "normal")}
        return {}

    def _vanish(self, node, style):
        """숨김으로 표시했는가. 글자에 직접 적은 것이 스타일보다 먼저다."""
        for _ in range(20):
            pr = node.find(W + "rPr") if node is not None else None
            if pr is not None and (v := pr.find(W + "vanish")) is not None:
                return v.get(W + "val") not in ("0", "false", "off")
            node = self.number.styles.get(style)
            if node is None:
                return False
            style = _val(node, "basedOn")
        return False

    def text(self, p, kept=None):
        """문단에 보이는 글과, 문단에 매달린 글상자와 각주. kept 에는 보이지 않는 글을 [종류, 글]로 담는다."""
        out, boxes, notes, kept = [], [], [], [] if kept is None else kept
        whole = self._vanish(None, _val(p.find(W + "pPr"), "pStyle")) if p.tag == W + "p" else False

        def keep(kind, text):
            if text and kept and kept[-1][0] == kind and kept[-1][2] == len(out):     # 이어진 글은 한 줄로
                kept[-1][1] += text
            elif text:
                kept.append([kind, text, len(out)])

        def walk(node):
            for x in node:
                if x.tag == W + "del":
                    keep("지운 글", "".join(t.text or "" for t in x.iter(W + "delText", W + "t")))
                elif x.tag == W + "commentReference" and (note := self.notes["comments"].get(x.get(W + "id"))) is not None:
                    keep("메모", " ".join("".join(t.text or "" for t in q.iter(W + "t")) for q in note.iter(W + "p")).strip())
                elif x.tag == W + "r":
                    pr = x.find(W + "rPr")
                    style = _val(pr, "rStyle")
                    if self._vanish(x, style) or whole and (pr is None or pr.find(W + "vanish") is None):
                        keep("숨긴 글", "".join(t.text or "" for t in x.iter(W + "t")))
                        continue
                if x.tag == W + "txbxContent":
                    boxes.append(x)
                if x.tag in SKIP or not isinstance(x.tag, str):
                    continue
                if x.tag in (W + "t", M + "t"):
                    out.append(x.text or "")
                    self.math += x.tag == M + "t"
                elif x.tag in (W + "tab", W + "ptab"):
                    out.append(" ")
                elif x.tag in (W + "br", W + "cr"):
                    out.append("\n" if x.get(W + "type") in (None, "textWrapping") else " ")
                elif x.tag == W + "noBreakHyphen":
                    out.append("-")
                elif x.tag == W + "sym":
                    self.signs += 1
                elif x.tag in (W + "footnoteReference", W + "endnoteReference"):
                    notes.append(("각주" if x.tag == W + "footnoteReference" else "미주", self.notes[x.tag[len(W):-9] + "s"].get(x.get(W + "id"))))
                else:
                    walk(x)
        walk(p)
        return "".join(out), boxes, notes

    def paragraph(self, p, head=True):
        """[보이는 줄, 매달린 줄]"""
        kept, pr = [], p.find(f"{W}pPr/{W}rPr")
        raw, boxes, notes = self.text(p, kept)
        body = raw.strip()
        joins = pr is not None and (pr.find(W + "del") is not None or pr.find(W + "moveFrom") is not None)      # 문단 표시를 지웠으면 다음 문단과 한 문단이다
        ghost = not body and (bool(kept) or joins)      # 화면에 없는 문단. 번호에도 세지 않는다
        self.hidden += [{"kind": k, "text": " ".join(t.split()), "after": body.split("\n")[0] or self.last} for k, t, _ in kept if t.strip()]
        if joins:
            self.carry += raw
            return [], [line for box in boxes for line in self.blocks(box, False)]
        body, self.carry = (self.carry + raw).strip(), "" if body or not ghost else self.carry
        style = self.number.styles.get(_val(p.find(W + "pPr"), "pStyle"))
        name = (_val(style, "name") or "").lower() if style is not None else ""
        if re.match(r"toc\s*\d|목차", name):
            self.toc += [body] if body else []
            return [], []
        label = "" if ghost and not body else self.number(p)
        lines = []
        if body:
            mark = "#" * min(4, int((re.search(r"\d$", name) or ["1"])[0]) or 1) + " " if head and name.startswith(("heading", "제목", "title")) else ""
            lines = [mark + " ".join(x for x in (label, " ".join(body.split("\n")) if mark else body) if x)]
        more = [line for box in boxes for line in self.blocks(box, False)]
        for kind, note in notes:
            if note is not None and (said := " ".join(self.blocks(note, False))):
                more.append(f"{kind}: {said}")
        self.last = lines[-1].split("\n")[-1] if lines else self.last
        return lines, more

    def rest(self):
        """뒤에 이을 문단이 없어 남은 글"""
        left, self.carry = self.carry.strip(), ""
        return [left] if left else []

    def cell(self, tc):
        """(칸의 글, 칸 안에 든 표와 글상자의 줄)"""
        out, more = [], []
        for x in self._children(tc):
            if x.tag == W + "p":
                lines, extra = self.paragraph(x, False)
                out, more = out + lines, more + extra
            else:
                more += self.table(x)
        out += self.rest()
        return " ".join(" ".join(out).split()), more

    def table(self, tbl):
        """표의 한 줄을 그 줄만 읽어도 뜻이 통하게 적는다. 제목 줄이 분명하면 칸마다 제목을 붙인다."""
        from docx.table import Table
        read, rows, more = {}, [], []
        for row in Table(tbl, self.doc).rows:
            line = []
            for tc in dict.fromkeys(c._tc for c in row.cells):          # 합친 칸만 한 번 적고, 값이 같은 이웃 칸은 남긴다
                if tc not in read:
                    read[tc], extra = self.cell(tc)
                    more += extra
                line.append(read[tc])
            rows.append(line)
        head = rows[0] if rows else []
        if len(rows) > 1 and len(head) > 2 and all(head) and len(set(head)) == len(head) and not re.search(r"\d", "".join(head)) and all(len(r) == len(head) for r in rows):
            rows = [[f"{h}: {c}" for h, c in zip(head, r) if c] for r in rows[1:]]
        return [" | ".join(c for c in r if c) for r in rows if any(r)] + more

    def _children(self, node):
        """문단과 표만. 내용 상자(sdt)나 고친 흔적으로 싸인 것은 풀어서 본다."""
        for x in node:
            if x.tag in (W + "p", W + "tbl"):
                yield x
            elif x.tag in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins", W + "moveTo"):
                yield from self._children(x)

    def blocks(self, node, head=True):
        out = []
        for x in self._children(node):
            if x.tag == W + "tbl":
                out += self.table(x)
            else:
                lines, more = self.paragraph(x, head)
                out += lines + more
        return out + self.rest()

    def edges(self):
        """머리말과 바닥글의 줄. 쪽마다 되풀이되는 같은 줄은 한 번만 준다. 안전에 관한 줄인지 낱말로 가리지 않고 모두 보인다."""
        out = {}
        for rel in self.doc.part.rels.values():
            if not rel.is_external and rel.reltype.endswith(("/header", "/footer")) and rel.rId in self._used():
                for block in self.blocks(rel.target_part.element, False):
                    for x in filter(str.strip, block.split("\n")):
                        out.setdefault(" ".join(x.split()), "머리말" if rel.reltype.endswith("/header") else "바닥글")
        return [{"kind": k, "text": x} for x, k in out.items() if not _PAGE_ONLY.fullmatch(x)]

    def _used(self):
        return {x.get(R + "id") for x in self.doc.element.body.iter(W + "headerReference", W + "footerReference")}


EDGES = "# 머리말과 바닥글"             # studio.js 의 edges 가 담당자가 고른 줄을 이 제목 아래에 넣는다
# 쪽 번호만 있는 줄. 이것만 묻지 않고 뺀다. ‘☎ 119’처럼 조금이라도 다르면 보인다
_PAGE_ONLY = re.compile(r"(?i)[-–\s]*(?:page|쪽|페이지)?\s*(?!11[29]\b)\d{0,4}\s*(?:(?:/|of|중)\s*\d{1,4})?\s*(?:쪽|페이지|page)?[-–\s]*")


def read(doc, names):
    """(줄 목록, 안내 목록, 보이지 않는 글, 머리말과 바닥글의 줄). names 는 압축 안의 파일 이름"""
    r = Reader(doc)
    out, notes = r.blocks(doc.element.body), []
    if edges := r.edges():
        notes.append(f"쪽마다 되풀이되는 머리말과 바닥글 {len(edges)}줄은 본문에 넣지 않았습니다. 아래에서 모두 읽고 넣을지 뺄지 정해 주세요.")
    if r.toc:
        notes.append(f"목차 {len(r.toc)}줄은 본문과 겹쳐 넣지 않았습니다.")
    if r.number.odd:
        notes.append("몇몇 자동 번호는 모양을 그대로 옮기지 못해 1, 2, 3으로 적었습니다. 본문에서 번호를 확인해 주세요.")
    if r.signs:
        notes.append(f"글자가 아닌 특수 기호 {r.signs}개는 읽지 못했습니다. 뜻이 있는 기호라면 본문에 말로 적어 주세요.")
    if r.math:
        notes.append("수식은 글자만 옮겼습니다. 분수나 위아래 첨자가 맞는지 확인해 주세요.")
    if n := sum(bool(re.match(r"word/(diagrams/data|charts/chart)\d*\.xml", x)) for x in names):
        notes.append(f"도형 그림이나 차트 {n}개 안의 글은 읽지 못했습니다. 필요한 내용은 본문에 직접 적어 주세요.")
    bare = lambda s: re.sub(r"\s", "", s)              # 읽은 글이 어디에든 있는지만 본다. 모자라면 알려 주는 용도다
    body = bare("".join(out))
    r.hidden += [{"kind": "본문에 없는 목차 줄", "text": x, "after": ""} for x in dict.fromkeys(" ".join(t.split()) for t in r.toc) if bare(re.sub(r"[\s.·…]*\d*$", "", x)) not in body]
    # 그래도 순서대로 읽지 못한 글이 있으면 말없이 버리지 않고 하나씩 보여 준다
    have = body + bare("".join(x["text"] for x in r.hidden))
    lines = [r.text(p)[0] for p in doc.element.body.iter(W + "p") if not any(a.tag.endswith("}Fallback") for a in p.iterancestors()) and not re.match(r"(?i)toc", _val(p.find(W + "pPr"), "pStyle") or "")]
    r.hidden += [{"kind": "자리를 찾지 못한 글", "text": " ".join(t.split()), "after": ""} for t in dict.fromkeys(lines) if t and bare(t) not in have]
    kinds = [x["kind"] for x in r.hidden]
    if kinds:
        notes.append("원본 화면에 보이지 않거나 자리를 알 수 없는 글은 본문에 넣지 않았습니다: " + ", ".join(f"{k} {kinds.count(k)}곳" for k in dict.fromkeys(kinds)) + ". 아래에서 모두 읽고 넣을지 뺄지 정해 주세요.")
    return out, notes, r.hidden, edges
