"""DB 만들기, 켜기, 끄기, 검증용 가상 계정."""
import argparse
import ctypes
import json
import os
import re
import secrets
import shutil
import socket
import subprocess

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from . import accounts, community, content
from .config import LOOPBACK, PROFILES, ROOT, RUNTIME, Config

BIN = RUNTIME / "pgsql/bin"
BASE = RUNTIME.parent
# 검증용 가상 인물. 실제 직원이 아니다.
VIRTUAL = [("saesol.kim", "김새솔", "생산1팀", "employee"), ("harin.lee", "이하린", "생산1팀", "employee"),
           ("doyun.park", "박도윤", "물류팀", "employee"), ("jiwoo.han", "한지우", "교육팀", "author"),
           ("seojun.jung", "정서준", "안전팀", "reviewer"), ("yujin.oh", "오유진", "인사팀", "admin")]


# 오류 기록에 직원이 쓴 글이나 비밀번호가 담긴 명령문이 남지 않게 한다
SAMPLE_CLIP = ROOT / "app/sample/clip"                  # 예시 영상. tools/make_sample_video.py 가 만든다
QUIET = "log_error_verbosity = terse\nlog_min_error_statement = panic\n"


def pg(tool, *args, **kw):
    # 상대 경로로 부른다: 한글 경로를 인자로 넘기면 일부 PostgreSQL 도구가 읽지 못한다.
    return subprocess.run([str(BIN / f"{tool}.exe"), *map(str, args)], cwd=BASE, check=True, **kw)


def data(config):
    return (config.work / "data").relative_to(BASE).as_posix()


def detached(args, **kw):
    """켠 창이 닫혀도 남도록 자기만의 보이지 않는 콘솔을 주고, 허용되면 창의 작업 묶음에서도 뺀다."""
    for flags in (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_BREAKAWAY_FROM_JOB, subprocess.CREATE_NO_WINDOW):
        try:
            return subprocess.Popen(args, creationflags=flags, **kw)
        except PermissionError:
            if flags == subprocess.CREATE_NO_WINDOW:
                raise


def marker(config):
    """일부러 끈 DB라는 표시. 있으면 앱이 스스로 다시 켜지 않는다."""
    return config.work / "stopped-by-operator"


def status(config):
    """0 켜짐, 3 꺼짐, 4 폴더를 읽을 수 없음."""
    return subprocess.run([str(BIN / "pg_ctl.exe"), "status", "-D", data(config)], cwd=BASE, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW).returncode


def myself():
    """지금 이 프로그램을 돌리는 Windows 계정의 SID. 앱과 DB가 모두 이 계정으로 돈다."""
    out = subprocess.run(["whoami.exe", "/user", "/fo", "csv", "/nh"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return re.search(rb"S-1-[\d-]+", out)[0].decode()


def readers(path):
    """폴더를 열 수 있는 계정들과, 위 폴더의 권한을 물려받는지."""
    adv, kernel = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("kernel32")
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    sd, text = ctypes.c_void_p(), ctypes.c_wchar_p()
    code = adv.GetNamedSecurityInfoW(ctypes.c_wchar_p(str(path)), 1, 4, None, None, None, None, ctypes.byref(sd))
    if code:
        raise OSError(code, "권한을 읽지 못함")
    adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, 4, ctypes.byref(text), None)
    dacl = text.value or ""
    kernel.LocalFree(sd)
    kernel.LocalFree(ctypes.cast(text, ctypes.c_void_p))
    return set(re.findall(r"\(A;[^)]*;([^;)]+)\)", dacl)), not dacl[2:].split("(")[0].startswith("P")


def secure(config):
    """비밀번호, DB, 백업, 사진, 기록이 든 폴더를 앱을 돌리는 계정과 Windows(SYSTEM)만 열게 한다. 새로 생기는 파일도 이 권한을 물려받는다."""
    config.work.mkdir(parents=True, exist_ok=True)
    me = myself()
    allowed = {"SY", me} | ({"LA"} if me.endswith("-500") else set())
    who, inherits = readers(config.work)
    if who <= allowed and not inherits:
        return True
    quiet = dict(capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    subprocess.run(["icacls.exe", str(config.work), "/reset"], **quiet)            # 이 폴더에 따로 준 권한부터 없앤다
    subprocess.run(["icacls.exe", str(config.work), "/inheritance:r", "/grant:r", f"*{me}:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F"], **quiet)
    if any(config.work.iterdir()):                      # 안의 파일에 따로 붙은 권한도 지우고 물려받게 한다
        subprocess.run(["icacls.exe", str(config.work / "*"), "/reset", "/T", "/C", "/Q"], **quiet)
    who, inherits = readers(config.work)
    if not who <= allowed or inherits:
        print(f"주의: {config.work} 폴더의 읽기 권한을 줄이지 못했습니다. 다른 Windows 계정이 비밀번호와 자료를 읽을 수 있습니다. README의 ‘자료 폴더 권한’을 보세요.")
        return False
    return True


def ready(config):
    """켜기 전에 권한과 기록 설정을 맞추고, 켠 뒤에 저장 형식을 새 판으로 올린다."""
    secure(config)
    conf = config.work / "data/postgresql.conf"
    if conf.exists() and QUIET not in conf.read_text("utf-8"):
        with conf.open("a", encoding="utf-8", newline="\n") as f:
            f.write("\n" + QUIET)
        if status(config) == 0:
            pg("pg_ctl", "reload", "-D", data(config), stdout=subprocess.DEVNULL)
    start(config)
    settle(config)
    migrate(config)


def migrate(config, database="academy"):
    """저장 형식을 이 판에 맞춘다. 여러 번 불러도 한 번만 바뀐다."""
    with admin(config, database, row_factory=dict_row) as db:
        db.execute("SET search_path = academy, pg_catalog")
        now = db.execute("SELECT obj_description(to_regnamespace('academy'), 'pg_namespace') AS n, to_regnamespace('academy') IS NULL AS none").fetchone()
        if now["none"] or now["n"] == "9":
            return
        if now["n"] == "8":
            return to_nine(db)
        if now["n"] == "7":
            return to_eight(db)
        if now["n"] == "6":
            return to_seven(db)
        if not db.execute("SELECT 1 FROM information_schema.columns WHERE table_schema = 'academy' AND table_name = 'courses' AND column_name = 'kind'").fetchone():
            raise SystemExit("이 DB는 첫 실행본의 것입니다. tools/upgrade.py로 먼저 옮겨야 합니다.")
        db.execute("""ALTER TABLE manual_versions ADD COLUMN IF NOT EXISTS emergency text[];
            ALTER TABLE manual_versions ADD COLUMN IF NOT EXISTS whens jsonb NOT NULL DEFAULT '{}';
            ALTER TABLE videos ALTER COLUMN requested_by DROP NOT NULL;
            ALTER TABLE videos DROP CONSTRAINT IF EXISTS videos_check;
            ALTER TABLE videos ADD CONSTRAINT videos_check CHECK (state <> 'published' OR num_nulls(requested_by, approved_by) = 2 OR (approved_by IS NOT NULL AND requested_by IS NOT NULL AND approved_by <> requested_by))""")
        if now["n"] in ("3", "4", "5"):
            stopped = (guard_samples(db) if now["n"] == "3" else 0) + content.recheck_shown(db, now["n"] == "5")
            db.execute("COMMENT ON SCHEMA academy IS '6'")
            renew_clip(db, config)
            to_seven(db)
            return told(stopped)
        db.execute("""ALTER TABLE manual_versions ADD COLUMN IF NOT EXISTS title text;
            UPDATE manual_versions v SET title = m.title FROM manuals m WHERE m.id = v.manual_id AND v.title IS NULL;
            ALTER TABLE manual_versions ALTER COLUMN title SET NOT NULL;
            ALTER TABLE sessions ADD COLUMN IF NOT EXISTS seen_at timestamptz NOT NULL DEFAULT now();
            ALTER TABLE login_failures ADD COLUMN IF NOT EXISTS id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY;
            ALTER TABLE login_failures ADD COLUMN IF NOT EXISTS address text NOT NULL DEFAULT '';
            CREATE INDEX IF NOT EXISTS login_failures_address_at_idx ON login_failures (address, at);
            ALTER TABLE sections ADD COLUMN IF NOT EXISTS level int;
            ALTER TABLE posts ADD COLUMN IF NOT EXISTS departments text[]""")
        community.set_scopes(db)
        db.execute("ALTER TABLE posts ALTER COLUMN departments SET NOT NULL")
        stopped = content.recheck(db) + guard_samples(db) + content.recheck_shown(db)
        db.execute("COMMENT ON SCHEMA academy IS '6'")
        renew_clip(db, config)
        to_seven(db)
    told(stopped)


def to_seven(db):
    """7판: 게시판 말머리, 고친 때, 도움됐어요, 글 사진, 가입 신청."""
    db.execute("""ALTER TABLE posts ADD COLUMN IF NOT EXISTS category text NOT NULL DEFAULT 'ask' CHECK (category IN ('notice','ask','free','tip'));
        ALTER TABLE posts ADD COLUMN IF NOT EXISTS edited_at timestamptz;
        CREATE INDEX IF NOT EXISTS posts_category_id_idx ON posts (category, id) WHERE parent_id IS NULL;
        CREATE TABLE IF NOT EXISTS post_likes (
          post_id bigint NOT NULL REFERENCES posts ON DELETE CASCADE,
          user_id bigint NOT NULL REFERENCES users,
          at timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (post_id, user_id));
        CREATE TABLE IF NOT EXISTS post_images (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          post_id bigint REFERENCES posts ON DELETE CASCADE,
          owner_id bigint NOT NULL REFERENCES users,
          data bytea NOT NULL,
          width int NOT NULL,
          height int NOT NULL,
          at timestamptz NOT NULL DEFAULT now());
        CREATE INDEX IF NOT EXISTS post_images_post_id_idx ON post_images (post_id);
        CREATE TABLE IF NOT EXISTS signups (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          login text NOT NULL CHECK (login ~ '^[a-z0-9][a-z0-9._-]{2,39}$'),
          name text NOT NULL CHECK (length(name) BETWEEN 1 AND 40),
          department text NOT NULL CHECK (length(department) BETWEEN 1 AND 40),
          password_hash text NOT NULL,
          note text NOT NULL DEFAULT '',
          address text NOT NULL DEFAULT '',
          created_at timestamptz NOT NULL DEFAULT now(),
          decided_at timestamptz,
          decided_by bigint REFERENCES users,
          decision text CHECK (decision IN ('approved','rejected')),
          CHECK ((decided_at IS NULL) = (decision IS NULL))
        );
        CREATE UNIQUE INDEX IF NOT EXISTS signups_waiting_login ON signups (login) WHERE decided_at IS NULL;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar jsonb;
        CREATE TABLE IF NOT EXISTS lounge_videos (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          title text NOT NULL CHECK (length(title) BETWEEN 1 AND 80),
          about text NOT NULL DEFAULT '',
          file text NOT NULL,
          mime text NOT NULL CHECK (mime IN ('video/mp4','video/webm')),
          position int NOT NULL DEFAULT 0,
          hidden boolean NOT NULL DEFAULT false,
          created_by bigint REFERENCES users,
          created_at timestamptz NOT NULL DEFAULT now()
        );
        GRANT SELECT, INSERT, UPDATE, DELETE ON lounge_videos TO academy_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON post_likes, post_images, signups TO academy_app;
        COMMENT ON SCHEMA academy IS '7'""")
    to_eight(db)


def to_eight(db):
    """8판: 운영자 상담과 쪽지, 직원 채팅방."""
    db.execute("""CREATE TABLE IF NOT EXISTS messages (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          person_id bigint NOT NULL REFERENCES users,          -- 운영자와 쪽지를 주고받는 직원
          author_id bigint NOT NULL REFERENCES users,
          from_office boolean NOT NULL,                        -- 운영자가 보낸 것이면 참
          body text NOT NULL CHECK (length(body) BETWEEN 1 AND 2000),
          at timestamptz NOT NULL DEFAULT now(),
          read_at timestamptz                                  -- 받은 쪽이 읽은 때
        );
        CREATE INDEX IF NOT EXISTS messages_person_id_id_idx ON messages (person_id, id);
        CREATE TABLE IF NOT EXISTS chat_rooms (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          name text NOT NULL CHECK (length(name) BETWEEN 1 AND 30),
          password_hash text,                                  -- 비어 있으면 누구나 들어온다
          owner_id bigint NOT NULL REFERENCES users,
          rev int NOT NULL DEFAULT 0,                          -- 지운 글, 드나든 사람, 바뀐 이름이 있을 때마다 는다
          created_at timestamptz NOT NULL DEFAULT now(),
          closed_at timestamptz
        );
        CREATE TABLE IF NOT EXISTS chat_members (
          room_id bigint NOT NULL REFERENCES chat_rooms ON DELETE CASCADE,
          user_id bigint NOT NULL REFERENCES users,
          joined_at timestamptz NOT NULL DEFAULT now(),
          since bigint NOT NULL DEFAULT 0,                     -- 이 글까지는 들어오기 전의 대화라 보이지 않는다
          last_read bigint NOT NULL DEFAULT 0,
          kicked_at timestamptz,
          PRIMARY KEY (room_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS chat_messages (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          room_id bigint NOT NULL REFERENCES chat_rooms ON DELETE CASCADE,
          author_id bigint NOT NULL REFERENCES users,
          body text NOT NULL CHECK (length(body) BETWEEN 1 AND 1000),
          at timestamptz NOT NULL DEFAULT now(),
          deleted_at timestamptz
        );
        CREATE INDEX IF NOT EXISTS chat_messages_room_id_id_idx ON chat_messages (room_id, id);
        CREATE INDEX IF NOT EXISTS chat_messages_author_id_at_idx ON chat_messages (author_id, at);
        CREATE TABLE IF NOT EXISTS chat_reports (
          message_id bigint NOT NULL REFERENCES chat_messages ON DELETE CASCADE,
          reporter_id bigint NOT NULL REFERENCES users,
          reason text NOT NULL,
          at timestamptz NOT NULL DEFAULT now(),
          resolved_at timestamptz,
          PRIMARY KEY (message_id, reporter_id)
        );
        GRANT SELECT, INSERT, UPDATE, DELETE ON messages, chat_rooms, chat_members, chat_messages, chat_reports TO academy_app;
        COMMENT ON SCHEMA academy IS '8'""")
    to_nine(db)


def to_nine(db):
    """9판: 1:1 채팅, 초대한 사람만 보는 단체방, 상담 담당자."""
    db.execute("""ALTER TABLE chat_rooms ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'group' CHECK (kind IN ('group','direct','desk')), ADD COLUMN IF NOT EXISTS pair text UNIQUE;
        ALTER TABLE chat_members ADD COLUMN IF NOT EXISTS entered boolean NOT NULL DEFAULT true, ADD COLUMN IF NOT EXISTS hidden boolean NOT NULL DEFAULT false;
        ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS notice boolean NOT NULL DEFAULT false;
        CREATE TABLE IF NOT EXISTS chat_desks (department text PRIMARY KEY, user_id bigint NOT NULL REFERENCES users);
        GRANT SELECT, INSERT, UPDATE, DELETE ON chat_desks TO academy_app;
        COMMENT ON SCHEMA academy IS '9'""")


def renew_clip(db, config):
    """설치 예시 영상을 이 판의 것(언제의 일인지 적힌 것)으로 바꾼다. 설치한 그대로인 예시만."""
    script = sample()[1]["video"]
    for s in db.execute("SELECT s.clip, s.content, d.course_id FROM samples s JOIN videos d ON d.course_id = s.course_id AND d.file = s.clip WHERE s.clip <> ''").fetchall():
        if content.sha({k: v for k, v in s["content"].items() if k != "source"}) == content.sha(script):
            for x in (".webm", ".vtt"):
                shutil.copyfile(SAMPLE_CLIP.with_suffix(x), (config.work / "video" / s["clip"]).with_suffix(x))
            db.execute("UPDATE videos SET seconds = %s WHERE course_id = %s", (json.loads(SAMPLE_CLIP.with_suffix(".json").read_text("utf-8"))["seconds"], s["course_id"]))


def told(stopped):
    print("저장 형식을 새 판으로 올렸습니다." + (f" 매뉴얼과 문장이 다르거나 승인한 사람이 없어 공개를 멈춘 콘텐츠가 {stopped}개 있습니다. 운영실 첫 화면에서 확인해 주세요." if stopped else ""))


def guard_samples(db):
    """승인한 사람이 없어도 되는 예외를, 설치한 그대로인 예시로 좁힌다. 고쳤거나 새 판으로 옮긴 예시는 멈춘다. 멈춘 수를 돌려준다."""
    stopped = 0
    if not db.execute("SELECT to_regclass('academy.samples') AS n").fetchone()["n"]:
        db.execute((ROOT / "app/approval.sql").read_text("utf-8"))
    db.execute("GRANT SELECT ON samples TO academy_app")
    for c in db.execute("""SELECT c.*, v.version, v.created_by AS uploader, (SELECT e.content_sha256 FROM course_events e
                WHERE e.course_id = c.id AND e.action = '설치 예시 공개' AND e.actor_id IS NULL ORDER BY e.id LIMIT 1) AS installed
            FROM courses c JOIN manual_versions v ON v.id = c.version_id WHERE c.state = 'published' AND c.reviewed_by IS NULL ORDER BY c.id""").fetchall():
        if c["origin"] == "sample" and c["version"] == 1 and c["uploader"] is None and c["installed"] == content.sha(c["content"]):
            db.execute("INSERT INTO samples(course_id, version_id, content) SELECT id, version_id, content FROM courses WHERE id = %s ON CONFLICT DO NOTHING", (c["id"],))
        else:
            content.stop_sample(db, None, c)
            stopped += 1
    return stopped


def scrambled(db, role, password):
    """DB에는 암호화한 값만 보낸다. 명령문이나 기록에 비밀번호가 그대로 남지 않는다."""
    return sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(db.pgconn.encrypt_password(password.encode(), role.encode(), b"scram-sha-256").decode()))


def opens(config, passwords):
    """이 비밀번호로 DB에 들어갈 수 있는가. DB가 꺼져 있는 것처럼 다른 까닭이면 그대로 알린다."""
    try:
        psycopg.connect(**config.dsn("academy_owner", passwords["owner"], "postgres")).close()
        return True
    except psycopg.OperationalError:
        with socket.socket() as s:
            if s.connect_ex((LOOPBACK, config.db_port)):
                raise
        return False


def settle(config):
    """비밀번호를 바꾸다 멈춘 자리를 마무리한다. 두 비밀번호는 DB에서 한꺼번에 바뀌므로, 어느 파일이 맞는지는 DB에 들어가 보면 안다."""
    file = config.work / "credentials.json"
    spare = file.with_suffix(".new")
    if not spare.exists():
        return
    if opens(config, config.credentials):               # DB는 아직 바뀌지 않았다. 적다 만 파일도 여기서 버린다
        spare.unlink()
        return
    new = json.loads(spare.read_text("utf-8"))
    if not opens(config, new):
        raise SystemExit(f"저장된 비밀번호 두 벌 모두 DB와 맞지 않아 켜지 않았습니다. {file.name} 과 {spare.name} 을 지우지 말고 관리자에게 알려 주세요.")
    os.replace(spare, file)
    print("DB 비밀번호를 바꾸다 멈춘 것을 마무리했습니다.")


def rotate(config):
    """DB 비밀번호 두 개를 새로 정한다. 앱을 끈 뒤에 한다. 도중에 멈춰도 다시 켜거나 다시 바꾸면 settle 이 마무리한다."""
    with socket.socket() as s:
        if s.connect_ex((LOOPBACK, config.port)) == 0:
            raise SystemExit("앱이 켜져 있습니다. 먼저 끈 뒤에 다시 하세요.")
    ready(config)
    new, file = {"owner": secrets.token_urlsafe(32), "app": secrets.token_urlsafe(32)}, config.work / "credentials.json"
    spare = file.with_suffix(".new")
    with spare.open("w", encoding="utf-8") as f:        # 도중에 멈춰도 새 비밀번호를 잃지 않게 먼저 디스크까지 적어 둔다
        json.dump(new, f)
        f.flush()
        os.fsync(f.fileno())
    with admin(config, "postgres") as db:
        db.execute(scrambled(db, "academy_owner", new["owner"]))
        db.execute(scrambled(db, "academy_app", new["app"]))
    os.replace(spare, file)
    with admin(config):
        print("DB 비밀번호를 새로 정했습니다. 앱을 다시 켜세요.")


def start(config):
    marker(config).unlink(missing_ok=True)
    if status(config):
        log = (config.work / "postgres.log").relative_to(BASE).as_posix()
        args = [str(BIN / "pg_ctl.exe"), "start", "-D", data(config), "-l", log, "-w", "-t", "60"]
        code = detached(args, cwd=BASE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait()
        if code:
            raise subprocess.CalledProcessError(code, args)


def stop(config):
    marker(config).write_text("", "ascii")
    if status(config) != 3:
        pg("pg_ctl", "stop", "-D", data(config), "-m", "fast", "-w", stdout=subprocess.DEVNULL)


def admin(config, database="academy", **kw):
    return psycopg.connect(**config.dsn("academy_owner", config.credentials["owner"], database), **kw)


def sample():
    """설치할 때 넣는 가상 예시. (매뉴얼, {종류: 내용})"""
    main = json.loads((ROOT / "episode_format/example_episode.json").read_text("utf-8"))
    extra = json.loads((ROOT / "app/sample_extra.json").read_text("utf-8"))
    pictures = ("say_minsu", "field1", "field2", "stop_vet")
    for n, scene in enumerate(extra["video"]["scenes"]):
        scene["image"] = pictures[n % len(pictures)]
    return main["manual"], {"game": main["episode"], "video": extra["video"], "quiz": {k: extra[k] for k in ("summary", "questions")}}


def init(config):
    secure(config)
    secret = config.work / "credentials.json"
    if not secret.exists():
        secret.write_text(json.dumps({"owner": secrets.token_urlsafe(32), "app": secrets.token_urlsafe(32)}), "utf-8")
    if not (config.work / "data/PG_VERSION").exists():
        pw = config.work / "init-password"
        pw.write_text(config.credentials["owner"], "ascii")
        try:
            pg("initdb", "-D", data(config), "-U", "academy_owner", "--pwfile", pw.relative_to(BASE).as_posix(),
               "-A", "scram-sha-256", "-E", "UTF8", "--locale=C", stdout=subprocess.DEVNULL)
        finally:
            pw.unlink()
        with (config.work / "data/postgresql.conf").open("a", encoding="utf-8") as f:
            f.write(f"\nlisten_addresses = '{LOOPBACK}'\nport = {config.db_port}\nmax_connections = 40\nlogging_collector = off\n{QUIET}")
    start(config)
    settle(config)
    with admin(config, "postgres", autocommit=True) as db:
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname = 'academy_app'").fetchone():
            db.execute("CREATE ROLE academy_app LOGIN")
            db.execute(scrambled(db, "academy_app", config.credentials["app"]))
        if not db.execute("SELECT 1 FROM pg_database WHERE datname = 'academy'").fetchone():
            db.execute("CREATE DATABASE academy")
            db.execute("REVOKE ALL ON DATABASE academy, postgres, template1 FROM PUBLIC")
            db.execute("GRANT CONNECT ON DATABASE academy TO academy_app")
    with admin(config, row_factory=dict_row) as db:
        if db.execute("SELECT to_regnamespace('academy') AS n").fetchone()["n"] is None:
            for file in ("schema.sql", "approval.sql"):
                db.execute((ROOT / "app" / file).read_text("utf-8"))
            db.execute("""GRANT USAGE ON SCHEMA academy TO academy_app;
                GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA academy TO academy_app;
                -- 이력과 개정본 본문은 앱도 고치거나 지울 수 없다
                REVOKE INSERT, UPDATE, DELETE ON samples FROM academy_app;
                REVOKE UPDATE, DELETE ON course_events, admin_events, sections, decisions FROM academy_app;
                REVOKE DELETE ON users, manuals, manual_versions, courses FROM academy_app""")
            content.install_sample(db, *sample(), SAMPLE_CLIP, config.work / "video")
    ready(config)
    print(f"PostgreSQL이 {LOOPBACK}:{config.db_port}에서 켜졌습니다.")


def virtual_accounts(config):
    """요청할 때만 만드는 검증용 가상 계정. 비밀번호는 계정마다 무작위이고 이 PC의 파일에만 적는다."""
    lines = []
    with admin(config, row_factory=dict_row) as db:
        db.execute("SET search_path = academy, pg_catalog")
        for login, name, department, role in VIRTUAL:
            if not db.execute("SELECT 1 FROM users WHERE login = %s", (login,)).fetchone():
                _, password = accounts.create_user(db, None, login, name, department, role, must_change=False)
                lines.append(f"{accounts.ROLES[role]}\t{name}\t{department}\t{login}\t{password}")
    file = config.work / "virtual-accounts.txt"
    if lines:
        with file.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    print(f"가상 계정 {len(lines)}개를 새로 만들었습니다. 아이디와 비밀번호: {file.relative_to(BASE)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("init", "virtual-accounts", "start", "stop", "rotate"))
    parser.add_argument("profile", choices=tuple(PROFILES), nargs="?", default="main")
    a = parser.parse_args()
    {"init": init, "virtual-accounts": virtual_accounts, "start": ready, "stop": stop, "rotate": rotate}[a.action](Config(a.profile))
