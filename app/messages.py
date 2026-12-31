"""쪽지: 운영자와 직원 한 사람 사이의 글. 직원끼리는 보낼 수 없다.
운영자가 여러 명이어도 창구는 하나라서, 직원의 답장은 모든 운영자가 함께 본다."""
from . import accounts
from .db import Problem, one
from .photos import seen

MOST = 2000


def _body(value):
    text = value.replace("\r\n", "\n").strip() if isinstance(value, str) else ""
    if not seen(text) or len(text) > MOST:
        raise Problem(400, f"쪽지는 1자에서 {MOST}자까지 쓸 수 있습니다.")
    return text


def people(db):
    """쪽지를 받을 수 있는 사람: 재직 중이고 운영자가 아닌 계정."""
    rows = db.execute(f"SELECT u.id, u.name, u.department, u.login, {accounts.TWIN} FROM users u WHERE u.retired_at IS NULL AND u.role <> 'admin' ORDER BY u.department, u.name, u.id").fetchall()
    return [{**r, "name": accounts.shown(r["name"], r["twin"])} for r in rows]


def send(db, admin, to, body):
    """to: all(모두), dept:부서, user:번호. 받는 사람마다 한 통씩 남겨 읽음과 답장이 섞이지 않게 한다."""
    body, kind, what = _body(body), *(to or "").partition(":")[::2]
    everyone = people(db)
    if kind == "all":
        got, name = everyone, "전 직원"
    elif kind == "dept":
        got, name = [p for p in everyone if p["department"] == what], what
    elif kind == "user":
        got = [p for p in everyone if str(p["id"]) == what]
        name = got[0]["name"] if got else ""
    else:
        raise Problem(400, "받는 사람을 고르세요.")
    if not got:
        raise Problem(400, "쪽지를 받을 수 있는 직원이 없습니다.")
    for p in got:
        db.execute("INSERT INTO messages(person_id, author_id, from_office, body) VALUES (%s,%s,true,%s)", (p["id"], admin["id"], body))
    accounts.admin_event(db, admin["id"], "쪽지 보내기", name if kind == "user" else f"{name} {len(got)}명")
    return len(got)


def reply(db, user, body):
    """직원이 운영자에게."""
    if user["role"] == "admin":
        raise Problem(400, "운영자는 운영실의 ‘상담과 쪽지’에서 보내세요.")
    body = _body(body)
    if db.execute("SELECT count(*) AS n FROM messages WHERE author_id = %s AND at > now() - interval '1 minute'", (user["id"],)).fetchone()["n"] >= 10:
        raise Problem(429, "짧은 시간에 쪽지를 많이 보냈습니다. 1분 뒤에 다시 보내세요.")
    db.execute("INSERT INTO messages(person_id, author_id, from_office, body) VALUES (%s,%s,false,%s)", (user["id"], user["id"], body))


def mine(db, user):
    return [{"id": r["id"], "mine": not r["from_office"], "body": r["body"], "at": r["at"].isoformat(), "read": r["read_at"] is not None}
            for r in db.execute("SELECT * FROM (SELECT * FROM messages WHERE person_id = %s ORDER BY id DESC LIMIT 200) m ORDER BY id", (user["id"],))]


def read(db, person_id, upto, office):
    """받은 쪽지를 읽은 것으로 적는다. 화면에 보인 것(upto)까지만."""
    db.execute("UPDATE messages SET read_at = now() WHERE person_id = %s AND from_office = %s AND read_at IS NULL AND id <= %s", (person_id, not office, upto))


def waiting(db, user):
    """직원 화면의 알림: 안 읽은 쪽지 수와 가장 최근 것의 앞부분."""
    rows = db.execute("SELECT id, body FROM messages WHERE person_id = %s AND from_office AND read_at IS NULL ORDER BY id DESC", (user["id"],)).fetchall()
    return {"count": len(rows), "id": rows[0]["id"] if rows else 0, "text": " ".join(rows[0]["body"].split())[:60] if rows else ""}


def office_waiting(db):
    """운영자가 아직 읽지 않은 답장이 있는 직원 수."""
    return db.execute("SELECT count(DISTINCT person_id) AS n FROM messages WHERE NOT from_office AND read_at IS NULL").fetchone()["n"]


def threads(db):
    """직원마다 마지막 쪽지 하나. 답장이 와 있는 사람을 먼저 보인다."""
    return db.execute(f"""SELECT m.*, u.name, u.department, u.retired_at, {accounts.TWIN},
            (SELECT count(*) FROM messages x WHERE x.person_id = m.person_id AND NOT x.from_office AND x.read_at IS NULL) AS fresh
        FROM (SELECT DISTINCT ON (person_id) * FROM messages ORDER BY person_id, id DESC) m JOIN users u ON u.id = m.person_id
        ORDER BY EXISTS (SELECT 1 FROM messages x WHERE x.person_id = m.person_id AND NOT x.from_office AND x.read_at IS NULL) DESC, m.id DESC LIMIT 300""").fetchall()


def thread(db, person_id):
    """운영자가 연 한 사람과의 쪽지. 연 때에 답장을 읽은 것으로 적는다."""
    who = one(db, f"SELECT u.id, u.name, u.department, u.role, u.retired_at, {accounts.TWIN} FROM users u WHERE u.id = %s", (person_id,), "직원을 찾을 수 없습니다.")
    rows = db.execute("SELECT m.*, a.name AS author FROM messages m JOIN users a ON a.id = m.author_id WHERE m.person_id = %s ORDER BY m.id DESC LIMIT 300", (person_id,)).fetchall()[::-1]
    if rows:
        read(db, person_id, rows[-1]["id"], office=True)
    return {"who": who, "rows": rows}


def withdraw(db, admin, message_id):
    """잘못 보낸 쪽지는 직원이 읽기 전에만 거둘 수 있다."""
    row = db.execute("DELETE FROM messages WHERE id = %s AND from_office AND read_at IS NULL RETURNING person_id", (message_id,)).fetchone()
    if not row:
        raise Problem(409, "이미 읽은 쪽지는 취소할 수 없습니다.")
    who = one(db, "SELECT name FROM users WHERE id = %s", (row["person_id"],))
    accounts.admin_event(db, admin["id"], "쪽지 보내기 취소", who["name"])
    return row["person_id"]
