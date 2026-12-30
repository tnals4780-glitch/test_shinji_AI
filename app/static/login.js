"use strict";
/* 쓰던 화면을 떠나지 않고 다시 로그인하기. 게임 화면과 운영실이 함께 쓴다. */
let asking = null;
const el = (tag, props = {}, ...kids) => { const e = document.createElement(tag); for (const [k, v] of Object.entries(props)) k in e && typeof v !== "string" ? e[k] = v : e.setAttribute(k, v); e.append(...kids); return e; };

/* 로그인이 끝났거나 보안 값이 바뀌었을 때 부른다. 같은 계정이면 새 보안 값을, 이어서 할 수 없으면 null 을 돌려준다 */
export async function recover(id) {
  const r = await fetch("/api/me", {headers: {"X-Quiet": "1"}}).catch(() => null);
  if (r?.ok) { const me = await r.json(); return me.id === id ? me.csrf : (await other(), null); }
  return r?.status === 401 ? asking ||= signIn(id).finally(() => asking = null) : null;
}
function box(title, ...kids) {
  const d = el("dialog", {class: "signin", "aria-label": title}, el("h2", {}, title), ...kids, el("p", {class: "alarm"}, el("b", {}, "사람이 다쳤거나 위험하면 기다리지 마세요."), " " + document.body.dataset.help));
  document.body.append(d); d.showModal();
  return [d, new Promise(done => d.addEventListener("close", () => { d.remove(); done(d.returnValue || null); }))];
}
const other = () => box("다른 계정으로 바뀌었습니다", el("p", {}, "이 브라우저에서 다른 계정이 로그인했습니다. 이 화면에 쓰던 내용은 저장할 수 없으니 필요한 글은 복사해 두고 새로 고쳐 주세요."),
  el("div", {}, el("button", {type: "button", class: "btn main", onclick: () => location.reload()}, "새로 고치기")))[1];
function signIn(id) {
  const name = el("input", {id: "again-login", type: "text", autocomplete: "username", autocapitalize: "none", required: true}), word = el("input", {id: "again-password", type: "password", autocomplete: "current-password", required: true});
  const why = el("p", {class: "error", role: "alert", hidden: true}), go = el("button", {class: "btn main"}, "이어서 하기"), stop = el("button", {class: "btn", type: "button"}, "나중에 하기");
  const form = el("form", {}, el("div", {}, el("label", {for: "again-login"}, "아이디"), name), el("div", {}, el("label", {for: "again-password"}, "비밀번호"), word), why, el("div", {class: "row"}, go, stop));
  const [d, closed] = box("다시 로그인해 주세요", el("p", {}, "로그인 시간이 끝났습니다. 다시 로그인하면 이 화면에서 그대로 이어집니다. 마지막으로 저장한 뒤에 한 일은 아직 이 화면에만 있습니다."), form);
  stop.onclick = () => d.close();
  form.onsubmit = async e => {
    e.preventDefault(); e.stopPropagation(); go.disabled = true; why.hidden = true;
    const r = await fetch("/api/login", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({login: name.value, password: word.value})}).catch(() => null);
    const a = r ? await r.json().catch(() => ({})) : {}; go.disabled = false;
    if (!r?.ok) { why.textContent = a.error || "서버에 연결하지 못했습니다. 잠시 뒤 다시 해 주세요."; why.hidden = false; word.value = ""; return word.focus(); }
    if (a.must_change) return location.assign("/password");
    if (a.id !== id) { d.close(); return other(); }
    d.close(a.csrf);
  };
  name.focus();
  return closed;
}
