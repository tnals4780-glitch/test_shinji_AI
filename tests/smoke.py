"""개발 서버의 DB 응답과 가상 직원·작성자 화면을 확인한다."""

from http.cookiejar import CookieJar
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, build_opener

from app.config import LOOPBACK, Config
from app.manage import VIRTUAL


def check(condition, label):
    if not condition:
        raise SystemExit(f"실패: {label}")
    print(f"확인: {label}")


def main():
    config = Config("main")
    base = f"http://{LOOPBACK}:{config.port}"
    credentials = config.work / "virtual-accounts.txt"
    if not credentials.is_file():
        raise SystemExit("먼저 dev.ps1 virtual-accounts로 가상 계정을 만드세요.")
    accounts = [line.split("\t") for line in credentials.read_text("utf-8").splitlines()]
    opener = build_opener(ProxyHandler({}))
    with opener.open(base + "/healthz/db", timeout=10) as response:
        check(response.read() == b"ready", "PostgreSQL 준비")
    with opener.open(base + "/login", timeout=10) as response:
        check(b'<form' in response.read(), "로그인 화면")
    for label, role, page, script in (
        ("직원", "employee", "/", "game.js"),
        ("작성자", "author", "/studio", "studio.js"),
    ):
        login = next(row[0] for row in VIRTUAL if row[3] == role)
        password = next((row[4] for row in accounts if len(row) == 5 and row[3] == login), None)
        if password is None:
            raise SystemExit(f"가상 {label} 계정 파일을 확인하세요.")
        client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
        body = urlencode({"login": login, "password": password}).encode("ascii")
        with client.open(base + "/login", body, timeout=15) as response:
            check(urlsplit(response.url).path == page and script.encode() in response.read(), f"{label} 로그인과 첫 화면 {page}")
        with client.open(base + "/logout", b"", timeout=10):
            pass
    with opener.open(base + "/static/art/lounge.webp", timeout=10) as response:
        check(response.headers.get_content_type() == "image/webp" and response.read(4) == b"RIFF", "화면 그림 파일")


if __name__ == "__main__":
    main()
