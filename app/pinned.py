"""실행 폴더에 고정한 판. 앱 소스, 로컬 AI 엔진, 모델 파일의 지문을 적어 두고, 켤 때 그대로인지 다시 본다.

  python -m app.pinned make <실행 폴더>     원본에서 엔진을 복사하고 판을 적는다 (run.ps1 copy 가 부른다)
  python -m app.pinned show                 지금 폴더의 판을 보여 주고 파일이 그대로인지 확인한다 (run.ps1 version)
"""
import hashlib
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = "pinned.json"


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def source(root):
    """앱 소스의 지문. 파일 이름과 내용이 모두 같아야 같다."""
    h = hashlib.sha256()
    for f in sorted((f for n in ("app", "episode_format") for f in (root / n).rglob("*") if f.is_file() and "__pycache__" not in f.parts), key=lambda f: f.relative_to(root).as_posix()):
        h.update(f.relative_to(root).as_posix().encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def runtime(folder):
    h = hashlib.sha256()
    for f in sorted(x for x in folder.rglob("*") if x.is_file()):
        h.update(f.relative_to(folder).as_posix().encode() + b"\0" + bytes.fromhex(digest(f)))
    return h.hexdigest()


def models(engine):
    """역할이 실제로 쓰는 모델 파일 이름"""
    roles = json.loads((engine / "roles.json").read_text("utf-8"))
    return sorted({roles["models"][r["model"]]["file"] for r in roles["roles"].values() if "model" in r})


def make(target):
    """엔진은 복사하고 모델은 같은 파일을 가리키게 한다(하드 링크). 원본 폴더에서 모델을 바꿔 넣거나 지워도 실행본은 그대로다."""
    from local_ai import VERSION, runtime_config as rc
    target = Path(target).resolve()
    here = target / "local_ai"
    shutil.copytree(rc.ROOT, here, ignore=lambda folder, names: [n for n in names if n in ("__pycache__", "tests", "versions", "downloads", "cache", "tmp", "logs")])
    for sub in ("downloads/model", "cache", "tmp", "logs"):
        (here / sub).mkdir(parents=True)
    official, record = {Path(p).name: s for p, _, s in rc.FILES}, {}
    for name in models(rc.ROOT):
        print(f"모델 확인 중: {name}", flush=True)
        if digest(rc.MODELS / name) != official.get(name):
            raise SystemExit(f"{name} 의 SHA-256이 공식 값과 다릅니다. 모델 파일이 깨졌을 수 있으니 받은 원본에서 다시 복사하세요.")
        os.link(rc.MODELS / name, here / "downloads/model" / name)
        record[name] = official[name]
    rc.TMP.mkdir(exist_ok=True)
    (rc.TMP / "engine.lock").touch()                    # 원본과 실행본이 그래픽 카드를 함께 쓰지 않게 같은 잠금 파일을 쓴다
    os.link(rc.TMP / "engine.lock", here / "tmp/engine.lock")
    data = {"app": source(target), "engine": VERSION, "runtime": rc.BUILD, "runtime_sha256": runtime(here / "runtime"), "models": record, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    (target / RECORD).write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    return data


class Pinned:
    """켤 때 한 번 견준다. 모델이 5GB라 뒤에서 확인하고, 로컬 AI는 확인이 끝난 뒤에 쓴다."""
    def __init__(self, root=ROOT, log=None):
        file = root / RECORD
        self.root, self.record = root, json.loads(file.read_text("utf-8")) if file.is_file() else None
        self.wrong, self.log = [], log
        self._thread = threading.Thread(target=self._check, daemon=True) if self.record else None
        if self._thread:
            self._thread.start()

    def _check(self):
        try:
            self.wrong = self.compare()
        except Exception as e:
            self.wrong = [f"확인하지 못함({type(e).__name__})"]
        if self.log:
            self.log.error("고정한 판과 다릅니다: %s", ", ".join(self.wrong)) if self.wrong else self.log.info("고정한 판과 같음을 확인했습니다: %s", self.name())

    def compare(self):
        import local_ai
        engine = self.root / "local_ai"
        out = [] if source(self.root) == self.record["app"] else ["앱 소스"]
        if Path(local_ai.__file__).resolve().parent != engine or local_ai.VERSION != self.record["engine"]:
            out.append("로컬 AI 엔진")
        if runtime(engine / "runtime") != self.record["runtime_sha256"]:
            out.append("로컬 AI 실행 파일")
        if models(engine) != sorted(self.record["models"]):
            out.append("쓰는 모델")
        return out + [f"모델 {n}" for n, s in self.record["models"].items() if not (f := engine / "downloads/model" / n).is_file() or digest(f) != s]

    def ready(self):
        """로컬 AI를 쓰기 전에 부른다. 고정한 것과 다르면 쓰지 않는다."""
        if self._thread:
            self._thread.join()
        if bad := [x for x in self.wrong if x != "앱 소스"]:
            from .db import Problem
            raise Problem(503, f"로컬 AI가 고정한 판과 달라 쓰지 않습니다({', '.join(bad)}). 담당자에게 알려 주세요.")

    def name(self):
        if not self.record:
            return "원본 폴더로 실행 중"
        state = "확인 중" if self._thread and self._thread.is_alive() else f"다름: {', '.join(self.wrong)}" if self.wrong else "확인됨"
        return f"앱 {self.record['app'][:12]}, 로컬 AI {self.record['engine']}, 모델 {', '.join(f'{n} ({s[:12]})' for n, s in self.record['models'].items())}, {self.record['at']}에 고정, {state}"


def main():
    if sys.argv[1:2] == ["make"]:
        print(json.dumps(make(sys.argv[2]), ensure_ascii=False, indent=1))
    else:
        p = Pinned()
        if p._thread:
            p._thread.join()
        print(p.name())
        sys.exit(bool(p.wrong))


if __name__ == "__main__":
    main()
