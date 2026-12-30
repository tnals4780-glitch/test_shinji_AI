/* 고친 칸의 확인. 처음 글, 고친 글, 매뉴얼 원문과 때를 나란히 놓고 달라진 말을 표시한다. 근거, 정답 표시, 사진처럼 글이 아닌 것도 처음 것과 지금 것을 나란히 놓는다. 편집, 검수, 해 보기 화면이 함께 쓴다 */
export const cells = h => {
  const pic = k => k?.startsWith("photo_") && h("img", {src: `/media/photo/${k.slice(6)}`, alt: ""}), mark = tag => ([k, t]) => k ? h(tag, {}, t) : t;
  const attrs = c => (c.attrs || []).map(a => h("div.attr", {}, h("p.which", {}, a.name), h("small", {}, "처음"), h("p", {}, a.was, pic(a.pics[0])), h("small", {}, "지금"), h("p", {}, h("ins", {}, a.now), pic(a.pics[1]))));
  const one = (c, many) => c.was === null ? h("div", {}, h("small", {}, `${c.name} (직접 쓴 글)`), h("p", {}, c.now), attrs(c))
    : [(many || !c.diff.length) && h("p.which", {}, c.name),
      c.diff.length ? [h("small", {}, "처음 글"), h("p", {}, c.diff.filter(([k]) => k !== "+").map(mark("del"))), h("small", {}, "고친 글"), h("p", {}, c.diff.filter(([k]) => k !== "-").map(mark("ins")))]
        : c.now && [h("small", {}, "글은 처음 그대로"), h("p", {}, c.now)], attrs(c)];
  const seen = c => c.view && h("p.view", {}, h("small", {}, "직원 화면에 보일 때"), " ", c.view);
  return d => d.cells ? h("div.cellbox" + (d.proof.length ? "" : ".wide"), {}, h("div", {}, d.cells.map(c => [one(c, d.cells.length > 1), seen(c)].flat())),
    d.proof.length > 0 && h("div", {}, h("small", {}, "매뉴얼 원문"), d.proof.map(r => h("p" + (r.mark ? ".gone" : ""), {}, r.mark && h("small.skip", {}, r.mark), r.n && `${r.n}. `, h("b", {}, r.when ? `「${r.when}」의 일: ` : "(때가 적혀 있지 않음) "), r.text))),
    d.notes.length > 0 && h("ul", {}, d.notes.map(t => h("li", {}, t)))) : null; };
