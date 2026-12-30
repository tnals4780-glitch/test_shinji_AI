"""「첫출근 켜기」, 「첫출근 끄기」가 부르는 곳. 명령어를 모르는 운영자에게 결과를 글로 알려 준다."""
import argparse
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

import psycopg

from . import manage
from .config import LOOPBACK, PROFILES, ROOT, Config
from .guard import advice


def ask(config, path):
    """앱이 대답하면 글을, 앱이 없으면 None 을 돌려준다."""
    try:
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://{LOOPBACK}:{config.port}{path}", timeout=3).read(20).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return f"{e.code}"
    except OSError:
        return None


def until(fn, limit):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(.3)
    return False


def tell(steps):
    print("\n해 주실 일")
    for n, x in enumerate(steps, 1):
        print(f"  {n}. {x}")


def on(config, browser=True):
    address = f"http://{LOOPBACK}:{config.port}"
    if not (config.work / "data/PG_VERSION").is_file():
        # 빈 DB를 새로 만들면 자료가 사라진 것처럼 보인다. 여기서는 만들지 않는다.
        print("저장소(DB)가 없어 켜지 않았습니다.")
        tell(advice(config, "folder")[:1] + ["처음 설치하는 PC라면 README의 ‘처음 설치’를 먼저 하세요."])
        return 1
    running = ask(config, "/healthz")
    if running not in (None, "ok"):
        print(f"{config.port}번 포트를 다른 프로그램이 쓰고 있어 켜지 않았습니다.")
        return 1
    if running and ask(config, "/healthz/db") == "ready":
        print(f"이미 켜져 있습니다. {address}")
    else:
        print("저장소(DB)를 켜고 있습니다. 갑자기 꺼진 뒤라면 1분쯤 걸릴 수 있습니다.")
        try:
            manage.ready(config)
        except (subprocess.SubprocessError, OSError, psycopg.Error, SystemExit) as e:
            print(e if isinstance(e, SystemExit) else "저장소(DB)를 켜지 못했습니다.")
            tell(advice(config, "failed"))
            return 1
        if running is None:
            print("프로그램을 켜고 있습니다.")
            (config.work / "stop-request").unlink(missing_ok=True)
            with (config.work / "app-start.log").open("w", encoding="utf-8") as out:
                manage.detached([sys.executable, "-m", "app.server", config.profile], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
        if not until(lambda: ask(config, "/healthz/db") == "ready", 60):
            print("1분이 지나도 열리지 않았습니다.")
            tell(advice(config, "failed" if ask(config, "/healthz") is None else "silent")[1:])
            return 1
        print(f"켜졌습니다. {address}")
    print("이 창은 닫아도 됩니다.")
    if browser:
        webbrowser.open(address)
    return 0


def owner(config):
    """우리가 켠 앱의 PID. 포트를 쓰는 프로그램, 적어 둔 번호, 실행 명령이 모두 맞을 때만."""
    try:
        pid = int((config.work / "app.pid").read_text("ascii"))
    except (OSError, ValueError):
        return None
    look = (f"$c=Get-NetTCPConnection -LocalAddress {LOOPBACK} -LocalPort {config.port} -State Listen -ErrorAction SilentlyContinue;"
            f"if($c.OwningProcess -eq {pid}){{(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine}}")
    line = subprocess.run(["powershell", "-NoProfile", "-Command", look], capture_output=True, text=True, errors="replace").stdout
    return pid if f"app.server {config.profile}" in line else None


def off(config, sure=False):
    if not sure:
        print("끄면 지금 쓰고 있는 직원의 화면이 멈추고, 로컬 AI가 쓰던 초안은 다시 만들어야 합니다.\n이미 저장한 내용은 그대로 남습니다.")
        if input("끄려면 y를 누르고 Enter를 누르세요: ").strip().lower() not in ("y", "ㅛ"):
            print("끄지 않았습니다.")
            return 0
    if ask(config, "/healthz") is not None:
        print("저장하던 일을 마치고 프로그램을 끄고 있습니다.")
        (config.work / "stop-request").write_text("", "ascii")
        if not until(lambda: ask(config, "/healthz") is None, 25):
            pid = owner(config)
            if not pid:
                print(f"프로그램이 꺼지지 않습니다. {config.port}번 포트를 쓰는 것이 이 프로그램인지 확인하지 못해 그대로 두었습니다. 저장소(DB)도 끄지 않았습니다.")
                return 1
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
    was_on = manage.status(config) == 0
    try:
        manage.stop(config)
    except (subprocess.SubprocessError, OSError):
        print("저장소(DB)를 끄지 못했습니다. 1분 뒤 「첫출근 끄기」를 다시 눌러 주세요.")
        return 1
    print("모두 껐습니다. 이제 PC를 꺼도 됩니다." if was_on else "저장소(DB)는 이미 꺼져 있었습니다. 이제 PC를 꺼도 됩니다.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("on", "off"))
    parser.add_argument("profile", choices=tuple(PROFILES), nargs="?", default="main")
    parser.add_argument("--quiet", action="store_true", help="묻지 않고 브라우저도 열지 않는다(시험용)")
    a = parser.parse_args()
    c = Config(a.profile)
    code = on(c, not a.quiet) if a.action == "on" else off(c, a.quiet)
    if not a.quiet:
        print("\n창을 닫으려면 아무 키나 누르세요.")
    sys.exit(code)
