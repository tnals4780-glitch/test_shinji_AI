/* 카툰풍 공장 기계실 통로. 면은 몇 단계로 끊어 칠하고(toon), 모서리마다 먹선을 긋는다. game.js 의 street() 가 자리(at, x)와 걸음(phase, pace)을 넘기면 그대로 그린다.
   길 위의 거리 150 이 1미터다. 통로는 -z 로 뻗고, 내 캐릭터는 z = -at/150 에 선다 */
import * as T from "./three.js";
const {RoundedBoxGeometry, mergeGeometries} = T;

/* 카툰 명암은 셋으로 끊고(steps), 빛을 마주 보는 좁은 면은 한 단계 더 밝게 칠한다(shine) */
const steps = () => { const t = new T.DataTexture(new Uint8Array([88, 88, 88, 196, 196, 255, 255, 255]), 8, 1, T.RedFormat); t.minFilter = t.magFilter = T.NearestFilter; t.needsUpdate = true; return t; };
const shine = (m, k, at) => { m.onBeforeCompile = p => { p.fragmentShader = p.fragmentShader.replace("#include <opaque_fragment>", `outgoingLight += mix(diffuseColor.rgb, vec3(1.), .55) * ${k.toFixed(3)} * smoothstep(${at.toFixed(3)}, ${(at + .006).toFixed(3)}, dot(normal, normalize(vec3(.32, .8, .52))));\n#include <opaque_fragment>`); }; m.customProgramCacheKey = () => `shine${k}/${at}`; return m; };

const S = 1 / 150, H = 4.6, {PI} = Math, V = (x, y, z) => new T.Vector3(x, y, z), INK = "#1c1a26";

/* 표지판·간판·계기판은 캔버스에 그려 붙인다 */
const paper = (w, h, draw) => { const c = document.createElement("canvas"); c.width = w; c.height = h; draw(c.getContext("2d"), w, h); const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8; return t; };
const FONT = getComputedStyle(document.body).fontFamily;
function lines(g, text, w, most) {
  const out = []; let l = "";
  for (const word of String(text).split(/(?<= )/)) { if (l && g.measureText(l + word).width > w) { out.push(l.trim()); l = ""; } for (const ch of word) { if (g.measureText(l + ch).width > w) { out.push(l); l = ""; } l += ch; } }
  if (l.trim()) out.push(l.trim()); if (out.length > most) { out.length = most; out[most - 1] = out[most - 1].slice(0, -1) + "…"; } return out;
}
const picture = src => new Promise(ok => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; });
const sign = (s, img, W, Hh, k) => paper(W, Hh, g => {
  const big = W * .064 * k, small = W * .043 * k, pad = W * .045; g.font = `700 ${big}px ${FONT}`; const T2 = lines(g, s.title, W - pad * 2, 2), low = pad * 1.5 + small * 2.7 + big * 1.28 * T2.length, y0 = Hh - low;
  if (img) { const k = Math.max(W / img.width, y0 / img.height), w = img.width * k, h = img.height * k; g.save(); g.beginPath(); g.rect(0, 0, W, y0); g.clip(); if (!s.act) g.filter = "grayscale(1) brightness(.8)"; g.drawImage(img, (W - w) / 2, (y0 - h) / 2, w, h); g.restore(); }
  else { const q = g.createRadialGradient(W / 2, y0 / 2, 10, W / 2, y0 / 2, W * .6); q.addColorStop(0, "#3f74d8"); q.addColorStop(1, "#12275c"); g.fillStyle = q; g.fillRect(0, 0, W, y0); g.fillStyle = "#fff"; g.textAlign = "center"; g.textBaseline = "middle"; g.font = `900 ${y0 * .62}px ${FONT}`; g.fillText("?", W / 2, y0 * .53); g.textAlign = "left"; g.textBaseline = "alphabetic"; }
  g.fillStyle = "#14181d"; g.fillRect(0, y0, W, low); g.fillStyle = s.goal && !s.here ? "#ffb224" : s.act ? "#2f9bff" : "#7b858e"; g.fillRect(0, y0, W, W * .009);
  let y = y0 + pad + small * .8; g.font = `500 ${small}px ${FONT}`; g.fillStyle = "#aeb9c4"; g.fillText(lines(g, s.kind, W - pad * 2, 1)[0] || "", pad, y); g.font = `700 ${big}px ${FONT}`; g.fillStyle = "#fff"; for (const l of T2) { y += big * 1.28; g.fillText(l, pad, y); }
  y += small * 1.65; g.font = `700 ${small}px ${FONT}`; g.fillStyle = s.goal && !s.here ? "#ffc34d" : s.act ? "#6cbcff" : "#99a4ae"; g.fillText(lines(g, s.note, W - pad * 2, 1)[0] || "", pad, y);
});

const tone = s => s.goal && !s.here ? "#ff8a00" : s.quiz ? "#ff9d1c" : s.act ? "#1677ff" : "#5f6a73";
/* 기계 위에 다는 이름판. 글이 두 줄이면 그만큼 높아진다 */
const plate2 = (s, W, k) => {
  const big = W * .07 * k, small = W * .046 * k, pad = W * .05, probe = document.createElement("canvas").getContext("2d"); probe.font = `700 ${big}px ${FONT}`; const L = lines(probe, s.title, W - pad * 2, 2), Hh = Math.round(pad * 1.7 + small * 2.5 + big * 1.25 * L.length);
  return [Hh / W, paper(W, Hh, g => {
    const off = !s.act && !s.here, c = off ? "#99a4ae" : s.goal || s.quiz ? "#ffd22e" : "#7cc4ff"; g.fillStyle = off ? "#3a4048" : "#1c2140"; g.fillRect(0, 0, W, Hh); g.fillStyle = c; g.fillRect(0, 0, W * .022, Hh);
    let y = pad + small * .75; g.font = `700 ${small}px ${FONT}`; const nw = g.measureText(s.note).width; g.fillStyle = c; g.fillText(lines(g, s.kind, W - pad * 3 - nw, 1)[0] || "", pad, y); g.fillStyle = "#c9d3ea"; g.textAlign = "right"; g.fillText(s.note, W - pad, y); g.textAlign = "left";
    y += small * .55; g.font = `700 ${big}px ${FONT}`; g.fillStyle = off ? "#c3c9cf" : "#fff"; for (const l of L) { y += big * 1.25; g.fillText(l, pad, y); }
  })];
};

export async function open({view, stops, rows, end, start, size, sign: door}) {
  const [imgs] = await Promise.all([Promise.all(stops.map(s => s.src && !s.machine ? picture(s.src) : null)), document.fonts?.ready]);
  const r = new T.WebGLRenderer({antialias: true, powerPreference: "high-performance"}); r.shadowMap.enabled = true; r.shadowMap.type = T.PCFShadowMap;
  const junk = [], keep = o => (junk.push(o), o), scene = new T.Scene(), fog = new T.Color("#a9cfdb"); scene.background = fog; scene.fog = new T.Fog(fog, 16, 62);
  const cam = new T.PerspectiveCamera(42, 1, .1, 90), ratio = size.ratio, wideT = Math.min(Math.max((ratio - .6) / 1, 0), 1);
  const bw = 1.36 + 1.0 * wideT, bh = 1.72 - .1 * wideT, sideX = 1.17 + 1.63 * wideT, W = sideX + bw / 2 + 2 - .05 * wideT, Z1 = 13, Z0 = -end * S, L = Z1 - Z0, mid = (Z1 + Z0) / 2;

  /* 재질: 단색을 몇 단계 명암으로 끊어 칠한다 */
  const ramp = keep(steps()), std = ({metalness, roughness, envMapIntensity, ...o}) => keep(new T.MeshToonMaterial({gradientMap: ramp, ...o}));
  const M = Object.fromEntries(Object.entries({steel: "#d3dfe6", dark: "#3b4256", galv: "#c3d9e2", beam: "#5f8fa8", red: "#f0523d", yellow: "#ffc72e", blue: "#2f8df0", green: "#35b88a", silver: "#dbe8ee", cream: "#fff0cf", orange: "#ff8a35", navy: "#3f6fc4", rubber: "#2e3040", glass: "#a6e6ff"}).map(([k, color]) => [k, std({color})]));
  for (const k of ["steel", "red", "yellow", "blue", "green", "silver", "orange", "navy", "glass"]) shine(M[k], .3, .965);
  M.shell = std({color: "#fff0cf"}); M.wire = std({color: "#3b4256"});      // 천장등 갓과 줄: 바닥에 그림자를 떨어뜨리지 않는다
  M.lamp = std({color: "#fff", emissive: "#fff6cf", emissiveIntensity: 1}); M.led = ["#3ff07a", "#ffd02e", "#ff4b40"].map(c => std({color: c, emissive: c, emissiveIntensity: .8}));
  /* 손으로 칠한 듯한 벽과 바닥: 바탕색 위에 판 이음매, 얼룩, 긁힌 자국 */
  const rnd = (n => () => (n = n * 16807 % 2147483647) / 2147483647)(4242);
  const plaster = (base, dark, light, seams) => keep(paper(1024, 1024, (g, w) => {
    g.fillStyle = base; g.fillRect(0, 0, w, w); g.lineCap = "round";
    for (let i = 0; i < 16; i++) { g.globalAlpha = .3; g.fillStyle = i % 2 ? light : dark; g.beginPath(); const x = 120 + rnd() * 780, y = 120 + rnd() * 780, a = 30 + rnd() * 80; g.ellipse(x, y, a, a * (.25 + rnd() * .3), rnd() * .5 - .25, 0, 7); g.ellipse(x + a * .7, y + a * .12, a * .5, a * .16, 0, 0, 7); g.fill(); }
    g.globalAlpha = .8; g.strokeStyle = dark; for (let i = 0; i < 12; i++) { const x = 80 + rnd() * 860, y = 80 + rnd() * 860; g.lineWidth = 3 + rnd() * 4; g.beginPath(); g.moveTo(x, y); g.lineTo(x + 26 + rnd() * 50, y - 6 - rnd() * 14); g.stroke(); }
    g.globalAlpha = 1; for (const [x, y, a, b] of seams) { g.fillStyle = light; g.fillRect(x + (a < b ? 9 : 0), y + (a < b ? 0 : 9), a, b); g.fillStyle = INK; g.fillRect(x, y, a, b); }
  }));
  const spread = (t, u, v) => { const c = keep(t.clone()); c.wrapS = c.wrapT = T.RepeatWrapping; c.repeat.set(u, v); c.needsUpdate = true; return c; };

  /* 같은 재질끼리 한 덩어리로 합쳐 그린다 */
  const heap = new Map(), at4 = new T.Matrix4(), add = (m, g, x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0, base = null) => { g = g.index ? g.toNonIndexed() : g.clone(); g.applyMatrix4(at4.compose(V(x, y, z), new T.Quaternion().setFromEuler(new T.Euler(rx, ry, rz)), V(1, 1, 1))); if (base) g.applyMatrix4(base); for (const k of Object.keys(g.attributes)) if (!["position", "normal", "uv"].includes(k)) g.deleteAttribute(k); (heap.get(m) || heap.set(m, []).get(m)).push(g); };
  const box = (w, h, d, q = .012) => new RoundedBoxGeometry(w, h, d, 2, Math.min(q, w / 2.1, h / 2.1, d / 2.1)), cyl = (a, h, b = a, n = 28) => new T.CylinderGeometry(b, a, h, n), ring = (a, b, n = 28) => new T.TorusGeometry(a, b, 10, n), turn = P => new T.LatheGeometry(P.map(p => new T.Vector2(...p)), 40);
  const flange = (m, x, y, z, a, axis, base) => { const q = axis === "x" ? [0, 0, PI / 2] : axis === "z" ? [PI / 2, 0, 0] : [0, 0, 0]; for (const d of [-.022, .022]) add(m, cyl(a * 1.55, .032), x + (axis === "x" ? d : 0), y + (axis === "y" ? d : 0), z + (axis === "z" ? d : 0), ...q, base); for (let i = 0; i < 8; i++) { const t = i * PI / 4, c = Math.cos(t) * a * 1.3, s = Math.sin(t) * a * 1.3; add(M.steel, cyl(a * .13, .1, a * .13, 6), x + (axis === "x" ? 0 : c), y + (axis === "y" ? 0 : s), z + (axis === "z" ? 0 : axis === "x" ? c : s), ...q, base); } };
  const pipe = (m, P, a, base, bend = .16) => { const c = new T.CurvePath(); let p = V(...P[0]); for (let i = 1; i < P.length; i++) { const q = V(...P[i]); if (i < P.length - 1) { const n = V(...P[i + 1]), u = q.clone().sub(p).normalize(), w = n.clone().sub(q).normalize(), s = q.clone().addScaledVector(u, -bend), e = q.clone().addScaledVector(w, bend); c.add(new T.LineCurve3(p, s)); c.add(new T.QuadraticBezierCurve3(s, q, e)); p = e; } else c.add(new T.LineCurve3(p, q)); } add(m, new T.TubeGeometry(c, Math.max(12, P.length * 22), a, 16), 0, 0, 0, 0, 0, 0, base); };
  const wheel = (m, x, y, z, a, base, rx = 0) => { add(m, ring(a, a * .12), x, y, z, rx, 0, 0, base); for (let i = 0; i < 3; i++) add(m, cyl(a * .07, a * 2, a * .07, 8), x, y, z, rx, 0, i * PI / 3, base); add(M.steel, cyl(a * .18, .1), x, y, z, rx + PI / 2, 0, 0, base); };
  const movers = [], live = new T.Group(); scene.add(live);
  const dial = keep(paper(128, 128, g => { g.fillStyle = "#f6f5ee"; g.arc(64, 64, 64, 0, 7); g.fill(); g.lineWidth = 7; for (const [c, a, b] of [["#2fa14f", 2.4, 5], ["#e0a11b", 5, 6], ["#cf2f25", 6, 7]]) { g.strokeStyle = c; g.beginPath(); g.arc(64, 64, 50, a, b); g.stroke(); } g.fillStyle = "#222"; g.font = "bold 17px sans-serif"; g.textAlign = "center"; g.fillText("MPa", 64, 98); })), dialM = std({map: dial, roughness: .25});
  const gauge = (x, y, z, a, base) => { add(M.steel, cyl(a * 1.12, .05), x, y, z, PI / 2, 0, 0, base); const f = new T.Mesh(keep(new T.CircleGeometry(a, 28)), dialM), n = new T.Mesh(keep(new T.BoxGeometry(a * .07, a * .9, .004).translate(0, a * .32, 0)), M.led[2]), p = new T.Group(); p.add(f, n); n.position.z = .004; p.position.set(x, y, z + .028); const o = new T.Group(); o.applyMatrix4(base); o.add(p); live.add(o); const ph = x * 9 + z * 5; movers.push(t => { n.rotation.z = .5 * Math.sin(t * .9 + ph) + .12 * Math.sin(t * 7 + ph); }); };
  const sticker = (tx, w, h, x, y, z, b) => { const p = new T.Mesh(keep(new T.PlaneGeometry(w, h)), tx), o = new T.Group(); p.position.set(x, y, z); o.applyMatrix4(b); o.add(p); live.add(o); };

  /* 바닥·벽·천장 */
  const slab = (m, w, h, x, y, z, rx, ry, order = 0) => { const o = new T.Mesh(keep(new T.PlaneGeometry(w, h)), m); o.position.set(x, y, z); o.rotation.set(rx, ry, 0, "YXZ"); o.receiveShadow = true; o.renderOrder = order; scene.add(o); return o; };
  const lane = Math.max(.52, sideX - bw / 2 - .3), decal = {polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2};
  const floorT = plaster("#c9d6dc", "#aabcc6", "#e2ecf0", [[0, 0, 7, 1024], [0, 0, 1024, 7]]), laneT = plaster("#58c79c", "#3fae85", "#7fdcb6", [[0, 0, 1024, 7]]), wallT = plaster("#bfe0e6", "#9fcad4", "#dcf1f3", [[0, 0, 7, 1024], [0, 340, 1024, 5]]), dadoT = plaster("#3aa393", "#2b8a7d", "#5cbdac", [[0, 0, 7, 1024]]);
  slab(std({map: spread(floorT, W * 2 / 2.4, L / 2.4)}), W * 2, L, 0, 0, mid, -PI / 2, 0);
  slab(std({map: spread(laneT, 1, L / 2.4), ...decal}), lane * 2, L, 0, .002, mid, -PI / 2, 0, 1);
  const line = std({map: keep(paper(64, 8, (g, w, h) => { g.fillStyle = INK; g.fillRect(0, 0, w, h); g.fillStyle = "#ffd22e"; g.fillRect(9, 0, w - 18, h); g.fillStyle = "#fff0a0"; g.fillRect(14, 0, 8, h); })), ...decal}); for (const s of [-1, 1]) slab(line, .17, L, s * lane, .004, mid, -PI / 2, 0, 2);
  const wallM = std({map: spread(wallT, L / 3.2, H / 3.2)}), dado = std({map: spread(dadoT, L / 3.2, .42)}), hazard = keep(paper(256, 64, (g, w, h) => { g.fillStyle = "#ffc91f"; g.fillRect(0, 0, w, h); g.fillStyle = INK; for (let i = -1; i < 3; i++) { g.beginPath(); g.moveTo(i * 128, h); g.lineTo(i * 128 + 64, h); g.lineTo(i * 128 + 128, 0); g.lineTo(i * 128 + 64, 0); g.fill(); } g.fillRect(0, 0, w, 6); g.fillRect(0, h - 6, w, 6); }));
  const hz = std({map: spread(hazard, L / .6, 1)});
  for (const s of [-1, 1]) { slab(wallM, L, H, s * W, H / 2, mid, 0, -s * PI / 2); slab(dado, L, 1.35, s * (W - .012), .675, mid, 0, -s * PI / 2); slab(hz, L, .15, s * (W - .016), 1.4, mid, 0, -s * PI / 2); add(M.dark, box(.05, .14, L), s * (W - .03), .07, mid); }
  slab(std({map: spread(keep(paper(128, 8, (g, w, h) => { g.fillStyle = "#6fa0b8"; g.fillRect(0, 0, w, h); g.fillStyle = "#8dbbd0"; g.fillRect(16, 0, 34, h); g.fillStyle = "#4d7c95"; g.fillRect(80, 0, 40, h); g.fillStyle = INK; g.fillRect(76, 0, 5, h); })), W * 2.6, 1)}), W * 2, L, 0, H, mid, PI / 2, 0);
  /* 등 아래 번지는 빛과 벽 밑 그늘. 먹선을 긋지 않도록 1번 층에 둔다 */
  const veil = (g, m, x, y, z, rx = 0) => { const o = new T.Mesh(g, m); o.position.set(x, y, z); o.rotation.x = rx; o.layers.set(1); o.renderOrder = 5; scene.add(o); return o; }, soft = o => keep(new T.MeshBasicMaterial({transparent: true, depthWrite: false, fog: false, ...o}));
  const pool = soft({map: keep(paper(256, 256, (g, w) => { for (const [a, k] of [[126, .05], [96, .06], [62, .08]]) { g.fillStyle = `rgba(255,246,196,${k})`; g.beginPath(); g.arc(w / 2, w / 2, a, 0, 7); g.fill(); } })), polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4}), beamM = soft({map: keep(paper(8, 256, (g, w, h) => { const q = g.createLinearGradient(0, 0, 0, h); q.addColorStop(0, "rgba(255,248,205,.07)"); q.addColorStop(1, "rgba(255,248,205,0)"); g.fillStyle = q; g.fillRect(0, 0, w, h); })), side: T.DoubleSide});
  const poolG = keep(new T.PlaneGeometry(2.9, 3.4)), coneG = keep(new T.CylinderGeometry(.14, .62, 2, 24, 1, true)), shade = soft({map: keep(paper(64, 8, (g, w, h) => { const q = g.createLinearGradient(0, 0, w, 0); q.addColorStop(0, "rgba(28,40,66,.5)"); q.addColorStop(1, "rgba(28,40,66,0)"); g.fillStyle = q; g.fillRect(0, 0, w, h); })), polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3, side: T.DoubleSide});
  for (const s of [-1, 1]) { const o = veil(keep(new T.PlaneGeometry(1.9, L)), shade, s * (W - .95), .006, mid, -PI / 2); o.scale.x = -s; }

  /* 철골, 덕트, 배관, 조명 */
  
  for (let z = Z1 - 1; z > Z0 + .5; z -= 4) {
    for (const s of [-1, 1]) { const x = s * (W - .16); add(M.beam, box(.24, H, .03), x, H / 2, z - .13); add(M.beam, box(.24, H, .03), x, H / 2, z + .13); add(M.beam, box(.025, H, .24), x, H / 2, z); add(M.steel, box(.34, .03, .4), x, .015, z); }
    add(M.beam, box(W * 2, .03, .22), 0, H - .06, z); add(M.beam, box(W * 2, .03, .22), 0, H - .38, z); add(M.beam, box(W * 2, .3, .025), 0, H - .22, z);
  }
  for (let z = Z1 - 3; z > Z0 + 1; z -= 4) { for (const x of wideT > .4 ? [-1.25, 1.25] : [0]) { veil(poolG, pool, x, .008, z, -PI / 2); veil(coneG, beamM, x, H - 1.9, z); add(M.shell, box(.3, .07, 1.7, .02), x, H - .82, z); add(M.lamp, box(.2, .03, 1.6, .012), x, H - .865, z); for (const d of [-.65, .65]) add(M.wire, cyl(.008, .75, .008, 6), x, H - .42, z + d); } }
  const dx = W * .62; add(M.galv, box(.8, .46, L), dx, H - .72, mid); for (let z = Z1; z > Z0; z -= 1.25) { add(M.galv, box(.88, .54, .05), dx, H - .72, z); }
  for (let z = Z1 - 2.6; z > Z0 + 1; z -= 5) { add(M.dark, box(.5, .03, .4), dx, H - .965, z); for (let i = 0; i < 6; i++) add(M.steel, box(.46, .012, .05), dx, H - .985, z - .16 + i * .064, .5); }
  const sx = -W * .66; add(M.silver, cyl(.27, L), sx, H - .68, mid, PI / 2); for (let z = Z1; z > Z0; z -= .42) add(M.silver, ring(.272, .009, 30), sx, H - .68, z);
  add(M.dark, box(.4, .02, L), sx + .62, H - .78, mid); for (const d of [-.2, .2]) add(M.steel, box(.015, .09, L), sx + .62 + d, H - .74, mid); [["rubber", -.12], ["orange", -.06], ["rubber", 0], ["blue", .06], ["rubber", .12]].forEach(([m, d]) => add(M[m], cyl(.022, L, .022, 8), sx + .62 + d, H - .745, mid, PI / 2));
  [["red", 2.95, .085], ["yellow", 2.68, .058], ["blue", 2.38, .11], ["silver", 2.1, .06]].forEach(([m, y, a], i) => { for (const s of [-1, 1]) { const x = s * (W - .42); add(M[m], cyl(a, L), x, y, mid, PI / 2); for (let z = Z1 - 2 - i * .5; z > Z0; z -= 4) flange(M[m], x, y, z, a, "z"); } });
  for (let z = Z1 - 1; z > Z0; z -= 2) for (const s of [-1, 1]) { add(M.dark, box(.05, 1.15, .05), s * (W - .28), 2.52, z); for (const y of [2.84, 2.6, 2.25, 2.02]) add(M.dark, box(.3, .025, .05), s * (W - .4), y, z); }

  /* 기계. base 는 왼쪽 벽 앞 자리에서 통로를 보는 방향(+x)으로 돌리는 행렬이다. 기계는 +z 를 보고 만든다 */
  const fanM = M.silver, screen = keep(paper(512, 288, (g, w, h) => { g.fillStyle = "#071521"; g.fillRect(0, 0, w, h); g.fillStyle = "#123046"; g.fillRect(0, 0, w, 40); g.fillStyle = "#bfe4ff"; g.font = `600 22px ${FONT}`; g.fillText("설비 감시  RUN", 16, 28); g.strokeStyle = "#1c3a50"; for (let i = 0; i < 9; i++) { g.beginPath(); g.moveTo(16, 60 + i * 20); g.lineTo(330, 60 + i * 20); g.stroke(); } for (const [c, a, b] of [["#3fe08a", 120, 26], ["#ffb52e", 165, 14]]) { g.strokeStyle = c; g.lineWidth = 3; g.beginPath(); for (let x = 16; x < 330; x += 4) g.lineTo(x, a + b * Math.sin(x / 21 + a) + b * .4 * Math.sin(x / 7)); g.stroke(); } [["압력", "0.62", "#3fe08a"], ["온도", "48.3", "#ffb52e"], ["회전", "1750", "#6cc4ff"]].forEach(([a, b, c], i) => { g.fillStyle = "#0e2636"; g.fillRect(350, 56 + i * 74, 146, 64); g.fillStyle = "#8fb0c4"; g.font = `16px ${FONT}`; g.fillText(a, 362, 78 + i * 74); g.fillStyle = c; g.font = `700 30px ${FONT}`; g.fillText(b, 362, 110 + i * 74); }); })), screenM = std({map: screen, emissiveMap: screen, emissive: "#fff", emissiveIntensity: .8});
  const kinds = {
    pump(b) {
      add(M.dark, box(2.3, .16, .95), 0, .1, 0, 0, 0, 0, b); add(M.steel, box(2.1, .04, .8), 0, .2, 0, 0, 0, 0, b);
      add(M.blue, cyl(.29, .92), -.52, .62, 0, 0, 0, PI / 2, b); for (let i = 0; i < 17; i++) add(M.blue, cyl(.335, .014), -.9 + i * .048, .62, 0, 0, 0, PI / 2, b); add(M.dark, cyl(.31, .2, .27), -1.07, .62, 0, 0, 0, PI / 2, b); add(M.blue, box(.34, .2, .24, .03), -.52, .98, 0, 0, 0, 0, b); for (const x of [-.85, -.2]) add(M.dark, box(.12, .2, .56), x, .3, 0, 0, 0, 0, b);
      add(M.yellow, box(.34, .34, .36, .06), .1, .6, 0, 0, 0, 0, b); add(M.steel, cyl(.05, .5), .1, .62, 0, 0, 0, PI / 2, b);
      add(M.green, ring(.27, .15, 36), .62, .64, 0, 0, PI / 2, 0, b); add(M.green, cyl(.3, .24), .62, .64, 0, 0, 0, PI / 2, b); add(M.green, cyl(.16, .42), .92, .64, 0, 0, 0, PI / 2, b); flange(M.green, 1.12, .64, 0, .15, "x", b); add(M.green, box(.3, .32, .4), .62, .3, 0, 0, 0, 0, b);
      pipe(M.green, [[.62, .9, .1], [.62, 1.75, .1], [.62, 1.75, -.5], [.62, 3.6, -.5]], .12, b); flange(M.green, .62, 1.22, .1, .12, "y", b); wheel(M.red, .62, 1.5, .36, .15, b); add(M.steel, cyl(.022, .28), .62, 1.5, .22, PI / 2, 0, 0, b);
      pipe(M.green, [[1.14, .64, 0], [1.5, .64, 0], [1.5, .64, -.6]], .12, b); gauge(.62, 1.0, .33, .085, b);
      const f = new T.Group(), o = new T.Group(); for (let i = 0; i < 6; i++) { const q = new T.Mesh(keep(new T.BoxGeometry(.012, .2, .09).translate(0, .13, 0)), fanM), p = new T.Group(); p.rotation.x = i * PI / 3; q.rotation.y = .5; p.add(q); f.add(p); } f.position.set(-1.185, .62, 0); o.applyMatrix4(b); o.add(f); live.add(o); movers.push(t => { f.rotation.x = t * 11; }); add(M.dark, ring(.25, .012), -1.21, .62, 0, 0, PI / 2, 0, b); for (let i = 1; i < 4; i++) add(M.dark, ring(.06 * i, .006), -1.215, .62, 0, 0, PI / 2, 0, b);
    },
    tank(b) {
      const P = []; for (let i = 0; i <= 12; i++) P.push([.62 * Math.sin(i / 12 * PI / 2), .5 - .26 * Math.cos(i / 12 * PI / 2)]); for (let i = 0; i <= 12; i++) P.push([.62 * Math.cos(i / 12 * PI / 2), 2.35 + .26 * Math.sin(i / 12 * PI / 2)]);
      add(M.silver, turn(P), 0, 0, 0, 0, 0, 0, b); for (const y of [.62, 1.42, 2.25]) add(M.galv, ring(.622, .018, 44), 0, y, 0, PI / 2, 0, 0, b); add(M.orange, cyl(.626, .2, .626, 44), 0, 1.72, 0, 0, 0, 0, b);
      for (let i = 0; i < 4; i++) { const a = i * PI / 2 + PI / 4; add(M.dark, box(.1, .62, .1), Math.cos(a) * .5, .31, Math.sin(a) * .5, 0, -a, 0, b); add(M.steel, box(.2, .02, .2), Math.cos(a) * .5, .012, Math.sin(a) * .5, 0, 0, 0, b); }
      add(M.steel, cyl(.24, .16), 0, 1.02, .62, PI / 2, 0, 0, b); flange(M.galv, 0, 1.02, .72, .17, "z", b); add(M.steel, cyl(.018, .16), .3, 1.4, .6, PI / 2, 0, 0, b); gauge(.3, 1.4, .68, .1, b); pipe(M.silver, [[0, 2.55, 0], [0, 3.3, 0], [0, 3.3, -.55]], .075, b); flange(M.silver, 0, 2.8, 0, .075, "y", b); wheel(M.red, .22, 3.02, 0, .1, b); pipe(M.blue, [[-.3, .55, .45], [-.3, .22, .45], [-.95, .22, .45], [-.95, .22, -.4], [-.95, 2.38, -.4]], .05, b, .1);
      add(M.steel, cyl(.014, 1.3), -.36, 1.4, .56, 0, 0, 0, b); add(M.glass, cyl(.022, 1.1), -.3, 1.4, .6, 0, 0, 0, b);
    },
    panel(b) {
      for (let i = 0; i < 3; i++) { const x = (i - 1) * .82; add(M.cream, box(.8, 2.05, .55, .018), x, 1.12, 0, 0, 0, 0, b); add(M.dark, box(.8, .1, .55), x, .05, 0, 0, 0, 0, b); add(M.cream, box(.72, 1.86, .03, .012), x, 1.12, .285, 0, 0, 0, b); add(M.steel, box(.028, .2, .045), x + .3, 1.05, .32, 0, 0, 0, b); for (let k = 0; k < 7; k++) add(M.dark, box(.4, .014, .01), x, .36 + k * .035, .302, 0, 0, 0, b); if (i !== 1) { add(M.dark, box(.42, .2, .012), x - .03, 1.72, .302, 0, 0, 0, b); gauge(x - .13, 1.72, .3, .062, b); gauge(x + .07, 1.72, .3, .062, b); } for (let k = 0; k < 3; k++) { add(M.steel, cyl(.03, .02), x - .16 + k * .13, 1.44, .305, PI / 2, 0, 0, b); const m = new T.Mesh(keep(new T.SphereGeometry(.022, 14, 10)), M.led[k].clone()); keep(m.material); const o = new T.Group(); o.applyMatrix4(b); m.position.set(x - .16 + k * .13, 1.44, .318); o.add(m); live.add(o); const h = i * 1.7 + k * 2.3; if (k) movers.push(t => { m.material.emissiveIntensity = Math.sin(t * (1.6 + k * .7) + h) > .1 ? .9 : .05; }); } }
      const o = new T.Group(); o.applyMatrix4(b); const s = new T.Mesh(keep(new T.PlaneGeometry(.56, .32)), screenM); s.position.set(0, 1.74, .312); o.add(s); live.add(o); add(M.dark, box(.62, .38, .018), 0, 1.74, .3, 0, 0, 0, b); add(M.red, cyl(.045, .05), .18, 1.24, .32, PI / 2, 0, 0, b); add(M.yellow, cyl(.065, .012), .18, 1.24, .304, PI / 2, 0, 0, b);
      for (const x of [-.8, 0, .8]) pipe(M.steel, [[x, 2.12, -.1], [x, 3.7, -.1]], .035, b);
    },
    chiller(b) {
      for (const [y, a, m] of [[.62, .36, M.navy], [1.42, .32, M.green]]) { add(m, cyl(a, 2.1, a, 44), 0, y, 0, 0, 0, PI / 2, b); for (const x of [-1.08, 1.08]) { add(M.dark, cyl(a * 1.16, .07, a * 1.16, 40), x, y, 0, 0, 0, PI / 2, b); for (let i = 0; i < 14; i++) { const t = i * PI / 7; add(M.steel, cyl(.018, .13, .018, 6), x, y + Math.cos(t) * a * 1.07, Math.sin(t) * a * 1.07, 0, 0, PI / 2, b); } add(m, cyl(a * .9, .12, a * .62, 36), x + Math.sign(x) * .09, y, 0, 0, 0, -Math.sign(x) * PI / 2, b); } }
      for (const x of [-.72, .72]) { add(M.dark, box(.14, .34, .74), x, .17, 0, 0, 0, 0, b); add(M.dark, box(.12, .3, .3), x, 1.03, 0, 0, 0, 0, b); }
      add(M.cream, box(.62, .7, .16, .02), .1, 1.32, .42, 0, 0, 0, b); const o = new T.Group(); o.applyMatrix4(b); const s = new T.Mesh(keep(new T.PlaneGeometry(.44, .25)), screenM); s.position.set(.1, 1.48, .503); o.add(s); live.add(o); gauge(-.35, 1.44, .34, .08, b); gauge(-.6, 1.44, .34, .08, b);
      pipe(M.blue, [[-.5, 1.7, 0], [-.5, 2.2, 0], [-.5, 2.2, -.5], [-.5, 3.5, -.5]], .1, b); flange(M.blue, -.5, 1.88, 0, .1, "y", b); pipe(M.red, [[.62, 1.7, 0], [.62, 2.45, 0], [.62, 2.45, -.5], [.62, 3.5, -.5]], .1, b); flange(M.red, .62, 1.92, 0, .1, "y", b); wheel(M.yellow, .62, 2.12, .22, .12, b);
    }};
  const warn = std({map: keep(paper(256, 256, (g, w) => { g.fillStyle = "#ffd22e"; g.fillRect(0, 0, w, w); g.strokeStyle = INK; g.lineWidth = 16; g.strokeRect(8, 8, w - 16, w - 16); g.lineJoin = "round"; g.fillStyle = INK; g.beginPath(); g.moveTo(148, 38); g.lineTo(76, 146); g.lineTo(122, 146); g.lineTo(104, 218); g.lineTo(182, 104); g.lineTo(134, 104); g.closePath(); g.fill(); }))}), label = (t, c, w = 256, h = 96) => std({map: keep(paper(w, h, g => { g.fillStyle = c; g.fillRect(0, 0, w, h); g.strokeStyle = INK; g.lineWidth = 10; g.strokeRect(5, 5, w - 10, h - 10); g.fillStyle = "#fff"; g.font = `900 ${h * .56}px ${FONT}`; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(t, w / 2, h / 2 + 4); }))});
  const fireL = label("소화기", "#e23b2c"), safeL = label("안전 제일", "#1f9d63", 384, 96), oilL = label("윤활유", "#ff8a35"), chemL = label("세척제", "#2f8df0"), hoseL = label("소화전", "#c22f22");
  const caution = draw => std({map: keep(paper(256, 256, g => { g.fillStyle = "#ffd22e"; g.fillRect(0, 0, 256, 256); g.strokeStyle = g.fillStyle = INK; g.lineWidth = 16; g.strokeRect(8, 8, 240, 240); g.lineJoin = g.lineCap = "round"; draw(g); }))});
  const warnHand = caution(g => { g.fillRect(48, 40, 160, 34); g.fillRect(48, 186, 160, 30); g.lineWidth = 20; for (let i = 0; i < 4; i++) { g.beginPath(); g.moveTo(92 + i * 26, 100 + Math.abs(i - 1.5) * 8); g.lineTo(92 + i * 26, 150); g.stroke(); } g.fillRect(82, 136, 98, 40); });
  const warnFire = caution(g => { g.beginPath(); g.moveTo(128, 36); g.bezierCurveTo(140, 92, 204, 112, 192, 168); g.bezierCurveTo(184, 212, 72, 212, 64, 166); g.bezierCurveTo(60, 134, 88, 122, 92, 92); g.bezierCurveTo(112, 108, 128, 80, 128, 36); g.fill(); });
  const warnSkull = caution(g => { g.beginPath(); g.arc(128, 106, 58, 0, 7); g.fill(); g.fillRect(98, 150, 60, 34); g.lineWidth = 14; g.beginPath(); g.moveTo(56, 178); g.lineTo(200, 220); g.moveTo(200, 178); g.lineTo(56, 220); g.stroke(); g.fillStyle = "#ffd22e"; for (const x of [104, 152]) { g.beginPath(); g.arc(x, 106, 15, 0, 7); g.fill(); } });
  const props = {
    drum(m, x, z, b) { add(m, cyl(.31, .92, .31, 32), x, .47, z, 0, 0, 0, b); for (const y of [.03, .33, .63, .92]) add(m, ring(.315, .024, 36), x, y, z, PI / 2, 0, 0, b); add(M.dark, cyl(.05, .03), x + .14, .95, z, 0, 0, 0, b); },
    fire(x, z, b) { add(M.red, box(.42, .1, .36, .03), x, .05, z, 0, 0, 0, b); add(M.red, turn([[0, 0], [.13, 0], [.145, .03], [.145, .4], [.12, .48], [.05, .53], [.05, .56]]), x, .1, z, 0, 0, 0, b); add(M.dark, box(.05, .05, .2, .015), x, .71, z + .03, .25, 0, 0, b); add(M.steel, cyl(.03, .06), x, .67, z, 0, 0, 0, b); pipe(M.rubber, [[x + .03, .68, z], [x + .2, .68, z], [x + .2, .25, z]], .018, b, .07); sticker(fireL, .21, .1, x, .36, z + .15, b); },
    cabinets(b) { for (const [m, x] of [[M.green, -.56], [M.navy, .56]]) { add(m, box(1.06, 1.72, .56, .035), x, .96, 0, 0, 0, 0, b); add(m, box(1.16, .1, .68, .035), x, 1.85, 0, 0, 0, 0, b); add(M.dark, box(1, .12, .5), x, .06, 0, 0, 0, 0, b); for (const e of [-1, 1]) add(m, box(.49, 1.5, .04, .015), x + e * .252, .98, .29, 0, 0, 0, b); add(M.steel, box(.05, .26, .06, .015), x + .06, 1, .33, 0, 0, 0, b); for (let i = 0; i < 4; i++) add(M.dark, box(.3, .028, .02), x - .25, .4 + i * .07, .312, 0, 0, 0, b); sticker(warn, .27, .27, x - .25, 1.42, .315, b); } props.fire(1.42, .12, b); },
    compressor(b) { const P = []; for (let i = 0; i <= 8; i++) P.push([.36 * Math.sin(i / 8 * PI / 2), -.82 - .16 * Math.cos(i / 8 * PI / 2)]); for (let i = 0; i <= 8; i++) P.push([.36 * Math.cos(i / 8 * PI / 2), .82 + .16 * Math.sin(i / 8 * PI / 2)]); add(M.orange, turn(P), 0, .66, 0, 0, 0, -PI / 2, b); for (const x of [-.6, .6]) add(M.cream, cyl(.366, .1, .366, 40), x, .66, 0, 0, 0, PI / 2, b); for (const x of [-.62, .62]) for (const z of [-.32, .32]) { add(M.rubber, cyl(.19, .1), x, .19, z, PI / 2, 0, 0, b); add(M.steel, cyl(.08, .12), x, .19, z, PI / 2, 0, 0, b); }
      add(M.dark, box(1.1, .06, .5), .05, 1.05, 0, 0, 0, 0, b); add(M.blue, cyl(.2, .52), .34, 1.29, 0, 0, 0, PI / 2, b); for (let i = 0; i < 6; i++) add(M.blue, cyl(.235, .025), .16 + i * .07, 1.29, 0, 0, 0, PI / 2, b); add(M.red, box(.32, .34, .34, .04), -.3, 1.25, 0, 0, 0, 0, b); for (let i = 0; i < 4; i++) add(M.dark, box(.36, .025, .38), -.3, 1.18 + i * .07, 0, 0, 0, 0, b); add(M.steel, cyl(.1, .16), -.3, 1.5, 0, 0, 0, 0, b); pipe(M.steel, [[-1, .8, 0], [-1.3, 1.1, 0], [-1.3, 1.1, .3]], .03, b, .08); gauge(.05, .78, .37, .1, b); props.drum(M.blue, 1.5, -.05, b); },
    bench(b) { add(M.dark, box(1.5, .07, .66, .02), 0, .8, 0, 0, 0, 0, b); for (const x of [-.66, .66]) for (const z of [-.26, .26]) add(M.steel, box(.07, .78, .07), x, .39, z, 0, 0, 0, b); add(M.steel, box(1.36, .04, .54), 0, .25, 0, 0, 0, 0, b); add(M.red, box(.78, .46, .4, .03), -.3, 1.07, 0, 0, 0, 0, b); add(M.red, box(.8, .06, .42, .02), -.3, 1.33, 0, 0, 0, 0, b); for (let i = 0; i < 3; i++) { add(M.red, box(.7, .115, .03, .01), -.3, .92 + i * .14, .205, 0, 0, 0, b); add(M.steel, box(.4, .026, .03, .01), -.3, .94 + i * .14, .23, 0, 0, 0, b); } add(M.yellow, box(.3, .36, .3, .04), .4, 1.02, 0, 0, 0, 0, b); add(M.dark, ring(.1, .022), .4, 1.22, 0, 0, 0, 0, b); add(M.orange, box(.5, .3, .4, .02), -.25, .43, 0, 0, 0, 0, b); add(M.cream, box(.42, .26, .38, .02), .35, .41, 0, 0, 0, 0, b); sticker(safeL, .9, .225, 0, 2.02, -.7, b); props.fire(1.15, .1, b); },
    drums(b) { props.drum(M.blue, -.5, -.05, b); props.drum(M.orange, .22, -.15, b); props.drum(M.yellow, -.1, .5, b); sticker(oilL, .34, .128, -.1, .48, .822, b); add(M.cream, box(.6, .5, .5, .02), 1.05, .26, 0, 0, .2, 0, b); add(M.orange, box(.62, .06, .1, .01), 1.05, .3, .22, 0, .2, 0, b); add(M.cream, box(.46, .36, .42, .02), 1.02, .7, 0, 0, -.15, 0, b); }};
  /* 퀴즈 내용에 맞춰 세우는 기계. [너비, 높이, 그리는 법]. 어떤 기계를 세울지는 서버(content.py 의 quiz_machine)가 정한다 */
  const moving = (b, x, y, z, parts, f) => { const o = new T.Group(), p = new T.Group(); o.applyMatrix4(b); p.position.set(x, y, z); for (const [m, g, X = 0, Y = 0, Z = 0, rx = 0, ry = 0, rz = 0] of parts) { const q = new T.Mesh(keep(g), m); q.position.set(X, Y, Z); q.rotation.set(rx, ry, rz); q.castShadow = true; p.add(q); } o.add(p); live.add(o); movers.push(t => f(p, t)); };
  const beacon = (x, y, z, b) => { add(M.dark, cyl(.07, .04), x, y, z, 0, 0, 0, b); const m = keep(M.led[1].clone()); moving(b, x, y + .07, z, [[m, new T.CylinderGeometry(.045, .055, .1, 16)]], (p, t) => { m.emissiveIntensity = Math.sin(t * 5) > 0 ? 1 : .15; }); };
  const tyre = (x, z, a, b, w = .16) => { add(M.rubber, cyl(a, w), x, a, z, 0, 0, PI / 2, b); add(M.steel, cyl(a * .5, w + .03), x, a, z, 0, 0, PI / 2, b); };
  const crate = (x, y, z, w, h, d, b) => { add(M.cream, box(w, h, d, .02), x, y + h / 2, z, 0, 0, 0, b); add(M.orange, box(w * .16, h + .012, d + .012, .004), x, y + h / 2, z, 0, 0, 0, b); };
  const pallet = (x, y, z, w, d, b) => { for (const e of [-1, 0, 1]) add(M.orange, box(.09, .1, d), x + e * (w / 2 - .05), y + .05, z, 0, 0, 0, b); add(M.orange, box(w, .035, d), x, y + .115, z, 0, 0, 0, b); };
  const topics = {
    electric: [1.9, 1.95, b => {
      add(M.dark, box(1.72, .1, .56), 0, .05, 0, 0, 0, 0, b); for (const x of [-.43, .43]) { add(M.cream, box(.85, 1.8, .56, .025), x, 1, 0, 0, 0, 0, b); for (let k = 0; k < 6; k++) add(M.dark, box(.42, .016, .012), x, .26 + k * .045, .285, 0, 0, 0, b); }
      add(M.cream, box(.77, 1.66, .035, .012), -.43, 1.02, .295, 0, 0, 0, b); add(M.steel, box(.035, .24, .05), -.13, 1, .33, 0, 0, 0, b); sticker(warn, .36, .36, -.45, 1.1, .32, b); gauge(-.6, 1.56, .3, .095, b); gauge(-.32, 1.56, .3, .095, b);
      add(M.dark, box(.7, 1.16, .02), .43, 1.2, .285, 0, 0, 0, b); for (let r = 0; r < 3; r++) for (let k = 0; k < 4; k++) { add(M.steel, box(.13, .24, .06, .012), .19 + k * .16, 1.58 - r * .36, .31, 0, 0, 0, b); add(r + k === 3 ? M.red : M.rubber, box(.055, .1, .06, .01), .19 + k * .16, 1.58 - r * .36 + (r + k === 3 ? -.05 : .05), .35, 0, 0, 0, b); }
      add(M.cream, box(.04, 1.66, .78, .012), .89, 1.02, .64, 0, .32, 0, b); }],
    truck: [2.1, 1.95, b => {
      for (const x of [-.78, .78]) { tyre(x, -.1, .27, b, .24); add(M.dark, box(.3, .26, .02), x, .4, .3, 0, 0, 0, b); } add(M.dark, box(1.9, .12, 1), 0, .5, 0, 0, 0, 0, b);
      add(M.steel, box(1.8, .06, 1.1), 0, .6, 0, 0, 0, 0, b); add(M.blue, box(1.84, 1.3, .06), 0, 1.24, -.5, 0, 0, 0, b); for (const x of [-.9, .9]) add(M.blue, box(.07, 1.3, 1.06), x, 1.24, 0, 0, 0, 0, b); add(M.blue, box(1.87, .07, 1.08), 0, 1.89, 0, 0, 0, 0, b);
      for (const e of [-1, 1]) { add(M.silver, box(.05, 1.22, .72), e * 1, 1.24, .78, 0, e * .42, 0, b); add(M.led[2], box(.16, .08, .03), e * .76, .5, .52, 0, 0, 0, b); add(M.yellow, box(.1, .08, .03), e * .6, .5, .52, 0, 0, 0, b); } add(M.yellow, box(1.8, .1, .05), 0, .34, .5, 0, 0, 0, b);
      crate(-.5, .63, -.05, .62, .5, .6, b); crate(.18, .63, -.1, .56, .42, .56, b); crate(-.42, 1.13, -.1, .5, .38, .5, b); crate(.6, .63, .05, .3, .3, .4, b); }],
    forklift: [1.75, 2, b => {
      const q = b.clone().multiply(new T.Matrix4().makeRotationY(-.55)); for (const x of [-.36, .36]) { tyre(x, .25, .24, q); tyre(x, -.5, .19, q); }
      add(M.yellow, box(.78, .42, 1.05, .08), 0, .47, -.16, 0, 0, 0, q); add(M.dark, box(.8, .5, .28, .08), 0, .55, -.68, 0, 0, 0, q); add(M.rubber, box(.44, .12, .4, .04), 0, .74, -.24, 0, 0, 0, q); add(M.rubber, box(.44, .42, .1, .04), 0, .96, -.45, -.12, 0, 0, q); add(M.dark, ring(.13, .02), 0, .94, .16, -.9, 0, 0, q);
      for (const x of [-.36, .36]) { add(M.dark, box(.05, 1.2, .05), x, 1.24, .28, 0, 0, 0, q); add(M.dark, box(.05, 1.15, .05), x, 1.26, -.58, 0, 0, 0, q); add(M.steel, box(.08, 1.85, .1), x * .72, .98, .5, 0, 0, 0, q); } add(M.dark, box(.82, .05, .96), 0, 1.84, -.15, 0, 0, 0, q); for (const y of [.35, 1.1, 1.86]) add(M.steel, box(.6, .07, .08), 0, y, .5, 0, 0, 0, q); beacon(.2, 1.87, -.4, q);
      for (const x of [-.2, .2]) add(M.dark, box(.1, .04, .78), x, .24, .95, 0, 0, 0, q); add(M.dark, box(.66, .3, .05), 0, .4, .58, 0, 0, 0, q); pallet(0, .27, 1, .82, .66, q); crate(-.02, .405, 1, .68, .4, .56, q); }],
    press: [1.75, 2, b => {
      add(M.dark, box(1.6, .14, .9), 0, .07, 0, 0, 0, 0, b); add(M.green, box(1.5, .56, .8, .04), 0, .42, 0, 0, 0, 0, b); for (const x of [-.6, .6]) add(M.green, box(.3, .95, .74, .03), x, 1.14, 0, 0, 0, 0, b); add(M.green, box(1.5, .46, .84, .05), 0, 1.76, 0, 0, 0, 0, b); add(M.dark, box(.9, .9, .05), 0, 1.14, -.3, 0, 0, 0, b);
      add(M.steel, box(.86, .1, .66), 0, .75, .02, 0, 0, 0, b); add(M.silver, box(.4, .09, .34), 0, .84, .08, 0, 0, 0, b); moving(b, 0, 1.34, .06, [[M.steel, box(.72, .2, .52)], [M.red, box(.42, .13, .34), 0, -.16, 0], [M.silver, cyl(.07, .4), -.22, .24, 0], [M.silver, cyl(.07, .4), .22, .24, 0]], (p, t) => { p.position.y = 1.34 - .2 * Math.max(0, Math.sin(t * 1.6)) ** 6; });
      const w = std({map: spread(hazard, 2, 1)}); sticker(w, 1.46, .15, 0, 1.6, .425, b); sticker(warnHand, .3, .3, -.5, .43, .405, b); for (const x of [.12, .5]) { add(M.dark, box(.2, .16, .1, .02), x, .5, .42, 0, 0, 0, b); add(M.led[x > .3 ? 0 : 2], cyl(.055, .06), x, .5, .49, PI / 2, 0, 0, b); } gauge(.5, 1.82, .42, .09, b); }],
    conveyor: [2.3, 1.5, b => {
      for (const x of [-1, 0, 1]) for (const z of [-.3, .3]) add(M.steel, box(.08, .66, .08), x, .33, z, 0, 0, 0, b); for (const z of [-.36, .36]) add(M.blue, box(2.3, .2, .06), 0, .72, z, 0, 0, 0, b); add(M.rubber, box(2.2, .1, .64), 0, .76, 0, 0, 0, 0, b); for (const x of [-1.1, 1.1]) add(M.steel, cyl(.09, .66), x, .74, 0, PI / 2, 0, 0, b); for (let i = 0; i < 8; i++) add(M.steel, cyl(.03, .06), -.98 + i * .28, .72, .4, PI / 2, 0, 0, b);
      for (const z of [-.42, .42]) for (const x of [-.32, .32]) add(M.yellow, box(.07, .8, .07), x, 1.1, z, 0, 0, 0, b); add(M.yellow, box(.76, .16, .96, .03), 0, 1.5, 0, 0, 0, 0, b); beacon(0, 1.58, .2, b); add(M.red, cyl(.075, .08), .85, .5, .4, PI / 2, 0, 0, b); add(M.yellow, box(.24, .24, .08), .85, .5, .34, 0, 0, 0, b); add(M.dark, box(.5, .34, .3), -.6, .36, .1, 0, 0, 0, b);
      for (let i = 0; i < 3; i++) moving(b, 0, .81, 0, [[M.cream, box(.36, .3, .4, .02), 0, .15, 0], [M.orange, box(.07, .31, .41, .004), 0, .15, 0]], (p, t) => { const k = ((t * .16 + i / 3) % 1 + 1) % 1; p.position.x = -.9 + 1.8 * k; p.scale.setScalar(Math.min(1, k * 12, (1 - k) * 12) + .001); }); }],
    crane: [2.1, 2.1, b => {
      for (const x of [-.95, .95]) { add(M.yellow, box(.14, 2, .14), x, 1, 0, 0, 0, 0, b); add(M.dark, box(.2, .08, .9), x, .1, 0, 0, 0, 0, b); for (const z of [-.36, .36]) add(M.rubber, cyl(.08, .1), x, .08, z, 0, 0, PI / 2, b); } add(M.yellow, box(2.1, .2, .16), 0, 2, 0, 0, 0, 0, b); add(M.dark, box(2.1, .03, .26), 0, 1.9, 0, 0, 0, 0, b);
      add(M.red, box(.4, .26, .34, .04), 0, 1.72, 0, 0, 0, 0, b); add(M.steel, cyl(.11, .5), 0, 1.72, 0, 0, 0, PI / 2, b); pallet(0, 0, 0, .9, .7, b); pipe(M.rubber, [[.2, 1.6, .1], [.42, 1.5, .1], [.42, .95, .1]], .014, b, .08); add(M.orange, box(.09, .22, .07, .02), .42, .86, .1, 0, 0, 0, b);
      moving(b, 0, 1.6, 0, [[M.dark, cyl(.014, .5), -.05, -.25, 0], [M.dark, cyl(.014, .5), .05, -.25, 0], [M.red, box(.16, .14, .1, .03), 0, -.52, 0], [M.steel, new T.TorusGeometry(.07, .022, 10, 24, 4.6), 0, -.66, 0, 0, 0, -2.4], [M.dark, cyl(.012, .4), -.14, -.84, 0, 0, 0, -.75], [M.dark, cyl(.012, .4), .14, -.84, 0, 0, 0, .75], [M.navy, box(.66, .3, .44, .03), 0, -1.12, 0], [M.steel, box(.68, .05, .46, .01), 0, -1.12, 0]], (p, t) => { p.rotation.z = .035 * Math.sin(t * 1.3); }); }],
    gas: [1.8, 1.85, b => {
      add(M.dark, box(1.75, .1, .7, .02), 0, .05, 0, 0, 0, 0, b); [["green", -.6], ["yellow", -.2], ["orange", .2], ["blue", .6]].forEach(([m, x], i) => { add(M[m], turn([[0, 0], [.165, 0], [.175, .03], [.175, 1.05], [.15, 1.17], [.07, 1.26], [.06, 1.32]]), x, .1, 0, 0, 0, 0, b); add(M.steel, cyl(.045, .12), x, 1.46, 0, 0, 0, 0, b); wheel(M.red, x, 1.55, 0, .075, b, PI / 2); add(M.cream, cyl(.179, .16), x, .75, 0, 0, 0, 0, b); if (i % 2) gauge(x, 1.44, .06, .075, b); });
      for (const y of [.55, 1.02]) add(M.steel, box(1.7, .05, .03), 0, y, .2, 0, 0, 0, b); for (const x of [-.84, .84]) add(M.dark, box(.07, 1.7, .07), x, .9, -.22, 0, 0, 0, b); pipe(M.silver, [[-.84, 1.78, -.22], [.84, 1.78, -.22]], .035, b); sticker(warnFire, .3, .3, 0, .31, .215, b); }],
    chemical: [1.9, 1.8, b => {
      add(M.yellow, box(1.85, .2, 1, .03), 0, .1, 0, 0, 0, 0, b); add(M.dark, box(1.7, .02, .86), 0, .205, 0, 0, 0, 0, b); const w = new T.Matrix4().makeTranslation(0, .2, 0).premultiply(b); props.drum(M.blue, -.48, -.1, w); props.drum(M.green, .22, -.14, w); add(M.silver, box(.42, .6, .4, .06), .66, .52, .16, 0, 0, 0, b); add(M.red, cyl(.06, .05), .6, .85, .16, 0, 0, 0, b); sticker(warnSkull, .32, .32, -.48, .7, .222, b); sticker(chemL, .36, .135, .22, .68, .182, b);
      add(M.steel, cyl(.025, .7), -.48, 1.45, -.1, 0, 0, 0, b); add(M.red, box(.14, .2, .14, .03), -.48, 1.68, -.1, 0, 0, 0, b); pipe(M.rubber, [[-.42, 1.7, -.1], [-.12, 1.7, -.1], [-.12, .9, .3], [-.12, .3, .3]], .025, b, .1); }],
    pump: [2.3, 1.5, b => {
      add(M.dark, box(2.2, .14, .86), 0, .07, 0, 0, 0, 0, b); add(M.blue, cyl(.29, .92), -.52, .6, 0, 0, 0, PI / 2, b); for (let i = 0; i < 15; i++) add(M.blue, cyl(.33, .016), -.88 + i * .052, .6, 0, 0, 0, PI / 2, b); add(M.dark, cyl(.31, .16, .27), -1.03, .6, 0, 0, 0, PI / 2, b); add(M.blue, box(.34, .18, .24, .03), -.52, .96, 0, 0, 0, 0, b); for (const x of [-.85, -.2]) add(M.dark, box(.12, .2, .56), x, .24, 0, 0, 0, 0, b);
      add(M.yellow, box(.3, .34, .36, .06), .1, .58, 0, 0, 0, 0, b); add(M.green, ring(.27, .15, 36), .62, .62, 0, 0, PI / 2, 0, b); add(M.green, cyl(.3, .24), .62, .62, 0, 0, 0, PI / 2, b); add(M.green, box(.3, .32, .4), .62, .28, 0, 0, 0, 0, b); add(M.green, cyl(.13, .5), .98, .62, 0, 0, 0, PI / 2, b); flange(M.green, 1.12, .62, 0, .13, "x", b);
      add(M.green, cyl(.12, .5), .62, 1.15, .05, 0, 0, 0, b); flange(M.green, .62, 1.36, .05, .12, "y", b); wheel(M.red, .62, 1.16, .32, .16, b); add(M.steel, cyl(.022, .26), .62, 1.16, .2, PI / 2, 0, 0, b); gauge(.2, 1, .2, .14, b); add(M.steel, cyl(.02, .3), .2, .86, .14, 0, 0, 0, b); }],
    robot: [1.8, 1.95, b => {
      add(M.dark, box(1.1, .12, .9), 0, .06, 0, 0, 0, 0, b); add(M.orange, cyl(.34, .3, .28), 0, .27, 0, 0, 0, 0, b); add(M.cream, box(.34, .6, .4, .03), .72, .3, 0, 0, 0, 0, b); add(M.led[0], cyl(.04, .03), .66, .48, .21, PI / 2, 0, 0, b); add(M.red, cyl(.05, .05), .78, .48, .21, PI / 2, 0, 0, b);
      moving(b, 0, .42, 0, [[M.orange, box(.42, .3, .4, .06), 0, .12, 0], [M.dark, cyl(.17, .46), 0, .26, 0, PI / 2], [M.orange, box(.24, .86, .24, .08), -.16, .66, 0, 0, 0, .36], [M.dark, cyl(.14, .4), -.32, 1.06, 0, PI / 2], [M.orange, box(.8, .2, .2, .07), .04, 1.2, 0, 0, 0, .28], [M.steel, cyl(.07, .2), .46, 1.24, 0], [M.dark, box(.24, .07, .14, .02), .46, 1.12, 0], [M.steel, box(.04, .18, .1, .01), .37, 1.01, 0], [M.steel, box(.04, .18, .1, .01), .55, 1.01, 0]], (p, t) => { p.rotation.y = -.25 + .45 * Math.sin(t * .8); }); }],
    weld: [1.8, 1.6, b => {
      add(M.dark, box(1.05, .07, .7), .32, .82, 0, 0, 0, 0, b); for (const x of [-.14, .78]) for (const z of [-.28, .28]) add(M.steel, box(.07, .8, .07), x, .4, z, 0, 0, 0, b); add(M.steel, box(.6, .06, .3), .3, .89, .05, 0, 0, 0, b); add(M.steel, box(.05, .34, .3), .3, 1.08, .05, 0, 0, 0, b); add(M.red, box(1.2, 1.5, .04), .3, .82, -.42, 0, 0, 0, b); for (const x of [-.32, .92]) add(M.dark, box(.05, 1.6, .05), x, .8, -.42, 0, 0, 0, b);
      add(M.blue, box(.46, .6, .6, .04), -.62, .42, .05, 0, 0, 0, b); gauge(-.62, .58, .37, .1, b); add(M.red, cyl(.04, .05), -.74, .3, .36, PI / 2, 0, 0, b); add(M.yellow, cyl(.04, .05), -.5, .3, .36, PI / 2, 0, 0, b); pipe(M.rubber, [[-.5, .3, .4], [-.5, .15, .55], [.05, .15, .55], [.05, 1.02, .4], [.2, 1.02, .2]], .022, b, .09); add(M.dark, cyl(.03, .24), .16, 1, .18, 0, 0, .9, b);
      const m = keep(M.led[1].clone()); moving(b, .28, .95, .16, [[m, new T.IcosahedronGeometry(.07, 0)]], (p, t) => { p.scale.setScalar(.5 + .7 * Math.abs(Math.sin(t * 17) * Math.sin(t * 5.3))); p.rotation.z = t * 9; }); }],
    fire: [1.7, 1.75, b => {
      add(M.red, box(1.05, 1.65, .4, .03), -.28, .85, 0, 0, 0, 0, b); add(M.cream, box(.9, .72, .03), -.28, 1.2, .2, 0, 0, 0, b); sticker(hoseL, .72, .27, -.28, .58, .215, b); add(M.dark, ring(.25, .05), -.28, 1.2, .23, 0, 0, 0, b); add(M.orange, ring(.16, .045), -.28, 1.2, .23, 0, 0, 0, b); add(M.steel, cyl(.06, .08), -.28, 1.2, .24, PI / 2, 0, 0, b); add(M.led[2], cyl(.07, .06), -.62, .3, .21, PI / 2, 0, 0, b); add(M.steel, box(.04, .2, .05), .12, .3, .22, 0, 0, 0, b);
      const w = new T.Matrix4().makeScale(1.5, 1.5, 1.5).premultiply(b); props.fire(.38, .06, w); }],
    ladder: [1.8, 2.05, b => {
      for (const z of [-.4, .4]) for (const x of [-.8, .8]) { add(M.yellow, cyl(.035, 2), x, 1.03, z, 0, 0, 0, b); add(M.rubber, cyl(.08, .1), x, .06, z, PI / 2, 0, 0, b); } for (const y of [1.6, 1.98]) for (const z of [-.4, .4]) add(M.yellow, cyl(.028, 1.6), 0, y, z, 0, 0, PI / 2, b); for (const x of [-.8, .8]) for (const y of [.4, .8, 1.6, 1.98]) add(M.yellow, cyl(.026, .8), x, y, 0, PI / 2, 0, 0, b);
      add(M.orange, box(1.62, .07, .82), 0, 1.2, 0, 0, 0, 0, b); add(M.steel, cyl(.022, 1.9), 0, .66, -.4, 0, 0, 1.0, b); for (const x of [-.2, .2]) add(M.silver, box(.05, 1.3, .06), x - .3, .64, .56, -.2, 0, 0, b); for (let i = 0; i < 5; i++) add(M.silver, cyl(.02, .4), -.3, .18 + i * .23, .65 - i * .046, 0, 0, PI / 2, b); crate(.4, 1.24, 0, .36, .24, .34, b); }],
    gear: [1.8, 1.7, b => {
      for (const [m, x] of [["navy", -.45], ["green", .45]]) { add(M[m], box(.88, 1, .5, .03), x, .55, 0, 0, 0, 0, b); for (const e of [-1, 1]) { add(M[m], box(.4, .86, .03, .012), x + e * .21, .56, .26, 0, 0, 0, b); add(M.steel, box(.03, .13, .04), x + e * .05, .58, .29, 0, 0, 0, b); } } add(M.dark, box(1.8, .06, .56), 0, 1.08, 0, 0, 0, 0, b); sticker(safeL, .7, .175, -.45, .82, .285, b);
      for (const [m, x] of [["yellow", -.56], ["cream", 0]]) { add(M[m], turn([[.23, 0], [.225, .08], [.19, .18], [.11, .25], [0, .27]]), x, 1.13, 0, 0, 0, 0, b); add(M[m], cyl(.27, .025), x, 1.13, .03, 0, 0, 0, b); add(M[m], new T.TorusGeometry(.215, .028, 8, 24, PI), x, 1.17, 0, 0, PI / 2, 0, b); add(M[m], box(.3, .03, .16, .014), x, 1.13, .24, .18, 0, 0, b); } for (const e of [-1, 1]) { add(M.orange, box(.13, .24, .16, .04), .55 + e * .1, 1.24, -.02, 0, 0, 0, b); add(M.orange, box(.13, .1, .3, .04), .55 + e * .1, 1.16, .06, 0, 0, 0, b); add(M.rubber, box(.14, .035, .32, .01), .55 + e * .1, 1.12, .06, 0, 0, 0, b); } }]};
  const real = [props.cabinets, props.compressor, props.bench, props.drums], names = Object.keys(kinds); let n = 0;
  for (let z = Z1 - 5.2; z > Z0 + 1.6; z -= 3.6, n++) for (const s of [-1, 1]) {
    const q = n * 2 + (s > 0 ? 1 : 0), x = s * (W - .82), zz = z + (s > 0 ? -.9 : 0); if (zz < Z0 + 1.5) continue;
    (q % 3 === 2 ? real[(q / 3 | 0) % 4] : kinds[names[(q + (n >> 1)) % 4]])(new T.Matrix4().compose(V(x, 0, zz), new T.Quaternion().setFromAxisAngle(V(0, 1, 0), -s * PI / 2), V(1, 1, 1)));
  }
  /* 배관에서 피어오르는 김 */
  const puffG = keep(new T.IcosahedronGeometry(.17, 3)), puffM = std({color: "#fff", emissive: "#cfe6ee", emissiveIntensity: .35});
  for (let z = Z1 - 8; z > Z0 + 2; z -= 7) for (const s of [-1, 1]) for (let i = 0; i < 4; i++) { const o = new T.Mesh(puffG, puffM), x = s * (W - .5), z1 = z - (s > 0 ? 3 : 0), h = i / 4 + z * .13; live.add(o); movers.push(t => { const k = ((t * .28 + h) % 1 + 1) % 1; o.position.set(x - s * k * .35 + .07 * Math.sin(k * 9 + i), 3.1 + k * .95, z1 + .1 * Math.cos(k * 7 + i)); o.scale.setScalar(Math.sin(k * PI) * (.6 + k * .7) + .001); }); }

  /* 통로 끝: 철문과 간판 */
  { const w = 2.3, z = Z0 + .02; slab(std({map: spread(wallT, W * 2 / 3.2, H / 3.2)}), W * 2, H, 0, H / 2, Z0, 0, 0); slab(std({map: spread(dadoT, W * 2 / 3.2, .42)}), W * 2, 1.35, 0, .675, Z0 + .01, 0, 0);
    for (const s of [-1, 1]) { add(M.navy, box(w / 2 - .02, 2.5, .08), s * w / 4, 1.26, z + .06); add(M.glass, box(.42, .6, .02), s * w / 4, 1.85, z + .105); add(M.steel, box(.5, .68, .012), s * w / 4, 1.85, z + .1); add(M.steel, cyl(.018, .5), s * .12, 1.1, z + .16); add(M.steel, box(w / 2 - .12, .3, .01), s * w / 4, .22, z + .105); add(M.yellow, box(.12, 2.72, .16), s * (w / 2 + .07), 1.36, z + .07); } add(M.yellow, box(w + .26, .12, .16), 0, 2.62, z + .07);
    const plate = (tx, w, h, x, y, k) => { const m = keep(new T.MeshBasicMaterial({map: keep(tx)})), o = new T.Mesh(keep(box(w, h, .06)), M.dark); o.position.set(x, y, z + .04); scene.add(o); const p = new T.Mesh(keep(new T.PlaneGeometry(w - .06, h - .06)), m); p.position.set(x, y, z + .08); scene.add(p); };
    plate(paper(512, 160, (g, w, h) => { g.fillStyle = "#0e3f7d"; g.fillRect(0, 0, w, h); g.fillStyle = "#fff"; let px = 104; do g.font = `800 ${px}px ${FONT}`; while (g.measureText(door).width > w - 50 && (px -= 6) > 40); g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(door, w / 2, h / 2 + 6); }), 1.7, .55, 0, 3.12, .9);
    plate(paper(256, 110, (g, w, h) => { g.fillStyle = "#0a9b4c"; g.fillRect(0, 0, w, h); g.fillStyle = "#fff"; g.font = `800 58px ${FONT}`; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText("비상구", w / 2, h / 2 + 4); }), .66, .3, Math.min(2.1, W - .8), 2.5, 2); }

  /* 표지판 */
  const boards = stops.map((s, i) => {
    if (s.machine) {
      /* 퀴즈와 현장: 내용에 맞는 기계를 받침 위에 세우고 그 위에 이름판을 단다. 갈 수 있는 현장은 파랑, 지금 갈 차례는 주황, 잠긴 곳은 회색이고 앞을 막아 둔다 */
      const d = i % 2 ? 1 : -1, [mw, mh, make] = topics[s.machine] || topics.gear, k = Math.min((bw + .12) / mw, 1.62 / mh), [tall, tx] = plate2(s, 900, size.small ? 1.32 : 1 + .5 * (1 - wideT)), ph = bw * tall, top = .1 + mh * k, py = Math.max(top + .1, 1.35) + ph / 2, glow = std({color: "#111", emissive: tone(s), emissiveIntensity: 1}); keep(tx);
      const g = new T.Group(); g.position.set(d * sideX, 0, -rows[i] * S); g.rotation.y = -d * (.16 + .24 * wideT); g.updateMatrixWorld(true); const b = g.matrixWorld.clone(), put = (o, x, y, z) => { o.position.set(x, y, z); g.add(o); };
      add(M.dark, box(bw + .16, .08, 1.16, .02), 0, .04, 0, 0, 0, 0, b); add(M.steel, box(bw + .06, .03, 1.06, .01), 0, .09, 0, 0, 0, 0, b); make(b.clone().multiply(new T.Matrix4().compose(V(0, .1, 0), new T.Quaternion(), V(k, k, k))));
      for (const e of [-1, 1]) add(M.dark, box(.05, py, .05), e * bw * .4, py / 2, -.5, 0, 0, 0, b); add(M.dark, box(bw + .1, ph + .1, .07, .02), 0, py, -.44, 0, 0, 0, b);
      put(new T.Mesh(keep(new T.PlaneGeometry(bw, ph)), keep(new T.MeshBasicMaterial({map: tx}))), 0, py, -.398); for (const [w, h, x, y, z] of [[bw + .1, .035, 0, py + ph / 2 + .03, -.4], [bw + .1, .035, 0, py - ph / 2 - .03, -.4], [bw + .1, .04, 0, .045, .575]]) put(new T.Mesh(keep(new T.BoxGeometry(w, h, .03)), glow), x, y, z);
      if (!s.act && !s.here) { const w = std({map: spread(hazard, 5, 1)}); for (const e of [-1, 1]) { add(M.dark, box(.05, .72, .05), e * bw * .44, .44, .62, 0, 0, 0, b); add(M.dark, box(.1, .03, .34), e * bw * .44, .1, .62, 0, 0, 0, b); } add(M.dark, box(bw * .98, .2, .04, .008), 0, .66, .62, 0, 0, 0, b); sticker(w, bw * .96, .17, 0, .66, .645, b); }
      scene.add(g); return {glow, at: [-1, 1].flatMap(a => [[0, .58], [py + ph / 2 + .05, -.4]].map(([y, z]) => V(a * (bw / 2 + .06), y, z).applyMatrix4(b))), base: s.goal && !s.here ? 1.5 : s.act ? .8 : .3};
    }
    const d = i % 2 ? 1 : -1, g = new T.Group(), px = 900, tx = keep(sign(s, imgs[i], px, Math.round(px * bh / bw), size.small ? 1.32 : 1 + .62 * (1 - wideT))), glow = std({color: "#111", emissive: s.goal && !s.here ? "#ff8a00" : s.act ? "#1677ff" : "#5f6a73", emissiveIntensity: 1});
    const face = new T.Mesh(keep(new T.PlaneGeometry(bw, bh)), keep(new T.MeshBasicMaterial({map: tx}))), frame = new T.Mesh(keep(box(bw + .12, bh + .12, .09, .03)), M.dark); face.position.z = .052; const cy = .82 + bh / 2; frame.position.y = face.position.y = cy;
    for (const [w, h, x, y] of [[bw + .09, .045, 0, bh / 2 + .02], [bw + .09, .045, 0, -bh / 2 - .02], [.045, bh + .09, bw / 2 + .02, 0], [.045, bh + .09, -bw / 2 - .02, 0]]) { const o = new T.Mesh(keep(new T.BoxGeometry(w, h, .02)), glow); o.position.set(x, cy + y, .045); g.add(o); }
    for (const e of [-1, 1]) { const p = new T.Mesh(keep(cyl(.035, .84)), M.steel), f = new T.Mesh(keep(box(.12, .025, .5)), M.dark); p.position.set(e * bw * .34, .42, 0); f.position.set(e * bw * .34, .013, 0); p.castShadow = f.castShadow = true; g.add(p, f); }
    frame.castShadow = frame.receiveShadow = true; g.add(face, frame); g.position.set(d * sideX, 0, -rows[i] * S); g.rotation.y = -d * (.16 + .24 * wideT); scene.add(g); g.updateMatrixWorld(true);
    const at = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => V(a * (bw / 2 + .06), cy + b * (bh / 2 + .06), .05).applyMatrix4(g.matrixWorld)); return {glow, at, base: s.goal && !s.here ? 1.5 : s.act ? .8 : .3};
  });

  for (const [m, g] of heap) { const q = keep(mergeGeometries(g)); g.forEach(x => x.dispose()); const o = new T.Mesh(q, m); o.castShadow = ![M.lamp, M.shell, M.wire].includes(m); o.receiveShadow = true; scene.add(o); } heap.clear();

  /* 빛: 그림자는 내 캐릭터 둘레를 따라다니는 빛 하나가 맡는다 */
  scene.add(new T.HemisphereLight("#ffffff", "#a8c4d6", 1.6));
  const sun = new T.DirectionalLight("#fff3dc", 2.3); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); Object.assign(sun.shadow.camera, {left: -9, right: 9, top: 12, bottom: -8, near: .5, far: 24}); sun.shadow.bias = -.0004; sun.shadow.normalBias = .03; sun.shadow.radius = 1; scene.add(sun, sun.target);
  const foot = veil(keep(new T.CircleGeometry(1, 40)), soft({color: "#1c2a42", opacity: .38, polygonOffset: true, polygonOffsetFactor: -6, polygonOffsetUnits: -6}), 0, .012, 0, -PI / 2); foot.scale.set(.62 + .3 * wideT, .34, 1);      // 카트 그림은 화면 위에 얹고, 방에는 그림자만 둔다

  /* 먹선: 거리와 면 방향을 따로 그려 두고, 갑자기 달라지는 자리에 선을 긋는다. 가까울수록 굵다 */
  const inkM = keep(new T.MeshNormalMaterial()), shot = keep(new T.WebGLRenderTarget(4, 4, {samples: 4, type: T.HalfFloatType})), edge = keep(new T.WebGLRenderTarget(4, 4, {minFilter: T.NearestFilter, magFilter: T.NearestFilter})); edge.depthTexture = keep(new T.DepthTexture(4, 4));
  const ink = keep(new T.ShaderMaterial({depthTest: false, depthWrite: false, uniforms: {tC: {value: shot.texture}, tN: {value: edge.texture}, tD: {value: edge.depthTexture}, px: {value: new T.Vector2()}, wide: {value: 1}, near: {value: cam.near}, far: {value: cam.far}, ink: {value: new T.Color(INK)}},
    vertexShader: "varying vec2 u; void main(){ u = uv; gl_Position = vec4(position.xy, 0., 1.); }",
    fragmentShader: `varying vec2 u; uniform sampler2D tC, tN, tD; uniform vec2 px; uniform float wide, near, far; uniform vec3 ink;
      float dist(vec2 p){ float z = texture2D(tD, p).x * 2. - 1.; return 2. * near * far / (far + near - z * (far - near)); }
      vec3 face(vec2 p){ return texture2D(tN, p).xyz * 2. - 1.; }
      float at(vec2 p, float w){ vec2 a = vec2(px.x, 0.) * w, b = vec2(0., px.y) * w; float d = dist(p), l = dist(p - a), r = dist(p + a), t = dist(p + b), o = dist(p - b);
        float gap = max(abs(l + r - 2. * d), abs(t + o - 2. * d)) / min(d, min(min(l, r), min(t, o)));
        vec3 n = face(p); float turn = 1. - min(min(dot(n, face(p - a)), dot(n, face(p + a))), min(dot(n, face(p - b)), dot(n, face(p + b))));
        return max(smoothstep(.022, .05, gap), smoothstep(.42, .75, turn) * (1. - smoothstep(12., 30., d) * .7)); }
      void main(){ float d = dist(u), w = mix(1.45, .7, smoothstep(4., 15., d)) * wide; vec2 h = px * .5;
        float e = (at(u, w) * 2. + at(u + h, w) + at(u - h, w) + at(u + vec2(h.x, -h.y), w) + at(u + vec2(-h.x, h.y), w)) / 6.;
        vec3 c = texture2D(tC, u).rgb; gl_FragColor = vec4(mix(c, ink, e * (1. - smoothstep(18., 55., d) * .75)), 1.);
        #include <colorspace_fragment>
      }`})), page = new T.Scene(), flatCam = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1); { const q = new T.Mesh(keep(new T.PlaneGeometry(2, 2)), ink); q.frustumCulled = false; page.add(q); }
  const render = () => {
    r.shadowMap.autoUpdate = false; scene.overrideMaterial = inkM; cam.layers.set(0); r.setRenderTarget(edge); r.render(scene, cam);
    r.shadowMap.autoUpdate = true; scene.overrideMaterial = null; cam.layers.enable(1); r.setRenderTarget(shot); r.render(scene, cam); r.setRenderTarget(null); r.render(page, flatCam);
  };

  const c = r.domElement; c.className = "wk-gl"; c.setAttribute("aria-hidden", "true"); view.prepend(c);
  let vw = 0, vh = 0; const p = V(), fit = () => { vw = view.clientWidth; vh = view.clientHeight; if (!vw || !vh) return; const k = Math.min(Math.max(devicePixelRatio, 1.5), 2), w = Math.round(vw * k), h = Math.round(vh * k); r.setPixelRatio(k); r.setSize(vw, vh, false); shot.setSize(w, h); edge.setSize(w, h); ink.uniforms.px.value.set(1 / w, 1 / h); ink.uniforms.wide.value = k * Math.min(Math.max(vh / 640, .62), 1.15); cam.aspect = vw / vh; cam.fov = 50 - 9 * wideT; cam.updateProjectionMatrix(); };
  fit();
  const api = {
    fit,
    /* 카트의 바닥 자리·높이와 표지판이 화면에서 차지하는 자리를 돌려준다. 그 위에 캐릭터 그림과 보이지 않는 단추를 얹는다 */
    draw({at, side, time, hot}) {
      const z = -at * S, x = side * sideX, t = time / 1000; foot.position.set(x, .012, z); movers.forEach(f => f(t));
      cam.position.set(x * .5, 2.12, z + 4.5); cam.lookAt(x * .62, 1.28, z - 2.6); sun.position.set(x + 2.2, 8.5, z + 3.2); sun.target.position.set(x, 0, z - 1.6);
      boards.forEach((b, i) => { const w = b.base * (hot[i] ? 3 : 1); b.glow.emissiveIntensity += (w - b.glow.emissiveIntensity) * .2; });
      render();
      const spot = y => { p.set(x, y, z).project(cam); return [(p.x + 1) / 2 * vw, (1 - p.y) / 2 * vh]; }, [fx, fy] = spot(0), me = [fx, fy, fy - spot(1.56 + .3 * wideT)[1]];
      return {me, boards: boards.map(b => { let l = 1e9, u = 1e9, q = -1e9, d = -1e9; for (const v of b.at) { p.copy(v).applyMatrix4(cam.matrixWorldInverse); if (p.z > -.3) return null; p.applyMatrix4(cam.projectionMatrix); const X = (p.x + 1) / 2 * vw, Y = (1 - p.y) / 2 * vh; l = Math.min(l, X); q = Math.max(q, X); u = Math.min(u, Y); d = Math.max(d, Y); } return q < 0 || l > vw ? null : [l, u, q - l, d - u]; })};
    },
    info: () => ({...r.info.render, programs: r.info.programs.length}),
    close() { junk.forEach(o => o.dispose?.()); r.dispose(); r.forceContextLoss(); c.remove(); }
  };
  await r.compileAsync(scene, cam).catch(() => {}); api.draw({at: start, side: 0, time: 0, hot: []}); return api;
}
