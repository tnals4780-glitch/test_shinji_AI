/* 이동 화면에서 내 캐릭터가 타는 공장 전동 카트. 운전석 뒤에서 본 모습이다. 카트와, 그 위로 보이는 머리·어깨를 SVG 로 그린다. 고른 캐릭터의 머리와 옷 색을 따른다. */
const INK = "#120f18", {sin, cos, max, abs, hypot, PI} = Math, f1 = v => v.toFixed(1);
const rgb = h => h.slice(1).match(/../g).map(x => parseInt(x, 16)), mix = (a, b, k) => "#" + rgb(a).map((v, i) => Math.round(v + (rgb(b)[i] - v) * k).toString(16).padStart(2, "0")).join("");
const dim = c => mix(c, "#1b1030", rgb(c).reduce((a, b) => a + b) > 560 ? .2 : .32), lit = c => mix(c, "#ffffff", .2);
const SKIN = "#fbd3b0", GLOVE = "#fbfafa", W = 5.5;
let uid = 0;
const line = (d, w = 3, c = INK, o = 1) => `<path d="${d}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"${o < 1 ? ` opacity="${o}"` : ""}/>`;
const fill = (d, c, o = 1) => `<path d="${d}" fill="${c}"${o < 1 ? ` opacity="${o}"` : ""}/>`;
/* 바탕색 + 안쪽 그림(그늘, 무늬) + 먹선 */
const part = (d, c, inner = "", w = W) => { const id = "bk" + ++uid; return `<clipPath id="${id}"><path d="${d}"/></clipPath><path d="${d}" fill="${c}"/><g clip-path="url(#${id})">${inner}</g>${line(d, w)}`; };
/* 점을 부드럽게 잇는 관: 소매와 바짓가랑이 */
const curve = P => P.slice(1).map((p, i) => { const a = P[max(i - 1, 0)], b = P[i], d = P[Math.min(i + 2, P.length - 1)]; return `C${f1(b[0] + (p[0] - a[0]) / 6)} ${f1(b[1] + (p[1] - a[1]) / 6)} ${f1(p[0] - (d[0] - b[0]) / 6)} ${f1(p[1] - (d[1] - b[1]) / 6)} ${f1(p[0])} ${f1(p[1])}`; }).join("");
const tube = (P, R) => { const side = s => P.map((p, i) => { const a = P[max(i - 1, 0)], b = P[Math.min(i + 1, P.length - 1)], l = hypot(b[0] - a[0], b[1] - a[1]) || 1; return [p[0] - (b[1] - a[1]) / l * R[i] * s, p[1] + (b[0] - a[0]) / l * R[i] * s]; }), A = side(1), B = side(-1).reverse(), e = B[0], z = A[0]; return `M${f1(z[0])} ${f1(z[1])}${curve(A)}Q${f1((A.at(-1)[0] + e[0]) / 2)} ${f1((A.at(-1)[1] + e[1]) / 2 + 5)} ${f1(e[0])} ${f1(e[1])}${curve(B)}Q${f1((z[0] + B.at(-1)[0]) / 2)} ${f1(z[1] - R[0] * .9)} ${f1(z[0])} ${f1(z[1])}Z`; };

/* 머리 모양: back 은 목 뒤로 늘어지는 부분까지 한 덩어리, tail 은 따로 흔들리는 묶음 */
const SCALP = "M60 70C56 28 86 5 120 5C154 5 184 28 180 70C181 94 168 111 147 116Q120 122 93 116C72 111 59 94 60 70Z";
const HAIR = {
  tidy: {d: "M61 70C55 38 78 9 116 7C130 0 148 6 155 13C178 23 187 48 181 74C183 82 186 91 192 98C183 101 176 99 171 95C171 105 165 113 156 118C155 113 153 109 150 105C146 114 138 121 127 123C128 118 126 113 124 109C117 117 108 121 97 119C98 114 98 109 96 105C90 111 83 113 75 111C76 105 74 99 72 94C66 98 58 99 50 96C57 88 60 80 61 70Z", s: ["M118 14C96 24 82 46 80 78", "M124 14C122 40 120 66 124 96", "M136 14C156 30 164 54 162 84", "M100 34C92 54 92 76 98 98", "M144 44C150 62 150 80 146 98"]},
  spike: {d: "M60 94C57 87 56 80 56 73L42 77C49 69 52 61 53 54L39 47C50 44 57 39 61 33L53 18C66 23 75 21 81 17L83 0C91 7 99 9 106 9L117 -7C122 2 129 7 136 7L153 -2C152 7 156 13 161 17L180 14C177 23 178 31 182 38L198 44C191 50 187 57 186 64L200 75C191 77 187 81 185 86C181 99 173 108 165 112L158 103L148 120L139 108L128 122L118 108L106 122L98 107L86 117L79 104L69 109C65 104 62 99 60 94Z", s: ["M100 24L92 44L104 40", "M136 26L146 46L132 44", "M82 58L72 76L88 72", "M160 60L168 80L152 76", "M112 66L104 88L120 80L126 94", "M118 30L122 50"]},
  nape: {d: "M64 62L176 62C182 80 178 98 170 110L160 104L151 118L141 108L129 120L119 109L107 120L98 108L87 117L79 104L69 109C61 96 58 80 64 62Z", s: ["M88 88L90 106", "M106 92L108 110", "M134 92L132 110", "M152 88L151 106"]},
  long: {d: "M59 66C54 26 84 4 120 4C158 4 188 28 183 68C185 94 198 106 196 131C195 147 206 156 204 172C200 189 187 194 178 205C177 199 177 194 174 189C166 204 153 212 142 221C142 213 140 206 136 200C126 212 112 217 99 219C101 211 100 204 97 198C87 206 73 207 60 201C65 195 66 188 63 181C51 182 41 174 36 164C45 160 48 150 46 138C44 117 57 98 59 66Z", s: ["M120 10C98 28 86 60 84 96C82 130 74 146 80 176", "M122 10C120 60 128 100 118 140C112 164 118 180 114 196", "M128 10C152 34 160 66 160 98C160 128 172 146 166 172", "M98 60C92 100 98 130 92 160", "M144 58C148 100 140 134 148 176"]},
  straight: {d: "M60 60L180 60C184 96 184 134 186 168C187 188 190 200 194 212C196 216 187 213 181 207C179 217 172 224 162 228C161 222 159 217 156 212C148 224 137 230 124 231C125 225 123 219 121 214C112 225 98 228 85 226C87 219 87 214 85 208C78 215 68 217 55 211C60 199 55 186 55 168C52 134 54 96 60 60Z", s: ["M82 84C78 124 70 160 74 196", "M104 92C102 134 98 168 104 204", "M136 92C140 134 134 170 142 206", "M158 84C162 124 170 160 166 198"]},
  bob: {d: "M58 68C53 26 84 4 120 4C158 4 188 28 183 68C185 90 190 104 184 124C174 134 162 134 154 128C146 137 130 139 120 132C110 139 94 137 86 128C78 134 66 134 56 124C50 104 57 90 58 68Z", s: ["M120 10C96 30 82 64 82 108", "M122 10C120 50 124 90 120 122", "M128 10C152 34 160 66 158 110"]},
  up: {d: SCALP, s: ["M70 88C78 62 92 46 112 36", "M84 106C88 76 100 54 116 40", "M108 114C108 84 114 60 119 42", "M134 114C134 84 126 60 122 42", "M158 104C152 76 140 54 125 40", "M172 86C164 62 148 46 129 36"], loose: "M66 88C60 102 64 116 58 128C68 122 74 108 76 98M174 88C180 102 176 116 182 128C172 122 166 108 164 98"},
  low: {d: SCALP, s: ["M72 48C80 74 96 94 112 104", "M94 22C92 54 104 84 116 102", "M120 10C122 40 118 74 120 102", "M146 22C148 54 136 84 125 102", "M168 48C160 74 144 94 129 104"]}};
const TAIL = {
  high: {d: "M106 27C82 32 72 60 77 92C73 118 60 132 64 160C70 184 88 192 95 208C104 202 108 196 110 190C116 201 127 207 138 209C135 200 137 194 141 188C156 182 175 170 174 144C176 122 163 110 163 88C166 58 156 31 134 27Q120 18 106 27Z", s: ["M112 34C94 60 98 96 90 126C86 146 92 164 96 180", "M122 34C118 76 126 110 118 146C114 164 118 176 122 188", "M131 34C148 62 142 98 150 128C156 146 150 160 146 174"], tie: [120, 28, 17], at: [120, 30]},
  messy: {d: "M92 30L70 30L82 16L64 4L86 0L80 -20L100 -13L110 -32L122 -15L142 -28L143 -9L164 -10L155 6L175 18L156 23L163 40L142 34Q120 42 92 30Z", s: ["M118 24C108 12 98 8 88 8", "M120 24C116 8 114 -4 110 -16", "M124 24C128 8 134 -4 140 -12", "M126 26C138 16 148 14 158 14"], tie: [120, 32, 20], at: [120, 32]},
  low: {d: "M108 104C90 124 92 152 98 176C104 192 112 196 114 210C124 202 128 196 134 200C140 184 150 164 148 140C147 122 140 110 132 104Z", s: ["M116 114C106 140 112 164 116 188", "M126 114C134 138 130 162 126 184"], tie: [120, 106, 14], at: [120, 106]}};

/* 누구: 머리, 옷, 색. arm: 소매 끝, shoe: 신발, grip: 손에 든 것 */
const LOOK = {
  m5: {hair: ["tidy", "#2a2730"], wear: "coat", top: "#3b383f", bot: "#37343b", shoe: ["dress", "#2b2930"], inner: "#f8f8fb"},
  m6: {hair: ["spike", "#29272e"], wear: "tee", top: "#322f38", bot: "#56627e", shoe: ["boot", "#322f38"], big: 1, cargo: 1},
  m7: {hair: ["nape", "#29272e"], hat: ["helmet", "#f8b81c"], wear: "vest", top: "#cfc4b6", bot: "#453d43", shoe: ["boot", "#cb9140"], glove: 1, cargo: 1},
  m8: {hair: ["nape", "#29272e"], hat: ["cap", "#2f4fc4"], wear: "hood", top: "#2f4fc4", bot: "#3b3940", shoe: ["sneaker", "#f8f8fa", "#2f4fc4"], bag: "pack", grip: "box"},
  f5: {hair: ["long", "#4a3634"], wear: "blouse", top: "#faf8fb", bot: "#35313a", shoe: ["pump", "#26232b"], slim: 1},
  f6: {hair: ["up", "#302a31"], tail: "messy", wear: "suit", top: "#474b66", bot: "#474b66", shoe: ["boot", "#322f38"], glove: 1, cargo: 1, slim: 1, grip: "wrench"},
  f7: {hair: ["up", "#43302f"], tail: "high", wear: "vest", top: "#d6cabb", bot: "#cfbfad", shoe: ["boot", "#cb9140"], cargo: 1, slim: 1, grip: "helmet"},
  f8: {hair: ["straight", "#29272e"], hat: ["cap", "#2f4fc4"], wear: "hood", top: "#2f4fc4", bot: "#3b3940", shoe: ["sneaker", "#f8f8fa", "#f8f8fa"], bag: "satchel", slim: 1},
  m1: {hair: ["tidy", "#2b2930"], wear: "jacket", top: "#254b84", bot: "#e0c18f", shoe: ["sneaker", "#f07a1a", "#f8f8fa"]},
  m2: {hair: ["spike", "#7a4527"], wear: "vest", top: "#28644e", bot: "#24614d", shoe: ["boot", "#7a4a2c"]},
  m3: {hair: ["tidy", "#2b2930"], wear: "jacket", top: "#d4d4d4", bot: "#283550", shoe: ["sneaker", "#f4f4f4", "#d4d4d4"]},
  m4: {hair: ["nape", "#3a3236"], hat: ["helmet", "#fbf8f0"], wear: "jacket", top: "#c73531", bot: "#383438", shoe: ["boot", "#3a383c"]},
  f1: {hair: ["bob", "#2b2930"], wear: "jacket", top: "#294c85", bot: "#dfc08e", shoe: ["sneaker", "#f07a1a", "#f8f8fa"], slim: 1},
  f2: {hair: ["low", "#8a4f2b"], tail: "low", wear: "vest", top: "#3e6fae", bot: "#2c364e", shoe: ["boot", "#7a4a2c"], slim: 1},
  f3: {hair: ["up", "#33282b"], tail: "high", wear: "coat", top: "#f8f5f3", bot: "#363236", shoe: ["sneaker", "#33598f", "#f8f8fa"], inner: "#7fb0c9", slim: 1},
  f4: {hair: ["bob", "#6d4029"], hat: ["helmet", "#fbf8f0"], wear: "jacket", top: "#7e5aa9", bot: "#898689", shoe: ["boot", "#3a383c"], slim: 1}};

function headOf(k) {
  const [style, c] = k.hair, H = HAIR[style], sh = dim(c), hi = mix(c, "#ffffff", .22), ear = x => part(`M${x} 66C${x + (x < 120 ? -13 : 13)} 60 ${x + (x < 120 ? -14 : 14)} 90 ${x + (x < 120 ? -1 : 1)} 91Z`, SKIN, "", 4.5);
  const hat = k.hat?.[0], hc = k.hat?.[1], shine = style === "spike" ? line("M80 44C86 32 96 25 108 22", 6, hi, .8) : hat ? "" : fill("M82 42C92 28 104 23 116 22L112 32L104 28L100 38L92 32L88 46Z", hi, .85);
  let s = (/long|straight|bob/.test(style) ? "" : ear(62) + ear(178)) + part(H.d, c, fill("M150 -20C176 40 172 100 146 250H260V-20Z", sh) + shine + H.s.map(d => line(d, 3, sh)).join(""));
  if (H.loose) s += line(H.loose, 6, INK) + line(H.loose, 2.5, c);
  if (hat === "helmet") { const d = "M54 76C48 28 82 1 120 1C158 1 192 28 186 76Q120 94 54 76Z";
    s += part(d, hc, fill("M150 -4C176 26 176 62 168 96H210V-4Z", dim(hc)) + fill("M74 52C76 34 88 20 102 15L98 28C90 34 86 44 84 56Z", mix(hc, "#ffffff", .65)) + line("M104 3C98 30 97 58 99 88M136 3C142 30 143 58 141 88", 3.5, dim(hc)) + fill("M106 2H134L137 88H103Z", lit(hc), .55)) + part("M46 75Q120 98 194 75Q202 80 193 90Q120 112 47 90Q38 80 46 75Z", hc, fill("M150 70H210V110H140Z", dim(hc))); }
  if (hat === "cap") { const d = "M57 74C51 26 86 3 120 3C154 3 189 26 183 74Q120 92 57 74Z";
    s += part(d, hc, fill("M148 -4C176 26 178 60 166 96H210V-4Z", dim(hc)) + fill("M78 46C82 32 92 22 104 17L100 28C94 34 90 42 88 52Z", lit(hc)) + line("M120 6V50M112 5C90 22 80 48 80 80M128 5C150 22 160 48 160 80", 3, dim(hc))) + part("M95 83C95 58 106 50 120 50C134 50 145 58 145 83Q120 88 95 83Z", c, fill("M126 50H150V90H122Z", sh), 4.5) + part("M92 76Q120 82 148 76V86Q120 92 92 86Z", hc, "", 4) + part("M113 4Q120 -4 127 4Q120 9 113 4Z", hc, "", 4); }
  return s;
}
const tailOf = k => { if (!k.tail) return ""; const t = TAIL[k.tail], c = k.hair[1], [x, y, r] = t.tie; return part(t.d, c, fill(k.tail === "messy" ? "M130 -40C150 -10 146 20 134 50H190V-40Z" : "M146 20C166 90 140 150 152 220H190V20Z", dim(c)) + (k.tail === "messy" ? "" : fill("M94 58C96 46 102 40 110 38L106 52L100 48Z", mix(c, "#ffffff", .22), .9)) + t.s.map(d => line(d, 3, dim(c))).join("")) + part(`M${x - r} ${y - 5}Q${x} ${y + 3} ${x + r} ${y - 5}V${y + 5}Q${x} ${y + 12} ${x - r} ${y + 5}Z`, "#2b2832", "", 4); };

function bodyOf(k, top, bot) {
  const w = k.big ? 17 : k.slim ? -8 : 0, sh = dim(top), L = v => f1(120 - v - w), R = v => f1(120 + v + w), shade = (c = sh) => fill(`M${R(22)} 100C${R(34)} 170 ${R(26)} 230 ${R(30)} 330H260V100Z`, c);
  const trunk = (hem, flare = 0) => `M${L(17 - w)} 113C${L(32)} 116 ${L(47)} 121 ${L(48)} 140L${L(k.slim ? 42 : 46)} 200L${L(46 + flare)} ${hem}Q120 ${hem + 11} ${R(46 + flare)} ${hem}L${R(k.slim ? 42 : 46)} 200L${R(48)} 140C${R(47)} 121 ${R(32)} 116 ${R(17 - w)} 113Q120 121 ${L(17 - w)} 113Z`;
  const fold = line(`M${L(38)} 150Q${L(30)} 162 ${L(30)} 178M${R(36)} 152Q${R(28)} 166 ${R(30)} 184M${L(34)} 214Q${L(16)} 220 ${L(2)} 216M${R(32)} 222Q${R(18)} 228 ${R(6)} 226`, 3, sh);
  const neck = part("M102 98H138V122Q120 130 102 122Z", SKIN, fill("M100 96H140V110Q120 118 100 110Z", "#e3a88a")), collar = (c, y = 0) => part(`M95 ${112 + y}Q120 ${124 + y} 145 ${112 + y}L149 ${124 + y}Q120 ${139 + y} 91 ${124 + y}Z`, c, fill(`M128 ${108 + y}H160V${142 + y}H124Z`, dim(c)), 4.5);
  let s = neck;
  if (k.wear === "coat") s += collar(k.inner, -5) + part(trunk(296, 11), top, shade() + fold + line("M120 236V312", 4) + line("M120 140V230", 3, sh)) + collar(top, 2);
  if (k.wear === "jacket" || k.wear === "suit" || k.wear === "blouse") s += part(trunk(k.wear === "jacket" ? 250 : 240), top, shade() + fold + (k.wear === "blouse" ? "" : line(`M${L(44)} 148Q120 158 ${R(44)} 148`, 3, sh))) + collar(top);
  if (k.wear === "jacket") s += line(`M${L(44)} 238Q120 249 ${R(44)} 238`, 3.5);
  if (k.wear === "suit") s += part(`M${L(47)} 230Q120 242 ${R(47)} 230V246Q120 258 ${L(47)} 246Z`, "#2b2832", "", 4.5);
  if (k.wear === "tee") s += part(trunk(240), top, shade() + fold + line("M120 146V204", 3, sh) + line(`M${L(26)} 146Q${L(10)} 164 ${L(16)} 182M${R(26)} 146Q${R(10)} 164 ${R(16)} 182`, 3, sh)) + collar(top, 0)
    + part(`M${L(47)} 226Q120 240 ${R(47)} 226L${R(56)} 262L${R(46)} 316L${R(16)} 306L120 322L${L(18)} 304L${L(46)} 314L${L(56)} 262Z`, bot, fill(`M${R(8)} 220L${R(20)} 330H260V220Z`, dim(bot)) + line(`M${L(30)} 246L${L(34)} 300M120 250V312M${R(28)} 246L${R(32)} 300`, 3, dim(bot))) + part(`M${L(49)} 222Q120 238 ${R(49)} 222V240Q120 256 ${L(49)} 240Z`, bot, line(`M${L(40)} 234Q120 250 ${R(40)} 234`, 3, dim(bot)));
  if (k.wear === "vest") { const y = "#dcf01e", g = "#e9eee6"; s += part(trunk(240), top, shade()) + part(`M${L(18)} 114C${L(28)} 116 ${L(36)} 120 ${L(38)} 126C${L(30)} 146 ${L(36)} 164 ${L(46)} 172L${L(49)} 246Q120 258 ${R(49)} 246L${R(46)} 172C${R(36)} 164 ${R(30)} 146 ${R(38)} 126C${R(36)} 120 ${R(28)} 116 ${R(18)} 114Q120 124 ${L(18)} 114Z`, y, shade("#a9bd12") + line(`M${L(24)} 112L${L(26)} 262M${R(24)} 112L${R(26)} 262`, 17, g) + line(`M${L(60)} 184Q120 198 ${R(60)} 184M${L(60)} 218Q120 232 ${R(60)} 218`, 15, g) + fill(`M${R(22)} 100C${R(34)} 170 ${R(26)} 230 ${R(30)} 330H260V100Z`, "#6d7a86", .28) + [-9, 9].map(d => line(`M${L(24 + d)} 112L${L(26 + d)} 262M${R(24 + d)} 112L${R(26 + d)} 262`, 2, "#98a81a")).join("") + [175.5, 192.5, 209.5, 226.5].map(v => line(`M${L(60)} ${v}Q120 ${v + 14} ${R(60)} ${v}`, 2, "#98a81a")).join("")) + collar(top); }
  if (k.wear === "hood") s += part(trunk(250), top, shade() + fold + line(`M${L(60)} 236Q120 250 ${R(60)} 236`, 3.5)) + part(`M${L(34)} 116Q120 102 ${R(34)} 116C${R(36)} 146 146 166 120 168C94 166 ${L(36)} 146 ${L(34)} 116Z`, top, fill(`M${R(8)} 100C${R(12)} 130 128 160 116 172H220V100Z`, sh) + line(`M${L(24)} 122Q120 146 ${R(24)} 122`, 3.5));
  if (k.bag === "pack") s += line(`M${L(28)} 118Q${L(34)} 130 ${L(31)} 146M${R(28)} 118Q${R(34)} 130 ${R(31)} 146`, 13) + line(`M${L(28)} 118Q${L(34)} 130 ${L(31)} 146M${R(28)} 118Q${R(34)} 130 ${R(31)} 146`, 6, "#3a3743") + part("M86 150Q86 134 104 133H136Q154 134 154 150L158 226Q158 240 142 241H98Q82 240 82 226Z", "#34313c", fill("M134 130H170V250H140Z", "#201d28") + fill("M92 144Q98 140 108 140L106 146Q98 146 95 152Z", "#5b5766")) + part("M92 186H148L150 220Q149 230 140 230H100Q91 230 90 220Z", "#3f3b48", fill("M132 184H156V234H136Z", "#282430"), 4.5) + line("M92 196H148", 3) + part("M109 133Q120 120 131 133", "none", "", 5);
  if (k.bag === "satchel") s += line(`M${L(26)} 122C${L(10)} 160 ${R(20)} 196 ${R(38)} 214`, 13) + line(`M${L(26)} 122C${L(10)} 160 ${R(20)} 196 ${R(38)} 214`, 6, "#3a3743") + part("M124 212L176 206Q184 206 185 214L190 264Q190 273 182 274L134 280Q125 280 124 272L118 222Q118 213 124 212Z", "#34313c", fill("M162 200H200V284H168Z", "#201d28") + line("M122 238L188 230", 3.5) + fill("M130 220L146 218L146 223L131 225Z", "#5b5766")) + part("M148 230L160 229L161 243L150 244Z", "#c9ced6", "", 3.5);
  if (k.wear === "blouse") { s += part(`M${L(40)} 214Q120 226 ${R(40)} 214C${R(46)} 236 ${R(58)} 250 ${R(56)} 276L${R(41)} 336Q120 346 ${L(41)} 336L${L(56)} 276C${L(58)} 250 ${L(46)} 236 ${L(40)} 214Z`, bot, fill(`M${R(12)} 210C${R(26)} 260 ${R(20)} 300 ${R(10)} 350H220V210Z`, dim(bot)) + line("M120 222V300", 3, dim(bot)) + line("M120 306V344", 4) + fill(`M${L(44)} 254Q${L(48)} 268 ${L(44)} 284L${L(38)} 282Q${L(41)} 268 ${L(38)} 256Z`, lit(bot), .7)) + part(`M${L(41)} 210Q120 222 ${R(41)} 210V224Q120 236 ${L(41)} 224Z`, "#26232b", "", 4.5); }
  return s;
}
/* 신발 뒤축. u: 뒤꿈치가 들린 정도. 들리면 밑창이 보인다 */
function armsOf(k, top, p, a) {
  const w = k.big ? 19 : k.slim ? -8 : 0, bare = k.wear === "tee", rolled = /^(vest|suit)$/.test(k.wear), hand = k.glove ? GLOVE : SKIN;
  return [-1, 1].map(s => {
    const holds = s > 0 && /box|helmet/.test(k.grip || "") || k.bag === "satchel", q = holds ? 0 : -s * sin(p) * a * -1, fwd = max(0, -q), bk = max(0, q), S = [120 + s * (43 + w), 138], out = holds ? 25 : k.big ? 17 + 3 * a : 15 + 3 * a, E = [S[0] + s * out, S[1] + (holds ? 46 : 50 - 7 * fwd + 2 * bk)], X = holds ? [E[0] - s * 14, E[1] + 30] : [E[0] + s * (3 - 3 * fwd + 7 * bk), E[1] + 48 - 27 * fwd + 4 * bk], r = k.big ? 1.32 : k.slim ? .86 : 1;
    const dx = X[0] - E[0], dy = X[1] - E[1], l = hypot(dx, dy) || 1, T = [X[0] + dx / l * 11, X[1] + dy / l * 11], sh = dim(top);
    const mitt = k.bag === "satchel" ? "" : part(`M${f1(T[0] - 12)} ${f1(T[1] - 9)}Q${f1(T[0] - 15)} ${f1(T[1] + 9)} ${f1(T[0] - 5)} ${f1(T[1] + 14)}Q${f1(T[0] + 6)} ${f1(T[1] + 17)} ${f1(T[0] + 12)} ${f1(T[1] + 9)}Q${f1(T[0] + 15)} ${f1(T[1] - 2)} ${f1(T[0] + 11)} ${f1(T[1] - 10)}Z`, hand, fill(`M${f1(T[0] + 3)} ${f1(T[1] - 20)}h20v44h-20Z`, dim(hand)) + line(`M${f1(T[0] - 4)} ${f1(T[1] + 13)}v-8M${f1(T[0] + 3)} ${f1(T[1] + 14)}v-8`, 2.5, INK, .7), 4.5);
    const mid = [(S[0] + E[0]) / 2 + s * 3, (S[1] + E[1]) / 2 - 1], fore = [(E[0] + X[0]) / 2, (E[1] + X[1]) / 2], cut = [E[0] + dx * .32, E[1] + dy * .32], side = (P, R, c) => part(tube(P, R.map(v => v * r)), c, fill(`M${f1(P[0][0] + 6 * r)} 100L${f1(P.at(-1)[0] + 4)} ${f1(P.at(-1)[1] + 20)}H${f1(P[0][0] + 90)}V100Z`, dim(c)) + (c === SKIN ? "" : line(`M${f1(E[0] - 12)} ${f1(E[1] - 6)}Q${f1(E[0])} ${f1(E[1] + 1)} ${f1(E[0] + 10)} ${f1(E[1] - 5)}`, 3, dim(c))));
    let o = mitt;
    const wrench = k.grip === "wrench" && s < 0 ? `<g transform="translate(${f1(T[0])} ${f1(T[1])}) rotate(${f1(18 + 12 * q)})">${part("M-5 -8H5L6 34C16 38 18 50 10 57L9 45H-7L-8 57C-18 50 -16 38 -6 34Z", "#c6ccd4", fill("M2 -10H22V60H2Z", "#8d95a3"), 4)}</g>` : "";
    if (bare) o = wrench + o + side([S, mid, E, fore, X], [17, 21, 17, 17, 11], SKIN) + side([S, [mid[0], mid[1] - 2], [E[0] - s * 1, E[1] - 14]], [19, 22, 21], top);
    else if (rolled) o = wrench + side([E, fore, X], [14, 13, 11], SKIN) + mitt + (k.glove ? part(tube([[X[0] - dx * .13, X[1] - dy * .13], [X[0] + dx * .06, X[1] + dy * .06]], [14 * r, 14 * r]), k.hat ? "#2b2832" : GLOVE, "", 4) : "") + side([S, mid, E, cut], [17, 18, 18, 18], top) + part(tube([[E[0] + dx * .2, E[1] + dy * .2], cut, [E[0] + dx * .42, E[1] + dy * .42]], [19 * r, 20 * r, 19 * r]), top, "", 4.5);
    else o += side([S, mid, E, fore, X], [17, 18, 16, 15, 13], top) + line(`M${f1(X[0] - 12 * r)} ${f1(X[1] - 8)}Q${f1(X[0])} ${f1(X[1] - 3)} ${f1(X[0] + 12 * r)} ${f1(X[1] - 8)}`, 3.5);
    if (s > 0 && k.grip === "box") o = part("M150 186L212 176L222 184L226 246L166 258L152 248Z", "#d7a76b", fill("M212 176L222 184L226 246L215 248Z", "#a97a45") + fill("M150 186L212 176L222 184L160 195Z", "#e8c08a") + line("M160 195L166 258M160 195L222 184", 3.5) + fill("M184 180L196 178L205 187L193 189Z", "#f4ead2")) + o;
    if (s > 0 && k.grip === "helmet") o = part("M146 226C146 196 168 184 188 186C208 188 220 206 216 232L222 238Q186 252 142 238Z", "#fbfafa", fill("M196 180C210 200 206 224 200 250H230V180Z", "#c9c6d2") + line("M178 188Q184 208 182 240", 3, "#c9c6d2")) + o;
    return o;
  }).join("");
}
const NS = "http://www.w3.org/2000/svg";

/* 전동 카트. 좌표 1칸이 약 5mm, 바닥은 y=380. 운전석 뒤에서 본다 */
const YEL = "#ffce2e", YSH = "#e09a1c", GREY = "#8c9aa5", mirror = s => s + `<g transform="matrix(-1 0 0 1 320 0)">${s}</g>`;
const wheel = mirror(part("M22 290Q22 274 38 274H64Q80 274 80 290V366Q80 382 64 382H38Q22 382 22 366Z", "#3a3944", `<g data-k="tread">${Array.from({length: 11}, (_, i) => line(`M18 ${262 + i * 14}L51 ${270 + i * 14}L84 ${262 + i * 14}`, 4, "#1f1e27")).join("")}</g>` + fill("M22 274H32V382H22Z", "#ffffff", .14) + fill("M70 270H82V384H70Z", "#0e0d14", .4)));
const front = fill("M96 40H224L230 200H90Z", "#d9f1ff", .28) + line("M112 60L104 130M128 56L122 96", 5, "#ffffff", .7) + mirror(part("M92 34H101L96 200H86Z", "#4a4955", "", 4));
const seat = part("M102 158Q102 138 122 138H198Q218 138 218 158L224 232H96Z", "#4b4a59", fill("M190 130H230V240H198Z", "#343341") + line("M122 154Q160 149 198 154M118 190Q160 185 202 190", 3, "#2b2a36"));
const load = part("M58 200Q58 194 64 194H108Q114 194 114 200V236H54Z", "#d8402f", fill("M98 190H118V240H98Z", "#a52a20") + line("M54 212H114", 3.5) + fill("M80 207H92V219H80Z", "#e9e6da"), 4.5) + line("M74 194V186H98V194", 5)
  + part("M232 170H242L258 230H216Z", "#ff7a2a", fill("M226 192H248L252 208H222Z", "#fff") + fill("M242 168L262 232H248L236 168Z", "#b8480f", .45), 4.5) + part("M208 228H266V238H208Z", "#ff7a2a", "", 4.5);
const deck = part("M58 218H262L278 242H42Z", GREY, line("M52 230H268", 2.5, "#6e7c87"));
const rear = part("M42 240H278L286 330Q287 342 274 342H46Q33 342 34 330Z", YEL, fill("M250 236H292V346H258Z", YSH) + fill("M30 322H290V346H30Z", YSH) + fill("M44 243H250V251H44Z", "#ffe684"))
  + part("M102 258Q102 252 108 252H212Q218 252 218 258V314Q218 320 212 320H108Q102 320 102 314Z", "#ffdc5c", fill("M206 250H220V322H206Z", YSH), 4) + line("M116 265H204M116 274H204", 4) + part("M118 284H202V310H118Z", "#fff", "", 3.5) + "<!--plate-->"
  + mirror(part("M52 262Q52 257 57 257H82Q87 257 87 262V284Q87 289 82 289H57Q52 289 52 284Z", "#e23b30", fill("M56 260H70V268H56Z", "#ff9d8f"), 4) + part("M52 294H87V306H52Z", "#ff9a2e", "", 4))
  + part("M24 336Q24 332 28 332H292Q296 332 296 336V354Q296 358 292 358H28Q24 358 24 354Z", "#26252f", Array.from({length: 9}, (_, i) => fill(`M${20 + i * 34} 360L${38 + i * 34} 330H${54 + i * 34}L${36 + i * 34} 360Z`, YEL)).join(""));
const fender = mirror(part("M14 296Q12 252 40 246H62V296Z", YEL, fill("M10 286H64V300H10Z", YSH)));
const roof = mirror(part("M64 32H75L68 222H56Z", "#5b5a68", fill("M70 30H78L70 224H63Z", "#3c3b48"), 4.5) + line("M62 96H44", 5) + part("M24 76Q24 70 30 70H42Q48 70 48 76V112Q48 118 42 118H30Q24 118 24 112Z", "#bfe3f5", fill("M24 104L48 80V122H24Z", "#93c4dc"), 4.5))
  + part("M50 14Q52 5 62 5H258Q268 5 270 14L278 30Q280 40 270 40H50Q40 40 42 30Z", YEL, fill("M36 28H284V44H36Z", YSH) + fill("M66 9H200V15H66Z", "#ffe998"))
  + `<circle data-k="glow" cx="160" cy="-8" r="26" fill="#ffb347" opacity=".5"/>` + part("M146 5V-6Q146 -18 160 -18Q174 -18 174 -6V5Z", "#ff8a1f", fill("M150 -10Q152 -15 158 -15V2H150Z", "#ffd49a"), 4);
/* 고른 캐릭터가 모는 카트를 만든다. step(p, k, lean, t): p 굴러간 정도, k 빠르기(0~1), lean 옆으로 가는 정도, t 시각(초) */
export function cart(name, who, top, bot) {
  const sign = String(name || "첫출근"), size = Math.min(22, Math.floor(84 / Math.max(3, [...sign].length)));
  const plate = `<text x="160" y="${296 + Math.round(size * .36)}" font-family="DoHyeon,Malgun Gothic" font-size="${size}" text-anchor="middle" fill="${INK}">${sign.replace(/[&<>]/g, c => `&#${c.charCodeAt()};`)}</text>`;
  const k = {...(LOOK[who] || LOOK.m7), grip: ""}; top ||= k.top; bot ||= k.bot;
  const el = document.importNode(new DOMParser().parseFromString(`<svg xmlns="${NS}" viewBox="0 -36 320 422">${wheel}<g data-k="car">${fill("M70 320H250V362H70Z", "#26252f")}${front}<g data-k="me"><g transform="translate(78 44) scale(.68)">${armsOf(k, top, 0, 0)}${bodyOf(k, top, bot)}<g data-k="head">${headOf(k)}<g data-k="tail">${tailOf(k)}</g></g></g></g>${deck}${seat}${load}${fender}${rear.replace("<!--plate-->", () => plate)}${roof}</g></svg>`, "image/svg+xml").documentElement, true);
  const g = n => el.querySelector(`[data-k=${n}]`), [car, me, head, tail, glow] = ["car", "me", "head", "tail", "glow"].map(g), treads = el.querySelectorAll("[data-k=tread]"), [tx, ty] = TAIL[k.tail]?.at || [120, 60];
  return {el, step(p, a, lean = 0, t = 0) {
    const jolt = a * (sin(t * 23) * .9 + sin(t * 37) * .6), idle = sin(t * 30) * .25, roll = ((p * 20) % 14 + 14) % 14;
    treads.forEach(x => x.setAttribute("transform", `translate(0 ${f1(-roll)})`));
    car.setAttribute("transform", `translate(${f1(lean * 1.6)} ${f1(jolt + idle)}) rotate(${f1(lean * .5 + sin(t * 9) * .25 * a)} 160 380)`);
    me.setAttribute("transform", `translate(${f1(-lean * 1.2)} ${f1(-jolt * .8)})`); head.setAttribute("transform", `rotate(${f1(lean * 1.8 + sin(t * 1.4) * 1.2)} 120 116)`);
    if (k.tail) tail.setAttribute("transform", `rotate(${f1(sin(t * 7) * 5 * a - lean * 2)} ${tx} ${ty})`);
    glow.setAttribute("opacity", f1(max(0, sin(t * 6)) * .7));
  }};
}
