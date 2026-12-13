// 玻璃生态瓶：瓶内用 Canvas 画随 visual_tags 变化的氛围、剪影地貌与微粒，玻璃瓶素材盖在上面。
// 所有瓶子共用一个动画循环，只画视口里看得见的。

const PALETTES = {
  abyss_indigo:   { top: "#141d4a", bottom: "#34509a", glow: "#a9c0ee", ground: "#0b1130" },
  frost_silver:   { top: "#22305a", bottom: "#6f89b8", glow: "#e3eefb", ground: "#1a2547" },
  ember_ochre:    { top: "#241a30", bottom: "#8a5638", glow: "#f0b074", ground: "#1c1322" },
  phosphor_jade:  { top: "#102636", bottom: "#2c6f68", glow: "#9af0d6", ground: "#0b1c26" },
  parchment_gold: { top: "#221f33", bottom: "#7a6740", glow: "#e2bf84", ground: "#181524" },
  ash_violet:     { top: "#1b1736", bottom: "#584a86", glow: "#c3b6ee", ground: "#130f26" },
  // 第二章 · 时间花园
  ivory_dawn:     { top: "#3b3441", bottom: "#c7b8a2", glow: "#F5EBDD", ground: "#2a2530" },
  rose_dusk:      { top: "#2d2334", bottom: "#a9746f", glow: "#EBBBB1", ground: "#231b28" },
  sage_noon:      { top: "#232b2a", bottom: "#75846d", glow: "#C6D2B8", ground: "#1b2220" },
  apricot_glow:   { top: "#2f2631", bottom: "#ba8766", glow: "#F3C8A8", ground: "#241c24" },
  dusk_blue:      { top: "#1f2739", bottom: "#677a90", glow: "#B6C6D6", ground: "#181d2b" },
  autumn_gold:    { top: "#2b2531", bottom: "#9b7b49", glow: "#E5C086", ground: "#211c22" },
  verdigris:      { top: "#1c2b2d", bottom: "#508179", glow: "#A1D3C6", ground: "#152022" },
  // 第三章 · 遗忘之海（幻海螺钿）
  deep_lacquer:   { top: "#0c2029", bottom: "#1f5566", glow: "#8fc3c4", ground: "#08161d" },
  tide_celadon:   { top: "#142a31", bottom: "#56898E", glow: "#c4e0dc", ground: "#0e1f25" },
  nacre_white:    { top: "#1c2c33", bottom: "#8fa5a6", glow: "#E4E8E4", ground: "#132127" },
  shell_mauve:    { top: "#1a2333", bottom: "#7b6f9c", glow: "#C9B8DF", ground: "#121a27" },
  conch_pink:     { top: "#1e2431", bottom: "#a17f93", glow: "#E9CAD8", ground: "#151b26" },
  old_gold:       { top: "#16262b", bottom: "#8a7d5c", glow: "#D5C19A", ground: "#0f1c20" },
  // 第四章 · 未知万象（创世织锦）
  ancient_crimson: { top: "#2a1418", bottom: "#783E46", glow: "#E8C2A6", ground: "#1c0e11" },
  ochre_brown:     { top: "#2b1a14", bottom: "#AA6650", glow: "#F0C8A0", ground: "#1e120d" },
  aged_gold:       { top: "#2a2016", bottom: "#8f7448", glow: "#E8CF97", ground: "#1c150e" },
  olive_green:     { top: "#1c2018", bottom: "#687356", glow: "#CDD5AA", ground: "#13170f" },
  ivory_silk:      { top: "#2c2620", bottom: "#a8987a", glow: "#F2E6C8", ground: "#1e1914" },
  umber_black:     { top: "#1a1513", bottom: "#453B36", glow: "#C6A471", ground: "#110d0b" },
};
const MOTES = {
  spores:     { rate: 0.018, dir: 1,  color: "#9af0d6" },
  snow_frost: { rate: 0.03,  dir: -1, color: "#e6ecf5", size: 0.9 },
  embers:     { rate: 0.05,  dir: 1,  color: "#f0b074", flicker: 5 },
  petals:     { rate: 0.026, dir: -1, color: "#EBBBB1", shape: "petal" },
  pollen:     { rate: 0.012, dir: 1,  color: "#EBCB8E", size: 0.7, flicker: 2 },
  seeds:      { rate: 0.016, dir: -1, color: "#F5EBDD", shape: "seed", wind: 0.03, size: 0.8 },
  leaves:     { rate: 0.03,  dir: -1, color: "#D5A869", shape: "leaf" },
  bubbles:    { rate: 0.034, dir: 1,  color: "#E4E8E4", shape: "ring", size: 1.6 },
  foam:       { rate: 0.008, dir: 1,  color: "#E4E8E4", size: 0.8, wind: 0.02 },
  plankton:   { rate: 0.01,  dir: 1,  color: "#C9B8DF", size: 0.7, flicker: 3 },
  silt:       { rate: 0.014, dir: -1, color: "#D5C19A", size: 0.6 },
  gold_threads: { rate: 0.012, dir: 1, color: "#C6A471", shape: "thread", wind: 0.015 },
  star_motes:   { rate: 0.006, dir: 1, color: "#F2E6C8", shape: "star", flicker: 2.5, size: 1.4 },
};
const SPEED = { still: 0.3, drifting: 0.65, pulsing: 0.55, swirling: 0.85 };
export const DEFAULT_VISUAL = { palette: "abyss_indigo", terrain: "void", particle: "none", atmosphere: "still" };

function mulberry(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const rgba = (hex, a) => {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
};

// 每只瓶子的窗口：画布坐标里的椭圆（和样式表里的遮罩一致）。底景图按它铺满。
const WINDOWS = {
  "": { cx: 0.495, cy: 0.61, rx: 0.385, ry: 0.305 },
  garden_of_time: { cx: 0.495, cy: 0.61, rx: 0.395, ry: 0.32 },
  unwritten_cosmos: { cx: 0.495, cy: 0.61, rx: 0.365, ry: 0.325 },
};
// 用到哪张底景才载哪张；载失败的过一会儿可以重试，不会一直记着坏图。
const IMAGES = new Map();
function image(url) {
  if (!url) return null;
  if (!IMAGES.has(url)) {
    const im = new Image(); im.decoding = "async";
    im.onload = () => { for (const j of jars) j.dirty = true; };
    im.onerror = () => setTimeout(() => IMAGES.delete(url), 5000);
    im.src = url; IMAGES.set(url, im);
  }
  const im = IMAGES.get(url);
  return im.complete && im.naturalWidth ? im : null;
}
const FADE = 1.4;                        // 换底景时交叉淡入淡出的秒数
// 用户要求减少动效：不放微粒飘动、呼吸、淡入淡出和生长动画，画面只在内容变化时重画一次。
const REDUCED = typeof matchMedia === "function" ? matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };

const jars = new Set();
let looping = false;
function loop(now) {
  if (!jars.size) { looping = false; return; }
  for (const jar of jars) {
    if (!jar.visible) continue;
    if (REDUCED.matches) { if (jar.dirty) { jar.draw(0); jar.dirty = false; } }
    else if (now - jar.last > 40) { jar.draw(now / 1000); jar.last = now; }
  }
  requestAnimationFrame(loop);
}

export class Jar {
  constructor(host, { bottle = "/assets/bottle.png", seed = 1, variant = "", plates = null, story = false } = {}) {
    this.host = host;
    this.seed = seed;
    this.plates = plates && Object.keys(plates).length ? plates : null;    // {地貌: 图片地址, default: 地址}
    this.window = WINDOWS[variant] || WINDOWS[""];
    this.plate = null; this.prevPlate = null; this.fadeFrom = 0;
    this.story = null; this.anims = [];
    this.visual = { ...DEFAULT_VISUAL };
    this.last = 0;
    this.visible = true;
    this.dirty = true;
    host.className = "jar-host jar" + (variant ? " jar-" + variant : "");
    host.innerHTML = `<canvas class="jar-scene" width="520" height="520"></canvas>` +
      `<img class="jar-glass" src="${bottle}" alt="" draggable="false">`;
    this.canvas = host.querySelector("canvas");
    if (this.plates || story) {          // 画的是一张照片级的图、或要写小签上的字：画布按显示尺寸给足像素，免得发糊
      const px = Math.round((host.clientWidth || 360) * (window.devicePixelRatio || 1));
      this.canvas.width = this.canvas.height = Math.max(520, Math.min(1400, px));
    }
    this.ctx = this.canvas.getContext("2d");
    this.build();
    this.observer = new IntersectionObserver((es) => { this.visible = es[0].isIntersecting; this.dirty = true; });
    this.observer.observe(host);
    jars.add(this);
    if (!looping) { looping = true; requestAnimationFrame(loop); }
    this.draw(0);
  }

  setVisual(v) {
    const next = { ...DEFAULT_VISUAL, ...(v || {}) };
    if (JSON.stringify(next) === JSON.stringify(this.visual)) return;
    this.visual = next;
    this.build();
    this.dirty = true;
    if (this.plates || REDUCED.matches) return;              // 底景模式自己做交叉淡入淡出
    this.canvas.classList.remove("jar-fade");
    void this.canvas.offsetWidth;          // 重新触发淡入
    this.canvas.classList.add("jar-fade");
  }

  destroy() { jars.delete(this); this.observer.disconnect(); }

  build() {
    const rnd = mulberry(this.seed * 7919 + 13);
    this.ridge = Array.from({ length: 13 }, () => rnd());
    this.shapes = Array.from({ length: 9 }, () => ({ x: rnd(), h: rnd(), w: rnd(), k: rnd() }));
    const count = { spores: 26, snow_frost: 42, embers: 18, ripples: 4, echo_rings: 3, petals: 16, pollen: 30, seeds: 12, leaves: 12, bubbles: 16, foam: 24, plankton: 34, silt: 30, gold_threads: 14, star_motes: 22, none: 0 }[this.visual.particle] || 0;
    this.particles = Array.from({ length: count }, (_, i) => ({ x: rnd(), y: rnd(), r: rnd(), p: rnd(), i }));
  }

  draw(t) {
    const { ctx } = this, S = this.canvas.width, v = this.visual;
    const pal = PALETTES[v.palette] || PALETTES.abyss_indigo;
    const sp = SPEED[v.atmosphere] || 0.4;
    const pulse = v.atmosphere === "pulsing" ? 0.5 + 0.5 * Math.sin(t * 0.9) : 0.5;
    const X = (u) => (0.1 + 0.8 * u) * S, ground = 0.8 * S;

    if (this.plates && this.drawPlate(t, S)) {
      this.motes(t, S, X, ground, pal, sp, v);
      this.drawStory(t, S);
      return;
    }
    const bg = ctx.createLinearGradient(0, 0.28 * S, 0, 0.94 * S);
    bg.addColorStop(0, pal.top); bg.addColorStop(1, pal.bottom);
    ctx.fillStyle = bg; ctx.fillRect(0, 0, S, S);
    const glow = ctx.createRadialGradient(0.5 * S, 0.77 * S, 0, 0.5 * S, 0.77 * S, 0.4 * S);
    glow.addColorStop(0, rgba(pal.glow, 0.46 + 0.2 * pulse)); glow.addColorStop(0.55, rgba(pal.glow, 0.14 + 0.07 * pulse));
    glow.addColorStop(1, rgba(pal.glow, 0));
    ctx.fillStyle = glow; ctx.fillRect(0, 0, S, S);
    const sky = ctx.createRadialGradient(0.42 * S, 0.44 * S, 0, 0.42 * S, 0.44 * S, 0.22 * S);
    sky.addColorStop(0, rgba(pal.glow, 0.1)); sky.addColorStop(1, rgba(pal.glow, 0));
    ctx.fillStyle = sky; ctx.fillRect(0, 0, S, S);

    this.terrain(t, S, X, ground, pal, sp);
    this.motes(t, S, X, ground, pal, sp, v);
    this.drawStory(t, S);
  }

  // ---------------------------------------------------------------- 这一局长出来的东西
  // story: { nodes, veins, law, upto }，nodes/veins 来自 /api 的 dag。animate 为真时，和上一次相比新出现的东西会放一段小动画。
  setStory(story, { animate = false } = {}) {
    this.dirty = true;
    if (!story) { this.story = null; return; }
    const upto = story.upto ?? Infinity;
    const nodes = story.nodes.filter((n) => n.turn <= upto);
    const law = story.law && story.law.turn <= upto ? story.law : null;
    const tags = (story.veins || []).filter((v) => v.creation && !v.creation.lingering && v.creation.turn <= upto)
      .map((v) => ({ tip: v.tip, name: v.creation.display_name, codex: v.creation.discovery === "codex", turn: v.creation.turn }));
    const fadedIds = new Set(nodes.filter((n) => n.faded_turn && n.faded_turn <= upto).map((n) => n.id));
    const prev = this.story;
    this.story = { nodes, law, tags, faded: fadedIds, pos: this.layout(nodes) };
    if (!animate || !prev || REDUCED.matches) return;
    const now = performance.now() / 1000, had = new Set(prev.nodes.map((n) => n.id));
    let delay = 0;
    for (const n of nodes) {
      if (had.has(n.id)) continue;
      const kind = n.parents.length === 2 ? "merge" : n.mutation ? "mutation" : "grow";
      this.anims.push({ kind, node: n.id, word: n.word, start: now + delay, dur: kind === "grow" ? 1.8 : 2 });
      delay += 0.5;
    }
    for (const id of fadedIds) if (!prev.faded.has(id)) {
      const n = nodes.find((x) => x.id === id);
      this.anims.push({ kind: "fade", node: id, word: n ? n.word : "", start: now + delay, dur: 2.4 });
    }
    const hadTag = new Set(prev.tags.map((t) => t.tip));
    for (const t of this.story.tags) if (!hadTag.has(t.tip)) this.anims.push({ kind: "tag", node: t.tip, start: now + delay + 0.3, dur: 1 });
    if (law && !prev.law) this.anims.push({ kind: "law", text: law.text, start: now + delay + 0.6, dur: 5 });
  }

  // 词脉在瓶里的位置：和词脉图同一套分行法，按深度从左往右、按行从上往下，排进窗口中上部。
  layout(nodes) {
    const byId = new Map(nodes.map((n) => [n.id, n])), lane = new Map(), first = new Set();
    let lanes = 0;
    for (const n of nodes) {
      const ps = n.parents.filter((p) => byId.has(p));
      if (!ps.length) { lane.set(n.id, lanes++); continue; }
      if (ps.length === 2) {
        const deep = ps.reduce((a, b) => (byId.get(b).depth > byId.get(a).depth ? b : a));
        lane.set(n.id, lane.get(deep)); ps.forEach((p) => first.add(p)); continue;
      }
      const p = ps[0];
      if (first.has(p)) lane.set(n.id, lanes++); else { lane.set(n.id, lane.get(p)); first.add(p); }
    }
    const maxDepth = Math.max(1, ...nodes.map((n) => n.depth)), w = this.window;
    const x0 = w.cx - w.rx * 0.6, x1 = w.cx + w.rx * 0.6, y0 = w.cy - w.ry * 0.55, y1 = w.cy + w.ry * 0.2;
    const pos = new Map();
    for (const n of nodes) {
      const u = maxDepth === 1 ? 0.5 : (n.depth - 1) / (maxDepth - 1);
      const v = lanes <= 1 ? 0.35 : lane.get(n.id) / (lanes - 1);
      pos.set(n.id, { x: x0 + u * (x1 - x0), y: y0 + v * (y1 - y0) });
    }
    return pos;
  }

  drawStory(t, S) {
    const st = this.story;
    if (!st || !st.nodes.length) return;
    const { ctx } = this, now = performance.now() / 1000;
    this.anims = this.anims.filter((a) => now < a.start + a.dur);
    const pending = new Map();                       // 还在半路上的新词：它和它的线先别画全
    for (const a of this.anims) if ((a.kind === "grow" || a.kind === "merge" || a.kind === "mutation") && now < a.start + a.dur * 0.6)
      pending.set(a.node, now < a.start ? 0 : (now - a.start) / (a.dur * 0.6));
    const P = (id) => { const p = st.pos.get(id); return { x: p.x * S, y: p.y * S }; };
    const LIGHT = "255,243,214", GOLD = "232,196,120";
    let shake = 0;
    for (const a of this.anims) if (a.kind === "law" && now >= a.start && now < a.start + 0.5) shake = (1 - (now - a.start) / 0.5) * S * 0.006;
    ctx.save();
    if (shake) ctx.translate((Math.random() - 0.5) * shake, (Math.random() - 0.5) * shake);
    // 线
    ctx.lineCap = "round";
    for (const n of st.nodes) {
      if (pending.has(n.id) && pending.get(n.id) < 0.75) continue;
      const b = P(n.id), dim = st.faded.has(n.id);
      for (const pid of n.parents) {
        if (!st.pos.has(pid)) continue;
        const a = P(pid), dx = (b.x - a.x) * 0.5, gone = dim || st.faded.has(pid);
        ctx.setLineDash(gone ? [S * 0.006, S * 0.008] : []);
        for (const [width, alpha] of [[S * 0.014, 0.1], [S * 0.004, gone ? 0.25 : 0.7]]) {
          ctx.strokeStyle = `rgba(${LIGHT},${alpha})`; ctx.lineWidth = width;
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.bezierCurveTo(a.x + dx, a.y, b.x - dx, b.y, b.x, b.y); ctx.stroke();
        }
      }
    }
    ctx.setLineDash([]);
    // 点
    const tagged = new Set(st.tags.map((x) => x.tip));
    for (const n of st.nodes) {
      if (pending.has(n.id) && pending.get(n.id) < 0.75) continue;
      const { x, y } = P(n.id), dim = st.faded.has(n.id), gold = tagged.has(n.id), seed = !n.parents.length;
      const r = S * (seed ? 0.011 : gold ? 0.01 : 0.0065);
      const halo = ctx.createRadialGradient(x, y, 0, x, y, r * 4);
      halo.addColorStop(0, `rgba(${gold ? GOLD : LIGHT},${dim ? 0.08 : 0.32 + 0.08 * Math.sin(t * 1.3 + n.id)})`);
      halo.addColorStop(1, `rgba(${LIGHT},0)`);
      ctx.fillStyle = halo; ctx.fillRect(x - r * 4, y - r * 4, r * 8, r * 8);
      ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
      if (dim) { ctx.strokeStyle = `rgba(${LIGHT},0.35)`; ctx.lineWidth = S * 0.002; ctx.stroke(); }
      else { ctx.fillStyle = `rgba(${gold ? GOLD : LIGHT},0.95)`; ctx.fill(); }
    }
    // 造物小签：从末端垂下一根细线，挂一枚小签
    const font = (k) => `${Math.round(S * k)}px "Noto Serif SC","Source Han Serif SC","Noto Serif CJK SC","Songti SC","STSong",` +
      `"SimSun","PingFang SC","Microsoft YaHei","Noto Sans CJK SC",serif`;
    for (const tg of st.tags) {
      if (!st.pos.has(tg.tip)) continue;
      const anim = this.anims.find((a) => a.kind === "tag" && a.node === tg.tip);
      const k = anim ? Math.max(0, Math.min(1, (now - anim.start) / anim.dur)) : 1;
      if (k <= 0) continue;
      const { x, y } = P(tg.tip), name = tg.name.length > 6 ? tg.name.slice(0, 5) + "…" : tg.name;
      ctx.font = font(0.034);
      const tw = ctx.measureText((tg.codex ? "✦ " : "") + name).width, pw = tw + S * 0.03, ph = S * 0.05;
      const drop = S * 0.05 + (1 - k) * -S * 0.03, ty = y + drop;
      const win = this.window, lo = (win.cx - win.rx * 0.72) * S + pw / 2, hi = (win.cx + win.rx * 0.72) * S - pw / 2;
      const cx = Math.max(lo, Math.min(hi, x));          // 小签别伸出瓶壁
      ctx.globalAlpha = k;
      ctx.strokeStyle = `rgba(${GOLD},0.6)`; ctx.lineWidth = S * 0.0025;
      ctx.beginPath(); ctx.moveTo(x, y + S * 0.01); ctx.lineTo(x, ty); ctx.stroke();
      ctx.fillStyle = tg.codex ? "rgba(58,40,22,0.88)" : "rgba(30,24,20,0.78)";
      ctx.strokeStyle = tg.codex ? `rgba(${GOLD},0.95)` : `rgba(${LIGHT},0.45)`;
      ctx.beginPath(); ctx.rect(cx - pw / 2, ty, pw, ph); ctx.fill(); ctx.stroke();
      ctx.fillStyle = tg.codex ? `rgb(${GOLD})` : `rgb(${LIGHT})`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText((tg.codex ? "✦ " : "") + name, cx, ty + ph / 2 + S * 0.002);
      ctx.globalAlpha = 1;
    }
    // 动画
    const w = this.window, mouth = { x: w.cx * S, y: (w.cy - w.ry * 0.98) * S };
    for (const a of this.anims) {
      if (now < a.start) continue;
      const k = (now - a.start) / a.dur, ease = (x) => 1 - Math.pow(1 - x, 3);
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      if (a.kind === "law") {                       // 立律：整瓶亮一下，法则那句话在瓶里浮现几秒
        const flash = Math.max(0, 1 - (now - a.start) / 1.2);
        if (flash) {
          const g = ctx.createRadialGradient(w.cx * S, w.cy * S, 0, w.cx * S, w.cy * S, w.rx * S);
          g.addColorStop(0, `rgba(${LIGHT},${0.55 * flash})`); g.addColorStop(1, `rgba(${LIGHT},0)`);
          ctx.fillStyle = g; ctx.fillRect(0, 0, S, S);
        }
        const alpha = Math.min(1, k / 0.15, (1 - k) / 0.25);
        const half = a.text.search(/[，,；;]/) > 0 ? a.text.search(/[，,；;]/) + 1 : Math.ceil(a.text.length / 2);
        const lines = a.text.length > 11 ? [a.text.slice(0, half).replace(/[，,；;]$/, ""), a.text.slice(half)] : [a.text];
        ctx.font = font(0.042);
        const lh = S * 0.06, top = w.cy * S - (lines.length - 1) * lh / 2 - S * 0.04;
        ctx.fillStyle = `rgba(20,14,10,${0.55 * alpha})`;
        ctx.fillRect(w.cx * S - w.rx * S * 0.85, top - lh * 0.7, w.rx * S * 1.7, lh * (lines.length + 0.4));
        ctx.fillStyle = `rgba(${GOLD},${alpha})`;
        lines.forEach((ln, i) => ctx.fillText(ln, w.cx * S, top + i * lh));
        continue;
      }
      if (!st.pos.has(a.node)) continue;
      const p = P(a.node);
      if (a.kind === "grow" || a.kind === "mutation") {   // 新词：字从瓶口落下来，到位后化成光点
        const fall = Math.min(1, k / 0.6), x = mouth.x + (p.x - mouth.x) * ease(fall), y = mouth.y + (p.y - mouth.y) * ease(fall);
        const alpha = k < 0.6 ? Math.min(1, k / 0.12) : Math.max(0, 1 - (k - 0.6) / 0.4);
        ctx.font = font(0.05); ctx.fillStyle = `rgba(${a.kind === "mutation" ? GOLD : LIGHT},${alpha})`;
        ctx.fillText(a.word, x, y - S * 0.03 * (k < 0.6 ? 1 : 1 + (k - 0.6)));
        if (k > 0.55) this.ring(p, S, (k - 0.55) / 0.45, a.kind === "mutation" ? 3 : 1, a.kind === "mutation" ? GOLD : LIGHT);
      } else if (a.kind === "merge") {              // 融合：两缕光沿着线汇到一处，闪一下
        const n = st.nodes.find((x) => x.id === a.node), go = Math.min(1, k / 0.6);
        for (const pid of (n ? n.parents : [])) {
          if (!st.pos.has(pid)) continue;
          const q = P(pid), x = q.x + (p.x - q.x) * ease(go), y = q.y + (p.y - q.y) * ease(go);
          const g = ctx.createRadialGradient(x, y, 0, x, y, S * 0.03);
          g.addColorStop(0, `rgba(${LIGHT},${1 - k * 0.6})`); g.addColorStop(1, `rgba(${LIGHT},0)`);
          ctx.fillStyle = g; ctx.fillRect(x - S * 0.03, y - S * 0.03, S * 0.06, S * 0.06);
        }
        if (k > 0.55) {
          this.ring(p, S, (k - 0.55) / 0.45, 2, GOLD);
          ctx.font = font(0.05); ctx.fillStyle = `rgba(${GOLD},${Math.max(0, 1 - (k - 0.55) / 0.45)})`;
          ctx.fillText(a.word, p.x, p.y - S * 0.045);
        }
      } else if (a.kind === "fade") {              // 褪色：那个字慢慢淡掉、往上散
        ctx.font = font(0.045); ctx.fillStyle = `rgba(${LIGHT},${0.9 * (1 - k)})`;
        ctx.fillText(a.word, p.x, p.y - S * (0.03 + 0.05 * k));
      }
    }
    ctx.restore();
  }

  ring(p, S, k, count, color) {
    for (let i = 0; i < count; i++) {
      const kk = k - i * 0.18;
      if (kk <= 0 || kk >= 1) continue;
      this.ctx.strokeStyle = `rgba(${color},${0.7 * (1 - kk)})`; this.ctx.lineWidth = S * 0.003;
      this.ctx.beginPath(); this.ctx.arc(p.x, p.y, S * (0.012 + 0.06 * kk), 0, Math.PI * 2); this.ctx.stroke();
    }
  }

  plateUrl() {
    return this.plates[this.visual.terrain] || this.plates.default;
  }

  // 底景：铺满窗口的那张图，不罩白、不调灰；换地貌时旧图淡出、新图淡入。图还没载好就退回程序画的景。
  // 新图还没载好时，接着画旧图，等新图到了再淡过去。
  drawPlate(t, S) {
    const url = this.plateUrl();
    if (url !== this.plate && image(url)) {
      this.prevPlate = this.plate && image(this.plate) ? this.plate : null;
      this.plate = url; this.fadeFrom = t;
    }
    const now = image(this.plate);
    if (!now) return false;
    const { ctx } = this, w = this.window;
    const side = 2.08 * Math.max(w.rx, w.ry) * S, x = w.cx * S - side / 2, y = w.cy * S - side / 2;
    const k = this.prevPlate && !REDUCED.matches ? Math.min(1, (t - this.fadeFrom) / FADE) : 1;
    ctx.fillStyle = "#000"; ctx.fillRect(0, 0, S, S);
    if (k < 1) { ctx.globalAlpha = 1; ctx.drawImage(image(this.prevPlate), x, y, side, side); }
    else this.prevPlate = null;
    ctx.globalAlpha = k; ctx.drawImage(now, x, y, side, side); ctx.globalAlpha = 1;
    return true;
  }

  terrain(t, S, X, ground, pal, sp) {
    const { ctx } = this, kind = this.visual.terrain;
    ctx.fillStyle = pal.ground; ctx.strokeStyle = rgba(pal.glow, 0.28); ctx.lineWidth = 1;
    if (kind === "tundra_rock") {
      for (const [lift, alpha] of [[0.07, 0.55], [0.03, 1]]) {
        ctx.globalAlpha = alpha; ctx.beginPath(); ctx.moveTo(X(0), S);
        this.ridge.forEach((h, i) => ctx.lineTo(X(i / 12), ground - (lift + h * 0.07 * (i % 2 ? 1 : 0.4)) * S));
        ctx.lineTo(X(1), S); ctx.fill();
      }
      ctx.globalAlpha = 1;
    } else if (kind === "abyss_water") {
      ctx.fillStyle = rgba(pal.ground, 0.75); ctx.fillRect(0, ground, S, S);
      for (let k = 0; k < 5; k++) {
        ctx.strokeStyle = rgba(pal.glow, 0.52 - k * 0.08); ctx.lineWidth = 1.3; ctx.beginPath();
        for (let u = 0; u <= 1.001; u += 0.02) {
          const y = ground - 0.045 * S + k * 0.034 * S + Math.sin(u * 9 + t * sp * 1.4 + k * 1.7) * 0.006 * S;
          u === 0 ? ctx.moveTo(X(u), y) : ctx.lineTo(X(u), y);
        }
        ctx.stroke();
      }
    } else if (kind === "cavern_crystal") {
      ctx.fillRect(0, ground + 0.02 * S, S, S);
      for (const s of this.shapes) {
        const x = X(0.08 + s.x * 0.84), h = (0.06 + s.h * 0.15) * S, w = (0.012 + s.w * 0.02) * S, lean = (s.k - 0.5) * 0.05 * S;
        ctx.beginPath(); ctx.moveTo(x - w, ground + 0.03 * S); ctx.lineTo(x + lean, ground + 0.03 * S - h);
        ctx.lineTo(x + w, ground + 0.03 * S); ctx.closePath();
        ctx.fillStyle = rgba(pal.glow, 0.1 + s.k * 0.12); ctx.fill(); ctx.stroke();
      }
    } else if (kind === "glow_grove") {
      ctx.fillRect(0, ground + 0.03 * S, S, S);
      for (const s of this.shapes.slice(0, 7)) {
        const x = X(0.1 + s.x * 0.8), h = (0.08 + s.h * 0.13) * S, r = (0.03 + s.w * 0.04) * S;
        const base = ground + 0.03 * S, cy = base - h;
        ctx.fillStyle = pal.ground;
        ctx.beginPath(); ctx.moveTo(x - 2.4, base); ctx.lineTo(x - 0.8, cy); ctx.lineTo(x + 0.8, cy); ctx.lineTo(x + 2.4, base); ctx.fill();
        for (const [ox, oy, k] of [[0, 0, 1], [-0.6, 0.35, 0.7], [0.62, 0.3, 0.75], [0.1, -0.45, 0.6]]) {
          ctx.beginPath(); ctx.ellipse(x + ox * r, cy + oy * r, r * k, r * k * 0.7, 0, 0, Math.PI * 2); ctx.fill();
        }
        const halo = ctx.createRadialGradient(x, cy, 0, x, cy, r * 1.5);
        halo.addColorStop(0, rgba(pal.glow, 0.26 + 0.1 * Math.sin(t * sp + s.k * 6))); halo.addColorStop(1, rgba(pal.glow, 0));
        ctx.fillStyle = halo; ctx.fillRect(x - r * 1.6, cy - r * 1.6, r * 3.2, r * 3.2);
      }
    } else if (kind === "ruin_spire") {
      ctx.fillRect(0, ground + 0.03 * S, S, S);
      for (const s of this.shapes.slice(0, 5)) {
        const x = X(0.12 + s.x * 0.76), h = (0.1 + s.h * 0.2) * S, w = (0.012 + s.w * 0.014) * S;
        ctx.beginPath(); ctx.moveTo(x - w, ground + 0.03 * S); ctx.lineTo(x - w * 0.45, ground + 0.03 * S - h);
        ctx.lineTo(x + w * 0.45, ground + 0.03 * S - h); ctx.lineTo(x + w, ground + 0.03 * S); ctx.closePath();
        ctx.fillStyle = pal.ground; ctx.fill(); ctx.stroke();
      }
    } else if (kind === "flower_bed") {          // 花圃：细茎上顶着一点一点的花
      const base = ground + 0.03 * S;
      ctx.fillRect(0, base, S, S);
      for (const s of this.shapes) {
        const x = X(0.08 + s.x * 0.84), h = (0.04 + s.h * 0.1) * S, sway = Math.sin(t * sp * 0.8 + s.k * 6) * 0.006 * S;
        ctx.strokeStyle = rgba(pal.ground, 0.95); ctx.lineWidth = 1.4;
        ctx.beginPath(); ctx.moveTo(x, base); ctx.quadraticCurveTo(x + sway, base - h * 0.5, x + sway * 2, base - h); ctx.stroke();
        ctx.fillStyle = rgba(pal.glow, 0.55 + 0.25 * s.k);
        ctx.beginPath(); ctx.arc(x + sway * 2, base - h, (0.008 + s.w * 0.01) * S, 0, Math.PI * 2); ctx.fill();
      }
    } else if (kind === "time_court") {          // 时序庭院：一排廊柱与拱，当中一面慢慢走的日晷
      const base = ground + 0.03 * S, h = 0.17 * S;
      ctx.fillRect(0, base, S, S);
      for (let i = 0; i < 4; i++) {
        ctx.fillStyle = pal.ground; ctx.fillRect(X(0.2 + i * 0.2) - 0.008 * S, base - h, 0.016 * S, h);
        if (i < 3) {
          ctx.strokeStyle = rgba(pal.ground, 0.95); ctx.lineWidth = 2;
          ctx.beginPath(); ctx.arc(X(0.3 + i * 0.2), base - h, 0.08 * S, Math.PI, 0); ctx.stroke();
        }
      }
      const cx = 0.5 * S, cy = base - 0.3 * S, r = 0.034 * S, ang = t * sp * 0.25;
      ctx.strokeStyle = rgba(pal.glow, 0.6); ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(ang) * r * 0.85, cy + Math.sin(ang) * r * 0.85); ctx.stroke();
    } else if (kind === "wither_field") {        // 枯荣之地：枯枝之间，隔一株有一株还开着
      const base = ground + 0.03 * S;
      ctx.fillRect(0, base, S, S);
      this.shapes.slice(0, 6).forEach((s, i) => {
        const x = X(0.12 + s.x * 0.76), h = (0.07 + s.h * 0.1) * S;
        ctx.strokeStyle = rgba(pal.ground, 0.95); ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(x, base); ctx.lineTo(x, base - h);
        ctx.moveTo(x, base - h * 0.55); ctx.lineTo(x - h * 0.3, base - h * 0.85);
        ctx.moveTo(x, base - h * 0.7); ctx.lineTo(x + h * 0.28, base - h); ctx.stroke();
        if (i % 2) {
          ctx.fillStyle = rgba(pal.glow, 0.6);
          for (const [dx, dy] of [[0, 1], [-0.3, 0.85], [0.28, 1]]) { ctx.beginPath(); ctx.arc(x + dx * h, base - dy * h, 0.007 * S, 0, Math.PI * 2); ctx.fill(); }
        }
      });
    } else if (kind === "amber_crystal") {       // 凝时晶境：一粒粒琥珀，里头封着一点亮
      const base = ground + 0.03 * S;
      ctx.fillRect(0, base, S, S);
      for (const s of this.shapes.slice(0, 6)) {
        const x = X(0.12 + s.x * 0.76), r = (0.022 + s.w * 0.03) * S, y = base - r * 1.15;
        ctx.beginPath(); ctx.ellipse(x, y, r * 0.78, r * 1.15, 0, 0, Math.PI * 2);
        ctx.fillStyle = rgba(pal.glow, 0.16 + s.k * 0.14); ctx.fill();
        ctx.strokeStyle = rgba(pal.glow, 0.5); ctx.lineWidth = 1; ctx.stroke();
        ctx.fillStyle = rgba(pal.glow, 0.75); ctx.beginPath(); ctx.arc(x - r * 0.15, y + r * 0.1, r * 0.14, 0, Math.PI * 2); ctx.fill();
      }
    } else if (kind === "year_stream") {         // 流年水域：一道斜斜流过的水
      ctx.fillStyle = rgba(pal.ground, 0.7); ctx.fillRect(0, ground + 0.05 * S, S, S);
      for (let k = 0; k < 4; k++) {
        ctx.strokeStyle = rgba(pal.glow, 0.5 - k * 0.09); ctx.lineWidth = 1.3; ctx.beginPath();
        for (let u = 0; u <= 1.001; u += 0.02) {
          const y = ground - 0.1 * S + u * 0.12 * S + k * 0.022 * S + Math.sin(u * 7 - t * sp * 1.2 + k) * 0.012 * S;
          u === 0 ? ctx.moveTo(X(u), y) : ctx.lineTo(X(u), y);
        }
        ctx.stroke();
      }
    } else if (kind === "era_town") {            // 岁月城邑：高高低低的屋顶，窗里各亮各的
      const base = ground + 0.03 * S;
      ctx.fillRect(0, base, S, S);
      this.shapes.slice(0, 7).forEach((s, i) => {
        const x = X(0.1 + i * 0.125), w = 0.045 * S, h = (0.04 + s.h * 0.09) * S;
        ctx.fillStyle = pal.ground; ctx.fillRect(x - w / 2, base - h, w, h);
        ctx.beginPath(); ctx.moveTo(x - w * 0.62, base - h); ctx.lineTo(x, base - h - w * 0.5); ctx.lineTo(x + w * 0.62, base - h); ctx.fill();
        ctx.fillStyle = rgba(pal.glow, 0.5 + 0.3 * Math.sin(t * sp * 0.6 + s.k * 6)); ctx.fillRect(x - 1.5, base - h * 0.6, 3, 3);
      });
    } else if (kind === "open_sea") {            // 无岸海面：几道很长的浪线，一直铺到看不见
      ctx.fillStyle = rgba(pal.ground, 0.6); ctx.fillRect(0, ground - 0.06 * S, S, S);
      for (let k = 0; k < 6; k++) {
        ctx.strokeStyle = rgba(pal.glow, 0.5 - k * 0.07); ctx.lineWidth = 1.2; ctx.beginPath();
        for (let u = 0; u <= 1.001; u += 0.02) {
          const y = ground - 0.1 * S + k * 0.03 * S + Math.sin(u * (5 + k) + t * sp * 1.1 + k * 2.1) * (0.004 + k * 0.0012) * S;
          u === 0 ? ctx.moveTo(X(u), y) : ctx.lineTo(X(u), y);
        }
        ctx.stroke();
      }
    } else if (kind === "reef_garden") {         // 珊瑚礁林：一丛一丛分叉的枝
      const base = ground + 0.03 * S;
      ctx.fillRect(0, base, S, S);
      const twig = (x, y, len, ang, depth, k) => {
        const x2 = x + Math.sin(ang) * len, y2 = y - Math.cos(ang) * len;
        ctx.lineWidth = 0.8 + depth * 0.7; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x2, y2); ctx.stroke();
        if (!depth) { ctx.beginPath(); ctx.arc(x2, y2, 1.6, 0, Math.PI * 2); ctx.fill(); return; }
        twig(x2, y2, len * 0.68, ang - 0.42 - k * 0.2, depth - 1, k); twig(x2, y2, len * 0.68, ang + 0.36 + k * 0.25, depth - 1, k);
      };
      for (const s of this.shapes.slice(0, 6)) {
        ctx.strokeStyle = rgba(pal.glow, 0.42 + s.k * 0.3); ctx.fillStyle = rgba(pal.glow, 0.75);
        twig(X(0.12 + s.x * 0.76), base, (0.035 + s.h * 0.04) * S, (s.w - 0.5) * 0.3 + Math.sin(t * sp * 0.5 + s.k * 6) * 0.03, 3, s.k);
      }
    } else if (kind === "sunken_ruin") {         // 沉没遗迹：几根歪倒的碑与柱，字已经看不清
      const base = ground + 0.03 * S;
      ctx.fillRect(0, base, S, S);
      for (const s of this.shapes.slice(0, 5)) {
        const x = X(0.14 + s.x * 0.72), h = (0.09 + s.h * 0.15) * S, w = (0.02 + s.w * 0.014) * S;
        ctx.save(); ctx.translate(x, base); ctx.rotate((s.k - 0.5) * 0.5);
        ctx.fillStyle = pal.ground; ctx.fillRect(-w, -h, w * 2, h);
        ctx.strokeStyle = rgba(pal.glow, 0.3); ctx.lineWidth = 1; ctx.strokeRect(-w, -h, w * 2, h);
        ctx.strokeStyle = rgba(pal.glow, 0.14);
        for (let i = 1; i < 4; i++) { ctx.beginPath(); ctx.moveTo(-w * 0.55, -h * (0.25 + i * 0.17)); ctx.lineTo(w * (0.1 + s.w * 0.4), -h * (0.25 + i * 0.17)); ctx.stroke(); }
        ctx.restore();
      }
    } else if (kind === "tide_flat") {           // 潮间滩涂：平平的一片，水一层一层退下去留下的线
      ctx.fillStyle = rgba(pal.ground, 0.85); ctx.fillRect(0, ground, S, S);
      for (let k = 0; k < 5; k++) {
        const reach = 0.5 + 0.5 * Math.sin(t * sp * 0.35 + k * 0.9);
        ctx.strokeStyle = rgba(pal.glow, 0.16 + 0.3 * reach * (1 - k * 0.15)); ctx.lineWidth = 1; ctx.beginPath();
        for (let u = 0; u <= 1.001; u += 0.025) {
          const y = ground + 0.012 * S + k * 0.02 * S + Math.sin(u * 14 + k * 3) * 0.003 * S;
          u === 0 ? ctx.moveTo(X(u), y) : ctx.lineTo(X(u), y);
        }
        ctx.stroke();
      }
    } else if (kind === "abyss_trench") {        // 深海渊沟：两面黑下去的坡，当中一线亮
      for (const side of [0, 1]) {
        ctx.fillStyle = pal.ground; ctx.beginPath(); ctx.moveTo(X(side), S);
        for (let i = 0; i <= 6; i++) {
          const u = side ? 1 - i / 13 : i / 13;
          ctx.lineTo(X(u), ground - (0.2 - i * 0.045 + this.ridge[i + side * 6] * 0.03) * S);
        }
        ctx.lineTo(X(side ? 0.54 : 0.46), S); ctx.fill();
      }
      const slit = ctx.createLinearGradient(0, ground - 0.1 * S, 0, S);
      slit.addColorStop(0, rgba(pal.glow, 0)); slit.addColorStop(1, rgba(pal.glow, 0.35 + 0.1 * Math.sin(t * sp)));
      ctx.fillStyle = slit; ctx.fillRect(X(0.46), ground - 0.1 * S, X(0.54) - X(0.46), S);
    } else if (kind === "pearl_bed") {           // 贝母珠床：半开的贝，里头各含一点光
      const base = ground + 0.03 * S;
      ctx.fillRect(0, base, S, S);
      for (const s of this.shapes.slice(0, 6)) {
        const x = X(0.12 + s.x * 0.76), r = (0.022 + s.w * 0.02) * S;
        ctx.fillStyle = pal.ground; ctx.strokeStyle = rgba(pal.glow, 0.45); ctx.lineWidth = 1;
        ctx.beginPath(); ctx.arc(x, base, r, Math.PI, 0); ctx.fill(); ctx.stroke();
        ctx.beginPath(); ctx.arc(x, base, r, Math.PI * 1.08, Math.PI * (1.5 + s.h * 0.25)); ctx.stroke();
        const pearl = ctx.createRadialGradient(x, base - r * 0.35, 0, x, base - r * 0.35, r * 0.9);
        pearl.addColorStop(0, rgba(pal.glow, 0.8 + 0.15 * Math.sin(t * sp + s.k * 6))); pearl.addColorStop(0.3, rgba(pal.glow, 0.3)); pearl.addColorStop(1, rgba(pal.glow, 0));
        ctx.fillStyle = pearl; ctx.fillRect(x - r, base - r * 1.3, r * 2, r * 1.6);
      }
    } else if (kind === "inverted_isle") {       // 倒悬浮岛：几块倒着的岩岛往上浮，细链拴在地上
      const base = ground + 0.03 * S;
      ctx.fillRect(0, base, S, S);
      this.shapes.slice(0, 3).forEach((s, i) => {
        const x = X(0.3 + i * 0.2 + (s.x - 0.5) * 0.06), w = (0.07 + s.w * 0.05) * S, h = (0.06 + s.h * 0.04) * S;
        const y = base - (0.24 + s.k * 0.1) * S + Math.sin(t * sp * 0.6 + s.k * 6) * 0.01 * S;
        ctx.strokeStyle = rgba(pal.glow, 0.55); ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.moveTo(x, y + h); ctx.lineTo(x, base); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = pal.ground; ctx.beginPath();
        ctx.moveTo(x - w, y); ctx.lineTo(x + w, y); ctx.lineTo(x + w * 0.35, y + h); ctx.lineTo(x - w * 0.3, y + h * 0.8); ctx.closePath();
        ctx.fill(); ctx.strokeStyle = rgba(pal.glow, 0.7); ctx.lineWidth = 1.3; ctx.stroke();
        ctx.fillStyle = rgba(pal.glow, 0.75); ctx.fillRect(x - w * 0.6, y - 3, w * 1.2, 3);
      });
    } else if (kind === "loom_field") {          // 经纬织野：一张铺开的织面，纬线随风起伏
      const base = ground - 0.1 * S;
      ctx.fillStyle = rgba(pal.ground, 0.85); ctx.fillRect(0, base, S, S);
      ctx.lineWidth = 1.2;
      for (let k = 0; k < 9; k++) {
        const u = k / 8;
        ctx.strokeStyle = rgba(pal.glow, 0.32); ctx.beginPath(); ctx.moveTo(X(u), base); ctx.lineTo(X(0.5 + (u - 0.5) * 1.6), S); ctx.stroke();
      }
      for (let k = 0; k < 6; k++) {
        ctx.strokeStyle = rgba(pal.glow, 0.7 - k * 0.08); ctx.beginPath();
        for (let u = 0; u <= 1.001; u += 0.025) {
          const y = base + 0.01 * S + k * 0.03 * S + Math.sin(u * 10 + t * sp * 0.9 + k) * 0.005 * S;
          u === 0 ? ctx.moveTo(X(u), y) : ctx.lineTo(X(u), y);
        }
        ctx.stroke();
      }
    } else if (kind === "star_orrery") {         // 星轨浑仪：两颗星绕着彼此转，没有中心那一颗
      const base = ground + 0.03 * S;
      ctx.fillRect(0, base, S, S);
      const cx = 0.5 * S, cy = 0.6 * S, rx = 0.22 * S, ry = 0.075 * S, ang = t * sp * 0.35;
      ctx.strokeStyle = rgba(pal.glow, 0.5); ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.ellipse(cx, cy, rx, ry, -0.25, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.ellipse(cx, cy, rx * 0.62, ry * 1.6, 0.5, 0, Math.PI * 2); ctx.stroke();
      for (const off of [0, Math.PI]) {
        const px = cx + Math.cos(ang + off) * rx * 0.55, py = cy + Math.sin(ang + off) * ry * 1.2;
        const g = ctx.createRadialGradient(px, py, 0, px, py, 0.07 * S);
        g.addColorStop(0, rgba(pal.glow, 1)); g.addColorStop(0.18, rgba(pal.glow, 0.7)); g.addColorStop(1, rgba(pal.glow, 0));
        ctx.fillStyle = g; ctx.fillRect(px - 0.08 * S, py - 0.08 * S, 0.16 * S, 0.16 * S);
      }
    } else if (kind === "endless_arcade") {      // 无尽拱廊：一道接一道的拱，越远越小，看不到尽头
      const base = ground + 0.03 * S;
      ctx.fillRect(0, base, S, S);
      for (let i = 0; i < 7; i++) {
        const k = Math.pow(0.8, i), w = 0.22 * S * k, h = 0.3 * S * k, x = 0.5 * S, y = base - (1 - k) * 0.06 * S;
        ctx.strokeStyle = rgba(pal.glow, 0.75 * k + 0.12); ctx.lineWidth = 1.8 * k + 0.5;
        ctx.beginPath(); ctx.moveTo(x - w, y); ctx.lineTo(x - w, y - h * 0.6);
        ctx.arc(x, y - h * 0.6, w, Math.PI, 0); ctx.lineTo(x + w, y); ctx.stroke();
      }
    } else {                                 // void：只有一道极淡的地平线
      const haze = ctx.createLinearGradient(0, ground - 0.02 * S, 0, ground + 0.06 * S);
      haze.addColorStop(0, rgba(pal.glow, 0)); haze.addColorStop(0.5, rgba(pal.glow, 0.12)); haze.addColorStop(1, rgba(pal.glow, 0));
      ctx.fillStyle = haze; ctx.fillRect(0, ground - 0.02 * S, S, 0.08 * S);
    }
  }

  motes(t, S, X, ground, pal, sp, v) {
    const { ctx } = this, kind = v.particle;
    const top = 0.34 * S, span = 0.52 * S;
    const swirl = v.atmosphere === "swirling", drift = v.atmosphere === "drifting";
    for (const m of this.particles) {
      if (kind === "ripples" || kind === "echo_rings") {
        const phase = (t * sp * 0.22 + m.p) % 1;
        ctx.strokeStyle = rgba(pal.glow, 0.6 * (1 - phase)); ctx.lineWidth = 1.2;
        ctx.beginPath();
        if (kind === "ripples") ctx.ellipse(X(0.3 + m.x * 0.4), ground + 0.01 * S, phase * 0.2 * S, phase * 0.035 * S, 0, 0, Math.PI * 2);
        else ctx.arc(0.5 * S, 0.62 * S, (0.03 + phase * 0.26) * S, 0, Math.PI * 2);
        ctx.stroke();
        continue;
      }
      const spec = MOTES[kind];
      if (!spec) continue;
      const ph = (m.y + spec.dir * t * spec.rate * sp * (0.6 + m.r)) % 1, yy = ph < 0 ? ph + 1 : ph;
      let u = m.x + Math.sin(t * sp * 0.7 + m.p * 9) * 0.02 + (drift || spec.wind ? ((t * sp * (spec.wind || 0.01)) % 1) : 0);
      if (swirl) u += Math.sin(t * sp * 0.4 + yy * 6 + m.p * 6) * 0.06;
      u = ((u % 1) + 1) % 1;
      const y = top + (1 - yy) * span, x = X(u);
      const edge = Math.sin(yy * Math.PI);    // 两端淡入淡出
      const flick = spec.flicker ? 0.55 + 0.45 * Math.sin(t * spec.flicker + m.p * 30) : 1;
      const r = (spec.size || 1.2) + m.r * 1.3;
      ctx.fillStyle = rgba(spec.color, (0.4 + 0.55 * m.r) * edge * flick);
      if (spec.shape === "petal" || spec.shape === "leaf") {
        ctx.save(); ctx.translate(x, y); ctx.rotate(t * sp * 0.8 + m.p * 6);
        ctx.beginPath();
        if (spec.shape === "petal") ctx.ellipse(0, 0, r * 1.6, r * 0.8, 0, 0, Math.PI * 2);
        else { ctx.moveTo(-r * 1.8, 0); ctx.quadraticCurveTo(0, -r * 1.1, r * 1.8, 0); ctx.quadraticCurveTo(0, r * 1.1, -r * 1.8, 0); }
        ctx.fill(); ctx.restore();
      } else if (spec.shape === "thread") {     // 金丝：一小段弯着的线
        ctx.strokeStyle = rgba(spec.color, (0.35 + 0.45 * m.r) * edge); ctx.lineWidth = 0.9;
        const a = t * sp * 0.6 + m.p * 6;
        ctx.beginPath(); ctx.moveTo(x - Math.cos(a) * r * 4, y - Math.sin(a) * r * 4);
        ctx.quadraticCurveTo(x + Math.sin(a) * r * 2, y - Math.cos(a) * r * 2, x + Math.cos(a) * r * 4, y + Math.sin(a) * r * 4); ctx.stroke();
      } else if (spec.shape === "star") {       // 星屑：一个十字的闪
        ctx.strokeStyle = rgba(spec.color, (0.4 + 0.5 * m.r) * edge * flick); ctx.lineWidth = 0.8;
        ctx.beginPath(); ctx.moveTo(x - r * 1.8, y); ctx.lineTo(x + r * 1.8, y); ctx.moveTo(x, y - r * 1.8); ctx.lineTo(x, y + r * 1.8); ctx.stroke();
      } else if (spec.shape === "ring") {       // 气泡：空心的小圈
        ctx.strokeStyle = rgba(spec.color, (0.3 + 0.4 * m.r) * edge); ctx.lineWidth = 0.9;
        ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.stroke();
      } else {
        ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
        if (spec.shape === "seed") {           // 飞籽：一粒籽，顶着两根绒
          ctx.strokeStyle = rgba(spec.color, 0.4 * edge); ctx.lineWidth = 0.8;
          ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x - r * 2.2, y - r * 2.6); ctx.moveTo(x, y); ctx.lineTo(x + r * 1.2, y - r * 3); ctx.stroke();
        }
      }
    }
  }
}
