"""올린 매뉴얼 파일에서 글자를 꺼낸다. 쪽을 아는 파일은 [쪽 N] 줄을 넣어 근거 위치를 남긴다."""
import collections
import io
import re
import secrets
import threading
import time
import zipfile

from . import facts as F
from . import lines, word
from .db import Problem

MAX_FILE, MAX_UNZIPPED, MAX_PAGES = 20_000_000, 80_000_000, 300
HELP = {
    "hwp": "한글(.hwp) 파일은 바로 읽지 못합니다. 한글에서 ‘다른 이름으로 저장’으로 .hwpx 나 PDF, 텍스트로 저장해 다시 올려 주세요.",
    "doc": "옛 워드(.doc) 파일은 바로 읽지 못합니다. 워드에서 .docx 로 저장해 다시 올려 주세요.",
    "scan": "이 PDF에는 글자가 없습니다. 종이를 스캔한 그림으로 보입니다. 글자를 알아보는 기능(OCR)은 아직 없으니, 원본 문서를 올리거나 아래 본문 칸에 필요한 절만 직접 옮겨 적어 주세요.",
}


def unzip(data):
    """풀린 크기가 한도 안일 때만 연다."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
            raise Problem(400, "압축을 풀면 너무 큰 파일입니다. 그림을 빼고 저장하거나 나누어 올려 주세요.")
        return z
    except zipfile.BadZipFile:
        raise Problem(400, "파일이 손상되었거나 암호가 걸려 있습니다. 암호를 풀고 다시 저장해 주세요.") from None


def _look(page):
    """(글, 한 줄에 들어갈 너비(한글 한 글자가 2). 글자 크기와 왼쪽 여백으로 셈하고 모르면 0)"""
    from pypdf import mult
    size, left = collections.Counter(), []

    def see(text, cm, tm, font, points):
        if text.strip():
            m = mult(tm, cm)
            size[round(points * abs(m[3] or m[1]), 1)] += len(text.strip())
            left.append(m[4])
    text = page.extract_text(visitor_text=see) or ""
    big = size.most_common(1)[0][0] if size else 0
    return text, max(0, float(page.mediabox.width) - 2 * max(0, min(left))) / big * 2 if big else 0


def _pdf(data):
    from pypdf import PdfReader
    from pypdf.errors import DependencyError, PyPdfError
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise Problem(400, "암호가 걸린 PDF입니다. 암호를 풀고 다시 올려 주세요.")
        if len(reader.pages) > MAX_PAGES:
            raise Problem(400, f"{MAX_PAGES}쪽까지 읽을 수 있습니다. 나누어 올려 주세요.")
        looks = [_look(p) for p in reader.pages]
    except DependencyError:         # AES 암호는 따로 까는 모듈이 있어야 푼다
        raise Problem(400, "암호가 걸린 PDF입니다. 암호를 풀고 다시 올려 주세요.") from None
    except PyPdfError:
        raise Problem(400, "PDF를 읽지 못했습니다. 다른 이름으로 다시 저장해 보거나 본문을 직접 붙여 넣어 주세요.") from None
    pages, asks = lines.join([_clean(text).split("\n") for text, _ in looks], [x for _, x in looks])
    empty = [n for n, p in enumerate(pages, 1) if len("".join(p)) < 10]
    if len(empty) == len(pages):
        raise Problem(400, HELP["scan"])
    notes = [f"{', '.join(map(str, empty[:10]))}{f' 외 {len(empty) - 10}' if len(empty) > 10 else ''}쪽에는 글자가 없습니다. 그림이나 스캔이면 필요한 내용을 직접 적어 주세요."] if empty else []
    return "\n".join(x for n, p in enumerate(pages, 1) if p for x in (f"[쪽 {n}]", *p)), notes, asks


def _docx(data):
    import docx
    names = unzip(data).namelist()
    try:
        doc = docx.Document(io.BytesIO(data))
    except Exception:
        raise Problem(400, "워드 파일을 읽지 못했습니다. .docx 로 다시 저장해 주세요.") from None
    out, more, hidden, edges = word.read(doc, names)
    notes = ["워드 파일에는 쪽 번호가 남지 않아 근거에 쪽 대신 절 이름을 씁니다.", *more]
    if doc.inline_shapes:
        notes.append(f"그림 {len(doc.inline_shapes)}개는 올린 뒤 사진 후보로 보여 줍니다. 그림 속 글은 읽지 못하니 필요하면 직접 적어 주세요.")
    return "\n".join(out), notes, [], hidden, edges


def _hwpx(data):
    from defusedxml import ElementTree
    z, out = unzip(data), []
    names = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)), key=lambda n: int(re.search(r"\d+", n)[0]))
    try:
        plain, auto = [], set()          # 자동 번호가 걸린 문단 모양. 번호 글자는 파일에 없다
        if "Contents/header.xml" in z.namelist():
            for x in ElementTree.fromstring(z.read("Contents/header.xml")).iter():
                if x.tag.endswith("}paraPr") and any(y.tag.endswith("}heading") and y.get("type") in ("NUMBER", "OUTLINE") for y in x.iter()):
                    auto.add(x.get("id"))
        for name in names:
            for p in ElementTree.fromstring(z.read(name)).iter():
                if p.tag.endswith("}p"):
                    text = "".join("".join(t.itertext()) for run in p if run.tag.endswith("}run") for t in run if t.tag.endswith("}t"))
                    if text.strip():
                        out.append(text.strip())
                        if p.get("paraPrIDRef") in auto:
                            plain.append(text.strip())
    except Exception:
        raise Problem(400, "한글(.hwpx) 파일을 읽지 못했습니다. PDF로 저장해 다시 올려 주세요.") from None
    lost = [f"자동으로 매긴 번호가 빠진 줄이 {len(plain)}개 있습니다. ‘2번 단계’처럼 번호로 부르는 문장이 있으면 본문에 번호를 적어 주세요: " + " / ".join(x[:40] for x in plain[:10])] if plain else []
    return "\n".join(out), [*lost, "한글 파일에서는 글자만 읽었습니다. 쪽 번호는 남지 않고, 그림은 올린 뒤 사진 후보로 보여 줍니다."]


def _text(data):
    wide = data[:2] in (b"\xff\xfe", b"\xfe\xff")           # UTF-16은 아무 파일이나 글자로 읽히므로 표시가 있을 때만
    for encoding in ("utf-16",) if wide else ("utf-8-sig", "cp949"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if encoding != "cp949" or len(re.findall(r"[\u4e00-\u9fff\uf900-\ufaff]", text)) <= len(re.findall(r"[가-힣]", text)) * .2:     # 깨진 UTF-8을 CP949로 읽으면 한자가 쏟아진다
            return text, []
    raise Problem(400, "글자 형식을 알 수 없는 텍스트 파일입니다. UTF-8로 저장해 다시 올려 주세요.")


def _clean(text):
    return re.sub(r"[\x00-\x08\x0e-\x1f\x7f]", "", re.sub(r"\r\n|[\r\x0b\x0c\x85\u2028\u2029]", "\n", text)).strip()


KEPT = {"edges": "머리말과 바닥글", "hidden": "원본 화면에 보이지 않던 글"}
JOINED = {"joints": ("한 문장인지 확인할 줄", False), "spaces": ("띄어쓰기만 확인할 줄", True)}
AGAIN = "파일을 다시 골라 주세요. 이 파일에서 따로 확인할 줄이 있었는지 앱에 남은 기록이 없습니다(하루가 지났거나 앱을 다시 켰습니다). 쓰던 본문은 아래에 그대로 있으니, 고친 곳은 따로 복사해 두세요."


class Readings:
    """파일에서 글자를 꺼낼 때 담당자가 정해야 할 줄을 서버가 적어 둔다. 등록할 때 화면이 보낸 ‘물을 줄이 없음’을 믿지 않고 이것으로 본다.
    본문이 들어 있어 디스크에 남기지 않는다. 기록이 사라지면 파일을 다시 고르게 한다."""
    def __init__(self, most=200, hours=24):
        self.lock, self.rows, self.most, self.long = threading.Lock(), [], most, hours * 3600

    def _lines(self, text):
        return {k for x in text.split("\n") if len(k := F.same_key(x.lstrip("# "))) > 3}

    def add(self, user_id, name, got):
        text, _, asks, hidden, edges = got
        with self.lock:
            now = time.monotonic()
            self.rows = [x for x in self.rows if now - x["at"] < self.long][-self.most + 1:] + [
                {"id": (key := secrets.token_urlsafe(12)), "at": now, "user": user_id, "name": name, "lines": self._lines(text), "asks": asks, "hidden": hidden, "edges": edges}]
        return key

    def find(self, user_id, key, name, text):
        """이 본문이 나온 기록. 추출할 때 준 번호로 잇는다. 번호가 없거나 남의 것이거나 다른 글이나 다른 이름의 파일에 준 번호이면, 이름이 같거나 글이 절반 넘게 같은 기록을 모두 돌려준다.
        본문이 같은 파일이 여럿이면 어느 것인지 가릴 수 없으므로 하나라도 정하지 않은 줄이 있으면 등록할 수 없다."""
        mine = self._lines(text)
        near = lambda x: bool(x["lines"]) and 2 * len(x["lines"] & mine) >= min(len(x["lines"]), len(mine) or 1)
        with self.lock:
            rows = [x for x in self.rows if x["user"] == user_id and time.monotonic() - x["at"] < self.long]
        if key and (own := [x for x in rows if x["id"] == key and x["name"] == name and near(x)]):
            return own
        return [x for x in rows if name and x["name"] == name or near(x)]

    def done(self, found):
        """등록을 마쳤다. 이 본문으로 다음에 직접 고친 개정본을 낼 때 다시 묻지 않는다. 같은 파일을 두 번 골랐으면 물을 줄도 같으므로 함께 지운다."""
        what = lambda x: [x[k] for k in ("user", "name", "lines", "asks", "hidden", "edges")]
        with self.lock:
            self.rows = [x for x in self.rows if not any(what(x) == what(y) for y in found)]


def settled(name, data, text, form, known=()):
    """파일에서 본문에 넣지 않은 줄과 가릴 수 없던 줄을 담당자가 정했는지 본다. 화면을 거치지 않고 보낸 요청도 여기서 막힌다.
    data: 함께 온 파일, known: 서버가 적어 둔 기록들. form 의 edges 와 hidden: picked(넣을 줄을 골랐습니다), none(모두 빼도 됩니다). 까닭이나 빈 글을 돌려준다."""
    source = form.get("source_file", "")
    if not data and not known and source.lower().endswith((".docx", ".pdf")):
        return AGAIN
    got = extract(name, data) if data else None
    for seen in filter(None, (got and {"asks": got[2], "hidden": got[3], "edges": got[4]}, *known)):
        for key, what in KEPT.items():
            said, rows = form.get(key, ""), seen[key]
            if rows and said not in ("picked", "none"):
                return f"파일에서 {F.josa(what, '을/를')} 어떻게 할지 정하지 않았습니다. 파일을 다시 골라 줄을 모두 읽고, ‘넣을 줄을 골랐습니다’나 ‘모두 빼도 됩니다’를 눌러 주세요."
            if said == "picked" and rows and not any(F.same_key(x["text"]) in F.same_key(text) for x in rows):
                return f"{F.josa(what, '을/를')} 골랐다고 했지만 본문에 들어간 줄이 없습니다. 필요한 줄의 ‘본문에 넣기’를 누르거나 ‘모두 빼도 됩니다’를 골라 주세요."
        for key, (what, small) in JOINED.items():
            if form.get(key) != "ok" and any(bool(x.get("small")) == small for x in seen["asks"]):
                return f"PDF에서 {F.josa(what, '을/를')} 아직 확인하지 않았습니다. 파일을 다시 골라 원본과 견주어 보고 확인했다고 표시해 주세요."
    return ""


def extract(name, data):
    """(본문, 안내 목록, 담당자가 확인할 줄, 원본 화면에 보이지 않던 글, 머리말과 바닥글에서 온 줄)"""
    kind = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if kind in ("hwp", "doc"):
        raise Problem(400, HELP[kind])
    if not data or len(data) > MAX_FILE:
        raise Problem(400, "빈 파일이거나 20MB가 넘습니다.")
    reader = {"pdf": _pdf, "docx": _docx, "hwpx": _hwpx, "txt": _text, "md": _text}.get(kind)
    if reader is None:
        raise Problem(400, "PDF, 워드(.docx), 한글(.hwpx), 텍스트(.txt, .md) 파일을 올려 주세요.")
    try:
        text, notes, *more = reader(data)
    except Problem:
        raise
    except Exception:           # 깨진 파일은 읽는 모듈마다 갖가지 오류를 낸다
        raise Problem(400, "파일을 읽지 못했습니다. 일부가 깨졌을 수 있습니다. 원래 프로그램에서 열어 다른 이름으로 다시 저장하거나 본문을 직접 붙여 넣어 주세요.") from None
    text = _clean(text)
    if len(re.sub(r"\[쪽 \d+\]|\s", "", text)) < 20:
        raise Problem(400, HELP["scan"] if kind == "pdf" else "파일에서 글자를 찾지 못했습니다. 본문을 직접 붙여 넣어 주세요.")
    if len(text) > 60_000:
        raise Problem(400, f"본문이 {len(text):,}자입니다. 60,000자까지 한 번에 다룰 수 있으니 장별로 나누어 올려 주세요.")
    return text, notes, *(more + [[], [], []])[:3]
