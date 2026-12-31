"use strict";
import {recover} from "./login.js";
import {cells} from "./cells.js";
import {cart} from "./cart.js";
/* 「첫출근」 1화의 놀이 틀(단서 찾기, 재촉 막기, 결정, 되감기)을 옮겨 왔다. 이야기는 모두 서버의 에피소드 자료에서 온다. */
const app = document.getElementById("app"), PREVIEW = document.body.dataset.preview, HELP = document.body.dataset.help;
const calm = matchMedia("(prefers-reduced-motion:reduce)").matches;
const ARTV = "20261230c";      // 그림을 바꾸면 이 값을 올린다. 브라우저가 한 시간 동안 들고 있는 옛 그림을 쓰지 않게 한다
const ART = k => `/art/${k}?v=${ARTV}`;       // 그림은 번호로만 부른다. 어떤 파일인지는 서버의 artwork() 한 곳에서 정한다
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
const face = who => who !== "narration" && NAMES[who] ? h("img", {src: who === "rookie" && myAvatar() ? avatarUrl(myAvatar(), "face") : ART("face_" + who), alt: ""}) : null;
/* 신입이 나오는 그림 자리에는 직원이 고른 내 캐릭터를 세운다. 남자를 골랐으면 남자, 여자를 골랐으면 여자로 나온다 */
const ROOKIE = {walk: ["hall", "walking", ""], say_rookie: ["plain", "", "?"], say_rookie_ok: ["plain", "", "!"]};
const scenePic = (k, alt = "") => {
  const me = myAvatar() || PICK_DEFAULT, r = ROOKIE[k];      // 아직 캐릭터를 고르지 않았으면 기본 캐릭터
  if (!me || !r) return pic(k, alt);
  return h("span.me-shot" + (r[1] ? "." + r[1] : ""), {role: "img", "aria-label": alt || "나", style: {backgroundImage: `url(${ART(r[0])})`}},
    h("span.me-fig", {}, avatarNode(me)), r[2] && h("b.me-mark", {"aria-hidden": "true"}, r[2]));
};
const pct = ([x, y, w, t]) => ({left: x + "%", top: y + "%", width: w + "%", height: t + "%"});

class ApiError extends Error { constructor(status, message, data) { super(message); this.status = status; this.data = data; } }
/* quiet: 화면이 저절로 묻는 요청. 로그인을 이어 가게 하지 않고, 로그인이 끝나도 창을 띄우지 않는다 */
async function api(method, path, body, quiet = false, limit = 0) {
  for (let again = false; ; again = true) {
    let r;
    try {
      r = await fetch(path, {method, headers: {"X-CSRF": ME?.csrf || "", ...(quiet && {"X-Quiet": "1"}), ...(body && {"Content-Type": "application/json"})}, body: body && JSON.stringify(body), signal: limit ? AbortSignal.timeout(limit) : undefined});
    } catch { throw new ApiError(0, "서버에 연결할 수 없습니다. 방금 작업이 저장되지 않았을 수 있으니 연결 확인 후 다시 시도하세요."); }
    const data = await r.json().catch(() => ({}));
    if (r.ok) return data;
    if (!quiet && !again && (r.status === 401 || data.code === "stale")) {
      if (!ME) location.assign("/login");
      else {
        const csrf = await recover(ME.id);
        if (csrf) { ME.csrf = csrf; continue; }
        toast("로그인이 만료되어 저장되지 않았습니다. 작성 중인 내용은 이 화면에 남아 있습니다.");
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
    if (location.hash && ME && !PREVIEW && !layers.length) resume(); return;
  }
  if (layers.length) do layers.pop()(); while (layers.length > n);
  else if (n) history.go(-n - 1);                 // 닫을 것이 없으면 남은 기록을 건너뛰고 앞 페이지로 나간다
});
const outside = () => BASE === "company" ? world() : home();      // 겹친 전체 화면(게임, 퀴즈, 캐릭터 꾸미기)을 닫고 떠나온 곳(홈이나 회사)으로 간다
const address = path => history.replaceState(history.state, "", path);
/* 게시판에 쓰던 글. 창을 닫거나 뒤로 가도 이 화면을 떠나기 전까지 남는다 */
const drafts = {};
/* 자동차 로딩 화면. 그림은 drive.html 에 있다. 교육 안에서 기계실로 갈 때만 쓴다(첫 접속과 홈에서는 쓰지 않는다) */
const DRIVE = document.querySelector("#drive").content.querySelector(".drive"), pause = ms => new Promise(ok => setTimeout(ok, calm ? 0 : ms));
const drive = (text, node = document.importNode(DRIVE, true)) => { node.querySelector(".say-where").textContent = text; node.querySelector(".who").replaceChildren(h("img", {src: avatarUrl(myAvatar() || PICK_DEFAULT, "front"), alt: ""})); return node; };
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
  app.replaceChildren(node); scrollTo(0, 0); chatIcon(node); drawNews();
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
const whenIt = L => L?.length > 0 && h("p.whenit", {}, h("b", {}, "적용 상황"), " ", nears(L));
/* 사람이 고칠 수 있는 글을 문장마다 때와 함께. 때는 서버(app/told.py)가 매뉴얼의 제목에서 붙인다. above: 바로 위에 이미 보인 때는 되풀이하지 않는다 */
const timed = (L, above = []) => L.map(x => [x.skipped && h("small.skip", {}, x.skipped), whenIt((x.when || []).filter(w => !above.includes(w))), h("p", {}, x.text)]);
/* 찾기에서 절의 제목에 없는 매뉴얼 전체의 제목. 다른 이름으로 등록한 매뉴얼의 때가 여기에만 있을 수 있다 */
const bookOf = x => x.book && !`${x.head || ""} ${x.when || ""} ${x.title || ""}`.includes(x.book) && h("p.whenit", {}, h("b", {}, "전체 제목"), " ", x.book);
/* above: 같은 화면에 이미 보인 때. 때와 절 이름이 같은 말이면 한 번만 적는다 */
const proof = (title, s, above = []) => h("blockquote", {}, whenIt(s.when.filter(w => !above.includes(w))), s.lead && h("p.note", {}, s.lead), s.rows ? timed(s.rows) : h("p", {}, s.text), h("cite", {}, `${title} v${s.version}${[...s.when, ...above].some(w => w.includes(s.section.replace(/^[\d.\s-]+/, ""))) ? "" : `, ${s.section}`}${s.page ? `, ${s.page}쪽` : ""}`));

/* ---- 내 캐릭터: 직접 꾸미는 모습 ----
   그림은 SVG 글로 만든다(data: 주소라 CSP 를 지킨다). 고를 수 있는 값은 서버의 accounts.AVATAR 와 같다 */
const AV = {
  skin: ["#ffe0c7", "#f6c9a1", "#e2a979", "#b97c50", "#865636"],
  hairColor: ["#1f1b24", "#4b2e1e", "#8a5a2b", "#d0a050", "#9ea4ae"], hairColorName: ["검정", "흑갈색", "갈색", "금발", "은회색"],
  top: ["#2b44c0", "#2f7d5b", "#c3392b", "#f0a23a", "#6b4fa0", "#ece6d8"], topName: ["파랑", "초록", "빨강", "주황", "보라", "흰색"],
  hair: {m: ["짧은 머리", "삐죽 머리", "옆 가르마", "까까머리"], f: ["단발", "긴 생머리", "포니테일", "올림머리"]},
};
const AV_DEFAULT = {g: "m", skin: 1, hair: 0, hairColor: 0, top: 0, vest: true, helmet: false, glasses: false};
const myAvatar = () => ME.avatar || null;
/* 내 캐릭터 그림. NPC 그림체(굵은 외곽선, 면으로 나눈 그림자, 큰 눈)에 맞춰 코드로 그린다.
   정면(서 있을 때)과 옆모습(걸을 때) 두 장. 모두 viewBox 20 10 160 366 에 맞춘다 */
const AVK = {ink: "#15131f", pants: "#2a2c40", pantsD: "#1d1f2e", boot: "#4a3426", bootD: "#33231a", sole: "#d9c7a7", cap: "#8a6a4a"};
const avShade = (hex, k) => "#" + hex.slice(1).match(/../g).map(x => Math.max(0, Math.min(255, Math.round(parseInt(x, 16) * k))).toString(16).padStart(2, "0")).join("");
const avMirror = d => d.replace(/(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)/g, (_, x, y) => `${200 - +x} ${y}`);
function avatarSvg(a, part = "full") {
  const {ink} = AVK, skin = AV.skin[a.skin], skinD = avShade(skin, .84), hc = AV.hairColor[a.hairColor], hcL = avShade(hc, 1.6), top = AV.top[a.top], topD = avShade(top, .72), topL = avShade(top, 1.18), f = a.g === "f";
  const S = (w = 3.5) => `stroke="${ink}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"`;
  /* 머리카락: back 은 얼굴 뒤, front 는 얼굴 위 */
  const back = f ? [
    `<path d="M58 106 Q50 28 100 20 Q150 28 142 106 Q132 113 124 104 L124 70 Q100 58 76 70 L76 104 Q68 113 58 106Z" fill="${hc}" ${S()}/>`,
    `<path d="M56 212 Q40 40 100 20 Q160 40 144 212 Q122 222 100 216 Q78 222 56 212Z" fill="${hc}" ${S()}/><path d="M66 120 Q64 170 70 206 M134 120 Q136 170 130 206" fill="none" stroke="${avShade(hc, .7)}" stroke-width="3"/>`,
    `<g ${S()}><path d="M126 38 Q172 48 162 120 Q156 152 140 166 Q150 116 128 70Z" fill="${hc}"/><path d="M142 70 Q156 96 150 130" fill="none" stroke="${avShade(hc, .7)}" stroke-width="3"/><circle cx="130" cy="42" r="7" fill="#e8584a"/></g>`,
    `<g ${S()}><circle cx="100" cy="14" r="16" fill="${hc}"/><path d="M90 10 Q100 4 110 10" fill="none" stroke="${hcL}" stroke-opacity=".5" stroke-width="3"/><rect x="88" y="25" width="24" height="7" rx="3.5" fill="#e8584a"/></g>`][a.hair] : "";
  const front = (f
    ? `<path d="M62 76 Q56 22 100 18 Q144 22 138 76 Q134 54 122 46 Q114 58 98 54 Q84 62 72 54 Q64 62 62 76Z" fill="${hc}" ${S()}/>` + (a.hair < 2 ? `<path d="M62 74 Q58 98 66 108 L70 72Z M138 74 Q142 98 134 108 L130 72Z" fill="${hc}" ${S(3)}/>` : "")
    : [`<path d="M62 72 Q56 22 100 18 Q144 22 138 72 L134 60 L128 50 L122 60 L114 48 L106 58 L100 46 L92 58 L84 48 L78 60 L72 50 L66 60Z" fill="${hc}" ${S()}/>`,
       `<path d="M62 72 L58 44 L70 46 L68 24 L84 34 L92 12 L104 30 L116 14 L120 34 L136 26 L134 46 L142 46 L138 72 L132 58 L122 52 L112 60 L100 50 L88 60 L78 52 L68 58Z" fill="${hc}" ${S()}/>`,
       `<path d="M62 74 Q54 22 98 18 Q148 16 140 74 L136 56 Q128 40 108 42 Q92 46 82 56 Q72 64 66 62Z" fill="${hc}" ${S()}/><path d="M108 20 Q104 32 108 42" fill="none" stroke="${ink}" stroke-width="2.5"/>`,
       `<path d="M64 64 Q62 26 100 24 Q138 26 136 64 Q130 44 100 42 Q70 44 64 64Z" fill="${hc}" ${S()}/>`][a.hair])
    + (a.helmet ? "" : `<path d="M80 28 Q100 21 122 28" fill="none" stroke="${hcL}" stroke-opacity=".55" stroke-width="5" stroke-linecap="round"/>`);
  const helmet = a.helmet ? `<g ${S()}><path d="M58 58 Q58 12 100 12 Q142 12 142 58Z" fill="#fbfaf5"/></g><path d="M120 16 Q140 26 141 56 L128 56 Q128 30 116 18Z" fill="#e3dfd3"/>
    <path d="M100 12 L100 56" fill="none" ${S(3)}/><path d="M78 18 Q90 30 90 56 M122 18 Q110 30 110 56" fill="none" stroke="#f0a23a" stroke-width="5"/><path d="M66 40 Q72 24 86 16" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round"/>
    <path d="M46 54 Q100 44 154 54 L154 63 Q100 55 46 63Z" fill="#fbfaf5" ${S()}/>` : "";
  const eye = (x, flip) => `<ellipse cx="${x}" cy="70" rx="7.5" ry="8.5" fill="#fff" stroke="${ink}" stroke-width="2.4"/><ellipse cx="${x + flip}" cy="71" rx="5" ry="6.6" fill="#3b2416"/><ellipse cx="${x + flip * 1.2}" cy="71.6" rx="2.6" ry="3.4" fill="#0f0a07"/>
    <circle cx="${x + flip + 2}" cy="68.2" r="2" fill="#fff"/><circle cx="${x + flip - 1.6}" cy="74" r="1" fill="#fff"/>`;
  const face = `<g ${S()}><ellipse cx="64" cy="72" rx="6.5" ry="9.5" fill="${skin}"/><ellipse cx="136" cy="72" rx="6.5" ry="9.5" fill="${skin}"/>
      <path d="M66 64 Q66 26 100 26 Q134 26 134 64 Q134 86 124 96 Q113 107 100 107 Q87 107 76 96 Q66 86 66 64Z" fill="${skin}"/></g>
    <path d="M62 70 Q65 72 63 77 M138 70 Q135 72 137 77" fill="none" stroke="${skinD}" stroke-width="2.4" stroke-linecap="round"/>
    <path d="M68 72 Q68 88 78 98 Q88 106 100 106 Q86 101 78 91 Q72 83 71 72Z" fill="${skinD}" opacity=".55"/><path d="M70 54 Q100 45 130 54 L130 58 Q100 50 70 58Z" fill="${skinD}" opacity=".35"/>
    <g class="blink">${eye(86, 1)}${eye(114, 1)}</g>
    <path d="M77.5 65.5 Q86 59.5 95 64.5 M104.5 64.5 Q114 59.5 122.5 65.5" fill="none" stroke="${ink}" stroke-width="3.6" stroke-linecap="round"/>
    ${f ? `<path d="M77.5 65.5 L73 62 M78.5 63.8 L75.5 59.6 M122.5 65.5 L127 62 M121.5 63.8 L124.5 59.6" stroke="${ink}" stroke-width="2.2" stroke-linecap="round"/>` : ""}
    <path d="M76 55.5 Q86 50.5 95 54.5 M105 54.5 Q114 50.5 124 55.5" fill="none" stroke="${a.helmet ? ink : avShade(hc, .8)}" stroke-width="${f ? 3.2 : 4.4}" stroke-linecap="round"/>
    <path d="M100.5 77 Q103 81.5 99.5 83" fill="none" stroke="${skinD}" stroke-width="2.4" stroke-linecap="round"/>
    <ellipse cx="79" cy="83" rx="6" ry="3.2" fill="#f28b82" opacity=".55"/><ellipse cx="121" cy="83" rx="6" ry="3.2" fill="#f28b82" opacity=".55"/>
    <path d="M91 90 Q100 99 109 90 Q100 93 91 90Z" fill="${f ? "#c0403a" : "#7a2622"}" ${S(2.4)}/><path d="M93 90.6 Q100 92.8 107 90.6 L106.2 92 Q100 94 93.8 92Z" fill="#fff"/>
    ${a.glasses ? `<g fill="#ffffff22" stroke="${ink}" stroke-width="3"><rect x="75.5" y="61" width="21" height="18" rx="6.5"/><rect x="103.5" y="61" width="21" height="18" rx="6.5"/><path d="M96.5 69 Q100 66.5 103.5 69 M75.5 68 L66 66 M124.5 68 L134 66" fill="none"/></g>` : ""}`;
  const longBack = f && a.hair === 1;
  const head = `<g class="av-head">${longBack ? "" : back}${face}${front}${helmet}</g>`;
  if (part === "face") return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="50 6 100 104">${longBack ? back : ""}${head}</svg>`;
  /* 몸: 팔(뒤) → 몸통 → 조끼 → 허리 / 다리는 따로 움직인다 */
  const armL = `M76 124 Q56 122 52 146 L47 204 Q55 211 64 206 L68 154 L78 140Z`;
  const arm = (side, d) => `<g class="av-arm av-arm-${side}"><path d="${d}" fill="${top}" ${S()}/>
    <path d="${side === "l" ? "M58 150 L54 200" : avMirror("M58 150 L54 200")}" stroke="${topD}" stroke-width="4" opacity=".6" stroke-linecap="round"/>
    <path d="${side === "l" ? "M46 198 L64 200 L63.5 208 Q55 212 46.5 207Z" : avMirror("M46 198 L64 200 L63.5 208 Q55 212 46.5 207Z")}" fill="${topD}" ${S(3)}/>
    <path d="${side === "l" ? "M47 207 Q43 227 54 231 Q65 231 64 214 L63.6 207Z" : avMirror("M47 207 Q43 227 54 231 Q65 231 64 214 L63.6 207Z")}" fill="${skin}" ${S(3)}/>
    <path d="${side === "l" ? "M63.6 212 Q70 214 66 223 M52 222 L52 229 M57 222 L57.5 230" : avMirror("M63.6 212 Q70 214 66 223 M52 222 L52 229 M57 222 L57.5 230")}" fill="none" stroke="${ink}" stroke-width="2.2" stroke-linecap="round"/></g>`;
  const legL = `M68 244 L98 244 L96 342 L72 342Z`, bootL = `M66 334 L98 334 L100 354 Q102 370 92 372 L62 372 Q57 360 64 348Z`, toeL = `M61 358 Q58 371 68 372 L82 372 Q84 362 78 357Z`;
  const leg = (side) => { const m = side === "l" ? (d => d) : avMirror;
    return `<g class="av-leg av-leg-${side}"><path d="${m(legL)}" fill="${AVK.pants}" ${S()}/><path d="${m("M90 250 L88 340")}" stroke="${AVK.pantsD}" stroke-width="5" opacity=".7"/>
      <path d="${m("M71 274 L83 274 L83 294 L71 294Z")}" fill="${AVK.pantsD}" ${S(2.4)}/><path d="${m("M74 312 Q84 316 94 312")}" fill="none" stroke="${AVK.pantsD}" stroke-width="2.5"/>
      <path d="${m(bootL)}" fill="${AVK.boot}" ${S()}/><path d="${m(toeL)}" fill="${AVK.cap}" ${S(2.6)}/><path d="${m("M59 367 L101 367")}" stroke="${AVK.sole}" stroke-width="3.4"/>
      <path d="${m("M78 340 L90 344 M78 346 L90 350")}" stroke="${AVK.sole}" stroke-width="2.2" stroke-linecap="round"/></g>`; };
  const vest = a.vest ? `<g ${S()}><path d="M72 121 L92 119 L95 231 L66 231 L66 150 Q66 128 72 121Z" fill="#f9c51c"/><path d="${avMirror("M72 121 L92 119 L95 231 L66 231 L66 150 Q66 128 72 121Z")}" fill="#f9c51c"/></g>
    <path d="M124 124 Q133 130 133 150 L134 231 L122 231 L122 150Z" fill="#d9a514" opacity=".8"/>
    <g fill="#dfe6ee" stroke="${ink}" stroke-width="2.2"><rect x="66" y="176" width="29" height="9"/><rect x="105" y="176" width="29" height="9"/><rect x="66" y="204" width="29" height="9"/><rect x="105" y="204" width="29" height="9"/></g>` : "";
  const torso = `<g ${S()}><rect x="91" y="100" width="18" height="24" rx="5" fill="${skin}"/></g><path d="M91 104 Q100 113 109 104 L109 112 Q100 118 91 112Z" fill="${skinD}"/>
    <path d="M72 120 Q100 112 128 120 Q138 126 136 150 L134 234 L66 234 L64 150 Q62 126 72 120Z" fill="${top}" ${S()}/>
    <path d="M126 124 Q136 130 134 150 L133 233 L122 233 L124 150Z" fill="${topD}" opacity=".55"/>
    <g ${S(3)}><path d="M86 115 L100 132 L93 141 L80 121Z" fill="${topL}"/><path d="${avMirror("M86 115 L100 132 L93 141 L80 121Z")}" fill="${topL}"/></g>
    <path d="M100 132 L100 230" stroke="${ink}" stroke-width="2.4"/><rect x="97.5" y="140" width="5" height="9" rx="1.5" fill="#c9ccd6" ${S(1.6)}/>
    ${a.vest ? "" : `<g fill="${topD}" ${S(2.4)}><path d="M75 150 L93 150 L93 166 L75 166Z"/><path d="M107 150 L125 150 L125 166 L107 166Z"/></g><path d="M74 204 Q82 208 92 203 M108 203 Q118 208 126 204" fill="none" stroke="${topD}" stroke-width="2.6"/>`}`;
  const waist = `<path d="M66 232 L134 232 L132 254 Q100 260 68 254Z" fill="${AVK.pants}" ${S()}/><rect x="65" y="227" width="70" height="10" rx="3" fill="#3b2a20" ${S(2.6)}/><rect x="93" y="226" width="14" height="12" rx="2" fill="${AVK.sole}" ${S(2.4)}/>`;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="20 10 160 366" class="av"><ellipse cx="100" cy="373" rx="48" ry="7" fill="${ink}" opacity=".18"/>
    ${leg("l")}${leg("r")}<g class="av-upper">${longBack ? back : ""}${arm("l", armL)}${arm("r", avMirror(armL))}${torso}${vest}${waist}${head}</g></svg>`;
}
/* 옆모습(오른쪽을 본다). 왼쪽으로 갈 때는 화면이 좌우로 뒤집는다 */
function avatarSide(a) {
  const {ink} = AVK, skin = AV.skin[a.skin], skinD = avShade(skin, .84), hc = AV.hairColor[a.hairColor], hcL = avShade(hc, 1.6), top = AV.top[a.top], topD = avShade(top, .72), topL = avShade(top, 1.18), f = a.g === "f";
  const S = (w = 3.5) => `stroke="${ink}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"`;
  const back = f ? [
    `<path d="M62 104 Q48 40 80 26 L88 92 Q90 104 98 108 Q80 116 62 104Z" fill="${hc}" ${S()}/>`,
    `<path d="M58 214 Q40 70 82 26 L96 96 Q90 170 104 214 Q80 222 58 214Z" fill="${hc}" ${S()}/>`,
    `<g ${S()}><path d="M72 44 Q32 54 38 120 Q42 150 54 164 Q50 114 74 76Z" fill="${hc}"/><circle cx="70" cy="46" r="7" fill="#e8584a"/></g>`,
    `<g ${S()}><circle cx="80" cy="18" r="16" fill="${hc}"/><rect x="72" y="30" width="18" height="7" rx="3.5" fill="#e8584a" transform="rotate(-18 81 33)"/></g>`][a.hair] : "";
  const front = (f ? `<path d="M66 82 Q56 22 104 18 Q146 20 140 66 Q132 46 116 44 Q108 58 94 56 Q84 60 78 72 Q70 74 66 82Z" fill="${hc}" ${S()}/>`
    : [`<path d="M66 80 Q56 22 104 18 Q144 20 140 58 L134 50 L128 58 L120 46 L112 56 L104 46 Q100 58 94 60 Q86 58 82 66 Q72 68 66 80Z" fill="${hc}" ${S()}/>`,
       `<path d="M66 78 L60 52 L72 52 L68 30 L86 38 L94 14 L106 32 L120 16 L124 36 L140 32 L140 58 L130 52 L118 58 L104 50 Q98 62 86 64 Q74 66 66 78Z" fill="${hc}" ${S()}/>`,
       `<path d="M66 82 Q54 22 102 16 Q150 16 142 62 Q134 40 112 42 Q94 48 84 62 Q74 68 66 82Z" fill="${hc}" ${S()}/>`,
       `<path d="M68 70 Q64 26 104 24 Q140 26 138 56 Q128 44 104 42 Q80 46 68 70Z" fill="${hc}" ${S()}/>`][a.hair])
    + (a.helmet ? "" : `<path d="M88 26 Q106 20 124 27" fill="none" stroke="${hcL}" stroke-opacity=".55" stroke-width="5" stroke-linecap="round"/>`);
  const helmet = a.helmet ? `<g ${S()}><path d="M60 60 Q60 12 104 12 Q146 12 146 58Z" fill="#fbfaf5"/></g><path d="M74 20 Q66 30 64 56 L76 56 Q76 32 86 18Z" fill="#e3dfd3"/>
    <path d="M86 16 Q96 30 96 58" fill="none" stroke="#f0a23a" stroke-width="5"/><path d="M118 18 Q136 28 140 46" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round"/>
    <path d="M56 56 L160 54 Q164 64 152 64 L58 64 Q52 60 56 56Z" fill="#fbfaf5" ${S()}/>` : "";
  const face = `<g ${S()}><path d="M68 64 Q68 26 104 26 Q134 26 136 58 L137 64 Q146 72 137 79 L136 84 Q134 98 121 104 Q106 110 92 104 Q74 97 70 84Z" fill="${skin}"/></g>
    <path d="M71 76 Q72 92 84 101 Q94 107 106 107 Q90 101 82 92 Q75 84 74 76Z" fill="${skinD}" opacity=".55"/>
    <g ${S()}><ellipse cx="90" cy="72" rx="6" ry="8.5" fill="${skin}"/></g><path d="M88.5 68 Q93 71 89 76" fill="none" stroke="${skinD}" stroke-width="2.4" stroke-linecap="round"/>
    <g class="blink"><path d="M116 70 Q116 61.5 122 61.5 Q127 62 127 70 Q127 78.5 121.5 78.5 Q116 78 116 70Z" fill="#fff" stroke="${ink}" stroke-width="2.2"/><ellipse cx="123.4" cy="71" rx="3.6" ry="5.8" fill="#3b2416"/><ellipse cx="124" cy="71.6" rx="1.8" ry="3" fill="#0f0a07"/><circle cx="125" cy="68.4" r="1.6" fill="#fff"/></g>
    <path d="M115 64.5 Q121 59 128 63" fill="none" stroke="${ink}" stroke-width="3.4" stroke-linecap="round"/>
    ${f ? `<path d="M127.5 63.5 L131.5 60 M126 62 L128.5 57.6" stroke="${ink}" stroke-width="2.2" stroke-linecap="round"/>` : ""}
    <path d="M113 54.5 Q121 50 130 54" fill="none" stroke="${a.helmet ? ink : avShade(hc, .8)}" stroke-width="${f ? 3.2 : 4.4}" stroke-linecap="round"/>
    <ellipse cx="113" cy="82" rx="5.5" ry="3" fill="#f28b82" opacity=".55"/>
    <path d="M115 90 Q121.5 96 128 89.5 Q121.5 92 115 90Z" fill="${f ? "#c0403a" : "#7a2622"}" ${S(2.2)}/>
    ${a.glasses ? `<g fill="#ffffff22" stroke="${ink}" stroke-width="3"><rect x="113" y="61" width="19" height="18" rx="6.5"/><path d="M113 68 L93 67" fill="none"/></g>` : ""}`;
  const longBack = f && a.hair === 1;
  const head = `<g class="av-head">${longBack ? "" : back}${face}${front}${helmet}</g>`;
  const arm = (side, color, shade, hand) => `<g class="av-arm av-arm-${side}"><path d="M90 124 Q85 168 89 206 L111 206 Q114 168 113 126 Q102 118 90 124Z" fill="${color}" ${S()}/>
    <path d="M105 134 L106 198" stroke="${shade}" stroke-width="4" opacity=".6" stroke-linecap="round"/><path d="M88 198 L112 198 L111.5 208 L88.5 208Z" fill="${shade}" ${S(3)}/>
    <path d="M89 207 Q86 228 99 231 Q112 229 111 207Z" fill="${hand}" ${S(3)}/><path d="M104 216 Q111 219 107 226" fill="none" stroke="${ink}" stroke-width="2.2" stroke-linecap="round"/></g>`;
  const leg = (side, pants, boot) => `<g class="av-leg av-leg-${side}"><path d="M87 244 L115 244 L113 342 L89 342Z" fill="${pants}" ${S()}/><path d="M94 276 L108 276 L108 296 L94 296Z" fill="${AVK.pantsD}" ${S(2.4)}/>
    <path d="M85 334 L114 334 Q118 348 130 354 Q140 360 136 372 L83 372 Q80 356 85 334Z" fill="${boot}" ${S()}/><path d="M118 352 Q134 356 137 366 L137 372 L118 372 Q114 362 118 352Z" fill="${AVK.cap}" ${S(2.6)}/>
    <path d="M81 367 L138 367" stroke="${AVK.sole}" stroke-width="3.4"/><path d="M104 340 L112 346 M100 346 L110 352" stroke="${AVK.sole}" stroke-width="2.2" stroke-linecap="round"/></g>`;
  const vest = a.vest ? `<g ${S()}><path d="M84 120 L124 122 Q130 140 129 232 L76 232 Q76 160 84 120Z" fill="#f9c51c"/></g><path d="M118 124 Q126 140 125 232 L129 232 Q130 140 124 122Z" fill="#d9a514"/>
    <g fill="#dfe6ee" stroke="${ink}" stroke-width="2.2"><rect x="77" y="176" width="51" height="9"/><rect x="77" y="204" width="51" height="9"/></g>` : "";
  const torso = `<g ${S()}><rect x="92" y="100" width="18" height="24" rx="5" fill="${skin}"/></g><path d="M92 104 Q102 112 110 106 L110 112 Q100 118 92 112Z" fill="${skinD}"/>
    <path d="M80 120 Q104 113 124 121 Q131 140 129 234 L76 234 Q74 150 80 120Z" fill="${top}" ${S()}/><path d="M80 124 Q76 150 78 233 L88 233 Q86 150 90 122Z" fill="${topD}" opacity=".5"/>
    <path d="M110 116 L122 132 L127 122Z" fill="${topL}" ${S(3)}/><path d="M125 132 L127 230" stroke="${ink}" stroke-width="2.4"/>`;
  const waist = `<path d="M76 232 L130 232 L128 254 Q102 260 78 254Z" fill="${AVK.pants}" ${S()}/><rect x="75" y="227" width="56" height="10" rx="3" fill="#3b2a20" ${S(2.6)}/><rect x="117" y="226" width="12" height="12" rx="2" fill="${AVK.sole}" ${S(2.4)}/>`;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="20 10 160 366" class="av side"><ellipse cx="104" cy="373" rx="42" ry="7" fill="${ink}" opacity=".18"/>
    ${leg("l", AVK.pantsD, AVK.bootD)}${leg("r", AVK.pants, AVK.boot)}
    <g class="av-upper">${longBack ? back : ""}${arm("l", topD, avShade(top, .55), skinD)}${torso}${vest}${waist}${arm("r", top, topD, skin)}${head}</g></svg>`;
}
/* 움직이는 캐릭터: 정면(서 있을 때)과 옆모습(걸을 때)을 함께 넣고, 걸을 때 옆모습으로 바꾼다.
   다리·팔·눈을 CSS 로 움직이려면 그림을 문서 안에 넣어야 한다. 글은 고정된 값으로만 만든 것이다 */
function avatarNode(a, cls = "") {
  if (a.p || a.h) {      // 그림 캐릭터 한 장. 옷은 회색 명암만 남긴 그림 위에 고른 색을 곱해서 칠한다
    a = mePic(a); const [tc, bc] = tints(a), who = a.b;
    if (JOBS.has(who)) return h("span.duo.mepic" + (cls ? "." + cls.split(" ").join(".") : ""), {"aria-hidden": "true"}, h("span.pose.front", {}, h("img", {src: ART(`me_${who}_front`), alt: ""})), h("span.side.strip", {style: {aspectRatio: STRIDE[who], backgroundImage: `url(${ART(`me_${who}_walk`)})`}}));
    const pose = (k, c) => h("span.pose." + c, {}, h("img", {src: ART(`me_${who}_${k}`), alt: ""}),
      [["top", tc], ["bot", bc]].map(([part, color]) => { const u = `url(${ART(`me_${who}_${k}_${part}`)})`; return h("span.tint", {style: {backgroundColor: color, maskImage: u, webkitMaskImage: u}}); }));
    return h("span.duo.mepic" + (cls ? "." + cls.split(" ").join(".") : ""), {"aria-hidden": "true"}, pose("front", "front"), pose("walk1", "side.s1"), pose("walk2", "side.s2"));
  }
  const parse = text => document.importNode(new DOMParser().parseFromString(text, "image/svg+xml").documentElement, true);
  const box = h("span.duo" + (cls ? "." + cls.split(" ").join(".") : ""), {"aria-hidden": "true"}, parse(avatarSvg(a)), parse(avatarSide(a)));
  box.firstChild.classList.add("front"); return box;
}
const avatarUrl = (a, part) => a.p || a.h ? ART(`me_${mePic(a).b}_${part === "face" ? "face" : "front"}`) : "data:image/svg+xml;charset=utf-8," + encodeURIComponent(avatarSvg(a, part));
/* 얼굴 그림: 고른 캐릭터가 있으면 그것, 없으면 기본 캐릭터 */
const myFace = (cls = "img") => h(cls, {src: avatarUrl(myAvatar() || PICK_DEFAULT, "face"), alt: ""});

/* 그림으로 그린 캐릭터. 예전 f2, f3 의 파일은 app/static/art/me_<번호>_front·walk1·walk2(+_top·_bot 옷 자리)·face.webp
   작업복·바지 색은 번호로 저장한다. 0은 그림의 원래 색 */
/* 그림 캐릭터는 머리 8가지와 옷 8가지를 마음대로 짝짓는다. 옛 기록 {p}는 같은 사람의 머리와 옷으로 본다 */
const BODIES = [["m5", "정장"], ["m6", "정비사"], ["m7", "현장 작업자"], ["m8", "배송 기사"], ["f5", "사무직"], ["f6", "정비사"], ["f7", "현장 작업자"], ["f8", "배송 기사"]];      // 고를 수 있는 캐릭터. 예전 캐릭터 가운데 쓰는 사람이 있는 f2, f3 만 그림이 남아 있다
const JOBS = new Set(["m5", "m6", "m7", "m8", "f5", "f6", "f7", "f8"]);      // 직업 캐릭터: 옷 색은 그림 그대로 쓰고, 걷기는 여덟 장이 이어진 _walk 한 줄 그림이다
const STRIDE = {m5: 0.5455, m6: 0.5591, m7: 0.5818, m8: 0.6273, f5: 0.4977, f6: 0.6659, f7: 0.6636, f8: 0.6636};      // 걷기 그림 한 칸의 가로÷세로
const PICK_COLOR = {f2: ["#3e6fae", "#2c364e"], f3: ["#f8f5f3", "#363236"],
  m5: ["#3b383f", "#37343b"], m6: ["#35323a", "#56627e"], m7: ["#c9bfb2", "#453c40"], m8: ["#2f4fc0", "#3a383f"], f5: ["#fbf9fb", "#35313a"], f6: ["#474b66", "#474b66"], f7: ["#d3c6b6", "#cdbca9"], f8: ["#2f4fc0", "#3a383f"]};
const TOPS = [[null, "원래 색"], ["#2b4f8f", "남색"], ["#c8413a", "빨강"], ["#e58a2c", "주황"], ["#3f8f4e", "초록"], ["#7a55b0", "보라"], ["#3f86cc", "하늘"], ["#f1eee6", "흰색"], ["#4a4a52", "검정"]];
const BOTS = [[null, "원래 색"], ["#2c3a5e", "남색"], ["#dcc08f", "베이지"], ["#a2a2a8", "회색"], ["#3c3a3e", "검정"], ["#6d7a45", "카키"], ["#41679c", "청바지"], ["#7a5236", "갈색"], ["#2f6a4f", "초록"]];
const mePic = a => (k => ({h: k, b: k, top: a.top || 0, bot: a.bot || 0}))(a.b || a.h || a.p);      // 한 사람 그림을 통째로 쓴다
const tints = a => [TOPS[a.top || 0][0] || PICK_COLOR[a.b][0], BOTS[a.bot || 0][0] || PICK_COLOR[a.b][1]];
const PICK_DEFAULT = {h: "m7", b: "m7", top: 0, bot: 0};
function customize(then) {
  const mine = myAvatar(), had = !!mine, was = mine && (mine.b || mine.h || mine.p), first = JOBS.has(was) ? was : (was || mine?.g || "m")[0] + "7", a = {h: first, b: first, top: 0, bot: 0};
  if (had) layer(outside);
  const big = h(".av-big", {role: "img", "aria-label": "내 캐릭터 미리보기"}), mini = h("img.av-mini", {alt: ""});
  const walkBtn = btn("걸어 보기", () => { const on = big.classList.toggle("walking"); walkBtn.textContent = on ? "멈추기" : "걸어 보기"; });
  const groups = h(".av-opts");
  const radio = (on, label, f, ...kids) => h("button" + (on ? ".on" : ""), {type: "button", role: "radio", "aria-checked": String(on), "aria-label": label, title: label, onclick: () => { f(); draw(); }}, ...kids);
  const draw = () => {
    big.replaceChildren(avatarNode(a)); mini.src = avatarUrl(a, "face");
    groups.replaceChildren(...[["m", "남자"], ["f", "여자"]].map(([g, t]) => h(".av-row", {}, h("b", {}, t), h(".av-hair.av-pick", {role: "radiogroup", "aria-label": t},
        BODIES.filter(([k]) => k[0] === g).map(([k, nm]) => radio(a.b === k, nm, () => { a.h = a.b = k; }, avatarNode({h: k, b: k, top: 0, bot: 0}), h("small", {}, nm)))))));
  };
  const random = () => { const r = n => Math.floor(Math.random() * n); a.h = a.b = BODIES[r(BODIES.length)][0]; draw(); };
  const save = safely(async () => {
    const r = await api("POST", "/api/avatar", {avatar: a}); ME.avatar = r.avatar; ME.character ||= "rookie"; ME.noticed = true;
    if (then !== world && then !== toWorld) toast("캐릭터를 저장했습니다."); (then || outside)();
  });
  show(h("main.avmake", {}, h("header.dash-top", {}, h("button.nav", {type: "button", onclick: () => had ? outside() : home()}, had && BASE === "company" ? "회사로" : "홈으로"), h("h1", {}, had ? "내 캐릭터 꾸미기" : `${ME.name} 씨의 캐릭터를 선택하세요`)),
    h(".av-wrap", {}, h("section.av-stage", {}, big, h(".av-tag", {}, mini, h("div", {}, h("b", {}, ME.name), h("small", {}, ME.department))),
        h(".row", {}, walkBtn, btn("아무거나", random), btn(had ? "저장하기" : "이 모습으로 출근", save, "main"))),
      h("section.av-panel", {}, h("p.hint", {}, "회사 화면과 게시판에 표시됩니다."), groups,
        h("p.note", {}, `게시판에 쓴 글과 답글에는 등록된 이름과 부서(${ME.name}, ${ME.department})가 함께 표시되고, ${ME.retention_days}일간 보관됩니다. 틀린 답이나 접속 기록은 다른 직원에게 보이지 않습니다.`)))));
  draw();
}

/* ---- 홈: 대시보드 ---- */
let BASE = "home";                  // 게임과 퀴즈를 닫으면 돌아갈 곳
const toWorld = () => world(true), goCompany = () => myAvatar() ? world() : customize(toWorld);      // 회사 화면은 저장 알림 대신 안내 말풍선이 맞이한다
const STATUS = {done: ["완료", "다시 하기"], new: ["새 교육", "시작하기"], playing: ["하는 중", "이어서 하기"], between: ["하는 중", "이어서 하기"]};
const svgIcon = d => { const e = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS("http://www.w3.org/2000/svg", "path"); e.setAttribute("viewBox", "0 0 24 24"); e.setAttribute("aria-hidden", "true"); p.setAttribute("d", d); e.append(p); return e; };
const home = safely(async function () {
  BASE = "home"; drop(outside); address("/"); sessionStorage.removeItem("quiz");
  const [w, posts] = await Promise.all([api("GET", "/api/world"), api("GET", "/api/posts").catch(() => [])]);
  const quizzes = [...w.quizzes].sort((a, b) => a.done - b.done);
  const courses = [
    ...w.episodes.map(e => ({...e, kind: "게임", detail: e.place, open: () => episode(e.id)})),
    ...quizzes.map(q => ({...q, kind: "퀴즈", status: q.done ? "done" : "new", detail: `${q.count}문제`, open: () => quiz(q.id)}))
  ].sort((a, b) => (a.status === "done") - (b.status === "done"));
  const next = courses.find(c => c.status !== "done"), done = courses.filter(c => c.status === "done").length;
  const films = w.films.length + w.lounge.length; let filter = "all", all = false;
  const grid = h(".course-list");
  const drawCourses = () => {
    const list = courses.filter(c => filter === "all" || (c.status === "done") === (filter === "done"));
    const visible = all ? list : list.slice(0, 6);
    grid.replaceChildren(...(list.length ? visible.map(c => h("button.course" + (c === next ? ".next" : ""), {type: "button", onclick: c.open},
      c.scene ? h("span.course-pic", {style: {backgroundImage: `url(${ART(c.scene)})`}}) : h("span.course-pic.quiz-pic", {}, svgIcon("M5 5h14v14H5zM8 12l3 3 5-6")),
      h("span.course-kind", {}, c.kind), h("b", {}, c.title), h("small", {}, c.detail),
      h("span.st.s-" + c.status, {}, STATUS[c.status][0], c.total > 1 && c.status !== "done" && ` ${c.cleared || 0}/${c.total}`)))
      : [h("p.none", {}, filter === "done" ? "끝낸 교육이 없습니다." : courses.length ? "남은 교육이 없습니다." : "열린 교육이 없습니다.")]),
      ...(visible.length < list.length ? [h("button.link.rest", {type: "button", onclick: () => { all = true; drawCourses(); grid.querySelectorAll(".course")[visible.length]?.focus(); }}, `${list.length - visible.length}개 더 보기`)] : []));
  };
  const chips = h(".chips", {role: "group", "aria-label": "교육 골라 보기"}, [["all", "전체", courses.length], ["todo", "남은 교육", courses.length - done], ["done", "완료", done]].map(([k, t, n]) => h("button" + (k === filter ? ".on" : ""), {type: "button", "aria-pressed": String(k === filter),
    onclick: e => { filter = k; chips.querySelectorAll("button").forEach(b => { b.classList.toggle("on", b === e.currentTarget); b.setAttribute("aria-pressed", String(b === e.currentTarget)); }); drawCourses(); }}, `${t} ${n}`)));
  drawCourses();
  const books = () => library(w.quizzes), count = n => n ? h("em", {}, n) : "";
  const nav = h("nav.dash-nav", {"aria-label": "메뉴"}, [["현장 둘러보기", goCompany], ["매뉴얼", books], ["게시판", () => board(), w.new_replies], ["개정 소식", mailbox, w.unread], ["쪽지", notes, w.mail], ["휴게실 영상", () => cinema(w.films, w.lounge)], ["내 캐릭터", () => customize(home)]]
    .map(([t, go, n]) => h("button", {type: "button", onclick: go, ...(go === mailbox && {"data-news": "manual"}), ...(go === notes && {"data-news": "mail"})}, t, count(n))));
  const word = h("input", {type: "search", "aria-label": "매뉴얼 검색", placeholder: "궁금한 작업을 검색해 보세요", autocomplete: "off", maxlength: "200"});
  const rows = L => h("ul.recent", {}, L.map(p => h("li", {}, h("button", {type: "button", onclick: () => board({open: p.id})}, h("span", {}, p.title, p.replies > 0 && h("i.re", {}, `[${p.replies}]`)), h("small", {}, when(p.at))))));
  const notices = posts.filter(p => p.category === "notice").slice(0, 6), talk = posts.filter(p => p.category !== "notice").slice(0, 6), more = go => h("button.more-link", {type: "button", onclick: go}, "더보기");
  const mine = (t, n, go) => h("button", {type: "button", onclick: go, ...(go === mailbox && {"data-news": "manual"}), ...(go === notes && {"data-news": "mail"})}, t, h("em", {}, n || 0));
  const completed = () => {
    const control = chips.querySelector("button:last-child");
    control?.click();
    control?.focus();
  };
  show(h("main.dash", {}, h("a.dash-skip", {href: "#training"}, "교육으로 건너뛰기"), h("header.dash-top", {}, h("a.logo.own." + ME.brand.font, {href: "/"}, ...logo(ME.brand)),
      h("form.find", {role: "search", onsubmit: e => { e.preventDefault(); library(w.quizzes, word.value.trim()); }}, word, h("button", {"aria-label": "검색"}, svgIcon("M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 0 0 0-13zM15.5 15.5L21 21"))), h(".end", {}, aidButton())),
    h(".dash-gnb", {}, h("div", {}, nav, ME.staff && h("a", {href: "/studio"}, "운영실"))),
    h(".dash-body", {}, h(".dash-main", {},
      h("section.banner" + (light(ME.brand.banner.back) ? ".lit" : ""), {style: {background: ME.brand.banner.back}}, h("div", {}, h("small", {}, ME.brand.banner.label || (next ? (next.status === "new" ? "새로 열린 교육" : "하던 교육") : "안전 교육")), h("h1", {}, ME.brand.banner.title || (next ? next.title : courses.length ? "열린 교육을 모두 마쳤습니다" : "지금 열린 교육이 없습니다")), next && h("p", {}, ME.brand.banner.title ? `${next.title} · ${next.kind} · ${next.detail}` : `${next.kind} · ${next.detail}`),
        next && h("button", {type: "button", onclick: next.open}, next.status === "new" ? `${next.kind} 시작하기` : STATUS[next.status][1])), h("i", {"aria-hidden": "true", style: {backgroundImage: `url(${ME.brand.banner.home ? `/brand/home?v=${ME.brand.banner.home}` : ART("team")})`, backgroundPosition: `50% ${ME.brand.banner.home_at}%`}})),
      h("section", {id: "training", tabindex: "-1"}, h(".dash-head", {}, h("h2", {}, "교육"), courses.length > 0 && chips), grid,
        w.closed.length > 0 && h("p.note", {}, w.closed.map(c => `‘${c.title}’`).join(", ") + " 교육은 내용이 바뀌어 다시 확인하고 있습니다.")),
      h(".two", {}, h("section", {}, h(".dash-head", {}, h("h2", {}, "공지사항"), more(() => board({category: "notice"}))), notices.length ? rows(notices) : h("p.none", {}, "등록된 공지가 없습니다.")),
        h("section", {}, h(".dash-head", {}, h("h2", {}, "게시판"), more(() => board())), talk.length ? rows(talk) : h("p.none", {}, "아직 글이 없습니다.")))),
      h("aside.dash-side", {}, h("section.my", {}, h(".id", {}, myFace("img"), h("div", {}, h("b", {}, ME.name), h("small", {}, ME.department)), h("form", {method: "post", action: "/logout"}, h("button", {}, "퇴근"))),
          h(".counts", {}, mine("개정 소식", w.unread, mailbox), h("div", {"data-news": "chat"}, "새 대화", h("em", {}, w.chat || 0)), mine("내 글 답글", w.new_replies, () => board({mine: "wrote"})), mine("끝낸 교육", `${done}/${courses.length}`, completed))),
        films > 0 && h("section", {}, h(".dash-head", {}, h("h2", {}, "휴게실 영상"), more(() => cinema(w.films, w.lounge))), h("ul.qz", {}, [...w.lounge, ...w.films].slice(0, 4).map(v => h("li", {}, h("button", {type: "button", onclick: () => cinema(w.films, w.lounge)}, v.title))))))),
    h("footer.dash-foot", {}, h("div", {}, h("b", {}, ME.brand.name), ME.brand.slogan && h("span", {}, ME.brand.slogan), h("span", {}, "화면의 ‘완료’는 안전 교육 이수 증빙이 아닙니다.")))));
});

/* ---- 회사 공간 ---- */
const world = safely(async function (first) {
  BASE = "company"; drop(outside); address("/#company"); sessionStorage.removeItem("quiz");
  const w = await api("GET", "/api/world");
  w.episodes = w.episodes.slice(0, 1);      // 로비에는 첫 교육 현장만 둔다. 다른 교육은 게임 안의 ‘현장 이동’으로 간다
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
  thing(el, lounge + .38, box(110, 325, 335, 610), "개정 소식", mailbox, {count: w.unread});
  thing(el, lounge + .8, box(430, 330, 770, 885), shelf, () => library(w.quizzes));
  thing(el, lounge + 1.14, box(842, 222, 1438, 642), "게시판", () => board(), {count: w.new_replies});
  thing(el, lounge + 1.7, box(1508, 250, 1898, 492), "휴게실 화면", () => cinema(film, w.lounge));
  const total = x; strip.style.width = H(total);

  const say = (who, text, ...more) => talk.replaceChildren(h("span", {}, h("small", {}, NAMES[who]), text), ...more.filter(Boolean));
  const go = next && things.find(t => t.go);
  const visit = label => e => { e.stopPropagation(); const t = things.find(t => t.label === label); walk(t.at, t.act); };
  if (next) say(guide, next.status === "between" ? `앞 현장은 잘 마쳤어. 다음은 ${josa(next.place, "이야/야")}.` : next.status === "playing" ? `${ME.name} 씨, 하던 일 마저 해야지?` : next.opening.line,
    btn(next.status === "between" ? "다음 현장으로 가기" : next.status === "playing" ? "이어서 하기" : "현장으로 가기", e => { e.stopPropagation(); walk(go.at, go.act); }, "main"));
  else say(guide, w.episodes.length ? "오늘 건 다 끝났네. 고생했어!" : w.quizzes.length ? "지금은 열린 현장이 없어. 퀴즈 풀고 있어." : "지금은 열린 현장이 없어. 매뉴얼 먼저 읽어 둬.",
    w.quizzes.length > 0 && btn("퀴즈 고르기", visit(shelf), "main"),
    w.episodes.length ? btn("게시판으로 가기", visit("게시판"), w.quizzes.length ? "" : "main") : !w.quizzes.length && btn("책장으로 가기", visit(shelf), "main"));

  /* 움직임 */
  const own = !!myAvatar(), spr = own ? avatarNode(myAvatar()) : h("img", {src: ART("sprite_" + ME.character), alt: ""}), avatar = h(".avatar" + (own ? ".own" : ""), {}, spr);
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
    const moving = step > 0; if (own) avatar.classList.toggle("walking", moving);
    avatar.style.transform = `translate(${pos * u}px,${own ? 0 : -Math.abs(Math.sin(step)) * 9}px)`;
    spr.style.transform = own ? `translateX(-50%) scaleX(${dir < 0 ? -1 : 1})` : `translateX(-50%) rotate(${Math.sin(step) * 1.6}deg) scaleX(${dir < 0 ? -1 : 1})`;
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
  const more = h("button.more", {type: "button", "aria-label": "메뉴 더 보기", onclick: () => dock.scrollBy({left: dock.clientWidth * .7, behavior: calm ? "auto" : "smooth"})}, "더 보기"), edge = () => { more.hidden = dock.scrollWidth - dock.clientWidth - dock.scrollLeft < 12; };
  dock.addEventListener("scroll", edge, {passive: true});
  show(h("main.world", {}, h("header.hud", {}, h("button.nav.homebtn", {type: "button", onclick: () => home()}, "홈"), myFace("img.me"), h(".who", {}, h("b", {}, ME.name), h("small", {}, ME.department)),
    h("h1.todo", {}, next ? `할 일: ${next.title}${next.total > 1 && next.cleared ? ` (${next.total}곳 가운데 ${next.cleared}곳 마침)` : ""}` : w.episodes.length ? "할 일을 모두 마쳤습니다" : "지금 열린 현장이 없습니다"),
    w.episodes.length > 0 && (d => h(".prog", {title: "끝까지 해 본 현장 수입니다. 이수 증빙이 아닙니다."}, h("small", {}, `현장 ${d}/${w.episodes.length}`), h("span.pbar", {"aria-hidden": "true"}, h("i", {style: {width: `${Math.round(d / w.episodes.length * 100)}%`}}))))(w.episodes.filter(e => e.status === "done").length),
    h(".end", {}, aidButton(), ME.staff && h("a.nav", {href: "/studio"}, "운영실"), h("button.nav", {type: "button", onclick: () => customize(world)}, "내 캐릭터"),
      h("form", {method: "post", action: "/logout"}, h("button.nav", {}, "퇴근")))), view, h(".dockbox", {}, dock, more)));
  edge(); addEventListener("resize", edge);
  document.addEventListener("keydown", key); document.addEventListener("keyup", key);
  const blur = () => held = 0; addEventListener("blur", blur);
  raf = requestAnimationFrame(t => { last = t; cam = Math.min(Math.max(pos * unit() - view.clientWidth * .42, 0), Math.max(total * unit() - view.clientWidth, 0)); frame(t); });
  leave = () => { cancelAnimationFrame(raf); document.removeEventListener("keydown", key); document.removeEventListener("keyup", key); removeEventListener("blur", blur); removeEventListener("resize", edge); };
});

/* 기계실 양옆에 놓는 기계 네 가지. 왼쪽 벽 앞에 선 모습(통로 쪽인 오른쪽 옆면이 보임)으로 그리고, 오른쪽 벽에서는 뒤집어 쓴다 */
const MACHINES = (() => {
  const L = 'stroke="#17161c" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"', T = 'stroke="#17161c" stroke-width="3" stroke-linejoin="round"';
  const lamp = (x, y, c, n = "") => `<circle class="mc-lamp ${n}" cx="${x}" cy="${y}" r="8" fill="${c}" ${T}/>`, gauge = (x, y, r) => `<circle cx="${x}" cy="${y}" r="${r}" fill="#fdfbf2" ${L}/><path class="mc-needle" d="M${x} ${y}V${y - r + 7}" stroke="#d0342c" stroke-width="4" stroke-linecap="round" style="transform-origin:${x}px ${y}px"/>`;
  const box = (x, y, w, t, d, c, side) => `<path d="M${x + w} ${y}l${d} ${d * .5}V${y + t - d * .1}L${x + w} ${y + t}Z" fill="${side}" ${L}/><rect x="${x}" y="${y}" width="${w}" height="${t}" fill="${c}" ${L}/>`;
  return [
    /* 제어반 */ box(20, 60, 200, 330, 46, "#7f97a8", "#566b7a") + `<rect x="36" y="78" width="168" height="78" rx="6" fill="#22313c" ${T}/><path d="M46 132l22-22 20 14 26-34 24 26 20-12 34 16" fill="none" stroke="#57e39a" stroke-width="5" stroke-linejoin="round"/>${lamp(52, 184, "#4ade6a")}${lamp(84, 184, "#ffcf3a", "b")}${lamp(116, 184, "#f0483e", "c")}<rect x="140" y="174" width="62" height="20" rx="4" fill="#f7d13d" ${T}/><path d="M120 214V376" ${T}/><rect x="36" y="212" width="168" height="164" fill="none" ${T}/><path d="M108 284v26M132 284v26" ${L}/><path d="M56 340h36M56 352h36M150 340h36M150 352h36" ${T}/>`,
    /* 탱크 */ `<path d="M56 356v36M184 356v36" ${L}/><path d="M196 96h44v-86" fill="none" stroke="#17161c" stroke-width="30"/><path d="M196 96h44v-86" fill="none" stroke="#4f8fc4" stroke-width="20"/><path d="M30 92Q34 30 120 28Q206 30 210 92V322Q206 366 120 368Q34 366 30 322Z" fill="#c9d3d9" ${L}/><path d="M158 34Q204 44 208 92V322Q204 356 158 364Z" fill="#8b9ba6"/><path d="M52 90V316" stroke="#fff" stroke-width="12" stroke-linecap="round"/><path d="M30 122Q120 146 210 122M30 292Q120 316 210 292" fill="none" ${L}/><path d="M32 196Q120 220 208 196V236Q120 260 32 236Z" fill="#e8772e" ${T}/>${gauge(120, 168, 24)}`,
    /* 펌프와 모터 */ `<path d="M150 214V96h-90V6" fill="none" stroke="#17161c" stroke-width="42"/><path d="M150 214V96h-90V6" fill="none" stroke="#d2483c" stroke-width="31"/><path d="M36 60h48M126 160h48" stroke="#17161c" stroke-width="16"/>${box(14, 350, 220, 40, 30, "#59666f", "#3e4a52")}<rect x="22" y="232" width="118" height="104" rx="16" fill="#3f8f7c" ${L}/><path d="M42 236v96M62 236v96M82 236v96M102 236v96" ${T}/><path d="M36 336v14M126 336v14" ${L}/><circle cx="184" cy="280" r="62" fill="#4aa58f" ${L}/><circle cx="184" cy="280" r="44" fill="#26343c" ${L}/><g class="mc-fan" style="transform-origin:184px 280px"><path d="M184 280q-10-30 6-38q18 8-6 38q30-10 38 6q-8 18-38-6q10 30-6 38q-18-8 6-38q-30 10-38-6q8-18 38 6" fill="#c7d3d9" ${T}/></g><circle cx="184" cy="280" r="8" fill="#f7d13d" ${T}/>`,
    /* 가공 기계 */ box(14, 120, 214, 270, 44, "#e0b23c", "#ab8426") + box(44, 40, 130, 80, 34, "#5e7483", "#43545f") + `<path d="M62 62h94M62 80h94M62 98h94" ${L}/><rect x="34" y="146" width="126" height="104" rx="8" fill="#9fd4e6" ${L}/><path d="M50 232l54-76M76 238l58-80" stroke="#fff" stroke-width="7" stroke-opacity=".7"/>${lamp(192, 160, "#4ade6a", "b")}${lamp(192, 190, "#f0483e", "c")}${gauge(192, 232, 20)}<path d="M14 330h214v26H14z" fill="#1d1c24" ${T}/><path d="M22 354l20-22h20l-20 22zM66 354l20-22h20l-20 22zM110 354l20-22h20l-20 22zM154 354l20-22h20l-20 22z" fill="#f7d13d"/><path d="M50 274h94v36H50z" fill="#c1952c" ${T}/>`
  ].map(g => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 280 396"><ellipse cx="140" cy="388" rx="170" ry="17" fill="#0b1319" opacity=".35"/>${g}</svg>`);
})();
/* 이동 화면: 뒤에서 따라가는 눈으로 본 공장 기계실 통로. 내 캐릭터가 통로 안쪽으로 걸어 들어가고, 양옆에 선 현장·교육·퀴즈 표지판이 멀리서 다가온다. 고른 쪽으로 걸어가 들어간다.
   바닥과 표지판은 CSS 3D 로 세운다. 길이는 모두 길 위의 거리(px)이고 at 은 내 캐릭터가 걸어온 거리다.
   stops: {kind, title, note, pic, here, goal, act}. act 가 없으면 잠긴 곳이다 */
let lost3d = false; const room3d = () => import("/static/room/room3d.js");
/* 표지판이 몇 개로 늘어도 방 하나에는 여섯 개까지만 세운다. 넘치면 구역(방)을 늘리고, 통로 끝 문이 다음 구역으로 이어진다.
   갈래(현장, 다른 교육, 퀴즈)가 섞이지 않게 나누되, 몇 개 안 되는 갈래끼리는 한 방에 모은다 */
const PER = 6;
function zoned(groups) {
  const all = groups.flatMap(([, L]) => L), rooms = []; if (all.length <= PER) return [{name: "기계실", stops: all}];
  for (const [name, L] of groups) for (let i = 0, n = Math.ceil(L.length / PER); i < n; i++) {
    const part = L.slice(i * PER, (i + 1) * PER), last = rooms.at(-1);
    if (n === 1 && last?.whole && last.stops.length + part.length <= PER) { last.name += `, ${name}`; last.stops.push(...part); }
    else rooms.push({name: n > 1 ? `${name} ${i + 1}` : name, stops: part, whole: n === 1});
  }
  return rooms;
}
/* target: 전체 목록에서 고른 다른 구역의 표지판. 방이 열리면 카트가 그 앞까지 달려간다 */
function street(zones, zone = Math.max(zones.findIndex(z => z.stops.some(s => s.goal)), 0), target = null) {
  const stops = zones[zone].stops, next = zones[zone + 1], born = performance.now();
  const GAP = 900, STOP = 380, TILE = 480, SPEED = 700, ACC = 1500, row = i => (i >> 1) * GAP, last = row(stops.length - 1), END = last + 1900, low = -STOP - 200, high = next ? END - 520 : last - STOP + 120;      // END: 통로 끝 철문이 있는 자리
  const start = row(Math.max(stops.findIndex(x => x.goal), 0)) - STOP;
  let at = start - (calm ? 0 : 520), goalAt = start, x = 0, held = 0, chosen = null, raf = 0, prev = 0, v = 0, phase = 0, pace = 0, lean = 0, room = null, wait = !lost3d, gone = false, shape = 0, side = 480, wall = 1100, fit = 1, grow = 1, seen = "";
  const mine = myAvatar() || PICK_DEFAULT, worn = mine.b || mine.h || mine.p ? mePic(mine) : null, car = cart(ME?.brand?.name, ...(worn ? [worn.b, ...tints(worn)] : [PICK_DEFAULT.b])), fig = h("span.wk-fig", {"aria-hidden": "true"}, car.el), me = h(".wk-me", {}, h("i.wk-shade"), fig);      // 고른 캐릭터가 모는 카트(cart.js)
  const boards = stops.map((s, i) => h("button.wk-board" + (s.here ? ".here" : "") + (s.goal ? ".goal" : ""), {type: "button", "aria-disabled": String(!s.act), onclick: () => pick(i), onfocus: () => { if (!chosen) goalAt = row(i) - STOP; }},
    s.pic ? h("span.wk-pic", {style: {backgroundImage: `url(${ART(s.pic)})`}}) : h("span.wk-pic.q", {"aria-hidden": "true"}, "?"),
    h("span.wk-txt", {}, h("small", {}, s.kind), h("b", {}, s.title), h("em", {}, s.note))));
  const sign = next ? next.name : "기계실";
  const things = boards.map((b, i) => ({z: row(i), s: i % 2 ? 1 : -1, el: h(".wk-stop." + (i % 2 ? "right" : "left"), {}, h("i.wk-shade"), h("i.wk-post.a"), h("i.wk-post.b"), h("i.wk-edge"), b)}));
  for (let z = -300, k = 0; z < END - 200; z += 600, k++) for (const s of [-1, 1]) {
    const el = h(".wk-mach" + (s > 0 ? ".flip" : "")); el.append(document.importNode(new DOMParser().parseFromString(MACHINES[(k * 3 + (s > 0 ? 2 : 0) + (k >> 2)) % 4], "image/svg+xml").documentElement, true));
    things.push({z: z + (s > 0 ? 170 : 0), s, mach: true, el});
  }
  for (let z = 60; z < END - 100; z += 960) things.push({z, s: 0, el: h(".wk-beam", {}, h("i.bar"), h("i.duct"), h("i.glow"), h("i.lamp"))});
  things.push({z: END, s: 0, end: true, el: h(".wk-end", {}, h("b", {}, sign), h("i.wk-gate"), h("i.exit"))});
  const ground = h(".wk-ground", {}, h(".wk-floor"), h(".wk-road"), h(".wk-ceil"), h(".wk-wall.l"), h(".wk-wall.r")), world = h(".wk-world", {}, ground, things.map(t => t.el), me);
  const hits = h(".wk-hits"), view = h(".wk-view" + (wait ? ".load" : ""), {tabindex: "-1"}, world, hits, wait && drive(`${zones.length > 1 ? zones[zone].name + " 구역" : "기계실"}으로 가는 중`));
  const hold = (text, label, v) => h("button.nav", {type: "button", "aria-label": label, onpointerdown: () => { if (!chosen) held = v; }, onclick: e => { if (!e.detail && !chosen) goalAt = at + v * GAP; }}, text);
  const d = h("dialog.wk", {"aria-label": "어디로 갈까요?"}, h("header", {}, h("h2", {}, zones.length > 1 ? zones[zone].name : "어디로 갈까요?"), aidButton(), h("button.nav", {type: "button", onclick: () => d.close()}, "닫기")), view,
    h(".wk-bar", {}, hold("▲ 앞으로", "앞으로 가기", 1), hold("▼ 뒤로", "뒤로 가기", -1), h("span", {}, "가려는 곳의 기계를 누르세요." + (next ? " 끝에 있는 문은 다음 구역으로 이어집니다." : "")),
      h(".wk-zone", {}, zones.length > 1 && [h("button.nav", {type: "button", disabled: !zone, onclick: () => move(zone - 1)}, "이전 구역"), h("b", {}, `${zone + 1} / ${zones.length}`), h("button.nav", {type: "button", disabled: !next, onclick: () => move(zone + 1)}, "다음 구역")], h("button.nav.wk-all", {type: "button", onclick: () => listing()}, "전체 목록"))));
  const move = (n, to) => { if (chosen) return; d.close(); drop(up); street(zones, n, to); };
  /* 전체 목록: 구역이 많아도 이름으로 찾아 바로 간다 */
  let sheet = null; const fold = () => { sheet?.remove(); sheet = null; d.querySelector(".wk-all").focus(); };
  const listing = () => {
    if (sheet) return fold();
    const find = h("input", {type: "search", placeholder: "이름으로 찾기", "aria-label": "이름으로 찾기", oninput: () => fill()}), all = h(".all");
    const fill = () => { const w = find.value.trim().toLowerCase(), L = zones.map(z => [z, z.stops.filter(s => !w || `${s.title} ${s.kind}`.toLowerCase().includes(w))]).filter(([, S]) => S.length);
      all.replaceChildren(...(L.length ? L.map(([z, S]) => h("section", {}, h("h3", {}, z.name), S.map(s => h("button", {type: "button", disabled: !s.act, onclick: () => { fold(); if (z === zones[zone]) { target = s; view.focus({preventScroll: true}); } else move(zones.indexOf(z), s); }}, h("b", {}, s.title, h("i", {}, s.kind)), h("small", {}, s.note))))) : [h("p.none", {}, "찾는 곳이 없습니다.")])); };
    fill(); view.append(sheet = h(".wk-list", {}, h("div", {}, find, h("button", {type: "button", onclick: fold}, "닫기")), all)); find.focus();
  };
  d.addEventListener("cancel", e => { if (sheet) { e.preventDefault(); fold(); } });
  const up = () => d.close(), release = () => { if (held) { held = 0; goalAt = at + v * Math.abs(v) / ACC / 2; } };      // 갑자기 서지 않고 몇 발 더 내디딘 뒤 선다
  const pick = i => {
    if (chosen) return; const s = stops[i];
    if (!s.act) return toast(s.here ? "지금 있는 현장입니다." : s.note);
    held = 0; goalAt = row(i) - 170; chosen = {s, side: i % 2 ? 1 : -1, speed: Math.max(150, Math.abs(goalAt - at) / 1.8)}; boards[i].classList.add("chosen");
    if (calm) arrive();
  };
  const arrive = () => { const f = chosen.s.act; d.close(); f(); };
  /* 화면 크기에 맞춰 표지판 너비와 길 너비를 정한다. 좁은 휴대폰에서도 양쪽이 다 보여야 한다 */
  const size = () => {
    const t = Math.min(Math.max((view.clientWidth - 390) / 890, -.1), 1), H = view.clientHeight, wide = 205 + 225 * t; side = 185 + 295 * t; wall = side + wide / 2 + 200 + 220 * t; fit = Math.min(1, Math.max(.62, H / 560)); grow = H / 730 * (.72 + .33 * t);
    for (const [k, v] of Object.entries({"--wide": wide + "px", "--road": (side - wide / 2 - 12) * 2 + "px", "--turn": 12 + 12 * t + "deg", "--g": H * .54 + "px", "--roof": H * .53 + "px", "--wall": wall + "px",  "--tall": Math.min(H * .33, 250) + "px", "--big": 18 + 8 * t + "px"})) view.style.setProperty(k, v);
    seen = "";
  };
  const paint = () => {
    const now = at + "/" + x; if (now === seen) return; seen = now;
    world.style.transform = `translateX(${-x * .55}px)`; ground.style.transform = `translate3d(0,0,${((at % TILE) + TILE) % TILE}px)`; me.style.transform = `translate3d(${x}px,0,0)`;
    for (const t of things) {
      const far = t.z - at, show = far > -620 && far < (t.end ? 3800 : 3600); t.el.style.visibility = show ? "" : "hidden"; if (!show) continue;
      t.el.style.transform = `translate3d(${t.s * (t.mach ? wall - 40 : side)}px,0,${-far}px)${t.s ? ` scale3d(${t.mach ? grow : fit},${t.mach ? grow : fit},${t.mach ? grow : fit})` : ""}`; t.el.style.opacity = Math.min(1, t.end ? (3800 - far) / 300 : (3600 - far) / 900, (far + 620) / 250);
    }
    boards.forEach((b, i) => b.classList.toggle("near", Math.abs(row(i) - at - STOP) < GAP / 2));
  };
  /* 3D 방을 짓는다. 그래픽 장치가 없거나 파일을 못 읽으면 CSS 로 세운 길을 그대로 쓴다 */
  const flat = () => { room?.close(); room = null; wait = false; things.forEach(t => t.el.matches(".wk-stop") && t.el.append(boards[row3(t)])); boards.forEach(b => b.removeAttribute("style")); me.append(fig); fig.removeAttribute("style"); view.classList.remove("gl", "load"); size(); paint(); };
  const row3 = t => things.indexOf(t), ratio = () => view.clientWidth / Math.max(view.clientHeight, 1);
  const build = async () => {
    try {
      const mine = shape = ratio(), made = await Promise.race([room3d().then(m => m.open({view, rows: stops.map((_, i) => row(i)), end: END, start, sign, size: {ratio: mine, small: view.clientHeight < 420}, stops: stops.map(s => ({...s, src: s.pic && ART(s.pic)}))})).then(r => { if (gone || lost3d) r.close(); return r; }), new Promise((_, no) => setTimeout(no, 20000, Error("늦음")))]);
      if (!room) await pause(1000 - (performance.now() - born)); if (gone) return made.close(); room?.close(); room = made; hits.append(...boards); view.append(fig); view.classList.add("gl"); view.classList.remove("load"); wait = false; prev = 0;
      view.querySelector(".wk-gl").addEventListener("webglcontextlost", () => { if (!gone && room === made) flat(); });
    } catch (e) { console.warn("3D 기계실을 열지 못했습니다", e); lost3d = !room; if (!gone && !room) flat(); }
  };
  const show3d = now => { const o = room.draw({at, side: x / side, time: calm ? 0 : now, hot: boards.map(b => b.matches(":hover,:focus-visible,.chosen"))}); [fig.style.left, fig.style.top, fig.style.height] = o.me.map(v => v + "px"); o.boards.forEach((r, i) => { const b = boards[i].style; b.visibility = r ? "" : "hidden"; if (r) { [b.left, b.top, b.width, b.height] = r.map(v => v + "px"); b.zIndex = 90 - (i >> 1); } }); };
  const frame = now => {
    if (wait) { prev = 0; raf = requestAnimationFrame(frame); return; }
    const dt = Math.min((now - (prev || now)) / 1000, .05); prev = now;
    if (target && !chosen) { const s = target; target = null; pick(stops.indexOf(s)); if (gone) return; }
    if (held) goalAt = at + held * SPEED;
    if (!chosen) goalAt = Math.min(Math.max(goalAt, low), high);
    const gap = goalAt - at, max = chosen?.speed || SPEED, want = Math.sign(gap) * Math.min(max, Math.max(40, Math.sqrt(2 * ACC * Math.abs(gap))));      // 천천히 출발하고 천천히 선다
    v += Math.min(Math.max(want - v, -ACC * 2 * dt), ACC * 2 * dt);
    if (calm || Math.abs(gap) < .5 || Math.sign(v) === Math.sign(gap) && Math.abs(v * dt) >= Math.abs(gap)) { at = goalAt; v = 0; } else at += v * dt;
    const to = chosen && Math.abs(goalAt - at) < 330 ? chosen.side * side * .6 : 0, vx = (to - x) * (1 - Math.exp(-4.5 * dt)); x += vx;
    if (!calm) {
      const moving = dt ? Math.hypot(v, vx / dt) : 0, ease = 1 - Math.exp(-9 * dt);
      phase += Math.sign(v || 1) * Math.min(moving / 390, 2.3) * 2 * Math.PI * dt; pace += (Math.min(1, moving / 260) - pace) * ease;
      lean += ((dt ? Math.max(-5, Math.min(5, vx / dt / 90)) : 0) - lean) * ease; car.step(phase, pace, lean, now / 1000);
    }
    if (room) show3d(now); else paint();
    if (next && !chosen && at >= high - 2) return move(zone + 1);
    if (chosen && at === goalAt && to && Math.abs(to - x) < side * .06) return arrive();
    raf = requestAnimationFrame(frame);
  };
  d.addEventListener("keydown", e => {
    if (sheet) return;
    const v = {ArrowUp: 1, ArrowDown: -1}[e.key], which = {ArrowLeft: 0, ArrowRight: 1}[e.key];
    if (v) { e.preventDefault(); if (!chosen) held = v; }
    else if (which !== undefined && !e.repeat) { e.preventDefault(); const i = Math.min(Math.max(Math.round((at + STOP) / GAP), 0), (stops.length - 1) >> 1) * 2 + which; if (stops[i]) pick(i); }
  });
  d.addEventListener("keyup", e => { if (/^Arrow(Up|Down)$/.test(e.key)) release(); });
  view.addEventListener("wheel", e => { if (sheet) return; e.preventDefault(); if (!chosen) goalAt -= e.deltaY * 2; }, {passive: false});      // 위로 굴리면 앞으로
  let ty = null;      // 손가락으로 길을 끌어당기면 앞으로 간다
  view.addEventListener("touchstart", e => { ty = e.touches[0].clientY; }, {passive: true});
  view.addEventListener("touchmove", e => { if (sheet) return; const t = e.touches[0].clientY; if (!chosen) goalAt += (t - ty) * 3; ty = t; }, {passive: true});
  let redo = 0; const watch = new ResizeObserver(() => { size(); if (!room) return paint(); room.fit(); clearTimeout(redo); if (Math.abs(ratio() - shape) > .3 && Math.min(ratio(), shape) < 1.6) redo = setTimeout(build, 250); });      // 휴대폰을 돌리면 그 모양에 맞춰 다시 짓는다
  for (const k of ["pointerup", "pointercancel", "blur"]) addEventListener(k, release);
  d.addEventListener("close", () => { gone = true; clearTimeout(redo); cancelAnimationFrame(raf); watch.disconnect(); room?.close(); for (const k of ["pointerup", "pointercancel", "blur"]) removeEventListener(k, release); drop(up); d.remove(); });
  document.body.append(d); d.showModal(); layer(up); view.focus({preventScroll: true}); size(); paint(); watch.observe(view); if (wait) build(); raf = requestAnimationFrame(frame);
}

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
const episode = safely(async function (id, to) {      // to: 표지판이나 목록에서 고른 현장 차례. 없으면 하던 곳에서 잇는다
  let data;
  try { data = await api("GET", base + id); }
  catch (e) { if (e.status === 404) { toast(e.message); return PREVIEW || outside(); } throw e; }
  if (!PREVIEW) { layer(outside); address("#ep-" + id); }
  if (data.kind === "quiz") return quiz(id, data);
  setTimeout(() => lost3d || room3d().catch(() => {}), 1200);      // 현장 이동을 누르기 전에 기계실 파일을 미리 받아 둔다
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
  if (E.rounds[to] && to <= cleared && to !== S.r) { S.r = to; S.step = "field"; }
  const stay = () => PREVIEW || sessionStorage.setItem("site", `${id}:${S.r}`);      // 새로고침해도 고른 현장에 남는다
  if (to === undefined) sessionStorage.removeItem("site"); else stay();
  /* 저장하지 못하면 될 때까지 뒤에서 다시 보낸다. 보낼 때마다 차례(seq)를 붙여 늦게 도착한 옛 저장은 서버가 받지 않는다.
     n 은 이 화면이 마지막으로 안 저장 번호다. 다른 화면에서 더 나아갔으면 서버가 거절하고 그 진행을 돌려준다 */
  let again = 0, told = false, seq = 0, n = data.progress.n, main = null; const tab = Array.from(crypto.getRandomValues(new Uint8Array(8)), v => v.toString(16).padStart(2, "0")).join("");
  const behind = (mine, now) => {
    n = now.n; if (mine !== seq || !main?.isConnected) return;      // 이미 더 새로운 것을 보냈거나 떠난 화면이다
    cleared = Math.max(cleared, now.cleared); if (["result", "rewind", "end"].includes(S.step)) return;
    data.progress = now; if (!usable(now.state)) return; adopt(now.state); VIEWS[S.step](); toast("다른 화면에서 진행한 내용을 불러왔습니다.");
  };
  const save = () => { if (PREVIEW) return; clearTimeout(again); const mine = ++seq;
    api("PUT", `${base}${id}/progress`, {state: S, tab, seq: mine, n}).then(r => { n = Math.max(n, r.n); if (told) toast("진행 상황을 저장했습니다."); told = false; }).catch(e => {
      if (e.data?.code === "behind") return behind(mine, e.data.progress);
      if (e.status === 404) return shut(e); if (e.status === 401) return;
      if (e.status && e.status !== 503) return toast(e.message);
      if (!told) toast("저장이 지연되고 있습니다. 화면을 닫지 마세요. 자동으로 다시 저장합니다."); told = true; clearTimeout(again); again = setTimeout(save, 4000);
    }); };
  const shut = e => { show(h("main.solo", {}, h("h1", {}, "지금은 볼 수 없는 교육입니다"), h("p.lead", {}, e.message), btn("돌아가기", () => outside(), "main"))); };
  /* 틀린 뒤에는 실수한 그 단계로 돌아간다. 현장에서 바로 저지른 행동이면 현장으로 가야 단서와 재촉을 건너뛰지 못한다 */
  const retry = () => btn(from === "field" ? "현장 다시 보기" : "바로 다시 고르기", () => go(from));
  const go = step => { S.step = step; save(); VIEWS[step](); };
  const back = {field: "comic", duel: "field", decide: "duel"};
  const home = () => PREVIEW ? location.assign(`/studio/courses/${PREVIEW}`) : outside();
  const where = () => S.step === "comic" || S.step === "end" ? E.title : `${E.title}, ${E.rounds[S.r].place}`;
  function frame(n, ...body) {
    const prev = back[S.step];
    show(main = h("main.play", {}, PREVIEW && h("p.preview", {}, "미리보기 (기록되지 않음)"),
      h("header.top", {}, h("button.nav", {type: "button", onclick: home}, PREVIEW ? "편집 화면으로" : "나가기"), prev && h("button.nav", {type: "button", onclick: () => go(prev)}, "이전"),
        !PREVIEW && h("button.nav", {type: "button", onclick: () => board({ask: true, manual_id: data.manual_id, context: where()})}, "막히면 물어보기"),
        !PREVIEW && h("button.nav.mv-btn", {type: "button", onclick: () => moveMenu()}, "현장 이동"),
        h("ol.stepper", {}, (play => play ? ["이야기", play, "결과"] : STEPS)(PLAYS[E.rounds[S.r].play]).map((s, i, all) => { const now = Math.min(n, all.length - 1);
          return h("li" + (i < now ? ".done" : ""), {"aria-current": i === now && "step"}, h("i", {"aria-hidden": "true"}, String(i + 1)), s); }))),
      !(E.rounds[S.r].whens || []).some(w => w.includes(E.source.manual_title)) && h("p.book", {}, h("span", {}, "매뉴얼"), E.source.manual_title), body));      // 등록한 매뉴얼 이름에도 때가 들어 있을 수 있다. 퀴즈는 맨 위 줄에 늘 있다
  }
  /* 틀렸을 때 벌어지는 일. 매뉴얼이나 담당자가 적은 것이 있을 때만 보인다 */
  const harm = o => o.harm && h(".harm", {}, h("b", {}, "잘못했을 때"), h("p", {}, o.harm), h("small", {}, o.harm_from === "manual" ? "매뉴얼에 적힌 결과" : "담당자가 적은 결과"));
  const onward = () => { const last = S.r === N - 1; return btn(last ? "마무리" : "다음 현장으로", () => { if (last) { S.step = "end"; VIEWS.end(); } else toRound(S.r + 1); }, "main"); };
  /* 게임 안에서 현장 옮기기: 이 교육의 다른 현장, 다른 교육, 퀴즈가 길 양옆에 선다. goal 은 이번에 갈 차례인 현장 */
  const toRound = i => { S.r = i; stay(); go("field"); };
  const moveMenu = safely(async goal => {
    const w = PREVIEW ? {episodes: [], quizzes: []} : await api("GET", "/api/world"), open = Math.max(cleared, goal ?? 0);
    const spots = w.episodes.find(e => String(e.id) === String(id))?.sites || [];
    street(zoned([
      ["이 교육 현장", E.rounds.map((r, i) => { const here = goal === undefined && i === S.r;
        return {kind: `이 교육의 ${i + 1}번째 현장`, title: r.place, pic: r.scene, machine: spots[i]?.machine || (r.scene === "dock" ? "truck" : r.scene.startsWith("field") ? "electric" : "gear"), here, goal: i === (goal ?? S.r), act: !here && i <= open && (() => toRound(i)),
          note: here ? "지금 여기" : i === goal ? "이번에 갈 현장" : i < cleared ? "완료" : i <= open ? "다음 현장" : "앞 현장 완료 후 열림"}; })],
      ["다른 교육", w.episodes.filter(e => String(e.id) !== String(id)).sort((a, b) => (a.status === "done") - (b.status === "done")).flatMap(e => e.sites.map((s, i) => ({kind: `${e.title} ${i + 1}번째 현장`, title: s.place, pic: s.scene, machine: s.machine, note: s.note, act: s.open && (() => episode(e.id, i))})))],
      ["퀴즈", [...w.quizzes].sort((a, b) => a.done - b.done).map(q => ({kind: "퀴즈", title: q.title, quiz: true, machine: q.machine, note: q.done ? "다시 풀기" : `문제 ${q.count}개 풀기`, act: () => quiz(q.id)}))]]));
  });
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
      const P = E.intro.map(c => h(".panel" + (/^(say_|walk$)/.test(c.image) ? ".one" : ""), {}, scenePic(c.image, ""), h(".cap", {}, c.caption), bubble(c.speaker, c.line)));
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
        slots.replaceChildren(...T.map((k, i) => h("li" + (k ? ".on" : "") + (i < fixed ? ".ok" : ""), {"data-slot": String(i)}, h("b", {}, String(i + 1)), k ? card(k, i) : h("span.gap", {}, i === T.indexOf(null) ? "놓을 카드를 고르세요" : ""))));
        const rest = R.items.filter(x => !T.includes(x.id)); pool.replaceChildren(...rest.map(x => card(x.id, -1))); pool.hidden = !rest.length;
        send.disabled = rest.length > 0; send.textContent = rest.length ? `카드 ${rest.length}장이 남았습니다` : "이 순서로 확인하기";
        if (focus) (box.querySelector(`[data-k="${focus}"]`) || send).focus({preventScroll: true});
      };
      const wrong = a => { fixed = a.at; for (let i = fixed; i < n; i++) T[i] = null; save(); paint();
        told.replaceChildren(h("p", {}, h("b", {}, fixed ? `${fixed}번까지 맞았습니다. ${fixed + 1}번이 매뉴얼과 다릅니다.` : "1번부터 매뉴얼과 다릅니다.")), ...(a.source ? [h("small", {}, `${fixed + 1}번에 올 일은 매뉴얼에 이렇게 적혀 있습니다.`), proof(E.source.manual_title, a.source, R.whens)] : [h("small", {}, "나머지를 다시 놓아 보세요.")])); told.scrollIntoView({block: "nearest", behavior: calm ? "auto" : "smooth"}); };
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
        look.replaceChildren(...(now ? [now.photo || now.spot ? thumb(R.scene, now, innerWidth <= 820 ? 84 : 118, 150, R.labels) : h(".zoom.word", {"aria-hidden": "true"}, h("b", {}, now.name)), h("div", {}, h("b", {}, now.name), !k && whenIt(now.when), h("p", {}, now.text), k ? h("div.stack", {}, h("p", {}, h("b.verdict", {}, k.ok ? "매뉴얼에 어긋납니다" : "매뉴얼에 맞습니다")), k.ok && harm(k), proof(E.source.manual_title, k.source)) : h(".row", {}, btn(on ? "고른 것 취소" : "여기가 어긋난다", () => flip(now), on ? "small" : "main small")))] : [h("div", {}, h("p", {}, "그림의 이름표를 눌러 확인하세요."))]));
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
    /* 카드 게임: 살펴볼 물건과 할 수 있는 행동이 모두 뒤집힌 카드로 나온다. 카드를 뒤집으면(또는 그림 속 이름표를 누르면) 단서가 손에 들어온다 */
    field() {
      if (E.rounds[S.r].play) return VIEWS[E.rounds[S.r].play]();
      const R = E.rounds[S.r], sel = S.clues[S.r], info = ME.scenes[R.scene];
      const hand = h(".gc-hand", {"aria-live": "polite"}), call = btn("", () => go("duel"), "main"), deck = h(".deck", {role: "list", "aria-label": "뒤집힌 카드"});
      const items = [...R.clues.map(c => ({...c, clue: c})), ...(R.actions || []).map((a, i) => ({...a, action: a, turn: i}))];
      const front = x => x.clue
        ? [h(".gc-pic", {}, thumb(R.scene, x, 132, 86, R.labels)), h("b", {}, x.name), whenIt(x.when), h("p", {}, x.detail), h("span.gc-got", {}, "손에 들어온 단서")]
        : [h("b", {}, x.name), h("p", {}, x.detail), h("button.btn.small.danger", {type: "button", onclick: () => decide(null, x.name, x.turn)}, x.button), h("small.gc-warn", {}, "바로 결과가 나옵니다")];
      const reveal = (x, quiet) => {
        if (!x.card.classList.contains("open")) { x.face.replaceChildren(...front(x)); x.card.classList.add("open"); x.back.setAttribute("aria-expanded", "true"); }
        if (!quiet) { x.card.classList.remove("flash"); void x.card.offsetWidth; x.card.classList.add("flash"); x.card.scrollIntoView({block: "nearest", behavior: calm ? "auto" : "smooth"}); }
      };
      const paint = () => {
        items.forEach(x => x.pill?.classList.toggle("seen", !!x.clue && sel.includes(x.id)));
        const left = R.clues.length - sel.length;
        hand.replaceChildren(h("span", {}, `내 손의 단서 ${sel.length}/${R.clues.length}`), h(".gc-minis", {}, R.clues.map(c => h("i" + (sel.includes(c.id) ? ".on" : ""), {title: sel.includes(c.id) ? c.name : `아직 안 뒤집은 카드: ${c.name}`}, thumb(R.scene, c, 52, 34, R.labels), h("span", {}, c.name)))));
        call.disabled = !sel.length; call.textContent = !sel.length ? "카드를 한 장 이상 뒤집으세요" : left ? `단서 카드 ${sel.length}장으로 답하러 가기` : "단서를 모두 찾았습니다. 답하러 가기";
      };
      const tap = x => {
        if (x.photo && !sel.includes(x.id)) {      // 실제 사진에서 직접 찾아야 단서가 된다
          const next = h(".row", {}), d = open(x.name, h(".pane", {}, present("rookie", x.photo, x.detail, () => { next.append(btn("단서로 챙기기", () => d.close(), "main")); if (!sel.includes(x.id)) { sel.push(x.id); save(); } }, x.name), next), () => { if (sel.includes(x.id)) { reveal(x); paint(); } });
          return;
        }
        reveal(x);
        if (x.clue && !sel.includes(x.id)) { sel.push(x.id); save(); }
        paint();
      };
      items.forEach((x, k) => {
        const small = innerWidth <= 820;
        x.back = h("button.gc-back", {type: "button", "aria-expanded": "false", "aria-label": `${x.name} 카드 뒤집기`, onclick: () => tap(x)},
          h(".gc-art", {}, thumb(R.scene, x, small ? 140 : 124, small ? 78 : 70, R.labels), h("span.gc-badge", {"aria-hidden": "true"}, x.action ? "행동" : "단서")),
          h("b", {}, x.name), h("small", {}, x.action ? "행동 카드 · 눌러서 뒤집기" : "눌러서 뒤집기"));
        x.face = h(".gc-face");
        x.card = h(".gc" + (x.action ? ".act" : ""), {role: "listitem", style: {animationDelay: `${k * 60}ms`}}, h(".gc-in", {}, x.back, x.face));
        deck.append(x.card);
      });
      const placed = items.filter(x => x.spot);
      placed.forEach(x => {
        const s = info.spots[x.spot];
        x.pill = h("button.pill" + (x.action ? ".act" : ""), {type: "button", style: {left: s.pill[0] + "%", top: s.pill[1] + "%"}, onclick: () => tap(x)}, h("span", {}, x.name));
        x.hit = h("span.hit", {style: pct(s.hit), onclick: () => tap(x)}); x.area = s.hit[2] * s.hit[3];
      });
      const stage = h(".stage" + (info.ratio === 1 ? ".sq" : ".wide"), {}, pic(R.scene, info.about), signs(R.scene, R.labels, "1cqw"),
        [...placed].sort((a, b) => b.area - a.area).map(x => x.hit), placed.map(x => x.pill));
      frame(1, h("section.field.cardgame", {}, stage, h(".side", {}, h("h2", {}, R.place), radio(R.order.speaker, R.order.line), whenIt(R.whens),
        h("p.gc-help", {}, "카드나 그림의 이름표를 눌러 단서를 찾으세요. ", h("b", {}, "행동 카드"), "를 고르면 바로 결과로 넘어갑니다."), deck, hand, call)));
      const tidy = () => stage.clientHeight > 60 && settle(stage, placed.map(x => x.pill)), watch = new ResizeObserver(tidy); watch.observe(stage); placed.forEach(x => watch.observe(x.pill)); leave = () => watch.disconnect();
      items.filter(x => x.clue && sel.includes(x.id)).forEach(x => reveal(x, true));
      paint();
    },
    duel() {
      const R = E.rounds[S.r], D = S.duel[S.r], sel = S.clues[S.r], n = R.pushes.length;
      const q = R.pushes[Math.min(D.i, n - 1)], done = D.i >= n, who = q.speaker, im = POSE(who);
      const img = pic(im[done ? 1 : 0], NAMES[who]), line = bubble(who, done ? D.said || "알겠어. 그럼 어떻게 할지 정해 봐." : q.line);
      const boss = h(".boss", {}, img, line, h("span.opp-tag", {}, done ? "재촉을 모두 막았다" : `재촉 ${D.i + 1}/${n}`)), msg = h("p.lead", {"aria-live": "polite"}, done ? "어떻게 할지 정하세요." : "이 말에 답이 되는 단서를 고르세요.");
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
            msg.textContent = "답을 확인하지 못했습니다. 연결되면 다시 확인합니다. ‘그냥 결정하기’로 넘어갈 수도 있습니다.";
            await new Promise(ok => setTimeout(ok, 3000));
            if (!now()) return;
          }
        }
        clearTimeout(slow); if (!now()) return;
        b.classList.remove("pick");
        if (!a.ok) {
          D.miss++; D.hint = a.hint || D.hint; save(); b.classList.add("no"); boss.classList.remove("shake"); void boss.offsetWidth; boss.classList.add("shake");
          msg.textContent = `‘${josa(c.name + "’", "으로/로")}는 맞지 않습니다. ` + (!D.hint ? "방금 한 말을 다시 읽어 보세요." : D.hint.some(k => sel.includes(k)) ? "노란 테두리 카드를 읽어 보세요." : "아직 못 찾은 단서가 필요합니다.");
          return hints();
        }
        D.i++; D.miss = 0; delete D.hint; D.said = a.comeback; save();
        img.src = ART(im[1]); line.replaceChildren(h("small", {}, NAMES[who]), a.comeback); boss.append(h(".stamp", {}, "막았다!"));
        hp.children[D.i - 1].className = "on"; hp.children[D.i - 1].textContent = "막음";
        cards.replaceWith(h(".played", {}, h(".card2.played-card", {}, h("small", {}, "내가 낸 카드"), h("b", {}, c.name)), radio("rookie", a.reply))); msg.textContent = `‘${c.name}’ 카드로 재촉을 막았습니다.`;
        row.replaceChildren(btn(D.i < n ? "다음 말 듣기" : "계속하기", () => VIEWS.duel(), "main")); row.firstChild.focus({preventScroll: true});
      };
      const cards = h(".cards.fan", {}, R.clues.map(c => {
        if (!sel.includes(c.id)) return h("button.card2.miss", {type: "button", onclick: () => go("field")}, h("span.gc-ic", {"aria-hidden": "true"}, "?"), h("b", {}, "못 찾은 단서"), "누르면 찾으러 갑니다");
        const b = h("button.card2", {type: "button", onclick: () => { if (!b.classList.contains("pick")) safely(play)(c, b); }, "data-c": c.id}, h("b", {}, c.name), c.when?.length > 0 && h("small", {}, "적용 상황: ", nears(c.when)), h("span.c2-text", {}, c.card), h("span.c2-play", {"aria-hidden": "true"}, "이 카드 내기"));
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
        h(".side", {}, h("h2", {}, "어떻게 할까요?"), whenIt(R.whens), h("p", {}, "한 가지를 고르세요. 틀려도 다시 할 수 있습니다."),
          h(".stack.decide-cards", {}, shuffled(R.choices.map(c => c.text)).map(i => R.choices[i]).map((c, k) => h("button.mine", {type: "button", style: {animationDelay: `${k * 90}ms`}, onclick: () => decide(c.id, "이렇게 정했다")}, h("span", {}, c.when && h("small", {}, "적용 상황: ", nears(c.when)), c.text)))))));
    },
    result() {
      const o = scene(), good = outcome.correct, twice = PREVIEW && !good && !outcome.result.severe && HARSH.includes(outcome.result.image);
      frame(4, twice && h(".stages", {role: "group", "aria-label": "결과 장면 미리보기"}, h("span", {}, "직원에게는 이렇게 나옵니다."), [["처음 틀렸을 때", false], ["같은 답을 다시 골랐을 때", true]].map(([t, v]) => h("button.nav", {type: "button", "aria-pressed": String(!!outcome.again === v), onclick: () => { outcome.again = v; VIEWS.result(); }}, t))),
        h("section.scene.result", {}, h(".pic" + (o.effect && o.effect !== "none" ? "." + o.effect : ""), {}, pic(o.image, o.title), o.sound_word && h("b" + (good ? ".live" : ".bang"), {}, o.sound_word)),
        h(".stack", {}, h("h2", {}, o.title), h("p.lead", {}, o.text), !good && harm(outcome), outcome.photo && h("img.snap", {src: PIC(outcome.photo), alt: "현장 사진"}), h(".why", {}, h("b", {}, good ? "매뉴얼 내용" : "매뉴얼 내용"), proof(E.source.manual_title, outcome.source)), h(".row", {}, btn(good ? "왜 옳았는지 보기" : "어디서 갈렸는지 되감기", () => { S.step = "rewind"; VIEWS.rewind(); }, "main"),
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
        h("p.lead", {}, good ? held ? "현장을 확인하고 옳게 결정했습니다." : sel.length ? "옳은 결정입니다. 매뉴얼 내용을 확인하세요." : "옳은 결정입니다. 단서와 매뉴얼 내용도 확인하세요." : sel.length ? "찾은 단서와 매뉴얼 내용을 다시 확인하세요." : "현장을 먼저 살펴보세요. 그림 속에 단서가 있습니다."),
        proof(E.source.manual_title, outcome.source),
        h(".row", {}, good ? onward()
          : from === "field" ? retry() : [btn("같은 상황에서 다시 하기", () => { S.duel[S.r] = {i: 0, miss: 0, again: (S.duel[S.r].again || 0) + 1}; go("duel"); }, "main"), retry()])));
      box.querySelectorAll("[data-clue]").forEach(e => e.replaceWith(thumb(R.scene, R.clues.find(c => c.id === e.dataset.clue), e.clientWidth, 104, R.labels)));      // 놓인 칸의 너비에 맞춰 확대한다
      let i = 0; const play = () => { if (i < F.length) { F[i].classList.add("on"); i++; calm ? play() : t = setTimeout(play, 700); } };
      let t; leave = () => clearTimeout(t); play();
    },
    end() {
      const L = E.lesson, found = S.clues.flat().length, all = E.rounds.reduce((n, r) => n + r.clues.length, 0), pushes = E.rounds.reduce((n, r) => n + (r.pushes?.length || 0), 0), held = E.rounds.reduce((n, _, r) => n + blocked(r), 0);
      frame(4, h("section.scene.wide", {}, h("h2", {}, "교육을 마쳤습니다"), h(".fin", {},
        h(".card", {}, h("p.sign", {}, L.title), whenIt(L.when), (L.head || []).map(s => timed(s, L.when)), h("ol", {}, L.steps.map(s => h("li" + (s[0].skipped ? ".skipped" : ""), {}, timed(s, L.when)))), L.more?.length > 0 && h("div.extras", {}, h("b", {}, "함께 기억할 것"), h("ul", {}, L.more.map(s => h("li", {}, timed(s, L.when)))))),
        h(".stack", {}, h("p", {}, `${all ? `찾은 단서 ${found}/${all}개. ` : ""}${pushes ? `단서로 막은 재촉 ${held}/${pushes}개. ` : ""}점수는 본인만 볼 수 있습니다.`),
          data.quizzes.map((q, i) => btn(`확인 문제 ${q.count}개 풀기`, () => quiz(q.id), i ? "" : "main")),
          data.next && btn(`다음 이야기: ${data.next.title}`, () => episode(data.next.id), data.quizzes.length ? "" : "main"),
          btn(PREVIEW ? "편집 화면으로" : BASE === "company" ? "현장으로 돌아가기" : "교육 목록으로 돌아가기", home, data.quizzes.length || data.next ? "small" : "main"),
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
  catch (e) { if (e.status === 404) { toast(e.message); return outside(); } throw e; }
  const home = () => PREVIEW ? location.assign(`/studio/courses/${PREVIEW}`) : outside(), total = Q.questions.length, who = ME.character || "lee"; let right = 0, first = null;      // 직원이 고른 인물이 묻고 반응한다
  const mark = `${ME.id}/${id}/${JSON.stringify(Q.questions)}`, keep = (n, tried = false) => { if (!PREVIEW) sessionStorage.setItem("quiz", JSON.stringify({mark, n, right, tried, summary: Q.summary})); };
  if (!PREVIEW) { layer(outside); address("#quiz-" + id); const s = JSON.parse(sessionStorage.getItem("quiz") || "null"); if (s?.mark === mark) { first = s; right = s.right; Q.summary ??= s.summary; } }
  const frame = (...body) => show(h("main.play", {}, PREVIEW && h("p.preview", {}, "미리보기 (기록되지 않음)"),
    h("header.top", {}, h("button.nav", {type: "button", onclick: home}, PREVIEW ? "편집 화면으로" : "나가기"), h("span.where", {}, h("small", {}, "퀴즈"), Q.title)), body));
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
    if (!q) return frame(h("section.scene", {}, h(".boss.small", {}, pic(`say_${who}_ok`)), h("h2", {}, "문제를 다 풀었습니다"),
      h(".score", {}, h("b", {}, String(right)), h("span", {}, `/ ${total}`), h("small", {}, "처음에 맞힌 문제")), h("p.lead", {}, "점수는 본인만 볼 수 있습니다."),
      Q.summary && h("blockquote.lines", {}, whenIt(Q.summary.when), timed(Q.summary.lines), h("cite", {}, Q.title)), h(".row", {}, btn(PREVIEW ? "편집 화면으로" : BASE === "company" ? "현장으로 돌아가기" : "교육 목록으로 돌아가기", home, "main"), btn("처음부터 다시 풀기", () => { right = 0; ask(0); }))));
    const out = h("div", {"aria-live": "polite"}), pose = pic("say_" + who); let tried = done, busy = false;
    const place = shuffled(q.choices), opts = place.map((i, k) => btn([h("i.key", {"aria-hidden": "true"}, "ABCDEFGH"[k]), h("span", {}, q.times[i]?.length ? [h("small", {}, `적용 상황: ${q.times[i].join(", ")}`), q.choices[i]] : q.choices[i])], safely(async () => {
      if (busy) return; busy = true; let a;
      try { a = await api("POST", PREVIEW ? `/api/preview/${id}/answer` : `/api/quizzes/${id}/answer`, {index: n, choice: i, seen: Q.seen}); } catch (e) { busy = false; throw e; }
      if (a.summary) Q.summary = a.summary;       // 다 푼 뒤에만 온다
      if (a.correct && !tried) right++; tried = true; keep(n, true);
      opts.forEach((b, n) => { const k = place[n]; b.disabled = true; if (k === a.correct_index) b.classList.add("right"); else if (k === i) b.classList.add("wrong"); });
      pose.src = ART(a.correct ? `say_${who}_ok` : "say_" + who); pose.parentNode?.classList.toggle("shake", !a.correct);
      out.replaceChildren(h(".stack", {}, h("p.verdict" + (a.correct ? ".ok" : ".no"), {}, a.correct ? "정답입니다" : "틀렸습니다"), h(".radio", {}, face(who), h("small", {}, ME.people[who].name), h("span", {}, a.correct ? "맞았어." : "매뉴얼 다시 확인해 봐.")), ...a.sources.reduce(([L, seen], s) => [[...L, proof(Q.title, s, seen)], [...seen, ...s.when]], [[], [...q.when, ...(q.times[a.correct_index] || [])]])[0], h("p.lead", {}, h("b", {}, a.correct ? "맞습니다. " : "아닙니다. "), a.explanation),
        a.check && !a.check.mine ? review(a.check, n) : h(".row", {}, btn(n + 1 === total ? "마치기" : "다음 문제", () => ask(n + 1), "main"))));
      (out.querySelector(".review") || out.querySelector("button")).focus({preventScroll: true}); out.scrollIntoView({block: "nearest", behavior: calm ? "auto" : "smooth"});      // 검수에서는 단추가 아니라 글에 초점을 둔다. 이어 누른 엔터로 지나가지 않게 한다
    })));
    frame(h("section.field.quiz", {}, q.photo ? present(who, q.photo, q.prompt) : h(".asker", {}, h(".boss", {}, pose), h(".say", {}, h("small", {}, ME.people[who].name), h("h2", {}, q.prompt))),
      h(".side", {}, h(".qprog", {}, h("b", {}, `문제 ${n + 1}`), h("small", {}, `/ ${total}`), h("span.segs", {"aria-hidden": "true"}, Q.questions.map((_, k) => h("i" + (k < n ? ".done" : k === n ? ".now" : ""))))), whenIt(q.when), q.photo && h("h2.sr", {}, q.prompt), h(".opts", {}, opts), out)));
  }
  ask(first?.n || 0, first?.tried);
});

/* ---- 게시판 ---- */
const when = (t, full) => { const d = new Date(t), now = new Date(), p = n => String(n).padStart(2, "0"), day = `${d.getFullYear() === now.getFullYear() && !full ? "" : d.getFullYear() + "."}${p(d.getMonth() + 1)}.${p(d.getDate())}`, time = `${p(d.getHours())}:${p(d.getMinutes())}`;
  return full ? `${day} ${time}` : d.toDateString() === now.toDateString() ? time : day; };
const by = p => h(".by", {}, (p.author.avatar ? h("img", {src: avatarUrl(p.author.avatar, "face"), alt: ""}) : face(p.author.character)) || h("span.x"), h("div", {}, h("b", {}, p.author.name, p.staff && h("span.bd-staff", {}, "운영자")), h("span", {}, p.author.department), h("time", {}, when(p.at, true))));
const realName = () => h("p.note.named", {}, `작성자: ${ME.shown} (${ME.department}). 전 직원에게 공개, ${ME.retention_days}일간 보관됩니다.`);
const IMG = id => `/api/post-images/${id}`;
/* 고른 사진을 긴 변 1600px JPEG로 줄인다. 서버가 다시 WebP로 만든다 */
const shrink = file => new Promise((ok, no) => {
  const r = new FileReader();
  r.onerror = () => no(new Error("사진을 읽지 못했습니다."));
  r.onload = () => { const im = new Image(); im.onerror = () => no(new Error("JPG, PNG, WEBP 사진만 붙일 수 있습니다."));
    im.onload = () => { const k = Math.min(1, 1600 / Math.max(im.width, im.height)), c = document.createElement("canvas");
      c.width = Math.round(im.width * k); c.height = Math.round(im.height * k); const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(im, 0, 0, c.width, c.height);
      ok(c.toDataURL("image/jpeg", .85)); };
    im.src = r.result; };
  r.readAsDataURL(file);
});
const CATS = {notice: "공지", ask: "질문", free: "자유", tip: "업무 팁"};      // 서버의 community.CATEGORIES 와 같다. 게시판 정보를 받기 전에도 쓴다
let BOARD = null;          // 말머리, 공지 권한. 게시판을 처음 열 때 받는다
function board(start = {}) {
  const pane = h(".pane.bd"), up = () => list(); let timer, seen = "", here = null;
  const was = {since: 0, end: false, post: 0, y: 0}, F = {category: start.category || "", q: "", mine: start.mine || "", sort: "new"};     // F: 목록 조건. 창을 닫기 전까지 남는다
  const inWorld = !!document.querySelector(".world"), inHome = !!document.querySelector(".dash");
  const d = open("게시판", pane, () => { clearInterval(timer); drop(up); if (inWorld) world(); else if (inHome) home(); });
  const poll = f => { clearInterval(timer); timer = setInterval(() => f(true).catch(() => {}), 5000); };
  const changed = x => { const s = JSON.stringify(x); if (s === seen) return false; seen = s; return true; };
  const cat = k => BOARD?.categories[k] || CATS[k] || "질문";
  const tag = k => h("span.bd-tag.c-" + (k || "ask"), {}, cat(k));
  const query = extra => { const p = new URLSearchParams(); for (const [k, v] of Object.entries({...F, ...extra})) if (v && !(k === "sort" && v === "new")) p.set(k, v); const s = p.toString(); return "/api/posts" + (s ? "?" + s : ""); };
  const filtered = () => F.category || F.q || F.mine;

  const list = safely(async () => {
    here = "list"; seen = ""; drop(up); clearInterval(timer);
    BOARD ||= await api("GET", "/api/board");
    const all = new Map(); let end = was.end; const paged = F.sort === "new";
    const more = btn("이전 글 더 보기", safely(async () => {
      more.disabled = true;
      try { const rows = await api("GET", query({before: Math.min(...all.keys())})); rows.forEach(p => all.set(p.id, p)); end = was.end = rows.length < 60; if (rows.length) was.since = rows.at(-1).id; draw(); } finally { more.disabled = false; }
    })); more.hidden = true;
    const ul = h("ul.bd-list"), empty = h("p.none", {hidden: true}), pins = h("ul.bd-list.bd-pins");
    const load = async quiet => {
      const since = paged ? was.since : 0, rows = await api("GET", query(since ? {since} : {}), null, quiet);
      if (here !== "list" || since !== (paged ? was.since : 0) || !changed(rows)) return;
      if (!paged) end = true;
      else if (!since) { end = was.end = rows.length < 60; if (rows.length) was.since = rows.at(-1).id; }
      else if (rows.length >= 1000) { end = was.end = false; was.since = rows.at(-1).id; }
      all.clear(); rows.forEach(p => all.set(p.id, p)); draw();
    };
    const row = (p, pin) => h("li", {}, h("button.bd-row" + (pin ? ".pin" : ""), {type: "button", "data-post": pin ? null : p.id, onclick: e => { if (!pin) { was.post = p.id; was.y = e.currentTarget.getBoundingClientRect().top; } read(p.id); }},
      tag(p.category || "notice"), h("span.bd-title", {}, p.title, p.replies > 0 && h("i.re", {}, h("span.sr", {}, "답글 "), `[${p.replies}]`), p.images?.length > 0 && h("i.ph", {}, "사진")),
      h("span.bd-who", {}, p.gone ? "지운 글" : p.author?.name || ""), h("span.bd-at", {}, when(p.at)), h("span.bd-up" + (p.liked ? ".on" : ""), {}, p.likes > 0 && [h("span.up", {}, "도움 "), p.likes])));
    const draw = () => {
      const rows = [...all.values()].sort((a, b) => paged ? b.id - a.id : 0), pinned = new Set(filtered() ? [] : (BOARD.notices || []).map(n => n.id));
      empty.hidden = !!rows.length; more.hidden = end || !paged;
      empty.replaceChildren(F.q ? `‘${F.q}’ 검색 결과가 없습니다. ` : F.mine ? "쓰거나 답한 글이 없습니다. " : filtered() ? "이 말머리로 올라온 글이 없습니다. " : "아직 글이 없습니다. ",
        filtered() ? h("button.link", {type: "button", onclick: () => { Object.assign(F, {category: "", q: "", mine: ""}); was.since = 0; was.end = false; list(); }}, "전체 글 보기") : h("button.link", {type: "button", onclick: () => write({})}, "글쓰기"));
      ul.replaceChildren(...rows.filter(p => !pinned.has(p.id)).map(p => row(p)));
    };
    const reload = () => { was.since = 0; was.end = false; list(); };
    const chips = h(".bd-chips", {role: "tablist", "aria-label": "말머리"}, [["", "전체"], ...Object.entries(BOARD.categories)].map(([k, v]) =>
      h("button.bd-chip", {type: "button", role: "tab", "aria-selected": String(F.category === k), onclick: () => { F.category = k; reload(); }}, v)));
    const q = h("input", {type: "search", id: "bq", placeholder: "제목, 내용", maxlength: "60", value: F.q, autocomplete: "off"});
    const sort = h("select", {"aria-label": "정렬", onchange: e => { F.sort = e.target.value; reload(); }}, h("option", {value: "new"}, "최신순"), h("option", {value: "likes"}, "도움순"));
    const mine = h("select", {"aria-label": "누구의 글", onchange: e => { F.mine = e.target.value; reload(); }}, h("option", {value: ""}, "모든 글"), h("option", {value: "wrote"}, "내가 쓴 글"), h("option", {value: "replied"}, "내가 답한 글"));
    sort.value = F.sort; mine.value = F.mine;
    const bar = h(".bd-bar", {}, h(".bd-opts", {}, mine, sort), h("form.bd-search", {role: "search", onsubmit: e => { e.preventDefault(); F.q = q.value.trim(); reload(); }}, h("label.sr", {for: "bq"}, "검색"), q, h("button.btn.small", {}, "검색")));
    if (!filtered()) {
      const fresh = await api("GET", "/api/posts/notices").catch(() => BOARD.notices || []); BOARD.notices = fresh;
      pins.replaceChildren(...fresh.map(n => row({...n, category: "notice"}, true)));
    }
    const status = F.q || F.mine ? h("p.bd-status", {}, [F.q && `‘${F.q}’ 검색 결과`, F.mine && mine.selectedOptions[0].text].filter(Boolean).join(" · "), " ", h("button.link", {type: "button", onclick: () => { F.q = ""; F.mine = ""; reload(); }}, "모두 보기")) : null;
    pane.replaceChildren(...[h(".bd-top", {}, chips, btn("글쓰기", () => write({}), "main small")), status, h(".bd-row.bd-th", {"aria-hidden": "true"}, ["분류", "제목", "글쓴이", "날짜", "도움"].map(t => h("span", {}, t))), pins.childElementCount ? pins : null, ul, empty, h(".bd-more", {}, more), bar].filter(Boolean));
    await load(); if (paged) poll(load);
    const b = was.post && ul.querySelector(`[data-post="${was.post}"]`);     // 글을 읽고 돌아오면 보던 자리로
    if (b) { pane.scrollTop += b.getBoundingClientRect().top - was.y; b.focus({preventScroll: true}); }
    was.post = 0;
  });

  /* 글쓰기와 고치기. old 가 있으면 그 글을 고친다 */
  async function write(ctx, old = null) {
    BOARD ||= await api("GET", "/api/board").catch(() => ({categories: {ask: "질문"}, pictures: 3}));
    here = "write"; clearInterval(timer); if (ctx !== start) layer(up);
    const key = old ? `고침 ${old.id}` : `새 글 ${ctx.context || ""} ${ctx.title || ""}`;
    const kept = drafts[key] ||= old ? {title: old.title, body: old.body, category: old.category, images: old.images.map(id => ({id, src: IMG(id)}))}
      : {title: (ctx.title || "").slice(0, 80), body: "", category: ctx.category || "ask", images: []};
    const fixed = ctx.manual_id != null || !!old?.linked;             // 매뉴얼·게임에서 단 글은 질문으로 둔다
    const count = (el, max) => { const n = h("small.bd-count"); const f = () => n.textContent = `${el.value.length} / ${max}`; el.addEventListener("input", f); f(); return n; };
    const title = h("input", {type: "text", id: "pt", maxlength: "80", required: true, value: kept.title, oninput: () => kept.title = title.value});
    const body = h("textarea", {id: "pb", rows: "7", maxlength: "2000", required: true, oninput: () => kept.body = body.value});
    body.value = kept.body;
    const cats = Object.entries(BOARD.categories).filter(([k]) => k !== "notice" || BOARD.can_notice || old?.category === "notice");
    const picker = h("fieldset.bd-cats", {}, h("legend", {}, "말머리"), cats.map(([k, v]) => h("label.bd-cat", {}, h("input", {type: "radio", name: "cat", value: k, checked: kept.category === k, disabled: fixed && k !== "ask", onchange: () => kept.category = k}), h("span.bd-tag.c-" + k, {}, v))));
    const shots = h(".bd-shots"), file = h("input", {type: "file", id: "pf", accept: "image/jpeg,image/png,image/webp", multiple: true, class: "sr"});
    const addBtn = h("label.btn.small", {for: "pf"}, "사진 붙이기"), note = h("small.bd-count");
    const drawShots = () => {
      shots.replaceChildren(...kept.images.map((x, i) => h("figure.bd-shot", {}, h("img", {src: x.src, alt: `붙인 사진 ${i + 1}`}),
        h("button.bd-x", {type: "button", "aria-label": `사진 ${i + 1} 빼기`, onclick: () => { kept.images.splice(i, 1); drawShots(); }}, "빼기"))));
      addBtn.hidden = kept.images.length >= BOARD.pictures; note.textContent = `${kept.images.length} / ${BOARD.pictures}장`;
    };
    file.onchange = safely(async () => {
      const files = [...file.files].slice(0, BOARD.pictures - kept.images.length); file.value = "";
      for (const f of files) {
        note.textContent = "사진을 올리는 중…";
        const data = await shrink(f), r = await api("POST", "/api/post-images", {data});
        kept.images.push({id: r.id, src: data}); drawShots();
      }
    });
    drawShots();
    const send = h("button.btn.main", {}, old ? "고친 내용 저장" : "올리기");
    pane.replaceChildren(h("form.sheet.bd-write", {onsubmit: safely(async e => {
      e.preventDefault(); send.disabled = true;
      const data = {title: title.value, body: body.value, category: kept.category, images: kept.images.map(x => x.id)};
      try {
        if (old) { await api("PATCH", `/api/posts/${old.id}`, data); delete drafts[key]; toast("고쳤습니다."); await read(old.id, true); }
        else { const r = await api("POST", "/api/posts", {...data, manual_id: ctx.manual_id ?? null, context: ctx.context || ""}); delete drafts[key]; await read(r.id); toast("글을 올렸습니다."); }
      } finally { send.disabled = false; }
    })}, h("h3", {}, old ? "글 고치기" : "글쓰기"), ctx.context && h("p", {}, "어디서 막혔나요? ", h("mark", {}, ctx.context)),
      picker, h(".bd-field", {}, h("label", {for: "pt"}, "제목"), title, count(title, 80)), h(".bd-field", {}, h("label", {for: "pb"}, "내용"), body, count(body, 2000)),
      h(".bd-field", {}, h(".row", {}, addBtn, note), file, shots),
      realName(), h("p.note", {}, "고객 정보, 개인정보, 얼굴이 나온 사진은 올릴 수 없습니다."),
      h(".row", {}, send, btn("취소", () => old ? read(old.id, true) : list()))));
    title.focus();
  }

  const read = safely(async (id, again = false) => {
    here = id; seen = ""; clearInterval(timer); if (!again) layer(up);
    const kept = drafts["답글 " + id] ||= {body: ""};
    const top = h("div"), answers = h(".stack"), text = h("textarea", {id: "ra", rows: "3", maxlength: "2000", required: true, oninput: () => kept.body = text.value});
    text.value = kept.body;
    const likeBtn = (p, after) => p.mine ? h("span.bd-likes", {}, `도움됐어요 ${p.likes}`) : h("button.bd-like" + (p.liked ? ".on" : ""), {type: "button", "aria-pressed": String(!!p.liked),
      onclick: safely(async () => { await api("POST", `/api/posts/${p.id}/like`); after(); })}, `도움됐어요 ${p.likes}`);
    const fixReply = (a, box) => {
      const t = h("textarea", {rows: "3", maxlength: "2000", "aria-label": "답글 고치기"}); t.value = a.body;
      box.replaceWith(h("form.sheet.reply.bd-write", {onsubmit: safely(async e => { e.preventDefault(); await api("PATCH", `/api/posts/${a.id}`, {body: t.value}); toast("고쳤습니다."); seen = ""; load(); })}, t,
        h(".row", {}, h("button.btn.small.main", {}, "저장"), btn("취소", () => { seen = ""; load(); }, "small")))); t.focus();
    };
    const tools = (p, after, box) => h(".bd-tools", {}, p.mine ? [
        h("button.link", {type: "button", onclick: () => p.answers ? write({}, p) : fixReply(p, box())}, "고치기"),
        h("button.link", {type: "button", onclick: safely(async e => {
          if (e.target.dataset.sure) { await api("DELETE", `/api/posts/${p.id}`); toast("글을 지웠습니다."); return after(); }
          e.target.dataset.sure = 1; e.target.textContent = p.answers?.length ? `정말 지우기 (답글 ${p.answers.length}개는 남습니다)` : "정말 지우기"; })}, "지우기")]
      : ME.admin ? [h("span.bd-staff", {}, "운영자"),
        h("button.link", {type: "button", onclick: safely(async () => { await api("POST", `/api/posts/${p.id}/hide`); toast("숨김 처리했습니다. 운영실 게시판에서 해제할 수 있습니다."); after(); })}, "가리기"),
        h("button.link", {type: "button", onclick: safely(async e => {
          if (e.target.dataset.sure) { await api("DELETE", `/api/posts/${p.id}`); toast("삭제했습니다."); return after(); }
          e.target.dataset.sure = 1; e.target.textContent = "정말 지우기"; })}, "지우기")]
      : h("button.link", {type: "button", onclick: e => {
          const s = h("select", {"aria-label": "신고 이유"}, ME.report_reasons.map(r => h("option", {}, r)));
          e.target.replaceWith(h(".row", {}, s, btn("신고하기", safely(async ev => { await api("POST", `/api/posts/${p.id}/report`, {reason: s.value}); toast("신고가 접수되었습니다."); ev.target.parentNode.remove(); }), "small")));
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
      const head = h(".bd-head", {}, tag(p.category), p.context && h("small.bd-ctx", {}, p.context), p.edited && h("small.bd-ctx", {}, "고침"));
      let art; art = p.gone ? h("article.sheet", {}, h("h3", {}, p.title), h("p", {}, "삭제된 글입니다."))
        : h("article.sheet.bd-post", {}, head, h("h3", {}, p.title), h(".row.bd-by", {}, by(p)), h("p.body", {}, p.body),
          p.images?.length ? h(".bd-gallery", {}, p.images.map((x, i) => h("a", {href: IMG(x), target: "_blank", rel: "noopener"}, h("img", {src: IMG(x), alt: `붙인 사진 ${i + 1}`, loading: "lazy"})))) : null,
          h(".bd-actions", {}, likeBtn(p, () => { seen = ""; load(); }), tools(p, list, () => art)));
      top.replaceChildren(art);
      answers.replaceChildren(h("h4.bd-count-h", {}, `답글 ${p.answers.length}개`), ...p.answers.map(a => { let box; box = h("article.sheet.reply", {}, h(".row.bd-by", {}, by(a), a.edited && h("small.bd-ctx", {}, "고침")), h("p.body", {}, a.body),
          h(".bd-actions", {}, likeBtn(a, () => { seen = ""; load(); }), tools(a, () => { seen = ""; load(); }, () => box))); return box; }),
        ...(p.answers.length ? [] : [h("p.none", {}, "아직 답글이 없습니다.")]));
    };
    const send = h("button.btn.main", {}, "답글 올리기"), gone = h("p.warn", {role: "alert", hidden: true}, "삭제된 글이라 답글을 등록할 수 없습니다. 작성한 내용은 아래에 있습니다.");
    const lost = () => { gone.hidden = false; send.disabled = true; send.dataset.gone = 1; };
    const form = h("form.sheet.bd-write", {onsubmit: safely(async e => {
      e.preventDefault(); send.disabled = true;
      try { await api("POST", `/api/posts/${id}/replies`, {body: text.value}); text.value = kept.body = ""; await load(); }
      catch (e) { if (e.status === 404) return lost(); throw e; } finally { send.disabled = !!send.dataset.gone; }
    })}, gone, h("label", {for: "ra"}, "답글 쓰기"), text, realName(), h("div", {}, send));
    pane.replaceChildren(h(".col", {}, h("div", {}, btn("목록", list, "small")), top, answers, form));
    await load(); poll(load);
  });
  start.ask ? write(start) : start.open ? read(start.open) : list();
  return d;
}

/* ---- 다쳤거나 위험할 때 ---- */
/* 매뉴얼의 글이 아니라 앱의 안내. 119 안내는 언제나 있고 회사 연락처는 그 아래에 더한다 */
const callHelp = (help, contact) => h("p.alarm", {role: "alert"}, h("b", {}, "사람이 다쳤거나 위험하면 답을 기다리지 마세요."), " " + help, contact && h("span.contact", {}, h("b", {}, "회사 비상 연락처"), " " + contact));
const rescued = (R, card, asked) => {
  const by = new Map(); for (const x of R.sections) by.get(x.manual_id)?.push(x) ?? by.set(x.manual_id, [x]);
  const all = [...by.values()], open_ = all.filter(L => L[0].open), rest = all.filter(L => !L[0].open), lack = R.none.length + R.unset.length;
  return h("section.answer.rescue", {}, h("h4", {}, all.length ? "매뉴얼의 응급 절" : "등록된 응급 매뉴얼이 없습니다"),
    open_.length > 0 ? h("p.note", {}, asked && rest.length ? "관련 매뉴얼입니다. 상황이 다르면 아래에서 다른 제목을 고르고, 없으면 맨 위의 안내를 따르세요." : "제목이 지금 상황과 맞는지 확인하세요. 맞는 내용이 없으면 맨 위의 안내를 따르세요.") : rest.length > 0 && h("p", {}, (asked ? "" : "") + "지금 상황에 맞는 제목을 누르세요."),
    open_.flat().map(card), rest.map(L => h("details.manual", {}, h("summary", {}, h("b", {}, L[0].title), h("small", {}, L.map(x => x.head).join(", "))), L.map(card))),
    lack > 0 && h("details", {}, h("summary", {}, `응급 절이 없거나 정하지 않은 매뉴얼 ${lack}개`), R.none.length > 0 && h("p.note", {}, `응급 절이 없는 매뉴얼: ${R.none.join(", ")}`), R.unset.length > 0 && h("p.note", {}, `담당자가 응급 절을 아직 정하지 않은 매뉴얼: ${R.unset.join(", ")}`))); };
const LATER = "개정 검토 중. 급하면 담당자에게 확인하세요";
/* 긴 절이면 먼저 할 일과 물음에 맞는 줄을 위에 한 번 더 보인다. 원문은 그 아래에 빠짐없이 있다 */
const urgent = x => x.first?.length > 0 && h("div.first", {}, h("b", {}, "먼저 볼 줄"), x.first.map(t => h("p", {}, t)));
/* 같은 일을 하라는 글과 하지 말라는 글이 때에 따라 갈릴 때. 어느 한쪽으로 답하지 않고 하지 말라는 때부터 나란히 보인다 */
const sides = V => V?.length > 0 && h("section.fork.varies", {}, h("h4", {}, "때에 따라 다릅니다"), h("p", {}, "상황에 따라 해도 되는 경우와 안 되는 경우가 다릅니다. 확실하지 않으면 하지 말고 담당자에게 확인하세요."),
  h("ul", {}, V.map(x => h("li" + (x.ban ? ".ban" : ""), {}, h("b", {}, x.when ? near(x.when) : "언제인지 적혀 있지 않음"), bookOf(x), h("p", {}, x.text), h("small", {}, `${x.title} v${x.version}, ${x.section}`), x.pending && h("p.closed", {}, LATER)))));
const whenIn = s => s.when && h("p.note", {}, h("b", {}, near(s.when)));      // 줄인 줄에 있던 본문 속 제목
const plain = x => h("section.found", {}, h("h4", {}, x.head), bookOf(x), urgent(x), h("small", {}, `${x.title} v${x.version}${x.page ? `, ${x.page}쪽` : ""}`), x.pending && h("p.closed", {}, LATER), x.lines.map(s => [whenIn(s), s.lead && h("p.note", {}, s.lead), h("p", {}, s.text)]));
const AID = "다쳤거나 위험해요", aidButton = () => h("button.nav.aid", {type: "button", onclick: aidNow}, AID);
async function aidNow() {      // 119 안내는 서버를 기다리지 않는다. 서버가 멈춰도 나온다
  const top = h("div", {}, callHelp(HELP)), rest = h(".stack", {}, h("p", {}, "불러오는 중입니다."));
  open(AID, h(".pane", {}, h(".doc", {}, top, rest)));
  const load = async quiet => {                    // 처음에는 로그인이 끝났어도 로그인 창이 119 안내를 가리지 않게 조용히 묻는다
    try { const r = await api("GET", "/api/rescue", null, quiet === true, 8000); if (r.contact) top.replaceChildren(callHelp(r.help, r.contact)); rest.replaceChildren(rescued(r.rescue, plain)); }
    catch (e) { rest.replaceChildren(h("p.warn", {}, "응급 매뉴얼을 불러오지 못했습니다. 위의 안내를 바로 따르세요."), h("div", {}, btn("다시 가져오기", load, "small"))); }
  };
  await load(true);
}

/* ---- 우편함, 책장, 화면 ---- */
const refresh = () => document.querySelector(".world") ? world() : document.querySelector(".dash") && home();
const mailbox = safely(async () => {
  const L = await api("GET", "/api/letters");
  open("매뉴얼 개정 소식", h(".pane", {}, h(".doc", {}, L.length ? L.map(l => h("details.sheet", {open: !l.read},
    h("summary", {}, h("b", {}, `${l.read ? "" : "새 소식: "}${l.title} v${l.version}`), l.knew ? ` ${l.change_note}` : " 처음 볼 수 있게 된 매뉴얼"),
    !l.knew && h("p", {}, "새로 공개된 매뉴얼입니다. 전체 내용을 확인하세요."),
    bookOf({title: l.title, book: l.book}), l.changes.map(c => h("div", {}, h("h3", {}, c.key, c.added && " (새로 생김)"), h("p", {}, c.parts.map(p => p.new && p.text.trim() ? h("mark", {}, p.text) : p.text)), c.before.length > 0 && h("div.was", {}, h("b", {}, "변경 전"), c.before.map(s => h("p", {}, h("del", {}, s)))))),
    l.removed.length > 0 && h("p", {}, `없어진 절: ${l.removed.join(", ")}`), h("p.note", {}, `${l.published}${l.knew ? " 공개. 노란색: 변경된 내용" : " 공개."}`),
    !l.read && h("div.seen", {}, h("button.btn.main", {type: "button", onclick: safely(async e => { const b = e.currentTarget; await api("POST", `/api/letters/${l.id}/read`); l.read = true; b.replaceWith(h("p", {role: "status"}, "확인했습니다.")); checkNews(); })}, "확인했습니다"), h("small", {}, "확인 여부와 시각은 운영자에게 표시됩니다."))))
    : h("p.none", {}, "개정 소식이 없습니다."))), refresh);
});
/* 질문 하나의 답을 out 에 그린다. 매뉴얼 찾기와 AI 질문방이 함께 쓴다.
   on: read(매뉴얼, 절) 원문 열기, live() 아직 이 답을 보고 있는지, leave() 다른 화면으로 갈 때 창 닫기 */
const findAnswer = safely(async (asked, out, on, again = false) => {
      const {read, live, leave} = on, r = await api("POST", "/api/search", {question: asked}); if (!live()) return;
      /* 답을 지어 보여 주지 않고 매뉴얼 원문을 적힌 차례대로 보인다. 노란 줄은 찾은 문장일 뿐 맞다는 뜻이 아니다 */
      const cut = (n, x) => n > 0 && h("button.link", {type: "button", onclick: () => read(x.manual_id, x.section)}, `문장 ${n}개를 줄였습니다. 절 전체 보기`);
      const card = x => h("section.found", {}, h("h4", {}, x.head), bookOf(x), urgent(x), h("small", {}, `${x.title} v${x.version}${x.page ? `, ${x.page}쪽` : ""}`), x.pending && h("p.closed", {}, LATER), cut(x.before, x),
        x.lines.map(s => [cut(s.skipped, x), whenIn(s), s.lead && h("p.note", {}, s.lead), h("p", {}, s.mark ? h("mark", {}, s.text) : s.text)]), cut(x.after, x), h("div", {}, btn("이 절 열기", () => read(x.manual_id, x.section), "small")));
      /* 같은 물건을 다루는 같은 매뉴얼의 다른 절. 때가 다르면 할 일이 반대일 수 있어, 원문을 다 펼치지 못해도 있다는 것은 늘 알린다 */
      const kinName = K => `「${K.words.join("」, 「")}」`;
      const kinFirst = K => K?.first.length > 0 && h("section.kin.ban", {}, h("h4", {}, `${kinName(K)} 관련 금지 사항`), h("p", {}, "제목이 지금 상황과 맞는지 확인하세요."), K.first.map(card));
      const kinRest = K => { if (!K || !K.also.length && !K.more.length) return null;
        const all = K.more.length <= 5, top = K.more.filter(x => all || x.ban).slice(0, 5), left = K.more.filter(x => !top.includes(x)), quiet = left.filter(x => x.ban).length;      // 하지 말라는 글이 있는 절은 접지 않는다
        const line = x => h("div", {}, btn(x.head, () => read(x.manual_id, x.section), "small"), h("small", {}, ` ${x.title}, ${x.count}줄${x.ban ? ", 하지 말라는 글 있음" : ""}`)), loud = top.map(line), soft = left.map(line);
        return h("section.kin", {}, h("h4", {}, `${K.also.length || K.first.length || r.sections.length ? "이 매뉴얼의 다른 절" : "매뉴얼"}에도 ${kinName(K)} 이야기가 있습니다`), K.also.map(card), loud, soft.length > 0 && h("details", {}, h("summary", {}, `그 말이 나오는 절 ${soft.length}개 더 보기${quiet ? `. 하지 말라는 글이 있는 절 ${quiet}개` : ""}`), h(".stack", {}, soft))); };
      const some = r.sections.length > 0, ask = h("div", {}, btn("게시판에 물어보기", () => { leave(); board({ask: true, title: asked}); }, "main small"));
      const nothing = h(".sheet", {}, h("b", {}, "검색 결과가 없습니다"), h("p", {}, r.kin.words.length ? "정확히 맞는 내용은 없습니다. 아래 관련 항목을 확인하고, 확실하지 않으면 담당자에게 문의하세요." : "매뉴얼에 없는 내용입니다. 임의로 작업하지 말고 담당자에게 문의하세요."), ask);
      const LIMIT = 20, since = Date.now(), some_ = some || r.kin.words.length > 0 || r.kin.varies.length > 0, under = () => some ? " 비슷한 항목입니다." : some_ ? " 관련 항목입니다." : " 비슷한 항목도 없습니다.", below = some_ ? under() : "", say = h("p", {}, "매뉴얼을 찾고 있습니다." + below), said = h(".answer", {}, say), V = r.kin.varies;
      const letters = h(".stack", {}, ...[sides(V), kinFirst(r.kin), r.sections.map(card), kinRest(r.kin)].flat().filter(Boolean));
      /* 다친 사람이 답을 기다리거나 게시판에 묻고 있지 않게 맨 위에 둔다 */
      const alarm = a => { if (!a.hurt && !a.urgent || out.querySelector(".alarm, .rescue")) return;
        a.hurt || !V.length ? out.prepend(callHelp(r.help, r.contact), rescued(r.rescue, card, true)) : out.append(rescued(r.rescue, card, true)); };      // 해도 되는지 물은 것이면 때마다의 글이 응급 절보다 먼저다
      /* 양이나 시간에 따라 할 일이 갈리면 맞지 않는 쪽도 나란히 보인다. 더 위험할 때의 일이 먼저 온다 */
      const fork = L => { const sure = L.some(x => !x.mark); return h("section.fork", {}, h("h4", {}, "조건에 따라 할 일이 다릅니다"), h("p", {}, sure ? "질문에 해당하는 내용을 노란색으로 표시했습니다. 실제 수치가 다르면 다른 쪽을 따르세요." : "지금 상황에 맞는 쪽을 따르세요. 모르겠으면 맨 위의 내용을 따르세요."),
        h("ul", {}, L.map(x => h("li" + (x.mark ? ".on" : ""), {}, sure && h("small", {}, x.mark ? "질문에 맞는 쪽" : "다른 쪽"), h("b", {}, x.when), bookOf(x), h("p", {}, x.mark ? h("mark", {}, x.text) : x.text), h("small", {}, `${x.title} v${x.version}, ${x.section}`), x.pending && h("p.closed", {}, LATER))))); };
      out.replaceChildren(...(r.ticket ? [said] : some || V.length ? [] : [nothing]), letters); alarm(r); if (again) out.append(h("p.note", {role: "status"}, "개정된 매뉴얼로 다시 검색했습니다."));
      for (let i = 0; r.ticket && i < 120 && live(); i++) {
        await new Promise(f => setTimeout(f, i < 10 ? 500 : 1500));
        let a; try { a = await api("GET", `/api/search/${r.ticket}`); } catch (e) { if (!live()) return; throw e; }      // 새로 찾은 뒤에 온 앞 검색의 오류는 알리지 않는다
        if (!live()) return;
        if (a.state === "stale") return findAnswer(asked, out, on, true);      // 찾는 사이에 매뉴얼이 개정되거나 볼 수 있는 부서가 바뀌었다
        alarm(a);
        if (a.state === "waiting" && Date.now() - since > LIMIT * 1000)      // 끝나지 않는 화면을 보고 기다리지 않게 한다. 원문은 아래에 그대로 둔다
          return said.replaceChildren(h("p", {}, `${LIMIT}초 안에 찾지 못했습니다.` + under() + (some_ ? " 맞는 글인지 제목과 앞뒤를 직접 확인하세요." : " 확실하지 않으면 담당자에게 문의하세요.")), h("div", {}, btn("다시 찾기", () => findAnswer(asked, out, on), "small")), ask);
        if (a.state === "waiting") {
          const text = (Date.now() - since > 10000 ? "검색이 오래 걸리고 있습니다." : "매뉴얼을 찾고 있습니다.") + (a.ahead ? ` 앞에 ${a.ahead}명이 기다립니다.` : "") + under();
          if (say.textContent !== text) say.textContent = text; continue;
        }
        if (a.state === "busy") return said.replaceChildren(h("p", {}, "지금은 검색이 많아 늦어지고 있습니다." + under() + (some_ ? " 맞는 글인지 직접 확인하세요." : "")), h("div", {}, btn("다시 찾기", () => findAnswer(asked, out, on), "small")));
        if (a.state === "off") return some || V.length ? said.replaceChildren(h("p", {}, "매뉴얼에서 찾은 내용입니다. 지금 상황에 맞는지 제목과 앞뒤를 확인하세요."), ask) : said.replaceWith(nothing);
        const sick = r.hurt || a.urgent && !V.length, missing = h("p.closed", {}, h("b", {}, "매뉴얼에 이 상황에 맞는 내용이 없습니다."), " 먼저 맨 위의 안내대로 도움을 요청하세요.");
        /* 매뉴얼에 없는 응급이면 응급 절보다 먼저 그 사실을 알린다. 같은 물건의 다른 응급 절이 펼쳐져 있으면 그 일의 답으로 읽힐 수 있다 */
        const lost = () => { const list = out.querySelector(".rescue"); if (!list) return missing; if (r.rescue.sections.some(x => x.open)) missing.append(" 아래는 다른 응급 상황일 수 있으니, 지금 상황과 같을 때만 따르세요."); list.before(missing); return null; };
        if (a.state === "error") return said.replaceChildren(h("p", {}, "검색하지 못했습니다. 검색어를 바꿔 다시 시도하세요." + (some ? " 비슷한 항목입니다. 맞는 내용인지 확인하세요." : "")), h("div", {}, btn("다시 찾기", () => findAnswer(asked, out, on), "small")), ask);
        if (!a.sections.length && sick) return said.replaceChildren(...[lost()].filter(Boolean), ...(some ? [h("p", {}, "비슷한 항목입니다.")] : []));
        if (!a.sections.length) return some || V.length ? said.replaceChildren(h("p", {}, V.length ? "상황마다 내용이 다릅니다. 지금 상황을 먼저 확인하세요." : "매뉴얼에서 찾은 관련 항목입니다. 확실하지 않으면 담당자에게 문의하세요."), ask) : said.replaceWith(nothing);
        const found = a.found === "found", seen = new Set(a.sections.map(x => x.manual_id + x.section)), near = a.kin, told = new Set([...(near?.first || []), ...(near?.also || []), ...(near?.more || [])].map(x => x.manual_id + x.section)), rest = r.sections.filter(x => !seen.has(x.manual_id + x.section) && !told.has(x.manual_id + x.section));
        const key = x => `${x.manual_id}/${x.section}/${x.text || ""}`, join = (a, b) => { const has = new Set(a.map(key)); return [...a, ...b.filter(x => !has.has(key(x)))]; };
        const W = join(near?.varies || [], V), books = new Set(a.sections.map(x => x.manual_id)), apart = [...rest, ...r.kin.first.filter(x => !seen.has(x.manual_id + x.section) && !told.has(x.manual_id + x.section))].filter(x => !books.has(x.manual_id)).slice(0, 3), folded = rest.filter(x => !apart.includes(x));      // 첫 화면의 때가 갈리는 글과 다른 매뉴얼의 글은 AI가 고르지 않아도 지우거나 접지 않는다
        said.replaceChildren(...[sides(W), a.banned && !W.length && h("p.closed", {}, "금지된 작업입니다." + (a.banned === "except" ? " 예외가 있으니 아래 내용을 끝까지 확인하세요." : " 허용되는 경우가 따로 있을 수 있으니 아래 원문을 끝까지 확인하세요.")),
          found && a.urgent && (r.hurt || !W.length) && h("p", {}, "관련 응급 매뉴얼입니다."),
          !found && sick ? lost() : null,
          !found && sick ? h("p", {}, "관련 있을 수 있는 항목입니다. 지금 상황과 맞는지 확인하세요.") : h("p", {}, found ? "질문과 가까운 문장을 노란색으로 표시했습니다. 앞뒤의 조건과 예외도 확인하세요." : "관련 항목입니다. 제목과 앞뒤 내용을 확인하세요."), kinFirst(near), a.split.length > 1 && !W.length && fork(a.split), a.sections.map(card), kinRest(near), !found && ask].flat().filter(Boolean));
        letters.replaceChildren(...(apart.length ? [h("section", {}, h("h4", {}, "다른 매뉴얼"), apart.map(card))] : []), ...(folded.length ? [h("details", {}, h("summary", {}, `비슷한 항목 ${folded.length}개`), h(".stack", {}, folded.map(card)))] : []));
        return;
      }
});
const library = safely(async (tests = [], word = "") => {
  const L = await api("GET", "/api/manuals"), pane = h(".pane"), up = () => list(); let turn = 0, asked = word;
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
    const go = safely(async e => { e?.preventDefault(); asked = input.value.trim(); if (!asked) return; const mine = ++turn; await findAnswer(asked, out, {read, live: () => mine === turn && pane.isConnected && out.isConnected, leave: () => pane.closest("dialog").close()}); });
    pane.replaceChildren(h(".doc", {}, h("form.ask", {onsubmit: go}, h("label", {for: "mq"}, "무엇이 궁금한가요?"), h("div", {}, input, h("button.btn.main", {}, "찾기"))), out,
      tests.length > 0 && h("h3", {}, "퀴즈"), tests.length > 0 && h(".shelf", {}, tests.map(q => h("button.lib-card.quizcard", {type: "button", onclick: () => { pane.closest("dialog").close(); quiz(q.id); }}, h("b", {}, q.title), h("small", {}, q.done ? "풀었음" : `${q.count}문제`)))),
      h("h3", {}, "매뉴얼"), L.length ? h(".shelf", {}, L.map(m => h("button.lib-card", {type: "button", onclick: () => read(m.id)}, h("b", {}, m.title), h("small", {}, `v${m.version}`), h("small.at", {}, m.published))))
        : h("p.none", {}, "공개된 매뉴얼이 없습니다.")));
    if (asked) go(); else input.focus();
  };
  open("매뉴얼 찾아보기", pane, () => drop(up)); list();
});
function cinema(film, own = []) {
  const ours = own.map(e => h("figure.stack.film", {}, h("h3", {}, e.title), h("video", {controls: true, preload: "metadata", src: `/media/lounge/${e.id}`}), e.about && h("figcaption.note", {}, e.about)));
  open("휴게실 영상", h(".pane", {}, ours, !film.length && ours.length ? null : film.length ? film.map(e => h("figure.stack.film", {}, h("h3", {}, e.title),
    h("video", {controls: true, preload: "metadata", src: `/media/video/${e.id}.webm`}, h("track", {kind: "captions", srclang: "ko", label: "설명 글", src: `/media/video/${e.id}.vtt`})),
    h("figcaption.note", {}, `${e.manual_title} v${e.version}. 자막 영상`))) : h("p", {}, "등록된 영상이 없습니다.")));
}

/* ---- 매뉴얼 변경 알림 ----
   홈에서는 맨 위 줄로, 다른 화면에서는 아래쪽 알림으로 보인다. 채팅과 쪽지도 알리므로 15초마다 묻는다. 저절로 묻는 것이라 로그인을 이어 가게 하지 않는다 */
let NEWS = {manuals: [], mail: {count: 0}, chat: {count: 0}}, later = new Set(); const newsBar = h("aside.news", {role: "status"});
function drawNews() {
  const {manuals: M, mail} = NEWS, onHome = !!document.querySelector("main.dash"), box = [...document.querySelectorAll("dialog[open]")].at(-1), top = onHome && !box;
  for (const [k, n] of [["manual", M.length], ["mail", mail.count], ["chat", NEWS.chat.count]]) document.querySelectorAll(`[data-news=${k}]`).forEach(b => { let e = b.querySelector("em"); if (!e && n) b.append(e = h("em")); if (e) { e.textContent = n; e.hidden = !n && !b.closest(".counts"); } });
  const row = (key, title, text, go) => (top || !later.has(key)) && h("div", {}, h("p", {}, h("b", {}, title), h("span", {}, text)),
    h("button", {type: "button", onclick: () => { newsBar.remove(); go(); }}, "확인하기"), ...(top ? [] : [h("button.later", {type: "button", onclick: () => { later.add(key); drawNews(); }}, "나중에")]));
  const rows = [M.length > 0 && !box?.querySelector(".seen") && row("m" + M.map(x => x.id), "매뉴얼이 변경되었습니다.", M[0].title + (M.length > 1 ? ` 외 ${M.length - 1}건` : ""), mailbox),
    mail.count > 0 && !box?.querySelector(".notes") && row("n" + mail.id, `쪽지 ${mail.count}통이 왔습니다.`, mail.text, notes),
    NEWS.chat.count > 0 && !box?.querySelector(".chat") && row("c" + NEWS.chat.key, NEWS.chat.invited ? "채팅방에 초대받았습니다." : `새 메시지 ${NEWS.chat.count}개`, NEWS.chat.name, () => { document.querySelectorAll("dialog[open]").forEach(x => x.querySelector(".chat") && x.close()); chat(NEWS.chat.room); })].filter(Boolean);
  if (!rows.length) return newsBar.remove();
  newsBar.className = "news" + (top ? " top" : ""); newsBar.replaceChildren(...rows);
  if (top) document.body.prepend(newsBar); else (box || document.body).append(newsBar);
}
async function checkNews() { if (PREVIEW || !ME || document.hidden) return; try { NEWS = await api("GET", "/api/news", undefined, true); drawNews(); } catch { /* 다음 차례에 다시 묻는다 */ } }
/* ---- 쪽지 ---- 운영자가 보낸 것과 내가 보낸 답. 실시간 대화가 아니라 한 통씩 읽고 쓴다 */
const notes = safely(async () => {
  const list = h("ul.nt-list"), text = h("textarea", {rows: 4, maxlength: 2000, required: true, placeholder: "내용", "aria-label": "쪽지 내용"}), send = h("button.btn.main.small", {}, "보내기");
  const draw = L => list.replaceChildren(...(L.length ? [...L].reverse().map(m => h("li" + (!m.mine && !m.read ? ".new" : ""), {}, h("div", {}, h("b", {}, m.mine ? "보낸 쪽지" : "운영자가 보낸 쪽지"), h("small", {}, when(m.at, true) + (m.mine ? (m.read ? ", 읽음" : ", 안 읽음") : ""))), h("p", {}, m.body))) : [h("li.none", {}, "주고받은 쪽지가 없습니다.")]));
  const L = await api("GET", "/api/messages"), last = L.filter(m => !m.mine && !m.read).at(-1); draw(L);
  open("쪽지", h(".pane", {}, h(".notes", {}, list, !ME.admin && h("details", {}, h("summary", {}, "운영자에게 쪽지 쓰기"), h("form", {onsubmit: safely(async e => { e.preventDefault(); if (send.disabled) return; send.disabled = true; try { draw(await api("POST", "/api/messages", {body: text.value})); text.value = ""; toast("보냈습니다."); } finally { send.disabled = false; } })}, text, h("div", {}, send))))), refresh);
  if (last) { await api("POST", `/api/messages/${last.id}/read`); checkNews(); }
});
/* ---- 채팅 ----
   한 창에 AI 질문, 실시간 상담(정해진 담당자), 직원끼리의 1:1 과 단체방을 모은다. 홈과 회사 화면 오른쪽 아래 아이콘으로 연다. 창이 열려 있는 동안 2초마다 새 글을 받는다 */
/* 배너 바탕이 밝으면 글을 검게 한다 */
const light = c => { const [r, g, b] = [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16)); return r * .3 + g * .59 + b * .11 > 150; };
/* 운영자가 설정에서 꾸민 로고 */
const logo = b => [b.show !== "text" && b.image && h("img", {src: `/brand/image?v=${b.image}`, alt: b.show === "image" ? b.name : ""}), (b.show !== "image" || !b.image) && h("span", {}, b.name)];
const chatFab = h("button.ch-fab", {type: "button", "aria-label": "채팅 열기", title: "채팅", "data-news": "chat", onclick: () => chat()}, svgIcon("M4 5h16v11H10l-5 4v-4H4zM8 9.5h8M8 12.5h5"));
function chatIcon(node) { if (!PREVIEW && ME && (node.matches(".dash") || node.querySelector(".world") || node.matches(".world"))) document.body.append(chatFab); else chatFab.remove(); }
const TALKED = [];      // AI 질문방에서 주고받은 것. 서버에 남기지 않고 이 화면을 닫으면 사라진다
const chat = safely(async (start = null) => {
  let here = null, turn = 0, tick = () => {}; const side = h("nav.ch-side", {"aria-label": "채팅방 목록"}), main = h("section.ch-main"), box = h(".chat", {}, side, main);
  const d = open("채팅", box, () => { clearInterval(timer); refresh(); checkNews(); }), alive = () => d.isConnected; d.classList.add("ch-win"); d.addEventListener("click", e => { if (e.target === d) d.close(); });
  const back = () => btn("목록", () => { here = null; turn++; tick = () => {}; box.classList.remove("in"); drawSide(); }, "small ch-back");
  const head = (title, sub, ...more) => h("header", {}, back(), h("div", {}, h("h3", {}, title), h("small", {}, sub)), ...more);
  const enter = key => { here = key; box.classList.add("in"); drawSide(); return ++turn; };
  const down = L => { L.scrollTop = L.scrollHeight; }, near = L => L.scrollHeight - L.scrollTop - L.clientHeight < 80;
  /* 글쓰기 칸. Enter 로 보내고 Shift+Enter 로 줄을 바꾼다. 한글을 조합하는 중의 Enter 는 보내지 않는다 */
  const writer = (label, most, send) => {
    const text = h("textarea", {rows: 1, maxlength: most, placeholder: label, "aria-label": label, onkeydown: e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } }}), go = h("button.btn.main", {}, "보내기");
    const form = h("form.ch-write", {onsubmit: safely(async e => { e.preventDefault(); const body = text.value.trim(); if (!body || go.disabled) return; go.disabled = true; try { await send(body, () => { text.value = ""; }); } finally { go.disabled = false; if (form.isConnected) text.focus(); } })}, text, go);
    form.lock = (no, why) => { text.disabled = go.disabled = no; text.placeholder = no ? why : label; }; return form;
  };
  const dayOf = t => { const x = new Date(t); return `${x.getFullYear()}년 ${x.getMonth() + 1}월 ${x.getDate()}일`; }, clock = t => new Date(t).toLocaleTimeString("ko-KR", {hour: "numeric", minute: "2-digit"});
  const bubbles = (L, row) => { let day = ""; return L.flatMap(m => { const k = dayOf(m.at), out = k !== day ? [h("li.day", {}, k)] : []; day = k; return [...out, row(m)]; }); };

  /* AI 질문방 */
  const aiRoom = () => {
    const mine = enter("ai"), list = h("ol.mail.ch-list", {"aria-live": "polite"}), open_ = (id, section) => manualAt(id, section);
    const hello = h("li", {}, h("small", {}, "AI"), h("p", {}, "작업 방법이나 안전 수칙을 물어보세요. 등록된 매뉴얼에서 찾아 원문으로 답합니다. 매뉴얼에 없는 내용은 없다고 알려 드립니다."));
    list.append(hello, ...TALKED);
    const form = writer("예: 배전반 청소 전에 무엇을 확인하나요?", 200, async (q, clear) => {
      if (q.length < 2) return toast("2자 이상 입력하세요.");
      clear(); const out = h(".stack"), a = h("li.ai", {}, h("small", {}, "AI"), h("div.ai-say", {}, out)), mineSaid = h("li.by-me", {}, h("p", {}, q));
      TALKED.push(mineSaid, a); if (TALKED.length > 40) TALKED.splice(0, 2); list.append(mineSaid, a); list.scrollTop = mineSaid.offsetTop - list.offsetTop - 8;
      await findAnswer(q, out, {read: open_, live: () => alive() && out.isConnected, leave: () => d.close()}); if (!out.childNodes.length) out.append(h("p", {}, "답을 찾지 못했습니다. 다시 물어보세요."));
    });
    main.replaceChildren(head("AI에게 질문", "24시간. 질문은 저장되지 않습니다."), list, form); if (mine === turn) form.querySelector("textarea").focus();
  };

  /* 직원끼리의 1:1, 단체방, 담당자 상담. 모두 같은 화면을 쓴다 */
  const room = async id => {
    const mine = enter(id), list = h("ol.mail.ch-list", {"aria-live": "polite"}), title = h("div"), tools = h(".row"), extra = h(".ch-extra"), info = h("p.ch-note", {hidden: true}), path = `/api/chat/rooms/${id}`; let L = [], rev = -1, more = false, reads = [], group = false;
    const twice = (t, sure, go) => { const b = h("button.link", {type: "button", onclick: safely(async () => { if (b.dataset.sure) return go(); b.dataset.sure = 1; b.textContent = sure; setTimeout(() => { delete b.dataset.sure; b.textContent = t; }, 4000); })}, t); return b; };
    const act = (what, id) => async () => { await api("POST", `${path}/${what}`, {id}); await full(); drawSide(); };
    const people = r => h("div", {}, h("h4", {}, `참여자 ${r.people.length}명`), h("ul.ch-people", {}, r.people.map(p => h("li", {}, h("span", {}, p.name, h("small", {}, ` ${p.department}${p.owner ? ", 방장" : ""}${p.me ? ", 나" : ""}`)), r.mine && !p.me && h(".row", {}, twice("방장 넘기기", "정말 넘기기", act("host", p.id)), twice("내보내기", "정말 내보내기", act("kick", p.id)))))));
    /* 누구나 초대한다. 1:1 에서 초대하면 두 사람의 대화는 그대로 두고 새 단체방이 생긴다 */
    const inviting = r => { const box = h("div", {}, h("h4", {}, "초대할 사람"), h("p.note", {}, group ? "초대한 뒤의 대화부터 보입니다." : "함께 쓰는 새 단체방이 생깁니다. 지금 대화는 새 방에 보이지 않습니다."));
      picker(box, {many: true, skip: r.people.map(p => p.id), label: "초대", done: async ids => { if (group) { await api("POST", path + "/invite", {people: ids}); extra.dataset.on = ""; extra.replaceChildren(); toast("초대했습니다."); return full(false, true); } const n = await api("POST", "/api/chat/rooms", {name: "", people: [...r.people.filter(p => !p.me).map(p => p.id), ...ids]}); await room(n.id); }}); return box; };
    const manage = r => h("form.ch-form", {onsubmit: safely(async e => { e.preventDefault(); await api("PATCH", path, {name: new FormData(e.currentTarget).get("name")}); toast("바꿨습니다."); extra.dataset.on = ""; extra.replaceChildren(); await full(); drawSide(); })},
      h("h4", {}, "방 설정"), h("label", {}, "방 이름", h("input", {name: "name", type: "text", maxlength: 30, required: true, value: r.name})), h("p.note", {}, "내보내기와 방장 넘기기는 ‘참여자’에 있습니다."), h(".row", {}, h("button.btn.small.main", {}, "저장"), twice("방 닫기", "정말 닫기 (모두 나가게 됩니다)", async () => { await api("POST", path + "/close", {}); toast("방을 닫았습니다."); lobby(); })));
    const unread = m => reads.filter(n => n < m.id).length;
    const line = m => m.notice ? h("li.day", {}, m.body) : h("li" + (m.mine ? ".by-me" : ""), {}, !m.mine && group && h("small", {}, h("b", {}, m.name), m.department && ` ${m.department}`), h("p" + (m.gone ? ".gone" : ""), {}, m.gone ? "삭제된 글입니다." : m.body), h("small", {}, !m.gone && h("i.ch-un", {"data-id": m.id, title: "아직 읽지 않은 사람"}, unread(m) || ""), clock(m.at), !m.gone && " ", !m.gone && (m.mine ? twice("삭제", "정말 삭제", async () => { await api("DELETE", `/api/chat/messages/${m.id}`); await full(); })
      : h("button.link", {type: "button", onclick: e => { const s = h("select", {"aria-label": "신고 이유"}, ME.report_reasons.map(x => h("option", {}, x))); e.target.replaceWith(s, h("button.link", {type: "button", onclick: safely(async ev => { await api("POST", `/api/chat/messages/${m.id}/report`, {reason: s.value}); toast("신고가 접수되었습니다."); s.remove(); ev.target.remove(); })}, "신고하기")); }}, "신고"))));
    const count = r => { reads = r.reads; list.querySelectorAll(".ch-un").forEach(i => { const t = String(unread({id: +i.dataset.id}) || ""); if (i.textContent !== t) i.textContent = t; }); };
    const paint = stay => { const top = more && h("li.none", {}, btn("이전 대화 보기", safely(async () => { const r = await api("GET", `${path}?before=${L[0].id}`), was = list.scrollHeight; L = [...r.messages, ...L]; more = r.more; paint(false); list.scrollTop = list.scrollHeight - was; }), "small")); list.replaceChildren(...[top, ...(L.length ? bubbles(L, line) : [h("li.none", {}, "아직 대화가 없습니다.")])].filter(Boolean)); if (stay) down(list); };
    const mark = async quiet => { const last = L.at(-1); if (last) await api("POST", path + "/read", {id: last.id}, quiet); };
    const full = async (quiet = false, stay = near(list)) => { const r = await api("GET", path, undefined, quiet); if (mine !== turn) return; const old = L.length && r.messages.length ? L.filter(m => m.id < r.messages[0].id) : []; L = [...old, ...r.messages]; more = old.length ? more : r.more; rev = r.rev; reads = r.reads; group = r.kind === "group";
      title.replaceChildren(h("h3", {}, r.kind === "desk" && r.mine ? `담당자 ${r.name}` : r.name), h("small", {}, group ? `${r.people.length}명` : r.department + (r.kind === "desk" && !r.mine ? ", 받은 상담" : "")));
      info.hidden = r.kind !== "desk"; info.textContent = r.kind !== "desk" ? "" : `상담 시간: ${r.hours}.${r.open ? "" : " 지금은 상담 시간이 아닙니다." + (r.mine ? " 글을 남기면 상담 시간에 답합니다." : "")} 두 사람만 볼 수 있습니다.`;
      const keep = extra.dataset.on; if (keep === "people") extra.replaceChildren(people(r)); else if (keep === "set" && !extra.contains(document.activeElement)) extra.replaceChildren(manage(r));
      const flip = (k, make) => () => { const on = extra.dataset.on !== k; extra.dataset.on = on ? k : ""; extra.replaceChildren(...(on ? [make(r)] : [])); };
      tools.replaceChildren(...(r.kind !== "desk" && !r.shut.includes("퇴사") ? [btn("초대", flip("invite", inviting), "small")] : []), ...(group ? [btn("참여자", flip("people", people), "small"), ...(r.mine ? [btn("설정", flip("set", manage), "small")] : [])] : []), ...(r.kind === "desk" ? [] : [twice("나가기", group ? "정말 나가기" : "정말 나가기 (대화가 사라집니다)", async () => { await api("POST", path + "/leave", {}); lobby(); })])); form.lock(!!r.shut, r.shut); paint(stay); await mark(quiet); };
    const form = writer("메시지", 1000, async (body, clear) => { await api("POST", path + "/say", {body}); clear(); await news(false, true); });
    let busy = null; const news = (quiet, stay) => busy = (busy || Promise.resolve()).catch(() => {}).then(async () => { const r = await api("GET", `${path}?after=${L.at(-1)?.id || 0}`, undefined, quiet); if (mine !== turn) return; if (r.rev !== rev || r.more) return full(quiet, stay ?? near(list)); form.lock(!!r.shut, r.shut); if (r.messages.length) { const at = stay ?? near(list); reads = r.reads; L.push(...r.messages); paint(at); await mark(quiet); } else count(r); });
    main.replaceChildren(h("header", {}, back(), title, tools), info, extra, list, form); await full(false, true); if (mine === turn && !form.querySelector("textarea").disabled) form.querySelector("textarea").focus(); drawSide();
    tick = async () => { try { await news(true); } catch (e) { if (mine !== turn || e.status !== 403 && e.status !== 404) return; toast(e.message); lobby(); } };
  };

  /* 사람 고르기. many 면 여러 명을 고른 뒤 단추를 누르고, 아니면 누르는 대로 넘어간다 */
  const picker = async (box, {many, skip = [], label, done}) => {
    const P = (await api("GET", "/api/chat/people")).filter(p => !skip.includes(p.id)), got = new Set(), find = h("input", {type: "search", placeholder: "이름, 부서", "aria-label": "사람 찾기", oninput: () => fill()}), list = h("div.ch-pick"), go = many && label && btn(label, safely(async () => { if (!got.size) return toast("사람을 고르세요."); go.disabled = true; try { await done([...got]); } finally { go.disabled = false; } }), "main small");
    const say = () => { if (go) go.textContent = got.size ? `${label} (${got.size}명)` : label; };
    const fill = () => { const w = find.value.trim().toLowerCase(), S = P.filter(p => !w || `${p.name} ${p.department}`.toLowerCase().includes(w)), D = [...new Set(S.map(p => p.department))];
      list.replaceChildren(...(S.length ? D.flatMap(d => [h("h4", {}, d), ...S.filter(p => p.department === d).map(p => many ? h("label", {}, h("input", {type: "checkbox", checked: got.has(p.id), onchange: e => { e.target.checked ? got.add(p.id) : got.delete(p.id); say(); }}), p.name) : h("button", {type: "button", onclick: safely(() => done(p.id))}, p.name))]) : [h("p.note", {}, "찾는 사람이 없습니다.")])); };
    fill(); box.append(find, list, ...(go ? [h("div", {}, go)] : [])); return got;
  };
  const lobby = () => { here = null; turn++; tick = () => {}; box.classList.remove("in"); main.replaceChildren(); return drawSide(); };
  const oneToOne = safely(async () => { const mine = enter("one"), box = h(".ch-form"); main.replaceChildren(head("1:1 채팅", "대화할 사람을 고르세요."), box); await picker(box, {done: async id => { const r = await api("POST", "/api/chat/direct", {id}); if (mine === turn) await room(r.id); }}); box.querySelector("input").focus(); });
  const make = safely(async () => { enter("new"); const name = h("input", {type: "text", maxlength: 30, placeholder: "비우면 참여자 이름으로 표시"}), box = h(".ch-form", {}, h("label", {}, "방 이름 (선택)", name), h("b", {}, "초대할 사람"));
    main.replaceChildren(head("단체방 만들기", "초대한 사람에게만 보입니다."), box); await picker(box, {many: true, label: "만들기", done: async people => { const r = await api("POST", "/api/chat/rooms", {name: name.value, people}); await room(r.id); }}); });
  const desk = safely(async () => { const w = await api("GET", "/api/chat"); if (!w.desk.who) { enter("desk"); return main.replaceChildren(head("실시간 상담", ""), h("p.none", {}, "상담 담당자가 아직 정해지지 않았습니다.")); } const r = await api("POST", "/api/chat/desk", {}); await room(r.id); });
  const go = r => safely(room)(r.id);
  let was = ""; const drawSide = async (quiet = true) => {
    const w = await api("GET", "/api/chat", undefined, quiet).catch(e => { if (!quiet) throw e; }); if (!w || !alive()) return; const key = JSON.stringify([w, here]); if (key === was) return; was = key;
    const item = (k, name, sub, n, onclick) => h("button.ch-item" + (here === k ? ".on" : ""), {type: "button", onclick}, h("b", {}, name), h("small", {}, sub), n > 0 && here !== k && h("em", {}, n)), D = w.desk;
    const sub = r => [!r.entered && "새로 초대됨", r.kind === "group" ? `${r.people}명` : r.department, r.last && when(r.last), r.text].filter(Boolean).join(", "), rows = L => L.map(r => item(r.id, r.name, sub(r), r.fresh, () => go(r)));
    const asked = w.rooms.filter(r => r.kind === "desk" && !r.mine), past = w.rooms.filter(r => r.kind === "desk" && r.mine), talk = w.rooms.filter(r => r.kind !== "desk");
    side.replaceChildren(...[h("p.ch-hi", {}, "무엇을 도와드릴까요?"), item("ai", "AI에게 질문", "24시간, 매뉴얼에서 찾아 답합니다", 0, aiRoom), item(D.room || "desk", "실시간 상담", D.who ? `${D.who.name}, ${D.text}${D.open ? "" : ", 지금은 닫힘"}` : "담당자 없음", D.fresh, desk),
      asked.length > 0 && h(".ch-h", {}, h("h3", {}, "받은 상담")), rows(asked), h(".ch-h", {}, h("h3", {}, "직원 채팅")), h(".ch-new", {}, btn("1:1 채팅", oneToOne, "small"), btn("단체방 만들기", make, "small")), !w.chat.open && h("p.note", {}, `지금은 채팅 시간이 아닙니다. (${w.chat.text})`), rows(talk),
      !talk.length && h("p.note", {}, "아직 대화가 없습니다."), past.length > 0 && h("h4", {}, "지난 상담"), rows(past)].flat().filter(Boolean));
  };
  let beat = 0, running = false; const timer = setInterval(async () => { if (document.hidden || running) return; running = true; try { await tick(); if (++beat % 2 === 0) await drawSide(); } catch { /* 다음 차례에 다시 묻는다 */ } finally { running = false; } }, 2000);
  await drawSide(false); if (!alive()) return; const w0 = start && (await api("GET", "/api/chat")).rooms.find(r => r.id === start); if (w0) await go(w0); else if (start) await room(start);
});
/* 매뉴얼의 한 절을 다른 창에 겹쳐 연다 */
const manualAt = safely(async (id, section) => { const d = await api("GET", `/api/manuals/${id}`), pane = h(".pane", {}, h("article.doc", {}, h("h2", {}, d.title), bookOf({...d, when: ""}), h("p.note", {}, `현행 v${d.version}, ${d.published} 공개`), d.sections.map(s => h("section" + (s.key === section ? ".hit" : ""), {}, h("h3", {}, s.key), s.page && h("p.note", {}, `${s.page}쪽`), s.pending && h("p.closed", {}, LATER), h("p", {}, s.body))))); open("매뉴얼", pane); pane.querySelector(".hit")?.scrollIntoView({block: "center"}); });
setInterval(checkNews, 15000); document.addEventListener("visibilitychange", checkNews);

/* ---- 시작 ---- */
/* 주소에 적힌 게임이나 퀴즈를 연다. 없으면 회사로 */
const resume = () => { const m = location.hash.match(/^#(ep|quiz)-(\d+)$/); const [e, r] = (sessionStorage.getItem("site") || "").split(":"); return m ? m[1] === "ep" ? episode(+m[2], e === m[2] ? +r : undefined) : quiz(+m[2]) : location.hash === "#company" ? goCompany() : home(); };
(async () => {
  try {
    ME = await api("GET", "/api/me");
    for (const [k, p] of Object.entries(ME.people)) NAMES[k] = k === "rookie" ? "나" : p.short;
    if (PREVIEW) return episode(PREVIEW);
    resume(); checkNews();
  } catch (e) { if (e.status !== 401) show(h("main.solo", {}, h("h1", {}, "열지 못했습니다"), h("p.lead", {}, e.message), btn("다시 열기", () => location.reload(), "main"))); if (e.status === 503) setTimeout(() => location.reload(), 5000); }
})();
