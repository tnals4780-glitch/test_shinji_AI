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
        raise Problem(429, "이 PC에서 여러 번 틀려서 잠시 막았습니다. 10분 뒤에 다시 시도하거나 운영자에게 비밀번호 재설정을 요청하세요.")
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
    raise Problem(401, "아이디 또는 비밀번호가 맞지 않습니다. 대소문자를 확인하고 다시 입력하세요.")


def session_user(database, token, idle=60, using=True):
    """idle 분 동안 쓰지 않은 로그인은 끝난 것으로 본다. using 이 거짓이면(화면이 저절로 묻는 요청) 쓴 것으로 치지 않는다."""
    if not token:
        return None
    with database.tx() as db:
        user = db.execute(f"""
            SELECT u.id, u.name, u.department, u.role, u.character, u.must_change, u.board_notice_at, s.csrf, s.token_hash,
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
