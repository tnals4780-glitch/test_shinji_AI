"""채팅: 직원끼리 1:1, 초대한 사람만 보는 단체방, 정해진 담당자와의 1:1 상담.
운영자도 신고된 글만 보고, 방의 이름이나 대화는 초대받지 않으면 볼 수 없다. 운영자가 보내는 쪽지는 messages.py."""
import json
import re
from datetime import datetime

from . import accounts
from .community import REASONS, retention_days
from .db import Problem, one
from .photos import seen

MOST, PAGE, ROOMS_EACH, CROWD = 1000, 100, 20, 100
GONE = "닫혔거나 없는 방입니다."
DAYS = "월화수목금토일"
KINDS = {"desk": "실시간 상담", "chat": "직원 채팅"}


# ---- 여는 시간 ----
def hours(db, kind):
    """정하지 않았으면 늘 연다."""
    row = db.execute("SELECT value FROM settings WHERE key = %s", (f"hours_{kind}",)).fetchone()
    return json.loads(row["value"]) if row else {"always": True, "days": [0, 1, 2, 3, 4], "from": "09:00", "to": "18:00"}


def is_open(h, now=None):
    """끝이 시작보다 이르면 자정을 넘기는 시간이다. 그때 새벽은 전날의 요일로 본다."""
    if h["always"]:
        return True
    now = now or datetime.now()
    at, day = now.strftime("%H:%M"), now.weekday()
    if h["from"] < h["to"]:
        return day in h["days"] and h["from"] <= at < h["to"]
    return day in h["days"] and at >= h["from"] or (day - 1) % 7 in h["days"] and at < h["to"]


def told(h):
    if h["always"]:
        return "24시간"
    d = h["days"]
    name = {(0, 1, 2, 3, 4): "평일", (5, 6): "주말", tuple(range(7)): "매일"}.get(tuple(d)) or ", ".join(DAYS[i] for i in d)
    return f"{name} {h['from']}~{'다음 날 ' if h['to'] <= h['from'] else ''}{h['to']}"


def state(db, kind):
    h = hours(db, kind)
    return {"open": is_open(h), "text": told(h)}


def set_hours(db, admin, kind, always, days, start, end):
    if kind not in KINDS:
        raise Problem(400, "어느 방의 시간인지 알 수 없습니다.")
    days = sorted({int(d) for d in days if d in list("0123456")})
    if not always:
        if not days:
            raise Problem(400, "여는 요일을 하나 이상 고르세요.")
        if not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", x or "") for x in (start, end)) or start == end:
            raise Problem(400, "여는 시각과 닫는 시각을 다르게 적으세요.")
    h = {**hours(db, kind), "always": True} if always else {"always": False, "days": days, "from": start, "to": end}
    db.execute("INSERT INTO settings(key, value) VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (f"hours_{kind}", json.dumps(h)))
    accounts.admin_event(db, admin["id"], "채팅 시간 변경", KINDS[kind], told(h))


# ---- 사람과 담당자 ----
def people(db, user):
    """대화를 걸 수 있는 사람. 이름과 부서만 준다."""
    rows = db.execute(f"SELECT u.id, u.name, u.department, {accounts.TWIN} FROM users u WHERE u.retired_at IS NULL AND u.id <> %s ORDER BY u.department, u.name, u.id", (user["id"],)).fetchall()
    return [{"id": r["id"], "name": accounts.shown(r["name"], r["twin"]), "department": r["department"]} for r in rows]


def counselor(db, person):
    """이 직원의 상담 담당자. 부서에 정한 사람이 먼저고, 없으면 기본 담당자다."""
    r = db.execute(f"""SELECT u.id, u.name, u.department, {accounts.TWIN} FROM chat_desks d JOIN users u ON u.id = d.user_id AND u.retired_at IS NULL
        WHERE d.department IN (%s, '') AND u.id <> %s ORDER BY d.department = '' LIMIT 1""", (person["department"], person["id"])).fetchone()
    return r and {"id": r["id"], "name": accounts.shown(r["name"], r["twin"]), "department": r["department"]}


def desks(db):
    """운영실: 부서마다 정해 둔 담당자."""
    return {r["department"]: r["user_id"] for r in db.execute("SELECT * FROM chat_desks")}


def set_desks(db, admin, wanted):
    """wanted: {부서: 사람 번호}. 빈 부서는 기본 담당자. 사람 번호가 0이면 정하지 않는다."""
    known = {r["id"] for r in db.execute("SELECT id FROM users WHERE retired_at IS NULL")}
    if any(p and p not in known for p in wanted.values()):
        raise Problem(400, "재직 중인 사람을 고르세요.")
    db.execute("DELETE FROM chat_desks")
    for dept, person in wanted.items():
        if person:
            db.execute("INSERT INTO chat_desks(department, user_id) VALUES (%s,%s)", (dept[:40], person))
    accounts.admin_event(db, admin["id"], "상담 담당자 변경", f"{sum(map(bool, wanted.values()))}곳")


# ---- 방 ----
def _line(value, high, label):
    text = " ".join(value.split()) if isinstance(value, str) else ""
    if not seen(text) or len(text) > high:
        raise Problem(400, f"{label}은 1자에서 {high}자까지 쓸 수 있습니다.")
    return text


def rooms(db, user):
    """내가 들어 있거나 초대받은 방만. 다른 방은 있는지조차 알려 주지 않는다."""
    rows = db.execute(f"""SELECT r.id, r.kind, r.name, r.owner_id = %(u)s AS mine, me.entered, other.name AS other, other.department, other.retired_at, other.twin, other.id AS other_id,
            (SELECT count(*) FROM chat_members m JOIN users u ON u.id = m.user_id WHERE m.room_id = r.id AND m.kicked_at IS NULL AND u.retired_at IS NULL) AS people,
            last.at AS last, CASE WHEN last.notice THEN '' WHEN last.deleted_at IS NOT NULL THEN '삭제된 글입니다.' ELSE left(last.body, 60) END AS text,
            greatest(CASE WHEN me.entered THEN 0 ELSE 1 END, (SELECT count(*) FROM chat_messages c WHERE c.room_id = r.id AND c.id > me.last_read AND c.author_id <> %(u)s AND c.deleted_at IS NULL AND NOT c.notice)) AS fresh
        FROM chat_members me JOIN chat_rooms r ON r.id = me.room_id AND r.closed_at IS NULL
        LEFT JOIN LATERAL (SELECT u.id, u.name, u.department, u.retired_at, {accounts.TWIN} FROM chat_members m JOIN users u ON u.id = m.user_id WHERE r.kind <> 'group' AND m.room_id = r.id AND m.user_id <> %(u)s LIMIT 1) other ON true
        LEFT JOIN LATERAL (SELECT c.at, c.body, c.deleted_at, c.notice FROM chat_messages c WHERE c.room_id = r.id AND c.id > me.since ORDER BY c.id DESC LIMIT 1) last ON true
        WHERE me.user_id = %(u)s AND me.kicked_at IS NULL AND NOT me.hidden ORDER BY coalesce(last.at, r.created_at) DESC, r.id DESC LIMIT 300""", {"u": user["id"]}).fetchall()
    return [{"id": r["id"], "kind": r["kind"], "mine": r["mine"], "entered": r["entered"], "people": r["people"], "fresh": r["fresh"], "text": " ".join(r["text"].split()) if r["text"] else "",
             "last": r["last"] and r["last"].isoformat(), "other": r["other_id"], "department": "" if r["retired_at"] else r["department"] or "",
             "name": r["name"] if r["kind"] == "group" else "퇴사한 직원" if r["retired_at"] else accounts.shown(r["other"], r["twin"])} for r in rows]


def home(db, user):
    who, L = counselor(db, user), rooms(db, user)
    now = next((r for r in L if r["kind"] == "desk" and r["mine"] and who and r["other"] == who["id"]), None)
    return {"desk": state(db, "desk") | {"who": who, "room": now and now["id"], "fresh": now["fresh"] if now else 0}, "chat": state(db, "chat"), "rooms": [r for r in L if r is not now]}


def news(db, user):
    """알림: 안 읽은 글의 수와 가장 최근에 글이 온 방. 글 내용은 싣지 않는다."""
    L = [r for r in rooms(db, user) if r["fresh"]]
    return {"count": sum(r["fresh"] for r in L), "room": L[0]["id"] if L else 0, "name": L[0]["name"] if L else "", "key": f"{L[0]['id']}/{L[0]['last']}" if L else "", "invited": bool(L and not L[0]["entered"])}


def _add(db, room_id, ids, entered=True, since=0):
    for i in ids:
        db.execute("""INSERT INTO chat_members(room_id, user_id, since, last_read, entered) VALUES (%s,%s,%s,%s,%s)
            ON CONFLICT (room_id, user_id) DO UPDATE SET kicked_at = NULL, hidden = false, since = excluded.since, last_read = excluded.last_read, entered = excluded.entered, joined_at = now()
            WHERE chat_members.kicked_at IS NOT NULL""", (room_id, i, since, since, entered))


def _between(db, kind, pair, owner_id, other_id):
    """두 사람 사이의 방. 있으면 그 방을 쓴다."""
    row = db.execute("INSERT INTO chat_rooms(kind, pair, name, owner_id) VALUES (%s,%s,%s,%s) ON CONFLICT (pair) DO NOTHING RETURNING id", (kind, pair, "상담" if kind == "desk" else "1:1", owner_id)).fetchone()
    if row:
        _add(db, row["id"], (owner_id, other_id))
        # 상대에게는 첫 글이 올 때 보인다. 눌러 보기만 해도 상대 목록에 뜨는 일이 없다
        db.execute("UPDATE chat_members SET hidden = true WHERE room_id = %s AND user_id = %s", (row["id"], other_id))
        return row["id"]
    rid = one(db, "SELECT id FROM chat_rooms WHERE pair = %s", (pair,))["id"]
    db.execute("UPDATE chat_members SET hidden = false WHERE room_id = %s AND user_id = %s", (rid, owner_id))
    return rid


def direct(db, user, person_id):
    _known(db, user, [person_id])
    a, b = sorted((user["id"], person_id))
    return _between(db, "direct", f"{a}:{b}", user["id"], person_id)


def desk(db, user):
    who = counselor(db, user)
    if not who:
        raise Problem(409, "상담 담당자가 아직 정해지지 않았습니다.")
    return _between(db, "desk", f"desk:{user['id']}:{who['id']}", user["id"], who["id"])


def _known(db, user, ids):
    """고른 사람이 모두 재직 중인지. 나는 뺀다."""
    if not isinstance(ids, list) or not all(type(i) is int and 0 < i < 2 ** 62 for i in ids):
        raise Problem(400, "사람을 고르세요.")
    ids = list(dict.fromkeys(i for i in ids if i != user["id"]))
    if not ids:
        raise Problem(400, "사람을 고르세요.")
    if len(ids) > CROWD:
        raise Problem(400, f"한 방에 {CROWD}명까지 들어올 수 있습니다.")
    if db.execute("SELECT count(*) AS n FROM users WHERE retired_at IS NULL AND id = ANY(%s)", (ids,)).fetchone()["n"] != len(ids):
        raise Problem(400, "퇴사했거나 없는 사람이 있습니다. 다시 고르세요.")
    return ids


def create(db, user, name, ids):
    """이름을 비우면 들어온 사람들의 이름이 방 이름이 된다."""
    ids = _known(db, user, ids)
    if not isinstance(name, str) or not name.strip():
        who = db.execute(f"SELECT u.id, u.name, u.retired_at, {accounts.TWIN} FROM users u WHERE u.id = ANY(%s)", ([user["id"], *ids],)).fetchall()
        name = ", ".join(_name(r) for r in sorted(who, key=lambda r: [user["id"], *ids].index(r["id"])))
        name = name if len(name) <= 30 else name[:29] + "…"
    name = _line(name, 30, "방 이름")
    db.execute("SELECT 1 FROM users WHERE id = %s FOR UPDATE", (user["id"],))
    if db.execute("SELECT count(*) AS n FROM chat_rooms WHERE owner_id = %s AND kind = 'group' AND closed_at IS NULL", (user["id"],)).fetchone()["n"] >= ROOMS_EACH:
        raise Problem(400, f"한 사람이 방장인 방은 {ROOMS_EACH}개까지입니다. 쓰지 않는 방을 닫은 뒤 만드세요.")
    rid = db.execute("INSERT INTO chat_rooms(name, owner_id) VALUES (%s,%s) RETURNING id", (name, user["id"])).fetchone()["id"]
    _add(db, rid, (user["id"],))
    _add(db, rid, ids, False)
    _note(db, rid, user, "invite:" + ",".join(map(str, ids)))
    return rid


def _room(db, room_id, lock=False):
    return one(db, "SELECT * FROM chat_rooms WHERE id = %s AND closed_at IS NULL" + (" FOR UPDATE" if lock else ""), (room_id,), GONE)


def _inside(db, user, room_id, lock=False, kind=None):
    """초대받지 않은 방은 없는 방과 똑같이 답한다."""
    room = _room(db, room_id, lock)
    me = db.execute("SELECT kicked_at FROM chat_members WHERE room_id = %s AND user_id = %s", (room_id, user["id"])).fetchone()
    if not me:
        raise Problem(404, GONE)
    if me["kicked_at"]:
        raise Problem(404, "방장이 내보낸 방입니다.")
    if kind and room["kind"] != kind:
        raise Problem(400, "단체방에서만 할 수 있습니다.")
    return room


def _owned(db, user, room_id):
    room = _inside(db, user, room_id, True, "group")
    if room["owner_id"] != user["id"]:
        raise Problem(403, "방장만 할 수 있습니다.")
    return room


def _bump(db, room_id):
    """지운 글, 드나든 사람, 바뀐 이름처럼 새 글만으로 알 수 없는 변화. 화면은 이 수가 달라지면 처음부터 다시 받는다."""
    db.execute("UPDATE chat_rooms SET rev = rev + 1 WHERE id = %s", (room_id,))


def _note(db, room_id, user, body):
    db.execute("INSERT INTO chat_messages(room_id, author_id, body, notice) VALUES (%s,%s,%s,true)", (room_id, user["id"], body))
    _bump(db, room_id)


def invite(db, user, room_id, ids):
    """들어온 사람은 누구나 초대한다. 내보낸 사람은 방장만 다시 부른다."""
    room, ids = _inside(db, user, room_id, True, "group"), _known(db, user, ids)
    was = {r["user_id"]: r["kicked_at"] for r in db.execute("SELECT user_id, kicked_at FROM chat_members WHERE room_id = %s", (room_id,))}
    ids = [i for i in ids if i not in was or was[i]]
    if not ids:
        raise Problem(400, "이미 들어 있는 사람입니다.")
    if any(was.get(i) for i in ids) and room["owner_id"] != user["id"]:
        raise Problem(403, "내보낸 사람은 방장만 다시 초대할 수 있습니다.")
    if sum(not k for k in was.values()) + len(ids) > CROWD:
        raise Problem(400, f"한 방에 {CROWD}명까지 들어올 수 있습니다.")
    top = db.execute("SELECT coalesce(max(id), 0) AS n FROM chat_messages WHERE room_id = %s", (room_id,)).fetchone()["n"]
    _add(db, room_id, ids, False, top)
    _note(db, room_id, user, "invite:" + ",".join(map(str, ids)))


def _hand_over(db, room_id):
    """방장이 나가거나 퇴사하면 가장 먼저 들어온 사람이 이어받는다. 아무도 없으면 방을 닫는다."""
    row = db.execute("SELECT m.user_id FROM chat_members m JOIN users u ON u.id = m.user_id WHERE m.room_id = %s AND m.kicked_at IS NULL AND u.retired_at IS NULL ORDER BY m.joined_at, m.user_id LIMIT 1", (room_id,)).fetchone()
    if row:
        db.execute("UPDATE chat_rooms SET owner_id = %s WHERE id = %s", (row["user_id"], room_id))
        _note(db, room_id, {"id": row["user_id"]}, "owner")
    else:
        db.execute("UPDATE chat_rooms SET closed_at = now() WHERE id = %s", (room_id,))


def leave(db, user, room_id):
    """1:1 은 내 목록에서만 사라지고, 새 글이 오면 앞 대화 없이 다시 보인다."""
    room = _inside(db, user, room_id, True)
    if room["kind"] == "desk":
        raise Problem(400, "상담은 나갈 수 없습니다.")
    if room["kind"] == "direct":
        top = db.execute("SELECT coalesce(max(id), 0) AS n FROM chat_messages WHERE room_id = %s", (room_id,)).fetchone()["n"]
        db.execute("UPDATE chat_members SET hidden = true, since = %s, last_read = %s WHERE room_id = %s AND user_id = %s", (top, top, room_id, user["id"]))
        return
    db.execute("DELETE FROM chat_members WHERE room_id = %s AND user_id = %s", (room_id, user["id"]))
    _note(db, room_id, user, "leave")
    if room["owner_id"] == user["id"]:
        _hand_over(db, room_id)


def change(db, user, room_id, name):
    _owned(db, user, room_id)
    db.execute("UPDATE chat_rooms SET name = %s, rev = rev + 1 WHERE id = %s", (_line(name, 30, "방 이름"), room_id))


def host(db, user, room_id, person_id):
    """방장을 넘긴다."""
    _owned(db, user, room_id)
    if person_id == user["id"] or not db.execute("SELECT 1 FROM chat_members m JOIN users u ON u.id = m.user_id WHERE m.room_id = %s AND m.user_id = %s AND m.kicked_at IS NULL AND u.retired_at IS NULL", (room_id, person_id)).fetchone():
        raise Problem(400, "방에 있는 다른 사람을 고르세요.")
    db.execute("UPDATE chat_rooms SET owner_id = %s WHERE id = %s", (person_id, room_id))
    _note(db, room_id, user, f"host:{person_id}")


def kick(db, user, room_id, person_id):
    _owned(db, user, room_id)
    if person_id == user["id"]:
        raise Problem(400, "자기 자신은 내보낼 수 없습니다.")
    if not db.execute("UPDATE chat_members SET kicked_at = now() WHERE room_id = %s AND user_id = %s AND kicked_at IS NULL", (room_id, person_id)).rowcount:
        raise Problem(404, "이미 나간 사람입니다.")
    _note(db, room_id, user, f"kick:{person_id}")


def close(db, user, room_id):
    _owned(db, user, room_id)
    db.execute("UPDATE chat_rooms SET closed_at = now() WHERE id = %s", (room_id,))


# ---- 대화 ----
def _shut(db, room):
    """지금 이 방에 글을 쓸 수 없는 까닭. 쓸 수 있으면 빈 글."""
    if room["kind"] == "group":
        other = None
    else:
        other = one(db, "SELECT u.id, u.retired_at FROM chat_members m JOIN users u ON u.id = m.user_id WHERE m.room_id = %s AND m.user_id <> %s", (room["id"], room["owner_id"]))
        asker = one(db, "SELECT id, department, retired_at FROM users WHERE id = %s", (room["owner_id"],))
        if other["retired_at"] or asker["retired_at"]:
            return "퇴사한 직원과는 대화할 수 없습니다."
        if room["kind"] == "desk":        # 상담 시간이 아니어도 글은 남길 수 있다
            who = counselor(db, asker)
            return "" if who and who["id"] == other["id"] else "담당자가 바뀐 지난 상담입니다."
    h = hours(db, "chat")
    return "" if is_open(h) else f"지금은 채팅 시간이 아닙니다. ({told(h)})"


def view(db, user, room_id, after=0, before=0):
    """after: 그 뒤에 온 글만. before: 그보다 앞선 글 한 쪽. 들어오기 전의 대화는 보이지 않는다."""
    room = _inside(db, user, room_id)
    if room["kind"] == "group" and one(db, "SELECT retired_at FROM users WHERE id = %s", (room["owner_id"],))["retired_at"]:
        _hand_over(db, room_id)
        room = _room(db, room_id)
    db.execute("UPDATE chat_members SET entered = true WHERE room_id = %s AND user_id = %s AND NOT entered", (room_id, user["id"]))      # 초대받고 처음 열었다
    me = one(db, "SELECT since FROM chat_members WHERE room_id = %s AND user_id = %s", (room_id, user["id"]))
    rows = db.execute(f"""SELECT * FROM (SELECT c.id, c.author_id, c.body, c.at, c.deleted_at, c.notice, u.name, u.department, u.retired_at, {accounts.TWIN}
            FROM chat_messages c JOIN users u ON u.id = c.author_id
            WHERE c.room_id = %(r)s AND c.id > %(a)s AND (%(b)s = 0 OR c.id < %(b)s) ORDER BY c.id DESC LIMIT {PAGE}) x ORDER BY id""",
                      {"r": room_id, "a": max(after, me["since"]), "b": before}).fetchall()
    named = {int(i) for r in rows if r["notice"] for i in re.findall(r"\d+", r["body"])}
    names = {r["id"]: _name(r) for r in db.execute(f"SELECT u.id, u.name, u.retired_at, {accounts.TWIN} FROM users u WHERE u.id = ANY(%s)", (list(named),))} if named else {}
    why = _shut(db, room)
    out = {"rev": room["rev"], "shut": why, "messages": [_say(r, user, names) for r in rows], "more": len(rows) == PAGE,
           # 다른 사람들이 어디까지 읽었는지. 화면이 글마다 안 읽은 사람 수를 센다
           "reads": [r["last_read"] for r in db.execute("""SELECT m.last_read FROM chat_members m JOIN users u ON u.id = m.user_id AND u.retired_at IS NULL
               WHERE m.room_id = %s AND m.user_id <> %s AND m.kicked_at IS NULL""", (room_id, user["id"]))]}
    if not after and not before:
        rows = db.execute(f"""SELECT u.id, u.name, u.department, {accounts.TWIN} FROM chat_members m JOIN users u ON u.id = m.user_id
            WHERE m.room_id = %s AND m.kicked_at IS NULL AND u.retired_at IS NULL ORDER BY m.joined_at, u.id""", (room_id,)).fetchall()
        others = [p for p in rows if p["id"] != user["id"]]
        out |= {"kind": room["kind"], "mine": room["owner_id"] == user["id"], "hours": told(hours(db, "desk" if room["kind"] == "desk" else "chat")), "open": is_open(hours(db, "desk")) if room["kind"] == "desk" else True,
                "name": room["name"] if room["kind"] == "group" else accounts.shown(others[0]["name"], others[0]["twin"]) if others else "퇴사한 직원", "department": others[0]["department"] if room["kind"] != "group" and others else "",
                "people": [{"id": p["id"], "name": accounts.shown(p["name"], p["twin"]), "department": p["department"], "owner": room["kind"] == "group" and p["id"] == room["owner_id"], "me": p["id"] == user["id"]} for p in rows]}
    return out


def _name(r):
    return "퇴사한 직원" if r["retired_at"] else accounts.shown(r["name"], r["twin"])


def _say(r, user, names):
    out = {"id": r["id"], "mine": r["author_id"] == user["id"], "gone": r["deleted_at"] is not None, "body": "" if r["deleted_at"] else r["body"], "at": r["at"].isoformat(),
           "name": _name(r), "department": "" if r["retired_at"] else r["department"], "notice": r["notice"]}
    if r["notice"]:
        what, _, ids = r["body"].partition(":")
        who = ", ".join(f"{names.get(int(i), '퇴사한 직원')} 님" for i in ids.split(",") if i)
        out["body"] = {"invite": f"{out['name']} 님이 {who}을 초대했습니다.", "kick": f"{out['name']} 님이 {who}을 내보냈습니다.", "host": f"{out['name']} 님이 {who}에게 방장을 넘겼습니다.", "owner": f"{out['name']} 님이 방장이 되었습니다."}.get(what, f"{out['name']} 님이 나갔습니다.")
    return out


def say(db, user, room_id, body):
    text = body.replace("\r\n", "\n").strip() if isinstance(body, str) else ""
    if not seen(text) or len(text) > MOST:
        raise Problem(400, f"1자에서 {MOST}자까지 쓸 수 있습니다.")
    room = _inside(db, user, room_id, True)        # 번호가 앞선 글이 늦게 저장되어 다른 화면이 놓치는 일이 없게, 한 방의 글은 차례로 적는다
    if why := _shut(db, room):
        raise Problem(403, why)
    if db.execute("SELECT count(*) AS n FROM chat_messages WHERE author_id = %s AND NOT notice AND at > now() - interval '10 seconds'", (user["id"],)).fetchone()["n"] >= 10:
        raise Problem(429, "너무 빠르게 보내고 있습니다. 잠시 뒤에 다시 보내세요.")
    mid = db.execute("INSERT INTO chat_messages(room_id, author_id, body) VALUES (%s,%s,%s) RETURNING id", (room_id, user["id"], text)).fetchone()["id"]
    if room["kind"] != "group":
        db.execute("UPDATE chat_members SET hidden = false WHERE room_id = %s AND hidden", (room_id,))
    return mid


def read(db, user, room_id, upto):
    db.execute("UPDATE chat_members SET last_read = greatest(last_read, least(%s, (SELECT coalesce(max(id), 0) FROM chat_messages WHERE room_id = %s))) WHERE room_id = %s AND user_id = %s AND kicked_at IS NULL",
               (upto, room_id, room_id, user["id"]))


def _message(db, user, message_id):
    m = one(db, "SELECT * FROM chat_messages WHERE id = %s AND deleted_at IS NULL AND NOT notice", (message_id,), "이미 지운 글입니다.")
    _inside(db, user, m["room_id"])
    return m


def erase(db, user, message_id):
    m = _message(db, user, message_id)
    if m["author_id"] != user["id"]:
        raise Problem(403, "자기 글만 지울 수 있습니다.")
    db.execute("UPDATE chat_messages SET deleted_at = now() WHERE id = %s", (message_id,))
    _bump(db, m["room_id"])


def report(db, user, message_id, reason):
    if reason not in REASONS:
        raise Problem(400, "신고 이유를 선택하세요.")
    m = _message(db, user, message_id)
    if m["author_id"] == user["id"]:
        raise Problem(400, "자기 글은 신고하지 않고 바로 지울 수 있습니다.")
    db.execute("""INSERT INTO chat_reports(message_id, reporter_id, reason) VALUES (%s,%s,%s)
        ON CONFLICT (message_id, reporter_id) DO UPDATE SET reason = excluded.reason, resolved_at = NULL, at = now()""", (message_id, user["id"], reason))


# ---- 운영자 ----
def totals(db):
    """방의 이름이나 사람은 싣지 않는다."""
    return db.execute("""SELECT count(*) FILTER (WHERE kind = 'group') AS groups, count(*) FILTER (WHERE kind = 'direct') AS directs, count(*) FILTER (WHERE kind = 'desk') AS desks FROM chat_rooms r
        WHERE closed_at IS NULL AND EXISTS (SELECT 1 FROM chat_messages c WHERE c.room_id = r.id)""").fetchone()


def reported(db):
    return db.execute("""SELECT c.id, c.body, c.at, r.id AS room_id, r.kind, u.name, u.department, u.retired_at, array_agg(DISTINCT p.reason) AS reasons, count(*) AS n
        FROM chat_reports p JOIN chat_messages c ON c.id = p.message_id JOIN chat_rooms r ON r.id = c.room_id JOIN users u ON u.id = c.author_id
        WHERE p.resolved_at IS NULL AND c.deleted_at IS NULL GROUP BY c.id, r.id, u.id ORDER BY c.id DESC""").fetchall()


def judge(db, admin, message_id, action):
    m = one(db, "SELECT * FROM chat_messages WHERE id = %s AND EXISTS (SELECT 1 FROM chat_reports WHERE message_id = %s)", (message_id, message_id))
    if action == "delete":
        db.execute("UPDATE chat_messages SET deleted_at = coalesce(deleted_at, now()) WHERE id = %s", (message_id,))
        _bump(db, m["room_id"])
    db.execute("UPDATE chat_reports SET resolved_at = now() WHERE message_id = %s AND resolved_at IS NULL", (message_id,))
    accounts.admin_event(db, admin["id"], "채팅 글 삭제" if action == "delete" else "채팅 신고 종결", f"{message_id}번 글")


def shut(db, admin, room_id):
    """신고된 글이 있는 단체방만 닫는다."""
    if _room(db, room_id, True)["kind"] != "group" or not db.execute("SELECT 1 FROM chat_reports p JOIN chat_messages c ON c.id = p.message_id WHERE c.room_id = %s", (room_id,)).fetchone():
        raise Problem(400, "신고된 글이 있는 단체방만 닫을 수 있습니다.")
    db.execute("UPDATE chat_rooms SET closed_at = now() WHERE id = %s", (room_id,))
    db.execute("UPDATE chat_reports SET resolved_at = now() WHERE resolved_at IS NULL AND message_id IN (SELECT id FROM chat_messages WHERE room_id = %s)", (room_id,))
    accounts.admin_event(db, admin["id"], "채팅방 닫기", f"{room_id}번 방")


def purge(db):
    """게시판과 같은 보관 기간. 지운 글은 30일 뒤에 완전히 없앤다."""
    db.execute("DELETE FROM chat_messages WHERE at < now() - make_interval(days => %s) OR deleted_at < now() - interval '30 days'", (retention_days(db),))
