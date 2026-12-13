// 词脉星图：把 DAG 画成从左到右生长的细线图。同一条脉走同一行，分枝另起一行，融合汇到较深的那一行。

const COL = 120, ROW = 104, PAD_X = 58, PAD_TOP = 46, PAD_BOTTOM = 74;

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const tagClass = (t) => (t === "生" ? "tag-life" : t === "光" || t === "热" ? "tag-warm" : "");

/**
 * @param dag     { nodes, veins }（来自 API）
 * @param opts    { upto: 只画到第几回合; live: { "#1": {total_len,new_len,sig,resonance} }; highlight: 节点 id }
 */
// 第三章：哪几条脉忘了这个词（悬停时的说明）。
function fadedNote(n, upto) {
  const who = Object.entries(n.faded_in || {}).filter(([, t]) => t <= upto).map(([v]) => v);
  if (!who.length) return "";
  return n.faded_turn && n.faded_turn <= upto ? "已从所有记着它的词脉里褪色" : `${who.join("、")} 忘了它，别的脉还记得`;
}

export function renderDag(dag, opts = {}) {
  const upto = opts.upto ?? Infinity;
  const nodes = dag.nodes.filter((n) => n.turn <= upto);
  if (!nodes.length) return `<div class="dag-empty">还没有词。</div>`;
  const byId = new Map(nodes.map((n) => [n.id, n]));

  // 行分配：按诞生顺序；接词沿用父节点所在行，分枝另起一行，融合取较深父节点的行。
  const lane = new Map(), firstChild = new Set();
  let lanes = 0;
  for (const n of nodes) {
    const parents = n.parents.filter((p) => byId.has(p));
    if (!parents.length) { lane.set(n.id, lanes++); continue; }
    if (parents.length === 2) {
      const deep = parents.reduce((a, b) => (byId.get(b).depth > byId.get(a).depth ? b : a));
      lane.set(n.id, lane.get(deep)); parents.forEach((p) => firstChild.add(p));
      continue;
    }
    const p = parents[0];
    if (firstChild.has(p)) lane.set(n.id, lanes++);
    else { lane.set(n.id, lane.get(p)); firstChild.add(p); }
  }
  const maxDepth = Math.max(...nodes.map((n) => n.depth));
  const W = PAD_X * 2 + (maxDepth - 1) * COL + 40, H = PAD_TOP + PAD_BOTTOM + (lanes - 1) * ROW;
  const pos = (n) => ({ x: PAD_X + (n.depth - 1) * COL, y: PAD_TOP + lane.get(n.id) * ROW });

  // 每条脉在此刻的末端与身份。节点属于哪条脉，从事件里读（种子属于 #1）。
  const seed = nodes.find((n) => !n.parents.length);
  const owner = new Map(seed ? [[seed.id, 1]] : []);
  for (const ev of dag.events || []) if (ev.node && ev.vein) owner.set(ev.node, Number(String(ev.vein).replace("#", "")));
  const final = upto === Infinity;
  const role = new Map(), label = new Map(), sig = new Map();
  for (const v of dag.veins) {
    const mine = nodes.filter((n) => owner.get(n.id) === v.label);
    if (!mine.length) continue;
    const tip = mine.reduce((x, y) => (y.turn > x.turn || (y.turn === x.turn && y.id > x.id) ? y : x));
    const c = v.creation;
    const merged = nodes.some((m) => m.parents.length === 2 && m.parents.some((pid) => owner.get(pid) === v.label) && owner.get(m.id) !== v.label);
    if (c && !c.lingering && c.turn <= upto) {
      role.set(tip.id, "solid"); label.set(tip.id, `<tspan class="dag-solid">◆ ${esc(c.display_name)}</tspan>`);
    } else if (merged) {
      continue;
    } else if (c && c.lingering && final) {
      role.set(tip.id, "lingering"); label.set(tip.id, `<tspan class="dag-linger">余景</tspan>`);
    } else if (final && v.status === "scattered") {
      role.set(tip.id, "lingering"); label.set(tip.id, `<tspan class="dag-linger">散词</tspan>`);
    } else {
      const info = opts.live && opts.live["#" + v.label];
      role.set(tip.id, "active");
      const idle = info && info.stall && info.stall.next_to_fade ? ` · 搁置 ${info.stall.count}/${info.stall.limit}` : "";
      label.set(tip.id, `<tspan class="dag-vein">#${v.label}${info ? ` · 全长 ${info.total_len} / 新生 ${info.new_len}${idle}` : ""}</tspan>`);
      if (info) {
        const here = info.active_tags || [], past = (info.relic_tags || []).filter((t) => !here.includes(t));
        sig.set(tip.id, { here: here.join("·") || (past.length ? "本界尚空" : ""), past: past.join("·") });
      }
    }
  }

  let edges = "", dots = "";
  for (const n of nodes) {
    const b = pos(n);
    for (const pid of n.parents) {
      if (!byId.has(pid)) continue;
      const a = pos(byId.get(pid)), dx = (b.x - a.x) * 0.5;
      const kind = n.parents.length === 2 ? " dag-edge-merge" : n.mutation ? " dag-edge-mut" : "";
      edges += `<path class="dag-edge${kind}" d="M${a.x} ${a.y} C${a.x + dx} ${a.y}, ${b.x - dx} ${b.y}, ${b.x} ${b.y}"/>`;
    }
  }
  for (const n of nodes) {
    const { x, y } = pos(n), r = role.get(n.id), isSeed = seed && n.id === seed.id, merge = n.parents.length === 2;
    const cls = ["dag-node", isSeed ? "is-seed" : "", r ? "is-" + r : "", merge ? "is-merge" : "", n.mutation ? "is-mut" : "",
      n.faded_turn && n.faded_turn <= upto ? "is-faded"
        : n.faded_in && Object.values(n.faded_in).some((t) => t <= upto) ? "is-partfaded" : "",
      opts.highlight === n.id ? "is-new" : ""].join(" ");
    const tags = (n.mutation ? `<tspan class="dag-mut">${esc(n.mutation)}</tspan>` : "") +
      n.tags.map((t) => `<tspan class="dag-tag ${tagClass(t)}" dx="3">${esc(t)}</tspan>`).join("");
    dots += `<g class="${cls}" transform="translate(${x} ${y})">` +
      (n.feedback || n.faded_in ? `<title>${esc([n.feedback, fadedNote(n, upto)].filter(Boolean).join("\n"))}</title>` : "") +
      (isSeed ? `<circle r="9" class="dag-ring"/>` : "") +
      (r === "active" ? `<circle r="8" class="dag-halo"/>` : "") +
      (merge ? `<rect x="-4.5" y="-4.5" width="9" height="9" transform="rotate(45)" class="dag-dot"/>` : `<circle r="4" class="dag-dot"/>`) +
      `<text class="dag-word" y="-16">${esc(n.word)}</text>` +
      `<text class="dag-tags" y="21">${isSeed && !n.tags.length ? `<tspan class="dag-seedmark">遗痕之种</tspan>` : tags}</text>` +
      (isSeed ? `<text class="dag-sub dag-seedmark" y="${n.tags.length ? 36 : 36}">永驻种子</text>` : "") +
      (label.has(n.id) ? `<text class="dag-sub" y="${isSeed ? 51 : 36}">${label.get(n.id)}</text>` : "") +
      (sig.has(n.id) && sig.get(n.id).here ? `<text class="dag-sig" y="${isSeed ? 65 : 50}">${esc(sig.get(n.id).here)}</text>` : "") +
      (sig.has(n.id) && sig.get(n.id).past ? `<text class="dag-sig dag-relic" y="${isSeed ? 78 : 63}">遗痕 ${esc(sig.get(n.id).past)}</text>` : "") +
      `</g>`;
  }
  // 不写死宽高：窄了按比例缩小（见 .dag 的样式），再窄才出现横向滚动。
  // 给读屏的文字版：每条脉一行，从种子沿主来路写到末端（融合处写两个来源）。
  const chain = (id) => {
    const n = byId.get(id);
    if (!n) return "";
    if (n.parents.length === 2) return `（${n.parents.map((p) => byId.get(p)?.word || "").join(" 与 ")} 交汇）→ ${n.word}`;
    return n.parents.length ? `${chain(n.parents[0])} → ${n.word}` : n.word;
  };
  const summary = [...role.keys()].map((id) => `${label.has(id) ? label.get(id).replace(/<[^>]+>/g, "").split(" · ")[0] + "：" : ""}${chain(id)}`);
  const aria = "词脉图" + (summary.length ? "。" + summary.join("；") : "");
  return `<svg class="dag" style="max-width:${W}px" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(aria)}">${edges}${dots}</svg>`;
}

/** 瓶谱：哪只瓶子的造物被取种成了下一只瓶子的起点。 */
export function renderLineage(bottles, edges, bottleImage) {
  if (!bottles.length) return "";
  const byId = new Map(bottles.map((b) => [b.world_id, b]));
  const gen = new Map();
  const depth = (b) => {
    if (gen.has(b.world_id)) return gen.get(b.world_id);
    const parent = b.seed_from_world_id && byId.get(b.seed_from_world_id);
    const d = parent ? depth(parent) + 1 : 0;
    gen.set(b.world_id, d); return d;
  };
  bottles.forEach(depth);
  const rows = new Map(), place = new Map();
  const CW = 280, RH = 150, PX = 90, PY = 70;
  // 子代尽量排在亲代同一行
  for (const b of [...bottles].sort((a, c) => gen.get(a.world_id) - gen.get(c.world_id) || a.world_id - c.world_id)) {
    const g = gen.get(b.world_id), used = rows.get(g) || new Set();
    let row = b.seed_from_world_id && place.has(b.seed_from_world_id) ? place.get(b.seed_from_world_id).row : 0;
    while (used.has(row)) row++;
    used.add(row); rows.set(g, used); place.set(b.world_id, { g, row });
  }
  const maxG = Math.max(...[...place.values()].map((p) => p.g)), maxR = Math.max(...[...place.values()].map((p) => p.row));
  const W = PX * 2 + maxG * CW + 120, H = PY * 2 + maxR * RH + 60;
  const xy = (id) => ({ x: PX + place.get(id).g * CW + 40, y: PY + place.get(id).row * RH + 20 });
  let out = "";
  for (const e of edges) {
    if (!place.has(e.from_world_id) || !place.has(e.to_world_id)) continue;
    const a = xy(e.from_world_id), b = xy(e.to_world_id), mx = (a.x + b.x) / 2;
    out += `<path class="lin-edge" d="M${a.x + 34} ${a.y} C${mx} ${a.y}, ${mx} ${b.y}, ${b.x - 34} ${b.y}"/>` +
      `<text class="lin-seed" x="${mx}" y="${(a.y + b.y) / 2 - 9}">${esc(e.creation)}</text>` +
      `<text class="lin-seedsub" x="${mx}" y="${(a.y + b.y) / 2 + 16}">取种</text>`;
  }
  for (const b of bottles) {
    const { x, y } = xy(b.world_id);
    out += `<a href="#/collection/${b.world_id}" class="lin-node"><g transform="translate(${x} ${y})">` +
      `<circle r="31" class="lin-glow"/>` +
      (bottleImage ? `<image href="${bottleImage}" x="-30" y="-34" width="60" height="60"/>` : `<circle r="20" class="lin-dot"/>`) +
      `<text class="lin-name" y="50">《${esc(b.world_name)}》</text>` +
      `<text class="lin-code" y="68">${esc(b.code)} · 种子「${esc(b.seed)}」</text></g></a>`;
  }
  return `<svg class="lineage" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${out}</svg>`;
}
