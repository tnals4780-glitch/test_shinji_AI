"""계정, 로그인, 서버 세션."""
import hashlib
import re
import secrets
import string

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from episode_format import CATALOG

from .db import Problem, one

HASHER = PasswordHasher()                       # Argon2id
DUMMY = HASHER.hash(secrets.token_urlsafe())    # 없는 아이디도 같은 시간이 걸리게 한다
ROLES = {"employee": "직원", "author": "작성자", "reviewer": "검수자", "admin": "운영자"}
CHARACTERS = CATALOG["people"]
# 직접 꾸미는 모습: 고를 수 있는 값. 화면(game.js 의 AV)과 같은 차례다
AVATAR = {"g": ("m", "f"), "skin": range(5), "hair": range(4), "hairColor": range(5), "top": range(6), "vest": (True, False), "helmet": (True, False), "glasses": (True, False)}


PRESETS = tuple(f"{g}{i}" for g in "mf" for i in range(5, 9))      # 고를 수 있는 캐릭터 8명(app/static/art/me_*.webp). 예전 f2, f3 은 이미 고른 사람의 화면에만 남는다


def check_avatar(a):
    colors = lambda: all(type(a.get(k, 0)) is int and 0 <= a.get(k, 0) <= 8 for k in ("top", "bot"))      # top·bot: 작업복·바지 색 번호, 0은 그림 원래 색
    if isinstance(a, dict) and "h" in a and set(a) <= {"h", "b", "top", "bot"}:      # h: 머리, b: 옷
        if a["h"] in PRESETS and a.get("b", a["h"]) in PRESETS and colors():
            k = a.get("b", a["h"])      # 한 사람 그림을 통째로 쓴다. 머리와 옷을 섞어 붙이지 않는다
            return {"h": k, "b": k, "top": a.get("top", 0), "bot": a.get("bot", 0)}
        raise Problem(400, "캐릭터 모습을 다시 선택하세요.")
    if isinstance(a, dict) and "p" in a and set(a) <= {"p", "top", "bot"}:      # 머리와 옷을 나누기 전 기록
        if a["p"] in PRESETS and colors():
            return {"h": a["p"], "b": a["p"], "top": a.get("top", 0), "bot": a.get("bot", 0)}
        raise Problem(400, "캐릭터 모습을 다시 선택하세요.")
    if not isinstance(a, dict) or set(a) != set(AVATAR) or any(type(a[k]) is not (str if k == "g" else bool if isinstance(AVATAR[k], tuple) and True in AVATAR[k] else int) or a[k] not in AVATAR[k] for k in AVATAR):
        raise Problem(400, "캐릭터 모습을 다시 선택하세요.")
    return {k: a[k] for k in AVATAR}
MAX_FAILURES, MAX_ADDRESS, WINDOW = 5, 30, "10 minutes"      # 한 주소에서 한 아이디로, 한 주소에서 모든 아이디로
# 이름과 부서가 같은 재직자가 있을 때만 붙이는 번호. 계정을 만든 순서라 다른 사람이 퇴사해도 번호가 당겨지지 않는다
TWIN = """CASE WHEN EXISTS (SELECT 1 FROM users t WHERE t.name = u.name AND t.department = u.department AND t.id <> u.id AND t.retired_at IS NULL)
  THEN (SELECT count(*) FROM users t WHERE t.name = u.name AND t.department = u.department AND t.id <= u.id) END AS twin"""


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def _matches(stored, password):
    try:
        return HASHER.verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False


def shown(name, twin):
    return f"{name}({twin})" if twin else name


def log_in(database, login, password, hours, address="", shared=False):
    """address 는 접속한 PC. shared 는 모두가 한 주소로 보이는 때라 주소만으로는 막지 않는다."""
    login = login.strip().lower()[:40]
    with database.tx() as db:       # 먼저 적고 나서 센다. 한꺼번에 보내도 횟수 확인을 지나칠 수 없다
        db.execute("DELETE FROM login_failures WHERE at < now() - interval '1 day'")
        mine = db.execute("INSERT INTO login_failures(login, address) VALUES (%s, %s) RETURNING id", (login, address)).fetchone()["id"]
    with database.tx() as db:
        n = db.execute("""SELECT count(*) FILTER (WHERE login = %s) AS one, count(*) AS every FROM login_failures
            WHERE address = %s AND at > now() - %s::interval""", (login, address, WINDOW)).fetchone()
        blocked = n["one"] > MAX_FAILURES or not shared and n["every"] > MAX_ADDRESS
        if blocked:                 # 막힌 동안의 시도는 남기지 않아 막는 시간이 늘어나지 않는다
            db.execute("DELETE FROM login_failures WHERE id = %s", (mine,))
    if blocked:
        raise Problem(429, "로그인 시도 횟수를 초과했습니다. 10분 후 다시 시도하거나 운영자에게 문의하세요.")
    with database.tx() as db:
        user = db.execute("SELECT * FROM users WHERE login = %s", (login,)).fetchone()
        good = _matches(user["password_hash"] if user else DUMMY, password[:200])
        if good and user["retired_at"] is None:
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            db.execute("DELETE FROM login_failures WHERE login = %s AND address = %s", (login, address))
            db.execute("DELETE FROM sessions WHERE expires_at < now()")
            db.execute("INSERT INTO sessions(token_hash, user_id, csrf, expires_at) VALUES (%s, %s, %s, now() + make_interval(hours => %s))",
                       (digest(token), user["id"], csrf, hours))
            return token
    raise Problem(401, "아이디 또는 비밀번호가 일치하지 않습니다.")


def session_user(database, token, idle=60, using=True):
    """idle 분 동안 쓰지 않은 로그인은 끝난 것으로 본다. using 이 거짓이면(화면이 저절로 묻는 요청) 쓴 것으로 치지 않는다."""
    if not token:
        return None
    with database.tx() as db:
        user = db.execute(f"""
            SELECT u.id, u.name, u.department, u.role, u.character, u.avatar, u.must_change, u.board_notice_at, s.csrf, s.token_hash,
              s.seen_at < now() - interval '1 minute' AS stale, {TWIN}
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = %s AND s.expires_at > now() AND s.seen_at > now() - make_interval(mins => %s) AND u.retired_at IS NULL""", (digest(token), idle)).fetchone()
        if user and user["stale"] and using:
            db.execute("UPDATE sessions SET seen_at = now() WHERE token_hash = %s", (user["token_hash"],))
        return user


def log_out(database, token):
    if token:
        with database.tx() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = %s", (digest(token),))


def check_password(password):
    if not 10 <= len(password) <= 200:
        raise Problem(400, "비밀번호는 10자 이상으로 정하세요.")
    return HASHER.hash(password)


def change_password(db, user, current, new):
    row = one(db, "SELECT password_hash FROM users WHERE id = %s FOR UPDATE", (user["id"],))
    if not _matches(row["password_hash"], current[:200]):
        raise Problem(400, "지금 비밀번호가 맞지 않습니다.")
    if current == new:
        raise Problem(400, "지금 비밀번호와 다른 비밀번호를 정하세요.")
    db.execute("UPDATE users SET password_hash = %s, must_change = false WHERE id = %s", (check_password(new), user["id"]))
    db.execute("DELETE FROM sessions WHERE user_id = %s AND token_hash <> %s", (user["id"], user["token_hash"]))


def temporary_password():
    alphabet = "".join(sorted(set(string.ascii_lowercase + string.digits) - set("l1o0")))
    return "-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(3))


def create_user(db, actor_id, login, name, department, role, must_change=True):
    login, name, department = login.strip().lower(), " ".join(name.split()), " ".join(department.split())
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", login):
        raise Problem(400, "아이디는 영문 소문자, 숫자, 점, 밑줄, 붙임표로 3~40자입니다.")
    if not (1 <= len(name) <= 40 and 1 <= len(department) <= 40 and role in ROLES):
        raise Problem(400, "이름, 부서, 역할을 모두 채우세요.")
    password = temporary_password()
    try:
        with db.transaction():
            uid = db.execute("""INSERT INTO users(login, name, department, role, password_hash, must_change)
                VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
                             (login, name, department, role, HASHER.hash(password), must_change)).fetchone()["id"]
    except psycopg.errors.UniqueViolation:
        raise Problem(409, "이미 있는 아이디입니다.") from None
    admin_event(db, actor_id, "계정 만들기", f"{name} ({department})", ROLES[role])
    return uid, password


def reset_password(db, actor_id, uid):
    user = one(db, "SELECT * FROM users WHERE id = %s FOR UPDATE", (uid,))
    if user["retired_at"]:
        raise Problem(409, "퇴사 처리된 계정입니다.")
    password = temporary_password()
    db.execute("UPDATE users SET password_hash = %s, must_change = true WHERE id = %s", (HASHER.hash(password), uid))
    db.execute("DELETE FROM sessions WHERE user_id = %s", (uid,))
    db.execute("DELETE FROM login_failures WHERE login = %s", (user["login"],))
    admin_event(db, actor_id, "비밀번호 재설정", f"{user['name']} ({user['department']})")
    return user["name"], password


def retire(db, actor_id, uid):
    """계정과 열린 로그인을 바로 막는다. 글의 작성자 기록은 남긴다."""
    if uid == actor_id:
        raise Problem(400, "자기 계정은 퇴사 처리할 수 없습니다. 다른 운영자에게 요청하세요.")
    user = one(db, "UPDATE users SET retired_at = now() WHERE id = %s AND retired_at IS NULL RETURNING name, department",
               (uid,), "이미 퇴사 처리된 계정입니다.")
    db.execute("DELETE FROM sessions WHERE user_id = %s", (uid,))
    admin_event(db, actor_id, "퇴사 처리", f"{user['name']} ({user['department']})")


def admin_event(db, actor_id, action, target, note=""):
    db.execute("INSERT INTO admin_events(actor_id, action, target, note) VALUES (%s,%s,%s,%s)",
               (actor_id, action, target[:200], note[:500]))

# ---- 가입 신청: 누구나 신청하고, 운영자가 승인해야 계정이 생긴다 ----
def request_signup(db, login, name, department, password, again, note="", address=""):
    login, name, department = (login or "").strip().lower(), " ".join((name or "").split()), " ".join((department or "").split())
    note = " ".join((note or "").split())[:200]
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", login):
        raise Problem(400, "아이디는 영문 소문자, 숫자, 점(.), 밑줄(_), 붙임표(-)로 3~40자입니다.")
    if not (1 <= len(name) <= 40 and 1 <= len(department) <= 40):
        raise Problem(400, "이름과 부서를 채워 주세요.")
    if password != again:
        raise Problem(400, "비밀번호 두 칸이 서로 다릅니다.")
    hashed = check_password(password or "")
    if db.execute("SELECT count(*) AS n FROM signups WHERE address = %s AND created_at > now() - interval '1 hour'", (address,)).fetchone()["n"] >= 5:
        raise Problem(429, "이 PC에서 가입 신청을 여러 번 했습니다. 1시간 뒤에 다시 하거나 운영자에게 알려 주세요.")
    if db.execute("SELECT 1 FROM users WHERE login = %s", (login,)).fetchone():
        raise Problem(409, "이미 쓰고 있는 아이디입니다. 다른 아이디를 정하세요.")
    try:
        with db.transaction():
            db.execute("INSERT INTO signups(login, name, department, password_hash, note, address) VALUES (%s,%s,%s,%s,%s,%s)",
                       (login, name, department, hashed, note, address))
    except psycopg.errors.UniqueViolation:
        raise Problem(409, "이 아이디로 이미 가입 신청이 들어가 있습니다. 운영자 승인을 기다려 주세요.") from None


def signup_waiting(db, login):
    """이 아이디의 신청이 승인을 기다리는 중인가. 로그인 화면 안내에 쓴다."""
    return db.execute("SELECT 1 FROM signups WHERE login = %s AND decided_at IS NULL", ((login or "").strip().lower()[:40],)).fetchone() is not None


def waiting_signups(db):
    return db.execute("SELECT id, login, name, department, note, created_at FROM signups WHERE decided_at IS NULL ORDER BY id").fetchall()


def decide_signup(db, actor_id, sid, approve, role="employee"):
    """승인하면 신청할 때 정한 비밀번호로 계정을 만든다. 반려하면 신청만 닫는다."""
    s = one(db, "SELECT * FROM signups WHERE id = %s AND decided_at IS NULL FOR UPDATE", (sid,), "이미 처리했거나 없는 신청입니다.")
    if approve:
        if role not in ROLES:
            raise Problem(400, "역할을 선택하세요.")
        try:
            with db.transaction():
                db.execute("INSERT INTO users(login, name, department, role, password_hash, must_change) VALUES (%s,%s,%s,%s,%s,false)",
                           (s["login"], s["name"], s["department"], role, s["password_hash"]))
        except psycopg.errors.UniqueViolation:
            raise Problem(409, "그 사이에 같은 아이디의 계정이 생겼습니다. 신청을 반려하고 다른 아이디로 다시 신청하게 해 주세요.") from None
    db.execute("UPDATE signups SET decided_at = now(), decided_by = %s, decision = %s, password_hash = '' WHERE id = %s",
               (actor_id, "approved" if approve else "rejected", sid))
    admin_event(db, actor_id, "가입 승인" if approve else "가입 반려", f"{s['name']} ({s['department']}, {s['login']})", ROLES[role] if approve else "")
