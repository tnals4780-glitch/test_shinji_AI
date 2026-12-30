"""설치 예시 영상을 다시 만든다. 예시 대본(app/sample_extra.json)이나 그림을 바꾼 뒤에 한 번 실행한다.

  python -m tools.make_sample_video
"""
import json
import time

from app import content, manage, video
from app import facts as F
from app.content import sha

if __name__ == "__main__":
    began, (manual, items) = time.time(), manage.sample()
    out = manage.SAMPLE_CLIP.with_suffix(".webm")
    facts = F.tidy(F.split(manual["sections"]), manual["sections"], {})
    seconds = video.render(items["video"], out, content.film(items["video"], facts, manual["sections"]))
    out.with_suffix(".log").unlink()
    out.with_suffix(".json").write_text(json.dumps({"seconds": seconds, "script": sha(items["video"])}), "utf-8")
    print(f"{out.name} {seconds}초 분량, {out.stat().st_size // 1024}KB, 만드는 데 {time.time() - began:.0f}초")
