"""담당자가 올린 사진과 매뉴얼 파일 속 그림. 어떤 공정이든 이 사진으로 장면을 만든다."""
import hashlib
import io
import re
import unicodedata

from PIL import Image, ImageOps

from . import extract
from .accounts import admin_event
from .db import Problem

def seen(text):
    """눈에 보이는 글자 수. 폭 없는 글자나 채움 글자만 있는 글은 빈 글로 본다."""
    return sum(unicodedata.category(c)[0] not in "CZM" and c not in "\u115f\u1160\u3164\uffa0\u2800" for c in text)


KINDS = ("장소", "설비", "부품", "도구", "보호구", "바른 예", "틀린 예")
MAX = 100
KEY = re.compile(r"photo_[0-9]{1,18}")
UPLOAD = ("JPEG", "PNG", "WEBP")
INSIDE = (*UPLOAD, "GIF", "BMP", "TIFF", "JPEG2000")          # 매뉴얼 파일 속 그림에 흔한 형식
# 이름만 보고 종류를 짐작한다. 특정 공정의 낱말은 넣지 않는다. 담당자가 확인하기 전에는 쓰지 않는다.
_GUESS = (("틀린 예", r"틀린|잘못|나쁜|금지|위반|불량"), ("바른 예", r"바른|올바른|옳은|좋은|정상|모범"),
          ("보호구", r"안전모|장갑|보안경|마스크|안전화|귀마개|앞치마|보호구|보호복|안전대"),
          ("도구", r"렌치|드라이버|망치|집게|칼$|가위|측정기|저울|공구|자$|브러시|빗자루|걸레|사다리|수레"),
          ("장소", r"(실|장|구역|통로|창고|입구|출구|복도|라인|작업대|자리|현장|전경)$"), ("설비", r"(기|기계|장치|설비|탱크|펌프|컨베이어|로봇|차)$"))
_CAPTION = re.compile(r"^\s*[\[<(]?\s*(?:그림|사진)\s*\d+(?:[-.]\d+)*\s*[\]>).:]?\s*(\S.{1,50}?)\s*$", re.M)


def guess(name):
    return next((k for k, p in _GUESS if re.search(p, name)), "부품")


def tidy_name(filename):
    """파일 이름에서 이름을 얻는다. 카메라가 붙인 이름이면 비워 둔다."""
    name = re.sub(r"\.[^.]+$", "", filename.replace("\\", "/").rsplit("/", 1)[-1])
    name = re.sub(r"^\d+[\s_.-]+|[\s_-]*\(?\d+\)?$", "", re.sub(r"[_]+", " ", name)).strip()
    return "" if re.fullmatch(r"(?i)(img|dsc|dscn|image|photo|kakaotalk|screenshot|scan|캡처|사진|그림)?[\s\d_-]*(photo)?[\s\d_-]*", name) else name[:40]


def _open(data, formats=UPLOAD):
    """이름이 아니라 내용으로 형식을 가린다."""
    im = Image.open(io.BytesIO(data), formats=formats)
    if im.width * im.height > 60_000_000:
        raise ValueError("too large")
    return im


def _inside(name, data):
    """매뉴얼 파일 속 그림을 하나씩 꺼낸다. (그림, 이름, 쪽)"""
    kind = name.rsplit(".", 1)[-1].lower()
    if len(data) > extract.MAX_FILE:
        raise Problem(400, "파일이 20MB를 넘습니다.")
    if kind == "pdf":
        from pypdf import PdfReader
        for n, page in enumerate(PdfReader(io.BytesIO(data)).pages[:extract.MAX_PAGES], 1):
            captions = _CAPTION.findall(page.extract_text() or "")
            for k, im in enumerate(page.images):
                yield im.data, captions[k] if k < len(captions) else "", n
    elif kind == "docx":
        import docx
        extract.unzip(data)
        doc = docx.Document(io.BytesIO(data))
        rows = list(doc.element.body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"))
        texts = ["".join(t.text or "" for t in p.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")) for p in rows]
        for i, p in enumerate(rows):
            for blip in p.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip"):
                part = doc.part.related_parts.get(blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"))
                if part:
                    yield part.blob, next((m[1] for t in texts[i:i + 2] + texts[max(i - 1, 0):i] if (m := _CAPTION.match(t))), ""), None
    elif kind == "hwpx":
        z = extract.unzip(data)
        for n in z.namelist():
            if n.startswith("BinData/"):
                yield z.read(n), "", None


def from_file(name, data):
    """매뉴얼 파일 속 그림. [(저장할 그림, 이름, 쪽)] 로고처럼 작은 그림과 되풀이되는 그림은 뺀다.
    한 장씩 꺼내 바로 줄여서 들고 있고, 꺼낸 양이 한도를 넘으면 거기서 멈춘다."""
    out, seen, total = [], set(), 0
    try:
        for raw, caption, page in _inside(name, data):
            total += len(raw)
            if total > extract.MAX_UNZIPPED or len(out) >= MAX:
                break
            mark = hashlib.sha256(raw).digest()
            try:
                if mark not in seen and min(_open(raw, INSIDE).size) >= 120:
                    out.append((redraw(raw, INSIDE), caption, page))
            except Exception:
                continue
            seen.add(mark)
    except Exception:           # 글은 이미 읽었으므로 그림을 못 꺼내도 등록은 이어 간다
        pass
    return out


def redraw(data, formats=UPLOAD):
    """새로 그려 저장하므로 촬영 위치와 기기 정보가 남지 않는다. 잘린 부분이 없게 남는 자리는 어둡게 채운다."""
    im, out = ImageOps.exif_transpose(_open(data, formats)).convert("RGB"), io.BytesIO()
    im = ImageOps.pad(im, (1200, 800), Image.LANCZOS, color="#18211e") if not .9 < im.width / im.height < 2.2 else ImageOps.fit(im, (1200, 800), Image.LANCZOS)
    im.save(out, "WEBP", quality=85)
    return out.getvalue()


def add(db, folder, manual_id, user_id, data, name, kind=None, origin="upload", page=None, state="new"):
    """origin 이 manual 이면 from_file 이 이미 다시 그린 그림이다."""
    try:
        picture = data if origin == "manual" else redraw(data)
    except Exception:
        raise Problem(400, "읽을 수 없는 사진입니다. JPG, PNG, WEBP 사진을 올려 주세요.") from None
    if len(keys(db, manual_id)) >= MAX:
        raise Problem(400, f"매뉴얼마다 사진은 {MAX}장까지 올릴 수 있습니다.")
    name = " ".join(name.split())[:40]
    pid = db.execute("INSERT INTO photos(manual_id, name, kind, state, origin, page, uploaded_by) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                     (manual_id, name, kind if kind in KINDS else guess(name), state, origin, page, user_id)).fetchone()["id"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"photo_{pid}.webp").write_bytes(picture)
    return f"photo_{pid}"


def listing(db, manual_id):
    return db.execute("SELECT *, 'photo_' || id AS key FROM photos WHERE manual_id = %s AND state <> 'removed' ORDER BY id", (manual_id,)).fetchall()


def keys(db, manual_id):
    return [p["key"] for p in listing(db, manual_id)]


def usable(db, manual_id):
    """담당자가 이름과 종류를 확인한 사진만 로컬 AI에게 넘긴다."""
    return [{k: p[k] for k in ("key", "name", "kind")} for p in listing(db, manual_id) if p["state"] == "ok"]


def removed(db, manual_id):
    return db.execute("SELECT id, name, at FROM photos WHERE manual_id = %s AND state = 'removed' ORDER BY id", (manual_id,)).fetchall()


def erase(db, folder, user_id, manual_id, title):
    """‘쓰지 않음’으로 뺀 사진을 기록과 파일 모두 완전히 지운다."""
    gone = [r["id"] for r in db.execute("DELETE FROM photos WHERE manual_id = %s AND state = 'removed' RETURNING id", (manual_id,))]
    if gone:
        admin_event(db, user_id, "사진 완전히 지우기", title, f"{len(gone)}장")
    wipe(folder / f"photo_{pid}.webp" for pid in gone)


def wipe(files):
    try:
        for file in files:
            file.unlink(missing_ok=True)
    except PermissionError:
        raise Problem(409, "누군가 보고 있는 파일이라 지우지 못했습니다. 잠시 뒤 다시 지워 주세요.") from None


def crossed(db, manual_id, form):
    """화면을 연 뒤 다른 사람이 이름이나 종류를 고친 사진. was_번호 는 화면을 열 때의 값이다."""
    return [p["id"] for p in listing(db, manual_id) if (was := form.get(f"was_{p['id']}")) is not None and was != stamp(p)]


def vanished(db, manual_id, form):
    """화면을 연 뒤 다른 사람이 ‘쓰지 않음’으로 뺀 사진. 내가 고쳐 적은 값이 말없이 버려지지 않게 알린다. [내가 적은 이름]"""
    here = {str(p["id"]) for p in listing(db, manual_id)}
    return [form.get(f"name_{k[4:]}") or v.partition("|")[2] or "이름 없는 사진" for k, v in form.items()
            if k.startswith("was_") and k[4:] not in here and not form.get(f"drop_{k[4:]}")]


def stamp(p):
    return f"{p['kind']}|{p['name']}"


def keep(db, manual_id, form):
    """확인을 마치기 전에 고치던 이름과 종류만 적어 둔다. 그사이 다른 사람이 고친 사진은 그대로 두고 그 수를 돌려준다."""
    skip = crossed(db, manual_id, form)
    for p in listing(db, manual_id):
        if p["id"] in skip:
            continue
        name, kind = form.get(f"name_{p['id']}"), form.get(f"kind_{p['id']}")
        if name is not None and kind in KINDS:
            db.execute("UPDATE photos SET name = %s, kind = %s WHERE id = %s", (" ".join(name.split())[:40] or p["name"], kind, p["id"]))
    return len(skip)


def confirm(db, manual_id, form):
    """확인 화면에서 온 값. name_번호, kind_번호, drop_번호"""
    for p in listing(db, manual_id):
        name, kind = form.get(f"name_{p['id']}"), form.get(f"kind_{p['id']}")
        if name is None:
            continue
        name = " ".join(name.split())[:40]
        if form.get(f"drop_{p['id']}"):
            if db.execute("""SELECT 1 FROM courses c JOIN manual_versions v ON v.id = c.version_id WHERE v.manual_id = %s
                    AND c.state <> 'retired' AND c.content::text LIKE %s LIMIT 1""", (manual_id, f'%"{p["key"]}"%')).fetchone():
                raise Problem(409, f"‘{p['name'] or p['key']}’ 사진은 콘텐츠에 쓰이고 있어 뺄 수 없습니다. 먼저 콘텐츠에서 다른 사진으로 바꿔 주세요.")
            db.execute("UPDATE photos SET state = 'removed' WHERE id = %s", (p["id"],))
        elif seen(name) < 2 or kind not in KINDS:
            raise Problem(400, "쓸 사진마다 이름을 2자 이상 적어 주세요. 쓰지 않을 사진은 ‘쓰지 않음’에 표시하세요.")
        else:
            db.execute("UPDATE photos SET name = %s, kind = %s, state = 'ok' WHERE id = %s", (name, kind, p["id"]))
