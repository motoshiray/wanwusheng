// 万物生 · 观察前端。只读：所有数据来自本地 /api/*，页面不发出任何会改动存档的请求。
import { Jar, DEFAULT_VISUAL } from "/static/jar.js";
import { renderDag, renderLineage, esc, tagClass } from "/static/dag.js";

const view = document.getElementById("view");
const colophon = document.getElementById("colophon");
const player = new URLSearchParams(location.search).get("player");
let meta = { bottle_image: "/assets/bottle.png", players: [] };
let cleanup = null;

async function api(path) {
  const res = await fetch(path + (player ? `?player=${encodeURIComponent(player)}` : ""), { cache: "no-store" });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `请求失败（${res.status}）`);
  // 前端代码或素材换过了：开着的页面自己重新加载一次，免得一直用旧版本
  if (data.build && meta.build && data.build !== meta.build) { location.reload(); return new Promise(() => {}); }
  return data;
}

// ---------------------------------------------------------------- 小件
const ACTION = { extend: "接词", branch: "分枝", merge: "融合", solidify: "定型", seal: "封瓶", abandon: "放弃", mutation: "蜕变", fade: "遗忘", probe: "探查" };

// 创世者手记：玩家自己写下的话，按时间连起来读。不夹判定、标签和操作。
function journalHtml(b, events) {
  const items = [];
  if (b.thesis) items.push(["开局", b.thesis]);
  for (const ev of events) if (ev.note && ev.ok) items.push([`第 ${ev.turn} 回合`, ev.note]);
  if (b.closing_note) items.push(["封瓶", b.closing_note]);
  if (!items.length) return "";
  return `<section class="journal"><h2>创世者手记</h2><ol class="journal-list">` +
    items.map(([when, text]) => `<li><span class="journal-when">${esc(when)}</span><p class="journal-text">${esc(text)}</p></li>`).join("") +
    `</ol></section>`;
}
// 每章一只瓶子。窗口的位置和大小不同，所以连同样式变体一起给。
const jarOptions = (chapterId, seed) => ({
  bottle: (meta.bottles && (meta.bottles[chapterId] || meta.bottles.default)) || meta.bottle_image,
  variant: meta.bottles && meta.bottles[chapterId] ? chapterId : "", seed,
  plates: (meta.plates || {})[chapterId] || null,
});
const GARDEN_BLANK = { palette: "dusk_blue", terrain: "void", particle: "none", atmosphere: "still" };
const SEA_BLANK = { palette: "deep_lacquer", terrain: "void", particle: "none", atmosphere: "still" };
const COSMOS_BLANK = { palette: "umber_black", terrain: "void", particle: "none", atmosphere: "still" };
const BLANKS = { garden_of_time: GARDEN_BLANK, sea_of_oblivion: SEA_BLANK, unwritten_cosmos: COSMOS_BLANK };
const blankVisual = (chapterId) => BLANKS[chapterId] || DEFAULT_VISUAL;
const setChapter = (id) => { if (id) document.body.dataset.chapter = id; else delete document.body.dataset.chapter; };
const BLOCK = { stagnant: "同义停滞", broken: "断链", chapter_violation: "章节禁令", rule_blocked: "法则受阻", idle_turn: "空转" };
const TIER = { 常藏: "", 深藏: "tier-deep", 传世: "tier-heir" };
const chips = (tags, extra = "") => (tags || []).map((t) => `<span class="chip ${tagClass(t)} ${extra}">${esc(t)}</span>`).join("");
// 血统：本界标签正常显示；从旧世界带来的遗痕另起一行、弱化显示（与本界重复的不再列）。
function blood(active, relic) {
  const here = active || [], old = (relic || []).filter((t) => !here.includes(t));
  return `<div class="blood"><span class="chips">${here.length ? chips(here) : old.length ? `<span class="chip chip-none">本界尚空</span>` : ""}</span>` +
    (old.length ? `<div class="relic-line"><span class="relic-label">旧世遗痕</span><span class="chips">${chips(old, "relic")}</span></div>` : "") + `</div>`;
}
const tier = (t) => `<span class="tier ${TIER[t] || ""}">${esc(t)}</span>`;
const spacedCode = (code) => esc(String(code || "").replace("·", " · "));
function discovery(kind) {
  if (kind === "first") return `<span class="badge badge-gold">初生</span>`;
  if (kind === "variant") return `<span class="badge badge-jade">异种</span>`;
  if (kind === "codex") return `<span class="badge badge-jade">图鉴</span>`;
  return "";
}

function eventHtml(ev) {
  if (ev.action === "seal") return `<li class="ev"><div class="ev-head"><span class="ev-turn">·</span><span class="ev-act">封瓶</span><span class="ev-line">${ev.status === "incomplete" ? "未完成的创世实验" : "封瓶成界"}</span></div></li>`;
  if (ev.action === "abandon") return `<li class="ev"><div class="ev-head"><span class="ev-turn">·</span><span class="ev-act">放弃</span></div></li>`;
  if (ev.action === "mutation") {
    const turn = `<span class="ev-turn">${String(ev.turn).padStart(2, "0")}</span>`;
    if (ev.skipped) return `<li class="ev ev-mutation"><div class="ev-head">${turn}<span class="ev-act">蜕变 · ${esc(ev.mtype)}</span><span class="ev-line">这一刻没有活跃的词脉，它落空了。</span></div></li>`;
    return `<li class="ev ev-mutation"><div class="ev-head">${turn}<span class="ev-act">蜕变 · ${esc(ev.mtype)}</span>` +
      `<span class="ev-line">${(ev.from || []).map(esc).join("")} ⇢ <b>${esc(ev.word)}</b></span><span class="chips">${chips(ev.tags)}</span></div>` +
      (ev.feedback ? `<p class="ev-feedback">${esc(ev.feedback)}</p>` : "") + `</li>`;
  }
  if (ev.action === "probe") {
    const result = ev.match ? `已经是图鉴里一页的样子了　<span class="ev-clue">${esc(ev.match.clue)}</span>`
      : ev.nudge ? `与一页隐隐相合　<span class="ev-clue">${esc(ev.nudge.clue)}</span>` : "不像图鉴里还没点化的任何一页";
    return `<li class="ev ev-probe"><div class="ev-head"><span class="ev-turn">${String(ev.turn).padStart(2, "0")}</span><span class="ev-act">探查</span>` +
      `<span class="ev-line">${esc(ev.vein)}「${esc(ev.word)}」</span></div>` +
      (ev.note ? `<p class="ev-note">${esc(ev.note)}</p>` : "") +
      `<p class="ev-near">${result}</p>` + (ev.nudge ? `<p class="ev-nudge">${esc(ev.nudge.text)}</p>` : "") + `</li>`;
  }
  if (ev.action === "fade") {
    return `<li class="ev ev-fade"><div class="ev-head"><span class="ev-turn">${String(ev.turn).padStart(2, "0")}</span><span class="ev-act">遗忘</span>` +
      `<span class="ev-line">${esc(ev.vein)} 忘了 <b class="faded-word">${esc(ev.word)}</b></span><span class="chips">${chips(ev.lost, "relic")}</span></div>` +
      `<p class="ev-feedback">搁置得太久，这个词从它的来路上褪去了${ev.lost && ev.lost.length ? "，带走了它的脉性" : ""}。</p></li>`;
  }
  const blocked = !ev.ok;
  let line = "";
  if (ev.action === "solidify") line = `<b>${esc(ev.display_name || ev.word)}</b>`;
  else if (ev.from && ev.from.length) line = `${ev.from.map(esc).join(" ⊕ ")} → <b>${esc(ev.word)}</b>`;
  else line = `<b>${esc(ev.word || "")}</b>`;
  let body = "";
  if (ev.note) body += `<p class="ev-note">${esc(ev.note)}</p>`;
  if (ev.feedback) body += `<p class="ev-feedback">${esc(ev.feedback)}</p>`;
  if (ev.action === "solidify" && ev.ok) {
    const alias = ev.display_name && ev.display_name !== ev.word ? `（末端词 ${esc(ev.word)}）` : "";
    body += `<p class="ev-mark">定型为世界的一部分${alias}　${discovery(ev.discovery === "codex" ? "" : ev.discovery)}</p>`;
    if (ev.codex) body += `<p class="ev-glow">点化图鉴【${esc(ev.codex.name)}】 · ${esc(ev.codex.tier)}</p>`;
    if (ev.nudge) {
      const rest = ev.nudge.other_gaps ? `另有 ${ev.nudge.other_gaps} 处也还不合。`      // 旧存档里的写法
        : (ev.nudge.count || 1) === 1 && ev.nudge.kind !== "structure" ? "只差这一处。" : "";
      body += `<p class="ev-near">与图鉴的一页擦肩　<span class="ev-clue">${esc(ev.nudge.clue)}</span></p>` +
        `<p class="ev-nudge">${esc(ev.nudge.text)}${rest}</p>`;
    } else if (ev.near_miss) body += `<p class="ev-near">与图鉴的某一页擦肩而过</p>`;
  }
  if (ev.law) body += `<p class="ev-law">此界立律　<b>${esc(ev.law.text)}</b><span class="law-between">生于 ${chips(ev.law.between[0])} 与 ${chips(ev.law.between[1])} 之间</span></p>`;
  if (ev.resonance) body += `<p class="ev-glow">此物与图鉴中的某一页共鸣</p>`;
  if (blocked) body += `<p class="ev-reason">${esc(BLOCK[ev.kind] || BLOCK[ev.status] || "未成立")}${ev.status === "idle_turn" ? " · 本回合空转" : ""}　${esc(ev.reason || "")}</p>`;
  return `<li class="ev ev-${ev.action}${blocked ? " ev-blocked" : ""}${ev.codex || ev.resonance ? " ev-codex" : ""}">` +
    `<div class="ev-head"><span class="ev-turn">${String(ev.turn).padStart(2, "0")}</span><span class="ev-act">${ACTION[ev.action] || ""}</span>` +
    `<span class="ev-line">${line}</span><span class="chips">${chips(ev.tags)}</span></div>${body}</li>`;
}

function creationItem(c) {
  const alias = c.display_name !== c.canonical_word;
  const codex = c.codex ? `<span class="badge badge-jade">${esc(c.codex.name)}</span>` : discovery(c.discovery);
  return `<li class="${c.is_lingering ? "is-linger" : ""}"><div class="made-name"><span>${esc(c.display_name)}</span>${c.is_lingering ? `<span class="badge badge-dim">余景</span>` : codex}</div>` +
    `<small>${alias ? `末端词 ${esc(c.canonical_word)}　` : ""}${esc(c.path)}</small>${blood(c.active_tags, c.relic_tags)}</li>`;
}

const latestVisual = (events, upto = Infinity) => {
  let v = null;
  for (const ev of events) if (ev.ok && ev.visual && ev.turn <= upto) v = ev.visual;
  return v;
};
const errorHtml = (e) => `<p class="empty-note">读不到数据：${esc(e.message)}</p>`;

// ---------------------------------------------------------------- 界面一：创世台
const EPIGRAPH = `<p class="epigraph">「起初，什么都没有。<br>没有时间，没有空间，没有生命。<br>直到你说出了第一个词。<br>从此，万物有了来处。」</p>`;

async function stage() {
  view.innerHTML = `<section id="stage"></section>`;
  const root = view.firstElementChild;
  let last = "", mode = null, jar = null, jarChapter = null, timer = null, shownEvents = 0, storyShown = null;

  function paintActive(d) {
    const s = d.state, t = s.turn, events = d.dag.events;
    setChapter(s.chapter.id);
    const relic = s.seed.relic_tags || [];
    root.querySelector("#s-status").innerHTML =
      `<span class="kicker">${esc(s.chapter.name)}</span><h2 class="plate-title">${s.status === "awaiting_seal" ? "等待封瓶" : "创世进行中"}</h2>` +
      `<dl class="stat">` +
      `<dt>剩余回合</dt><dd><span class="num">${t.remaining} / ${t.max}</span><span class="ticks">${Array.from({ length: t.max }, (_, i) => `<i class="${i < t.used ? "used" : ""}"></i>`).join("")}</span></dd>` +
      `<dt>活跃槽位</dt><dd><span class="num">${esc(s.slots.replace("/", " / "))}</span><span class="slots">${[0, 1, 2].map((i) => `<i class="${i < s.veins.length ? "used" : ""}"></i>`).join("")}</span></dd>` +
      `<dt>永驻种子</dt><dd><span class="seed-word">${esc(s.seed.word)}</span>${blood(s.seed.tags, relic)}</dd>` +
      (s.next_mutation ? `<dt>下一次蜕变</dt><dd><span class="num">第 ${s.next_mutation.at_end_of_turn} 回合末</span>` +
        `<span class="shift-kind">${esc(s.next_mutation.type)}</span><span class="chips">${chips(s.next_mutation.tags)}</span>` +
        `<span class="shift-vein">${s.next_mutation.vein_id ? "落在 " + esc(s.next_mutation.vein_id) : "此刻无脉可落"}</span></dd>` : "") +
      ("law" in s ? `<dt>本界法则</dt><dd>${s.law ? `<span class="law-text">${esc(s.law.text)}</span><span class="shift-vein">第 ${s.law.turn} 回合立</span>` : `<span class="shift-vein">尚未立律</span>`}</dd>` : "") +
      `</dl>` +
      (s.thesis ? `<blockquote class="thesis"><span class="q-label">创世命题</span>${esc(s.thesis)}</blockquote>` : "") +
      (s.rule ? `<details class="rule"><summary>本章法则 · ${esc(s.rule.title)}</summary><p>${esc(s.rule.text)}</p></details>` : "") +
      `<h3 class="rail-title">已定型造物</h3>` +
      (s.creations.length ? `<ul class="made">${s.creations.map(creationItem).join("")}</ul>` : `<p class="rule">还没有东西被留下。</p>`);

    const live = Object.fromEntries(s.veins.map((v) => [v.vein_id, v]));
    const lastOk = [...events].reverse().find((e) => e.ok && e.node);
    root.querySelector("#s-dag").innerHTML = renderDag(d.dag, { live, highlight: lastOk && lastOk.node });
    const scroller = root.querySelector("#s-dag");
    scroller.scrollLeft = scroller.scrollWidth;

    const lastFeedback = [...events].reverse().find((e) => e.feedback);
    root.querySelector("#s-caption").innerHTML = s.status === "awaiting_seal"
      ? `<em>回合已尽</em>世界静了下来，等一句结语。`
      : lastFeedback ? `<em>第 ${lastFeedback.turn} 回合</em>${esc(lastFeedback.feedback)}` : `<em>第 0 回合</em>种子落下，万物未生。`;
    jar.setVisual(latestVisual(events) || blankVisual(s.chapter.id));
    jar.setStory({ nodes: d.dag.nodes, veins: d.dag.veins, law: s.law }, { animate: storyShown === s.world_id });
    storyShown = s.world_id;

    const stream = root.querySelector("#s-stream");
    stream.innerHTML = events.length ? [...events].reverse().map(eventHtml).join("") : `<li class="ev"><p class="ev-feedback">它还没有说出第一个词。</p></li>`;
    shownEvents = events.length;
  }

  function paintRest(d) {
    const b = d.latest;
    setChapter(b && b.chapter_id);
    root.querySelector("#r-latest").innerHTML = b
      ? `<span class="kicker">最近封存的一只</span><a class="rest-name" href="#/collection/${b.world_id}">《${esc(b.world_name)}》</a>` +
        `<p class="rest-meta">${spacedCode(b.code)}　种子「${esc(b.seed)}」　造物 ${b.creations}</p>` +
        `<p class="rest-chron">${esc(b.chronicle || "")}</p><a class="quiet-link" href="#/collection">去世界收藏柜 →</a>`
      : `<a class="quiet-link" href="#/collection">去世界收藏柜 →</a>`;
    jar.setVisual((b && b.visual_summary) || DEFAULT_VISUAL);
  }

  function paint(d) {
    if (d.mode !== mode) {
      mode = d.mode;
      if (jar) { jar.destroy(); jar = null; }
      if (mode === "active") {
        root.className = "stage";
        root.innerHTML = `<aside class="stage-status" id="s-status"></aside>` +
          `<div class="stage-jar"><div class="jar-wrap"><div class="jar-host"></div><p class="jar-caption" id="s-caption"></p></div></div>` +
          `<div class="stage-dag"><h3 class="rail-title">词脉</h3><div class="dag-scroll" id="s-dag"></div></div>` +
          `<aside class="stage-stream"><h3 class="rail-title">观察手记</h3><ol class="stream" id="s-stream"></ol></aside>`;
      } else {
        root.className = "rest";
        root.innerHTML = `${EPIGRAPH}<div class="jar-wrap"><div class="jar-host"></div></div><div class="rest-latest" id="r-latest"></div>` +
          `<p class="rest-hint">此刻没有进行中的世界。AI 通过 MCP 开局之后，这里会自己亮起来。</p>`;
      }
    }
    const chapterNow = (d.state && d.state.chapter.id) || (d.latest && d.latest.chapter_id) || "";
    if (!jar || jarChapter !== chapterNow) {            // 换了章节就换瓶子
      if (jar) jar.destroy();
      jarChapter = chapterNow;
      jar = new Jar(root.querySelector(".jar-host"), { ...jarOptions(chapterNow, (d.state && d.state.world_id) || (d.latest && d.latest.world_id) || 1), story: true });
      storyShown = null;
    }
    mode === "active" ? paintActive(d) : paintRest(d);
  }

  async function tick() {
    try {
      const d = await api("/api/active-world");
      const key = JSON.stringify(d);
      if (key !== last) { last = key; paint(d); }
    } catch (e) {
      if (!last) root.innerHTML = errorHtml(e);
    }
  }
  await tick();
  timer = setInterval(tick, 2500);
  cleanup = () => { clearInterval(timer); if (jar) jar.destroy(); };
}

// ---------------------------------------------------------------- 界面二：万物图鉴
function codexCard(e) {
  const hints = e.hints && e.hints.length ? `<ul class="card-hints">${e.hints.map((h) => `<li>${esc(h)}</li>`).join("")}</ul>` : "";
  if (e.unlocked) {
    const by = e.unlocked_by || {};
    return `<article class="card card-open"><div class="card-art${e.image ? "" : " card-back"}" style="background-image:url('${esc(e.image || "")}')"></div>` +
      `<div class="card-body"><div class="card-top"><span class="card-id">${esc(e.id)}</span>${tier(e.tier)}</div>` +
      `<h3>${esc(e.name)}</h3><p class="card-clue">${esc(e.clue)}</p>` +
      `<p class="card-meta">末端词 <b>${esc(by.creation)}</b>${by.display_name && by.display_name !== by.creation ? `　名 <b>${esc(by.display_name)}</b>` : ""}</p>` +
      `${blood(by.active_tags, by.relic_tags)}${hints}` +
      (by.world_id ? `<a class="quiet-link" href="#/collection/${by.world_id}">首见于 ${spacedCode(by.world)} →</a>` : "") +
      `</div></article>`;
  }
  return `<article class="card card-locked"><div class="card-art card-back"><span class="card-q">？？？</span></div>` +
    `<div class="card-body"><div class="card-top"><span class="card-id">${esc(e.id)}</span>${tier(e.tier)}</div>` +
    `<p class="card-clue">${esc(e.clue)}</p>${hints}</div></article>`;
}

function foundHtml(list) {
  if (!list.length) return `<p class="empty-note">图鉴之外，还没有被定型的造物。</p>`;
  return `<ul class="found">${list.map((d) => `<li class="found-item"><div class="found-word">${esc(d.word)}<small>${d.bloodlines.length > 1 ? `${d.bloodlines.length} 种血统` : "独一血统"}</small></div><div>` +
    d.bloodlines.map((b) => `<div class="found-line">${discovery(b.kind === "初生" ? "first" : "variant")}${blood(b.active_tags, b.relic_tags)}` +
      `<span class="where">${b.display_name && b.display_name !== d.word ? `名「${esc(b.display_name)}」　` : ""}${esc(b.path || "")}　` +
      (b.world_id ? `<a href="#/collection/${b.world_id}">${spacedCode(b.world)}</a>` : spacedCode(b.world)) + `</span></div>`).join("") +
    `</div></li>`).join("")}</ul>`;
}

async function codex(chapterId) {
  const gen = routeGen;
  let d;
  try { d = await api("/api/codex"); } catch (e) { if (gen === routeGen) view.innerHTML = errorHtml(e); return; }
  if (gen !== routeGen) return;
  if (!d.chapters.length) { view.innerHTML = `<p class="empty-note">还没有可翻看的章节。</p>`; return; }
  const current = d.chapters.find((c) => c.chapter_id === chapterId) || d.chapters[0];
  setChapter(current.chapter_id);
  const switcher = d.chapters.length > 1 ? `<nav class="chapters">${d.chapters.map((c) =>
    `<a href="#/codex/${esc(c.chapter_id)}" class="${c === current ? "on" : ""}">${esc(c.ordinal || "")}　${esc(c.chapter_name)}<small>${c.unlocked} / ${c.total}</small></a>`).join("")}</nav>` : "";
  view.innerHTML = switcher + [current].map((ch) =>
    `<section class="codex"><div class="banner${ch.cover ? "" : " banner-plain"}" style="background-image:url('${esc(ch.cover || "")}')">` +
    `<div class="banner-text"><span class="kicker">${esc(ch.ordinal || "")}</span><h1>${esc(ch.chapter_name)}</h1>` +
    `<em>${esc(ch.subtitle || "")}</em><p class="banner-epi">${esc(ch.epigraph || "")}</p></div>` +
    `<div class="banner-progress"><span class="num">${ch.unlocked} / ${ch.total}</span><small>隐藏图鉴</small></div></div>` +
    `<div class="tabs"><button class="on" data-tab="hidden">隐藏图鉴</button><button data-tab="found">初生与异种录</button></div>` +
    `<div data-pane="hidden"><div class="cards">${ch.entries.map(codexCard).join("")}</div></div>` +
    `<div data-pane="found" hidden>${foundHtml(d.discoveries)}</div></section>`).join("");
  view.querySelectorAll(".tabs button").forEach((btn) => btn.addEventListener("click", () => {
    const sec = btn.closest(".codex");
    sec.querySelectorAll(".tabs button").forEach((b) => { b.classList.toggle("on", b === btn); b.setAttribute("aria-pressed", String(b === btn)); });
    sec.querySelectorAll("[data-pane]").forEach((p) => { p.hidden = p.dataset.pane !== btn.dataset.tab; });
  }));
}

// ---------------------------------------------------------------- 界面三：世界收藏柜
async function collection() {
  const gen = routeGen;
  let d;
  try { d = await api("/api/collection"); } catch (e) { if (gen === routeGen) view.innerHTML = errorHtml(e); return; }
  if (gen !== routeGen) return;
  const jars = [];
  const cab = meta.cabinet;
  view.innerHTML = `<section><div class="page-head"><div>${cab ? "" : "<h1>世界收藏柜</h1>"}<p class="page-sub">已封存 ${d.bottles.length} 只世界瓶${d.lineage_edges.length ? `　·　${d.lineage_edges.length} 次取种` : ""}</p></div>` +
    `<div class="toggle"><button class="on" data-mode="shelf" aria-pressed="true">陈列架</button><button data-mode="lineage" aria-pressed="false">瓶谱</button></div></div>` +
    (d.bottles.length ? "" : `<p class="empty-note">柜子还是空的。等第一只瓶子封好，它会出现在这里。</p>`) +
    (cab ? `<div class="cab-stage" data-pane="shelf"></div>` : `<div class="shelf" data-pane="shelf">${d.bottles.map((b) =>
      `<a class="bottle" href="#/collection/${b.world_id}"><div class="jar-host" data-world="${b.world_id}"></div>` +
      `<div class="nameplate"><span class="np-code">${spacedCode(b.code)}</span><span class="np-name">《${esc(b.world_name)}》</span>` +
      `<span class="np-meta">种子「${esc(b.seed)}」　造物 ${b.creations}${b.lingering ? `　余景 ${b.lingering}` : ""}</span>` +
      b.codex.map((c) => `<span class="np-codex">✦ ${esc(c.name)}</span>`).join("") + `</div></a>`).join("")}</div>`) +
    `<div class="lineage-wrap" data-pane="lineage" hidden>${d.lineage_edges.length || d.bottles.length ? renderLineage(d.bottles, d.lineage_edges, d.bottle_image) : ""}` +
    (d.lineage_edges.length ? "" : `<p class="empty-note">还没有哪只瓶子的造物被取去当种子。</p>`) + `</div></section>`;
  const makeJars = (list) => {
    for (const b of list) {
      const jar = new Jar(view.querySelector(`.jar-host[data-world="${b.world_id}"]`), jarOptions(b.chapter_id, b.world_id));
      jar.setVisual(b.visual_summary); jars.push(jar);
    }
  };
  if (cab) {
    // 一个柜子两层八格；满了就翻到下一个柜子。翻到哪一柜记在这次浏览里，看完标本回来还在那一柜。
    const PER = 8, pages = Math.max(1, Math.ceil(d.bottles.length / PER));
    const stage = view.querySelector(".cab-stage");
    let page = Math.min(pages - 1, Number(sessionStorage.getItem("wws-cab-page") || 0));
    const show = (p, focus) => {
      page = Math.max(0, Math.min(pages - 1, p));
      sessionStorage.setItem("wws-cab-page", page);
      jars.splice(0).forEach((j) => j.destroy());
      const list = d.bottles.slice(page * PER, page * PER + PER);
      stage.innerHTML = (pages > 1 ? `<button class="cab-arrow cab-prev" ${page ? "" : "disabled"} aria-label="上一柜">‹</button>` +
        `<button class="cab-arrow cab-next" ${page < pages - 1 ? "" : "disabled"} aria-label="下一柜">›</button>` : "") +
        cabinetHtml(cab, list) +
        (pages > 1 ? `<p class="cab-pages">${Array.from({ length: pages }, (_, i) => `<i class="${i === page ? "on" : ""}"></i>`).join("")}` +
          `<span aria-live="polite">第 ${page + 1} / ${pages} 柜</span></p>` : "");
      makeJars(list);
      const prev = stage.querySelector(".cab-prev"), next = stage.querySelector(".cab-next");
      if (prev) prev.onclick = () => show(page - 1, "prev");
      if (next) next.onclick = () => show(page + 1, "next");
      // 重建之后把焦点放回刚按的箭头；那一头到底了就放到另一只箭头上。
      if (focus) {
        const want = stage.querySelector(`.cab-${focus}`), other = stage.querySelector(focus === "prev" ? ".cab-next" : ".cab-prev");
        (want && !want.disabled ? want : other || want)?.focus();
      }
    };
    show(page);
    const onKey = (e) => {
      if (!stage.offsetParent || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      const t = e.target;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      if (e.key === "ArrowLeft" && page > 0) { e.preventDefault(); show(page - 1, document.activeElement?.closest?.(".cab-arrow") ? "prev" : null); }
      if (e.key === "ArrowRight" && page < pages - 1) { e.preventDefault(); show(page + 1, document.activeElement?.closest?.(".cab-arrow") ? "next" : null); }
    };
    window.addEventListener("keydown", onKey);
    cleanup = () => { window.removeEventListener("keydown", onKey); jars.forEach((j) => j.destroy()); };
  } else makeJars(d.bottles);
  view.querySelectorAll(".toggle button").forEach((btn) => btn.addEventListener("click", () => {
    view.querySelectorAll(".toggle button").forEach((b) => { b.classList.toggle("on", b === btn); b.setAttribute("aria-pressed", String(b === btn)); });
    view.querySelectorAll("[data-pane]").forEach((p) => { p.hidden = p.dataset.pane !== btn.dataset.mode; });
  }));
  if (!cab) cleanup = () => jars.forEach((j) => j.destroy());
}

// 真的收藏柜：柜顶一段，每四只瓶子一层隔板，最后是柜脚。瓶子立在隔板上，世界名写在隔板正面的铜牌上。
function cabinetHtml(cab, bottles) {
  const rows = [];
  for (let i = 0; i < 8; i += 4) rows.push(bottles.slice(i, i + 4));
  const slot = (b, i) => {
    const tip = [b.code, "种子「" + b.seed + "」", "造物 " + b.creations + (b.lingering ? "　余景 " + b.lingering : ""),
      ...b.codex.map((c) => "✦ " + c.name)].join("\n");
    return `<a class="cab-slot" style="--i:${i}" href="#/collection/${b.world_id}" title="${esc(tip)}">` +
      `<div class="cab-jar"><div class="jar-host" data-world="${b.world_id}"></div></div>` +
      `<span class="cab-plate"><span class="cab-code">${spacedCode(b.code)}</span>` +
      `<span class="cab-name">${b.codex.length ? `<i class="cab-star">✦</i>` : ""}${esc(b.world_name)}</span></span></a>`;
  };
  const list = `<ol class="cab-list">${bottles.map((b) => `<li><a href="#/collection/${b.world_id}">` +
    `<span class="cab-list-code">${spacedCode(b.code)}</span><span class="cab-list-name">${b.codex.length ? "✦ " : ""}《${esc(b.world_name)}》</span>` +
    `<span class="cab-list-meta">种子「${esc(b.seed)}」　造物 ${b.creations}</span></a></li>`).join("")}</ol>`;
  return `<div class="cabinet" style="--cab-top:url('${esc(cab.top)}');--cab-row:url('${esc(cab.row)}');--cab-bottom:url('${esc(cab.bottom)}')">` +
    `<div class="cab-top"><span class="cab-title">世界收藏柜</span></div>` +
    rows.map((r) => `<div class="cab-row">${r.map(slot).join("")}</div>`).join("") +
    `<div class="cab-bottom"></div></div>` + list;
}

async function specimen(id) {
  const gen = routeGen;
  let d;
  try { d = await api(`/api/collection/${encodeURIComponent(id)}`); } catch (e) { if (gen === routeGen) view.innerHTML = `<a class="quiet-link back" href="#/collection">← 世界收藏柜</a>${errorHtml(e)}`; return; }
  if (gen !== routeGen) return;
  const b = d.bottle, np = b.nameplate, lin = b.lineage, events = d.dag.events, N = b.turn_used;
  setChapter(b.chapter_id);
  const from = lin.seed_from ? `<span>取种自 <a href="#/collection/${lin.seed_from.world_id}">《${esc(lin.seed_from.world_name)}》</a> 的「${esc(lin.seed_from.creation)}」</span>` : "";
  const to = lin.seeded_to.map((s) => s.to_status === "sealed"
    ? `<span>「${esc(s.creation)}」传种于 <a href="#/collection/${s.to_world_id}">《${esc(s.to_world_name)}》</a></span>`
    : `<span>「${esc(s.creation)}」已被取种（那一局${s.to_status === "active" || s.to_status === "awaiting_seal" ? "还在进行" : "没有封瓶"}）</span>`).join("");
  view.innerHTML = `<section class="specimen"><a class="quiet-link back" href="#/collection">← 世界收藏柜</a>` +
    `<div class="spec-head"><div class="jar-wrap"><div class="jar-host"></div></div><div class="spec-title">` +
    `<span class="kicker">${spacedCode(np.code)}</span><h1>《${esc(np.world_name)}》</h1>` +
    `<p class="spec-meta">${esc(np.chapter)}　种子「${esc(np.seed)}」　历 ${N} / ${b.max_turns} 回合</p>` +
    (b.relic_tags.length ? `<p class="spec-meta">种子遗痕　<span class="chips">${chips(b.relic_tags, "relic")}</span></p>` : "") +
    (b.thesis ? `<blockquote class="thesis"><span class="q-label">创世命题</span>${esc(b.thesis)}</blockquote>` : "") +
    (b.law ? `<blockquote class="thesis law-quote"><span class="q-label">本界法则</span>${esc(b.law.text)}</blockquote>` : "") +
    (from || to ? `<div class="lineage-links">${from}${to}</div>` : "") + `</div></div>` +
    `<div class="spec-cols"><article class="chronicle"><h2>创世志</h2><p class="chronicle-text">${esc(b.chronicle || "")}</p>` +
    (b.closing_note ? `<p class="closing">「${esc(b.closing_note)}」<span>封瓶结语</span></p>` : "") + `</article>` +
    `<aside><h3 class="rail-title">定型造物</h3><ul class="made">${b.creations.map(creationItem).join("")}</ul>` +
    (b.lingering_scenes.length ? `<h3 class="rail-title">余景</h3><ul class="made">${b.lingering_scenes.map(creationItem).join("")}</ul>` : "") +
    (b.scattered_words.length ? `<h3 class="rail-title">余韵散词</h3><p class="rule">${b.scattered_words.map(esc).join("　")}</p>` : "") +
    (b.revealed_hints.length ? `<h3 class="rail-title">这一局揭开的脉象</h3><ul class="hint-list">${b.revealed_hints.map((h) => `<li>${esc(h.hint)}</li>`).join("")}</ul>` : "") +
    `</aside></div>` + journalHtml(b, events) +
    `<section class="replay"><h2>创世回放</h2><div class="replay-bar"><button id="rp-prev">‹ 上一回合</button>` +
    `<input type="range" id="rp-range" aria-label="回放到第几回合" min="0" max="${N + 1}" value="${N + 1}" step="1"><button id="rp-next">下一回合 ›</button>` +
    `<button id="rp-play">从头播放</button><span class="num" id="rp-label"></span></div>` +
    `<div class="dag-scroll" id="rp-dag"></div><ol class="stream" id="rp-events"></ol></section></section>`;

  const jar = new Jar(view.querySelector(".jar-host"), { ...jarOptions(b.chapter_id, b.world_id), story: true });
  const range = view.querySelector("#rp-range");
  let shownPos = null;
  let playing = null;
  function show(pos, play = false) {
    const whole = pos > N;
    view.querySelector("#rp-label").textContent = whole ? "全貌" : `第 ${pos} / ${N} 回合`;
    range.setAttribute("aria-valuetext", whole ? "全貌" : `第 ${pos} 回合，共 ${N} 回合`);
    const shown = whole ? events : events.filter((e) => e.turn === pos && e.action !== "seal");
    const hit = [...shown].reverse().find((e) => e.ok && e.node);
    view.querySelector("#rp-dag").innerHTML = renderDag(d.dag, { upto: whole ? Infinity : pos, highlight: !whole && hit ? hit.node : undefined });
    view.querySelector("#rp-events").innerHTML = shown.length ? shown.map(eventHtml).join("")
      : `<li class="ev"><p class="ev-feedback">${pos === 0 ? `种子「${esc(np.seed)}」落下。万物未生。` : "这一回合没有留下记录。"}</p></li>`;
    jar.setVisual(whole ? b.visual_summary : latestVisual(events, pos) || blankVisual(b.chapter_id));
    jar.setStory({ nodes: d.dag.nodes, veins: d.dag.veins, law: b.law, upto: whole ? Infinity : pos },
      { animate: play && shownPos !== null && pos === shownPos + 1 && !whole });
    shownPos = pos;
  }
  const go = (pos, play = false) => { range.value = Math.max(0, Math.min(N + 1, pos)); show(Number(range.value), play); };
  const stop = () => { if (playing) { clearInterval(playing); playing = null; view.querySelector("#rp-play").textContent = "从头播放"; } };
  range.addEventListener("input", () => { stop(); show(Number(range.value)); });
  view.querySelector("#rp-prev").addEventListener("click", () => { stop(); go(Number(range.value) - 1); });
  view.querySelector("#rp-next").addEventListener("click", () => { stop(); go(Number(range.value) + 1, true); });
  view.querySelector("#rp-play").addEventListener("click", () => {
    if (playing) { stop(); return; }
    go(0); view.querySelector("#rp-play").textContent = "停下";
    playing = setInterval(() => { if (Number(range.value) > N) stop(); else go(Number(range.value) + 1, true); }, 2600);
  });
  show(N + 1);
  cleanup = () => { stop(); jar.destroy(); };
}

// ---------------------------------------------------------------- 路由
let routeGen = 0;
function route() {
  routeGen++;
  if (cleanup) { try { cleanup(); } catch (_) { /* 忽略 */ } cleanup = null; }
  const [head, arg] = location.hash.replace(/^#\/?/, "").split("/");
  setChapter(null);
  const name = head === "codex" ? "codex" : head === "collection" ? "collection" : "stage";
  document.querySelectorAll("#nav a").forEach((a) => {
    a.classList.toggle("on", a.dataset.route === name);
    if (a.dataset.route === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  view.style.animation = "none"; void view.offsetWidth; view.style.animation = "";
  window.scrollTo(0, 0);
  if (name === "codex") codex(arg);
  else if (name === "collection") arg ? specimen(arg) : collection();
  else stage();
}

async function boot() {
  try { meta = await api("/api/meta"); } catch (_) { /* 用默认值 */ }
  if (meta.texture) document.body.style.setProperty("--texture", `url("${meta.texture}")`);
  const others = (meta.players || []).length > 1
    ? "　存档：" + meta.players.map((p) => `<a class="${p === meta.player ? "on" : ""}" href="/?player=${encodeURIComponent(p)}${location.hash}">${esc(p)}</a>`).join("")
    : meta.player ? `　存档：${esc(meta.player)}` : "";
  colophon.innerHTML = `只读观察 · 创世台每 2.5 秒静默刷新${others}`;
  window.addEventListener("hashchange", route);
  route();
}
boot();
