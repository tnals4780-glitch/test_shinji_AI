"""DB 지킴이. DB가 꺼지면 정해진 횟수만 다시 켜고, 안 되면 멈춘 채 운영자에게 할 일을 알린다.

자료를 지키는 원칙
- DB 폴더의 파일은 고치거나 지우지 않는다. 갑자기 꺼진 뒤의 복구는 PostgreSQL에 맡긴다.
- 켜져 있는데 대답이 없을 때는 끄거나 겹쳐 켜지 않고 기다린다.
- 운영자가 일부러 끈 DB는 다시 켜지 않는다.
"""
import shutil
import subprocess
import threading
import time

import psycopg

from . import manage
from .db import LOST

LIMIT, WINDOW, PAUSES, SILENT = 3, 1800, (0, 10, 30), 120     # 30분에 세 번까지. 두 번째부터는 쉬었다가 켠다


class Guard:
    def __init__(self, config, database, log, first=None, close=None):
        self.config, self.database, self.log, self.first, self.close = config, database, log, first, close
        self.state, self.reason, self.since, self.tries, self.line = "starting", "", time.monotonic(), [], None
        database.up = False                                     # 처음 확인할 때까지는 닫아 둔다

    # ---- 살피기 ------------------------------------------------------------

    def answers(self):
        """연결 하나를 붙들고 묻는다. 끊겼을 때만 새로 연결한다."""
        for _ in range(2):
            try:
                if self.line is None:
                    self.line = psycopg.connect(**self.config.dsn("academy_app", self.config.credentials["app"]) | {"connect_timeout": 3}, autocommit=True)
                self.line.execute("SELECT 1")
                return True
            except LOST:
                if self.line is not None:
                    self.line.close()
                self.line = None
        return False

    def step(self):
        if self.answers():
            if self.state != "ok":
                self.database.reopen()
                if self.first:
                    self.first()
                    self.first = None
                else:
                    self.note("DB가 다시 열렸습니다.")
                self.state, self.reason, self.database.up = "ok", "", True
            return
        now = time.monotonic()
        if self.state == "ok":
            self.state, self.since, self.database.up = "starting", now, False
            self.note("DB와 연결이 끊겼습니다.")
        if manage.marker(self.config).exists():
            return self.give_up("off")
        code = manage.status(self.config)
        if code == 3:
            self.tries = [t for t in self.tries if now - t < WINDOW]
            n = len(self.tries)
            if n >= LIMIT:
                return self.give_up("limit")
            if n and now - self.tries[-1] < PAUSES[n]:
                return
            self.tries.append(now)
            self.state, self.reason, self.since = "starting", "", now
            self.note(f"꺼진 DB를 다시 켭니다. {n + 1}번째, {LIMIT}번까지만 합니다.")
            try:
                manage.start(self.config)
            except (subprocess.SubprocessError, OSError) as e:
                self.note(f"켜지 못했습니다 ({type(e).__name__}). 자세한 내용은 postgres.log에 있습니다.")
            self.since = time.monotonic()
        elif code == 4:
            self.give_up("folder")
        elif now - self.since > SILENT:
            self.give_up("silent")

    def give_up(self, reason):
        if (self.state, self.reason) != ("stopped", reason):
            self.state, self.reason = "stopped", reason
            self.note({"off": "운영자가 끈 DB라 다시 켜지 않습니다.", "limit": f"{WINDOW // 60}분 안에 {LIMIT}번 켰는데도 꺼져 더 켜지 않습니다.",
                       "folder": "DB 폴더를 찾거나 읽지 못했습니다.", "silent": "DB가 켜져 있다고 나오지만 대답하지 않습니다."}[reason])

    # ---- 알리기 ------------------------------------------------------------

    def note(self, text):
        self.log.warning("DB 지킴이: %s", text)
        try:
            with (self.config.work / "guard.log").open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{text}\n")
        except OSError:
            self.log.exception("지킴이 기록을 쓰지 못함")

    def recent(self, days=3):
        """운영자 화면에 보일 최근 기록."""
        file, since = self.config.work / "guard.log", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - days * 86400))
        lines = file.read_text("utf-8", "replace").splitlines()[-200:] if file.is_file() else []
        return [x.split("\t", 1) for x in lines if x >= since and "\t" in x][-8:]

    def steps(self):
        """운영자가 할 일. 직원에게는 보내지 않는다."""
        return advice(self.config, self.reason if self.state == "stopped" else "", len(self.tries))

    # ---- 돌리기 ------------------------------------------------------------

    def run(self):
        ask = self.config.work / "stop-request"
        checked = 0
        while True:
            if ask.exists():
                ask.unlink(missing_ok=True)
                return self.finish()
            if self.database.trouble.is_set() or time.monotonic() - checked >= 3:
                self.database.trouble.clear()
                try:
                    self.step()
                except Exception:
                    self.log.exception("DB 지킴이 오류")
                checked = time.monotonic()
            self.database.trouble.wait(1)

    def finish(self):
        """새 요청은 막고, 저장하던 일이 끝나기를 최대 10초 기다렸다가 앱을 끈다."""
        self.log.info("운영자가 앱을 껐습니다.")
        self.database.up, self.state, self.reason = False, "stopped", "off"
        end = time.monotonic() + 10
        while self.database.active and time.monotonic() < end:
            time.sleep(.1)
        if self.close:
            self.close()

    def watch(self):
        threading.Thread(target=self.run, daemon=True).start()


def advice(config, reason, tries=0):
    folder = config.work
    if not reason:
        return ["저장소(DB)가 꺼져 있어 자동으로 다시 켜고 있습니다." + (f" 지금 {tries}번째이고 {LIMIT}번까지만 합니다." if tries else ""),
                "보통 1분 안에 열립니다. 그동안 PC를 끄거나 DB 폴더를 건드리지 마세요."]
    if reason == "off":
        return ["운영자가 저장소(DB)를 끈 상태입니다.", "다시 쓰려면 이 프로그램이 있는 PC에서 「첫출근 켜기」를 두 번 누르세요."]
    space = shutil.disk_usage(folder).free / 1e9 if folder.exists() else 0
    first = {"limit": f"저장소(DB)를 {LIMIT}번 켰는데도 다시 꺼졌습니다. 자료를 지키려고 더 켜지 않습니다.",
             "folder": f"저장소(DB) 폴더를 찾거나 읽지 못했습니다. {folder / 'data'} 폴더가 옮겨지거나 이름이 바뀌지 않았는지 보세요.",
             "silent": "저장소(DB)가 켜져 있지만 대답하지 않습니다. 갑자기 꺼진 뒤 복구하는 중일 수 있으니 10분쯤 기다려 보세요.",
             "failed": "저장소(DB)를 켜지 못했습니다."}[reason]
    return [first, f"이 디스크의 남은 공간은 {space:.1f}GB입니다. 1GB보다 적으면 다른 파일을 옮겨 자리를 만드세요.",
            "이 프로그램이 있는 PC에서 「첫출근 끄기」를 누르고, 끝나면 「첫출근 켜기」를 누르세요.",
            f"그래도 안 되면 다시 켜지 말고 {folder} 폴더를 통째로 복사해 둔 뒤, 그 안의 postgres.log와 guard.log를 프로그램 담당자에게 보여 주세요.",
            "data 폴더 안의 파일은 지우거나 고치지 마세요. 계정, 글, 콘텐츠가 모두 그 안에 있습니다."]
