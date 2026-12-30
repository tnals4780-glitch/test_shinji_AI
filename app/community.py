"""실명 게시판. 글쓴이는 언제나 서버가 로그인 계정으로 정한다."""
from .accounts import TWIN, admin_event, shown
from .content import ALLOWED, LIVE
from .db import Problem, one
from .photos import seen

REASONS = ("개인정보가 들어 있음", "욕설이나 비방", "사실과 다른 업무 안내", "기타")
RETIRED, GONE, PAGE = "퇴사한 직원", "지운 글", 60
MOST = 1000        # 이미 불러온 범위를 새로 맞출 때 한 번에 주는 가장 많은 글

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
    db.execute("""UPDATE posts SET title = %s, body = '', context = '' WHERE parent_id IS NULL AND body <> '' AND deleted_at < now() - interval '30 days'""", (GONE,))
    return db.execute("""DELETE FROM posts p WHERE
        (parent_id IS NULL AND created_at < now() - make_interval(days => %(d)s)
         AND NOT EXISTS (SELECT 1 FROM posts r WHERE r.parent_id = p.id AND r.created_at >= now() - make_interval(days => %(d)s)))
        OR deleted_at < now() - interval '30 days' AND NOT EXISTS (SELECT 1 FROM posts r WHERE r.parent_id = p.id AND r.deleted_at IS NULL)""", {"d": days}).rowcount


def _view(row, user):
    """다른 직원에게 나가는 값은 이름, 부서, 캐릭터뿐이다. 이름과 부서가 같은 사람이 있으면 이름 뒤에 번호를 붙인다."""
    if row["deleted_at"]:
        return {"id": row["id"], "title": GONE, "body": "", "context": "", "at": row["created_at"].isoformat(), "mine": False, "gone": True,
                "author": {"name": "", "department": "", "character": ""}, "replies": row.get("replies", 0)}
    gone = row["retired_at"] is not None
    out = {"id": row["id"], "body": row["body"], "at": row["created_at"].isoformat(), "mine": row["author_id"] == user["id"],
           "author": {"name": RETIRED if gone else shown(row["name"], row["twin"]), "department": "" if gone else row["department"],
                      "character": "" if gone else row["character"] or "rookie"}}
    if row["title"]:
        out |= {"title": row["title"], "context": row["context"], "replies": row.get("replies", 0)}
    return out


_COLUMNS = f"p.*, u.name, u.department, u.character, u.retired_at, {TWIN}"


def list_posts(db, user, manual_id=None, limit=PAGE, before=None, since=None):
    """새 글부터. before 를 주면 그 번호보다 앞선 글을 이어서 주고, since 를 주면 그 번호까지 한꺼번에 준다(이미 불러온 범위를 새로 맞출 때)."""
    limit = MOST if since is not None else limit
    rows = db.execute(f"""SELECT {_COLUMNS}, (SELECT count(*) FROM posts r WHERE r.parent_id = p.id
            AND r.deleted_at IS NULL AND r.hidden_at IS NULL) AS replies
        FROM posts p JOIN users u ON u.id = p.author_id
        WHERE p.parent_id IS NULL AND {VISIBLE} AND (%(mid)s::bigint IS NULL OR p.manual_id = %(mid)s) AND (%(before)s::bigint IS NULL OR p.id < %(before)s)
          AND (%(since)s::bigint IS NULL OR p.id >= %(since)s)
        ORDER BY p.id DESC LIMIT %(limit)s""",
                      {"dept": user["department"], "mid": manual_id, "limit": limit, "before": before, "since": since}).fetchall()
    return [_view(r, user) for r in rows]


def _find(db, user, post_id, live=True):
    """글 하나. 답글이면 질문도 볼 수 있어야 한다. live 면 지운 글에는 아무것도 할 수 없다."""
    row = one(db, f"SELECT {_COLUMNS}, 0 AS replies FROM posts p JOIN users u ON u.id = p.author_id WHERE p.id = %(id)s AND {VISIBLE}",
              {"id": post_id, "dept": user["department"]}, "글이 없습니다. 지워졌거나 볼 수 없는 글입니다.")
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
                      {"id": post_id, "dept": user["department"]}).fetchall()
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
        raise Problem(429, "짧은 시간에 글을 많이 남겼습니다. 1분 뒤에 다시 써 주세요.")


def _place(db, user, context, manual_id):
    """「어디서 막혔나」는 질문을 단 매뉴얼의, 지금 볼 수 있는 게임 제목과 장소일 때만 적는다. 다른 매뉴얼의 부서 전용 제목이 제목 위에 나오지 않게 한다."""
    for r in db.execute(f"SELECT m.id AS manual_id, c.content->>'title' AS title, c.content->'rounds' AS rounds {LIVE} AND c.kind = 'game'", {"dept": user["department"]}):
        if r["manual_id"] == manual_id and context in (r["title"], *(f"{r['title']}, {x['place']}" for x in r["rounds"])):
            return context[:80]
    return ""


def ask(db, user, title, body, manual_id=None, context=""):
    title, body = _text(title, 2, 80, "제목"), _text(body, 2, 2000, "내용")
    _throttle(db, user)
    scope = []
    if manual_id is not None:                           # 새 판을 승인하는 일과 겹쳐도 화면에서 보던 범위를 넘지 않게 잠그고 읽는다
        scope = one(db, f"SELECT departments FROM manuals m WHERE m.id = %(id)s AND {ALLOWED} FOR SHARE",
                    {"id": manual_id, "dept": user["department"]}, "볼 수 없는 매뉴얼에는 질문을 달 수 없습니다.")["departments"]
    return db.execute("INSERT INTO posts(author_id, manual_id, departments, context, title, body) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
                      (user["id"], manual_id, scope, _place(db, user, context, manual_id) if context and manual_id is not None else "", title, body)).fetchone()["id"]


def answer(db, user, post_id, body):
    body = _text(body, 1, 2000, "답글")
    _throttle(db, user)
    top = _find(db, user, post_id)
    if top["parent_id"]:
        raise Problem(400, "답글에는 답글을 달 수 없습니다. 질문에 답해 주세요.")
    return db.execute("INSERT INTO posts(parent_id, author_id, manual_id, departments, body) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                      (post_id, user["id"], top["manual_id"], top["departments"], body)).fetchone()["id"]


def delete(db, user, post_id):
    if _find(db, user, post_id)["author_id"] != user["id"]:
        raise Problem(403, "자기가 쓴 글만 지울 수 있습니다. 문제가 있는 글은 신고해 주세요.")
    db.execute("UPDATE posts SET deleted_at = now() WHERE id = %s", (post_id,))


def report(db, user, post_id, reason):
    if reason not in REASONS:
        raise Problem(400, "신고 이유를 골라 주세요.")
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
    return db.execute("""SELECT p.id, p.title, p.body, p.departments, p.created_at, p.hidden_at, u.name, u.department, u.retired_at,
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
        raise Problem(400, "처리 방법을 골라 주세요.")
    if action == "hide":
        db.execute("UPDATE posts SET hidden_at = now() WHERE id = %s", (post_id,))
    elif action == "restore":
        db.execute("UPDATE posts SET hidden_at = NULL WHERE id = %s", (post_id,))
    elif action == "delete":
        db.execute("UPDATE posts SET deleted_at = now() WHERE id = %s", (post_id,))
    db.execute("UPDATE reports SET resolved_at = now() WHERE post_id = %s AND resolved_at IS NULL", (post_id,))
    admin_event(db, actor_id, names[action], f"{post_id}번 글", note)
