"""실행 설정. config.toml 이 없으면 이 PC 전용 기본값을 쓴다."""
import json
import os
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = Path(os.environ.get("ACADEMY_RUNTIME", ROOT / ".runtime")).resolve()
PROFILES = {"main": (8790, 55471), "test": (8791, 55472), "next": (8792, 55473),
            "test2": (8794, 55475), "test3": (8795, 55476), "test4": (8796, 55477)}      # 시험을 나누어 함께 돌릴 때 쓴다
LOOPBACK = "127.0.0.1"          # 앱과 DB 모두 이 주소에서만 듣는다. 다른 PC는 HTTPS 리버스 프록시로만 들어온다.


class Config:
    def __init__(self, profile):
        self.profile = profile
        self.work = RUNTIME / profile
        file = Path(os.environ.get("ACADEMY_CONFIG", ROOT / "config.toml"))
        raw = tomllib.loads(file.read_text("utf-8-sig")) if file.is_file() else {}
        self.port, self.db_port = PROFILES[profile]
        if profile == "main":                           # 다른 프로그램이 이 번호를 쓰는 PC에서만 바꾼다. 검토용과 시험용은 그대로 둔다
            self.port, self.db_port = int(raw.get("port", self.port)), int(raw.get("db_port", self.db_port))
        self.allowed_hosts = {h.lower() for h in raw.get("allowed_hosts", ["localhost", "127.0.0.1"])}
        self.https = bool(raw.get("https", False))
        self.session_hours = int(raw.get("session_hours", 10))
        self.idle_minutes = int(raw.get("idle_minutes", 60))

    @property
    def credentials(self):
        return json.loads((self.work / "credentials.json").read_text("utf-8"))

    def dsn(self, user, password, database="academy"):
        return dict(host=LOOPBACK, port=self.db_port, dbname=database, user=user, password=password, connect_timeout=5)
