"""실명 게시판. 글쓴이는 언제나 서버가 로그인 계정으로 정한다."""
import base64
import binascii
import io

from PIL import ImageOps

from .accounts import TWIN, admin_event, shown
from .content import ALLOWED, LIVE
from .db import Problem, one
from .photos import _open, seen

REASONS = ("개인정보가 들어 있음", "욕설이나 비방", "사실과 다른 업무 안내", "기타")
RETIRED, GONE, PAGE = "퇴사한 직원", "지운 글", 60
MOST = 1000        # 이미 불러온 범위를 새로 맞출 때 한 번에 주는 가장 많은 글
# 말머리. 공지는 운영자만 쓰고 목록 맨 위에 고정된다
CATEGORIES = {"notice": "공지", "ask": "질문", "free": "자유", "tip": "업무 팁"}
PICTURES, PICTURE_BYTES, PICTURE_SIDE = 3, 3_000_000, 1600     # 글 하나에 붙이는 사진 수, 올리는 사진 크기, 긴 변

# 볼 수 있는 글: 지우거나 가리지 않았고, 글을 쓸 때의 부서 범위에 들며, 매뉴얼에 달린 글이면 지금도 그 매뉴얼을 볼 수 있어야 한다.
# 질문을 지워도 남의 답글이 남아 있으면 질문 자리는 「지운 글」로 남긴다.
VISIBLE = f"""p.hidden_at IS NULL AND p.audience = 'all' AND (cardinality(p.departments) = 0 OR %(dept)s = ANY(p.departments))
  AND (p.deleted_at IS NULL OR EXISTS (SELECT 1 FROM posts a WHERE a.parent_id = p.id AND a.deleted_at IS NULL AND a.hidden_at IS NULL))
  AND (p.manual_id IS NULL OR EXISTS (SELECT 1 FROM manuals m WHERE m.id = p.manual_id AND {ALLOWED}))"""


CONTACT = "비상 연락처 바꾸기"
# 급한 안내에 늘 나오는 글. 운영자가 적는 회사 연락처는 이 아래에 더할 뿐 이 글을 바꾸거나 지울 수 없다
HELP = "지금 곁에 있는 사람과 담당자에게 알리세요. 목숨이 위험하면 119에 전화하세요."


def contact(db):
    """운영자가 적은 비상 연락처. 적지 않았으면 빈 글이다."""
    row = db.execute("SELECT value FROM settings WHERE key = 'emergency_contact'").fetchone()
    return row["value"] if row else ""


def set_contact(db, actor_id, text):
    text = " ".join(text.split())
    if len(text) > 300:
        raise Problem(400, "비상 연락처는 300자까지 적을 수 있습니다.")
    if text == contact(db):
        return
    db.execute("INSERT INTO settings(key, value) VALUES ('emergency_contact', %s) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (text,))
    admin_event(db, actor_id, CONTACT, "직원 찾기 화면", text or "비움")


def retention_days(db):
    return int(one(db, "SELECT value FROM settings WHERE key = 'post_retention_days'")["value"])


def set_retention(db, actor_id, days):
    if not 30 <= days <= 3650:
        raise Problem(400, "보관 기간은 30일에서 3650일 사이로 정하세요.")
    old = retention_days(db)
    db.execute("UPDATE settings SET value = %s WHERE key = 'post_retention_days'", (str(days),))
    admin_event(db, actor_id, "글 보관 기간 변경", f"{old}일에서 {days}일로")


def purge(db):
    """보관 기간이 지난 질문을 답글과 함께 지운다. 지운 글은 30일 뒤에 완전히 지운다. 답글이 남은 질문은 글만 없앤다."""
    days = retention_days(db)
    db.execute("DELETE FROM messages WHERE at < now() - make_interval(days => %s)", (days,))      # 쪽지도 같은 기간만 둔다
    db.execute("DELETE FROM post_images WHERE post_id IS NULL AND at < now() - interval '1 day'")      # 올리고 글에 붙이지 않은 사진
    db.execute("""UPDATE posts SET title = %s, body = '', context = '' WHERE parent_id IS NULL AND body <> '' AND deleted_at < now() - interval '30 days'""", (GONE,))
    db.execute("DELETE FROM post_images i USING posts p WHERE p.id = i.post_id AND p.deleted_at < now() - interval '30 days'")
    return db.execute("""DELETE FROM posts p WHERE
        (parent_id IS NULL AND category <> 'notice' AND created_at < now() - make_interval(days => %(d)s)
         AND NOT EXISTS (SELECT 1 FROM posts r WHERE r.parent_id = p.id AND r.created_at >= now() - make_interval(days => %(d)s)))
        OR deleted_at < now() - interval '30 days' AND NOT EXISTS (SELECT 1 FROM posts r WHERE r.parent_id = p.id AND r.deleted_at IS NULL)""", {"d": days}).rowcount


def _view(row, user):
    """다른 직원에게 나가는 값은 이름, 부서, 캐릭터뿐이다. 이름과 부서가 같은 사람이 있으면 이름 뒤에 번호를 붙인다."""
    if row["deleted_at"]:
        return {"id": row["id"], "title": GONE, "body": "", "context": "", "at": row["created_at"].isoformat(), "mine": False, "gone": True,
                "category": row["category"], "likes": 0, "liked": False, "images": [], "edited": False,
                "author": {"name": "", "department": "", "character": ""}, "replies": row.get("replies", 0)}
    gone = row["retired_at"] is not None
    out = {"id": row["id"], "body": row["body"], "at": row["created_at"].isoformat(), "mine": row["author_id"] == user["id"],
           "likes": row["likes"], "liked": row["liked"], "edited": row["edited_at"] is not None, "staff": row["role"] == "admin",
           "author": {"name": RETIRED if gone else shown(row["name"], row["twin"]), "department": "" if gone else row["department"],
                      "character": "" if gone else row["character"] or "rookie", "avatar": None if gone else row["avatar"]}}
    if row["title"]:
        out |= {"title": row["title"], "context": row["context"], "replies": row.get("replies", 0), "category": row["category"], "images": row["images"], "linked": row["manual_id"] is not None}
    return out


_COLUMNS = f"""p.*, u.name, u.department, u.character, u.avatar, u.retired_at, u.role, {TWIN},
  (SELECT count(*) FROM post_likes l WHERE l.post_id = p.id) AS likes,
  EXISTS (SELECT 1 FROM post_likes l WHERE l.post_id = p.id AND l.user_id = %(uid)s) AS liked,
  ARRAY(SELECT i.id FROM post_images i WHERE i.post_id = p.id ORDER BY i.id) AS images"""
_REPLIES = "(SELECT count(*) FROM posts r WHERE r.parent_id = p.id AND r.deleted_at IS NULL AND r.hidden_at IS NULL)"


def _like_text(q):
    """검색어를 ILIKE 무늬로. %, _ 는 글자 그대로 찾는다."""
    q = " ".join((q or "").split())[:60]
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" if q else None


def list_posts(db, user, manual_id=None, limit=PAGE, before=None, since=None, category=None, q=None, mine=None, sort="new"):
    """새 글부터. before 를 주면 그 번호보다 앞선 글을 이어서 주고, since 를 주면 그 번호까지 한꺼번에 준다(이미 불러온 범위를 새로 맞출 때).
    category: 말머리, q: 제목·내용 검색, mine: wrote(내가 쓴 글) / replied(내가 답한 글), sort: new / likes(도움됐어요 많은 순, 한 쪽만)."""
    if category is not None and category not in CATEGORIES:
        raise Problem(400, "없는 말머리입니다.")
    if mine not in (None, "wrote", "replied") or sort not in ("new", "likes"):
        raise Problem(400, "목록 조건이 올바르지 않습니다.")
    limit = MOST if since is not None else limit
    order = "p.id DESC"
    if sort == "likes":
        order = "(SELECT count(*) FROM post_likes l WHERE l.post_id = p.id) DESC, p.id DESC"
    rows = db.execute(f"""SELECT {_COLUMNS}, {_REPLIES} AS replies
        FROM posts p JOIN users u ON u.id = p.author_id
        WHERE p.parent_id IS NULL AND {VISIBLE} AND (%(mid)s::bigint IS NULL OR p.manual_id = %(mid)s) AND (%(before)s::bigint IS NULL OR p.id < %(before)s)
          AND (%(since)s::bigint IS NULL OR p.id >= %(since)s) AND (%(cat)s::text IS NULL OR p.category = %(cat)s)
          AND (%(q)s::text IS NULL OR p.deleted_at IS NULL AND (p.title ILIKE %(q)s OR p.body ILIKE %(q)s))
          AND (%(mine)s::text IS NULL OR %(mine)s = 'wrote' AND p.author_id = %(uid)s AND p.deleted_at IS NULL
               OR %(mine)s = 'replied' AND EXISTS (SELECT 1 FROM posts r WHERE r.parent_id = p.id AND r.author_id = %(uid)s AND r.deleted_at IS NULL))
        ORDER BY {order} LIMIT %(limit)s""",
                      {"dept": user["department"], "uid": user["id"], "mid": manual_id, "limit": limit, "before": before, "since": since,
                       "cat": category, "q": _like_text(q), "mine": mine}).fetchall()
    return [_view(r, user) for r in rows]


def notices(db, user, limit=3):
    """목록 맨 위에 고정하는 최근 공지."""
    return list_posts(db, user, limit=limit, category="notice")


def _find(db, user, post_id, live=True):
    """글 하나. 답글이면 질문도 볼 수 있어야 한다. live 면 지운 글에는 아무것도 할 수 없다."""
    row = one(db, f"SELECT {_COLUMNS}, 0 AS replies FROM posts p JOIN users u ON u.id = p.author_id WHERE p.id = %(id)s AND {VISIBLE}",
              {"id": post_id, "dept": user["department"], "uid": user["id"]}, "글이 없습니다. 지워졌거나 볼 수 없는 글입니다.")
    if row["parent_id"]:
        _find(db, user, row["parent_id"], live=False)
    if live and row["deleted_at"]:
        raise Problem(404, "지운 글입니다.")
    return row


def thread(db, user, post_id):
    top = _find(db, user, post_id, live=False)
    if top["parent_id"]:
        raise Problem(404, "질문이 아닌 답글 번호입니다.")
    rows = db.execute(f"""SELECT {_COLUMNS} FROM posts p JOIN users u ON u.id = p.author_id
        WHERE p.parent_id = %(id)s AND {VISIBLE} ORDER BY p.created_at, p.id""",
                      {"id": post_id, "dept": user["department"], "uid": user["id"]}).fetchall()
    if top["author_id"] == user["id"]:
        db.execute("UPDATE posts SET seen_at = now() WHERE id = %s", (post_id,))
    return _view(top, user) | {"replies": len(rows), "answers": [_view(r, user) for r in rows]}


def _text(value, low, high, label):
    text = value.strip() if isinstance(value, str) else ""
    if seen(text) < low or len(text) > high:
        raise Problem(400, f"{label}은 {low}자에서 {high}자까지 쓸 수 있습니다.")
    return text


def _throttle(db, user):
    n = db.execute("SELECT count(*) AS n FROM posts WHERE author_id = %s AND created_at > now() - interval '1 minute'",
                   (user["id"],)).fetchone()["n"]
    if n >= 10:
        raise Problem(429, "짧은 시간에 글을 많이 남겼습니다. 1분 뒤에 다시 입력하세요.")


def _place(db, user, context, manual_id):
    """「어디서 막혔나」는 질문을 단 매뉴얼의, 지금 볼 수 있는 게임 제목과 장소일 때만 적는다. 다른 매뉴얼의 부서 전용 제목이 제목 위에 나오지 않게 한다."""
    for r in db.execute(f"SELECT m.id AS manual_id, c.content->>'title' AS title, c.content->'rounds' AS rounds {LIVE} AND c.kind = 'game'", {"dept": user["department"]}):
        if r["manual_id"] == manual_id and context in (r["title"], *(f"{r['title']}, {x['place']}" for x in r["rounds"])):
            return context[:80]
    return ""


def _category(user, category, manual_id=None):
    if manual_id is not None:
        return "ask"                                    # 매뉴얼·게임에서 단 글은 언제나 질문
    category = category or "ask"
    if category not in CATEGORIES:
        raise Problem(400, "말머리를 선택하세요.")
    if category == "notice" and user["role"] != "admin":
        raise Problem(403, "공지는 운영자만 쓸 수 있습니다.")
    return category


def _picture_ids(images):
    if images is None:
        return []
    if not isinstance(images, list) or len(images) > PICTURES or any(type(i) is not int for i in images) or len(set(images)) != len(images):
        raise Problem(400, f"사진은 {PICTURES}장까지 붙일 수 있습니다.")
    return images


def _attach(db, user, post_id, images):
    """글의 사진을 images 로 맞춘다. 이미 붙은 사진은 남기거나 빼고, 새 사진은 내가 올린 것만 붙인다."""
    db.execute("DELETE FROM post_images WHERE post_id = %s AND NOT (id = ANY(%s))", (post_id, images))
    db.execute("UPDATE post_images SET post_id = %s WHERE id = ANY(%s) AND post_id IS NULL AND owner_id = %s", (post_id, images, user["id"]))
    n = db.execute("SELECT count(*) AS n FROM post_images WHERE post_id = %s", (post_id,)).fetchone()["n"]
    if n != len(images):
        raise Problem(400, "올린 사진을 찾지 못했습니다. 사진을 다시 선택하세요.")


def ask(db, user, title, body, manual_id=None, context="", category=None, images=None):
    title, body = _text(title, 2, 80, "제목"), _text(body, 2, 2000, "내용")
    category, images = _category(user, category, manual_id), _picture_ids(images)
    _throttle(db, user)
    scope = []
    if manual_id is not None:                           # 새 판을 승인하는 일과 겹쳐도 화면에서 보던 범위를 넘지 않게 잠그고 읽는다
        scope = one(db, f"SELECT departments FROM manuals m WHERE m.id = %(id)s AND {ALLOWED} FOR SHARE",
                    {"id": manual_id, "dept": user["department"]}, "볼 수 없는 매뉴얼에는 질문을 달 수 없습니다.")["departments"]
    pid = db.execute("INSERT INTO posts(author_id, manual_id, departments, context, title, body, category) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                     (user["id"], manual_id, scope, _place(db, user, context, manual_id) if context and manual_id is not None else "", title, body, category)).fetchone()["id"]
    if images:
        _attach(db, user, pid, images)
    return pid


def answer(db, user, post_id, body):
    body = _text(body, 1, 2000, "답글")
    _throttle(db, user)
    top = _find(db, user, post_id)
    if top["parent_id"]:
        raise Problem(400, "답글에는 답글을 달 수 없습니다. 질문에 답해 주세요.")
    return db.execute("INSERT INTO posts(parent_id, author_id, manual_id, departments, body) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                      (post_id, user["id"], top["manual_id"], top["departments"], body)).fetchone()["id"]


def edit(db, user, post_id, title=None, body=None, category=None, images=None):
    """자기 글 고치기. 질문은 제목·내용·말머리·사진을, 답글은 내용만 고친다."""
    row = _find(db, user, post_id)
    if row["author_id"] != user["id"]:
        raise Problem(403, "자기가 쓴 글만 고칠 수 있습니다.")
    if row["parent_id"]:
        db.execute("UPDATE posts SET body = %s, edited_at = now() WHERE id = %s", (_text(body, 1, 2000, "답글"), post_id))
        return
    title, body = _text(title, 2, 80, "제목"), _text(body, 2, 2000, "내용")
    category = _category(user, category, row["manual_id"])
    db.execute("UPDATE posts SET title = %s, body = %s, category = %s, edited_at = now() WHERE id = %s", (title, body, category, post_id))
    _attach(db, user, post_id, _picture_ids(images))


def like(db, user, post_id):
    """도움됐어요를 켜거나 끈다. 자기 글에는 누를 수 없다."""
    if _find(db, user, post_id)["author_id"] == user["id"]:
        raise Problem(400, "자기 글에는 ‘도움됐어요’를 누를 수 없습니다.")
    if db.execute("DELETE FROM post_likes WHERE post_id = %s AND user_id = %s", (post_id, user["id"])).rowcount == 0:
        db.execute("INSERT INTO post_likes(post_id, user_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (post_id, user["id"]))
        liked = True
    else:
        liked = False
    return {"liked": liked, "likes": db.execute("SELECT count(*) AS n FROM post_likes WHERE post_id = %s", (post_id,)).fetchone()["n"]}


def upload_picture(db, user, data_url):
    """data:image/...;base64, 로 받은 사진을 내용으로 확인하고, 방향을 바로잡아 WebP로 다시 만든다."""
    head, _, raw = (data_url if isinstance(data_url, str) else "").partition(",")
    if not head.startswith("data:image/") or not head.endswith(";base64"):
        raise Problem(400, "사진 파일을 읽지 못했습니다.")
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        raise Problem(400, "사진 파일을 읽지 못했습니다.")
    if len(data) > PICTURE_BYTES:
        raise Problem(400, "사진이 너무 큽니다. 3MB 아래로 줄여 주세요.")
    if db.execute("SELECT count(*) AS n FROM post_images WHERE owner_id = %s AND post_id IS NULL", (user["id"],)).fetchone()["n"] >= 12:
        raise Problem(429, "글에 붙이지 않은 사진이 많습니다. 쓰던 글을 먼저 등록하세요.")
    try:
        im = ImageOps.exif_transpose(_open(data))
        im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
        im.thumbnail((PICTURE_SIDE, PICTURE_SIDE))
        out = io.BytesIO()
        im.save(out, "WEBP", quality=82)
    except Exception:
        raise Problem(400, "JPG, PNG, WEBP 사진만 붙일 수 있습니다.")
    return db.execute("INSERT INTO post_images(owner_id, data, width, height) VALUES (%s,%s,%s,%s) RETURNING id",
                      (user["id"], out.getvalue(), im.width, im.height)).fetchone()["id"]


def picture(db, user, image_id):
    """사진 하나. 글에 붙은 사진은 그 글을 볼 수 있어야 하고, 붙이기 전 사진은 올린 사람만 본다."""
    row = one(db, "SELECT post_id, owner_id, data FROM post_images WHERE id = %s", (image_id,), "사진이 없습니다.")
    if row["post_id"] is None:
        if row["owner_id"] != user["id"]:
            raise Problem(404, "사진이 없습니다.")
    else:
        _find(db, user, row["post_id"])
    return bytes(row["data"])


def delete(db, user, post_id):
    if _find(db, user, post_id)["author_id"] != user["id"]:
        if user["role"] == "admin":         # 운영자는 남의 글도 지운다. 누가 왜 지웠는지 운영 기록에 남는다
            return moderate(db, user["id"], post_id, "delete", "게시판 화면에서 운영자가 지움")
        raise Problem(403, "자기가 쓴 글만 지울 수 있습니다. 문제가 있는 글은 신고해 주세요.")
    db.execute("UPDATE posts SET deleted_at = now() WHERE id = %s", (post_id,))


def report(db, user, post_id, reason):
    if reason not in REASONS:
        raise Problem(400, "신고 이유를 선택하세요.")
    if _find(db, user, post_id)["author_id"] == user["id"]:
        raise Problem(400, "자기 글은 신고하지 않고 바로 지울 수 있습니다.")
    db.execute("""INSERT INTO reports(post_id, reporter_id, reason) VALUES (%s,%s,%s)
        ON CONFLICT (post_id, reporter_id) DO UPDATE SET reason = excluded.reason, resolved_at = NULL, at = now()""",
               (post_id, user["id"], reason))


def new_replies(db, user):
    """내 질문에 달린 새 답글 수. 지금 볼 수 없게 된 질문은 세지 않는다."""
    return db.execute(f"""SELECT count(*) AS n FROM posts r JOIN posts p ON p.id = r.parent_id
        WHERE p.author_id = %(uid)s AND r.author_id <> %(uid)s AND r.created_at > p.seen_at AND p.deleted_at IS NULL
          AND {VISIBLE} AND r.deleted_at IS NULL AND r.hidden_at IS NULL""",
                      {"uid": user["id"], "dept": user["department"]}).fetchone()["n"]


def set_scopes(db):
    """범위를 적기 전에 쓴 글의 범위를 정한다. 그때 보이던 부서를 확실히 알 수 없으면 글쓴이의 부서로 좁힌다."""
    for q in db.execute("""SELECT p.id, p.manual_id, p.created_at, p.context, u.department FROM posts p JOIN users u ON u.id = p.author_id
            WHERE p.parent_id IS NULL ORDER BY p.id""").fetchall():
        scope, versions = [], db.execute("SELECT departments, created_at, published_at FROM manual_versions WHERE manual_id = %s ORDER BY version", (q["manual_id"],)).fetchall()
        if any(v["departments"] for v in versions):
            live = [v for v in versions if v["published_at"] and v["published_at"] <= q["created_at"]]
            at = versions.index(live[-1]) if live else 0
            # 그때의 판과, 올려만 두고 아직 승인하지 않은 판의 부서가 겹치는 곳
            limits = [v["departments"] for v in versions[at:] if v["created_at"] <= q["created_at"] and v["departments"]]
            scope = [d for d in limits[0] if all(d in x for x in limits)] or ["-"] if limits and live else [] if live else [q["department"]]
        db.execute("UPDATE posts SET departments = %s WHERE id = %s OR parent_id = %s", (scope, q["id"], q["id"]))
        if q["context"] and q["manual_id"] is None:      # 어느 매뉴얼의 장소인지 알 수 없다
            db.execute("UPDATE posts SET context = '' WHERE id = %s", (q["id"],))


def queue(db):
    """운영자 화면: 처리할 신고와 가린 글."""
    return db.execute("""SELECT p.id, p.title, p.body, p.category, p.departments, p.created_at, p.hidden_at, u.name, u.department, u.retired_at,
            array_remove(array_agg(DISTINCT r.reason) FILTER (WHERE r.resolved_at IS NULL), NULL) AS reasons,
            count(r.id) FILTER (WHERE r.resolved_at IS NULL) AS open, u.login
        FROM posts p JOIN users u ON u.id = p.author_id LEFT JOIN reports r ON r.post_id = p.id
        WHERE p.deleted_at IS NULL GROUP BY p.id, u.id
        HAVING count(r.id) FILTER (WHERE r.resolved_at IS NULL) > 0 OR p.hidden_at IS NOT NULL
        ORDER BY open DESC, p.id DESC""").fetchall()


def moderate(db, actor_id, post_id, action, note):
    post = one(db, "SELECT id, title, left(body, 40) AS body FROM posts WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (post_id,))
    names = {"hide": "글 가리기", "restore": "글 다시 보이기", "dismiss": "신고 종결", "delete": "글 삭제"}
    if action not in names:
        raise Problem(400, "처리 방법을 선택하세요.")
    if action == "hide":
        db.execute("UPDATE posts SET hidden_at = now() WHERE id = %s", (post_id,))
    elif action == "restore":
        db.execute("UPDATE posts SET hidden_at = NULL WHERE id = %s", (post_id,))
    elif action == "delete":
        db.execute("UPDATE posts SET deleted_at = now() WHERE id = %s", (post_id,))
    db.execute("UPDATE reports SET resolved_at = now() WHERE post_id = %s AND resolved_at IS NULL", (post_id,))
    label = (post["title"] or post["body"] or "").strip()
    admin_event(db, actor_id, names[action], f"{post_id}번 글 ‘{label[:40]}’" if label else f"{post_id}번 글", note)


def stats(db):
    """운영자 대시보드 맨 위의 숫자."""
    return db.execute("""SELECT
        (SELECT count(*) FROM users WHERE retired_at IS NULL) AS people,
        (SELECT count(*) FROM users WHERE retired_at IS NULL AND role = 'employee') AS employees,
        (SELECT count(DISTINCT r.post_id) FROM reports r JOIN posts p ON p.id = r.post_id WHERE r.resolved_at IS NULL AND p.deleted_at IS NULL) AS reports,
        (SELECT count(*) FROM posts WHERE hidden_at IS NOT NULL AND deleted_at IS NULL) AS hidden,
        (SELECT count(*) FROM posts WHERE parent_id IS NULL AND deleted_at IS NULL AND created_at > now() - interval '7 days') AS week_posts,
        (SELECT count(*) FROM posts WHERE parent_id IS NOT NULL AND deleted_at IS NULL AND created_at > now() - interval '7 days') AS week_replies,
        (SELECT count(DISTINCT user_id) FROM sessions WHERE seen_at > now() - interval '1 day') AS online""").fetchone()


def all_posts(db, q="", limit=40):
    """운영자 화면: 지우지 않은 모든 글(답글 포함), 새 글부터. q 로 제목·내용·이름을 찾는다."""
    return db.execute("""SELECT p.id, p.parent_id, p.title, left(p.body, 120) AS body, p.category, p.created_at, p.hidden_at, u.name, u.department,
            (SELECT t.title FROM posts t WHERE t.id = p.parent_id) AS parent_title,
            (SELECT count(*) FROM posts r WHERE r.parent_id = p.id AND r.deleted_at IS NULL) AS replies
        FROM posts p JOIN users u ON u.id = p.author_id
        WHERE p.deleted_at IS NULL AND (%(q)s = '' OR p.title ILIKE %(p)s OR p.body ILIKE %(p)s OR u.name ILIKE %(p)s)
        ORDER BY p.id DESC LIMIT %(n)s""", {"q": q, "p": f"%{_like_text(q)}%" if q else "", "n": limit}).fetchall()


def recent_notices(db, limit=10):
    """운영자 화면: 지우지 않은 공지."""
    return db.execute("""SELECT p.id, p.title, p.body, p.created_at, p.hidden_at, u.name FROM posts p JOIN users u ON u.id = p.author_id
        WHERE p.category = 'notice' AND p.parent_id IS NULL AND p.deleted_at IS NULL ORDER BY p.id DESC LIMIT %s""", (limit,)).fetchall()
