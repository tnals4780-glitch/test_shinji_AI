"""공개된 대본으로 자막 영상을 만든다. 게임 그림 + 순서 도식 + 자막이며 소리는 없다. 이 PC 안에서만 그린다."""
import logging
import secrets
import subprocess
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .config import ROOT, RUNTIME
from .content import event, film, get_sections, lock_course, sha
from .db import Problem, one, trace
from .facts import same_key
from .photos import KEY, wipe
from .steps import LEFT
from .whens import split

FFMPEG = RUNTIME / "tools/ffmpeg-n8.1.3-27/ffmpeg.exe"
ART = ROOT / "app/static/art"
FONT = "C:/Windows/Fonts/malgunbd.ttf"
W, H, FPS = 1280, 720, 8
INK, PAPER, TAG, FLOOR = "#15131f", "#fffaf0", "#f8c51c", "#2e6b57"
_one_at_a_time = threading.Lock()


def _wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
        line = word
        while draw.textlength(line, font=font) > width:      # 띄어쓰기 없는 긴 말
            cut = next(i for i in range(len(line), 0, -1) if draw.textlength(line[:i], font=font) <= width)
            lines.append(line[:cut])
            line = line[cut:]
    return lines + [line] if line else lines


def _fit(draw, text, sizes, width, rows):
    for size in sizes:
        font = ImageFont.truetype(FONT, size)
        lines = _wrap(draw, text, font, width)
        if len(lines) <= rows:
            break
    return font, lines


PEOPLE = ("lee", "stock", "vet", "park", "minsu")


def _picture(folder, scene, n=0):
    """장면 그림. 사진이 있으면 인물이 돌아가며 사진을 보여 준다. 글은 오른쪽 순서와 아래 자막에 있으므로 그림에 다시 쓰지 않는다."""
    if scene["image"] != "plain" and not scene.get("photo"):
        return Image.open(ART / f"{scene['image']}.webp").convert("RGB")
    im = Image.open(ART / "plain.webp").convert("RGB").resize((1200, 800))
    d = ImageDraw.Draw(im)
    if scene.get("photo"):
        if not KEY.fullmatch(scene["photo"]["key"]):        # 번호가 아니면 다른 폴더나 다른 PC의 파일을 가리킬 수 있다
            raise ValueError("사진 번호가 아님")
        photo = Image.open(folder.parent / "photos" / f"{scene['photo']['key']}.webp").convert("RGB").resize((840, 560), Image.LANCZOS)
        d.rectangle((44, 104, 912, 692), fill="#fff", outline=INK, width=5)
        im.paste(photo, (58, 118))
    for name, x in ((PEOPLE[n % len(PEOPLE)], 1060),) if scene.get("photo") else ((PEOPLE[n % len(PEOPLE)], 400), ("rookie", 800)):
        who = Image.open(ART / f"sprite_{name}.webp").convert("RGBA")
        who.thumbnail((300, 760) if scene.get("photo") else (420, 740), Image.LANCZOS)
        im.paste(who, (x - who.width // 2, 780 - who.height), who)
    return im


def when_line(when):
    """자막 위에 늘 보이는 말. 대본에 적혀 있는지와 상관없이 근거로 쓴 절의 제목에서 가져온다."""
    return f"언제의 일인가요? {', '.join(when)}" if when else ""


def _near_first(when):
    """(가까운 때, 바깥 제목). 화면에서는 바깥 제목을 아랫줄에 작게 적는다."""
    both = [split(w) for w in when]
    return when_line([a for a, _ in both]), ", ".join(dict.fromkeys(b for _, b in both if b))


def _said(video, cut):
    """이 자리에서 읽을 글. 장면이면 해설, 아니면 장면에 없는 매뉴얼의 단계"""
    return video["scenes"][cut["scene"]]["narration"] if cut["scene"] is not None else "\n".join([f"{LEFT}입니다", *cut["missed"]])


def _seconds(video, cut):
    return round(max(5.0, 2 + (len(_said(video, cut)) + len(when_line(cut["when"]))) / 9), 1)


def _missed(cut):
    """장면에 없는 단계를 글로만 보이는 그림. 장면으로 보이지 않게 사람과 배경을 넣지 않는다."""
    im = Image.new("RGB", (1280, 864), PAPER)
    d = ImageDraw.Draw(im)
    d.rectangle((60, 60, 1220, 804), outline=INK, width=6)
    d.text((110, 100), f"{LEFT}입니다", font=ImageFont.truetype(FONT, 50), fill=INK)
    d.line((110, 180, 1170, 180), fill=INK, width=4)
    for size in range(46, 17, -4):                      # 글이 길면 작게 적는다. 자르지 않는다
        font = ImageFont.truetype(FONT, size)
        rows = [(i, line) for text in cut["missed"] for i, line in enumerate(_wrap(d, text, font, 1000))]
        if len(rows) * (size + 16) <= 590:
            break
    y = 204
    for i, line in rows:
        if not i:
            d.rectangle((112, y + size // 2 - 6, 126, y + size // 2 + 8), fill=INK)
        d.text((150, y), line, font=font, fill=INK)
        y += size + 16
    return im


def _still(video, plan, n):
    """움직이지 않는 부분: 오른쪽 순서 도식과 아래 자막. 언제의 일인지는 자막 위에 노란 글로 적는다."""
    when, said = plan[n]["when"], video["scenes"][plan[n]["scene"]]["narration"] if plan[n]["scene"] is not None else "이 단계는 매뉴얼에서 확인하세요."
    turn, scenes = 0, []
    for cut in plan:                                    # 도식에도 빠진 단계의 자리를 남긴다
        s = video["scenes"][cut["scene"]] if cut["scene"] is not None else None
        turn += s is not None
        scenes.append(("", f"다루지 않은 단계 {len(cut['missed'])}개") if s is None else (turn, s["caption"], same_key(s["caption"]) == same_key(s["narration"])))
    at = max(0, min(n - 5, len(scenes) - 11))           # 줄이 많으면 지금 자리의 앞뒤만 보인다
    scenes, n = scenes[at:at + 11], n - at
    im = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(im)
    d.rectangle((800, 0, W, 540), fill=PAPER)
    font, lines = _fit(d, video["title"], (30, 26, 22), 430, 2)
    d.multiline_text((826, 22), "\n".join(lines), font=font, fill=INK, spacing=6)
    step = min(86, 430 // len(scenes))
    for i, s in enumerate(scenes):
        y = 112 + i * step
        if i < len(scenes) - 1:
            d.line((846, y + 16, 846, y + step), fill=INK, width=4)
        fill = TAG if i == n else FLOOR if i < n else PAPER
        (d.ellipse if s[0] else d.rectangle)((828, y - 2, 864, y + 34), fill=fill, outline=INK, width=4)
        name = f"{s[0]}번째" if i == n and s[0] and s[2] else s[1]      # 아래 자막과 같은 글은 한 번만 쓴다
        font, lines = _fit(d, name, (22, 19, 16), 380, 2 if step > 56 else 1)
        d.multiline_text((878, y), "\n".join(lines[:2]), font=font, fill=INK if i <= n else "#4b4a5e", spacing=3)
    for size in (30, 27, 24, 21, 19, 17, 15, 13):         # 글이 길면 작게 적는다. 자르지 않는다
        rows = []
        for text, big, color in ((_near_first(when)[0], max(13, size - 4), TAG), (_near_first(when)[1], max(13, size - 9), TAG), (said, size, "#fff")):
            font = ImageFont.truetype(FONT, big)
            rows += [(line, font, color) for line in _wrap(d, text, font, W - 100)]
        tall = sum(font.size + 8 for _, font, _ in rows)
        if tall <= 172 and (size < 24 or len(rows) <= 5):
            break
    y = 540 + max(2, (180 - tall) // 2)
    for line, font, color in rows:
        d.text(((W - d.textlength(line, font=font)) / 2, y), line, font=font, fill=color)
        y += font.size + 8
    return im


def render(content, out, plan):
    """webm 과 vtt 를 만들고 길이(초)를 돌려준다. plan: 매뉴얼의 차례로 놓은 장면과 빠진 단계(content.film)"""
    video = content
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(".part.webm")
    log = out.with_suffix(".log")
    with log.open("wb") as err:
        p = subprocess.Popen([str(FFMPEG), "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-r", str(FPS), "-i", "pipe:0",
                              # 정하지 않으면 전체 범위(pc) 색으로 만들고, 크롬의 그래픽카드 해독은 그 영상을 재생하지 못한다
                              "-color_range", "tv", "-pix_fmt", "yuv420p", "-an", "-c:v", "libvpx-vp9", "-b:v", "1500k", "-deadline", "realtime", "-cpu-used", "8", "-row-mt", "1", str(part)],
                             stdin=subprocess.PIPE, stderr=err)
        try:
            for n, cut in enumerate(plan):
                still, art = _still(video, plan, n), _missed(cut) if cut["scene"] is None else _picture(out.parent, video["scenes"][cut["scene"]], cut["scene"])
                frames = round(_seconds(video, cut) * FPS)
                for f in range(frames):
                    zoom = 1 + .06 * f / frames if cut["scene"] is not None else 1
                    h = min(art.height, art.width * 540 / 800) / zoom
                    w = h * 800 / 540
                    box = ((art.width - w) / 2, (art.height - h) / 2, (art.width + w) / 2, (art.height + h) / 2)
                    still.paste(art.resize((800, 540), Image.BILINEAR, box), (0, 0))
                    still.save(p.stdin, "JPEG", quality=88)
            p.stdin.close()
        finally:
            if p.stdin and not p.stdin.closed:
                p.kill()
            code = p.wait(60)
    if code or not part.stat().st_size:
        raise RuntimeError("ffmpeg " + log.read_text("utf-8", "replace")[-300:])
    stamp = lambda t: f"{int(t // 3600):02}:{int(t // 60) % 60:02}:{t % 60:06.3f}"
    cues, t = ["WEBVTT", ""], 0.0
    for cut in plan:
        end = t + _seconds(video, cut)
        cues += [f"{stamp(t)} --> {stamp(end)}", "\n".join(filter(None, [when_line(cut["when"]), _said(video, cut)])).replace("-->", "→").replace("<", "‹").replace("&", "＆"), ""]
        t = end
    out.with_suffix(".vtt").write_text("\n".join(cues), "utf-8")
    part.replace(out)
    return t


def request(database, folder: Path, user_id, course_id):
    with database.tx() as db:
        row = lock_course(db, course_id)
        if row["kind"] != "video" or row["state"] != "published":
            raise Problem(409, "검수자가 승인해 공개한 대본만 영상으로 만들 수 있습니다.")
        old = db.execute("SELECT state FROM videos WHERE course_id = %s", (course_id,)).fetchone()
        if old and old["state"] in ("rendering", "published"):
            raise Problem(409, "이미 만들고 있거나 공개된 영상이 있습니다.")
        db.execute("""INSERT INTO videos(course_id, state, content_sha256, requested_by) VALUES (%s,'rendering',%s,%s)
            ON CONFLICT (course_id) DO UPDATE SET state = 'rendering', problem = '', content_sha256 = excluded.content_sha256,
              requested_by = excluded.requested_by, approved_by = NULL""", (course_id, sha(row["content"]), user_id))
        # 같은 대본으로 다시 만들면 파일 이름이 같다. 만들 때마다 새 번호를 붙이고 지난 영상의 시청 기록을 지운다
        db.execute("UPDATE courses SET fields = (fields - 'watched') || jsonb_build_object('film', %s::text) WHERE id = %s", (secrets.token_hex(8), course_id))
        event(db, course_id, user_id, "영상 제작 시작", "", row["content"])
        plan = film(row["content"], row["facts"], get_sections(db, row["version_id"]))
    threading.Thread(target=_work, args=(database, folder, course_id, row["content"], plan), daemon=True).start()


def _work(database, folder, course_id, content, plan):
    with _one_at_a_time:
        name = f"course-{course_id}-{sha(content)[:12]}.webm"
        try:
            seconds, state, problem = render(content, folder / name, plan), "review", ""
        except Exception as e:                               # 실패를 화면에 그대로 알린다
            seconds, state, problem = 0, "failed", "영상을 만들지 못했습니다. 다시 만들어도 같으면 관리자에게 앱 기록을 확인해 달라고 하세요."
            trace(logging.getLogger("app.video"), f"영상 제작 실패: 콘텐츠 {course_id}", e)
        database.patiently(lambda db: db.execute("UPDATE videos SET state = %s, file = %s, seconds = %s, problem = %s WHERE course_id = %s AND state = 'rendering'",
                                                 (state, name if state == "review" else "", seconds, problem, course_id)))


def erase(db, folder, user_id, course_id):
    """닫은 콘텐츠의 영상 파일을 완전히 지운다. 닫은 영상은 다시 공개할 수 없어 남겨 둘 까닭이 없다."""
    row = lock_course(db, course_id)
    vid = one(db, "SELECT * FROM videos WHERE course_id = %s", (course_id,), "지울 영상이 없습니다.")
    if row["state"] != "retired" or vid["state"] == "rendering":
        raise Problem(409, "공개를 중단했거나 버린 콘텐츠의 영상만 지울 수 있습니다. 만드는 중이면 끝난 뒤에 지워 주세요.")
    db.execute("DELETE FROM videos WHERE course_id = %s", (course_id,))
    event(db, course_id, user_id, "영상 파일 지움", vid["file"], row["content"])
    wipe(folder.glob(f"course-{course_id}-*"))


clock = time.monotonic


class Showing:
    """검수자가 영상을 처음부터 끝까지 틀었는지. 화면이 1초마다 재생한 자리를 알리고, 서버는 흐른 시간보다 앞선 자리를 받지 않는다.
    파일을 보낸 것은 재생이 아니다. 브라우저는 화면을 열기만 해도 영상을 미리 읽는다."""
    GAP, SLACK, END = 10, 1.5, 1.0                      # 한 번에 셈하는 가장 긴 사이, 알림이 늦는 몫, 끝으로 치는 남은 시간(초)

    def __init__(self):
        self.lock, self.rows = threading.Lock(), {}

    def at(self, user_id, course_id, film):
        """지금까지 이어서 본 자리."""
        with self.lock:
            row = self.rows.get((user_id, course_id))
            return row["at"] if row and row["film"] == film else 0

    def tell(self, user_id, course_id, film, at, seconds):
        """(이어서 본 자리, 끝까지 보았는가, 받지 않은 까닭)"""
        now = clock()
        with self.lock:
            self.rows = {k: v for k, v in self.rows.items() if now - v["last"] < 6 * 3600}
            row = self.rows.get((user_id, course_id))
            if not row or row["film"] != film:
                if at > self.SLACK:
                    return 0, False, "처음부터 끝까지 보아야 합니다. 처음으로 돌아갑니다."
                row = self.rows[user_id, course_id] = {"film": film, "at": at, "room": at, "last": now}
            row["room"], row["last"] = min(row["room"] + min(now - row["last"], self.GAP) * 1.05, row["at"] + self.GAP), now
            if at > row["room"] + self.SLACK:
                return row["at"], False, "건너뛰거나 빨리 돌린 곳이 있습니다. 본 곳까지 돌아갑니다."
            row["at"] = max(row["at"], at)
            return row["at"], row["at"] >= seconds - self.END, ""


def film_of(row, vid):
    """이 영상 한 편을 가리키는 번호. 다시 만들면 바뀐다."""
    return f"{row['fields'].get('film', '')}:{vid['file']}"


def watched(db, user_id, course_id, film):
    """이 사람이 이 영상을 끝까지 틀었다는 기록. 앱을 다시 켜도 남는다."""
    db.execute("""UPDATE courses SET fields = jsonb_set(fields, '{watched}', coalesce(fields->'watched', '{}') || jsonb_build_object(%s::text, jsonb_build_object('film', %s::text, 'at', now())))
        WHERE id = %s""", (str(user_id), film, course_id))


def seen(row, vid, user_id):
    mark = (row["fields"].get("watched") or {}).get(str(user_id))
    return isinstance(mark, dict) and mark.get("film") == film_of(row, vid)      # 옛 판의 기록은 파일을 보낸 것뿐이라 치지 않는다


def approve(db, user_id, course_id):
    row = lock_course(db, course_id)
    vid = one(db, "SELECT * FROM videos WHERE course_id = %s", (course_id,))
    if vid["state"] != "review" or row["state"] != "published" or vid["content_sha256"] != sha(row["content"]):
        raise Problem(409, "지금 공개된 대본으로 만든 영상이 아닙니다. 다시 만들어 주세요.")
    if vid["requested_by"] == user_id:
        raise Problem(403, "자기가 만든 영상은 승인할 수 없습니다.")
    if not seen(row, vid, user_id):
        raise Problem(400, "이 영상을 끝까지 재생한 기록이 없습니다. 콘텐츠 화면에서 처음부터 끝까지 본 뒤 공개해 주세요.")
    db.execute("UPDATE videos SET state = 'published', approved_by = %s WHERE course_id = %s", (user_id, course_id))
    event(db, course_id, user_id, "영상 공개", vid["file"], row["content"])
