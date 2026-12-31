"use strict";
import {recover} from "./login.js";
import {cells} from "./cells.js";
const $ = id => document.getElementById(id);
const D = JSON.parse($("data")?.textContent || "{}");
const h = (tag, props = {}, ...kids) => { const [n, ...c] = tag.split("."), e = document.createElement(n || "div"); if (c.length) e.className = c.join(" ");
  for (const [k, v] of Object.entries(props)) if (v != null && v !== false) k.startsWith("on") ? e.addEventListener(k.slice(2), v) : typeof v === "string" && k !== "value" ? e.setAttribute(k, v) : e[k] = v;
  e.append(...kids.flat(9).filter(x => x != null && x !== false)); return e; };
const USER = +document.body.dataset.user;
let token = D.csrf || document.querySelector("[name=csrf]")?.value;
const renew = csrf => { token = csrf; document.querySelectorAll("[name=csrf]").forEach(e => e.value = csrf); };
async function call(method, url, body) {
  const form = body instanceof FormData;
  for (let again = false; ; again = true) {
    const r = await fetch(url, {method, headers: {"X-CSRF": token, ...(!form && {"Content-Type": "application/json"})}, body: form ? body : JSON.stringify(body)}).catch(() => null);
    const a = r ? await r.json().catch(() => ({})) : {error: "서버에 연결하지 못했습니다. 저장되지 않았으니 이 화면을 닫지 말고 다시 시도하세요."};
    if (r?.ok) return a;
    if (!again && (r?.status === 401 || a.code === "stale")) {
      const csrf = await recover(USER); if (csrf) { renew(csrf); continue; }
      return {error: "로그인이 만료되어 저장하지 못했습니다. 다시 누르면 로그인 창이 열립니다."};
    }
    return {error: a.error || (r.status === 413 ? "파일이 너무 큽니다." : "처리하지 못했습니다.")};
  }
}
/* 너무 큰 파일은 보내기 전에 알린다 */
const heavy = (files, each) => { const big = [...files].find(f => f.size > each * 1e6), sum = [...files].reduce((n, f) => n + f.size, 0);
  return big ? `‘${big.name}’ 파일이 ${each}MB를 넘습니다.` : sum > 190e6 ? "한 번에 올리는 파일이 모두 합해 190MB를 넘습니다. 나누어 등록하세요." : ""; };
let dirty = false; const saved = $("saved");
const mark = () => { dirty = true; if (saved) saved.textContent = "저장하지 않은 내용이 있습니다."; };
addEventListener("beforeunload", e => { if (dirty) e.preventDefault(); });

if ($("print")) $("print").onclick = () => print();
document.querySelectorAll("[data-area]").forEach(e => { const [x, y, w, t] = e.dataset.area.split(","); Object.assign(e.style, {left: x + "%", top: y + "%", width: w + "%", height: t + "%"}); });

/* 양식을 보내기 전에 저장소와 로그인을 먼저 확인한다. 멈춰 있거나 로그인이 끝났으면 보내지 않아 쓰던 글이 화면에 남는다 */
document.addEventListener("submit", async e => {
  const f = e.target, b = e.submitter; if (f.method !== "post" || e.defaultPrevented) return;
  if (f.dataset.go) { delete f.dataset.go; return; }
  e.preventDefault(); e.stopImmediatePropagation(); if (f.dataset.busy) return; f.dataset.busy = 1;
  const large = heavy([...f.querySelectorAll("input[type=file]")].flatMap(i => [...i.files]), 50), r = !large && await fetch("/api/me").catch(() => null);
  let ok = r?.ok, why = large || "서버가 응답하지 않아 저장하지 못했습니다. 화면을 닫지 말고 잠시 후 다시 시도하세요.";
  if (r?.status === 403) ok = true;                                  // 임시 비밀번호를 바꾸는 화면
  else if (r?.ok || r?.status === 401) {
    const me = r.ok ? await r.json() : {}, csrf = me.id === USER ? me.csrf : f.action.endsWith("/logout") ? "x" : await recover(USER); ok = !!csrf;
    if (csrf) renew(csrf); else why = "로그인이 끝났거나 다른 계정으로 바뀌어 보내지 않았습니다. 쓰던 내용은 이 화면에 그대로 있습니다.";
  }
  f.querySelector(".down")?.remove();
  /* 개정본: 올리면 바로 멈출 콘텐츠를 먼저 보여 주고, 같은 글로 한 번 더 눌러야 올린다 */
  if (ok && f.dataset.stops) {
    const now = JSON.stringify([f.title.value, f.text.value]);
    if (f.told !== now) {
      const a = await call("POST", f.dataset.stops, {title: f.title.value, text: f.text.value});
      if (a.error) { ok = false; why = a.error; }
      else if (a.stops.length) {
        f.told = now; delete f.dataset.busy;
        f.append(h("div.warn.down.stack", {role: "alert"}, h("b", {}, `지금 올리면 콘텐츠 ${a.stops.length}개가 직원에게서 바로 멈춥니다`), h("p", {}, "근거로 쓴 절이나 그 윗절, 하위 절, 제목, 첫머리의 글이 바뀌었습니다. 검수자가 바뀐 글을 보고 ‘그대로 맞음’을 확인하면 다시 열립니다."),
          a.stops.map(s => h("details", {open: a.stops.length < 4}, h("summary", {}, h("b", {}, s.name)), s.changes.map(c => h("div.twocol", {}, h("div", {}, h("b", {}, "전"), h("p.pre", {}, c.old || "없던 글")), h("div", {}, h("b", {}, "후"), h("p.pre", {}, c.new || "없어진 글")))))),
          h("p", {}, `그대로 올리려면 ‘${b.textContent.trim()}’를 한 번 더 누르세요. 아직 올리지 않았습니다.`)));
        return f.querySelector(".down").scrollIntoView({block: "center"});
      }
    }
  }
  delete f.dataset.busy;
  if (ok) { f.dataset.go = 1; f.requestSubmit(b); setTimeout(() => delete f.dataset.go); return; }
  f.append(h("p.warn.down", {role: "alert"}, why));
  f.querySelector(".down").scrollIntoView({block: "center"});
}, true);

/* 두 번 눌러야 하는 버튼 */
document.addEventListener("click", e => {
  const b = e.target.closest("button[data-sure]"); if (!b) return;
  if (b.dataset.asked) { dirty = false; return; }
  e.preventDefault(); b.dataset.asked = 1; const old = b.textContent; b.textContent = b.dataset.sure;
  setTimeout(() => { delete b.dataset.asked; b.textContent = old; }, 4000);
});

/* 사진을 더 올릴 때 고치던 이름과 종류를 함께 보낸다. 자동 저장이 아니라 올리는 양식에 실어 보낸다 */
$("more")?.addEventListener("formdata", e => { if ($("named")) for (const [k, v] of new FormData($("named"))) if (/^(name|kind|was)_/.test(k)) e.formData.append(k, v); });

/* 오래 걸리는 일 지켜보기 */
const wait = $("waiting");
if (wait) {
  let first;
  const look = async () => {
    const r = await fetch(wait.dataset.url, {headers: {"X-Quiet": "1"}}).catch(() => null);
    if (r?.status === 401) return location.reload();
    if (r?.ok) {
      const s = await r.json(), key = JSON.stringify(s.key); first ??= key;
      if (key !== first || !s.busy) return location.reload();      // 화면이 뜨는 사이에 이미 끝났을 수도 있다
      const text = s.progress.filter(Boolean).at(-1); if (text && $("progress")) $("progress").textContent = text;
    }
    setTimeout(look, 1500);
  };
  look();
}

/* 검수할 영상은 처음부터 끝까지 재생해야 공개할 수 있다. 본 자리는 서버도 흐른 시간과 견준다 */
const film = $("film");
if (film && !film.dataset.done) {
  let top = +film.dataset.at || 0, told = 0, busy = false, over = false; const say = t => $("film_say").textContent = t, back = why => { film.currentTime = top; say(why); };
  const tell = async () => {
    if (busy || over) return;
    busy = true; told = performance.now();
    const end = film.ended, a = await call("POST", film.dataset.url, {film: film.dataset.film, at: end ? film.duration : film.currentTime}); busy = false;
    if (a.error) { film.pause(); return say(a.error); }
    if (a.done) { over = true; for (const x of [document.querySelector("[name=watched_ok]"), $("film_go")]) x.disabled = false; return say("영상을 끝까지 재생했습니다. 자막이 매뉴얼과 맞으면 아래 칸에 표시하고 공개해 주세요."); }
    if (a.why) { top = a.at; back(a.why); } else if (film.ended && !end) tell();
  };
  film.addEventListener("seeking", () => { if (!over && film.currentTime > top + .5) back("아직 보지 않은 곳으로 건너뛸 수 없습니다."); });
  film.addEventListener("timeupdate", () => { if (over || film.seeking || film.currentTime > top + 2.5) return; top = Math.max(top, film.currentTime); if (performance.now() - told > 1000) tell(); });
  film.addEventListener("play", tell); film.addEventListener("ended", tell);
  film.addEventListener("ratechange", () => { if (!over && film.playbackRate > 1) { film.playbackRate = 1; say("끝까지 한 번 볼 때까지는 빨리 돌릴 수 없습니다."); } });
}

/* ---- 매뉴얼 파일 읽기 ---- */
/* 파일 이름에서 제목만 남긴다. 판 번호는 앱이 붙이므로 「v1」, 「2판」, 「최종」 같은 끝말은 뺀다 */
const bareTitle = name => { let t = name.replace(/\.[^.]+$/, "").replace(/[_]+/g, " ").trim(), last; do { last = t; t = t.replace(/[\s\-(\[]*(?:(?:v|ver|버전|개정|제)\.?\s*\d+(?:\.\d+)*\s*(?:판|차)?|\d+(?:\.\d+)*\s*(?:판|차)|최종본?|수정본?|개정[판본]?|복사본|\(\d+\))[)\]]*$/i, "").trim(); } while (t !== last); return t.length > 1 ? t : last; };
if ($("drop")) {
  const read = $("read"), file = $("file");
  const load = async f => {
    if (!f) return;
    const large = heavy([f], 20); if (large) { read.className = "error"; return read.replaceChildren(h("p", {}, large)); }
    read.replaceChildren(h("p", {}, "파일을 읽고 있습니다.")); read.className = "";
    const body = new FormData(); body.append("file", f);
    const a = await call("POST", "/api/studio/extract", body);
    if (a.error) { read.className = "error"; read.replaceChildren(h("p", {}, a.error)); return; }
    $("text").value = a.text; $("read_text").open = true; $("text").scrollTop = 0; $("source_file").value = f.name; $("read_id").value = a.read_id;
    if ($("title") && !$("title").value) $("title").value = bareTitle(f.name);
    read.className = "warn"; $("kept")?.remove();
    read.replaceChildren(h("p", {}, `‘${f.name}’에서 ${a.text.length.toLocaleString()}자, ${a.sections.length}개 절을 읽었습니다.`), h("p", {}, a.sections.slice(0, 12).join(" / ") + (a.sections.length > 12 ? " …" : "")), ...a.notes.map(n => h("p", {}, n)), ...[joints(a.asks), edges(a.edges), unseen(a.hidden)].filter(Boolean));
  };
  /* 본문에 넣지 않은 줄. 안전에 관한 줄인지 앱이 가리지 않고 모두 펼쳐 보이고, 담당자가 둘 가운데 하나를 골라야 올릴 수 있다. 서버도 같은 것을 본다 */
  const settle = (name, list, title, about, one) => list.length ? h("fieldset.left.stack", {}, h("legend", {}, title), h("p", {}, about), list.map(one),
    h("div.stack", {}, [["picked", "넣을 줄을 골랐습니다"], ["none", "모두 빼도 됩니다"]].map(([v, t]) => h("label.check", {}, h("input", {type: "radio", name, value: v, required: true}), " " + t)))) : h("input", {type: "hidden", name, value: "empty"});
  const edges = list => settle("edges", list, `머리말과 바닥글 ${list.length}줄은 본문에 넣지 않았습니다. 모두 읽어 주세요`, "직원에게 필요한 줄만 넣으세요. 넣은 줄은 본문 맨 끝의 ‘머리말과 바닥글’ 절에 들어가고, 검수자에게 담당자가 따로 넣은 줄이라고 보입니다.", x => edge(x));
  const edge = x => { const say = h("p.note", {role: "status"}), t = $("text"), head = "# 머리말과 바닥글"; let out = true;
      const b = h("button.btn.small", {type: "button", onclick: () => {
        const rows = t.value.split("\n"), top = rows.lastIndexOf(head);
        if (out) { if (top < 0) rows.push(head); rows.push(x.text); }
        else {
          const at = top < 0 ? -1 : rows.indexOf(x.text, top);
          if (at < 0) return void (say.textContent = "본문에서 이 줄을 찾지 못했습니다. 아래 본문에서 직접 삭제하세요.");
          rows.splice(at, 1); if (!rows.slice(top + 1).some(r => r.trim())) rows.splice(top);
        }
        t.value = rows.join("\n"); out = !out; b.textContent = out ? "본문에 넣기" : "본문에서 빼기"; say.textContent = out ? "본문에서 뺐습니다." : "본문 맨 끝에 넣었습니다."; }}, "본문에 넣기");
      return h("div.joint", {}, h("p", {}, h("span.tag", {}, x.kind), " ", x.text), h("div", {}, b), say); };
  /* 원본 화면에 보이지 않던 글. 공개하면 안 되는 메모일 수 있어 담당자가 고른 것만 넣는다 */
  const unseen = list => settle("hidden", list, `원본 화면에 보이지 않던 글 ${list.length}곳. 모두 읽어 주세요`, "여기에만 보이고 직원에게는 나가지 않습니다. 매뉴얼에 필요한 글만 넣으세요.",
    x => { const say = h("p.note", {role: "status"}), b = h("button.btn.small", {type: "button", onclick: () => {
      const t = $("text"), rows = t.value.split("\n"), at = x.after ? rows.findIndex(r => r.includes(x.after)) : -1;
      rows.splice(at < 0 ? rows.length : at + 1, 0, x.text); t.value = rows.join("\n"); b.disabled = true; say.textContent = at < 0 ? "본문 맨 끝에 넣었습니다. 알맞은 자리로 옮기세요." : `‘${x.after.slice(0, 40)}’ 아래에 넣었습니다.`; }}, "본문에 넣기");
      return h("div.joint", {}, h("p", {}, h("span.tag.ask", {}, x.kind), " ", x.text), x.after && h("p.note", {}, `자리: ${x.after.slice(0, 60)}`), h("div", {}, b), say); });
  /* PDF에서 줄 끝만 보고는 한 문장인지 가릴 수 없는 곳. 담당자가 고르면 본문을 그대로 바꾼다 */
  const joints = asks => {
    if (!asks.length) return false; const text = $("text"), serious = asks.filter(x => !x.small), small = asks.filter(x => x.small);
    const one = (x, n) => { const say = h("p.note", {role: "status"}), name = `joint${n}${x.small ? "s" : ""}`, [a, b] = x.ways[2].split(/\n(?:.*\n)*/), cut = s => s.length > 60 ? "…" + s.slice(-60) : s;
      const pick = to => { if (to === x.now) return; const was = x.ways[x.now], at = text.value.indexOf(was);
        if (at < 0) return void (say.textContent = "본문에서 이 줄을 찾지 못했습니다. 아래 본문에서 직접 수정하세요.");
        text.value = text.value.replaceAll(was, () => x.ways[to]); x.now = to; say.textContent = "본문을 바꾸었습니다."; };
      return h("fieldset.joint", {}, h("legend.sr", {}, "끊긴 줄"), h("p.pre", {}, cut(a), h("br"), h("b", {}, b.length > 60 ? b.slice(0, 60) + "…" : b)),
        h("div.row", {}, ["붙여서 한 문장", "띄어서 한 문장", "따로인 두 줄"].map((t, i) => h("label.check", {}, h("input", {type: "radio", name, checked: i === x.now, onchange: () => pick(i)}), " " + t))), say); };
    const sure = (name, t) => h("label.check", {}, h("input", {type: "checkbox", required: true, name, value: "ok"}), " " + t);
    return h("div.stack", {},
      serious.length > 0 && h("div.stack", {}, h("h3", {}, `한 문장인지 확인할 줄 ${serious.length}곳`), h("p", {}, "줄바꿈이 불분명한 곳입니다. 원본과 비교해 선택하세요. 굵은 글씨가 다음 줄입니다."), serious.map(one), sure("joints", "위의 줄을 원본과 견주어 확인했습니다.")),
      small.length > 0 && h("div.stack", {}, h("details", {}, h("summary", {}, `띄어쓰기만 확인할 줄 ${small.length}곳`), small.map(one)), sure("spaces", "이어진 줄의 띄어쓰기를 확인했습니다.")));
  };
  $("text").oninvalid = () => { $("read_text").open = true; if (!$("text").value) { read.className = "error"; read.replaceChildren(h("p", {}, "매뉴얼 파일을 고르거나 아래 본문 칸에 내용을 입력하세요.")); } };
  document.querySelector(".form .btn.main").addEventListener("click", () => { if (!$("text").value.trim()) $("read_text").open = true; });
  file.onchange = () => load(file.files[0]);
  $("drop").ondragover = e => { e.preventDefault(); $("drop").classList.add("over"); };
  $("drop").ondragleave = () => $("drop").classList.remove("over");
  $("drop").ondrop = e => { e.preventDefault(); $("drop").classList.remove("over"); if (e.dataTransfer.files.length) { file.files = e.dataTransfer.files; load(file.files[0]); } };
  $("known").onclick = e => { const d = e.target.dataset.dept; if (!d) return; const i = $("departments"), have = i.value.split(",").map(x => x.trim()).filter(Boolean);
    i.value = (have.includes(d) ? have.filter(x => x !== d) : [...have, d]).join(", "); };
}

/* ---- 정리 자료 확인 ---- */
const factsBox = $("facts");
if (factsBox && D.items) {
  let {items, problems, whens, ask} = D; const fresh = new Set(D.fresh);
  const own = key => whens[key] ||= {}, put = (key, name, s, v) => { const o = own(key)[name] ||= {}; v === undefined ? delete o[s] : o[s] = v; mark(); };
  const dropped = (key, s) => (whens[key]?.drop || []).includes(s), drop = (key, s, on) => { const w = own(key); w.drop = (w.drop || []).filter(x => x !== s); if (on) w.drop.push(s); mark(); };
  const lineOf = (key, s) => ask.missing.find(x => x.section === key && x.sentence === s)?.line || s;      // ‘환기 완료’가 적힌 줄은 ‘가. 환기 완료’
  const vague = (key, s) => (ask.unsure[key] || []).includes(s) && whens[key]?.lines?.[lineOf(key, s)] === undefined;      // 제목인지 할 일인지 앱이 가릴 수 없는 줄
  const heading = (key, s) => whens[key]?.lines?.[lineOf(key, s)] ?? ((ask.titles[key] || []).includes(s) && !vague(key, s));
  const covered = (key, s) => items.some(f => f.source_section === key && (f.sentence === s || f.sentence.endsWith(" " + s)));
  /* 아직 정하지 않은 것: 빠진 줄, 어느 제목 아래인지 모르는 문장, 제목이 없는 절 */
  const lost = () => ask.missing.filter(x => !covered(x.section, x.sentence) && !heading(x.section, x.sentence) && !dropped(x.section, x.sentence));
  const torn = () => ask.torn.filter(x => covered(x.section, x.sentence) && whens[x.section]?.says?.[x.sentence] === undefined);
  const untold = () => ask.untold.filter(k => !whens[k]?.always && !whens[k]?.text);
  const kinds = f => h("select", {"aria-label": "종류", disabled: !D.editable, onchange: e => { f.kind = e.target.value; mark(); }}, Object.entries(D.kinds).map(([k, t]) => h("option", {value: k, selected: f.kind === k}, t)));
  const add = (section, sentence, text, quiet) => { const f = {id: "", kind: "rule", task: section.replace(/^[\d.\s)#]+/, "").slice(0, 60), order: null, text, source_section: section, sentence, page: null}; items.push(f); drop(section, sentence, false); if (!quiet) draw(); return f; };
  const row = f => h("div.fact" + (problems[f.id] ? ".wrong" : ""), {}, kinds(f),
    D.editable ? h("textarea", {rows: f.text.length > 60 ? 2 : 1, "aria-label": "내용", value: f.text, oninput: e => { f.text = e.target.value; mark(); }}) : h("p", {}, f.text),
    D.editable && h("button.btn.small", {type: "button", "aria-label": `‘${f.text.slice(0, 20)}’ 빼기`, onclick: () => { items = items.filter(x => x !== f); if (!items.some(x => x.source_section === f.source_section && x.sentence === f.sentence)) { drop(f.source_section, f.sentence, true); if (!ask.missing.some(x => x.section === f.source_section && x.sentence === f.sentence)) ask.missing.push({section: f.source_section, sentence: f.sentence}); } mark(); draw(); }}, "빼기"),
    problems[f.id] && h("p.why", {}, problems[f.id]),
    D.before?.[f.id] && D.before[f.id].text !== f.text && h("div.versus", {}, h("div", {}, h("small", {}, "지난 판에서 사람이 고쳐 쓴 글"), h("p", {}, D.before[f.id].text), h("small", {}, "그때의 매뉴얼 문장"), h("p.note", {}, D.before[f.id].sentence)), h("div", {}, h("small", {}, "이번에 새로 정리한 글"), h("p", {}, f.text)),
      D.editable && h("button.btn.small", {type: "button", onclick: () => { f.text = D.before[f.id].text; mark(); draw(); }}, "고쳐 쓴 글로 바꾸기")));
  const small = (text, onclick, more = {}) => h("button.btn.small", {type: "button", onclick: () => { onclick(); draw(); }, ...more}, text);
  /* 절마다 언제의 일인지. 제목으로 미리 채워 두고, 손대지 않으면 제목이 그대로 보인다 */
  const when = key => { const w = whens[key] || {}, need = untold().includes(key), bare = !D.names[key];
    if (bare && !need && !w.always && !w.text) return D.sections[key] ? h("p.note", {}, "본문 속 제목이 적용 상황으로 표시됩니다.") : h("p.note", {}, "매뉴얼 전체 제목입니다.");
    if (!D.editable) return h("p.note", {}, h("b", {}, "적용 상황 "), [D.names[key], w.always ? "(늘 지키는 일)" : w.text && w.text !== D.names[key] && `(${w.text})`].filter(Boolean).join(" ") || "정하지 않음");
    const id = "when-" + Object.keys(D.sections).indexOf(key);
    return h("div.when" + (need ? ".need" : ""), {}, h("label", {for: id}, bare ? "제목 없는 글의 적용 상황" : "적용 상황"),
      h("input", {type: "text", id, maxLength: 120, value: w.always ? "" : w.text || D.names[key], disabled: !!w.always, placeholder: w.always ? "늘 지키는 일" : D.names[key] || "예: 작업을 시작하기 전", oninput: e => { own(key).text = e.target.value; mark(); }, onchange: () => draw()}),
      h("label.check", {}, h("input", {type: "checkbox", checked: !!w.always, onchange: e => { if (e.target.checked) { own(key).always = true; delete own(key).text; } else delete own(key).always; mark(); draw(); }}), " 늘 지키는 일"),
      need ? h("p.why", {}, "제목이 없는 글입니다. 적용 상황을 입력하거나 ‘늘 지키는 일’을 선택하세요.")
        : !bare && (w.always || w.text && w.text !== D.names[key]) && h("p.note", {}, `매뉴얼에 적힌 제목은 지워지지 않습니다. 직원에게는 ‘${D.names[key]} (${w.always ? "늘 지키는 일" : w.text})’${w.always ? "로" : "처럼"} 보입니다.`)); };
  /* 정리에서 빠진 줄 하나를 어떻게 할지 */
  const choose = (key, s, x) => { const whole = !!x.line;
    const row = lineOf(key, s), body = () => { put(key, "lines", row, false); add(key, s, s); };
    if (vague(key, s) && !dropped(key, s)) return h("div", {}, h("p.note", {}, h("span.tag.new", {}, "제목인가요, 본문인가요?"), " 제목인지 본문인지 선택하세요. 이 줄은 아래 글과 함께 표시됩니다."),
      D.editable && h("div.row", {}, small("아래 글의 제목입니다", () => put(key, "lines", row, true)), small("할 일이나 하지 말 일을 적은 본문입니다", body)));
    if (heading(key, s)) return h("div", {}, h("p.note", {}, h("span.tag.soft", {}, "제목"), " 아래 글의 적용 상황으로 표시됩니다."), D.editable && small("제목이 아니라 본문입니다", body));
    if (dropped(key, s)) return h("div", {}, h("p.note", {}, h("span.tag.soft", {}, "빼기로 함"), " 검수자에게 뺀 줄로 보입니다."), D.editable && small("다시 정하기", () => drop(key, s, false)));
    return h("div", {}, h("p.note", {}, h("span.tag.new", {}, "정리에서 빠짐"), x.name && " 그림이나 표의 이름으로 보고 뺀 줄입니다. 할 일이나 기준을 적은 줄이면 넣으세요."),
      D.editable && h("div.row", {}, small("본문으로 넣기", () => add(key, s, s)), whole && small("아래 글의 제목입니다", () => put(key, "lines", row, true)), small("빼도 됩니다", () => drop(key, s, true)))); };
  /* 어느 제목 아래인지 앱이 가리지 못한 문장 */
  const under = x => { const set = whens[x.section]?.says?.[x.sentence], name = "torn" + ask.torn.indexOf(x);
    const mine = Object.entries(whens[x.section]?.lines || {}).filter(([, on]) => on).map(([line]) => line), choices = [...new Set([...x.choices, ...mine])];      // 담당자가 방금 제목으로 정한 줄도 고를 수 있다
    return h("fieldset.joint" + (set === undefined ? ".need" : ""), {disabled: !D.editable}, h("legend", {}, "이 문장이 속한 제목을 선택하세요."),
      [...choices, ""].map(c => h("label.check", {}, h("input", {type: "radio", name, checked: set === c, onchange: () => { put(x.section, "says", x.sentence, c); draw(); }}), " " + (c || "본문의 어느 제목에도 딸리지 않습니다"))),
      h("label", {}, "위에 없으면 직접 적기 ", h("input", {type: "text", maxLength: 120, value: set && !choices.includes(set) ? set : "", placeholder: "예: 시동이 꺼져 있을 때", onchange: e => { const t = e.target.value.trim(); put(x.section, "says", x.sentence, t || undefined); draw(); }}))); };
  function draw() {
    const only = $("only")?.checked, y = scrollY, open = lost(), names = open.filter(x => x.name), at = document.activeElement?.id;
    factsBox.replaceChildren(...Object.entries(D.sections).map(([key, body]) => {
      const mine = items.filter(f => f.source_section === key), gone = ask.missing.filter(x => x.section === key), lines = [...new Set([...D.lines[key], ...gone.map(x => x.sentence), ...mine.map(f => f.sentence)])];
      const rows = lines.map(s => {
        const got = mine.filter(f => f.sentence === s), isNew = got.some(f => fresh.has(f.id)), bad = got.some(f => problems[f.id]), miss = !covered(key, s) && gone.find(x => x.sentence === s), doubt = ask.torn.find(x => x.section === key && x.sentence === s && covered(key, s));
        if (!got.length && !miss) return null;      // 이끄는 문장과 이어 적은 항목에 이미 들어 있다
        const never = got.some(f => D.never.includes(f.sentence)), todo = miss && open.includes(miss);
        if (only && !isNew && !bad && !todo && !(doubt && torn().includes(doubt))) return null;
        const page = got.find(f => f.page)?.page;
        return h("div.line" + (todo ? ".need" : ""), {}, h("div", {}, h("p", {}, s), h("p.note", {}, page ? `${page}쪽 ` : "", isNew && h("mark", {}, "새로 정리됨")), never && h("p.note", {}, "금지 목록의 문장이라 AI 초안에서 제외됩니다. 필요하면 직접 입력하세요."), doubt && under(doubt)),
          h("div.stack", {}, miss ? choose(key, s, miss) : [got.map(row), D.editable && h("div", {}, h("button.link", {type: "button", onclick: () => add(key, s, "")}, "항목 더하기"))]));
      }).filter(Boolean);
      return rows.length || !only || untold().includes(key) ? h("section.box", {}, h("h2", {}, key), when(key), rows.length ? rows : !body && h("p.note", {}, "제목만 있는 절입니다. 아래에 딸린 절에도 이 제목이 함께 보입니다.")) : null;
    }).filter(Boolean));
    if (D.editable && open.length) factsBox.prepend(h("section.box.next", {}, h("h2", {}, `정리에서 빠진 줄 ${open.length}개를 어떻게 할지 정하세요`), h("p", {}, "모두 정해야 확정할 수 있습니다."),
      h("div.row", {}, small("빠진 줄 보러 가기", () => setTimeout(() => factsBox.querySelector(".line.need")?.scrollIntoView({block: "center"}))), small(`남은 ${open.length}줄 모두 본문으로 넣기`, () => open.forEach(x => add(x.section, x.sentence, x.sentence, true))), names.length > 0 && small(`그림과 표의 이름 ${names.length}줄 모두 빼기`, () => names.forEach(x => drop(x.section, x.sentence, true))))));
    if (!factsBox.children.length && only) factsBox.append(h("p.box", {}, "따로 확인할 곳이 없습니다."));
    if (at && $(at) && factsBox.contains($(at))) $(at).focus({preventScroll: true});
    scrollTo(0, y);
  }
  const todo = () => [[lost().length, "정리에서 빠진 줄이 제목인지, 본문인지, 빼도 되는지 선택하세요"], [torn().length, "어느 제목 아래의 일인지 선택하세요"], [untold().length, "언제의 일인지 입력하세요"]].filter(x => x[0]).map(([n, t]) => `${t}(${n}곳).`).join(" ");
  async function save() {
    saved.textContent = "저장하는 중입니다.";
    const a = await call("PUT", `/api/studio/versions/${D.id}/facts`, {facts_no: D.facts_no, items, whens});
    if (a.error) { saved.textContent = a.error; return false; }
    D.facts_no = a.facts_no; ({items, problems, whens, ask} = a); dirty = false; document.querySelector("[name=facts_no]").value = D.facts_no; draw();
    const n = Object.keys(problems).length;
    saved.textContent = n ? `저장했습니다. 원문과 맞지 않는 항목이 ${n}개 있습니다.` : todo() ? `저장했습니다. 확정하기 전에 정할 것: ${todo()}` : "저장했습니다. 확정할 수 있습니다.";
    if (n) factsBox.querySelector(".wrong")?.scrollIntoView({block: "center"});
    return !n;
  }
  if (D.editable) {
    const none = document.querySelector("[name=no_emergency]"), aid = [...document.querySelectorAll("[name=emergency]")];
    const rest = document.querySelector("[name=rest_read]"), left = () => { rest.required = aid.some(x => !x.checked); };
    none.onchange = () => { if (none.checked) aid.forEach(x => x.checked = false); left(); }; aid.forEach(x => x.onchange = () => { if (x.checked) none.checked = false; left(); }); left();
    $("save").onclick = save; $("only").onchange = draw;
    $("confirm").noValidate = true;                    // 브라우저의 작은 말풍선 대신 왜 막혔는지 화면에 글로 알린다
    const halt = (e, text) => { e.preventDefault(); saved.textContent = `아직 확정할 수 없습니다. ${text}`; $("aid_say").textContent = $("aid_top").textContent = text; $("aid").scrollIntoView({block: "start"}); };
    $("confirm").onsubmit = async e => { const f = e.target, bad = Object.keys(problems).length;
      if (!none.checked && !aid.some(x => x.checked)) return halt(e, "응급 상황 안내을 고르지 않았습니다. 아래에서 고르거나, 없으면 ‘이 매뉴얼에는 응급 절이 없습니다’에 표시하세요.");
      if (rest.required && !rest.checked) return halt(e, "표시하지 않은 절을 읽어 보고 맨 아래의 확인란에 표시하세요.");
      $("aid_say").textContent = $("aid_top").textContent = "";
      if (todo()) { e.preventDefault(); saved.textContent = `아직 확정할 수 없습니다. ${todo()}`; return factsBox.querySelector(".need")?.scrollIntoView({block: "center"}); }
      if (!dirty && !bad) return; e.preventDefault();
      if (dirty ? await save() && !todo() : false) return f.submit();
      if (bad) { saved.textContent = `원문과 맞지 않는 항목이 ${bad}개 있어 확정할 수 없습니다. 고치거나 빼 주세요.`; factsBox.querySelector(".wrong")?.scrollIntoView({block: "center"}); } };
  }
  draw();
}

/* ---- 답 확인: 틀린 보기와 옳은 답마다 매뉴얼 문장과 나란히 놓고 한 문항씩 확인한다. 한꺼번에 확인하는 단추는 일부러 두지 않는다 ---- */
const wrongBox = $("wrongs"); let edit = null;        // 편집 화면이면 {get, set, save}
const LIMITS = {"이상": "같거나 그보다 큼", "초과": "그보다 큼", "이하": "같거나 그보다 작음", "미만": "그보다 작음", "이내": "넘지 않음"};
const open_ = () => (D.groups || []).filter(g => !g.mine && (!edit || !g.by.length)), unchecked = () => open_().length;
const ticked = {};      // {묶음의 지문: 따로 물은 것 가운데 이미 답한 것}
function wrongs() {
  if (!wrongBox) return; const all = D.groups || [], y = scrollY, left = unchecked(), bad = (D.wrongs || []).filter(w => w.notes.some(x => x[0] === "bad")).length, quiz = D.kind === "quiz", film = D.kind === "video";
  wrongBox.hidden = film && !all.length && !D.pairs?.length && !D.orders?.length;        // 영상은 고친 칸과, 매뉴얼에 반대로 적힌 글이 있는 장면만 묻는다
  const marked = w => { if (!w.strange.length) return w.text; const re = new RegExp(`(${w.strange.map(x => x.replace(/[^가-힣A-Za-z]/g, "")).join("|")})`); return w.text.split(re).map((t, i) => i % 2 ? h("mark", {}, t) : t); };
  const idOf = path => "w-" + path.replaceAll("/", "-");
  const manual = p => p.rows ? h("ol.order", {}, p.rows.map(r => h("li", {}, r.mark && h("small.skip", {}, r.mark), r.text))) : p.text;      // 매뉴얼의 문장만 든다. 표시는 글과 따로 적는다
  const whenOf = p => [p.when?.length > 0 && h("p", {}, h("b", {}, "적용 상황 "), p.when.join(", ")), p.lead && h("p.note", {}, `이 목록을 이끄는 줄: ${p.lead}`)];
  /* 답 하나: 글, 까닭, 고치는 단추 */
  const line = (w, proofs) => {
    const now = edit && w.play !== "scene" ? edit.get(w.path) : w.text, moved = now !== w.text, id = idOf(w.path), flips = edit ? w.flips.filter(t => !edit.near(w.path).includes(t)) : [];      // 옆 보기와 같은 글은 권하지 않는다
    const swap = async t => { edit.set(w.path, t); if (!await edit.save()) alertAt(w.path, saved.textContent); };
    return h("div.stack.made" + (w.good ? ".good" : ".bad") + (w.notes.some(x => x[0] === "bad") ? ".nobasis" : ""), {id},
      h("small", {}, w.play === "sequence" ? "정답으로 삼을 순서" : w.play === "scene" ? "자막" : w.play ? `${w.name}. ${w.good ? "매뉴얼에 맞는 상황" : "매뉴얼에 어긋나는 상황"}` : w.good ? "옳은 답" : "틀린 답"),
      w.play === "sequence" || w.play === "scene" ? h("p.pre", {}, now) : edit ? h("textarea", {id: id + "-text", "aria-label": `${w.name} ${w.good ? "옳은" : "틀린"} 답`, rows: 2, value: now, oninput: e => { edit.set(w.path, e.target.value, true); }, onchange: () => wrongs()}) : h("p", {}, marked(w)),
      edit && !moved && w.strange.length > 0 && h("p.note", {}, marked(w)),
      proofs && h("p.note", {}, whenOf(w.proof), h("b", {}, "매뉴얼 문장 "), manual(w.proof)),
      w.result && h("div", {}, h("small", {}, "고르면 나오는 결과"), h("p", {}, w.result)),
      moved ? h("p.note", {}, "글을 고쳤습니다. 저장하면 다시 살펴봅니다.") : w.notes.map(([k, t, why]) => h("p", {}, h("span.tag" + ({bad: ".new", proven: ".soft", tell: ".soft"}[k] || ".ask"), {}, t), " ", why)),
      w.limits && h("table.log.limits", {}, h("thead", {}, h("tr", {}, h("th", {}, w.good ? "옳은 답의 기준" : "틀린 답의 기준"), h("th", {}, "매뉴얼의 기준"))), h("tbody", {}, h("tr", {}, [w.limits.mine, w.limits.proof].map(x => h("td", {}, x.length ? x.map(([v, k]) => h("div", {}, h("b", {}, `${v} ${k}`), LIMITS[k] ? ` (${LIMITS[k]})` : "")) : "적혀 있지 않음"))))),
      edit && flips.length > 0 && h("details", {open: w.notes.some(n => n[0] !== "proven" && n[0] !== "tell")}, h("summary", {}, "매뉴얼 문장으로 바꾸기"), h("p.note", {}, "근거 문장을 거꾸로 하거나 숫자를 바꾼 글입니다. 읽어 보고 고르세요."), h("div.stack", {}, flips.map(t => h("button.btn.small", {type: "button", onclick: () => swap(t)}, t)))),
      edit && h("div", {}, h("button.link", {type: "button", onclick: () => edit.show(w.path)}, w.play === "scene" ? "자막 고치러 가기" : w.result ? "근거나 결과 글 고치러 가기" : "질문이나 근거 고치러 가기")), h("p.why", {role: "alert"}));
  };
  /* 때가 뚜렷이 달라 묻지 않은 것. 누를 것은 없고 나란히 보이기만 한다 */
  const cell = (when, text) => h("td", {}, h("b", {}, when || "때가 적혀 있지 않음"), h("br"), text);
  const pairTable = (L, named) => h("table.log.pairs", {}, h("thead", {}, h("tr", {}, h("th", {}, "이 글"), h("th", {}, "다른 때의 글"))), h("tbody", {}, L.map(x => h("tr", {}, cell(x.when, named ? `${x.name}: ${x.text}` : x.text), cell(x.other_when, x.where === "매뉴얼" ? x.other : `${x.where}: ${x.other}`)))));
  const pairsOf = path => { const L = (D.pairs || []).filter(x => x.path.startsWith(path)); return L.length > 0 && h("details", {}, h("summary", {}, `때에 따라 할 일이 반대인 글 ${L.length}개. 누를 것은 없습니다`), pairTable(L)); };
  /* 문제나 현장 하나: 질문, 답, 까닭, 매뉴얼 문장을 함께 보고 한 번 확인한다. 의심스러운 것만 따로 묻는다 */
  const row = g => {
    const mine = g.items.map(p => D.wrongs.find(w => w.path === p)), first = mine[0], same = !!first && mine.every(w => w.proof.text === first.proof.text), moved = edit && mine.some(w => edit.get(w.path) !== w.text && w.play !== "sequence" && w.play !== "scene");
    const done = !moved && (g.mine || edit && g.by.length > 0), at = +g.path.split("/")[1], solved = !!edit || !/^(questions|rounds)\//.test(g.path) || (D.solved || []).includes(at), told = ticked[g.key] ||= new Set(), say = h("p.why", {role: "alert"});
    const send = async (ok, fix) => { if (edit && dirty && !await edit.save()) return void (say.textContent = saved.textContent);
      const cur = D.groups.find(x => x.path === g.path); if (!cur || cur.key !== g.key) return wrongs();
      const a = await call("POST", `/api/studio/courses/${D.id}/checks`, {path: g.path, key: cur.key, said: ok ? cur.doubts.map(x => x.id) : [], ok, fix});
      if (a.error) return void (say.textContent = a.error); if (!ok) told.clear(); Object.assign(D, a);
      if (edit) { edit.left(); saved.textContent = unchecked() ? `확인했습니다. 남은 곳 ${unchecked()}군데.` : "답을 모두 확인했습니다."; } wrongs(); };
    const unless = [...new Set(mine.flatMap(w => w.unless || []))], others = [...new Set(mine.flatMap(w => w.others))], around = [...new Set(mine.flatMap(w => w.proof.section.split(" / ")))].filter(k => D.around?.[k]).map(k => [k, D.around[k]]);
    const one = w => w.play === "sequence" ? "이 차례가 맞고, 차례가 바뀌어도 되는 일은 없습니다" : w.play ? "맞는 상황과 어긋나는 상황이 모두 맞게 나뉘었습니다" : "옳은 답과 틀린 답이 모두 맞습니다";
    const judge = !D.judge || moved ? null : done ? h("div.row", {}, h("b.state.live", {}, "확인함"), h("button.link", {type: "button", onclick: () => send(false)}, "확인 풀기"))
      : !solved ? h("p", {}, h("a.btn", {href: `/studio/courses/${D.id}/play`}, quiz ? "풀면서 확인하기" : "먼저 해 보기"))
      : g.doubts.length ? h("div.stack.doubts", {}, h("b", {}, "아래를 하나씩 읽고 맞으면 누르세요"), g.doubts.map(d => [cells(h)(d), told.has(d.id) ? h("p.note", {}, `맞음: ${d.text}`) : h("button.btn.pre", {type: "button", onclick: () => { told.add(d.id); g.doubts.every(x => told.has(x.id)) ? send(true) : wrongs(); }}, `맞음. ${d.text}`)]))
      : h("div", {}, h("button.btn.main", {type: "button", onclick: () => send(true)}, `읽었고 ${one(first)}`));
    return h("article.pair.wrongrow" + (done ? ".done" : ""), {id: idOf(g.path)},
      h("div.stack", {}, h("h3", {}, g.name), first && h("p", {}, h("b", {}, first.play === "find" ? first.ask.split(" 이름표: ")[0] : first.ask)), same && h("small", {}, `근거로 쓴 매뉴얼 문장 (${first.proof.section}${first.proof.page ? `, ${first.proof.page}쪽` : ""})`), same && whenOf(first.proof), same && (first.proof.rows ? manual(first.proof) : h("p.pre", {}, first.proof.text)),
        unless.length > 0 && h("div.unless", {}, h("small", {}, "같은 절에 적힌 예외나 조건"), h("ul", {}, unless.map(s => h("li", {}, s)))),
        around.length > 0 && h("details", {}, h("summary", {}, "근거로 쓴 절의 글 모두"), h("p.note", {}, "예외나 조건으로 보이는 줄을 앱이 놓쳤을 수 있습니다."), around.map(([k, rows]) => h("div", {}, h("b", {}, k), h("ul", {}, rows.map(s => h("li", {}, s)))))),
        pairsOf(g.path), others.length > 0 && h("details", {}, h("summary", {}, "매뉴얼의 비슷한 다른 문장"), h("ul", {}, others.map(s => h("li", {}, s))))),
      h("div.stack", {}, mine.map(w => line(w, !same)), (!D.judge || done || !solved) && g.doubts.map(cells(h)), !first && edit && h("div", {}, h("button.link", {type: "button", onclick: () => edit.show(g.doubts[0].cells[0].path)}, "글 고치러 가기")), D.fix?.[g.path] && h("p.warn", {}, `${D.fix[g.path]} 검수자가 고쳐야 한다고 표시했습니다.`), judge,
        !edit && D.judge && !done && solved && h("div", {}, h("button.link", {type: "button", onclick: async () => { await send(false, true); note(g.name); }}, "고쳐야 함")),
        g.by.length > 0 && h("p.note", {}, `확인한 사람: ${g.by.join(", ")}`), say));
  };
  const lone = (D.pairs || []).filter(x => !all.some(g => x.path.startsWith(g.path)));      // 물을 것이 없어 위에 나오지 않는 장면
  const note = name => { const r = $("reason"), t = `${name}: 고쳐야 합니다.`; if (r && !r.value.includes(t)) r.value += (r.value ? "\n" : "") + t + " "; };
  const shut = new Set([...wrongBox.querySelectorAll("details")].filter(d => d.open).map(d => d.closest("[id]").id + d.firstChild.textContent));
  wrongBox.replaceChildren(...[h("div.head", {}, h("h2", {}, "답 확인"), h("b.state" + (left ? ".wait" : ".live"), {role: "status"}, `${all.length - left}/${all.length} 확인`)),
    h("p.note", {}, film ? all.length ? "수정한 글과 매뉴얼에 반대 내용이 있는 장면입니다. 원문과 비교해 확인하세요." : "확인할 항목이 없습니다." : all.length ? `${quiz ? "문제" : "현장"}마다 질문, 정답, 오답, 해설을 매뉴얼과 비교해 확인하세요. 수정한 항목은 따로 확인합니다. 매뉴얼로 오답이라고 할 수 없으면 고치세요. 내용을 수정하면 해당 ${quiz ? "문제" : "현장"}의 확인이 취소됩니다. 노란 말과 표시는 앱이 글자를 견줘 붙인 것이라, 표시가 없어도 읽어야 합니다.` : "저장하면 답이 여기에 나옵니다."),
    bad > 0 && h("p.warn", {}, `근거가 없거나 매뉴얼과 어긋나는 답이 ${bad}개 있습니다. 붉은 테두리를 먼저 보세요.`), ...(D.orders || []).map(o => h("details.orders", {open: true}, h("summary", {}, `직원에게 보이는 차례: ${o.name}`), h("p.note", {}, "매뉴얼에 적힌 차례로 보입니다. 빠진 단계는 매뉴얼의 문장으로 제자리에 표시합니다."), h("ol.order", {}, o.rows.map(r => h("li", {}, r.mark && h("small.skip", {}, r.mark), r.text))))), ...all.map(row), lone.length > 0 && h("div.stack", {}, h("h3", {}, "때에 따라 할 일이 반대인 곳"), pairTable(lone, true))].filter(Boolean));
  wrongBox.querySelectorAll("details").forEach(d => { if (shut.has(d.closest("[id]").id + d.firstChild.textContent)) d.open = true; });
  if ($("approve")) { for (const g of all) if (D.fix?.[g.path]) note(g.name);
    $("approve").disabled = left > 0 || !!document.querySelector("[name=play_ok]:disabled"); $("wrong_left").textContent = left ? `답을 확인하지 않은 곳이 ${left}군데 있습니다. ${quiz ? "‘해 보기’에서 풀면서 확인하면" : film ? "위의 ‘답 확인’에서 확인하면" : "해 본 뒤 위의 ‘답 확인’에서 확인하면"} 승인할 수 있습니다.` : ""; }
  scrollTo(0, y);
}
const alertAt = (path, text) => { const p = $("w-" + path.replaceAll("/", "-"))?.querySelector(".why"); if (p) p.textContent = text; };
if (wrongBox && !$("editor")) wrongs();

/* ---- 초안 편집기: 내용 자료를 그대로 양식으로 펼친다 ---- */
const box = $("editor");
if (box) {
  const C = D.content, images = D.catalog.images, scenes = D.catalog.scenes, FL = D.fields; FL.unsourced ||= []; FL.read ||= {}; FL.changed ||= {}; FL.photo_slots ||= [];
  const url = k => k?.startsWith("photo_") ? `/media/photo/${k.slice(6)}` : `/art/${k}`, sceneOf = k => scenes[k];
  const PEOPLE = {...Object.fromEntries(Object.entries(D.catalog.people).map(([k, p]) => [k, k === "rookie" ? `주인공(${p.role})` : p.short])), narration: "해설"};
  const LABEL = {summary: "매뉴얼 요약", title: "제목", tagline: "표지 글", cover: "표지 그림", minutes: "걸리는 시간(분)", image: "그림", caption: D.kind === "video" ? "자막 제목" : "때와 장소", speaker: "말하는 사람", line: "대사",
    when: "언제", place: "장소 이름", scene: "현장 그림", question: "마지막에 묻는 말", spot: "숨길 자리", name: "이름표", detail: "조사하면 보이는 글", card: "단서 카드 문장",
    clue: "답이 되는 단서", reply: "내 대답", comeback: "막혔을 때 반응", button: "버튼 글", choice: "이어지는 선택지", text: "글", effect: "화면 효과", sound_word: "그림 위 소리말 (선택)", prompt: "질문", explanation: "해설", narration: "설명 자막"}, INSIDE = {result: "결과 장면", order: "첫마디", lesson: "마무리", good: "모두 맞혔을 때"}, PLAYS = {talk: "이야기", sequence: "순서 맞추기", find: "잘못된 곳 찾기"}; LABEL.harm = "잘못했을 때 결과 (선택)";
  const LIST = {intro: ["도입 만화 컷", 2, 5], rounds: ["현장", 1, 3], clues: ["단서", 2, 6], pushes: ["재촉", 1, 3], answers: ["통하는 단서와 대답", 1, 4], actions: ["현장에서 바로 저지를 수 있는 행동", 0, 2],
    choices: ["선택지", 2, 5], steps: ["기억할 순서", 2, 5], rules: ["배운 규칙", 1, 5], questions: ["문제", 1, 10], scenes: ["영상 장면", 1, 10], items: ["항목", 3, 6]};
  const BIG = new Set(["summary", "detail", "card", "tagline", "text", "explanation", "narration", "prompt", "line", "reply", "harm"]), HIDE = new Set(["id", "schema_version", "source", "correct", "correct_index", "facts", "photo", "play", "wrong"]);
  /* 비었거나 글자 수가 맞지 않는 칸. 저장하기 전에 바로 알려 준다 */
  let cells = [];
  const wrong = (s, path, must) => {
    const [min, max] = D.limits[path.replace(/\/\d+/g, "")] || [1, 9999], t = s.trim(), twin = /questions\/\d+\/choices\/\d+$/.test(path) && (pieceAt(path.replace(/\/\d+$/, "")) || []).filter(x => x.trim() === t).length > 1;
    return !t ? must && "비어 있습니다" : t.length > max ? `${max}자까지 쓸 수 있습니다. 지금 ${t.length}자입니다` : t.length < min ? `${min}자 이상 입력하세요` : twin && "다른 선택지와 같은 글입니다";
  };
  /* AI가 지어낸 글은 그 자리가 화면에 1초 넘게 보여야 읽은 것으로 친다. 접힌 채로는 넘어가지 않는다 */
  const unseen = new IntersectionObserver(all => all.forEach(x => { const e = x.target; clearTimeout(e.wait); if (!x.isIntersecting) return;
    e.wait = setTimeout(() => { const p = e.dataset.path, t = pieceAt(p); if (typeof t !== "string") return; unseen.unobserve(e); FL.read[p] = t.slice(0, 600); D.errors = D.errors.filter(q => q.path !== p || !q.text.includes("지어낸 글")); const tag = e.querySelector(".tag.made"); if (tag) tag.textContent = "매뉴얼에 없는 말, 읽음"; mark(); showErrors(D.errors); }, 1000); }), {threshold: .6});
  let n = 0; const opened = new Set(["game", "quiz", "video"].map(k => k + 0)); opened.add(D.kind + 1); opened.add("game2");
  const HARSH = ["result_bad1", "result_bad2"];       // game.js 와 같은 규칙
  const newId = () => "x" + Array.from(crypto.getRandomValues(new Uint8Array(6)), v => "abcdefghijkmnpqrstuvwxyz23456789"[v % 32]).join("");
  const fact = id => D.facts.find(f => f.id === id);
  const at = (p, k) => p ? `${p}/${k}` : String(k);
  /* 목록에서 하나를 빼면 뒤 순서의 표시를 당긴다 */
  const drop = (list, i) => {
    const move = p => { const m = p.startsWith(list + "/") && p.slice(list.length + 1).match(/^(\d+)(.*)$/); return !m ? p : +m[1] === i ? null : +m[1] > i ? `${list}/${m[1] - 1}${m[2]}` : p; };
    FL.unsourced = FL.unsourced.map(move).filter(Boolean); FL.read = Object.fromEntries(Object.entries(FL.read).map(([p, v]) => [move(p), v]).filter(([p]) => p)); FL.changed = Object.fromEntries(Object.entries(FL.changed).map(([p, v]) => [move(p), v]).filter(([p]) => p));
    FL.photo_slots = FL.photo_slots.map(x => { const p = move(x.path); return p && (p === x.path ? x : {...x, path: p, where: pathName(p)}); }).filter(Boolean); FL.dropped = (FL.dropped || []).map(move).filter(Boolean); for (const b of [FL.basis, D.basis]) if (b) for (const [p, v] of Object.entries(b).splice(0)) { delete b[p]; if (move(p)) b[move(p)] = v; }
  };
  /* 순서를 바꾸면 그 자리를 가리키던 표시도 맞바꾼다 */
  const trade = (list, i, j) => { const move = p => p.replace(new RegExp(`^${list}/(${i}|${j})(?=/|$)`), (_, k) => `${list}/${+k === i ? j : i}`), keys = x => Object.fromEntries(Object.entries(x).map(([p, v]) => [move(p), v]));
    FL.unsourced = FL.unsourced.map(move); FL.read = keys(FL.read); FL.changed = keys(FL.changed); FL.photo_slots = FL.photo_slots.map(x => { const p = move(x.path); return p === x.path ? x : {...x, path: p, where: pathName(p)}; }); FL.dropped = (FL.dropped || []).map(move); };
  const pathName = p => { const out = []; for (const x of p.split("/")) /^\d+$/.test(x) ? out[out.length - 1] += ` ${+x + 1}` : out.push(LIST[x]?.[0] || INSIDE[x] || LABEL[x] || x); return out.join(", "); };
  const pieceAt = p => p.split("/").reduce((o, k) => o?.[k], C);
  const pick = (o, k, options, redraw) => h("select", {id: "f" + ++n, onchange: e => { o[k] = e.target.value; mark(); if (redraw) draw(); }}, !(o[k] in options) && h("option", {value: o[k] ?? "", selected: true}, "선택하세요"),
    Object.entries(options).map(([v, t]) => h("option", {value: v, selected: o[k] === v}, t)));
  const wrap = (k, input, big, ...more) => h("div.f" + (big ? ".big" : ""), {}, h("label", {for: input.id}, LABEL[k] || k), input, more);
  /* 바뀐 매뉴얼 안내 */
  const notice = path => { const c = FL.changed[path]; return c && h("div.moved", {}, h("span.tag.new", {}, "매뉴얼이 바뀜"), h("p", {}, h("del", {}, c.old)), h("p", {}, c.new ? h("ins", {}, c.new) : "새 판에서 비슷한 문장을 찾지 못했습니다. 근거를 다시 고르거나 빼 주세요."),
    c.fresh ? h("div.versus", {}, h("div", {}, judged(path, "지금 글 (사람이 고친 글)")), h("div", {}, offered(path, c.fresh))) : judged(path), h("div.row", {}, c.fresh && h("button.btn.small", {type: "button", onclick: () => take(path, c.fresh)}, "새 글로 바꾸기"), h("button.btn.small", {type: "button", onclick: e => { if (![...e.target.closest(".moved").querySelectorAll(".judge")].some(x => x.offsetParent)) return; (FL.kept ||= []).push(`${c.old}\n${c.new}`); delete FL.changed[path]; mark(); draw(); }}, "지금 글 그대로 두기"))); };
  /* 사람이 고친 글은 새 판에서도 저절로 바꾸지 않는다. 새 글을 옆에 놓고 고르게 한다 */
  const merged = (x, fresh) => "" in fresh ? fresh[""] : {...x, ...fresh};
  const offered = (path, fresh) => { const x = merged(pieceAt(path), fresh), all = typeof x === "string" ? [[path, x]] : lines(x, path); return h("div.judge", {}, h("b", {}, "새 문장으로 쓴 글"), h("ul", {}, all.map(([p, t]) => h("li", {}, h("small", {}, p === path ? pathName(p) : pathName(p.slice(path.length + 1)) + (typeof x.correct_index === "number" && /choices\/\d+$/.test(p) && +p.split("/").at(-1) === x.correct_index ? " (옳은 답)" : "")), " ", t || "비어 있음")))); };
  const take = (path, fresh) => { const at = path.lastIndexOf("/"), o = at < 0 ? C : pieceAt(path.slice(0, at)), k = path.slice(at + 1); if ("" in fresh) o[k] = fresh[""]; else Object.assign(o[k], structuredClone(fresh)); FL.unsourced = FL.unsourced.filter(p => p !== path && !Object.keys(fresh).some(n => (p + "/").startsWith(`${path}/${n}/`))); delete FL.changed[path]; mark(); draw(); };
  /* 이 자리에서 직원에게 보이는 글. 읽지 않고 넘기지 못하게 확인 단추 바로 위에 둔다 */
  const judged = (path, title = "새 문장과 맞는지 볼 글") => { const x = pieceAt(path), all = typeof x === "string" ? [[path, x]] : lines(x, path); return h("div.judge", {}, h("b", {}, title), h("ul", {}, all.map(([p, t]) => h("li", {}, h("small", {}, p === path ? pathName(p) : pathName(p.slice(path.length + 1)) + (/choices\/\d+(\/text)?$/.test(p) ? isRight(p) ? " (옳은 답)" : " (틀린 답)" : "")), " ", t || "비어 있음")))); };
  /* 이야기 그림 고르기. 어느 공정에나 맞는 공통 그림을 먼저 보여 준다 */
  function dialog(title, ...body) {
    const d = h("dialog.gallery", {"aria-label": title}, h("header", {}, h("h2", {}, title), h("button.btn.small", {type: "button", onclick: () => d.close()}, "닫기")), h("div", {}, body));
    d.addEventListener("close", () => d.remove()); document.body.append(d); d.showModal(); return d;
  }
  const tile = (src, about, onclick) => h("button.tile", {type: "button", onclick}, h("img", {src, alt: "", loading: "lazy"}), h("span", {}, about));
  function gallery(title, options, done, best = []) {
    const tiles = own => h("div.tiles", {}, Object.entries(options).filter(([k]) => D.catalog.shared.includes(k) === own).map(([k, t]) => tile(url(k), t, () => { d.close(); done(k); })));
    const d = dialog(title, best.length > 0 && [h("h3", {}, "이 매뉴얼의 말과 어울리는 곳"), h("div.tiles", {}, best.map(([k, words]) => tile(url(k), `${scenes[k].name}. 매뉴얼에 나온 말: ${words.join(", ")}`, () => { d.close(); done(k); })))], h("h3", {}, "어느 공정에나 맞는 그림"), tiles(true), h("h3", {}, "견본 이야기에 쓴 특정 설비 그림"), tiles(false));
  }

  /* ---- 사진 칸: 무엇을 어떻게 찍어 어느 장면에 넣을지 ---- */
  const TEXT = {game: x => x.detail ?? x.result?.text ?? x.text, quiz: x => x.prompt, video: x => x.narration};
  const order = p => p.split("/").map(k => /^\d+$/.test(k) ? k.padStart(3, "0") : {clues: "0", choices: "1"}[k] || k).join("/");
  const near = s => { const bare = t => t.replace(/[^가-힣A-Za-z0-9]/g, ""), w = bare(s.what); return [...new Set([...s.candidates, ...D.photos.filter(p => p.name.length > 1 && (w.includes(bare(p.name)) || s.what.split(",").some(x => bare(x).length > 1 && bare(p.name).includes(bare(x))))).map(p => p.key)])].filter(k => D.photos.some(p => p.key === k)); };
  const named = k => D.photos.find(p => p.key === k)?.name || "이름 없는 사진";
  function slot(s, i) {
    const x = pieceAt(s.path); if (!x) return null;
    const status = h("p.note", {role: "status"}), put = key => { x.photo = {key, what: s.what, ...(s.click && s.ask ? {ask: s.ask.slice(0, 120)} : {})}; s.ok = false; s.again = false; mark(); draw(); };
    const uid = "f" + ++n, upload = h("input", {type: "file", id: uid, accept: "image/jpeg,image/png,image/webp", onchange: async () => {
      const f = upload.files[0]; if (!f) return; const body = new FormData(); body.append("file", f); body.append("name", s.what.slice(0, 40)); if (s.kind) body.append("kind", s.kind); status.textContent = "사진을 올리고 있습니다.";
      const a = await call("POST", `/api/studio/manuals/${D.manual_id}/photos`, body); if (a.error) return void (status.textContent = a.error);
      D.photos.push({key: a.key, name: a.name, kind: s.kind}); put(a.key);
    }});
    const others = () => { const d = dialog("올린 사진에서 고르기", h("div.tiles", {}, D.photos.map(p => tile(url(p.key), `${p.name || "이름 없는 사진"} (${p.kind})`, () => { d.close(); put(p.key); })))); };
    const line = (k, label) => { const id = "f" + ++n; return h("div.f.big", {}, h("label", {for: id}, label), h("input", {id, type: "text", value: s[k], maxlength: "300", oninput: e => { s[k] = e.target.value; if (k === "what" && x.photo) x.photo.what = s.what; mark(); }})); };
    const box = (k, label, after) => h("label.check", {}, h("input", {type: "checkbox", checked: s[k], onchange: e => { s[k] = e.target.checked; after?.(); mark(); draw(); }}), label);
    const empty = !x.photo;
    return h("article.slot" + (empty && s.required ? ".need" : ""), {id: s.path}, h("header", {}, h("b", {}, `${i + 1}. ${s.where}`), h("span.tag" + (s.required ? ".ask" : ".soft"), {}, s.required ? "필수" : "선택"), s.again && empty && h("span.tag.new", {}, "매뉴얼이 바뀌어 다시 찍어야 함"),
        h("button.link", {type: "button", onclick: () => { delete x.photo; FL.photo_slots = FL.photo_slots.filter(y => y !== s); if (s.required) (FL.dropped ||= []).push(s.path); mark(); draw(); }}, "이 칸 없애기")),
      h("div.slotbody", {}, h("div.stack", {}, line("what", "무엇을 찍은 사진인가요? (담당자만 봅니다)"), line("how", "이렇게 찍어 주세요"), box("required", "꼭 필요한 사진"), "detail" in x && box("click", "직원이 사진에서 직접 찾아 누르게 하기", () => { if (!s.click && x.photo) { delete x.photo.area; delete x.photo.ask; } }), s.click && x.photo && asking(x)),
        empty ? h("div.stack.empty-shot", {}, near(s).length > 0 && [h("b", {}, "이름이 맞는 올린 사진"), h("div.tiles.few", {}, near(s).slice(0, 3).map(k => tile(url(k), named(k), () => put(k))))],
            h("label", {for: uid}, "사진 넣기"), upload, D.photos.length > 0 && h("div", {}, h("button.link", {type: "button", onclick: others}, `올린 사진 ${D.photos.length}장에서 고르기`)), status, !s.required && h("p.note", {}, "비워 두면 글자 카드로 보여 줍니다."))
          : h("div.stack", {}, stage(s, x), s.click && h("p.note", {}, x.photo.area ? "노란 테두리가 직원이 찾아야 할 곳입니다. 다시 끌면 바뀝니다." : "직원이 눌러야 할 곳을 사진 위에서 끌어 표시하세요."),
            s.click && nine(x), box("ok", "사진과 글이 서로 맞습니다. 글은 매뉴얼로 썼고 사진을 보고 쓴 것이 아닙니다."), h("div.row", {}, h("button.btn.small", {type: "button", onclick: others}, "다른 사진으로"), h("button.btn.small", {type: "button", onclick: () => { delete x.photo; s.ok = false; mark(); draw(); }}, "사진 빼기")))));
  }
  const asking = x => { const id = "f" + ++n; return h("div.f.big", {}, h("label", {for: id}, "직원에게 할 말 (선택)"), h("input", {id, type: "text", maxlength: "120", value: x.photo.ask || "", placeholder: `사진에서 ‘${x.name || "이름표"}’에 맞는 곳을 찾아 눌러 보세요.`, oninput: e => { e.target.value.trim() ? x.photo.ask = e.target.value : delete x.photo.ask; mark(); }})); };
  /* 끌기 어려울 때 쓰는 아홉 자리 */
  const nine = x => { const names = ["왼쪽 위", "가운데 위", "오른쪽 위", "왼쪽", "한가운데", "오른쪽", "왼쪽 아래", "가운데 아래", "오른쪽 아래"], id = "f" + ++n;
    return h("div.row", {}, h("label", {for: id}, "또는 자리 고르기"), h("select.short", {id, onchange: e => { const i = +e.target.value; x.photo.area = [2 + i % 3 * 33, 2 + (i / 3 | 0) * 33, 30, 30]; mark(); draw(); }}, h("option", {value: "", selected: true}, "자리"), names.map((t, i) => h("option", {value: String(i)}, t)))); };
  /* 장면 미리보기: 직원 화면과 같은 구성 */
  function stage(s, x) {
    const ring = h("i.ring", {hidden: !x.photo.area}), at = a => Object.assign(ring.style, {left: a[0] + "%", top: a[1] + "%", width: a[2] + "%", height: a[3] + "%"}); if (x.photo.area) at(x.photo.area);
    const shot = h("div.shot" + (s.click ? ".drag" : ""), {}, h("img", {src: url(x.photo.key), alt: s.what, draggable: false}), ring); let from = null;
    const pos = e => { const b = shot.getBoundingClientRect(); return [Math.min(Math.max((e.clientX - b.left) / b.width * 100, 0), 100), Math.min(Math.max((e.clientY - b.top) / b.height * 100, 0), 100)]; };
    const area = e => { const [a, b] = pos(e); return [Math.min(a, from[0]), Math.min(b, from[1]), Math.abs(a - from[0]), Math.abs(b - from[1])].map(v => Math.round(v * 10) / 10); };
    if (s.click) {
      shot.onpointerdown = e => { e.preventDefault(); from = pos(e); shot.setPointerCapture(e.pointerId); };
      shot.onpointermove = e => { if (from) { ring.hidden = false; at(area(e)); } };
      shot.onpointerup = e => { if (!from) return; let a = area(e); if (a[2] < 6 || a[3] < 6) { const [px, py] = from; a = [Math.min(Math.max(px - 9, 0), 82), Math.min(Math.max(py - 9, 0), 82), 18, 18]; } from = null; x.photo.area = a; mark(); draw(); };
    }
    return h("div.present", {}, shot, h("img.who", {src: `/art/sprite_${D.kind === "game" ? "rookie" : "lee"}`, alt: ""}), h("div.say", {}, TEXT[D.kind](x) || "담당자가 채울 칸"));
  }
  function slots() {
    const S = FL.photo_slots.sort((a, b) => order(a.path) < order(b.path) ? -1 : 1), left = S.filter(s => !pieceAt(s.path)?.photo);
    return h("div.stack", {}, h("p", {}, S.length ? `사진 칸 ${S.length}개 가운데 ${left.length}개가 비어 있습니다. ${left.some(s => s.required) ? `필수 사진 ${left.filter(s => s.required).length}개를 넣어야 검수를 요청할 수 있습니다.` : "꼭 필요한 사진은 더 없으니 비워 두어도 검수를 요청할 수 있습니다."}` : "이 초안에는 사진 칸이 없습니다. 아래 장면에서 ‘사진 칸 더하기’로 만들 수 있습니다."),
      S.length > 0 && h("div.row", {}, h("a.btn.small", {href: `/studio/courses/${D.id}/photo-list`, target: "_blank", onclick: async e => { if (!dirty) return; e.preventDefault(); if (await save()) open(e.target.href, "_blank"); }}, "촬영 목록 인쇄·저장")), S.map(slot));
  }
  const picture = (o, k, options, big, after, best) => { const b = h("button.btn.small", {type: "button", id: "f" + ++n, onclick: () => gallery(LABEL[k], options, v => { o[k] = v; after?.(); mark(); draw(); }, best)}, o[k] ? "그림 바꾸기" : "그림 고르기");
    return wrap(k, b, big, o[k] && !big && h("img", {src: url(o[k]), alt: options[o[k]] || "올린 사진"})); };
  function field(o, k, ctx, path) {
    const v = o[k];
    if (k === "image" && ctx?.wrong && HARSH.includes(v) && !o.severe) { const f = picture(o, k, images); f.append(h("div.twice", {}, h("figure", {}, h("img", {src: url("result_slip"), alt: ""}), h("figcaption", {}, "처음 틀렸을 때")), h("figure", {}, h("img", {src: url(v), alt: ""}), h("figcaption", {}, "같은 답을 다시 골랐을 때"))), h("p.note", {}, "처음에는 차분한 그림으로 알려 주고, 같은 답을 다시 고르면 고른 그림이 나옵니다.")); f.classList.add("big"); return f; }
    if (k === "image" || k === "cover") return picture(o, k, images);
    if (k === "scene") return picture(o, k, Object.fromEntries(Object.entries(scenes).map(([a, b]) => [a, b.about])), true, () => {      // 자리가 그림마다 달라 다시 정하게 한다
      for (const c of [...(o.clues || o.items), ...(o.actions || [])]) if ("spot" in c) c.spot = ""; }, D.places.slice(0, 4));
    if (k === "spot") { const e = pick(o, k, {"": ctx.play === "find" ? "정하지 않음 (남은 자리에 놓임)" : "정하지 않음 (글자 카드로 보임)", ...Object.fromEntries(Object.entries(sceneOf(ctx.scene)?.spots || {}).map(([a, b]) => [a, b.name]))}, true);
      return wrap(k, e, false, !v && h("span.tag.ask", {}, "그림에서 어울리는 물건을 선택하세요"), h("p.note", {}, ctx.play === "find" ? "이름표가 표시될 위치입니다. 지정하지 않으면 자동으로 배치됩니다." : "이름표가 표시될 위치입니다.")); }
    if (k === "speaker") return wrap(k, pick(o, k, PEOPLE));
    if (k === "source_section") {
      const now = (o.facts || []).map(fact).filter(Boolean), groups = D.facts.reduce((a, f) => ((a[f.source_section] ||= []).push(f), a), {});
      const s = h("select", {id: "f" + ++n, onchange: e => { const f = fact(e.target.value); o.facts = [f.id]; o.source_section = f.source_section; mark(); draw(); }}, !now.length && h("option", {value: "", selected: true}, "근거 문장을 선택하세요"),
        Object.entries(groups).map(([g, fs]) => h("optgroup", {label: g}, fs.map(f => h("option", {value: f.id, selected: now[0] === f}, `${D.fact_kinds[f.kind]}: ${f.text.slice(0, 70)}`)))));
      return h("div.f.big.proof", {}, h("label", {for: s.id}, "근거로 쓴 매뉴얼 문장"), s, now.map(f => h("p", {}, `“${f.sentence}” `, h("small", {}, f.source_section + (f.page ? `, ${f.page}쪽` : "")))));
    }
    if (k === "clue") return wrap(k, pick(o, k, Object.fromEntries(ctx.clues.map(c => [c.id, c.name || "이름 없는 단서"]))));
    if (k === "choice") return wrap(k, pick(o, k, Object.fromEntries(ctx.choices.filter(c => !c.correct).map(c => [c.id, c.text || "빈 선택지"]))));
    if (k === "effect") return wrap(k, pick(o, k, {none: "없음", flash: "번쩍임", shake: "흔들림"}));
    if (k === "severe") return h("label.check.big", {}, h("input", {type: "checkbox", checked: !!v, onchange: e => { e.target.checked ? o[k] = true : delete o[k]; mark(); draw(); }}), "사람이 크게 다칠 수 있는 선택입니다 (처음 골라도 강한 장면을 보여 줍니다)");
    if (typeof v === "number") return wrap(k, h("input", {type: "number", min: "1", max: "15", value: v, id: "f" + ++n, oninput: e => { o[k] = Math.round(+e.target.value) || 1; mark(); }}));
    if (k === "harm") { const e = text(LABEL[k], v || "", path, true, false, s => { s.trim() ? o[k] = s : delete o[k]; }); e.append(h("p.note", {}, "매뉴얼의 결과나 실제 현장 사례를 입력하세요. 비워 두면 매뉴얼 문장만 표시됩니다.")); return e; }
    return text(LABEL[k] || k, v, path, BIG.has(k), k !== "sound_word", s => { s || k !== "sound_word" ? o[k] = s : delete o[k]; });
  }
  function text(label, v, path, big, must, set) {
    const id = "f" + ++n, f = h("div.f" + (big ? ".big" : "")), ask = h("span.tag.ask");
    const state = s => { const bad = wrong(s, path, must), empty = must && !s.trim(); f.classList.toggle("empty", empty); f.classList.toggle("over", !!bad && !empty); ask.hidden = !bad; ask.textContent = empty ? D.spare[path] ? "선택" : "필수" : bad || ""; ask.title = empty && D.spare[path] || ""; ask.classList.toggle("soft", empty && !!D.spare[path]); };
    cells.push({path, must, set, big});
    const props = {id, value: v || "", oninput: e => { set(e.target.value); state(e.target.value); mark(); }};
    f.append(...[notice(path), h("label", {for: id}, label, " ", FL.unsourced.includes(path) && v && h("span.tag.made", {}, "매뉴얼에 없는 말" + (FL.read[path] === v.slice(0, 600) ? ", 읽음" : "")), ask), big ? h("textarea", {...props, rows: Math.max(2, Math.ceil((v || "").length / 60))}) : h("input", {...props, type: "text"})].filter(Boolean));
    if (FL.unsourced.includes(path) && v?.trim() && FL.read[path] !== v.slice(0, 600)) unseen.observe(f);
    state(v || ""); f.dataset.path = path; return f;
  }
  /* 보기마다 언제의 일인지는 근거 문장으로만 정한다. 때가 갈리는 문제에서만 보이고, 비어 있으면 골라야 검수를 요청할 수 있다 */
  const basisPick = (o, p) => { if (!(p in (D.basis || {})) && !FL.basis?.[p]) return false;
    const set = FL.basis?.[p] || D.basis?.[p] || "", swapped = (D.groups || []).some(g => g.doubts.some(d => (d.cells || []).some(c => c.path === p && (c.attrs || []).some(a => a.key === "basis")))), groups = D.facts.reduce((a, f) => ((a[f.source_section] ||= []).push(f), a), {}), id = "f" + ++n;
    return h("div.f.big.proof", {}, h("label", {for: id}, "이 보기의 근거 문장 ", !set && h("span.tag.ask", {}, "선택하세요")), h("select", {id, onchange: e => { (FL.basis ||= {})[p] = e.target.value; if (e.target.value !== "처음" && !o.facts.includes(e.target.value)) o.facts.push(e.target.value); mark(); draw(); }}, !fact(set) && h("option", {value: "", selected: true}, set ? "매뉴얼 문장을 바꿔 만든 보기" : "근거 문장을 선택하세요"), swapped && h("option", {value: "처음", selected: set === "처음"}, "처음 근거로 되돌리기"),
      Object.entries(groups).map(([g, fs]) => h("optgroup", {label: g}, fs.map(f => h("option", {value: f.id, selected: f.id === set}, f.text.slice(0, 80))))))); };
  const blank = v => Array.isArray(v) ? [blank(v[0])] : v && typeof v === "object" ? Object.fromEntries(Object.entries(v).filter(([k]) => k !== "sound_word" && k !== "photo" && k !== "harm").map(([k, x]) =>
    [k, k === "id" ? newId() : k === "correct" ? false : k === "play" ? x : k === "wrong" ? x : k === "items" ? x.slice(0, 3).map(blank) : ["source_section", "speaker", "image", "scene", "effect", "correct_index", "facts"].includes(k) ? structuredClone(x) : k === "labels" ? {} : k === "actions" ? [] : k === "clues" ? x.slice(0, 2).map((c, i) => ({...blank(c), spot: c.spot})) : k === "choices" && typeof x[0] === "object" ? [{...blank(x[0]), correct: true}, blank(x[0])] : k === "choices" ? ["", "", ""] : blank(x)])) : typeof v === "string" ? "" : v;
  function list(o, k, ctx, path) {
    const [title, min, max] = LIST[k], a = o[k];
    return h("div.list", {}, h("h3", {}, title), k === "items" && h("p.note", {}, o.play === "sequence" ? "아래 순서가 정답이며 직원에게는 섞여서 표시됩니다. 순서가 바뀌어도 되는 작업과 ‘먼저’, ‘1.’ 같은 표현은 제외하세요." : "위반 상황과 정상 상황이 각각 1개 이상 필요합니다."), a.map((x, i) => {
      const p = `${path}/${i}`, inner = k === "rounds" ? x : ctx, plain = typeof x === "string", right = k === "choices" && (plain ? o.correct_index === i : x.correct);
      const radio = k === "choices" && h("label.check", {}, h("input", {type: "radio", name: "r" + path, checked: right, onchange: () => { if (plain) o.correct_index = i; else a.forEach(c => c.correct = c === x); mark(); draw(); }}), "옳은 선택");
      const cut = a.length > min && h("button.btn.small.danger", {type: "button", onclick: () => { a.splice(i, 1); drop(path, i); if (plain && k === "choices" && o.correct_index >= i && o.correct_index) o.correct_index--; mark(); draw(); }}, "빼기");
      const seq = k === "items" && o.play === "sequence", shift = (d, t) => h("button.btn.small", {type: "button", disabled: i + d < 0 || i + d >= a.length, "aria-label": `${title} ${i + 1} ${t}`, onclick: () => { [a[i], a[i + d]] = [a[i + d], a[i]]; trade(path, i, i + d); mark(); draw(); }}, t);
      const odd = k === "items" && !seq && h("label.check", {}, h("input", {type: "checkbox", checked: x.wrong, onchange: e => { x.wrong = e.target.checked; if (!x.wrong) delete x.harm; mark(); draw(); }}), "매뉴얼에 어긋나는 상황");
      return h("div.item" + (right || k === "items" && !seq && !x.wrong ? ".right" : ""), {"data-path": p}, h("header", {}, h("b", {}, seq ? `${i + 1}번째로 할 일` : `${title} ${i + 1}`), radio, odd, seq && [shift(-1, "위로"), shift(1, "아래로")], cut), !plain && notice(p),
        plain ? [text("글", x, p, false, true, s => a[i] = s), k === "choices" && basisPick(o, p)] : group(x, inner, p));
    }), a.length < max && h("div", {}, h("button.btn.small", {type: "button", onclick: () => {
      a.push(k === "actions" ? {spot: "", name: "", detail: "", button: "", choice: ""} : blank(a[0])); mark(); draw(); }}, `${title} 더하기`)));
  }
  function group(o, ctx, path, keys = Object.keys(o)) {
    keys = keys.filter(k => k !== "source_section" && k !== "labels" && k !== "sound_word");
    keys.sort((a, b) => D.order.indexOf(a) - D.order.indexOf(b));
    if ("source_section" in o) keys.unshift("source_section");
    if ("scene" in o && o.play) keys.splice(keys.indexOf("scene") + 1, 0, "labels");
    else if ("scene" in o) { o.actions ||= []; keys.splice(keys.indexOf("scene") + 1, 0, "labels"); if (!keys.includes("actions")) keys.push("actions"); }
    keys = keys.filter(k => k !== "severe" && k !== "harm"); if (ctx?.wrong) keys.push("severe");
    if (o.wrong === true || o.correct === false && "text" in o) keys.push("harm");
    if ("title" in o && "image" in o && "effect" in o) keys.push("sound_word");
    const mine = FL.photo_slots.find(x => x.path === path), can = "facts" in o || "source_section" in o ? !path.startsWith("lesson") : false;
    return h("div.grp", {}, can && h("div.f.big", {}, mine ? h("button.link", {type: "button", onclick: () => { opened.add(D.kind + "0"); draw(); document.getElementById(path)?.scrollIntoView({block: "center"}); }}, o.photo ? "이 장면의 사진 보기" : `비어 있는 사진 칸으로 가기 (${mine.required ? "필수" : "선택"})`)
      : h("button.link", {type: "button", onclick: () => { FL.photo_slots.push({path, where: pathName(path), what: "", how: "전체 모양이 보이게 가까이에서 찍어 주세요.", kind: "", required: false, click: false, ok: false, again: false, facts: o.facts || [], candidates: []}); opened.add(D.kind + "0"); mark(); draw(); document.getElementById(path)?.scrollIntoView({block: "center"}); }}, "사진 칸 더하기")), keys.filter(k => !HIDE.has(k)).map(k => {
      if (k === "labels") {
        const s = sceneOf(o.scene); if (!s) return null; const L = o.labels ||= {};
        for (const x of Object.keys(L)) if (!s.labels[x]) delete L[x];
        const used = Object.fromEntries([...(o.clues || o.items), ...(o.actions || [])].filter(c => c.spot).map((c, i) => [c.spot, c.name || `${o.play ? "항목" : "단서"} ${i + 1}`]));
        return [h("div.spots", {}, h("img", {src: url(o.scene), alt: s.about}), Object.entries(s.spots).map(([a, b]) => { const e = h("span" + (a in used ? ".used" : ""), {}, used[a] || b.name); e.style.left = b.pill[0] + "%"; e.style.top = b.pill[1] + "%"; return e; })),
          Object.entries(s.labels).map(([a, b]) => { const id = "f" + ++n; return h("div.f", {}, h("label", {for: id}, `${b.name} (선택)`), h("input", {id, type: "text", maxlength: "24", value: L[a] || "", oninput: e => { e.target.value ? L[a] = e.target.value : delete L[a]; mark(); }})); })];
      }
      const p = at(path, k);
      if (Array.isArray(o[k])) return list(o, k, ctx, p);
      if (o[k] && typeof o[k] === "object") return h("div.item.list", {}, h("b", {}, {order: "현장에서 듣는 첫마디", result: "고르면 나오는 결과 장면", good: "모두 맞혔을 때 나오는 장면"}[k] || k), group(o[k], k === "result" ? {...ctx, wrong: !o.correct} : ctx, p));
      return field(o, k, ctx, p);
    }));
  }
  const need = (node) => { const e = node.querySelectorAll(".empty, .over").length, m = node.querySelectorAll(".moved").length, p = node.querySelectorAll(".slot.need").length; return (p ? ` 필수 사진 ${p}장` : "") + (e ? ` 채울 칸 ${e}개` : "") + (m ? ` 바뀐 곳 ${m}개` : ""); };
  const part = (key, title, body) => h("details.part", {open: opened.has(key), ontoggle: e => e.target.open ? opened.add(key) : opened.delete(key)}, h("summary", {}, title, h("small", {}, need(body))), h("div", {}, body));
  function draw() {
    const y = scrollY; n = 0; cells = [];
    const P = {game: () => [["표지와 도입 만화", group(C, {}, "", ["title", "tagline", "cover", ...("minutes" in C ? ["minutes"] : []), "intro"])], [`현장: ${[...new Set(C.rounds.map(r => PLAYS[r.play || "talk"]))].join(", ")}`, group(C, {}, "", ["rounds"])], ["마무리에 남길 규칙", group(C.lesson, {}, "lesson")]],
      quiz: () => [["요약과 문제", group(C, {}, "", ["summary", "questions"])]], video: () => [["영상 대본", group(C, {}, "")]]}[D.kind]();
    box.replaceChildren(...[["사진 칸", slots()], ...P].map(([t, b], i) => part(D.kind + i, t, b)));
    const made = box.querySelectorAll(".tag.made").length, left = box.querySelectorAll(".f.empty, .f.over, .moved").length;
    $("only_box").hidden = !(made + left); $("only_text").textContent = `확인할 글 ${made + left}곳만 보기`;
    todo(); wrongs(); scrollTo(0, y);
  }
  $("only").onchange = e => { box.classList.toggle("only", e.target.checked); if (e.target.checked) box.querySelectorAll(".part").forEach(d => d.open = true); };
  /* ---- 빈칸을 차례로 입력: 어디를, 왜, 무엇을 써야 하는지 한 화면에 보여 준다 ---- */
  const HINT = {"title": "이야기의 제목을 씁니다.", "tagline": "직원이 처음 보는 표지 글입니다. 무슨 일이 벌어질지 한두 문장으로 씁니다.", "intro/caption": "이 컷의 때와 장소를 씁니다. 예: 오후 4시, 복도", "intro/line": "이 사람이 하는 말을 씁니다.",
    "rounds/when": "언제 벌어진 일인지 씁니다. 예: 작업 시작 전", "rounds/place": "직원이 가는 곳의 이름을 씁니다.", "rounds/order/line": "현장에서 처음 듣는 부탁이나 지시를 씁니다.",
    "rounds/clues/name": "그림에서 눌러 볼 물건의 이름을 짧게 씁니다.", "rounds/clues/detail": "그 물건을 눌렀을 때 보이는 모습을 씁니다. 아래 매뉴얼 문장이 지켜지지 않은 모습이면 좋습니다.", "rounds/clues/card": "이 단서로 알게 된 사실을 한 문장으로 씁니다.",
    "rounds/pushes/line": "규칙을 건너뛰자고 재촉하는 말을 씁니다.", "rounds/pushes/answers/reply": "단서를 들어 재촉을 막는 대답을 씁니다.", "rounds/pushes/comeback": "대답을 듣고 상대가 하는 말을 씁니다.",
    "rounds/items/harm": "매뉴얼이나 현장에서 아는 결과를 씁니다.", "rounds/actions/name": "그림 위 이름표에 쓸 행동을 짧게 씁니다.", "rounds/actions/detail": "그 행동을 하려 할 때 보이는 글을 씁니다.", "rounds/actions/button": "행동 버튼에 쓸 글입니다.", "rounds/question": "선택지를 고르기 전에 상대가 묻는 말을 씁니다.",
    "rounds/choices/result/title": "이 선택을 했을 때 벌어진 일을 짧은 제목으로 씁니다.", "rounds/choices/result/text": "이 선택을 했을 때 벌어진 일을 씁니다. 매뉴얼에 없는 사고나 수치를 사실처럼 쓰지 않습니다.",
    "rounds/items/name": "그림 위 이름표에 쓸 이름을 짧게 씁니다.", "rounds/items/text": "아래 매뉴얼 문장으로 할 일이나 눈앞의 상황을 한 줄로 씁니다.", "rounds/good/title": "모두 맞혔을 때 나올 짧은 제목을 씁니다.", "rounds/good/text": "모두 맞혔을 때 해 줄 말을 씁니다.",
    "lesson/title": "마지막 카드의 제목을 씁니다.", "lesson/steps": "직원이 기억할 행동을 한 문장으로 씁니다.", "lesson/rules/text": "매뉴얼에서 배운 규칙을 그대로 씁니다.",
    "summary": "매뉴얼에서 꼭 알아야 할 내용을 짧게 씁니다.", "questions/prompt": "직원에게 물을 질문을 씁니다.", "questions/explanation": "왜 이 답이 맞는지 씁니다.", "scenes/caption": "이 장면의 제목을 짧게 씁니다.", "scenes/narration": "화면 아래에 나올 설명을 씁니다."};
  const bad = c => wrong(pieceAt(c.path) ?? "", c.path, c.must), spare = c => D.spare[c.path] && !(pieceAt(c.path) ?? "").trim() ? 1 : 0, holes = () => cells.filter(bad).sort((a, b) => spare(a) - spare(b));
  const upto = (path, test) => { const p = path.split("/"); for (let i = p.length; i > 0; i--) { const q = p.slice(0, i).join("/"), x = pieceAt(q); if (x && typeof x === "object" && !Array.isArray(x) && test(x)) return [q, x]; } return ["", null]; };
  const isRight = path => { const m = path.match(/^(.*)\/choices\/(\d+)/); if (!m) return null; const o = pieceAt(m[1]); return typeof o.choices[0] === "string" ? o.correct_index === +m[2] : o.choices[+m[2]].correct; };
  const hint = path => { const key = path.replace(/\/\d+/g, ""), right = isRight(path);
    if (key === "lesson/steps" && C.rounds.some(r => r.play === "sequence")) return `${HINT[key]} 순서 맞추기의 단계는 여기에 빠져 있어도 직원 화면에 모두 나옵니다.`;
    return HINT[key] || (/choices(\/text)?$/.test(key) ? right ? "옳은 답입니다. 아래 매뉴얼 문장대로 하는 행동을 씁니다." : "틀린 답입니다. 서두르거나 잘 몰라서 할 법한 행동을 씁니다. 매뉴얼에 맞는 행동을 쓰면 정답이 둘이 됩니다." : "직원에게 보일 글을 씁니다."); };
  const lines = (o, path) => !o ? [] : Object.keys(o).sort((a, b) => D.order.indexOf(a) - D.order.indexOf(b)).flatMap(k => HIDE.has(k) || ["image", "spot", "speaker", "source_section", "effect", "clue", "choice", "scene", "labels", "cover"].includes(k) ? [] : typeof o[k] === "string" ? [[at(path, k), o[k]]] : Array.isArray(o[k]) ? o[k].flatMap((x, i) => typeof x === "string" ? [[`${path}/${k}/${i}`, x]] : lines(x, `${path}/${k}/${i}`)) : typeof o[k] === "object" ? lines(o[k], at(path, k)) : []);
  function guide(first) {
    let list = holes(), i = Math.max(0, list.findIndex(c => c.path === first)), changed = false; const total = list.length;
    const pane = h("div.fill"), d = dialog("빈칸 채우기", pane), heading = d.querySelector("h2"), close = d.querySelector("header .btn"); close.textContent = "저장하고 닫기";
    d.addEventListener("close", () => { draw(); if (changed) save(); });
    const go = k => { i = k; i < list.length ? step() : end(); };
    function end() {
      const left = list.filter(c => bad(c) && !spare(c)), extra = list.filter(spare).length, photo = FL.photo_slots.filter(s => s.required && !pieceAt(s.path)?.photo).length; heading.textContent = "빈칸 채우기";
      pane.replaceChildren(h("h3", {}, left.length ? `필수 항목 ${left.length}개 남았습니다` : extra ? "필수을 모두 채웠습니다" : "빈칸을 모두 채웠습니다"),
        h("p", {}, left.length ? "필수 항목을 모두 입력해야 검수를 요청할 수 있습니다." : extra ? `비워 둔 칸이 ${extra}개 있습니다. 그대로 두려면 비운 부분을 빼고 만드세요. 뺀 부분은 직원에게 보이지 않습니다.` : photo ? `이제 꼭 필요한 사진 ${photo}장을 넣으면 됩니다.` : D.kind === "video" ? "저장한 뒤 대본을 끝까지 읽어 보세요." : "저장한 뒤 직원이 보는 화면으로 한 번 해 보세요."),
        h("div.row", {}, left.length ? h("button.btn.main", {type: "button", onclick: () => { list = left; go(0); }}, "남은 칸 채우기") : extra ? h("button.btn.main", {type: "button", onclick: async () => { changed = false; d.close(); await cutEmpty(); }}, "비운 부분 빼고 만들기") : photo ? h("button.btn.main", {type: "button", onclick: () => { opened.add(D.kind + "0"); d.close(); box.querySelector(".slot.need")?.scrollIntoView({block: "center"}); }}, "사진 칸으로 가기")
          : D.kind !== "video" && h("button.btn.main", {type: "button", onclick: async () => { const go = !dirty || await save(); changed = false; if (go) location.assign($("try").href); }}, "저장하고 해 보기"), h("button.btn", {type: "button", onclick: () => d.close()}, "편집 화면으로")));
      pane.querySelector(".btn").focus();
    }
    function step() {
      const c = list[i], v = pieceAt(c.path) ?? "", [min, max] = D.limits[c.path.replace(/\/\d+/g, "")] || [1, 9999], ai = D.origin === "local_ai";
      const [p1, piece] = upto(c.path, x => "source_section" in x), [p2, near] = piece ? [p1, piece] : upto(c.path, () => true), proof = (piece?.facts || []).map(fact).filter(Boolean);
      const [, spot] = upto(c.path, x => "spot" in x), [, round] = upto(c.path, x => "scene" in x), key = upto(c.path, x => x.image)[1]?.image;
      const pin = spot && round && sceneOf(round.scene)?.spots[spot.spot], art = pin ? round.scene : key === "plain" ? null : key;
      const count = h("small.note"), why = h("p.why", {role: "alert"}), size = () => { count.textContent = max < 9999 ? `${input.value.trim().length}/${max}자${min > 2 ? `, ${min}자 이상` : ""}` : ""; };
      const input = h(c.big ? "textarea" : "input", {id: "fill", ...(c.big ? {rows: 3} : {type: "text"}), value: v, oninput: e => { c.set(e.target.value); changed = true; mark(); size(); why.textContent = ""; }, onkeydown: e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); next(); } }});
      const next = () => { const x = bad(c); if (x && !spare(c)) { why.textContent = x + ". 지금 쓰기 어려우면 ‘나중에’를 누르세요."; return input.focus(); } go(i + 1); };
      heading.textContent = `빈칸 채우기 ${i + 1}/${list.length}`;
      const others = lines(near, p2).filter(([p, t]) => p !== c.path && t.trim()).slice(0, 8);
      pane.replaceChildren(h("progress", {max: list.length, value: i, "aria-label": "채운 칸"}), h("div.two", {},
        h("div.stack", {}, h("h3", {}, pathName(c.path)), h("p", {}, h("b", {}, "쓸 내용 "), hint(c.path)), spare(c) ? h("p", {}, h("span.tag.soft", {}, "선택"), " ", D.spare[c.path] + ".") : h("p", {}, h("span.tag.ask", {}, "필수")),
          h("p.note", {}, h("b", {}, v.trim() ? "고칠 까닭 " : "비어 있는 까닭 "), v.trim() ? bad(c) + "." : ai ? "AI가 작성하지 못해 비워 둔 항목입니다." : "매뉴얼 문장만 입력된 초안입니다."),
          h("label", {for: "fill"}, LABEL[c.path.split("/").at(-1)] || "글", " ", count), input, why),
        h("div.stack.side", {}, art && h("div.spots", {}, h("img", {src: url(art), alt: images[art] || ""}), pin && (() => { const e = h("span.used", {}, spot.name || "여기"); e.style.left = pin.pill[0] + "%"; e.style.top = pin.pill[1] + "%"; return e; })()),
          proof.length > 0 && h("div.proof", {}, h("b", {}, "근거로 쓴 매뉴얼 문장"), proof.map(f => h("p", {}, `“${f.sentence}” `, h("small", {}, f.source_section)))),
          others.length > 0 && h("div", {}, h("b", {}, "같은 자리의 다른 글"), h("ul.near", {}, others.map(([p, t]) => h("li", {}, h("small", {}, pathName(p2 ? p.slice(p2.length + 1) : p) + (/choices\/\d+(\/text)?$/.test(p) ? isRight(p) ? " (옳은 답)" : " (틀린 답)" : "")), t)))))),
        h("div.row", {}, i > 0 && h("button.btn", {type: "button", onclick: () => go(i - 1)}, "이전"), h("button.btn.main", {type: "button", onclick: next}, i + 1 < list.length ? "다음 칸" : "마치기"), h("button.btn", {type: "button", onclick: () => go(i + 1)}, "나중에")));
      size(); input.focus(); d.scrollTop = 0;
    }
    total ? step() : end();
  }
  /* 맨 위 안내: 남은 칸을 자리별로 모아 보여 주고, 누르면 그 칸부터 채운다 */
  function todo() {
    const every = holes(), list = every.filter(c => !spare(c)), extra = every.length - list.length, by = {}; for (const c of list) { const p = c.path.split("/"), k = p.length > 3 ? 4 : 2, at = p.slice(0, D.kind === "game" ? k : 2).join("/"); (by[at] ||= []).push(c); }
    const loose = (C.rounds || []).flatMap((r, i) => (r.clues || r.items).map((c, j) => [c, `rounds/${i}/${r.clues ? "clues" : "items"}/${j}`])).filter(([c]) => c.spot === "");
    $("todo").replaceChildren(...(!every.length ? [] : [h("section.box.next", {}, h("div.head", {}, h("h2", {}, list.length ? `필수 항목 ${list.length}개 있습니다` : `선택 항목 ${extra}개 있습니다`), h("button.btn.main", {type: "button", onclick: () => guide()}, "차례로 입력")),
      extra > 0 && h("div.row", {}, h("p", {}, list.length ? `선택 항목 ${extra}개는 비워 두고 만들 수 있습니다.` : "다 채우지 않아도 됩니다. 비운 부분을 빼고 만들 수 있습니다."), h("button.btn.small", {type: "button", disabled: list.length > 0, onclick: cutEmpty}, "비운 부분 빼고 만들기")),
      h("ul.jump", {}, Object.entries(by).map(([k, cs]) => h("li", {}, h("button.link", {type: "button", onclick: () => guide(cs[0].path)}, pathName(k)), h("small", {}, cs.length > 1 || cs[0].path !== k ? cs.map(c => pathName(c.path.slice(k.length + 1) || c.path)).join(", ") : "")))))]),
      ...(loose.length ? [h("section.box", {}, h("p", {}, h("b", {}, `그림 속 자리를 정하지 않은 단서 ${loose.length}개. `), "정하지 않으면 직원에게는 그림 옆 글자 카드로 보입니다. 그림에 어울리는 물건이 있으면 자리를 정하세요."), h("div.row", {}, loose.map(([c, p]) => h("button.link", {type: "button", onclick: () => jump(p)}, c.name || pathName(p)))))] : []));
  }
  const errors = $("errors");
  /* 남은 일을 한 번에 모두 보여 주고, 누르면 그 자리로 데려간다 */
  function jump(path) {
    box.classList.remove("only"); $("only").checked = false; box.querySelectorAll(".part").forEach(d => d.open = true);
    const slot = path.startsWith("slot:"), p = slot ? path.slice(5).split("/") : path.split("/"); let e = slot ? document.getElementById(path.slice(5)) : null;
    for (let i = p.length; i > 0 && !e; i--) e = box.querySelector(`[data-path="${p.slice(0, i).join("/")}"]`);
    e ||= box; e.scrollIntoView({block: "start"}); e.classList.add("here"); setTimeout(() => e.classList.remove("here"), 2500); e.querySelector("input,textarea,select,button")?.focus({preventScroll: true});
  }
  function showErrors(all, open = false) {
    const gap = all.filter(x => x.text.endsWith("채우지 않은 칸입니다.")), rest = all.filter(x => !gap.includes(x)), left = unchecked(), must = gap.filter(x => !D.spare[x.path]).length;
    const item = (text, go) => h("li", {}, h("button.link", {type: "button", onclick: go}, text)), rows = [
      must > 0 && item(`필수 ${must}개`, () => guide()), gap.length > must && item(`비워 둔 칸 ${gap.length - must}개. 채우거나 빼고 만들기`, () => $("todo").scrollIntoView({block: "center"})),
      ...rest.map(x => item(x.text, () => jump(x.path))),
      ...(left ? open_().map(g => item(`답 확인: ${g.name}`, () => $("w-" + g.path.replaceAll("/", "-"))?.scrollIntoView({block: "center"}))) : [])].filter(Boolean);
    const total = must + (gap.length > must ? 1 : 0) + rest.length + left, was = errors.querySelector("details")?.open;
    errors.className = rows.length ? "warn" : ""; errors.replaceChildren(...(rows.length ? [h("details", {open: open || was || rows.length < 4}, h("summary", {}, h("b", {}, `검수 요청 전 확인 사항 ${total}가지`)), h("p.note", {}, "누르면 그 자리로 갑니다."), h("ul.todo-list", {}, rows))] : []));
    return total;
  }
  async function save(trim = false) {
    saved.textContent = "저장하는 중입니다.";
    const a = await call("PUT", `/api/studio/courses/${D.id}`, {edit_no: D.edit_no, content: C, fields: FL, ...(trim === true && {trim: true})});
    if (a.error) { saved.textContent = a.error; return false; }
    for (const [mine, got] of a.content ? [[C, a.content], [FL, a.fields]] : []) { Object.keys(mine).forEach(k => delete mine[k]); Object.assign(mine, got); }
    D.edit_no = a.edit_no; delete FL.dropped; const picked = JSON.stringify(D.basis) !== JSON.stringify(a.basis); delete FL.basis; for (const k of ["wrongs", "groups", "around", "pairs", "solved", "fix", "basis"]) D[k] = a[k]; D.spare = a.spare; D.errors = a.errors; dirty = false; if (a.content || picked) draw();      // 부분을 뺐으면 칸 목록부터 새로 만든다
    document.querySelectorAll("[name=edit_no]").forEach(e => e.value = D.edit_no);
    const left = showErrors(a.errors); saved.textContent = left ? `저장했습니다. 검수를 요청하기 전에 할 일이 ${left}가지 있습니다.` : "저장했습니다. 검수를 요청할 수 있습니다."; todo(); wrongs();
    return true;
  }
  const cutEmpty = async () => { if (await save(true)) { saved.textContent = "비운 부분을 빼고 저장했습니다. " + (showErrors(D.errors) ? "남은 일을 확인하세요." : "검수를 요청할 수 있습니다."); } };
  $("save").onclick = () => save();
  if ($("try")) $("try").onclick = async e => { if (!dirty) return; e.preventDefault(); if (await save()) location.assign(e.target.href); };
  document.querySelectorAll("form.more").forEach(f => f.addEventListener("submit", async e => { if (!dirty) return; e.preventDefault(); e.stopPropagation(); if (await save()) f.submit(); }));
  $("submit").onsubmit = async e => { const f = e.target; e.preventDefault(); if (dirty && !await save()) return;
    const left = showErrors(D.errors, true); if (left) { saved.textContent = `아직 검수를 요청할 수 없습니다. 할 일이 ${left}가지 남았습니다.`; return errors.scrollIntoView({block: "center"}); }
    f.submit(); };
  const holder = p => { const i = p.lastIndexOf("/"), o = pieceAt(p); if (Array.isArray(o)) return [{text: o.map((x, n) => `${n + 1}. ${x.text}`).join("\n")}, "text"]; return typeof o === "string" ? [pieceAt(p.slice(0, i)), +p.slice(i + 1)] : [o, "text"]; };
  edit = {save: async () => { const ok = await save(); if (ok) draw(); return ok; }, get: p => pieceAt(p) == null ? "" : holder(p)[0]?.[holder(p)[1]] ?? "", set: (p, t) => { if (pieceAt(p) == null) return; const [o, k] = holder(p); o[k] = t; FL.unsourced = FL.unsourced.filter(x => x !== p && x !== p + "/text"); mark(); },
    near: p => { const list = pieceAt(p.slice(0, p.lastIndexOf("/"))); return Array.isArray(list) ? list.map(x => (typeof x === "string" ? x : x.text).trim()) : []; },
    left: () => showErrors(D.errors),
    show: p => { box.querySelectorAll(".part").forEach(d => d.open = true); const key = p.split("/").slice(0, D.kind === "quiz" ? 2 : 4).join("/"), e = box.querySelector(`[data-path="${key}"]`); e?.scrollIntoView({block: "start"}); }};
  showErrors(D.errors); draw();
}

/* 상담: 새로 온 글과 차림표의 숫자를 다시 열지 않고 바꾼다. 저절로 묻는 것이라 로그인을 이어 가게 하지 않는다 */
if (location.pathname === "/studio/admin") {
  const talk = document.querySelector("[data-live=talk], [data-live=list]"), low = () => { const m = document.querySelector("[data-live=talk] .mail"); if (m) m.scrollTop = m.scrollHeight; };
  const look = async () => {
    if (!document.hidden && !document.querySelector("[data-asked]")) try {
      const r = await fetch(location.pathname + location.search, {headers: {"X-Quiet": "1"}}), page = r.ok && !r.redirected && new DOMParser().parseFromString(await r.text(), "text/html");
      if (page) document.querySelectorAll("[data-live]").forEach(o => { const n = page.querySelector(`[data-live=${o.dataset.live}]`); if (n && n.innerHTML !== o.innerHTML && !document.querySelector("[data-asked]")) { o.innerHTML = n.innerHTML; if (o.dataset.live === "talk") low(); } });
    } catch { /* 다음 차례에 다시 묻는다 */ }
    setTimeout(look, talk ? 3000 : 20000);
  };
  setTimeout(look, talk ? 3000 : 20000); low();
}
document.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.target.matches?.("textarea[data-enter]")) { e.preventDefault(); if (e.target.value.trim()) e.target.form.requestSubmit(); } });
/* 로고 미리 보기: 저장하기 전에 고치는 대로 보여 준다 */
const brandForm = document.querySelector("#brand_form");
if (brandForm) {
  const f = brandForm.elements, logo = document.querySelector(".brand-see .logo"), slogan = document.querySelector(".brand-see small"); let src = brandForm.dataset.image || "";
  const draw = () => {
    const kids = []; if (f.show.value !== "text" && src) { const i = document.createElement("img"); i.src = src; i.alt = ""; kids.push(i); }
    if (f.show.value !== "image" || !src) { const t = document.createElement("span"); t.textContent = f.name.value; kids.push(t); }
    logo.replaceChildren(...kids); logo.className = `logo own ${f.font.value}`; logo.style.setProperty("color", f.color.value, "important"); slogan.textContent = f.slogan.value;
  };
  /* 서버가 저장할 때처럼 둘레의 투명한 여백을 걷어 낸다 */
  const snug = async url => { try {
    const i = new Image(); i.src = url; await i.decode(); const k = Math.min(1, 800 / Math.max(i.width, i.height)), c = document.createElement("canvas"), g = c.getContext("2d"), w = c.width = Math.max(1, Math.round(i.width * k)), hh = c.height = Math.max(1, Math.round(i.height * k)); g.drawImage(i, 0, 0, w, hh);
    const a = g.getImageData(0, 0, w, hh).data; let l = w, t = hh, r = -1, b = -1; for (let y = 0; y < hh; y++) for (let x = 0; x < w; x++) if (a[(y * w + x) * 4 + 3]) { if (x < l) l = x; if (x > r) r = x; if (y < t) t = y; b = y; }
    if (r < 0) return url; const o = document.createElement("canvas"); o.width = r - l + 1; o.height = b - t + 1; o.getContext("2d").drawImage(c, -l, -t); return o.toDataURL(); } catch { return url; } };
  brandForm.addEventListener("input", draw);
  f.file.addEventListener("change", () => { const file = f.file.files[0]; if (!file) return; const r = new FileReader(); r.onload = async () => { src = await snug(r.result); if (f.show.value === "text") f.show.value = "both"; draw(); }; r.readAsDataURL(file); });
  draw();
}
/* 홈 배너와 로그인 그림 미리 보기 */
const bannerForm = document.querySelector("#banner_form");
if (bannerForm) {
  const f = bannerForm.elements, see = bannerForm.querySelector(".banner"), gate = bannerForm.querySelector(".gate-see"), pic = {home: bannerForm.dataset.home, gate: bannerForm.dataset.gate};
  const draw = () => {
    const [r, g, b] = [1, 3, 5].map(i => parseInt(f.back.value.slice(i, i + 2), 16)); see.style.background = f.back.value; see.classList.toggle("lit", r * .3 + g * .59 + b * .11 > 150);
    see.querySelector("small").textContent = f.label.value || "새로 열린 교육"; see.querySelector("h4").textContent = f.title.value || "지금 할 교육 제목";
    for (const [k, e] of [["home", see.querySelector("i")], ["gate", gate]]) { e.style.backgroundImage = `url("${pic[k]}")`; e.style.backgroundPosition = `50% ${f[k + "_at"].value}%`; }
  };
  bannerForm.addEventListener("input", draw);
  for (const k of ["home", "gate"]) f[k].addEventListener("change", () => { const file = f[k].files[0]; if (!file) return; const r = new FileReader(); r.onload = () => { pic[k] = r.result; draw(); }; r.readAsDataURL(file); });
  draw();
}
