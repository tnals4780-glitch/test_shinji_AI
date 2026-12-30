"use strict";
import {recover} from "./login.js";
import {cells} from "./cells.js";
/* 「첫출근」 1화의 놀이 틀(단서 찾기, 재촉 막기, 결정, 되감기)을 옮겨 왔다. 이야기는 모두 서버의 에피소드 자료에서 온다. */
const app = document.getElementById("app"), PREVIEW = document.body.dataset.preview, HELP = document.body.dataset.help;
const calm = matchMedia("(prefers-reduced-motion:reduce)").matches;
const ART = k => `/art/${k}`;       // 그림은 번호로만 부른다. 어떤 파일인지는 서버의 artwork() 한 곳에서 정한다
const NAMES = {narration: ""};    // 인물 이름은 서버의 그림 목록에서 받는다
let ME, leave = null;      // leave: 지금 화면을 떠날 때 부를 정리 함수

/* ---- 도구 ---- */
/* 글자는 항상 text 노드로 넣는다. 사용자가 쓴 글이 HTML로 해석되는 길이 없다. */
function h(tag, props = {}, ...kids) {
  const [name, ...cls] = tag.split("."), e = document.createElement(name || "div");
  if (cls.length) e.className = cls.join(" ");
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === "style") Object.assign(e.style, v);
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && typeof v !== "string") e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.flat(9).filter(x => x != null && x !== false));
  return e;
}
const btn = (text, onclick, cls = "") => h("button.btn" + (cls && "." + cls), {type: "button", onclick}, text);
const pic = (k, alt = "") => h("img", {src: ART(k), alt});
/* 앞말의 받침에 맞춘 조사. josa("꼬리표", "으로/로") → "꼬리표로". 숫자와 영어 글자는 읽는 소리로 가린다 */
const josa = (word, pair) => {
  const [closed, open] = pair.split("/"), c = (String(word).match(/[가-힣A-Za-z0-9](?=[^가-힣A-Za-z0-9]*$)/) || [""])[0], n = c.charCodeAt(0) - 44032;
  const end = c >= "가" ? n % 28 : /[1780lr]/i.test(c) ? (c === "0" ? 21 : 8) : /[36mn]/i.test(c) ? 16 : 0;
  return word + (end && !(end === 8 && open === "로") ? closed : open);
};
const face = who => who !== "narration" && NAMES[who] ? h("img", {src: ART("face_" + who), alt: ""}) : null;
const pct = ([x, y, w, t]) => ({left: x + "%", top: y + "%", width: w + "%", height: t + "%"});

class ApiError extends Error { constructor(status, message, data) { super(message); this.status = status; this.data = data; } }
/* quiet: 화면이 저절로 묻는 요청. 로그인을 이어 가게 하지 않고, 로그인이 끝나도 창을 띄우지 않는다 */
async function api(method, path, body, quiet = false, limit = 0) {
  for (let again = false; ; again = true) {
    let r;
    try {
      r = await fetch(path, {method, headers: {"X-CSRF": ME?.csrf || "", ...(quiet && {"X-Quiet": "1"}), ...(body && {"Content-Type": "application/json"})}, body: body && JSON.stringify(body), signal: limit ? AbortSignal.timeout(limit) : undefined});
    } catch { throw new ApiError(0, "서버에 연결하지 못했습니다. 방금 한 일은 저장되지 않았을 수 있습니다. 연결을 확인하고 다시 해 주세요."); }
    const data = await r.json().catch(() => ({}));
    if (r.ok) return data;
    if (!quiet && !again && (r.status === 401 || data.code === "stale")) {
      if (!ME) location.assign("/login");
      else {
        const csrf = await recover(ME.id);
        if (csrf) { ME.csrf = csrf; continue; }
        toast("로그인이 끝나 방금 한 일은 저장되지 않았습니다. 쓰던 내용은 이 화면에 남아 있습니다.");
      }
      throw new ApiError(401, data.error);
    }
    throw new ApiError(r.status, data.error || "요청을 처리하지 못했습니다.", data);
  }
}
/* 뒤로 가기: 게임, 창, 글마다 한 겹씩 쌓고, 뒤로 가면 맨 위 한 겹만 닫는다. at 은 방문 기록에서 지금 자리.
   단추로 닫은 겹의 기록은 지울 수 없으므로 남겨 두었다가 다음 겹이 이어 쓴다 */
const layers = []; let at = history.state?.n || 0;
function layer(close) { if (layers.includes(close)) return; layers.push(close); if (at < layers.length) history.pushState({n: ++at}, ""); }
function drop(close) { const i = layers.lastIndexOf(close); if (i >= 0) layers.splice(i, 1); }
addEventListener("popstate", e => {
  const n = e.state?.n || 0, back = n < at; at = n;
  if (!back) {                                    // 앞으로 가기: 주소가 게임이면 그 게임을 다시 연다
    if (location.hash && ME?.character && !PREVIEW && !layers.length) resume(); return;
  }
  if (layers.length) do layers.pop()(); while (layers.length > n);
  else if (n) history.go(-n - 1);                 // 닫을 것이 없으면 남은 기록을 건너뛰고 앞 페이지로 나간다
});
const outside = () => world();                    // 회사 화면 위에 겹친 전체 화면(게임, 퀴즈, 모습 고르기)을 닫는다
const address = path => history.replaceState(history.state, "", path);
/* 게시판에 쓰던 글. 창을 닫거나 뒤로 가도 이 화면을 떠나기 전까지 남는다 */
const drafts = {};
addEventListener("beforeunload", e => { if (Object.values(drafts).some(d => (d.body || "").trim())) e.preventDefault(); });
function toast(text) {
  document.querySelector(".toast")?.remove();
  const t = h(".toast", {role: "status"}, text);
  ([...document.querySelectorAll("dialog[open]")].at(-1) || document.body).append(t);
  setTimeout(() => t.remove(), 5000);
}
const safely = f => async (...a) => { try { return await f(...a); } catch (e) { if (e.status !== 401) toast(e.message); if (!(e instanceof ApiError)) throw e; } };
function show(node, focus = "h1,h2") {
  leave?.(); leave = null;
  if (!node.querySelector(".aid")) (node.querySelector(".top") || node.querySelector("header") || node).prepend(aidButton());      // 직원이 보는 모든 화면에 응급 단추를 둔다. 화면마다 따로 넣지 않아 빠뜨릴 수 없다
  app.replaceChildren(node); scrollTo(0, 0);
  const f = node.querySelector(focus); if (f) { f.tabIndex = -1; f.focus({preventScroll: true}); }
}
function open(title, pane, onclose) {
  const d = h("dialog", {"aria-label": title}, h("header", {}, h("h2", {}, title), title !== AID && aidButton(), h("button.nav", {type: "button", onclick: () => d.close()}, "닫기")), pane);
  const up = () => d.close();
  d.addEventListener("close", () => { drop(up); d.remove(); onclose?.(); });
  document.body.append(d); d.showModal(); layer(up); return d;
}
/* 장면 그림에서 한 자리만 확대해 보여 준다 */
function zoom(scene, spot, w, t, labels) {
  const info = ME.scenes[scene], [x, y, sw, full] = info.spots[spot].hit, ratio = info.ratio, sh = full > 45 ? 34 : full;   // 사람은 얼굴 쪽을 본다
  const scale = Math.min(3.4, Math.max(1.05, Math.min(w / (sw / 100 * 1.25), t / (sh / 100 * 1.25) * ratio) / Math.max(w, t * ratio)));
  const W = Math.max(w, t * ratio) * scale, H = W / ratio, clamp = (v, max) => Math.min(Math.max(v, 0), max);
  const left = -clamp((x + sw / 2) / 100 * W - w / 2, W - w), top = -clamp((y + sh / 2) / 100 * H - t / 2, H - t);
  const layer = signs(scene, labels, `${W / 100}px`);
  Object.assign(layer.style, {position: "absolute", left: left + "px", top: top + "px", width: W + "px", height: H + "px"});
  return h(".zoom", {role: "img", "aria-label": info.spots[spot].name, style: {backgroundImage: `url(${ART(scene)})`, backgroundSize: `${W}px ${H}px`, backgroundPosition: `${left}px ${top}px`}}, layer);
}
/* 그림의 빈 표지판에 글을 얹는다. unit: 그림 너비 1%에 해당하는 CSS 길이 */
const signs = (scene, labels, unit) => h(".labels", {}, Object.entries(labels || {}).map(([k, text]) => {
  const l = ME.scenes[scene].labels[k];
  return l && h("b", {style: {...pct(l.box), fontSize: `calc(${unit}*${Math.min(l.size, l.box[2] / Math.max(text.length * .56, 1)).toFixed(2)})`, color: l.color || ""}}, text);
}));

const PIC = p => `/media/photo/${p.key.slice(6)}`;
/* 단서나 결과의 작은 그림: 담당자가 넣은 사진이 있으면 사진, 없으면 장면을 확대 */
function thumb(scene, x, w, t, labels) {
  if (!x.photo && !x.spot) return h(".zoom.word", {"aria-hidden": "true"}, h("b", {}, x.name));      // 자리를 정하지 않은 단서는 엉뚱한 물건을 보여 주지 않는다
  if (!x.photo) return zoom(scene, x.spot, w, t, labels);
  const a = x.photo.area; return h(".zoom.shot", {role: "img", "aria-label": x.name || "현장 사진", style: {backgroundImage: `url(${PIC(x.photo)})`, backgroundPosition: a ? `${a[0] / Math.max(100 - a[2], 1) * 100}% ${a[1] / Math.max(100 - a[3], 1) * 100}%` : "50%"}});
}
/* 인물이 실제 사진을 보여 주며 말한다. found 를 주면 직원이 사진에서 맞는 곳을 눌러야 말이 이어진다 */
function present(who, photo, text, found, name = "") {
  const say = h(".say", {"aria-live": "polite"}), frame = h(".shot", {}, h("img", {src: PIC(photo), alt: name || "현장 사진"})), a = photo.area;
  const speak = (t, more = "") => say.replaceChildren(NAMES[who] ? h("small", {}, NAMES[who]) : "", t, more);
  if (!found || !a) { speak(text); found?.(); }
  else {
    let miss = 0; const ring = h("i.ring", {style: pct(a), hidden: true}), help = h("button.nav.help", {type: "button", onclick: () => done()}, "어디인지 보기");
    const done = () => { ring.hidden = false; ring.classList.add("on"); help.remove(); frame.onclick = null; frame.classList.add("ok"); speak(text); found(); };
    speak(photo.ask || `사진에서 ‘${name}’에 맞는 곳을 찾아 눌러 보세요.`, help); frame.append(ring);
    frame.onclick = e => {
      const b = frame.getBoundingClientRect(), x = (e.clientX - b.left) / b.width * 100, y = (e.clientY - b.top) / b.height * 100;
      if (x >= a[0] - 2 && x <= a[0] + a[2] + 2 && y >= a[1] - 2 && y <= a[1] + a[3] + 2) return done();
      speak(++miss < 2 ? "거기가 아닙니다. 다른 곳을 눌러 보세요." : "노란 테두리 안을 눌러 보세요.", help); if (miss > 1) ring.hidden = false;
    };
  }
  return h(".present", {}, frame, h("img.who", {src: ART("sprite_" + (NAMES[who] && who !== "narration" ? who : "lee")), alt: ""}), say);
}
/* 절 제목에 적힌 조건. 문장만 읽으면 늘 하는 일로 알게 되므로 문장보다 먼저 보인다 */
/* 때를 말하는 제목이 겹치면 문장에 가까운 것을 크게, 바깥 것을 뒤에 작게 적는다(app/whens.py 의 time) */
const near = w => { const m = /^(.*?) \((바깥 제목: .*)\)$/.exec(w || ""); return m ? [m[1], h("span.outer", {}, ` ${m[2]}`)] : [w]; };
const nears = L => L.flatMap((w, i) => [i > 0 && ", ", ...near(w)]);
const whenIt = L => L?.length > 0 && h("p.whenit", {}, h("b", {}, "언제의 일인가요?"), " ", nears(L));
/* 사람이 고칠 수 있는 글을 문장마다 때와 함께. 때는 서버(app/told.py)가 매뉴얼의 제목에서 붙인다. above: 바로 위에 이미 보인 때는 되풀이하지 않는다 */
const timed = (L, above = []) => L.map(x => [x.skipped && h("small.skip", {}, x.skipped), whenIt((x.when || []).filter(w => !above.includes(w))), h("p", {}, x.text)]);
/* 찾기에서 절의 제목에 없는 매뉴얼 전체의 제목. 다른 이름으로 등록한 매뉴얼의 때가 여기에만 있을 수 있다 */
const bookOf = x => x.book && !`${x.head || ""} ${x.when || ""} ${x.title || ""}`.includes(x.book) && h("p.whenit", {}, h("b", {}, "전체 제목"), " ", x.book);
/* above: 같은 화면에 이미 보인 때. 때와 절 이름이 같은 말이면 한 번만 적는다 */
const proof = (title, s, above = []) => h("blockquote", {}, whenIt(s.when.filter(w => !above.includes(w))), s.lead && h("p.note", {}, s.lead), s.rows ? timed(s.rows) : h("p", {}, s.text), h("cite", {}, `${title} v${s.version}${[...s.when, ...above].some(w => w.includes(s.section.replace(/^[\d.\s-]+/, ""))) ? "" : `, ${s.section}`}${s.page ? `, ${s.page}쪽` : ""}`));

/* ---- 캐릭터 고르기 ---- */
function choose() {
  if (ME.character) layer(outside);
  show(h("main.pick", {}, h("header", {}, h("h1", {}, `${ME.name} 씨, 어떤 모습으로 출근할까요?`)),
    h(".crew", {}, Object.entries(ME.people).map(([k, {name: n, about: d}]) => h("button", {type: "button", "aria-label": `${n}. ${d}`, onclick: safely(async () => {
      await api("POST", "/api/character", {character: k}); ME.character = k; ME.noticed = true; world(true);
    })}, h(".who", {}, h("img", {src: ART("sprite_" + k), alt: ""})), h(".plate", {}, h("b", {}, n), h("small", {}, d))))),
    h("footer", {}, h("p", {}, `게시판에 쓴 글과 답글에는 등록된 이름과 부서(${ME.name}, ${ME.department})가 표시됩니다. 로그인한 직원이 볼 수 있고, ${ME.retention_days}일 동안 보관합니다. 틀린 답이나 접속 기록은 다른 직원에게 보이지 않습니다.`))));
}

/* ---- 회사 공간 ---- */
const world = safely(async function (first) {
  drop(outside); address("/"); sessionStorage.removeItem("quiz");
  const w = await api("GET", "/api/world");
  const next = w.episodes.find(e => e.status !== "done"), rooms = [], things = [];
  let x = 0;
  const narrow = innerWidth <= 820;
  const strip = h(".strip"), H = n => `calc(var(--h)*${n.toFixed(4)})`;
  const room = (cls, width, ...kids) => { const r = h(".room." + cls, {style: {left: H(x), width: H(width)}}, kids); strip.append(r); rooms.push({x, width}); x += width; return x - width; };
  /* 물건: 가까이 걸어가서 연다. at 은 서 있을 자리 */
  const thing = (parent, at, box, label, act, {count = 0, go = false, dock = label} = {}) => {
    const b = h("button.obj" + (go ? ".go" : ""), {type: "button", style: pct(box), onclick: e => { e.stopPropagation(); walk(at, act); }}, h("span", {}, label, count ? h("em", {}, count) : ""));
    parent.append(b); things.push({at, act, b, label: dock, count, go});
  };
  const hall = room("hall", 1.06), guide = next ? (next.opening.speaker !== "rookie" && NAMES[next.opening.speaker] ? next.opening.speaker : "park") : "park";
  strip.append(h("img.sprite", {src: ART("sprite_" + guide), alt: "", style: {left: H(narrow ? .42 : .62)}}));
  const talk = h(".talk", {style: {left: H(.05), top: H(.02), width: `min(${H(.96)}, calc(100vw - var(--h)*.05 - 12px))`}});
  strip.append(talk);
  const only = (e, k) => w.episodes.filter(x => x[k] === e[k]).length < 2, name = e => only(e, "place") ? e.place : only(e, "title") ? e.title : `${e.place} ${w.episodes.filter(x => x.place === e.place).indexOf(e) + 1}`;      // 자리 이름이 겹치면 제목으로, 제목도 겹치면 번호로 가린다
  for (const e of w.episodes) {
    const info = ME.scenes[e.scene], width = Math.min(info.ratio, 1.5), at = room("ep", width, signs(e.scene, e.labels, `var(--h)*${info.ratio / 100}`));
    const el = strip.lastChild, own = ME.shared.includes(e.scene);
    el.prepend(h(".bg", {style: {backgroundImage: `url(${ART(e.scene)})`}})); if (own) el.append(h("p.door", {}, h("small", {}, e.place), e.title));
    const box = info.ratio === 1 ? [36, 9, 40, 84] : own ? [28, 22, 44, 70] : [20, 20, 60, 72], tops = Object.keys(e.labels).map(k => info.labels[k]?.box[1]).filter(y => y != null);
    if (tops.length && Math.min(...tops) < box[1] + 4) { const y = Math.min(...tops) - .6; box[3] += box[1] - y; box[1] = y; }      // 이름표를 표지판 글보다 위에 둔다
    thing(el, at + width * .87, box, e === next ? `${e.title} ${e.status === "new" ? "시작하기" : "이어하기"}` : e.status === "done" ? `${e.title} 다시 하기` : e.title,
      () => episode(e.id), {go: e === next, dock: name(e)});
  }
  for (const c of w.closed) room("shut", .62, h("p", {}, `‘${josa(c.title + "’", "은/는")} 내용이 바뀌어 다시 확인하고 있습니다. 끝나면 다시 열립니다.`));
  const shelf = w.quizzes.length ? "매뉴얼과 퀴즈" : "매뉴얼 찾아보기";
  const L = 1.95, lounge = room("lounge", L, h("img", {src: "/static/art/lounge.svg", alt: ""})), el = strip.lastChild;
  const box = (l, t, r, b) => [l / 19.5, t / 10, (r - l) / 19.5, (b - t) / 10];
  el.append(h(".pins", {style: {...pct(box(890, 275, 1390, 590)), gridAutoRows: "46%"}}, w.notes.slice(0, 5).map(n => h("i", {}, n.title))));
  const film = w.films;
  el.append(h(".tv", {style: {...pct(box(1520, 262, 1886, 480)), backgroundImage: `url(${ART(film[0]?.image || "team")})`}}));
  thing(el, lounge + .38, box(110, 325, 335, 610), "개정 우편함", mailbox, {count: w.unread});
  thing(el, lounge + .8, box(430, 330, 770, 885), shelf, () => library(w.quizzes));
  thing(el, lounge + 1.14, box(842, 222, 1438, 642), "게시판", () => board(), {count: w.new_replies});
  thing(el, lounge + 1.7, box(1508, 250, 1898, 492), "휴게실 화면", () => cinema(film));
  const total = x; strip.style.width = H(total);

  const say = (who, text, ...more) => talk.replaceChildren(h("span", {}, h("small", {}, NAMES[who]), text), ...more.filter(Boolean));
  const go = next && things.find(t => t.go);
  const visit = label => e => { e.stopPropagation(); const t = things.find(t => t.label === label); walk(t.at, t.act); };
  if (next) say(guide, next.status === "between" ? `앞 현장은 잘 마쳤어. 다음은 ${josa(next.place, "이야/야")}.` : next.status === "playing" ? `${ME.name} 씨, 하던 일 마저 해야지?` : next.opening.line,
    btn(next.status === "between" ? "다음 현장으로 가기" : next.status === "playing" ? "이어서 하기" : "현장으로 가기", e => { e.stopPropagation(); walk(go.at, go.act); }, "main"));
  else say(guide, w.episodes.length ? "오늘 일은 다 끝났네. 궁금한 게 있으면 게시판에 남겨 봐." : w.quizzes.length ? "지금은 열린 현장이 없어. 퀴즈부터 풀어 볼래?" : "지금은 열린 현장이 없어. 책장부터 둘러봐.",
    w.quizzes.length > 0 && btn("퀴즈 고르기", visit(shelf), "main"),
    w.episodes.length ? btn("게시판으로 가기", visit("게시판"), w.quizzes.length ? "" : "main") : !w.quizzes.length && btn("책장으로 가기", visit(shelf), "main"));

  /* 움직임 */
  const spr = h("img", {src: ART("sprite_" + ME.character), alt: ""}), avatar = h(".avatar", {}, spr);
  strip.append(avatar);
  const view = h(".view", {onclick: e => walk((e.clientX - view.getBoundingClientRect().left + cam) / unit())}, strip);
  const unit = () => view.clientHeight;
  let pos = first ? .16 : Math.min(world.pos ?? .16, total - .2), target = null, then = null, cam = 0, dir = 1, held = 0, last = 0, raf, step = 0, near = null;
  function walk(to, act) { target = Math.min(Math.max(to, .14), total - .16); then = act || null; if (calm || Math.abs(target - pos) < .02) { pos = target; arrive(); } }
  function arrive() { const f = then; target = then = null; world.pos = pos; f?.(); }
  function frame(now) {
    const dt = Math.min((now - last) / 1000, .05); last = now;
    let v = held;
    if (target !== null) v = Math.sign(target - pos);
    if (v && !document.querySelector("dialog[open]")) {
      const speed = target !== null ? Math.max(1.15, Math.abs(target - pos) * 1.7) : 1.05;
      const d = v * speed * dt; dir = v; step += Math.abs(d) * 17;
      if (target !== null && Math.abs(d) >= Math.abs(target - pos)) { pos = target; arrive(); }
      else pos = Math.min(Math.max(pos + d, .14), total - .16);
    } else step = 0;
    const u = unit(), full = total * u, vw = view.clientWidth;
    const want = Math.min(Math.max(pos * u - vw * .42, 0), Math.max(full - vw, 0));
    cam += (want - cam) * (calm ? 1 : Math.min(dt * 7, 1));
    strip.style.transform = `translateX(${-cam}px)`;
    avatar.style.transform = `translate(${pos * u}px,${-Math.abs(Math.sin(step)) * 9}px)`;
    spr.style.transform = `translateX(-50%) rotate(${Math.sin(step) * 1.6}deg) scaleX(${dir < 0 ? -1 : 1})`;
    const n = target === null ? things.filter(t => Math.abs(t.at - pos) < .24).sort((a, b) => Math.abs(a.at - pos) - Math.abs(b.at - pos))[0] : null;
    if (n !== near) { near?.b.classList.remove("near"); n?.b.classList.add("near"); near = n; }
    raf = requestAnimationFrame(frame);
  }
  const key = e => {
    if (document.querySelector("dialog[open]") || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    const d = {ArrowLeft: -1, ArrowRight: 1}[e.key];
    if (d) { e.preventDefault(); held = e.type === "keydown" ? d : 0; if (held) target = then = null; }
    else if (e.type === "keydown" && e.key === "Enter" && near && !e.target.closest("button,a")) near.act();
  };
  const hold = d => ({onpointerdown: e => { e.preventDefault(); held = d; target = null; }, onpointerup: () => held = 0, onpointerleave: () => held = 0,
    onclick: e => { if (!e.detail) walk(pos + d * .4); }});       // 키보드로 누르면 한 걸음
  const dock = h("nav.dock", {"aria-label": "바로 가기"}, h("button.nav.move", {type: "button", "aria-label": "왼쪽으로 걷기", ...hold(-1)}, "◀"),
    things.map(t => h("button.nav" + (t.go ? ".do" : ""), {type: "button", onclick: () => walk(t.at, t.act)}, t.label, t.count ? h("em", {}, t.count) : "")),
    h("button.nav.move", {type: "button", "aria-label": "오른쪽으로 걷기", ...hold(1)}, "▶"));
  const more = h("button.more", {type: "button", "aria-label": "메뉴 더 보기", onclick: () => dock.scrollBy({left: dock.clientWidth * .7, behavior: calm ? "auto" : "smooth"})}, "더 보기 ▶"), edge = () => { more.hidden = dock.scrollWidth - dock.clientWidth - dock.scrollLeft < 12; };
  dock.addEventListener("scroll", edge, {passive: true});
  show(h("main.world", {}, h("header.hud", {}, h("img.me", {src: ART("face_" + ME.character), alt: ""}), h(".who", {}, h("b", {}, ME.name), h("small", {}, ME.department)),
    h("h1.todo", {}, next ? `할 일: ${next.title}${next.total > 1 && next.cleared ? ` (${next.total}곳 가운데 ${next.cleared}곳 마침)` : ""}` : w.episodes.length ? "할 일을 모두 마쳤습니다" : "지금 열린 현장이 없습니다"),
    h(".end", {}, aidButton(), ME.staff && h("a.nav", {href: "/studio"}, "운영실"), h("button.nav", {type: "button", onclick: choose}, "모습 바꾸기"),
      h("form", {method: "post", action: "/logout"}, h("button.nav", {}, "퇴근")))), view, h(".dockbox", {}, dock, more)));
  edge(); addEventListener("resize", edge);
  document.addEventListener("keydown", key); document.addEventListener("keyup", key);
  const blur = () => held = 0; addEventListener("blur", blur);
  raf = requestAnimationFrame(t => { last = t; cam = Math.min(Math.max(pos * unit() - view.clientWidth * .42, 0), Math.max(total * unit() - view.clientWidth, 0)); frame(t); });
  leave = () => { cancelAnimationFrame(raf); document.removeEventListener("keydown", key); document.removeEventListener("keyup", key); removeEventListener("blur", blur); removeEventListener("resize", edge); };
});

/* 이름표를 그림 안에 두고, 겹치면 가장 가까운 빈자리로 옮긴다. 담당자가 긴 이름을 붙여도 모두 누를 수 있어야 한다 */
function settle(stage, pills) {
  const W = stage.clientWidth, H = stage.clientHeight, put = [];
  for (const p of pills) p.style.margin = 0;
  const all = pills.map(p => ({p, x: p.offsetLeft, y: p.offsetTop, w: p.offsetWidth, h: p.firstChild.offsetHeight + 6})).sort((a, b) => a.y - b.y);   // 이름표의 가운데 자리
  for (const a of all) {
    const fit = (v, r, max) => Math.min(Math.max(v, r + 2), max - r - 2), free = (x, y) => !put.some(b => Math.abs(b.x - x) < (b.w + a.w) / 2 && Math.abs(b.y - y) < (b.h + a.h) / 2);
    let best = null;
    for (let dy = -H; dy <= H; dy += 4) for (let dx = -W / 2; dx <= W / 2; dx += 8) {
      const x = fit(a.x + dx, a.w / 2, W), y = fit(a.y + dy, a.h / 2, H), far = Math.hypot(x - a.x, y - a.y);
      if ((!best || far < best.far) && free(x, y)) best = {x, y, far};
    }
    const {x, y} = best || {x: fit(a.x, a.w / 2, W), y: fit(a.y, a.h / 2, H)};
    a.p.style.margin = `${y - a.y}px 0 0 ${x - a.x}px`; put.push({...a, x, y});
  }
}
/* ---- 에피소드 ---- */
const HARSH = ["result_bad1", "result_bad2"];      // 꾸짖는 느낌이 강한 장면. 크게 위험한 선택이거나 같은 실수를 되풀이했을 때만 쓴다
const STEPS = ["이야기", "단서 찾기", "재촉 막기", "결정", "결과"], PLAYS = {sequence: "순서 맞추기", find: "잘못된 곳 찾기"};
const POSE = who => ["say_" + who, `say_${who}_ok`];      // 재촉할 때, 납득했을 때
const base = PREVIEW ? "/api/preview/" : "/api/episodes/";
const episode = safely(async function (id) {
  let data;
  try { data = await api("GET", base + id); }
  catch (e) { if (e.status === 404) { toast(e.message); return PREVIEW || world(); } throw e; }
  if (!PREVIEW) { layer(outside); address("#ep-" + id); }
  if (data.kind === "quiz") return quiz(id, data);
  const E = data.episode, N = E.rounds.length;
  for (const r of E.rounds) if (r.play) { r.clues = []; r.pushes = []; r.choices = []; }
  const usable = old => !data.progress.done && Array.isArray(old.clues) && old.clues.length === N && Array.isArray(old.duel) && E.rounds[old.r];
  const fresh = () => ({step: "comic", r: 0, clues: E.rounds.map(() => []), duel: E.rounds.map(() => ({i: 0, miss: 0}))});
  let S = fresh(), cleared = data.progress.cleared, outcome = null, picked = null, busy = false, from = "decide";
  const adopt = old => {
    if (!usable(old)) return;
    S = old; S.clues = S.clues.map((c, r) => c.filter(k => E.rounds[r].clues.some(x => x.id === k)));
    if (cleared > S.r) { S.r = Math.min(cleared, N - 1); S.step = "field"; }
    if (!["comic", "field", "duel", "decide"].includes(S.step) || S.step !== "comic" && !S.clues[S.r].length) S.step = "field";      // 단서 없이 결정 앞에 멈춰 있던 옛 기록도 현장부터
  };
  adopt(data.progress.state);
  /* 저장하지 못하면 될 때까지 뒤에서 다시 보낸다. 보낼 때마다 차례(seq)를 붙여 늦게 도착한 옛 저장은 서버가 받지 않는다.
     n 은 이 화면이 마지막으로 안 저장 번호다. 다른 화면에서 더 나아갔으면 서버가 거절하고 그 진행을 돌려준다 */
  let again = 0, told = false, seq = 0, n = data.progress.n, main = null; const tab = Array.from(crypto.getRandomValues(new Uint8Array(8)), v => v.toString(16).padStart(2, "0")).join("");
  const behind = (mine, now) => {
    n = now.n; if (mine !== seq || !main?.isConnected) return;      // 이미 더 새로운 것을 보냈거나 떠난 화면이다
    cleared = Math.max(cleared, now.cleared); if (["result", "rewind", "end"].includes(S.step)) return;
    data.progress = now; if (!usable(now.state)) return; adopt(now.state); VIEWS[S.step](); toast("다른 화면에서 더 나아간 곳이 있어 그 진행으로 맞췄습니다.");
  };
  const save = () => { if (PREVIEW) return; clearTimeout(again); const mine = ++seq;
    api("PUT", `${base}${id}/progress`, {state: S, tab, seq: mine, n}).then(r => { n = Math.max(n, r.n); if (told) toast("다시 연결되어 진행을 저장했습니다."); told = false; }).catch(e => {
      if (e.data?.code === "behind") return behind(mine, e.data.progress);
      if (e.status === 404) return shut(e); if (e.status === 401) return;
      if (e.status && e.status !== 503) return toast(e.message);
      if (!told) toast("저장소가 잠시 멈췄습니다. 이 화면을 닫지 않으면 진행을 자동으로 다시 저장합니다."); told = true; clearTimeout(again); again = setTimeout(save, 4000);
    }); };
  const shut = e => { show(h("main.solo", {}, h("h1", {}, "이 이야기는 잠시 닫혔습니다"), h("p.lead", {}, e.message), btn("현장으로 돌아가기", () => world(), "main"))); };
  /* 틀린 뒤에는 실수한 그 단계로 돌아간다. 현장에서 바로 저지른 행동이면 현장으로 가야 단서와 재촉을 건너뛰지 못한다 */
  const retry = () => btn(from === "field" ? "현장으로 돌아가 다시 살펴보기" : "바로 다시 고르기", () => go(from));
  const go = step => { S.step = step; save(); VIEWS[step](); };
  const back = {field: "comic", duel: "field", decide: "duel"};
  const home = () => PREVIEW ? location.assign(`/studio/courses/${PREVIEW}`) : world();
  const where = () => S.step === "comic" || S.step === "end" ? E.title : `${E.title}, ${E.rounds[S.r].place}`;
  function frame(n, ...body) {
    const prev = back[S.step];
    show(main = h("main.play", {}, PREVIEW && h("p.preview", {}, "공개 전 미리보기입니다. 기록은 남지 않습니다."),
      h("header.top", {}, h("button.nav", {type: "button", onclick: home}, PREVIEW ? "편집 화면으로" : "나가기"), prev && h("button.nav", {type: "button", onclick: () => go(prev)}, "이전"),
        !PREVIEW && h("button.nav", {type: "button", onclick: () => board({ask: true, manual_id: data.manual_id, context: where()})}, "막히면 물어보기"),
        h("ol", {}, (play => play ? ["이야기", play, "결과"] : STEPS)(PLAYS[E.rounds[S.r].play]).map((s, i, all) => h("li", {"aria-current": i === Math.min(n, all.length - 1) && "step"}, s)))),
      !(E.rounds[S.r].whens || []).some(w => w.includes(E.source.manual_title)) && h("p.book", {}, `매뉴얼: ${E.source.manual_title}`), body));      // 등록한 매뉴얼 이름에도 때가 들어 있을 수 있다. 퀴즈는 맨 위 줄에 늘 있다
  }
  /* 틀렸을 때 벌어지는 일. 매뉴얼이나 담당자가 적은 것이 있을 때만 보인다 */
  const harm = o => o.harm && h(".harm", {}, h("b", {}, "이러면 이런 일이 생깁니다"), h("p", {}, o.harm), h("small", {}, o.harm_from === "manual" ? "매뉴얼에 적힌 결과" : "담당자가 적은 결과"));
  const onward = () => { const last = S.r === N - 1; return btn(last ? "마무리" : "다음 현장으로", () => { if (last) { S.step = "end"; VIEWS.end(); } else { S.r++; go("field"); } }, "main"); };
  /* 놓은 것이나 고른 것을 서버에 보내 판정받는다. 모두 맞으면 결과로 간다 */
  const judge = safely(async (ids, wrong) => {
    if (busy) return; busy = true; let a;
    try { a = await api("POST", `${base}${id}/decide`, {round: S.r, choice: ids, seen: data.seen}); }
    catch (e) { if (e.status === 404) return shut(e); throw e; }
    finally { busy = false; }
    if (a.lesson) E.lesson = a.lesson; cleared = Math.max(cleared, a.cleared);
    if (!a.correct) { const key = S.r + ":play"; if (!(S.slips ||= []).includes(key)) S.slips.push(key); save(); return wrong(a); }
    outcome = a; S.step = "result"; VIEWS.solved();
  });
  const site = (R, ...more) => h(".stage" + (ME.scenes[R.scene].ratio === 1 ? ".sq" : ".wide"), {}, pic(R.scene, ME.scenes[R.scene].about), signs(R.scene, R.labels, "1cqw"), more);
  const tray = () => ((S.tray ||= {})[S.r] ||= []);
  const bubble = (who, text, cls = "") => h(".say" + cls, {"aria-live": "polite"}, NAMES[who] && h("small", {}, NAMES[who]), text);
  const radio = (who, text) => h(".radio", {}, face(who === "narration" ? "" : who), h("small", {}, NAMES[who] || "안내"), h("span", {}, text));

  /* 처음 틀렸을 때는 강한 장면 대신 차분히 알려 주는 장면을 보여 준다 */
  const scene = () => { const o = outcome.result;
    return outcome.correct || o.severe || outcome.again || !HARSH.includes(o.image) ? o : {...o, image: "result_slip", effect: "none", sound_word: ""}; };
  const blocked = r => Math.min(S.duel[r]?.i || 0, E.rounds[r].pushes?.length || 0);      // 단서로 막은 재촉의 수. ‘그냥 결정하기’로 넘긴 것은 세지 않는다
  const VIEWS = {
    comic() {
      const P = E.intro.map(c => h(".panel" + (/^(say_|walk$)/.test(c.image) ? ".one" : ""), {}, pic(c.image, ""), h(".cap", {}, c.caption), bubble(c.speaker, c.line)));
      const b = btn("", null, "main"); let i = 0;
      const next = () => {
        if (i === P.length) return go("field");
        P.forEach(p => p.classList.remove("now")); P[i].classList.add("on", "now"); i++;
        b.textContent = i === P.length ? `${josa(E.rounds[0].place, "으로/로")} 가기` : `다음 컷 보기 (${i}/${P.length})`;
      };
      const box = h("section.comic", {onclick: next}, h("h2.sr", {}, E.title), h(".panels", {}, P), h(".bar", {}, b, h("span.note", {}, "그림을 눌러도 넘어갑니다")));
      frame(0, box); next(); b.focus({preventScroll: true});
    },
    /* 순서 맞추기: 카드를 누르면 다음 빈자리에 놓이고, 놓인 카드를 누르면 돌아온다. 끌어서 원하는 자리에 놓을 수도 있다 */
    sequence() {
      const R = E.rounds[S.r], n = R.items.length, T = tray(), item = k => R.items.find(x => x.id === k); let fixed = 0;
      while (T.length < n) T.push(null); T.forEach((k, i) => { if (!item(k)) T[i] = null; });
      const slots = h("ol.slots", {"aria-label": "놓은 순서"}), pool = h(".pool", {"aria-label": "남은 카드"}), told = h("div.told", {"aria-live": "polite"}), send = btn("이 순서로 확인하기", () => judge([...T], wrong), "main");
      const place = (k, to) => { const from = T.indexOf(k); if (to < fixed || from >= 0 && from < fixed) return; const was = T[to]; if (from >= 0) T[from] = was; T[to] = k; save(); paint(k); };
      const back = k => { T[T.indexOf(k)] = null; save(); paint(k); };
      const card = (k, i) => { const x = item(k), lock = i >= 0 && i < fixed;
        const b = h("button.step" + (lock ? ".ok" : ""), {type: "button", "data-k": k, disabled: lock, "aria-label": lock ? `${i + 1}번 맞음. ${x.text}` : i >= 0 ? `${i + 1}번에 놓은 카드. 누르면 뺍니다. ${x.text}` : `${x.text}. 누르면 다음 빈자리에 놓습니다`,
          onclick: () => { if (b.dragged) return void (b.dragged = false); i >= 0 ? back(k) : place(k, T.indexOf(null)); },
          onkeydown: e => { const d = {ArrowUp: -1, ArrowDown: 1}[e.key]; if (d && i >= 0 && i + d >= fixed && i + d < n) { e.preventDefault(); place(k, i + d); } }}, x.photo && h("img", {src: PIC(x.photo), alt: ""}), h("span", {}, x.text), !lock && h("i.grip", {"aria-hidden": "true"}));
        if (!lock) drag(b, k); return b; };
      /* 마우스는 카드 어디를 잡아도, 손가락은 오른쪽 손잡이를 잡아야 끌린다. 그래야 화면을 밀어 내릴 수 있다 */
      const drag = (b, k) => { b.onpointerdown = e => {
        if (e.button || e.pointerType === "touch" && !e.target.closest(".grip")) return; const x0 = e.clientX, y0 = e.clientY; let ghost, over;
        const move = m => { if (!ghost && Math.hypot(m.clientX - x0, m.clientY - y0) < 8) return;
          if (!ghost) { ghost = b.cloneNode(true); ghost.classList.add("ghost"); ghost.style.width = b.offsetWidth + "px"; document.body.append(ghost); b.classList.add("lift"); b.dragged = true; }
          ghost.style.left = m.clientX - b.offsetWidth / 2 + "px"; ghost.style.top = m.clientY - 24 + "px"; over?.classList.remove("over"); over = document.elementFromPoint(m.clientX, m.clientY)?.closest("[data-slot]"); over?.classList.add("over"); };
        const end = m => { removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", end); if (!ghost) return; ghost.remove(); b.classList.remove("lift"); over?.classList.remove("over");
          setTimeout(() => b.dragged = false); if (m.type === "pointerup" && over) place(k, +over.dataset.slot); };
        addEventListener("pointermove", move); addEventListener("pointerup", end); addEventListener("pointercancel", end); }; };
      const paint = focus => {
        slots.replaceChildren(...T.map((k, i) => h("li" + (k ? ".on" : "") + (i < fixed ? ".ok" : ""), {"data-slot": String(i)}, h("b", {}, String(i + 1)), k ? card(k, i) : h("span.gap", {}, i === T.indexOf(null) ? "여기에 놓을 카드를 누르세요" : ""))));
        const rest = R.items.filter(x => !T.includes(x.id)); pool.replaceChildren(...rest.map(x => card(x.id, -1))); pool.hidden = !rest.length;
        send.disabled = rest.length > 0; send.textContent = rest.length ? `카드 ${rest.length}장이 남았습니다` : "이 순서로 확인하기";
        if (focus) (box.querySelector(`[data-k="${focus}"]`) || send).focus({preventScroll: true});
      };
      const wrong = a => { fixed = a.at; for (let i = fixed; i < n; i++) T[i] = null; save(); paint();
        told.replaceChildren(h("p", {}, h("b", {}, fixed ? `${fixed}번까지 맞았습니다. ${fixed + 1}번이 매뉴얼과 다릅니다.` : "1번부터 매뉴얼과 다릅니다.")), ...(a.source ? [h("small", {}, `${fixed + 1}번에 올 일은 매뉴얼에 이렇게 적혀 있습니다.`), proof(E.source.manual_title, a.source, R.whens)] : [h("small", {}, "맞은 자리는 그대로 두었습니다. 나머지를 다시 놓아 보세요.")])); told.scrollIntoView({block: "nearest", behavior: calm ? "auto" : "smooth"}); };
      const box = h(".arrange", {}, slots, pool);
      frame(1, h("section.field.puzzle", {}, site(R), h(".side", {}, h("h2", {}, R.place), radio(R.order.speaker, R.order.line), whenIt(R.whens), h("p.lead", {}, R.question), told, box, h(".row", {}, send)))); paint();
    },
    /* 잘못된 곳 찾기: 그림의 자리를 누르면 그 자리의 상황이 하나씩 나오고, 거기서 어긋나는지 정한다. 글을 한꺼번에 늘어놓지 않아 길이로 짐작할 수 없다 */
    find() {
      const R = E.rounds[S.r], T = tray(), info = ME.scenes[R.scene], known = {}, looked = new Set(T), told = h("div.told", {"aria-live": "polite"}), look = h(".look", {"aria-live": "polite"}), send = btn("", () => judge([...T], wrong), "main"); let now = null;
      const seen = h("p.note", {}), order = R.items.map((x, i) => [x, i]);
      const tap = x => { now = x; looked.add(x.id); paint(); if (innerWidth <= 820) look.scrollIntoView({block: "nearest", behavior: calm ? "auto" : "smooth"}); };
      const flip = x => { const i = T.indexOf(x.id); i < 0 ? T.push(x.id) : T.splice(i, 1); save(); paint(); look.querySelector("button")?.focus({preventScroll: true}); };
      const pin = (x, cls, style) => h("button." + cls, {type: "button", style, onclick: () => tap(x)}, h("span", {}, x.name));
      const pills = order.map(([x]) => x.spot ? pin(x, "pill", {left: info.spots[x.spot].pill[0] + "%", top: info.spots[x.spot].pill[1] + "%"}) : pin(x, "word")), hits = order.map(([x]) => x.spot && h("span.hit", {style: pct(info.spots[x.spot].hit), onclick: () => tap(x)}));
      const paint = () => {
        order.forEach(([x, i]) => { const k = known[x.id], on = T.includes(x.id), b = pills[i]; b.classList.toggle("seen", looked.has(x.id)); b.classList.toggle("odd", on || !!k?.ok); b.classList.toggle("fine", !!k && !k.ok); b.classList.toggle("now", x === now);
          b.firstChild.textContent = (k ? k.ok ? "찾음: " : "맞음: " : on ? "골랐음: " : "") + x.name; b.setAttribute("aria-pressed", String(x === now)); });
        const left = R.items.length - looked.size, more = T.filter(k => !known[k]).length, k = now && known[now.id], on = now && T.includes(now.id);
        look.replaceChildren(...(now ? [now.photo || now.spot ? thumb(R.scene, now, innerWidth <= 820 ? 84 : 118, 150, R.labels) : h(".zoom.word", {"aria-hidden": "true"}, h("b", {}, now.name)), h("div", {}, h("b", {}, now.name), !k && whenIt(now.when), h("p", {}, now.text), k ? h("div.stack", {}, h("p", {}, h("b.verdict", {}, k.ok ? "매뉴얼에 어긋납니다" : "매뉴얼에 맞습니다")), k.ok && harm(k), proof(E.source.manual_title, k.source)) : h(".row", {}, btn(on ? "고른 것 취소" : "여기가 어긋난다", () => flip(now), on ? "small" : "main small")))] : [h("div", {}, h("p", {}, "그림의 이름표를 하나씩 눌러 무엇이 벌어지고 있는지 살펴보세요."))]));
        seen.textContent = left ? `살펴본 곳 ${looked.size}/${R.items.length}` : `모두 살펴보았습니다. 고른 곳 ${T.length}군데`;
        send.disabled = !T.length || !more && !send.dataset.done; send.textContent = send.dataset.done ? "찾은 것으로 마치기" : !T.length ? "어긋나는 곳을 먼저 고르세요" : more ? `고른 ${more}곳 확인하기` : "더 찾아보세요";
      };
      const wrong = a => { for (const m of a.marks) { if (known[m.id]) continue; known[m.id] = m; if (!m.ok) T.splice(T.indexOf(m.id), 1); }
        const miss = a.marks.filter(m => !m.ok), hit = a.marks.length - miss.length; if (!a.left) send.dataset.done = 1; if (miss.length) now = R.items.find(x => x.id === miss[0].id); save(); paint();
        told.replaceChildren(h("p", {}, h("b", {}, a.left ? `지금까지 ${hit}곳을 찾았습니다. 아직 ${a.left}곳이 남았습니다.` : "어긋나는 곳을 모두 찾았습니다."), miss.length ? ` ${miss.length}곳은 매뉴얼에 맞는 상황이라 뺐습니다. 이름표를 누르면 까닭이 나옵니다.` : "")); told.scrollIntoView({block: "nearest", behavior: calm ? "auto" : "smooth"}); };
      const own = pills.filter((b, i) => R.items[i].spot), loose = pills.filter((b, i) => !R.items[i].spot), stage = site(R, hits.filter(Boolean), own, loose.length > 0 && h(".words", {}, h("small", {}, "그림에 없는 것"), h("div", {}, loose)));
      frame(1, h("section.field.puzzle.finding", {}, stage, h(".side", {}, h("h2", {}, R.place), radio(R.order.speaker, R.order.line), whenIt(R.whens), h("p.lead", {}, R.question), told, look, seen, h(".row", {}, send))));
      const tidy = () => stage.clientHeight > 60 && settle(stage, own), watch = new ResizeObserver(tidy); if (own.length) { watch.observe(stage); own.forEach(p => watch.observe(p)); } leave = () => watch.disconnect(); paint();
    },
    solved() {
      const R = E.rounds[S.r], o = outcome.result, seq = R.play === "sequence", bare = t => t.replace(/[\s.]/g, "");      // 카드와 매뉴얼 문장이 같으면 한 번만 적는다
      const when = outcome.marks.filter(m => m.source).map(m => m.source.when), one = when.every(w => String(w) === String(when[0])), all = (when[0] || []).filter(t => when.every(w => w.includes(t))), each = m => m.source.when.filter(t => !all.includes(t));      // 모두 같은 때의 일이면 위에 한 번만 적는다
      frame(2, h("section.scene.wide.solved", {}, h(".pic", {}, pic(o.image, o.title)), h(".stack", {}, h("h2", {}, o.title), h("p.lead", {}, o.text), whenIt(one ? when[0] || [] : all), h(seq ? "ol.solvedlist" : "ul.solvedlist", {}, outcome.marks.map(m => { const x = m.skipped ? m : R.items.find(y => y.id === m.id);
        return h("li" + (m.skipped ? ".skipped" : ""), {}, m.skipped && h("small.skip", {}, m.skipped), h("b", {}, seq || m.skipped ? x.text : `${x.name}: ${x.text}`), !seq && !m.skipped && h("span.tag" + (m.ok ? ".bad" : ".good"), {}, m.ok ? "매뉴얼에 어긋남" : "매뉴얼에 맞음"), harm(m), m.source && (bare(x.text) === bare(m.source.text) ? [whenIt(each(m)), h("small.from", {}, `${E.source.manual_title} v${m.source.version}, ${m.source.section}`)] : proof(E.source.manual_title, m.source, all))); })), h(".row", {}, onward()))));
    },
    field() {
      if (E.rounds[S.r].play) return VIEWS[E.rounds[S.r].play]();
      const R = E.rounds[S.r], sel = S.clues[S.r], info = ME.scenes[R.scene];
      const look = h(".look", {"aria-live": "polite"}), hand = h(".hand"), call = btn("", () => go("duel"), "main");
      const items = [...R.clues.map(c => ({...c, clue: c})), ...(R.actions || []).map((a, i) => ({...a, action: a, turn: i}))];
      const put = (x, title, ...body) => { look.replaceChildren(thumb(R.scene, x, innerWidth <= 820 ? 84 : 118, Math.max(look.clientHeight, 150), R.labels), h("div", {}, h("b", {}, title), body)); look.classList.remove("new"); void look.offsetWidth; look.classList.add("new"); };
      const paint = () => {
        items.forEach(x => x.pill.classList.toggle("seen", !!x.clue && sel.includes(x.id)));
        const left = R.clues.length - sel.length;
        hand.replaceChildren(h("span", {}, `모은 단서 ${sel.length}/${R.clues.length}`), ...R.clues.map(c => h("i" + (sel.includes(c.id) ? ".on" : ""), {}, sel.includes(c.id) ? c.name : "?")));
        call.disabled = !sel.length; call.textContent = !sel.length ? placed.length ? "먼저 그림에서 한 곳을 눌러 보세요" : "먼저 카드 하나를 눌러 보세요" : left ? `단서 ${sel.length}개로 대답하러 가기` : "단서를 다 모았다. 대답하러 가기";
      };
      const tap = x => {
        if (x.photo && !sel.includes(x.id)) {      // 실제 사진에서 직접 찾아야 단서가 된다
          const next = h(".row", {}), d = open(x.name, h(".pane", {}, present("rookie", x.photo, x.detail, () => { next.append(btn("단서로 챙기기", () => d.close(), "main")); if (!sel.includes(x.id)) { sel.push(x.id); save(); } }, x.name), next), () => { if (sel.includes(x.id)) { put(x, x.name, whenIt(x.when), h("p", {}, x.detail)); paint(); } });
          return;
        }
        if (x.clue) { put(x, x.name, whenIt(x.when), h("p", {}, x.detail)); if (!sel.includes(x.id)) { sel.push(x.id); save(); } }
        else put(x, x.name, h("p", {}, x.detail), h(".row", {}, btn(x.button, () => decide(null, x.name, x.turn), "small")));
        paint();
        if (innerWidth <= 820) look.scrollIntoView({block: "nearest", behavior: calm ? "auto" : "smooth"});
      };
      const placed = items.filter(x => x.spot), loose = items.filter(x => !x.spot);
      for (const x of loose) x.pill = h("button.word" + (x.action ? ".act" : ""), {type: "button", onclick: () => tap(x)}, x.name);
      placed.forEach(x => {
        const s = info.spots[x.spot];
        x.pill = h("button.pill" + (x.action ? ".act" : ""), {type: "button", style: {left: s.pill[0] + "%", top: s.pill[1] + "%"}, onclick: () => tap(x)}, h("span", {}, x.name));
        x.hit = h("span.hit", {style: pct(s.hit), onclick: () => tap(x)}); x.area = s.hit[2] * s.hit[3];
      });
      const stage = h(".stage" + (info.ratio === 1 ? ".sq" : ".wide"), {}, pic(R.scene, info.about), signs(R.scene, R.labels, "1cqw"),
        [...placed].sort((a, b) => b.area - a.area).map(x => x.hit), placed.map(x => x.pill),
        loose.length > 0 && h(".words" + (placed.length ? "" : ".all"), {}, h("small", {}, placed.length ? "그림에 없는 것" : "살펴볼 것을 눌러 보세요"), h("div", {}, loose.map(x => x.pill))));
      frame(1, h("section.field", {}, stage, h(".side", {}, h("h2", {}, R.place), radio(R.order.speaker, R.order.line), whenIt(R.whens), look, hand, call)));
      const tidy = () => stage.clientHeight > 60 && settle(stage, placed.map(x => x.pill)), watch = new ResizeObserver(tidy); watch.observe(stage); placed.forEach(x => watch.observe(x.pill)); leave = () => watch.disconnect();
      look.replaceChildren(h(".zoom"), h("div", {}, h("b", {}, sel.length ? "이어서 살펴보세요" : placed.length ? "그림 속 물건을 눌러 보세요" : "카드를 눌러 살펴보세요"), h("p", {}, R.when)));
      look.firstChild.style.cssText = `background:var(--ink) url(${ART(R.scene)}) 50%/cover`;
      paint();
    },
    duel() {
      const R = E.rounds[S.r], D = S.duel[S.r], sel = S.clues[S.r], n = R.pushes.length;
      const q = R.pushes[Math.min(D.i, n - 1)], done = D.i >= n, who = q.speaker, im = POSE(who);
      const img = pic(im[done ? 1 : 0], NAMES[who]), line = bubble(who, done ? D.said || "알겠어. 그럼 어떻게 할지 정해 봐." : q.line);
      const boss = h(".boss", {}, img, line), msg = h("p.lead", {"aria-live": "polite"}, done ? "이제 내가 할 일을 정할 차례입니다." : "이 말에 답이 되는 단서 카드를 누르세요.");
      /* 맞는 단서인지는 서버가 판정한다. 답이 늦거나 끊기면 같은 카드를 저절로 다시 묻고, 그동안에도 다른 단추는 모두 쓸 수 있다 */
      let asking = 0;
      const hints = () => cards.querySelectorAll("[data-c]").forEach(e => e.classList.toggle("hint", (D.hint || []).includes(e.dataset.c)));
      const play = async (c, b) => {
        const mine = ++asking, r = S.r, i = D.i, turn = D.miss, now = () => mine === asking && cards.isConnected;
        cards.querySelectorAll(".pick").forEach(e => e.classList.remove("pick")); b.classList.add("pick"); b.classList.remove("no");
        const slow = setTimeout(() => { if (now()) msg.textContent = "답을 확인하고 있습니다."; }, 600);
        let a;
        for (;;) {
          try { a = await api("POST", `${base}${id}/push`, {round: r, push: i, clue: c.id, turn, seen: data.seen}, false, 8000); break; }
          catch (e) {
            clearTimeout(slow);
            if (!now()) return;
            if (e.status === 404) return shut(e);
            if (e.status && e.status !== 503) { b.classList.remove("pick"); if (e.status !== 401) toast(e.message); return; }
            msg.textContent = "저장소가 잠시 멈춰 답을 확인하지 못했습니다. 이어지면 저절로 확인합니다. 기다리지 않고 ‘그냥 결정하기’로 넘어가도 됩니다.";
            await new Promise(ok => setTimeout(ok, 3000));
            if (!now()) return;
          }
        }
        clearTimeout(slow); if (!now()) return;
        b.classList.remove("pick");
        if (!a.ok) {
          D.miss++; D.hint = a.hint || D.hint; save(); b.classList.add("no"); boss.classList.remove("shake"); void boss.offsetWidth; boss.classList.add("shake");
          msg.textContent = `‘${josa(c.name + "’", "으로/로")}는 이 말에 답이 되지 않습니다. ` + (!D.hint ? "방금 한 말을 다시 읽어 보세요." : D.hint.some(k => sel.includes(k)) ? "노란 테두리 카드를 읽어 보세요." : "아직 못 찾은 단서가 필요합니다.");
          return hints();
        }
        D.i++; D.miss = 0; delete D.hint; D.said = a.comeback; save();
        img.src = ART(im[1]); line.replaceChildren(h("small", {}, NAMES[who]), a.comeback); boss.append(h(".stamp", {}, "막았다!"));
        hp.children[D.i - 1].className = "on"; hp.children[D.i - 1].textContent = "막음";
        cards.replaceWith(radio("rookie", a.reply)); msg.textContent = "단서가 재촉을 막았습니다.";
        row.replaceChildren(btn(D.i < n ? "다음 말 듣기" : "계속하기", () => VIEWS.duel(), "main")); row.firstChild.focus({preventScroll: true});
      };
      const cards = h(".cards", {}, R.clues.map(c => {
        if (!sel.includes(c.id)) return h("button.card2.miss", {type: "button", onclick: () => go("field")}, h("b", {}, "?"), "못 찾은 단서. 누르면 찾으러 갑니다");
        const b = h("button.card2", {type: "button", onclick: () => { if (!b.classList.contains("pick")) safely(play)(c, b); }, "data-c": c.id}, h("b", {}, c.name), c.when?.length > 0 && h("small", {}, "언제의 일: ", nears(c.when)), c.card);
        return b;
      }));
      hints();
      const hp = h("ol.hp", {"aria-label": `막은 재촉 ${D.i}/${n}`}, R.pushes.map((_, i) => h("li" + (i < D.i ? ".on" : ""), {}, i < D.i ? "막음" : `재촉 ${i + 1}`)));
      const row = h(".row", {}, done ? btn("어떻게 할지 정하기", () => go("decide"), "main") : btn("그냥 결정하기", () => go("decide")));
      frame(2, h("section.field.duel", {}, boss, h(".side", {}, h("h2", {}, done ? "재촉을 모두 막았다" : "단서로 재촉을 막아라"), whenIt(R.whens), hp, msg, !done && cards, !done && R.rest > 0 && sel.length === R.clues.length && h("p.note", {}, `매뉴얼의 이 차례에는 단서에 없는 단계가 ${R.rest}개 더 있습니다.`), row)));
    },
    decide() {
      const R = E.rounds[S.r], who = R.pushes.at(-1).speaker, im = POSE(who);
      frame(3, h("section.field.duel", {}, h(".boss", {}, pic(im[1], NAMES[who]), bubble(who, R.question)),
        h(".side", {}, h("h2", {}, "이제 어떻게 할까?"), whenIt(R.whens), h("p", {}, "하나를 고르면 바로 결과가 나옵니다. 틀려도 다시 할 수 있습니다."),
          h(".stack", {}, shuffled(R.choices.map(c => c.text)).map(i => R.choices[i]).map(c => h("button.mine", {type: "button", onclick: () => decide(c.id, "이렇게 정했다")}, c.when && h("small", {}, "언제의 일: ", nears(c.when)), c.text))))));
    },
    result() {
      const o = scene(), good = outcome.correct, twice = PREVIEW && !good && !outcome.result.severe && HARSH.includes(outcome.result.image);
      frame(4, twice && h(".stages", {role: "group", "aria-label": "결과 장면 미리보기"}, h("span", {}, "직원에게는 이렇게 나옵니다."), [["처음 틀렸을 때", false], ["같은 답을 다시 골랐을 때", true]].map(([t, v]) => h("button.nav", {type: "button", "aria-pressed": String(!!outcome.again === v), onclick: () => { outcome.again = v; VIEWS.result(); }}, t))),
        h("section.scene.result", {}, h(".pic" + (o.effect && o.effect !== "none" ? "." + o.effect : ""), {}, pic(o.image, o.title), o.sound_word && h("b" + (good ? ".live" : ".bang"), {}, o.sound_word)),
        h(".stack", {}, h("h2", {}, o.title), h("p.lead", {}, o.text), !good && harm(outcome), outcome.photo && h("img.snap", {src: PIC(outcome.photo), alt: "현장 사진"}), h(".why", {}, h("b", {}, good ? "매뉴얼에는 이렇게 적혀 있습니다." : "왜 안 될까요? 매뉴얼에는 이렇게 적혀 있습니다."), proof(E.source.manual_title, outcome.source)), h(".row", {}, btn(good ? "왜 옳았는지 보기" : "어디서 갈렸는지 되감기", () => { S.step = "rewind"; VIEWS.rewind(); }, "main"),
          !good && retry()))));
    },
    rewind() {
      const R = E.rounds[S.r], good = outcome.correct, sel = S.clues[S.r], o = scene(), held = blocked(S.r) === R.pushes.length;
      const clues = outcome.clue_order || R.clues;
      const F = [...clues.filter(c => c.skipped || sel.includes(c.id)).map(c => {
        if (c.skipped) return h(".fr", {}, h("div", {}, timed([c])));
        const clue = R.clues.find(x => x.id === c.id);
        return h(".fr", {}, h(".zoom", {"data-clue": clue.id}), h("div", {}, clue.name, h("small", {}, clue.card)));
      }),
        h(".fr" + (good ? ".good" : ".bad"), {}, h(".zoom", {style: {background: `url(${ART(o.image)}) 50%/cover`}}), h("div", {}, picked, h("small", {}, good ? "옳은 선택" : "여기서 갈렸다")))];
      const box = h(".film", {"aria-label": "내 선택 되감기"}, F);
      frame(4, h("section.scene", {}, h("h2", {}, good ? held ? "멈출 수 있었던 이유" : "옳게 정했습니다" : "어디서 갈렸을까"), box,
        h("p.lead", {}, good ? held ? "들은 말보다 눈앞의 단서를 믿었습니다." : sel.length ? "재촉에 모두 답하지는 않았지만 옳게 정했습니다. 까닭은 매뉴얼에 이렇게 적혀 있습니다." : "단서를 찾지 않고 바로 정했지만 옳게 골랐습니다. 까닭은 매뉴얼에 이렇게 적혀 있습니다." : sel.length ? "단서는 이미 보고 있었습니다. 매뉴얼에는 이렇게 적혀 있습니다." : "주변을 보기 전에 바로 정했습니다. 그림 속에 단서가 있었습니다."),
        proof(E.source.manual_title, outcome.source),
        h(".row", {}, good ? onward()
          : from === "field" ? retry() : [btn("같은 상황에서 다시 하기", () => { S.duel[S.r] = {i: 0, miss: 0, again: (S.duel[S.r].again || 0) + 1}; go("duel"); }, "main"), retry()])));
      box.querySelectorAll("[data-clue]").forEach(e => e.replaceWith(thumb(R.scene, R.clues.find(c => c.id === e.dataset.clue), e.clientWidth, 104, R.labels)));      // 놓인 칸의 너비에 맞춰 확대한다
      let i = 0; const play = () => { if (i < F.length) { F[i].classList.add("on"); i++; calm ? play() : t = setTimeout(play, 700); } };
      let t; leave = () => clearTimeout(t); play();
    },
    end() {
      const L = E.lesson, found = S.clues.flat().length, all = E.rounds.reduce((n, r) => n + r.clues.length, 0), pushes = E.rounds.reduce((n, r) => n + (r.pushes?.length || 0), 0), held = E.rounds.reduce((n, _, r) => n + blocked(r), 0);
      frame(4, h("section.scene.wide", {}, h("h2", {}, (S.slips || []).length ? "다시 해서 끝까지 풀었습니다" : pushes ? held === pushes ? "처음부터 끝까지 막아 냈습니다" : "끝까지 풀었습니다" : "한 번에 모두 맞혔습니다"), h(".fin", {},
        h(".card", {}, h("p.sign", {}, L.title), whenIt(L.when), (L.head || []).map(s => timed(s, L.when)), h("ol", {}, L.steps.map(s => h("li" + (s[0].skipped ? ".skipped" : ""), {}, timed(s, L.when)))), L.more?.length > 0 && h("div.extras", {}, h("b", {}, "함께 기억할 것"), h("ul", {}, L.more.map(s => h("li", {}, timed(s, L.when)))))),
        h(".stack", {}, h("p", {}, `${all ? `찾은 단서 ${found}/${all}개. ` : ""}${pushes ? `단서로 막은 재촉 ${held}/${pushes}개. ` : ""}이 기록은 나만 볼 수 있습니다.`),
          data.quizzes.map((q, i) => btn(`확인 문제 ${q.count}개 풀기`, () => quiz(q.id), i ? "" : "main")),
          data.next && btn(`다음 이야기: ${data.next.title}`, () => episode(data.next.id), data.quizzes.length ? "" : "main"),
          btn(PREVIEW ? "편집 화면으로" : "현장으로 돌아가기", home, data.quizzes.length || data.next ? "small" : "main"),
          !PREVIEW && h("div", {}, h("button.link", {type: "button", onclick: () => board({ask: true, manual_id: data.manual_id, context: E.title})}, "막힌 점 물어보기")))),
        h("details", {}, h("summary", {}, "매뉴얼에서 온 규칙"), h(".stack", {}, L.rules.map(r => h("blockquote", {}, timed([r], L.when), h("cite", {}, `${E.source.manual_title} v${E.source.version}, ${r.source_section}`)))))));
    }
  };
  /* turn: 현장에서 바로 저지른 행동의 차례. 어느 선택지였는지는 고른 뒤에 서버가 알려 준다 */
  const decide = safely(async (choice, label, turn) => {
    if (busy) return;                              // 빠르게 두 번 눌러도 한 번만 정한다
    const r = S.r, step = S.step; busy = true;
    try { outcome = await api("POST", `${base}${id}/decide`, {round: r, choice, action: turn, seen: data.seen}); }
    catch (e) { if (e.status === 404) return shut(e); throw e; }
    finally { busy = false; }
    choice = outcome.choice; if (outcome.lesson) E.lesson = outcome.lesson;
    cleared = Math.max(cleared, outcome.cleared);
    if (!outcome.correct) { const key = r + ":" + choice; outcome.again = (S.slips ||= []).includes(key); if (!outcome.again) { S.slips.push(key); save(); } }
    picked = E.rounds[r].choices.find(c => c.id === choice)?.text || label;
    from = step; S.step = "result"; VIEWS.result();
  });
  VIEWS[S.step]();
});

/* ---- 퀴즈 ---- */
/* 보기를 보여 줄 순서. 「위의 모두」처럼 순서를 가리키는 보기가 있으면 섞지 않는다 */
const shuffled = choices => { const a = choices.map((_, i) => i); if (choices.some(c => /위의|위 (?:모두|보기)|모두 (?:맞|옳|정답)|보기 \d|[①-⑤]/.test(c))) return a;
  for (let i = a.length - 1; i > 0; i--) { const j = Math.random() * (i + 1) | 0; [a[i], a[j]] = [a[j], a[i]]; } return a; };
/* 퀴즈는 푸는 자리를 서버에 두지 않는다. 새로 고쳐도 하던 문제나 결과에 그대로 있도록 이 탭에만 적어 두고, 회사로 돌아오면 지운다 */
const quiz = safely(async function (id, given) {
  let Q = given;
  if (!Q) try { Q = await api("GET", PREVIEW ? `/api/preview/${id}` : `/api/quizzes/${id}`); }
  catch (e) { if (e.status === 404) { toast(e.message); return world(); } throw e; }
  const home = () => PREVIEW ? location.assign(`/studio/courses/${PREVIEW}`) : world(), total = Q.questions.length, who = ME.character || "lee"; let right = 0, first = null;      // 직원이 고른 인물이 묻고 반응한다
  const mark = `${ME.id}/${id}/${JSON.stringify(Q.questions)}`, keep = (n, tried = false) => { if (!PREVIEW) sessionStorage.setItem("quiz", JSON.stringify({mark, n, right, tried, summary: Q.summary})); };
  if (!PREVIEW) { layer(outside); address("#quiz-" + id); const s = JSON.parse(sessionStorage.getItem("quiz") || "null"); if (s?.mark === mark) { first = s; right = s.right; Q.summary ??= s.summary; } }
  const frame = (...body) => show(h("main.play", {}, PREVIEW && h("p.preview", {}, "공개 전 미리보기입니다. 기록은 남지 않습니다."),
    h("header.top", {}, h("button.nav", {type: "button", onclick: home}, PREVIEW ? "편집 화면으로" : "나가기"), h("span.where", {}, Q.title)), body));
  /* 검수자: 방금 푼 문제의 나머지 보기와 까닭을 보고 그 자리에서 정한다. 따로 물은 것은 하나씩 누른다 */
  function review(g, n) {
    const say = h("p.why", {role: "alert"}), told = new Set(), foot = h(".stack");
    const send = safely(async (ok, fix) => {
      try { await api("POST", `/api/studio/courses/${id}/checks`, {path: g.path, key: g.key, said: ok ? g.doubts.map(d => d.id) : [], ok, fix}); } catch (e) { say.textContent = e.message; return; }
      ask(n + 1);
    });
    const draw = () => foot.replaceChildren(...g.doubts.flatMap(d => [cells(h)(d), told.has(d.id) ? h("p.note", {}, `맞음: ${d.text}`) : btn(`맞음. ${d.text}`, () => { told.add(d.id); told.size === g.doubts.length ? send(true) : draw(); })].filter(Boolean)),
      h(".row", {}, !g.doubts.length && btn("맞음", () => send(true), "main"), btn("고쳐야 함", () => send(false, true))), say);
    draw();
    return h("section.answer.review", {tabindex: "-1"}, h("h4", {}, "검수: 답과 까닭이 모두 맞나요?"), g.items.map(x => h("div" + (x.good ? ".on" : ""), {}, h("small", {}, x.good ? "옳은 답" : "틀린 답"), h("p", {}, x.text), x.notes.map(([, t, why]) => h("p.note", {}, h("b", {}, t), " ", why)))),
      (u => u.length > 0 && h("div", {}, h("small", {}, "같은 절에 적힌 예외나 조건"), u.map(t => h("p.note", {}, t))))([...new Set(g.items.flatMap(x => x.unless || []))]), foot);
  }
  function ask(n, done = false) {
    const q = Q.questions[n]; keep(n, done);
    if (!q) return frame(h("section.scene", {}, h(".boss.small", {}, pic(`say_${who}_ok`)), h("h2", {}, "문제를 다 풀었습니다"), h("p.lead", {}, `${total}개 가운데 처음에 맞힌 문제 ${right}개. 이 기록은 나만 볼 수 있습니다.`),
      Q.summary && h("blockquote.lines", {}, whenIt(Q.summary.when), timed(Q.summary.lines), h("cite", {}, Q.title)), h(".row", {}, btn(PREVIEW ? "편집 화면으로" : "회사로 돌아가기", home, "main"), btn("처음부터 다시 풀기", () => { right = 0; ask(0); }))));
    const out = h("div", {"aria-live": "polite"}), pose = pic("say_" + who); let tried = done, busy = false;
    const place = shuffled(q.choices), opts = place.map(i => btn(q.times[i]?.length ? [h("small", {}, `언제의 일: ${q.times[i].join(", ")}`), q.choices[i]] : q.choices[i], safely(async () => {
      if (busy) return; busy = true; let a;
      try { a = await api("POST", PREVIEW ? `/api/preview/${id}/answer` : `/api/quizzes/${id}/answer`, {index: n, choice: i, seen: Q.seen}); } catch (e) { busy = false; throw e; }
      if (a.summary) Q.summary = a.summary;       // 다 푼 뒤에만 온다
      if (a.correct && !tried) right++; tried = true; keep(n, true);
      opts.forEach((b, n) => { const k = place[n]; b.disabled = true; if (k === a.correct_index) b.classList.add("right"); else if (k === i) b.classList.add("wrong"); });
      pose.src = ART(a.correct ? `say_${who}_ok` : "say_" + who); pose.parentNode?.classList.toggle("shake", !a.correct);
      out.replaceChildren(h(".stack", {}, h(".radio", {}, face(who), h("small", {}, ME.people[who].name), h("span", {}, a.correct ? "맞았어! 매뉴얼에도 이렇게 적혀 있어." : "아니야. 매뉴얼 문장을 같이 보자.")), ...a.sources.reduce(([L, seen], s) => [[...L, proof(Q.title, s, seen)], [...seen, ...s.when]], [[], [...q.when, ...(q.times[a.correct_index] || [])]])[0], h("p.lead", {}, h("b", {}, a.correct ? "맞습니다. " : "아닙니다. "), a.explanation),
        a.check && !a.check.mine ? review(a.check, n) : h(".row", {}, btn(n + 1 === total ? "마치기" : "다음 문제", () => ask(n + 1), "main"))));
      (out.querySelector(".review") || out.querySelector("button")).focus({preventScroll: true}); out.scrollIntoView({block: "nearest", behavior: calm ? "auto" : "smooth"});      // 검수에서는 단추가 아니라 글에 초점을 둔다. 이어 누른 엔터로 지나가지 않게 한다
    })));
    frame(h("section.field.quiz", {}, q.photo ? present(who, q.photo, q.prompt) : h(".asker", {}, h(".boss", {}, pose), h(".say", {}, h("small", {}, ME.people[who].name), h("h2", {}, q.prompt))),
      h(".side", {}, h("p", {}, `문제 ${n + 1}/${total}`), whenIt(q.when), q.photo && h("h2.sr", {}, q.prompt), h(".opts", {}, opts), out)));
  }
  ask(first?.n || 0, first?.tried);
});

/* ---- 게시판 ---- */
const when = t => { const s = (Date.now() - new Date(t)) / 1000; return s < 60 ? "방금" : s < 3600 ? `${s / 60 | 0}분 전` : s < 86400 ? `${s / 3600 | 0}시간 전` : new Date(t).toLocaleDateString("ko-KR"); };
const by = p => h(".by", {}, face(p.author.character) || h("span.x"), h("div", {}, h("b", {}, p.author.name), [p.author.department, when(p.at)].filter(Boolean).join(", ")));
const realName = () => h("p.note.named", {}, `실명으로 표시됩니다: ${ME.shown} (${ME.department}). 로그인한 직원이 볼 수 있고 ${ME.retention_days}일 동안 보관합니다.`);
function board(start = {}) {
  const pane = h(".pane.cork"), up = () => list(); let timer, seen = "", here = null; const was = {since: 0, end: false, post: 0, y: 0};      // up: 글에서 뒤로 가면 목록
  const inWorld = !!document.querySelector(".world");
  const d = open("게시판", pane, () => { clearInterval(timer); drop(up); if (inWorld) world(); });
  const poll = f => { clearInterval(timer); timer = setInterval(() => f(true).catch(() => {}), 5000); };
  const changed = x => { const s = JSON.stringify(x); if (s === seen) return false; seen = s; return true; };

  const list = safely(async () => {
    here = "list"; seen = ""; drop(up); clearInterval(timer);
    const all = new Map(); let end = was.end;        // 지금까지 불러온 글. 새 글이 밀어내도 이미 본 글은 남긴다
    const more = btn("이전 글 더 보기", safely(async () => {
      more.disabled = true;
      try { const rows = await api("GET", `/api/posts?before=${Math.min(...all.keys())}`); rows.forEach(p => all.set(p.id, p)); end = was.end = rows.length < 60; if (rows.length) was.since = rows.at(-1).id; draw(); } finally { more.disabled = false; }
    })); more.hidden = true;
    const ul = h("ul.pinned"), empty = h("p.sheet", {hidden: true}, "아직 글이 없습니다. 첫 질문을 남겨 보세요.");
    const load = async quiet => {
      const since = was.since, rows = await api("GET", "/api/posts" + (since ? `?since=${since}` : ""), null, quiet);      // ‘더 보기’로 연 뒤쪽까지 함께 새로 맞춘다
      if (here !== "list" || since !== was.since || !changed(rows)) return;
      if (!since) { end = was.end = rows.length < 60; if (rows.length) was.since = rows.at(-1).id; }
      else if (rows.length >= 1000) { end = was.end = false; was.since = rows.at(-1).id; }
      all.clear(); rows.forEach(p => all.set(p.id, p)); draw();
    };
    const draw = () => {
      const rows = [...all.values()].sort((a, b) => b.id - a.id); empty.hidden = !!rows.length; more.hidden = end;
      ul.replaceChildren(...rows.map(p => h("li", {}, h("button.memo", {type: "button", "data-post": p.id, onclick: e => { was.post = p.id; was.y = e.currentTarget.getBoundingClientRect().top; read(p.id); }}, h("div", {}, p.context && h("small", {}, p.context), h("b", {style: {display: "block"}}, p.title)),
        h("small", {}, `${p.gone ? "" : `${p.author.name}${p.author.department && ` (${p.author.department})`}, `}${when(p.at)}, 답글 ${p.replies}개`)))));
    };
    pane.replaceChildren(h("div", {}, btn("질문 쓰기", () => write({}), "main")), empty, ul, h("div", {}, more));
    await load(); poll(load);
    const b = was.post && ul.querySelector(`[data-post="${was.post}"]`);     // 글을 읽고 돌아오면 보던 자리로
    if (b) { pane.scrollTop += b.getBoundingClientRect().top - was.y; b.focus({preventScroll: true}); }
    was.post = 0;
  });

  function write(ctx) {
    here = "write"; clearInterval(timer); if (ctx !== start) layer(up);
    const key = `새 글 ${ctx.context || ""} ${ctx.title || ""}`, kept = drafts[key] ||= {title: (ctx.title || "").slice(0, 80), body: ""};
    const title = h("input", {type: "text", id: "pt", maxlength: "80", required: true, value: kept.title, oninput: () => kept.title = title.value}), body = h("textarea", {id: "pb", rows: "6", maxlength: "2000", required: true, oninput: () => kept.body = body.value});
    body.value = kept.body;
    const send = h("button.btn.main", {}, "질문 올리기");
    pane.replaceChildren(h("form.sheet", {onsubmit: safely(async e => {
      e.preventDefault(); send.disabled = true;
      try { const r = await api("POST", "/api/posts", {title: title.value, body: body.value, manual_id: ctx.manual_id ?? null, context: ctx.context || ""}); delete drafts[key]; await read(r.id); toast("질문을 올렸습니다."); }
      finally { send.disabled = false; }
    })}, h("h3", {}, "질문 쓰기"), ctx.context && h("p", {}, "어디서 막혔나요? ", h("mark", {}, ctx.context)), realName(),
      h("div", {}, h("label", {for: "pt"}, "제목"), title), h("div", {}, h("label", {for: "pb"}, "내용"), body),
      h("p.note", {}, "고객 정보나 다른 사람의 개인정보는 쓰지 마세요."), h(".row", {}, send, btn("목록 보기", list))));
    title.focus();
  }

  const read = safely(async id => {
    here = id; seen = ""; clearInterval(timer); layer(up);
    const kept = drafts["답글 " + id] ||= {body: ""};
    const top = h("div"), answers = h(".stack"), text = h("textarea", {id: "ra", rows: "3", maxlength: "2000", required: true, oninput: () => kept.body = text.value});
    text.value = kept.body;
    const tools = (p, after) => h(".tools", {}, p.mine
      ? h("button.link", {type: "button", onclick: safely(async e => {
          if (e.target.dataset.sure) { await api("DELETE", `/api/posts/${p.id}`); toast("글을 지웠습니다."); return after(); }
          e.target.dataset.sure = 1; e.target.textContent = p.answers?.length ? `정말 지우기 (답글 ${p.answers.length}개는 남습니다)` : "정말 지우기"; })}, "지우기")
      : h("button.link", {type: "button", onclick: e => {
          const s = h("select", {"aria-label": "신고 이유"}, ME.report_reasons.map(r => h("option", {}, r)));
          e.target.replaceWith(h(".row", {}, s, btn("신고하기", safely(async ev => { await api("POST", `/api/posts/${p.id}/report`, {reason: s.value}); toast("신고했습니다. 운영자가 확인합니다."); ev.target.parentNode.remove(); }), "small")));
        }}, "신고"));
    const load = async quiet => {
      let p;
      try { p = await api("GET", `/api/posts/${id}`, null, quiet); } catch (e) {
        if (e.status !== 404 || here !== id) throw e;
        if (text.value.trim()) return lost();
        toast(e.message); list(); return;
      }
      if (here !== id || !changed(p)) return;
      if (p.gone && text.value.trim()) lost(); else form.hidden = !!p.gone;
      top.replaceChildren(p.gone ? h("article.sheet", {}, h("h3", {}, p.title), h("p", {}, "지워진 질문입니다. 남은 답글은 볼 수 있습니다.")) : h("article.sheet", {}, p.context && h("small", {}, p.context), h("h3", {}, p.title), h("p.body", {}, p.body), h(".row", {}, by(p), tools(p, list))));
      answers.replaceChildren(...p.answers.map(a => h("article.sheet.reply", {}, h("p.body", {}, a.body), h(".row", {}, by(a), tools(a, load)))),
        ...(p.answers.length ? [] : [h("p.sheet.reply", {}, "아직 답글이 없습니다. 새 답글은 이 화면에 저절로 나타납니다.")]));
    };
    const send = h("button.btn.main", {}, "답글 올리기"), gone = h("p.warn", {role: "alert", hidden: true}, "질문이 지워져 답글을 올릴 수 없습니다. 쓰던 글은 아래에 그대로 있으니 필요하면 복사해 두세요.");
    const lost = () => { gone.hidden = false; send.disabled = true; send.dataset.gone = 1; };
    const form = h("form.sheet.reply", {onsubmit: safely(async e => {
      e.preventDefault(); send.disabled = true;
      try { await api("POST", `/api/posts/${id}/replies`, {body: text.value}); text.value = kept.body = ""; await load(); }
      catch (e) { if (e.status === 404) return lost(); throw e; } finally { send.disabled = !!send.dataset.gone; }
    })}, gone, h("label", {for: "ra"}, "답글 쓰기"), text, realName(), h("div", {}, send));
    pane.replaceChildren(h(".col", {}, h("div", {}, btn("목록 보기", list, "small")), top, answers, form));
    await load(); poll(load);
  });
  start.ask ? write(start) : list();
  return d;
}

/* ---- 다쳤거나 위험할 때 ---- */
/* 매뉴얼의 글이 아니라 앱의 안내. 119 안내는 언제나 있고 회사 연락처는 그 아래에 더한다 */
const callHelp = (help, contact) => h("p.alarm", {role: "alert"}, h("b", {}, "사람이 다쳤거나 위험하면 답을 기다리지 마세요."), " " + help, contact && h("span.contact", {}, h("b", {}, "회사 비상 연락처"), " " + contact));
const rescued = (R, card, asked) => {
  const by = new Map(); for (const x of R.sections) by.get(x.manual_id)?.push(x) ?? by.set(x.manual_id, [x]);
  const all = [...by.values()], open_ = all.filter(L => L[0].open), rest = all.filter(L => !L[0].open), lack = R.none.length + R.unset.length;
  return h("section.answer.rescue", {}, h("h4", {}, all.length ? "매뉴얼의 응급 절" : "볼 수 있는 매뉴얼에 응급 절이 없습니다"),
    open_.length > 0 ? h("p.note", {}, asked && rest.length ? "질문의 말이 든 매뉴얼을 펼쳤습니다. 다른 일이면 아래에서 제목을 누르세요. 이 일이 적혀 있지 않으면 매뉴얼에 없는 일이니 맨 위의 안내대로 하세요." : "지금 상황에 맞는 절인지 제목을 먼저 보세요. 이 일이 적혀 있지 않으면 매뉴얼에 없는 일이니 맨 위의 안내대로 하세요.") : rest.length > 0 && h("p", {}, (asked ? "어느 매뉴얼의 일인지 가려내지 못했습니다. " : "") + "지금 상황에 맞는 제목을 누르면 원문이 펼쳐집니다."),
    open_.flat().map(card), rest.map(L => h("details.manual", {}, h("summary", {}, h("b", {}, L[0].title), h("small", {}, L.map(x => x.head).join(", "))), L.map(card))),
    lack > 0 && h("details", {}, h("summary", {}, `응급 절이 없거나 정하지 않은 매뉴얼 ${lack}개`), R.none.length > 0 && h("p.note", {}, `응급 절이 없는 매뉴얼: ${R.none.join(", ")}`), R.unset.length > 0 && h("p.note", {}, `담당자가 응급 절을 아직 정하지 않은 매뉴얼: ${R.unset.join(", ")}`))); };
const LATER = "새 판을 확인하고 있어 바뀔 수 있습니다. 급하면 담당자에게 물어보세요";
/* 긴 절이면 먼저 할 일과 물음에 맞는 줄을 위에 한 번 더 보인다. 원문은 그 아래에 빠짐없이 있다 */
const urgent = x => x.first?.length > 0 && h("div.first", {}, h("b", {}, "먼저 볼 줄"), x.first.map(t => h("p", {}, t)));
/* 같은 일을 하라는 글과 하지 말라는 글이 때에 따라 갈릴 때. 어느 한쪽으로 답하지 않고 하지 말라는 때부터 나란히 보인다 */
const sides = V => V?.length > 0 && h("section.fork.varies", {}, h("h4", {}, "때에 따라 다릅니다"), h("p", {}, "하지 말라는 때와 하라는 때가 모두 적혀 있습니다. 지금이 어느 때인지 먼저 보고, 모르겠으면 하지 말고 물어보세요."),
  h("ul", {}, V.map(x => h("li" + (x.ban ? ".ban" : ""), {}, h("b", {}, x.when ? near(x.when) : "언제인지 적혀 있지 않음"), bookOf(x), h("p", {}, x.text), h("small", {}, `${x.title} v${x.version}, ${x.section}`), x.pending && h("p.closed", {}, LATER)))));
const whenIn = s => s.when && h("p.note", {}, h("b", {}, near(s.when)));      // 줄인 줄에 있던 본문 속 제목
const plain = x => h("section.found", {}, h("h4", {}, x.head), bookOf(x), urgent(x), h("small", {}, `${x.title} v${x.version}${x.page ? `, ${x.page}쪽` : ""}`), x.pending && h("p.closed", {}, LATER), x.lines.map(s => [whenIn(s), s.lead && h("p.note", {}, s.lead), h("p", {}, s.text)]));
const AID = "다쳤거나 위험해요", aidButton = () => h("button.nav.aid", {type: "button", onclick: aidNow}, AID);
async function aidNow() {      // 119 안내는 서버를 기다리지 않는다. 서버가 멈춰도 나온다
  const top = h("div", {}, callHelp(HELP)), rest = h(".stack", {}, h("p", {}, "매뉴얼의 응급 절을 가져오는 중입니다."));
  open(AID, h(".pane", {}, h(".doc", {}, top, rest)));
  const load = async quiet => {                    // 처음에는 로그인이 끝났어도 로그인 창이 119 안내를 가리지 않게 조용히 묻는다
    try { const r = await api("GET", "/api/rescue", null, quiet === true, 8000); if (r.contact) top.replaceChildren(callHelp(r.help, r.contact)); rest.replaceChildren(rescued(r.rescue, plain)); }
    catch (e) { rest.replaceChildren(h("p.warn", {}, "매뉴얼의 응급 절을 가져오지 못했습니다. 기다리지 말고 위의 안내대로 하세요."), h("div", {}, btn("다시 가져오기", load, "small"))); }
  };
  await load(true);
}

/* ---- 우편함, 책장, 화면 ---- */
const refresh = () => document.querySelector(".world") && world();
const mailbox = safely(async () => {
  const L = await api("GET", "/api/letters");
  open("개정 우편함", h(".pane", {}, h(".doc", {}, L.length ? L.map(l => h("details.sheet", {ontoggle: e => { if (e.target.open && !l.read) { l.read = true; api("POST", `/api/letters/${l.id}/read`).catch(() => {}); } }},
    h("summary", {}, h("b", {}, `${l.read ? "" : "새 편지: "}${l.title} v${l.version}`), l.knew ? ` ${l.change_note}` : " 처음 볼 수 있게 된 매뉴얼"),
    !l.knew && h("p", {}, "전에는 다른 부서 전용이었습니다. 책장에서 처음부터 읽어 주세요."),
    bookOf({title: l.title, book: l.book}), l.changes.map(c => h("div", {}, h("h3", {}, c.key, c.added && " (새로 생김)"), h("p", {}, c.parts.map(p => p.new && p.text.trim() ? h("mark", {}, p.text) : p.text)), c.before.length > 0 && h("div.was", {}, h("b", {}, "전에는 이렇게 적혀 있었습니다"), c.before.map(s => h("p", {}, h("del", {}, s)))))),
    l.removed.length > 0 && h("p", {}, `없어진 절: ${l.removed.join(", ")}`), h("p.note", {}, `${l.published}${l.knew ? " 공개. 노란색이 새로 바뀐 말입니다." : " 공개."}`)))
    : h("p", {}, "새로 온 편지가 없습니다. 매뉴얼이 바뀌면 바뀐 곳만 골라 여기로 보내 드립니다."))), refresh);
});
const library = safely(async (tests = []) => {
  const L = await api("GET", "/api/manuals"), pane = h(".pane"), up = () => list(); let turn = 0, asked = "";
  const read = safely(async (id, section) => {
    const d = await api("GET", `/api/manuals/${id}`); layer(up);
    pane.replaceChildren(h("article.doc", {}, h("div", {}, btn("찾아보기로 돌아가기", list, "small")), h("h2", {}, d.title), bookOf({...d, when: ""}), h("p.note", {}, `현행 v${d.version}, ${d.published} 공개${d.departments.length ? `, ${d.departments.join(", ")} 전용` : ""}`),
      d.quizzes.length > 0 && h(".row", {}, d.quizzes.map(q => btn(`퀴즈 ${q.count}문제 풀기`, () => { pane.closest("dialog").close(); quiz(q.id); }, "main small"))),
      d.sections.map(s => h("section" + (s.key === section ? ".hit" : ""), {}, h("h3", {}, s.key), s.page && h("p.note", {}, `${s.page}쪽`), s.pending && h("p.closed", {}, LATER), h("p", {}, s.body)))));
    pane.scrollTop = 0; pane.querySelector(".hit")?.scrollIntoView({block: "center"});
  });
  const list = () => {
    drop(up);
    const input = h("input", {type: "search", id: "mq", maxlength: "200", value: asked, placeholder: "예: 작업 전에 무엇을 확인하나요?", autocomplete: "off"}), out = h(".stack", {"aria-live": "polite"});
    const go = safely(async (e, again) => {
      e?.preventDefault(); if (!again) asked = input.value.trim(); if (!asked) return; const mine = ++turn;
      const r = await api("POST", "/api/search", {question: asked}); if (mine !== turn) return;
      /* 답을 지어 보여 주지 않고 매뉴얼 원문을 적힌 차례대로 보인다. 노란 줄은 찾은 문장일 뿐 맞다는 뜻이 아니다 */
      const cut = (n, x) => n > 0 && h("button.link", {type: "button", onclick: () => read(x.manual_id, x.section)}, `문장 ${n}개를 줄였습니다. 절 전체 보기`);
      const card = x => h("section.found", {}, h("h4", {}, x.head), bookOf(x), urgent(x), h("small", {}, `${x.title} v${x.version}${x.page ? `, ${x.page}쪽` : ""}`), x.pending && h("p.closed", {}, LATER), cut(x.before, x),
        x.lines.map(s => [cut(s.skipped, x), whenIn(s), s.lead && h("p.note", {}, s.lead), h("p", {}, s.mark ? h("mark", {}, s.text) : s.text)]), cut(x.after, x), h("div", {}, btn("이 절 열기", () => read(x.manual_id, x.section), "small")));
      /* 같은 물건을 다루는 같은 매뉴얼의 다른 절. 때가 다르면 할 일이 반대일 수 있어, 원문을 다 펼치지 못해도 있다는 것은 늘 알린다 */
      const kinName = K => `「${K.words.join("」, 「")}」`;
      const kinFirst = K => K?.first.length > 0 && h("section.kin.ban", {}, h("h4", {}, `${kinName(K)}에 대해 하지 말라는 글도 있습니다`), h("p", {}, "언제의 일인지 제목을 먼저 보세요."), K.first.map(card));
      const kinRest = K => { if (!K || !K.also.length && !K.more.length) return null;
        const all = K.more.length <= 5, top = K.more.filter(x => all || x.ban).slice(0, 5), left = K.more.filter(x => !top.includes(x)), quiet = left.filter(x => x.ban).length;      // 하지 말라는 글이 있는 절은 접지 않는다
        const line = x => h("div", {}, btn(x.head, () => read(x.manual_id, x.section), "small"), h("small", {}, ` ${x.title}, ${x.count}줄${x.ban ? ", 하지 말라는 글 있음" : ""}`)), loud = top.map(line), soft = left.map(line);
        return h("section.kin", {}, h("h4", {}, `${K.also.length || K.first.length || r.sections.length ? "이 매뉴얼의 다른 절" : "매뉴얼"}에도 ${kinName(K)} 이야기가 있습니다`), K.also.map(card), loud, soft.length > 0 && h("details", {}, h("summary", {}, `그 말이 나오는 절 ${soft.length}개 더 보기${quiet ? `. 하지 말라는 글이 있는 절 ${quiet}개` : ""}`), h(".stack", {}, soft))); };
      const some = r.sections.length > 0, ask = h("div", {}, btn("게시판에 물어보기", () => { pane.closest("dialog").close(); board({ask: true, title: asked}); }, "main small"));
      const nothing = h(".sheet", {}, h("b", {}, "매뉴얼에서 찾지 못했습니다"), h("p", {}, r.kin.words.length ? "딱 맞는 글을 가려내지 못했습니다. 같은 말이 나오는 절을 아래에 보였습니다. 짐작해서 하지 말고 물어보세요." : "볼 수 있는 현행 매뉴얼에는 맞는 글이 없습니다. 짐작해서 하지 말고 물어보세요."), ask);
      const LIMIT = 20, since = Date.now(), some_ = some || r.kin.words.length > 0 || r.kin.varies.length > 0, under = () => some ? " 아래는 글자가 비슷한 절입니다." : some_ ? " 아래는 같은 말이 나오는 절입니다." : " 글자가 비슷한 절은 없었습니다.", below = some_ ? under() : "", say = h("p", {}, "이 PC의 로컬 AI가 맞는 절을 고르고 있습니다." + below), said = h(".answer", {}, say), V = r.kin.varies;
      const letters = h(".stack", {}, ...[sides(V), kinFirst(r.kin), r.sections.map(card), kinRest(r.kin)].flat().filter(Boolean));
      /* 다친 사람이 답을 기다리거나 게시판에 묻고 있지 않게 맨 위에 둔다 */
      const alarm = a => { if (!a.hurt && !a.urgent || out.querySelector(".alarm, .rescue")) return;
        a.hurt || !V.length ? out.prepend(callHelp(r.help, r.contact), rescued(r.rescue, card, true)) : out.append(rescued(r.rescue, card, true)); };      // 해도 되는지 물은 것이면 때마다의 글이 응급 절보다 먼저다
      /* 양이나 시간에 따라 할 일이 갈리면 맞지 않는 쪽도 나란히 보인다. 더 위험할 때의 일이 먼저 온다 */
      const fork = L => { const sure = L.some(x => !x.mark); return h("section.fork", {}, h("h4", {}, "조건에 따라 할 일이 다릅니다"), h("p", {}, sure ? "질문에 맞는 쪽에 노란 줄을 그었습니다. 실제 양이나 시간이 다르면 다른 쪽을 따르세요." : "질문만으로는 어느 쪽인지 알 수 없습니다. 지금 상황에 맞는 글을 고르고, 모르겠으면 맨 위의 글을 따르세요."),
        h("ul", {}, L.map(x => h("li" + (x.mark ? ".on" : ""), {}, sure && h("small", {}, x.mark ? "질문에 맞는 쪽" : "다른 쪽"), h("b", {}, x.when), bookOf(x), h("p", {}, x.mark ? h("mark", {}, x.text) : x.text), h("small", {}, `${x.title} v${x.version}, ${x.section}`), x.pending && h("p.closed", {}, LATER))))); };
      out.replaceChildren(...(r.ticket ? [said] : some || V.length ? [] : [nothing]), letters); alarm(r); if (again) out.append(h("p.note", {role: "status"}, "찾는 사이에 매뉴얼이 바뀌어 지금 매뉴얼로 다시 찾았습니다."));
      for (let i = 0; r.ticket && i < 120 && mine === turn && pane.isConnected; i++) {
        await new Promise(f => setTimeout(f, i < 10 ? 500 : 1500));
        let a; try { a = await api("GET", `/api/search/${r.ticket}`); } catch (e) { if (mine !== turn || !pane.isConnected) return; throw e; }      // 새로 찾은 뒤에 온 앞 검색의 오류는 알리지 않는다
        if (mine !== turn) return;
        if (a.state === "stale") return go(null, true);      // 찾는 사이에 매뉴얼이 개정되거나 볼 수 있는 부서가 바뀌었다
        alarm(a);
        if (a.state === "waiting" && Date.now() - since > LIMIT * 1000)      // 끝나지 않는 화면을 보고 기다리지 않게 한다. 원문은 아래에 그대로 둔다
          return said.replaceChildren(h("p", {}, `로컬 AI가 ${LIMIT}초 안에 맞는 절을 고르지 못해 여기서 마쳤습니다.` + under() + (some_ ? " 맞는 글인지 제목과 앞뒤를 직접 확인하세요." : " 짐작해서 하지 말고 물어보세요.")), h("div", {}, btn("다시 찾기", () => go(), "small")), ask);
        if (a.state === "waiting") {
          const text = (Date.now() - since > 10000 ? "10초가 넘었습니다. 로컬 AI가 아직 고르고 있습니다." : "이 PC의 로컬 AI가 맞는 절을 고르고 있습니다.") + (a.ahead ? ` 앞에 ${a.ahead}명이 기다립니다.` : "") + under();
          if (say.textContent !== text) say.textContent = text; continue;
        }
        if (a.state === "busy") return said.replaceChildren(h("p", {}, "지금은 찾는 사람이 많아 AI 답은 지금 바쁩니다." + under() + (some_ ? " 맞는 글인지 직접 확인하세요." : "")), h("div", {}, btn("다시 찾기", () => go(), "small")));
        if (a.state === "off") return some || V.length ? said.replaceChildren(h("p", {}, "로컬 AI를 지금 쓸 수 없습니다. 아래는 글자가 비슷한 절입니다. 맞는 글인지 직접 확인하세요."), ask) : said.replaceWith(nothing);
        const sick = r.hurt || a.urgent && !V.length, missing = h("p.closed", {}, h("b", {}, "볼 수 있는 매뉴얼에서 이 일에 맞는 글을 찾지 못했습니다."), " 맨 위의 안내대로 먼저 도움을 청하세요.");
        /* 매뉴얼에 없는 응급이면 응급 절보다 먼저 그 사실을 알린다. 같은 물건의 다른 응급 절이 펼쳐져 있으면 그 일의 답으로 읽힐 수 있다 */
        const lost = () => { const list = out.querySelector(".rescue"); if (!list) return missing; if (r.rescue.sections.some(x => x.open)) missing.append(" 아래에 펼친 절은 같은 물건이나 장소의 다른 응급일 수 있습니다. 이 일이 적혀 있을 때만 따르세요."); list.before(missing); return null; };
        if (a.state === "error") return said.replaceChildren(h("p", {}, "로컬 AI가 이 질문에 답하다가 멈췄습니다. 말을 조금 바꿔 다시 찾아보세요." + (some ? " 아래는 글자가 비슷한 절입니다. 맞는 글인지 직접 확인하세요." : "")), h("div", {}, btn("다시 찾기", () => go(), "small")), ask);
        if (!a.sections.length && sick) return said.replaceChildren(...[lost()].filter(Boolean), ...(some ? [h("p", {}, "아래는 글자만 비슷한 절입니다.")] : []));
        if (!a.sections.length) return some || V.length ? said.replaceChildren(h("p", {}, V.length ? "아래에 때마다 적힌 글이 있습니다. 지금이 어느 때인지 먼저 보세요." : "로컬 AI가 맞는 절을 가려내지 못했습니다. 아래는 같은 말이 나오는 절입니다. 답이 없으면 짐작해서 하지 말고 물어보세요."), ask) : said.replaceWith(nothing);
        const found = a.found === "found", seen = new Set(a.sections.map(x => x.manual_id + x.section)), near = a.kin, told = new Set([...(near?.first || []), ...(near?.also || []), ...(near?.more || [])].map(x => x.manual_id + x.section)), rest = r.sections.filter(x => !seen.has(x.manual_id + x.section) && !told.has(x.manual_id + x.section));
        const key = x => `${x.manual_id}/${x.section}/${x.text || ""}`, join = (a, b) => { const has = new Set(a.map(key)); return [...a, ...b.filter(x => !has.has(key(x)))]; };
        const W = join(near?.varies || [], V), books = new Set(a.sections.map(x => x.manual_id)), apart = [...rest, ...r.kin.first.filter(x => !seen.has(x.manual_id + x.section) && !told.has(x.manual_id + x.section))].filter(x => !books.has(x.manual_id)).slice(0, 3), folded = rest.filter(x => !apart.includes(x));      // 첫 화면의 때가 갈리는 글과 다른 매뉴얼의 글은 로컬 AI가 고르지 않아도 지우거나 접지 않는다
        said.replaceChildren(...[sides(W), a.banned && !W.length && h("p.closed", {}, "하면 안 되는 일로 적혀 있습니다." + (a.banned === "except" ? " 예외가 있으니 아래 글을 끝까지 읽으세요." : " 해도 되는 때가 따로 적혀 있을 수 있으니 언제의 일인지 아래 원문에서 끝까지 읽으세요.")),
          found && a.urgent && (r.hurt || !W.length) && h("p", {}, "급한 일로 보여 매뉴얼의 해당 절을 먼저 보여 드립니다."),
          !found && sick ? lost() : null,
          !found && sick ? h("p", {}, "아래는 가까워 보이는 절입니다. 이 일을 다룬 글이 아닐 수 있습니다.") : h("p", {}, found ? "매뉴얼에 적힌 글입니다. 노란 줄이 질문과 가까운 문장입니다. 앞뒤의 조건과 예외까지 읽으세요." : "질문과 가까운 절입니다. 이 질문의 답인지 제목과 앞뒤를 직접 확인하세요."), kinFirst(near), a.split.length > 1 && !W.length && fork(a.split), a.sections.map(card), kinRest(near), !found && ask].flat().filter(Boolean));
        letters.replaceChildren(...(apart.length ? [h("section", {}, h("h4", {}, "질문과 글자가 비슷한 다른 매뉴얼의 글"), apart.map(card))] : []), ...(folded.length ? [h("details", {}, h("summary", {}, `글자가 비슷한 다른 절 ${folded.length}개`), h(".stack", {}, folded.map(card)))] : []));
        return;
      }
    });
    pane.replaceChildren(h(".doc", {}, h("form.ask", {onsubmit: go}, h("label", {for: "mq"}, "무엇이 궁금한가요?"), h("div", {}, input, h("button.btn.main", {}, "찾기"))), out,
      tests.length > 0 && h("h3", {}, "풀어 볼 퀴즈"), tests.map(q => btn(`${q.title} 퀴즈 ${q.count}문제`, () => { pane.closest("dialog").close(); quiz(q.id); })),
      h("h3", {}, "매뉴얼 책장"), L.length ? L.map(m => btn(`${m.title} (v${m.version}, ${m.published})`, () => read(m.id))) : h("p", {}, "지금 볼 수 있는 매뉴얼이 없습니다.")));
    if (asked) go(); else input.focus();
  };
  open("매뉴얼 찾아보기", pane, () => drop(up)); list();
});
function cinema(film) {
  open("휴게실 화면", h(".pane", {}, film.length ? film.map(e => h("figure.stack", {}, h("h3", {}, e.title),
    h("video", {controls: true, preload: "metadata", src: `/media/video/${e.id}.webm`}, h("track", {kind: "captions", srclang: "ko", label: "설명 글", src: `/media/video/${e.id}.vtt`})),
    h("figcaption.note", {}, `${e.manual_title} v${e.version}. 소리 없이 자막으로 봅니다.`))) : h("p", {}, "아직 공개된 영상이 없습니다. 검수를 마친 영상이 여기에 나옵니다.")));
}

/* ---- 시작 ---- */
/* 주소에 적힌 게임이나 퀴즈를 연다. 없으면 회사로 */
const resume = () => { const m = location.hash.match(/^#(ep|quiz)-(\d+)$/); return m ? (m[1] === "ep" ? episode : quiz)(+m[2]) : world(); };
(async () => {
  try {
    ME = await api("GET", "/api/me");
    for (const [k, p] of Object.entries(ME.people)) NAMES[k] = k === "rookie" ? "나" : p.short;
    if (PREVIEW) return episode(PREVIEW);
    if (!ME.character) return choose();
    resume();
  } catch (e) { if (e.status !== 401) show(h("main.solo", {}, h("h1", {}, "열지 못했습니다"), h("p.lead", {}, e.message), btn("다시 열기", () => location.reload(), "main"))); if (e.status === 503) setTimeout(() => location.reload(), 5000); }
})();
