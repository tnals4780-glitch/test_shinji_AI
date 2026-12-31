"""직원 게임 API, 운영실 화면, 공통 보안 처리."""
import _thread
import argparse
import copy
import hmac
import logging
import logging.handlers
import os
import re
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from psycopg.types.json import Jsonb
import waitress
import waitress.channel
import waitress.parser
from flask import Flask, Response, abort, g, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.exceptions import HTTPException

from episode_format import CATALOG

from . import accounts, brand, chat, community, content, extract, facts, kin, lounge, messages, photos, trim, video, whens, word, wrongs
from .config import LOOPBACK, PROFILES, Config
from .db import Database, Problem, one, trace
from .drafting import Drafting
from .guard import Guard
from .pinned import Pinned

EDIT, REVIEW, ADMIN = ("author", "admin"), ("reviewer", "admin"), ("admin",)      # 운영자는 만들기와 검수를 모두 한다. 다만 자기가 만들거나 제출한 것은 다른 사람이 승인한다(schema.sql 의 courses CHECK)
STAFF = ("author", "reviewer", "admin")
STATES, KINDS = content.STATES, content.KINDS
# 운영실 첫 화면의 「먼저 할 일」. %s 가 참이면 검수자 쪽(검수할 것), 거짓이면 작성자 쪽(고칠 것)
WAITING = """SELECT c.id, c.kind, c.state, c.problem, c.content, c.content->>'title' AS name, v.title, v.version, d.state AS clip,
                    (SELECT l.id FROM manual_versions l WHERE l.manual_id = m.id AND l.version = m.latest_version) AS latest_id
                FROM courses c JOIN manual_versions v ON v.id = c.version_id JOIN manuals m ON m.id = v.manual_id LEFT JOIN videos d ON d.course_id = c.id
                WHERE CASE WHEN %s THEN c.state = 'review' OR c.state = 'published' AND d.state = 'review' ELSE c.state = 'draft' OR c.state = 'published' AND d.state = 'failed'
                    OR c.state = 'held' AND NOT EXISTS (SELECT 1 FROM courses n WHERE n.replaces = c.id AND n.state IN ('generating','draft','review')) END
                ORDER BY c.id"""
SMALL, LARGE = 4_000_000, 200_000_000                  # 보통 요청, 파일을 올리는 요청
UPLOADS = re.compile(r"/api/studio/(extract|manuals/\d+/photos)|/studio/manuals/(new|\d+/revise)|/studio/versions/\d+/photos|/studio/lounge(/\d+)?")
COOKIES = "academy", "__Host-academy"


def plain(value):
    """저장할 수 없는 글자(NUL, 짝이 없는 대용 문자)가 섞인 요청은 받지 않는다."""
    if isinstance(value, str):
        if "\x00" in value or re.search(r"[\ud800-\udfff]", value):
            raise Problem(400, "저장할 수 없는 글자가 섞여 있습니다. 글을 지우고 직접 다시 입력하세요.")
    elif isinstance(value, dict):
        for k, v in value.items():
            plain(k)
            plain(v)
    elif isinstance(value, list):
        for v in value:
            plain(v)


def create_app(config, database, engine=None):
    app = Flask(__name__)
    app.logger = logging.getLogger("app.server")          # 켜는 방법에 따라 이름이 달라지면 Ours 가 앱의 기록까지 가린다
    app.pin = Pinned(log=app.logger)
    drafting = app.drafting = Drafting(database, app.logger, engine, app.pin)
    app.guard = None                                    # 실제로 켤 때 main() 이 붙인다
    tries = {}                                          # 게임에서 재촉을 막다 틀린 횟수. 귀띔에만 쓰고 저장하지 않는다
    app.uploaders = {}                                  # 작성자로 확인한 세션. 큰 요청을 받을지 머리글만 보고 정할 때 쓴다
    operators = {}                                      # DB가 꺼지면 누가 운영자인지 물어볼 수 없어, 최근에 확인한 세션만 기억한다
    app.config.update(MAX_CONTENT_LENGTH=SMALL, MAX_FORM_MEMORY_SIZE=1_500_000, SEND_FILE_MAX_AGE_DEFAULT=3600)
    app.json.sort_keys = False                          # 매뉴얼 절의 순서를 지킨다
    app.jinja_env.policies["json.dumps_kwargs"] = {"sort_keys": False}      # 화면에 심는 자료도 마찬가지
    app.jinja_env.globals["josa"] = facts.josa
    app.jinja_env.trim_blocks = app.jinja_env.lstrip_blocks = True
    cookie = COOKIES[config.https]
    told = threading.Event()

    def enter(login, password):
        """로그인. (토큰, 계정)"""
        shared = config.https and request.remote_addr == LOOPBACK       # 프록시가 직원 주소를 넘겨 주지 않으면 모두 한 주소로 보인다
        if shared and not told.is_set():
            told.set()
            app.logger.warning("프록시가 접속한 PC의 주소(X-Forwarded-For)를 넘기지 않아 주소별 로그인 제한을 쓰지 못합니다. docs/사내망-연결.md를 보세요.")
        plain(login)
        token = accounts.log_in(database, login, password, config.session_hours, request.remote_addr or "", shared)
        forget(request.cookies.get(cookie))             # 틀렸을 때는 이미 열려 있던 로그인을 그대로 둔다
        return token, accounts.session_user(database, token, config.idle_minutes)

    def forget(token):
        """로그인을 끝낸다."""
        app.uploaders.pop(accounts.digest(token or ""), None)
        operators.pop(accounts.digest(token or ""), None)
        accounts.log_out(database, token)

    def keep_token(r, token):
        r.set_cookie(cookie, token, httponly=True, samesite="Lax", secure=config.https, path="/")
        return r

    # ---- 공통 -------------------------------------------------------------
    @app.before_request
    def gate():
        g.user = None
        if request.endpoint in ("health", "health_db"):      # 「첫출근 켜기」는 설정과 상관없이 이 PC 주소로 묻는다
            return
        host = (urlsplit("//" + request.host).hostname or "").lower()
        if host not in config.allowed_hosts:
            raise Problem(400, f"이 주소로는 열 수 없습니다. http://127.0.0.1:{config.port} 으로 접속하거나 운영자에게 사내 주소를 물어보세요.")
        if config.https and not request.is_secure:
            raise Problem(400, "HTTPS 주소로 접속하세요.")
        if request.endpoint in ("static", "artwork", "brand_css", "brand_image", "gate_image"):      # 로그인 화면에도 쓰는 것
            return
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("Origin")
            if (origin and urlsplit(origin).netloc.lower() != request.host.lower()) or \
                    request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
                raise Problem(403, "다른 사이트에서 보낸 요청이라 처리하지 않았습니다.")
        g.user = accounts.session_user(database, request.cookies.get(cookie), config.idle_minutes, using="X-Quiet" not in request.headers)
        if g.user and g.user["role"] == "admin":
            operators[g.user["token_hash"]] = time.monotonic()
        if g.user and g.user["role"] in EDIT:
            if len(app.uploaders) > 1000:
                app.uploaders.clear()
            app.uploaders[g.user["token_hash"]] = (time.monotonic(), g.user["id"])
        if request.endpoint in ("extract_file", "add_photos", "add_photo", "new_manual", "revise", "lounge_add", "lounge_change", "set_banner") and g.user and g.user["role"] in EDIT:
            request.max_content_length = LARGE
        open_pages = ("login", "log_in", "log_in_here", "log_out", "signup", "send_signup")
        if g.user is None and request.endpoint not in open_pages:
            if request.path.startswith("/api/"):
                raise Problem(401, "로그인이 만료되었습니다. 다시 로그인하세요.")
            if request.method == "GET" and not request.path.startswith("/media/"):
                return redirect(url_for("login"))
            raise Problem(401, "로그인이 필요합니다.")
        if g.user and request.method not in ("GET", "HEAD") and request.endpoint not in ("log_in", "log_in_here", "log_out"):
            sent = request.headers.get("X-CSRF") or request.form.get("csrf", "")
            if not hmac.compare_digest(sent.encode(), g.user["csrf"].encode()):
                stale = Problem(403, "다른 탭에서 계정이 바뀌었거나 화면이 오래되었습니다. 새로 고친 뒤 다시 하세요.")
                stale.code = "stale"
                raise stale
        if g.user and g.user["must_change"] and request.endpoint not in ("password", "set_password", *open_pages):
            if request.path.startswith("/api/"):
                raise Problem(403, "비밀번호를 먼저 바꿔 주세요.")
            return redirect(url_for("password"))
        if g.user or request.endpoint == "log_in":
            plain([request.args.to_dict(False), [v for k, vs in request.form.lists() for v in (k, *vs) if k != "text"],     # 매뉴얼 본문은 등록할 때 스스로 지운다
                   [f.filename or "" for _, fs in request.files.lists() for f in fs]])

    @app.after_request
    def headers(r):
        r.headers["Content-Security-Policy"] = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
                                                "media-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "same-origin"
        if config.https:
            r.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.endpoint in ("brand_css", "brand_image", "gate_image", "home_image") and r.status_code == 200:      # 주소에 번호가 붙어 바뀌면 새로 받는다
            r.headers["Cache-Control"] = "private, max-age=604800"
        elif request.endpoint not in ("static", "artwork"):
            r.headers["Cache-Control"] = "no-store"
        elif request.path.endswith((".js", ".css")):
            r.headers["Cache-Control"] = "no-cache"
        return r

    def fail(status, message, code="", **more):
        if request.path.startswith("/api/"):
            return jsonify(error=message, code=code), status
        return render_template("message.html", message=message, **more), status

    @app.errorhandler(Problem)
    def problem(e):
        return fail(e.status, e.message, getattr(e, "code", ""))

    @app.errorhandler(HTTPException)
    def http_problem(e):
        text = {404: "없는 주소입니다.", 405: "이 주소에서는 할 수 없는 일입니다.", 413: "보낸 내용이 너무 큽니다. 파일은 20MB까지 올릴 수 있습니다.", 400: "요청을 읽지 못했습니다."}
        return fail(e.code, text.get(e.code, "요청을 처리하지 못했습니다."))

    @app.errorhandler(psycopg.OperationalError)
    @app.errorhandler(psycopg.InterfaceError)
    def no_database(e):
        if isinstance(e, psycopg.errors.LockNotAvailable):
            return fail(503, "다른 사람이 같은 내용을 저장하고 있어 저장하지 못했습니다. 잠시 뒤 다시 하세요.")
        app.logger.error("DB 연결 문제: %s", e)
        seen = operators.get(accounts.digest(request.cookies.get(cookie) or ""))
        steps = app.guard.steps() if app.guard and seen and time.monotonic() - seen < config.session_hours * 3600 else []
        reading = request.method in ("GET", "HEAD")
        text = "저장소가 잠시 멈췄습니다. 이미 저장한 내용은 그대로 있습니다. " + (
            "잠시 뒤 다시 열어 주세요." if request.path.startswith("/api/") and reading else
            "자동으로 다시 연결합니다. 5분이 지나도 열리지 않으면 운영자에게 문의하세요." if reading else
            "방금 한 일은 저장되지 않았을 수 있습니다. 쓰던 화면을 닫지 말고 잠시 뒤 다시 시도하세요.")
        r = app.make_response(fail(503, text, title="잠시 뒤 다시 열어 주세요", steps=steps))
        r.headers["Retry-After"] = "5"
        if reading and not request.path.startswith(("/api/", "/media/")):
            r.headers["Refresh"] = "5"
        return r

    @app.errorhandler(psycopg.DataError)
    def bad_value(e):
        app.logger.warning("저장할 수 없는 값: %s", type(e).__name__)
        return fail(400, "저장할 수 없는 글자나 숫자가 섞여 있습니다. 고친 뒤 다시 시도하세요.")

    @app.errorhandler(Exception)
    def unexpected(e):
        trace(app.logger, f"처리하지 못한 오류 ({request.endpoint})", e)
        return fail(500, "오류가 발생해 저장되지 않았습니다. 새로고침 후 다시 시도하고, 계속되면 운영자에게 문의하세요.")

    def shut_uploads(uid):
        """이 사람의 로그인을 끝냈다. 옛 쿠키로 큰 요청을 보내지 못하게 한다."""
        for key in [k for k, (_, who) in list(app.uploaders.items()) if who == uid]:
            app.uploaders.pop(key, None)

    def need(*roles):
        if g.user["role"] not in roles:
            raise Problem(403, "이 화면을 쓸 권한이 없습니다.")

    def spots(errors):
        return [{"text": str(e), "path": getattr(e, "path", "")} for e in errors]

    def body():
        try:
            data = request.get_json(silent=True)
            plain(data)
        except RecursionError:                          # 끝없이 겹친 괄호
            data = None
        if not isinstance(data, dict):
            raise Problem(400, "요청을 읽지 못했습니다.")
        return data

    @app.context_processor
    def common():
        return {"user": g.get("user"), "brand": brand.look(database), "brand_stamp": brand.stamp(brand.look(database)), "ROLES": accounts.ROLES, "STATES": STATES, "state_name": content.state_name, "KINDS": KINDS, "PLAYS": content.PLAYS, "pin": app.pin.name, "FACT_KINDS": facts.KINDS, "AID": community.HELP, "EDGES": word.EDGES.lstrip("# ")}

    @app.get("/brand.css")
    def brand_css():
        return Response(brand.css(brand.look(database)), mimetype="text/css")

    @app.get("/brand/image")
    def brand_image():
        with database.tx() as db:
            data = brand.picture(db)
        return Response(data, mimetype="image/webp") if data else abort(404)

    def banner_picture(which):
        with database.tx() as db:
            data = brand.picture(db, "banner_" + which)
        return Response(data, mimetype="image/webp") if data else abort(404)

    @app.get("/brand/gate")
    def gate_image():
        return banner_picture("gate")

    @app.get("/brand/home")
    def home_image():
        return banner_picture("home")

    @app.get("/art/<key>")
    def artwork(key):
        """그림 번호(인물, 자세, 배경)를 파일로 바꾸는 단 한 곳. 새 캐릭터 그림은 여기만 바꿔 연결한다."""
        if not key.replace("_", "").isalnum() or not (Path(app.static_folder) / "art" / f"{key}.webp").is_file():
            abort(404)
        return send_file(Path(app.static_folder) / "art" / f"{key}.webp", mimetype="image/webp", max_age=3600)

    # ---- 로그인 -----------------------------------------------------------
    @app.get("/healthz")
    def health():
        return "ok"

    @app.get("/healthz/db")
    def health_db():
        return ("ready", 200) if database.up else ("down", 503)

    @app.get("/login")
    def login():
        return redirect("/") if g.user else render_template("login.html", error="")

    @app.post("/login")
    def log_in():
        try:
            token, user = enter(request.form.get("login", ""), request.form.get("password", ""))
        except Problem as e:
            if e.status == 401:                         # 승인을 기다리는 신청이면 그렇게 알린다
                with database.tx() as db:
                    if accounts.signup_waiting(db, request.form.get("login", "")):
                        e = Problem(403, "가입 신청이 아직 승인되지 않았습니다. 운영자가 승인하면 신청할 때 정한 비밀번호로 로그인할 수 있습니다.")
            return render_template("login.html", error=e.message, login=request.form.get("login", "")[:40]), e.status
        return keep_token(redirect("/" if user["role"] == "employee" else url_for("studio")), token)     # 만드는 사람과 검수자는 일하는 화면부터

    @app.get("/signup")
    def signup():
        return redirect("/") if g.user else render_template("signup.html", error="", form={})

    @app.post("/signup")
    def send_signup():
        f = request.form
        try:
            with database.tx() as db:
                accounts.request_signup(db, f.get("login"), f.get("name"), f.get("department"), f.get("password"), f.get("again"), f.get("note"), request.remote_addr or "")
        except Problem as e:
            return render_template("signup.html", error=e.message, form={k: f.get(k, "")[:200] for k in ("login", "name", "department", "note")}), e.status
        return render_template("signup.html", done=True, form={"login": f.get("login", "").strip().lower()[:40]})

    @app.post("/api/login")
    def log_in_here():
        """쓰던 화면을 떠나지 않고 다시 로그인한다."""
        d = body()
        token, user = enter(str(d.get("login") or ""), str(d.get("password") or ""))
        return keep_token(jsonify(id=user["id"], csrf=user["csrf"], must_change=user["must_change"]), token)

    @app.post("/logout")
    def log_out():
        forget(request.cookies.get(cookie))
        r = redirect(url_for("login"))
        r.delete_cookie(cookie, path="/", secure=config.https, httponly=True, samesite="Lax")
        return r

    @app.get("/password")
    def password():
        return render_template("password.html", error="")

    @app.post("/password")
    def set_password():
        try:
            if request.form.get("new") != request.form.get("again"):
                raise Problem(400, "새 비밀번호 두 칸이 서로 다릅니다.")
            with database.tx() as db:
                accounts.change_password(db, g.user, request.form.get("current", ""), request.form.get("new", ""))
            shut_uploads(g.user["id"])
        except Problem as e:
            return render_template("password.html", error=e.message), e.status
        return redirect("/" if g.user["role"] == "employee" else url_for("studio"))

    # ---- 직원 게임 --------------------------------------------------------
    @app.get("/")
    def home():
        return render_template("game.html", preview="")

    @app.get("/api/me")
    def me():
        with database.tx() as db:
            days = community.retention_days(db)
        return jsonify(brand=brand.look(database), id=g.user["id"], name=g.user["name"], shown=accounts.shown(g.user["name"], g.user["twin"]), department=g.user["department"], character=g.user["character"], csrf=g.user["csrf"],
                       avatar=g.user["avatar"], staff=g.user["role"] != "employee", admin=g.user["role"] == "admin", noticed=g.user["board_notice_at"] is not None, retention_days=days, help=community.HELP,
                       report_reasons=community.REASONS, scenes=CATALOG["scenes"], shared=CATALOG["shared"], people=CATALOG["people"])

    @app.post("/api/character")
    def character():
        who = body().get("character")
        if who not in accounts.CHARACTERS:
            raise Problem(400, "캐릭터를 선택하세요.")
        with database.tx() as db:       # 실명 공개 안내는 캐릭터를 고르는 첫 화면에 함께 나온다
            db.execute("UPDATE users SET character = %s, board_notice_at = coalesce(board_notice_at, now()) WHERE id = %s", (who, g.user["id"]))
        return jsonify(ok=True)

    @app.post("/api/avatar")
    def avatar():
        a = accounts.check_avatar(body().get("avatar"))
        with database.tx() as db:       # 실명 공개 안내는 꾸미기 화면에 함께 나온다. 옛 캐릭터 칸은 이야기 속 「나」로 둔다
            db.execute("UPDATE users SET avatar = %s, character = coalesce(character, 'rookie'), board_notice_at = coalesce(board_notice_at, now()) WHERE id = %s",
                       (Jsonb(a), g.user["id"]))
        return jsonify(ok=True, avatar=a)

    @app.get("/api/world")
    def world():
        with database.tx() as db:
            letters = content.letters(db, g.user)
            lounge_list = [{"id": r["id"], "title": r["title"], "about": r["about"]} for r in lounge.listing(db)]
            return jsonify(**content.world(db, g.user), lounge=lounge_list, unread=sum(not x["read"] for x in letters), chat=chat.news(db, g.user)["count"], mail=messages.waiting(db, g.user)["count"],
                           new_replies=community.new_replies(db, g.user), notes=community.list_posts(db, g.user, limit=5))

    @app.get("/api/episodes/<int:cid>")
    def episode(cid):
        with database.tx() as db:
            row = content.live_course(db, g.user, cid, "game")
            return jsonify(id=cid, kind="game", manual_id=row["manual_id"], episode=content.play_view(row["content"], row["facts"], content.get_sections(db, row["version_id"]), row["fields"].get("cells")), next=content.next_game(db, g.user, cid),
                           quizzes=content.quizzes(db, g.user, row["manual_id"]), progress=content.my_progress(db, g.user, cid))

    @app.put("/api/episodes/<int:cid>/progress")
    def progress(cid):
        d = body()
        with database.tx() as db:
            ok, now = content.save_progress(db, g.user, cid, d.get("state"), d.get("tab", ""), d.get("seq", 0), d.get("n", 0))
        return (jsonify(ok=True, n=now["n"]), 200) if ok else (jsonify(error="다른 화면에서 이어 한 진행이 있어 옛 진행을 저장하지 않았습니다.", code="behind", progress=now), 409)

    @app.post("/api/episodes/<int:cid>/decide")
    def decide(cid):
        d = body()
        with database.tx() as db:
            return jsonify(content.decide(db, g.user, cid, d.get("round"), d.get("choice"), d.get("action"), tries))

    @app.post("/api/episodes/<int:cid>/push")
    def push(cid):
        d = body()
        with database.tx() as db:
            row = content.live_course(db, g.user, cid, "game")
            return jsonify(content.push_back(row["content"], d.get("round"), d.get("push"), d.get("clue"), tries, (g.user["id"], cid), content.my_progress(db, g.user, cid)["cleared"], d.get("turn")))

    @app.get("/api/quizzes/<int:cid>")
    def quiz(cid):
        with database.tx() as db:
            row = content.live_course(db, g.user, cid, "quiz")
            return jsonify(id=cid, kind="quiz", manual_id=row["manual_id"], title=row["manual_title"],
                           questions=content.quiz_view(row["content"], row["facts"], content.get_sections(db, row["version_id"]), row["fields"].get("cells")))

    @app.post("/api/quizzes/<int:cid>/answer")
    def quiz_answer(cid):
        with database.tx() as db:
            return jsonify(content.quiz_answer(db, g.user, content.live_course(db, g.user, cid, "quiz"), body().get("index"), body().get("choice")))

    @app.post("/api/search")
    def search():
        question = " ".join(str(body().get("question") or "").split())
        if not 2 <= len(question) <= 200:
            raise Problem(400, "찾는 내용을 2자에서 200자까지 입력하세요.")
        with database.tx() as db:       # 부서와 현행 판은 찾기 전에 거른다
            seen = content.in_view(db, g.user)      # 본문보다 먼저 읽는다. 그사이 바뀌면 답을 줄 때 다르다고 나온다
            passages, contact = content.passages(db, g.user), community.contact(db)
        hits, ticket = drafting.search(g.user["id"], question, passages, seen)
        blocks = content.widen(passages, content.originals(passages, hits))
        return jsonify(sections=content.shown(passages, blocks), kin=content.related(passages, question, blocks, drafting.hurt(question)), ticket=ticket, hurt=drafting.hurt(question), rescue=content.rescue(passages, question), help=community.HELP, contact=contact)

    @app.get("/api/rescue")
    def rescue():
        """‘다쳤거나 위험해요’ 단추. 질문도 모델도 없이 응급 절과 연락처를 준다."""
        with database.tx() as db:
            return jsonify(rescue=content.rescue(content.passages(db, g.user)), help=community.HELP, contact=community.contact(db))

    @app.get("/api/search/<ticket>")
    def search_answer(ticket):
        def now():
            with database.tx() as db:
                return content.in_view(db, g.user)
        return jsonify(drafting.answer(g.user["id"], ticket, now))

    @app.get("/api/manuals")
    def manuals():
        with database.tx() as db:
            return jsonify(content.manuals(db, g.user))

    @app.get("/api/manuals/<int:mid>")
    def manual(mid):
        with database.tx() as db:
            return jsonify(content.manual(db, g.user, mid))

    @app.get("/api/letters")
    def letters():
        with database.tx() as db:
            return jsonify(content.letters(db, g.user))

    @app.get("/api/news")
    def news():
        with database.tx() as db:
            return jsonify(manuals=content.news(db, g.user), mail=messages.waiting(db, g.user), chat=chat.news(db, g.user))

    @app.get("/api/messages")
    def my_messages():
        with database.tx() as db:
            return jsonify(messages.mine(db, g.user))

    @app.post("/api/messages")
    def write_message():
        with database.tx() as db:
            messages.reply(db, g.user, body().get("body"))
            return jsonify(messages.mine(db, g.user))

    @app.post("/api/messages/<int:upto>/read")
    def read_messages(upto):
        with database.tx() as db:
            messages.read(db, g.user["id"], min(upto, 2 ** 62), office=False)
        return jsonify(ok=True)

    # ---- 채팅 ----
    @app.get("/api/chat")
    def chat_home():
        with database.tx() as db:
            return jsonify(chat.home(db, g.user))

    @app.get("/api/chat/people")
    def chat_people():
        with database.tx() as db:
            return jsonify(chat.people(db, g.user))

    @app.post("/api/chat/desk")
    def chat_desk():
        with database.tx() as db:
            return jsonify(id=chat.desk(db, g.user))

    @app.post("/api/chat/direct")
    def chat_direct():
        with database.tx() as db:
            return jsonify(id=chat.direct(db, g.user, body().get("id")))

    @app.post("/api/chat/rooms")
    def chat_create():
        d = body()
        with database.tx() as db:
            return jsonify(id=chat.create(db, g.user, d.get("name"), d.get("people"))), 201

    @app.get("/api/chat/rooms/<int:rid>")
    def chat_view(rid):
        with database.tx() as db:
            return jsonify(chat.view(db, g.user, rid, request.args.get("after", 0, int), request.args.get("before", 0, int)))

    @app.patch("/api/chat/rooms/<int:rid>")
    def chat_change(rid):
        d = body()
        with database.tx() as db:
            chat.change(db, g.user, rid, d.get("name"))
        return jsonify(ok=True)

    @app.post("/api/chat/rooms/<int:rid>/<any(invite,leave,close,read,kick,host,say):what>")
    def chat_do(rid, what):
        d = body()
        n = d.get("id") if type(d.get("id")) is int and 0 <= d["id"] < 2 ** 62 else 0
        with database.tx() as db:
            if what == "say":
                return jsonify(id=chat.say(db, g.user, rid, d.get("body")))
            {"invite": lambda: chat.invite(db, g.user, rid, d.get("people")), "leave": lambda: chat.leave(db, g.user, rid), "close": lambda: chat.close(db, g.user, rid),
             "read": lambda: chat.read(db, g.user, rid, n), "kick": lambda: chat.kick(db, g.user, rid, n), "host": lambda: chat.host(db, g.user, rid, n)}[what]()
        return jsonify(ok=True)

    @app.delete("/api/chat/messages/<int:mid>")
    def chat_erase(mid):
        with database.tx() as db:
            chat.erase(db, g.user, mid)
        return jsonify(ok=True)

    @app.post("/api/chat/messages/<int:mid>/report")
    def chat_report(mid):
        with database.tx() as db:
            chat.report(db, g.user, mid, body().get("reason"))
        return jsonify(ok=True)

    @app.post("/api/letters/<int:vid>/read")
    def read_letter(vid):
        with database.tx() as db:
            content.read_letter(db, g.user, vid)
        return jsonify(ok=True)

    def send_video(row, kind):
        path = config.work / "video" / row["file"]
        if not row["file"] or not path.is_file():
            raise Problem(404, "영상 파일이 없습니다.")
        return send_file(path if kind == "webm" else path.with_suffix(".vtt"),
                         mimetype="video/webm" if kind == "webm" else "text/vtt", conditional=True)

    @app.get("/media/video/<int:cid>.<any(webm,vtt):kind>")
    def media(cid, kind):
        with database.tx() as db:
            content.live_course(db, g.user, cid, "video")
            return send_video(one(db, "SELECT file FROM videos WHERE course_id = %s AND state = 'published'", (cid,)), kind)

    @app.get("/media/lounge/<int:vid>")
    def lounge_media(vid):
        with database.tx() as db:
            row = one(db, "SELECT file, mime, hidden FROM lounge_videos WHERE id = %s", (vid,), "영상이 없습니다.")
        if row["hidden"] and g.user["role"] != "admin":
            raise Problem(404, "영상이 없습니다.")
        path = config.work / "lounge" / row["file"]
        if not path.is_file():
            raise Problem(404, "영상 파일이 없습니다.")
        return send_file(path, mimetype=row["mime"], conditional=True)

    # ---- 게시판 -----------------------------------------------------------
    @app.get("/api/posts")
    def posts():
        with database.tx() as db:
            a = request.args
            return jsonify(community.list_posts(db, g.user, a.get("manual", type=int), before=a.get("before", type=int), since=a.get("since", type=int),
                                                category=a.get("category") or None, q=a.get("q") or None, mine=a.get("mine") or None, sort=a.get("sort") or "new"))

    @app.get("/api/posts/notices")
    def notices():
        with database.tx() as db:
            return jsonify(community.notices(db, g.user))

    @app.get("/api/board")
    def board_info():
        """게시판 화면이 처음 묻는 것: 말머리, 내 역할, 공지."""
        with database.tx() as db:
            return jsonify(categories=community.CATEGORIES, can_notice=g.user["role"] == "admin", pictures=community.PICTURES,
                           notices=community.notices(db, g.user), new_replies=community.new_replies(db, g.user))

    @app.post("/api/posts")
    def ask():
        d = body()
        mid = d.get("manual_id")
        if mid is not None and type(mid) is not int:
            raise Problem(400, "매뉴얼 번호가 올바르지 않습니다.")
        with database.tx() as db:
            return jsonify(id=community.ask(db, g.user, d.get("title"), d.get("body"), mid, d.get("context") or "", d.get("category"), d.get("images"))), 201

    @app.patch("/api/posts/<int:pid>")
    def edit_post(pid):
        d = body()
        with database.tx() as db:
            community.edit(db, g.user, pid, d.get("title"), d.get("body"), d.get("category"), d.get("images"))
        return jsonify(ok=True)

    @app.post("/api/posts/<int:pid>/like")
    def like_post(pid):
        with database.tx() as db:
            return jsonify(community.like(db, g.user, pid))

    @app.post("/api/post-images")
    def upload_post_image():
        with database.tx() as db:
            return jsonify(id=community.upload_picture(db, g.user, body().get("data"))), 201

    @app.get("/api/post-images/<int:iid>")
    def post_image(iid):
        with database.tx() as db:
            data = community.picture(db, g.user, iid)
        return Response(data, mimetype="image/webp", headers={"Cache-Control": "private, max-age=600"})

    @app.get("/api/posts/<int:pid>")
    def thread(pid):
        with database.tx() as db:
            return jsonify(community.thread(db, g.user, pid))

    @app.post("/api/posts/<int:pid>/replies")
    def answer(pid):
        with database.tx() as db:
            return jsonify(id=community.answer(db, g.user, pid, body().get("body"))), 201

    @app.delete("/api/posts/<int:pid>")
    def delete_post(pid):
        with database.tx() as db:
            community.delete(db, g.user, pid)
        return jsonify(ok=True)

    @app.post("/api/posts/<int:pid>/hide")
    def hide_post(pid):
        """운영자가 직원 게시판 화면에서 글을 가린다."""
        need(*ADMIN)
        with database.tx() as db:
            community.moderate(db, g.user["id"], pid, "hide", "게시판 화면에서 운영자가 가림")
        return jsonify(ok=True)

    @app.post("/api/posts/<int:pid>/report")
    def report(pid):
        with database.tx() as db:
            community.report(db, g.user, pid, body().get("reason"))
        return jsonify(ok=True)

    # ---- 운영실: 매뉴얼 등록 -------------------------------------------------
    @app.get("/studio")
    def studio():
        need(*STAFF)
        if g.user["role"] == "admin":
            return redirect(url_for("admin_home"))
        return workbench()

    @app.get("/studio/content")
    def admin_content():
        """운영자의 매뉴얼·퀴즈 만들기 화면. 작성자와 같은 화면이다."""
        need(*ADMIN)
        return workbench()

    def workbench():
        with database.tx() as db:
            rows = db.execute("""SELECT m.*, v.title, v.id AS version_id, v.created_at AS revised_at, v.facts_state,
                    (SELECT json_agg(json_build_object('id', c.id, 'state', c.state, 'kind', c.kind, 'title', c.content->>'title',
                        'clip', (SELECT d.state FROM videos d WHERE d.course_id = c.id)) ORDER BY c.id)
                     FROM courses c JOIN manual_versions cv ON cv.id = c.version_id WHERE cv.manual_id = m.id AND c.state <> 'retired') AS courses
                FROM manuals m JOIN manual_versions v ON v.manual_id = m.id AND v.version = m.latest_version ORDER BY v.created_at DESC""").fetchall()
            waiting = db.execute(WAITING, (g.user["role"] == "reviewer",)).fetchall()
            if g.user["role"] == "admin":               # 운영자는 고칠 초안과 검수할 콘텐츠를 함께 본다
                waiting += [r | {"review": True} for r in db.execute(WAITING, (True,)).fetchall() if r["id"] not in {w["id"] for w in waiting}]
            if g.user["role"] in REVIEW:            # 새 판에서 앞뒤 글만 바뀌어, 보고 확인하면 그대로 이어 쓸 수 있는 콘텐츠
                for x in db.execute("""SELECT c.id, l.id AS latest_id FROM courses c JOIN manual_versions v ON v.id = c.version_id JOIN manuals m ON m.id = v.manual_id
                        JOIN manual_versions l ON l.manual_id = m.id AND l.version = m.latest_version
                        WHERE l.facts_state = 'confirmed' AND (c.state = 'held' OR c.state = 'published' AND v.id <> l.id) ORDER BY c.id""").fetchall():
                    row, info, _, items, why, seen = content.look_again(db, x["id"])
                    if items and not why and not content.confirmed(row, why, seen) and g.user["id"] not in (row["created_by"], row["submitted_by"], info["created_by"]):
                        waiting.append(row | {"name": content.course_title(row), "title": info["title"], "version": info["version"], "latest_id": x["latest_id"], "clip": None, "again": len(items)})
            newer = [m for m in rows if m["current_version"] and m["latest_version"] > m["current_version"]]
            for m in newer:                             # 누가 무엇을 기다리게 하고 있는지 맨 위에 알린다
                m["changed"] = [k for k, (_, later) in content.readable_sections(db, m["id"], db.execute("SELECT id FROM manual_versions WHERE manual_id = %s AND version = %s", (m["id"], m["current_version"])).fetchone()["id"]).items() if later]
                m["held"] = sum(c["state"] == "held" for c in m["courses"] or [])
                m["waited"] = content.waited(db.execute("SELECT extract(epoch FROM now() - %s)::bigint AS s", (m["revised_at"],)).fetchone()["s"])
        for x in waiting:
            x["holes"] = content.holes(x["content"]) if x["state"] == "draft" else 0
        return render_template("studio.html", manuals=rows, waiting=waiting, newer=newer)

    readings = extract.Readings()

    @app.post("/api/studio/extract")
    def extract_file():
        need(*EDIT)
        file = request.files.get("file")
        if not file or not file.filename:
            raise Problem(400, "파일을 선택하세요.")
        text, notes, asks, hidden, edges = got = extract.extract(file.filename, file.read())
        read_id = readings.add(g.user["id"], file.filename, got)
        sections, _ = content.split_manual(text)
        return jsonify(read_id=read_id, text=text, notes=notes, asks=asks, hidden=hidden, edges=edges, sections=list(sections))

    def store_files(mid):
        """매뉴얼 파일 속 그림과 함께 고른 사진을 후보로 넣는다. 읽지 못한 것은 건너뛰고 개수를 화면에 알린다."""
        file, failed = request.files.get("file"), 0
        with database.tx() as db:
            content.lock_manual(db, mid)
            have = {(p["name"], p["page"]) for p in photos.listing(db, mid) if p["origin"] == "manual"}
            found = [(d, n, "manual", p) for d, n, p in photos.from_file(file.filename, file.read())] if file and file.filename else []
            found = [x for x in found if (x[1], x[3]) not in have or not x[1]] if not have or any(x[1] for x in found) else []
            found += [(f.read(), photos.tidy_name(f.filename), "upload", None) for f in request.files.getlist("photos") if f.filename]
            for d, name, origin, page in found:
                try:
                    photos.add(db, config.work / "photos", mid, g.user["id"], d, name, origin=origin, page=page)
                except Problem:
                    failed += 1
        return failed

    def left_lines(form):
        """본문에 넣지 않은 줄(워드의 머리말, 바닥글, 숨긴 글)과 PDF의 끊긴 줄을 정하지 않았으면 등록하지 않는다. 물을 줄이 있었는지는 서버의 기록으로 본다."""
        file = request.files.get("file")
        data = file.read() if file and file.filename else b""
        if data:
            file.seek(0)
        known = readings.find(g.user["id"], form.get("read_id", ""), form.get("source_file", ""), form.get("text", ""))
        if why := extract.settled(file.filename if data else "", data, form.get("text", ""), form, known):
            raise Problem(400, why)
        return known

    def departments(db):
        return [r["department"] for r in db.execute("SELECT DISTINCT department FROM users WHERE retired_at IS NULL ORDER BY 1")]

    @app.route("/studio/manuals/new", methods=["GET", "POST"])
    def new_manual():
        need(*EDIT)
        with database.tx() as db:
            page = {"manual": None, "known": departments(db)}
        if request.method == "GET":
            return render_template("manual_form.html", form={}, error="", **page)
        f = request.form
        try:
            known = left_lines(f)
            with database.tx() as db:
                mid, vid = content.add_manual(db, g.user["id"], f.get("title", ""), content.clean_departments(f.get("departments", "")),
                                            f.get("text", ""), f.get("source_file", ""))
        except Problem as e:
            return render_template("manual_form.html", form=f, error=e.message, **page), e.status
        readings.done(known)
        failed = store_files(mid)
        drafting.organize(vid, f.get("how") != "split")
        return redirect(url_for("facts_page", vid=vid, failed=failed or None))

    @app.route("/studio/manuals/<int:mid>/revise", methods=["GET", "POST"])
    def revise(mid):
        need(*EDIT)
        with database.tx() as db:
            row = one(db, """SELECT m.*, v.title, v.id AS version_id, v.departments AS wanted FROM manuals m JOIN manual_versions v ON v.manual_id = m.id
                AND v.version = m.latest_version WHERE m.id = %s""", (mid,), "매뉴얼이 없습니다.")
            text = content.manual_text(content.get_sections(db, row["version_id"]), content.get_pages(db, row["version_id"]))
            page = {"manual": row, "known": departments(db)}
        if request.method == "GET":
            return render_template("manual_form.html", error="", form={"title": row["title"], "text": text, "departments": ", ".join(row["wanted"]), "expected": row["latest_version"]}, **page)
        f = request.form
        try:
            known = left_lines(f)
            with database.tx() as db:
                vid = content.revise(db, g.user["id"], mid, f.get("expected", 0, int), f.get("title", row["title"]), f.get("note", ""),
                                     content.clean_departments(f.get("departments", "")), f.get("text", ""), f.get("source_file", ""))
        except Problem as e:
            return render_template("manual_form.html", form=f, error=e.message, **page), e.status
        readings.done(known)
        failed = store_files(mid)
        drafting.organize(vid, f.get("how") != "split")
        return redirect(url_for("facts_page", vid=vid, failed=failed or None))

    @app.post("/api/studio/manuals/<int:mid>/stops")
    def stops(mid):
        need(*EDIT)
        d = body()
        with database.tx() as db:
            return jsonify(stops=content.would_stop(db, mid, str(d.get("title") or ""), str(d.get("text") or "")))

    # ---- 운영실: 정리 자료 ---------------------------------------------------
    @app.get("/studio/versions/<int:vid>/facts")
    def facts_page(vid):
        need(*STAFF)
        with database.tx() as db:
            info, sections = content.version_info(db, vid), content.get_sections(db, vid)
            prev = content.previous(db, info, filled=True)
            old = {(f["source_section"], f["sentence"]) for f in prev["facts"]} if prev else None
            low = facts.under(sections)
            told, was = info["emergency"], content.previous(db, info)
            guess = told if told is not None else [k for k in sections if k in ((was or {}).get("emergency") or []) or k in facts.aid(sections)]
            used = db.execute("SELECT 1 FROM courses WHERE version_id = %s AND state IN ('generating','review','published') LIMIT 1", (vid,)).fetchone()
        editable = g.user["role"] in EDIT and info["version"] == info["latest_version"] and info["facts_state"] in ("draft", "confirmed") \
            and not (info["facts_state"] == "confirmed" and used)
        data = {"id": vid, "facts_no": info["facts_no"], "csrf": g.user["csrf"], "kinds": facts.KINDS, "sections": sections, "lines": {k: facts.listed(b) for k, b in sections.items()}, "items": info["facts"], "never": [f["sentence"] for f in info["facts"] if facts.barred(f, low)],
                "problems": facts.problems(info["facts"], sections), "whens": sections.whens, "names": {k: whens.heads.name_of(k) if k != content.PREAMBLE and k != whens.book(sections) else "" for k in sections}, "cover": whens.cover(sections), "ask": whens.ask(info["facts"], sections), "editable": editable,
                "before": facts.rewrites(prev["facts"] if prev else [], info["facts"], sections),
                "fresh": [f["id"] for f in info["facts"] if old is not None and (f["source_section"], f["sentence"]) not in old]}
        return render_template("facts.html", info=info, data=data, editable=editable, revision=prev is not None, sections=sections, guess=guess, unsure=facts.unsure(sections), failed=request.args.get("failed", 0, int))

    @app.post("/studio/versions/<int:vid>/organize")
    def organize(vid):
        need(*EDIT)
        drafting.organize(vid, request.form.get("how") != "split")
        return redirect(url_for("facts_page", vid=vid))

    @app.put("/api/studio/versions/<int:vid>/facts")
    def save_facts(vid):
        need(*EDIT)
        d = body()
        if type(d.get("facts_no")) is not int:
            raise Problem(400, "요청을 읽지 못했습니다.")
        with database.tx() as db:
            items, bad, sections = content.save_facts(db, vid, d["facts_no"], d.get("items"), d.get("whens"))
            return jsonify(facts_no=d["facts_no"] + 1, items=items, problems=bad, whens=sections.whens, ask=whens.ask(items, sections))

    @app.post("/studio/versions/<int:vid>/confirm")
    def confirm_facts(vid):
        need(*EDIT)
        with database.tx() as db:
            content.confirm_facts(db, g.user["id"], vid, request.form.get("facts_no", 0, int), request.form.getlist("emergency"), bool(request.form.get("no_emergency")), bool(request.form.get("rest_read")))
            waiting = any(p["state"] == "new" for p in photos.listing(db, content.version_info(db, vid)["manual_id"]))
        return redirect(url_for("photos_page" if waiting else "version", vid=vid))

    # ---- 운영실: 사진 --------------------------------------------------------
    def empty_slots(db, vid):
        """이 판의 콘텐츠마다 아직 비어 있는 사진 칸."""
        out = []
        for c in db.execute("""SELECT c.*, v.title AS manual_title FROM courses c JOIN manual_versions v ON v.id = c.version_id
                WHERE c.version_id = %s AND c.state = 'draft' ORDER BY c.id""", (vid,)):
            slots = [x for x in c["fields"].get("photo_slots") or [] if not (content.piece(c["content"], x["path"]) or {}).get("photo")]
            if slots:
                out.append({"id": c["id"], "name": f"{KINDS[c['kind']]}: {content.course_title(c)}", "slots": slots, "must": sum(x["required"] for x in slots)})
        return out

    def photos_view(db, vid, form=None, crossed=(), vanished=()):
        """form 과 crossed 는 다른 사람이 먼저 고쳐 저장하지 못했을 때, 내가 적은 값과 지금 값을 나란히 보여 주기 위한 것."""
        info = content.version_info(db, vid)
        rows = photos.listing(db, info["manual_id"])
        for p in rows:
            mine = form.get(f"name_{p['id']}") if form else None
            p["was"], p["theirs"] = photos.stamp(p), p["name"] or "이름 없음"
            p["crossed"] = p["id"] in crossed
            p["now_kind"] = p["kind"]
            if mine is not None:
                p["name"], p["kind"], p["drop"] = mine, form.get(f"kind_{p['id']}"), form.get(f"drop_{p['id']}")
        return render_template("photos.html", info=info, photos=rows, gone=photos.removed(db, info["manual_id"]), needed=empty_slots(db, vid), PHOTO_KINDS=photos.KINDS,
                               failed=request.args.get("failed", 0, int), left=request.args.get("left", 0, int), crossed=crossed, vanished=vanished or request.args.getlist("gone")[:100])

    @app.get("/studio/versions/<int:vid>/photos")
    def photos_page(vid):
        need(*STAFF)
        with database.tx() as db:
            return photos_view(db, vid)

    @app.post("/studio/versions/<int:vid>/photos")
    def add_photos(vid):
        need(*EDIT)
        with database.tx() as db:
            mid = content.version_info(db, vid)["manual_id"]
            content.lock_manual(db, mid)
            vanished, left = photos.vanished(db, mid, request.form), photos.keep(db, mid, request.form)   # 고치던 이름과 종류를 먼저 적어 둔다
        return redirect(url_for("photos_page", vid=vid, failed=store_files(mid) or None, left=left or None, gone=vanished or None))

    @app.post("/studio/versions/<int:vid>/photos/erase")
    def erase_photos(vid):
        need(*EDIT)
        with database.tx() as db:
            info = content.version_info(db, vid)
            content.lock_manual(db, info["manual_id"])
            photos.erase(db, config.work / "photos", g.user["id"], info["manual_id"], info["title"])
        return redirect(url_for("photos_page", vid=vid))

    @app.post("/studio/versions/<int:vid>/photos/confirm")
    def confirm_photos(vid):
        need(*EDIT)
        with database.tx() as db:
            info = content.version_info(db, vid)
            content.lock_manual(db, info["manual_id"])
            crossed, vanished = photos.crossed(db, info["manual_id"], request.form), photos.vanished(db, info["manual_id"], request.form)
            if crossed or vanished:
                return photos_view(db, vid, request.form, crossed, vanished), 409
            photos.confirm(db, info["manual_id"], request.form)
        return redirect(url_for("version" if info["facts_state"] == "confirmed" else "facts_page", vid=vid))

    # ---- 운영실: 만들기 -----------------------------------------------------
    @app.get("/studio/versions/<int:vid>")
    def version(vid):
        need(*STAFF)
        with database.tx() as db:
            info, sections = content.version_info(db, vid), content.get_sections(db, vid)
            rows = db.execute("""SELECT c.*, v.version, v.facts, v.title AS manual_title, (SELECT d.state FROM videos d WHERE d.course_id = c.id) AS clip FROM courses c JOIN manual_versions v ON v.id = c.version_id
                WHERE c.version_id = %s AND c.state <> 'held' ORDER BY c.id DESC""", (vid,)).fetchall()
            for c in rows:
                c["name"] = content.course_title(c)
            history = db.execute("SELECT id, version, change_note, source_file, created_at, published_at FROM manual_versions WHERE manual_id = %s ORDER BY version DESC",
                                 (info["manual_id"],)).fetchall()
            return render_template("version.html", info=info, sections=sections, whens=whens.changed(sections), turning=turning(db, info), changes=changes(db, info), courses=rows, history=history, needed=empty_slots(db, vid), album=photos.listing(db, info["manual_id"]), latest=info["version"] == info["latest_version"])

    def changes(db, info):
        """지금 공개된 판과 견주어 이 새 판에서 달라진 절."""
        old = db.execute("SELECT id FROM manual_versions WHERE manual_id = %s AND version = %s", (info["manual_id"], info["current_version"] if not info["published_at"] else 0)).fetchone()
        return content.changed_sections(content.get_sections(db, old["id"]), content.get_sections(db, info["id"])) if old else []

    def turning(db, info):
        """이 새 판에서 멈췄거나, 승인하면 멈추거나 이어질 콘텐츠. 바뀐 곳의 전과 후, 콘텐츠의 해당 글을 함께 준다."""
        if info["version"] != info["latest_version"]:
            return []
        out = []
        for c in db.execute("""SELECT c.id, (SELECT n.id FROM courses n WHERE n.replaces = c.id AND n.state IN ('generating','draft','review') LIMIT 1) AS next
                FROM courses c JOIN manual_versions v ON v.id = c.version_id
                WHERE v.manual_id = %s AND (c.state = 'held' OR c.state = 'published' AND v.id <> %s) ORDER BY c.id""", (info["manual_id"], info["id"])).fetchall():
            row, _, _, items, why, seen = content.look_again(db, c["id"])
            groups, shown = {}, {k for x in items for k, _ in [*x["before"], *x["after"]]}
            for x in items:
                groups.setdefault((x["old"], x["new"]), x | {"spots": []})["spots"].append(x)
            out.append(row | {"next": c["next"], "name": content.course_title(row), "groups": list(groups.values()), "far": [x for x in items if x["far"]], "rest": [x["key"] for x in changes(db, info) if x["key"] not in shown], "why": why, "seen": seen,
                              "mark": content.confirmed(row, why, seen), "mine": g.user["id"] in (row["created_by"], row["submitted_by"], info["created_by"])})
        return out

    @app.get("/api/studio/versions/<int:vid>/state")
    def version_state(vid):
        need(*STAFF)
        with database.tx() as db:
            info = content.version_info(db, vid)
            making = db.execute("SELECT id, state, progress FROM courses WHERE version_id = %s ORDER BY id", (vid,)).fetchall()
        return jsonify(busy=info["facts_state"] == "running", key=[info["facts_state"], [[c["id"], c["state"]] for c in making]],
                       progress=[info["facts_progress"]] + [c["progress"] for c in making if c["state"] == "generating"])

    @app.post("/studio/versions/<int:vid>/approve")
    def approve_version(vid):
        need(*REVIEW)
        if not request.form.get("source_ok"):
            raise Problem(400, "바뀐 내용을 확인한 뒤 표시하세요.")
        with database.tx() as db:
            content.approve_version(db, g.user["id"], vid)
        return redirect(url_for("version", vid=vid))

    @app.post("/studio/versions/<int:vid>/courses")
    def make_course(vid):
        need(*EDIT)
        cid = drafting.make(g.user["id"], vid, request.form.get("kind"), request.form.get("how") != "hand", request.form.get("play") or "talk")
        return redirect(url_for("show_course", cid=cid))

    @app.get("/studio/courses/<int:cid>")
    def show_course(cid):
        need(*STAFF)
        with database.tx() as db:
            row = content.course(db, cid)
            if content.misfit(row["content"], content.SHAPE[row["kind"]]) is not None:
                raise Problem(409, "내용의 형식이 깨진 초안이라 열 수 없습니다. 매뉴얼 화면에서 새로 만들어 주세요.")
            info, sections = content.version_info(db, row["version_id"]), content.get_sections(db, row["version_id"])
            events = db.execute("""SELECT e.*, u.name FROM course_events e LEFT JOIN users u ON u.id = e.actor_id
                WHERE e.course_id = %s ORDER BY e.id DESC""", (cid,)).fetchall()
            clip = db.execute("SELECT * FROM videos WHERE course_id = %s", (cid,)).fetchone()
            album = [{k: p[k] for k in ("key", "name", "kind")} for p in photos.listing(db, row["manual_id"])]
            errors = (content.check_row(db, row) if row["state"] in ("draft", "review") else []) + (content.unread(row) if row["state"] == "draft" else [])
            before = content.course(db, row["replaces"]) if row["replaces"] else None
            others = [x for x in turning(db, info) if x["id"] != row["replaces"]] if row["state"] == "review" and not info["published_at"] else []
            moved = changes(db, info) if row["state"] == "review" else []
        cited = {f["id"]: f for f in info["facts"]}
        rows = [{"path": p, "name": content.path_name(p), "x": x, "evidence": (proof := content.evidence(x, info["facts"], sections)),
                 "lines": [(content.path_name(q), s, content.closeness(s, proof["text"], f"{p}/{q}" in row["fields"].get("unsourced", []))) for q, s in
                           content.walk({k: v for k, v in x.items() if k not in ("id", "source_section", "spot", "image", "effect")}) if s and not q.endswith(("image", "effect"))]}
                for p, x in content.parts(row["kind"], row["content"])]
        can_edit = g.user["role"] in EDIT and row["state"] == "draft"
        rules = content.left_out(row, sections) if row["state"] in ("draft", "review") else []
        judge = content.judging(row, info["facts"], sections, g.user["id"]) | {"kind": row["kind"], "judge": can_edit or g.user["role"] in REVIEW and row["state"] == "review", "csrf": g.user["csrf"], "id": cid}
        data = {"kind": row["kind"], "content": row["content"], "fields": {k: v for k, v in row["fields"].items() if k != "cells"}, "facts": list(cited.values()), "fact_kinds": facts.KINDS, "catalog": CATALOG, "places": content.places(row["manual_title"], "\n".join(sections.values())), "order": content.ORDER, "limits": content.limits(row["kind"]), "errors": spots(errors), "spare": trim.spare(row["kind"], row["content"]) if can_edit else {}, "origin": row["origin"],
                "photos": album, "photo_kinds": photos.KINDS, "manual_id": row["manual_id"], "csrf": g.user["csrf"], "edit_no": row["edit_no"], "id": cid}
        film = {"film": (now := video.film_of(row, clip)), "done": video.seen(row, clip, g.user["id"]), "at": showing.at(g.user["id"], cid, now)} if clip and clip["state"] == "review" and g.user["role"] in REVIEW else None
        return render_template("course.html", film=film, c=row, info=info, sections=sections, whens=whens.changed(sections), kin=kin.beside(row["kind"], row["content"], info["facts"], sections, [t for g_ in judge["groups"] for d in g_["doubts"] for t in [d["text"], *d.get("notes", ())]]) if row["state"] == "review" else [], title=content.course_title(row), rows=rows, events=events, clip=clip, errors=errors, others=others, changes=moved, played=content.played(row, g.user["id"]),
                               sha=content.sha(row["content"]), can_edit=can_edit, data=data | judge if can_edit else judge if judge["groups"] or judge["pairs"] else {}, wrong=judge["wrongs"], rules=rules, full=len(row["content"][content.ROOM[row["kind"]][0]]) >= content.ROOM[row["kind"]][1], blank=content.BLANK,
                               numbers=content.number_notes(row["kind"], row["content"], sections, row["manual_title"]) if row["state"] in ("draft", "review") else [],
                               diff=content.differences(before["content"], row["content"]) if before else None,
                               sent_back=row["fields"].get("rejected"), fixed=content.differences(row["fields"]["rejected"]["content"], row["content"]) if row["fields"].get("rejected") else [])

    @app.post("/studio/courses/<int:cid>/again")
    def look_again(cid):
        need(*REVIEW)
        with database.tx() as db:
            content.bring_back(db, g.user["id"], cid, request.form.getlist("checked"), request.form.get("seen", ""))
            info = content.course(db, cid)
            vid = one(db, "SELECT id FROM manual_versions WHERE manual_id = %s AND version = %s", (info["manual_id"], info["latest_version"]))["id"]
        return redirect(url_for("version", vid=vid) + "#again")

    @app.get("/studio/courses/<int:cid>/photo-list")
    def photo_list(cid):
        """현장에 들고 갈 촬영 목록. 인쇄하거나 글 파일로 저장한다."""
        need(*STAFF)
        with database.tx() as db:
            row = content.course(db, cid)
        slots = [x | {"done": bool((content.piece(row["content"], x["path"]) or {}).get("photo"))} for x in row["fields"].get("photo_slots") or []]
        title = f"{row['manual_title']} v{row['version']}, {KINDS[row['kind']]}: {content.course_title(row)}"
        if request.args.get("file"):
            lines = [f"촬영 목록. {title}", ""] + [f"[{'v' if x['done'] else ' '}] {n}. {x['where']}. {x['what']}\r\n    {x['how']}\r\n    {'필수' if x['required'] else '선택'}{', 다시 찍기' if x['again'] else ''}"
                                             for n, x in enumerate(slots, 1)]
            return Response("\ufeff" + "\r\n".join(lines), mimetype="text/plain", headers={"Content-Disposition": f"attachment; filename=photo-list-{cid}.txt"})
        return render_template("photo_list.html", c=row, title=title, slots=slots)

    @app.put("/api/studio/courses/<int:cid>")
    def save_course(cid):
        need(*EDIT)
        d = body()
        if type(d.get("edit_no")) is not int:
            raise Problem(400, "요청을 읽지 못했습니다.")
        with database.tx() as db:
            more = {}
            if d.get("trim") is True:                   # 비워 둔 부분을 빼고 저장한다. 바뀐 내용을 화면에 돌려준다
                old = content.course(db, cid)
                d["fields"] = content.keep_slots(old, d.get("fields"), d.get("content"))      # 빼고 나면 자리 번호가 바뀌므로 먼저 본다
                d["content"], d["fields"] = trim.trim(old["kind"], d.get("content"), d.get("fields"))
                more = {"content": d["content"], "fields": d["fields"]}
            errors = content.save_draft(db, g.user["id"], cid, d["edit_no"], d.get("content"), d.get("fields"), d.get("trim") is not True)
            row = content.course(db, cid)
            checks, spare = content.answer_checks(db, row, g.user["id"]), trim.spare(row["kind"], row["content"])
        return jsonify(edit_no=d["edit_no"] + 1, errors=spots(errors), spare=spare, **checks, **more)

    @app.post("/api/studio/courses/<int:cid>/checks")
    def check_wrong(cid):
        need(*STAFF)
        d = body()
        with database.tx() as db:
            return jsonify(content.check_wrong(db, g.user, cid, d.get("path"), d.get("key"), d.get("said"), d.get("ok") is True, d.get("fix") is True))

    @app.get("/api/studio/courses/<int:cid>/state")
    def course_state(cid):
        need(*STAFF)
        with database.tx() as db:
            clip = db.execute("SELECT state FROM videos WHERE course_id = %s", (cid,)).fetchone()
            row = content.course(db, cid)
            return jsonify(busy=row["state"] == "generating" or bool(clip) and clip["state"] == "rendering", key=[row["state"], clip["state"] if clip else None], progress=[row["progress"]])

    @app.post("/studio/courses/<int:cid>/<any(submit,withdraw,discard,retry,stop,renew,reject,publish,unpublish,video,approve_video,erase_video,more):action>")
    def act(cid, action):
        need(*(EDIT if action in ("submit", "withdraw", "discard", "video", "retry", "stop", "renew", "erase_video", "more") else REVIEW))
        f, uid = request.form, g.user["id"]
        edit_no = f.get("edit_no", 0, int)
        if action == "video":
            video.request(database, config.work / "video", uid, cid)
        elif action == "erase_video":
            with database.tx() as db:
                video.erase(db, config.work / "video", uid, cid)
        elif action == "retry":
            drafting.retry(uid, cid)
        elif action == "more":
            drafting.more(uid, cid, edit_no, f.get("fact", ""))
        elif action == "stop":
            drafting.stop(uid, cid)
        elif action == "renew":
            cid = drafting.renew(uid, cid, f.get("how") != "hand")
        else:
            with database.tx() as db:
                if action == "submit":
                    content.submit(db, uid, cid, edit_no)
                elif action == "withdraw":
                    content.withdraw(db, uid, cid, edit_no)
                elif action == "discard":
                    content.discard(db, uid, cid, edit_no)
                    return redirect(url_for("version", vid=content.course(db, cid)["version_id"]))
                elif action == "reject":
                    content.reject(db, uid, cid, edit_no, f.get("reason", ""))
                elif action == "publish":
                    if not (f.get("source_ok") and f.get("play_ok")):
                        raise Problem(400, "근거를 맞춰 보고 끝까지 해 본 뒤 두 칸에 표시하세요.")
                    content.publish(db, uid, cid, edit_no, f.get("sha", ""))
                    done = content.course(db, cid)
                elif action == "unpublish":
                    content.unpublish(db, uid, cid, f.get("reason", ""))
                else:
                    if not f.get("watched_ok"):
                        raise Problem(400, "영상을 끝까지 보고 자막이 맞는지 확인한 뒤 표시하세요.")
                    video.approve(db, uid, cid)
            if action == "publish" and done["kind"] == "video":     # 대본만 승인된 채 남지 않게 영상까지 이어서 만든다
                video.request(database, config.work / "video", done["submitted_by"], cid)
        return redirect(url_for("show_course", cid=cid))

    # ---- 사진 ---------------------------------------------------------------
    @app.post("/api/studio/manuals/<int:mid>/photos")
    def add_photo(mid):
        need(*EDIT)
        file = request.files.get("file")
        if not file:
            raise Problem(400, "사진을 선택하세요.")
        with database.tx() as db:
            content.lock_manual(db, mid)        # 담당자가 이름과 쓸 곳을 정해 올린 사진이라 바로 쓸 수 있다
            name = request.form.get("name") or photos.tidy_name(file.filename or "")
            if name and photos.seen(name) < 2:
                raise Problem(400, "사진 이름을 2자 이상 입력하세요.")
            key = photos.add(db, config.work / "photos", mid, g.user["id"], file.read(), name, request.form.get("kind"), state="ok" if photos.seen(name) > 1 else "new")
        return jsonify(key=key, name=name), 201

    @app.get("/media/photo/<int:pid>")
    def photo(pid):
        with database.tx() as db:
            one(db, "SELECT 1 FROM photos WHERE id = %s AND state <> 'removed'", (pid,), "사진이 없습니다.")
            if g.user["role"] not in STAFF:    # 직원에게는 공개된 콘텐츠에 쓰인 사진만. 영상은 사진을 이미 담고 있다
                one(db, f"SELECT 1 {content.LIVE} AND c.kind <> 'video' AND m.id = (SELECT manual_id FROM photos WHERE id = %(pid)s) AND c.content::text LIKE %(key)s LIMIT 1",
                    {"dept": g.user["department"], "pid": pid, "key": f'%"photo_{pid}"%'})
        path = config.work / "photos" / f"photo_{pid}.webp"
        if not path.is_file():
            raise Problem(404, "사진이 없습니다.")
        return send_file(path, mimetype="image/webp")

    # ---- 미리 해 보기: 작성자와 검수자만. 학습 기록은 남기지 않는다 ---------------
    @app.get("/studio/courses/<int:cid>/play")
    def preview(cid):
        need(*STAFF)
        return render_template("game.html", preview=cid)

    def draft_row(db, cid):
        need(*STAFF)
        row = content.course(db, cid)

        def filled(value):
            if isinstance(value, dict):
                return {k: v if k == "spot" else filled(v) for k, v in value.items()}
            return [filled(v) for v in value] if isinstance(value, list) else content.BLANK if isinstance(value, str) and not value.strip() else value
        row["seen"] = content.sha(row["content"])
        row["content"] = filled(copy.deepcopy(row["content"]))
        if row["kind"] == "video":
            raise Problem(400, "영상 대본은 공개한 뒤 영상으로 만들어 봅니다.")
        if row["kind"] == "game" and (errors := content.episode_errors(row["content"], None, photos.keys(db, row["manual_id"]))):
            raise Problem(409, "아직 해 볼 수 없습니다. 편집 화면에서 수정하세요. " + " / ".join(errors[:3]))
        return row

    @app.get("/api/preview/<int:cid>")
    def preview_content(cid):
        with database.tx() as db:
            row = draft_row(db, cid)
            view = (row["content"], row["facts"], content.get_sections(db, row["version_id"]), row["fields"].get("cells"))
        if row["kind"] == "quiz":
            return jsonify(id=cid, kind="quiz", manual_id=None, title=row["manual_title"], questions=content.quiz_view(*view), seen=row["seen"])
        return jsonify(id=cid, kind="game", manual_id=None, seen=row["seen"], episode=content.play_view(*view), quizzes=[],
                       progress={"state": {}, "cleared": 0, "done": False})

    @app.post("/api/preview/<int:cid>/<any(decide,answer,push):what>")
    def preview_act(cid, what):
        d = body()
        with database.tx() as db:
            row = draft_row(db, cid)
            if d.get("seen") != row["seen"]:         # 화면에서 본 글과 지금 글이 다르면 판정도 기록도 하지 않는다
                raise Problem(409, content.REOPEN)
            if what == "answer":
                got = content.quiz_answer(db, g.user, row, d.get("index"), d.get("choice"), record=False)
                content.tried(db, cid, g.user["id"], d["index"], row["seen"])
                if g.user["role"] in REVIEW and row["state"] == "review":       # 검수자는 풀면서 바로 확인한다
                    now, path = content.answer_checks(db, content.course(db, cid), g.user["id"]), f"questions/{d['index']}"
                    group = next(x for x in now["groups"] if x["path"] == path)
                    got["check"] = group | {"items": [{k: x.get(k) for k in ("good", "text", "notes", "unless", "limits")} for x in now["wrongs"] if x["path"] in group["items"]]}
                return jsonify(got)
            if row["kind"] != "game":
                raise Problem(400, "게임에서만 할 수 있습니다.")
            if what == "push":
                return jsonify(content.push_back(row["content"], d.get("round"), d.get("push"), d.get("clue"), tries, (g.user["id"], cid), turn=d.get("turn")))
            choice = content.find_choice(row["content"], d.get("round"), d.get("choice"), d.get("action"))
            cleared = d["round"] + bool(choice["correct"])
            if choice["correct"]:
                content.tried(db, cid, g.user["id"], d["round"], row["seen"])
            return jsonify(content.reveal(db, row, choice, d["round"], content.slips(d["round"], choice, tries, ("보기", g.user["id"], cid))) | {"cleared": cleared, "done": cleared >= len(row["content"]["rounds"])})

    @app.get("/studio/courses/<int:cid>/video.<any(webm,vtt):kind>")
    def preview_video(cid, kind):
        need(*STAFF)
        with database.tx() as db:
            row = one(db, """SELECT d.file FROM videos d JOIN courses c ON c.id = d.course_id
                WHERE c.id = %s AND c.state <> 'retired'""", (cid,), "닫은 영상은 볼 수 없습니다.")
            return send_video(row, kind)

    showing = video.Showing()

    @app.post("/api/studio/courses/<int:cid>/watch")
    def watch_video(cid):
        """검수자가 영상을 틀고 있다는 알림. 끝까지 이어서 본 것이 확인되면 기록한다."""
        need(*REVIEW)
        d = body()
        if type(d.get("at")) not in (int, float) or not 0 <= d["at"] < 1e5:
            raise Problem(400, "요청을 읽지 못했습니다.")
        with database.tx() as db:
            row = content.course(db, cid)
            vid = one(db, "SELECT * FROM videos WHERE course_id = %s AND state = 'review'", (cid,), "검수할 영상이 없습니다.")
            if d.get("film") != video.film_of(row, vid):
                raise Problem(409, "영상이 다시 만들어졌습니다. 화면을 새로 고친 뒤 처음부터 확인하세요.")
            at, done, why = showing.tell(g.user["id"], cid, d["film"], d["at"], vid["seconds"])
            if done and not video.seen(row, vid, g.user["id"]):
                video.watched(db, g.user["id"], cid, d["film"])
        return jsonify(at=at, done=done, why=why)

    # ---- 운영실: 운영자 대시보드 (계정, 가입 신청, 게시판, 설정, 기록) ----------------
    TABS = {"home": "처리할 일", "people": "직원 계정", "mail": "쪽지", "chat": "채팅과 상담", "reads": "개정 확인 현황", "board": "게시판", "lounge": "휴게실 영상", "settings": "설정", "log": "운영 기록"}

    def admin_page(tab="home", created=None, error="", status=200, draft=None):
        tab = tab if tab in TABS else "home"
        q = (request.args.get("q") or "").strip()[:40]
        with database.tx() as db:
            v = {"stats": community.stats(db), "signups": accounts.waiting_signups(db), "contact": community.contact(db),
                 "queue": community.queue(db), "days": community.retention_days(db), "fresh": 0}
            if tab in ("people",):
                v["users"] = db.execute(f"""SELECT u.id, u.login, u.name, u.department, u.role, u.retired_at, {accounts.TWIN} FROM users u
                    WHERE %(q)s = '' OR u.name ILIKE %(p)s OR u.department ILIKE %(p)s OR u.login ILIKE %(p)s
                    ORDER BY retired_at NULLS FIRST, department, name""", {"q": q, "p": f"%{q}%"}).fetchall()
            if tab == "mail":
                uid = (draft or request.args).get("with", 0, int)
                v["talk"] = messages.thread(db, uid) if uid else None
                v["people"], v["threads"] = ([], []) if uid else (messages.people(db), messages.threads(db))
            v["fresh"], v["reported"] = messages.office_waiting(db), chat.reported(db)
            v["desks"] = chat.desks(db)
            if tab == "chat":
                v["hours"], v["totals"] = {k: chat.hours(db, k) | chat.state(db, k) for k in chat.KINDS}, chat.totals(db)
                v["staff"] = db.execute("SELECT id, name, department, login FROM users WHERE retired_at IS NULL ORDER BY department, name, id").fetchall()
                v["parts"] = sorted({p["department"] for p in v["staff"]} | {d for d in v["desks"] if d})
            if tab == "reads":
                v["reads"] = content.letter_status(db)
            if tab == "board":
                v["notices"] = community.recent_notices(db)
                v["posts"] = community.all_posts(db, q)
            if tab == "lounge":
                v["lounge"] = lounge.listing(db, everyone=True)
                v["films"] = db.execute("""SELECT c.id, c.content->>'title' AS title, v.title AS manual_title FROM courses c JOIN videos d ON d.course_id = c.id AND d.state = 'published'
                    JOIN manual_versions v ON v.id = c.version_id WHERE c.state = 'published' AND c.kind = 'video' ORDER BY c.id DESC""").fetchall()
            if tab == "settings":
                v["told"] = db.execute("SELECT e.at, u.name FROM admin_events e LEFT JOIN users u ON u.id = e.actor_id WHERE e.action = %s ORDER BY e.id DESC LIMIT 1", (community.CONTACT,)).fetchone()
            v["events"] = db.execute("SELECT e.*, u.name FROM admin_events e LEFT JOIN users u ON u.id = e.actor_id ORDER BY e.id DESC LIMIT %s",
                                     (100 if tab == "log" else 6,)).fetchall()
        return render_template("admin.html", FONTS=brand.FONTS, SHOWS=brand.SHOWS, tab=tab, tabs=TABS, q=q, draft=draft or {}, badges={"people": len(v["signups"]), "mail": v["fresh"], "chat": len(v["reported"]), "board": v["stats"]["reports"]}, created=created, error=error, help=community.HELP,
                               incidents=app.guard.recent() if app.guard else [], **v), status

    def back_to(tab, anchor=""):
        return redirect(url_for("admin_home", tab=tab) + anchor)

    @app.get("/studio/admin")
    def admin_home():
        need(*ADMIN)
        return admin_page(request.args.get("tab", "home"))

    @app.get("/studio/people")
    def people():
        need(*ADMIN)
        return back_to("people")

    @app.post("/studio/people")
    def add_person():
        need(*ADMIN)
        f = request.form
        try:
            with database.tx() as db:
                uid, pw = accounts.create_user(db, g.user["id"], f.get("login", ""), f.get("name", ""), f.get("department", ""), f.get("role", ""))
                made = one(db, f"SELECT u.name, {accounts.TWIN} FROM users u WHERE u.id = %s", (uid,))
        except Problem as e:
            return admin_page("people", error=e.message, status=e.status)
        return admin_page("people", created=(accounts.shown(made["name"], made["twin"]), pw, made["twin"]))

    @app.post("/studio/signups/<int:sid>/<any(approve,reject):action>")
    def decide_signup(sid, action):
        need(*ADMIN)
        with database.tx() as db:
            accounts.decide_signup(db, g.user["id"], sid, action == "approve", request.form.get("role", "employee"))
        return back_to(request.form.get("tab") if request.form.get("tab") in TABS else "people")

    @app.post("/studio/brand")
    def set_brand():
        need(*ADMIN)
        file = request.files.get("file")
        try:
            with database.tx() as db:
                if request.form.get("action") == "reset":
                    brand.reset(db, g.user)
                else:
                    brand.save(db, g.user, brand.look(database), request.form, file.read() if file else b"")
        except Problem as e:
            return admin_page("settings", error=e.message, status=e.status, draft=request.form)
        finally:
            brand.forget()
        return back_to("settings", "#brand")

    @app.post("/studio/banner")
    def set_banner():
        need(*ADMIN)
        try:
            files = {k: request.files[k].read(15_000_001) for k in ("home", "gate") if k in request.files}
            with database.tx() as db:
                if request.form.get("action") == "reset":
                    brand.reset_banner(db, g.user)
                else:
                    brand.save_banner(db, g.user, brand.look(database)["banner"], request.form, files)
        except Problem as e:
            return admin_page("settings", error=e.message, status=e.status)
        finally:
            brand.forget()
        return back_to("settings", "#banner")

    @app.post("/studio/contact")
    def set_contact():
        need(*ADMIN)
        with database.tx() as db:
            community.set_contact(db, g.user["id"], request.form.get("contact", ""))
        return back_to("settings", "#contact")

    @app.get("/studio/aid-card")
    def aid_card():
        """서버나 화면이 멈춰도 볼 수 있게 자리에 붙일 119 안내문."""
        need("author", "reviewer", *ADMIN)
        with database.tx() as db:
            return render_template("aid_card.html", contact=community.contact(db))

    @app.post("/studio/people/<int:uid>/<any(retire,reset):action>")
    def change_person(uid, action):
        need(*ADMIN)
        with database.tx() as db:
            created = accounts.retire(db, g.user["id"], uid) if action == "retire" else accounts.reset_password(db, g.user["id"], uid)
        shut_uploads(uid)
        if action == "retire":
            return back_to("people")
        return admin_page("people", created=created)

    @app.get("/studio/community")
    def moderation():
        need(*ADMIN)
        return back_to("board")

    @app.post("/studio/community/<int:pid>")
    def moderate(pid):
        need(*ADMIN)
        with database.tx() as db:
            community.moderate(db, g.user["id"], pid, request.form.get("action"), request.form.get("note", ""))
        return back_to(request.form.get("tab") if request.form.get("tab") in TABS else "board")

    @app.post("/studio/lounge")
    def lounge_add():
        need(*ADMIN)
        with database.tx() as db:
            lounge.add(db, config.work / "lounge", g.user["id"], request.form.get("title"), request.form.get("about"), request.files.get("file"))
        return back_to("lounge")

    @app.post("/studio/lounge/<int:vid>")
    def lounge_change(vid):
        need(*ADMIN)
        with database.tx() as db:
            gone = lounge.change(db, config.work / "lounge", g.user["id"], vid, request.form.get("action"), request.form, request.files.get("file"))
        lounge.drop_file(config.work / "lounge", gone)
        return back_to("lounge", f"#v{vid}" if request.form.get("action") != "delete" else "")

    @app.post("/studio/chat/hours/<kind>")
    def chat_hours(kind):
        need(*ADMIN)
        f = request.form
        try:
            with database.tx() as db:
                chat.set_hours(db, g.user, kind, f.get("always") == "1", f.getlist("days"), f.get("from"), f.get("to"))
        except Problem as e:
            return admin_page("chat", error=e.message, status=e.status)
        return back_to("chat")

    @app.post("/studio/chat/desks")
    def chat_desks():
        need(*ADMIN)
        f = request.form
        try:
            with database.tx() as db:
                chat.set_desks(db, g.user, {d: int(p) if p.isdecimal() and len(p) < 18 else 0 for d, p in zip(f.getlist("part"), f.getlist("who"))})
        except Problem as e:
            return admin_page("chat", error=e.message, status=e.status)
        return back_to("chat")

    @app.post("/studio/chat/rooms/<int:rid>/close")
    def chat_shut(rid):
        need(*ADMIN)
        with database.tx() as db:
            chat.shut(db, g.user, rid)
        return back_to("chat")

    @app.post("/studio/chat/messages/<int:mid>/<any(delete,dismiss):action>")
    def chat_judge(mid, action):
        need(*ADMIN)
        with database.tx() as db:
            chat.judge(db, g.user, mid, action)
        return back_to("chat")

    @app.post("/studio/messages")
    def send_message():
        need(*ADMIN)
        f = request.form
        try:
            with database.tx() as db:
                n = messages.send(db, g.user, f.get("to"), f.get("body"))
        except Problem as e:
            return admin_page("mail", error=e.message, status=e.status, draft=f)
        uid = f.get("with", 0, int)
        return redirect(url_for("admin_home", tab="mail", **({"with": uid} if uid else {"sent": n})) + ("#last" if uid else ""))

    @app.post("/studio/messages/<int:mid>/withdraw")
    def withdraw_message(mid):
        need(*ADMIN)
        with database.tx() as db:
            uid = messages.withdraw(db, g.user, mid)
        return redirect(url_for("admin_home", tab="mail", **{"with": uid}) + "#last")

    @app.post("/studio/notice")
    def post_notice():
        need(*ADMIN)
        f = request.form
        try:
            with database.tx() as db:
                pid = community.ask(db, g.user, f.get("title"), f.get("body"), category="notice")
                accounts.admin_event(db, g.user["id"], "공지 올리기", f"{pid}번 글", (f.get("title") or "")[:80])
        except Problem as e:
            return admin_page("board", error=e.message, status=e.status)
        return back_to("board")

    @app.post("/studio/community/retention")
    def retention():
        need(*ADMIN)
        with database.tx() as db:
            community.set_retention(db, g.user["id"], request.form.get("days", 0, int))
            _purge(db)
        return back_to("settings")

    return app


def _purge(db):
    community.purge(db)
    chat.purge(db)


def _purge_forever(database, log):
    while True:
        try:
            database.patiently(_purge)
        except Exception as e:
            trace(log, "보관 기간 정리 실패", e)
        time.sleep(3600)


class Parser(waitress.parser.HTTPRequestParser):
    """머리글만 읽고 큰 요청을 거절한다. 큰 파일은 올리기 주소에서, 작성자로 확인한 로그인으로만 받는다."""
    uploaders, idle = {}, 3600

    def parse_header(self, header_plus):
        super().parse_header(header_plus)
        jar = dict(x.strip().partition("=")[::2] for x in self.headers.get("COOKIE", "").split(";"))
        if not (UPLOADS.fullmatch(self.path) and any(self.fresh(jar[c]) for c in COOKIES if c in jar)):
            self.adj = copy.copy(self.adj)
            self.adj.max_request_body_size = SMALL + 1


    def fresh(self, token):
        """쓰지 않아 끝났을 로그인은 치지 않는다."""
        return time.monotonic() - self.uploaders.get(accounts.digest(token), (float("-inf"),))[0] < self.idle


class Ours(logging.Filter):
    """앱이 스스로 적은 줄만 그대로 남긴다. 다른 모듈의 경고에는 읽던 파일의 조각이 섞일 수 있어 이름과 세기만 남긴다."""
    def filter(self, record):
        if record.name.split(".")[0] not in ("app", "waitress"):
            record.msg, record.args, record.exc_info, record.exc_text, record.stack_info = f"{record.name} 모듈의 알림 (내용은 남기지 않음)", (), None, None, None
        return True


def serving(app, config):
    """waitress 설정. 프록시가 넘긴 주소와 HTTPS 표시는 이 PC 안의 프록시에서 온 것만, 바로 앞 하나만 믿는다."""
    waitress.channel.HTTPChannel.parser_class = type("AppParser", (Parser,), {"uploaders": app.uploaders, "idle": config.idle_minutes * 60})
    proxy = dict(trusted_proxy=LOOPBACK, trusted_proxy_count=1, trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"}) if config.https else {}
    return dict(threads=16, ident=None, max_request_body_size=LARGE + 1, clear_untrusted_proxy_headers=True, **proxy)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=tuple(PROFILES), nargs="?", default="main")
    config = Config(parser.parse_args().profile)
    log = logging.handlers.RotatingFileHandler(config.work / "app.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    log.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addFilter(Ours())
    logging.basicConfig(level=logging.INFO, handlers=[log])
    tempfile.tempdir = str(config.work / "tmp")            # 큰 요청을 잠시 담는 파일도 권한을 줄인 폴더에 둔다
    os.makedirs(tempfile.tempdir, exist_ok=True)
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)       # 같은 포트에 두 번 켜지는 것을 막는다
    try:
        sock.bind((LOOPBACK, config.port))
    except OSError:
        raise SystemExit(f"{config.port}번 포트를 이미 쓰고 있습니다. 앱이 켜져 있는지 확인하세요.") from None
    database = Database(config)
    app = create_app(config, database)
    (config.work / "app.pid").write_text(str(os.getpid()), "ascii")
    (config.work / "stop-request").unlink(missing_ok=True)
    app.guard = Guard(config, database, app.logger, first=app.drafting.recover, close=_thread.interrupt_main)
    app.guard.watch()
    threading.Thread(target=_purge_forever, args=(database, app.logger), daemon=True).start()
    sys.setswitchinterval(.0005)                            # 초안을 준비하는 계산이 화면을 여는 일을 오래 막지 않게 차례를 자주 바꾼다
    print(f"첫출근이 켜졌습니다: http://127.0.0.1:{config.port}", flush=True)
    waitress.serve(app, sockets=[sock], **serving(app, config))


if __name__ == "__main__":
    main()
