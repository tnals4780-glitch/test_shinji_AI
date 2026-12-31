"""직원 화면 꾸미기: 로고(이름, 소개 문구, 글자색, 글자체, 그림)와 큰 그림(홈 배너, 로그인 화면). 운영자가 설정에서 바꾸면 바로 쓰인다."""
import base64
import io
import json
import re
import time

from PIL import ImageOps

from .accounts import admin_event
from .db import Problem
from .photos import _open, seen

FIRST = {"name": "첫출근", "slogan": "신입 직원 안전 교육", "color": "#222222", "font": "round", "show": "text", "image": "", "wide": 1}
# home, gate: 바꾼 그림의 번호. 비어 있으면 처음 그림(art/team.webp). *_at: 그림에서 보일 높이(0 맨 위, 100 맨 아래). label, title 이 비어 있으면 지금 할 교육이 나온다
PLAIN = {"label": "", "title": "", "back": "#2738b8", "home": "", "home_at": 22, "gate": "", "gate_at": 60}
FONTS = {"round": "둥근 제목체", "plain": "기본체"}
SHOWS = {"text": "글자만", "both": "그림과 글자", "image": "그림만"}
_now = {"at": None, "v": FIRST | {"banner": PLAIN}}      # 저장소가 멈춰도 오류 화면에는 마지막 로고가 나온다


def look(database):
    """지금 로고. 그림 자체는 빼고 그림 번호(image)만 있다."""
    if _now["at"] is None:
        try:
            with database.tx() as db:
                kept = {r["key"]: json.loads(r["value"]) for r in db.execute("SELECT key, value FROM settings WHERE key IN ('brand', 'banner')")}
        except Exception:
            return _now["v"]
        _now.update(at=time.monotonic(), v=FIRST | kept.get("brand", {}) | {"banner": PLAIN | kept.get("banner", {})})
    return _now["v"]


def forget():
    """저장이 끝난 뒤 부른다. 다음 화면이 새로 읽는다."""
    _now["at"] = None


def css(v):
    b = v["banner"]
    art = f"background-image:url(/brand/gate?v={b['gate']});" if b["gate"] else ""
    return f".logo.own,.gate h1.logo.own{{color:{v['color']}!important}}.gate .art{{{art}background-position:50% {b['gate_at']}%}}"


def stamp(v):
    """바뀌면 꾸밈 파일을 새로 받게 하는 번호."""
    return f"{v['color'][1:]}-{v['banner']['gate']}-{v['banner']['gate_at']}"


def picture(db, which="brand_image"):
    row = db.execute("SELECT value FROM settings WHERE key = %s", (which,)).fetchone()
    return row and base64.b64decode(row["value"])


def _text(value, high, label, need):
    text = " ".join((value or "").split())
    if need and not seen(text) or len(text) > high:
        raise Problem(400, f"{label}은 {'1자에서 ' if need else ''}{high}자까지 쓸 수 있습니다.")
    return text


def _put(db, key, value):
    db.execute("INSERT INTO settings(key, value) VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


def save(db, admin, old, form, data):
    """data: 새로 고른 그림 파일. 비어 있으면 있던 그림을 그대로 쓴다."""
    v = {"name": _text(form.get("name"), 12, "이름", True), "slogan": _text(form.get("slogan"), 30, "소개 문구", False), "color": form.get("color", "").lower(), "font": form.get("font"), "show": form.get("show"),
         "image": old["image"], "wide": old["wide"]}
    if not re.fullmatch(r"#[0-9a-f]{6}", v["color"]) or v["font"] not in FONTS or v["show"] not in SHOWS:
        raise Problem(400, "고른 값을 확인하세요.")
    if data:
        if len(data) > 3_000_000:
            raise Problem(400, "그림이 너무 큽니다. 3MB 아래로 줄여 주세요.")
        try:
            im = ImageOps.exif_transpose(_open(data)).convert("RGBA")
            im = im.crop(im.getchannel("A").getbbox())      # 둘레의 투명한 여백을 걷어 내야 화면에서 작아 보이지 않는다
            im.thumbnail((800, 400))
            out = io.BytesIO()
            im.save(out, "WEBP", quality=90)
        except Exception:
            raise Problem(400, "JPG, PNG, WEBP 그림만 쓸 수 있습니다.")
        _put(db, "brand_image", base64.b64encode(out.getvalue()).decode())
        v["image"], v["wide"] = str(time.time_ns()), round(im.width / im.height, 2)
    if v["show"] != "text" and not v["image"]:
        raise Problem(400, "로고 그림을 먼저 고르세요.")
    _put(db, "brand", json.dumps(v, ensure_ascii=False))
    admin_event(db, admin["id"], "로고 변경", v["name"])


def reset(db, admin):
    db.execute("DELETE FROM settings WHERE key IN ('brand', 'brand_image')")
    admin_event(db, admin["id"], "로고 변경", "처음 모양으로")


def _large(data):
    if len(data) > 15_000_000:
        raise Problem(400, "그림이 너무 큽니다. 15MB 아래로 줄여 주세요.")
    try:
        im = ImageOps.exif_transpose(_open(data)).convert("RGB")
        im.thumbnail((1800, 1800))
        out = io.BytesIO()
        im.save(out, "WEBP", quality=84)
    except Exception:
        raise Problem(400, "JPG, PNG, WEBP 그림만 쓸 수 있습니다.")
    return base64.b64encode(out.getvalue()).decode()


def save_banner(db, admin, old, form, files):
    """files: {"home": 그림, "gate": 그림}. 비어 있으면 있던 그림을 그대로 쓴다."""
    b = {"label": _text(form.get("label"), 16, "작은 글", False), "title": _text(form.get("title"), 30, "큰 글", False), "back": form.get("back", "").lower(), "home": old["home"], "gate": old["gate"]}
    if not re.fullmatch(r"#[0-9a-f]{6}", b["back"]):
        raise Problem(400, "고른 값을 확인하세요.")
    for k in ("home_at", "gate_at"):
        at = form.get(k, "")
        if not re.fullmatch(r"[0-9]{1,3}", at) or int(at) > 100:
            raise Problem(400, "고른 값을 확인하세요.")
        b[k] = int(at)
    for k in ("home", "gate"):
        if files.get(k):
            _put(db, "banner_" + k, _large(files[k]))
            b[k] = str(time.time_ns())
    _put(db, "banner", json.dumps(b, ensure_ascii=False))
    admin_event(db, admin["id"], "배너 변경", b["title"] or "그림과 색")


def reset_banner(db, admin):
    db.execute("DELETE FROM settings WHERE key IN ('banner', 'banner_home', 'banner_gate')")
    admin_event(db, admin["id"], "배너 변경", "처음 모양으로")
