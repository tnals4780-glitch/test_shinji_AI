"""휴게실 영상: 운영자가 직접 올리고, 이름을 고치고, 차례를 바꾸고, 가리거나 지운다.
매뉴얼에서 만든 자막 영상(videos)과 따로, 회사 소개나 안전 홍보 영상처럼 검수 흐름 없이 운영자가 바로 내보내는 영상이다."""
import uuid

from .accounts import admin_event
from .db import Problem, one

KINDS = {"video/mp4": ".mp4", "video/webm": ".webm"}
MAX_BYTES = 200_000_000


def sniff(head):
    """앞 몇 바이트로 영상 종류를 가린다. 확장자만 믿지 않는다."""
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "video/webm"
    if head[4:8] == b"ftyp":
        return "video/mp4"
    raise Problem(400, "MP4나 WEBM 영상 파일만 올릴 수 있습니다.")


def _save(folder, file):
    if not file or not file.filename:
        raise Problem(400, "영상 파일을 선택하세요.")
    data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise Problem(400, "영상은 200MB까지 올릴 수 있습니다.")
    mime = sniff(data[:16])
    folder.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + KINDS[mime]
    (folder / name).write_bytes(data)
    return name, mime


def _title(title):
    title = (title or "").strip()
    if not 1 <= len(title) <= 80:
        raise Problem(400, "영상 이름을 1~80자로 입력하세요.")
    return title


def listing(db, everyone=False):
    return db.execute(f"""SELECT l.*, u.name AS by_name FROM lounge_videos l LEFT JOIN users u ON u.id = l.created_by
        {'' if everyone else 'WHERE NOT l.hidden'} ORDER BY l.position, l.id DESC""").fetchall()


def add(db, folder, actor_id, title, about, file):
    title = _title(title)
    name, mime = _save(folder, file)
    first = db.execute("SELECT coalesce(min(position), 1) - 1 AS p FROM lounge_videos").fetchone()["p"]      # 새 영상은 맨 앞에
    db.execute("INSERT INTO lounge_videos(title, about, file, mime, position, created_by) VALUES (%s,%s,%s,%s,%s,%s)",
               (title, (about or "").strip()[:300], name, mime, first, actor_id))
    admin_event(db, actor_id, "휴게실 영상 올리기", title)


def change(db, folder, actor_id, vid, action, form, file=None):
    row = one(db, "SELECT * FROM lounge_videos WHERE id = %s FOR UPDATE", (vid,), "영상이 없습니다.")
    gone = None
    if action == "save":
        db.execute("UPDATE lounge_videos SET title = %s, about = %s WHERE id = %s", (_title(form.get("title")), (form.get("about") or "").strip()[:300], vid))
    elif action == "replace":
        name, mime = _save(folder, file)
        db.execute("UPDATE lounge_videos SET file = %s, mime = %s WHERE id = %s", (name, mime, vid))
        gone = row["file"]
    elif action in ("hide", "show"):
        db.execute("UPDATE lounge_videos SET hidden = %s WHERE id = %s", (action == "hide", vid))
    elif action in ("up", "down"):
        rows = listing(db, everyone=True)
        ids = [r["id"] for r in rows]
        i = ids.index(vid); j = i - 1 if action == "up" else i + 1
        if 0 <= j < len(ids):
            ids[i], ids[j] = ids[j], ids[i]
            for n, x in enumerate(ids):
                db.execute("UPDATE lounge_videos SET position = %s WHERE id = %s", (n, x))
    elif action == "delete":
        db.execute("DELETE FROM lounge_videos WHERE id = %s", (vid,))
        gone = row["file"]
    else:
        raise Problem(400, "처리 방법을 선택하세요.")
    if action not in ("up", "down"):
        names = {"save": "휴게실 영상 이름 고치기", "replace": "휴게실 영상 바꾸기", "hide": "휴게실 영상 가리기", "show": "휴게실 영상 보이기", "delete": "휴게실 영상 지우기"}
        admin_event(db, actor_id, names[action], row["title"])
    return gone        # 거래가 끝난 뒤 지울 옛 파일


def drop_file(folder, name):
    if name:
        try:
            (folder / name).unlink(missing_ok=True)
        except OSError:
            pass
