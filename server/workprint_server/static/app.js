// Workprint - dashboard d'audit (vanilla JS, aucune dépendance externe)
"use strict";

const $ = (s, root = document) => root.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n, d = 1) => (Number(n) || 0).toLocaleString("fr-FR", { maximumFractionDigits: d });
const WEEKDAYS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"];
const TITLES = {
  overview: ["Vue d'ensemble", "Ce que les postes font vraiment, mesuré plutôt que déclaré."],
  repetitive: ["Tâches répétitives", "Les enchaînements et procédures qui reviennent : les premiers candidats à l'automatisation."],
  tools: ["Outils", "Temps passé par logiciel, site web et type de document."],
  saas: ["SaaS & serveurs", "Services en ligne et serveurs internes réellement contactés."],
  rhythms: ["Rythmes", "Quand l'activité a lieu, jour par jour et heure par heure."],
  people: ["Postes", "Activité par service et par poste participant."],
  labels: ["Étiquetage", "Nommez les logiciels métier et serveurs inconnus : les analyses se recalculent."],
  settings: ["Paramètres", "Politique de collecte, déploiement et exports."],
};

// -- icônes (traits 1.8) ------------------------------------------------------
const ICONS = {
  grid: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
  repeat: '<path d="M17 2l4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
  apps: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M17.5 14v7M14 17.5h7"/>',
  calendar: '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M16 2v4M8 2v4M3 10h18M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01"/>',
  tag: '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><path d="M7.5 7.5h.01"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 0 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 0 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 0 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 0 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  sidebar: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  print: '<path d="M6 9V3h12v6M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v7H6z"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
  right: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  swap: '<path d="M7 4 3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  cloud: '<path d="M17.5 19H9a7 7 0 1 1 6.7-9h1.8a4.5 4.5 0 1 1 0 9z"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
  sparkle: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9zM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
};
const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`;

let META = null;
let CATEGORIES = [];
let currentTab = "overview";

// -- données -------------------------------------------------------------------
function query() {
  const p = new URLSearchParams();
  const v = (id) => $(id).value;
  if (v("#f-from")) p.set("from", v("#f-from"));
  if (v("#f-to")) p.set("to", v("#f-to"));
  if (v("#f-dept")) p.set("department", v("#f-dept"));
  if (v("#f-agent")) p.set("agent", v("#f-agent"));
  return p.toString();
}

async function api(path, opts = {}) {
  const sep = path.includes("?") ? "&" : "?";
  const url = opts.method && opts.method !== "GET" ? path : `${path}${sep}${query()}`;
  const res = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

// -- composants ---------------------------------------------------------------
const tipAttr = (html) => `data-tip="${esc(html)}"`;
const catColor = (category) => {
  let i = CATEGORIES.indexOf(category);
  if (i < 0) i = [...String(category ?? "")].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7);
  return `var(--c${(i % 8) + 1})`;
};
const initials = (label) => esc(String(label).replace(/\(.*?\)/g, "").trim().split(/[\s./_-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?");
const avatar = (label, category) => `<span class="avatar" style="background:${catColor(category)}">${initials(label)}</span>`;

function card(title, body, { span = 12, sub = "", action = "", cls = "" } = {}) {
  return `<section class="card s${span} ${cls}"><div class="card-head"><div><h2>${esc(title)}</h2>${sub ? `<div class="sub">${sub}</div>` : ""}</div>${action}</div>${body}</section>`;
}
const linkTo = (tab, label = "Voir tout") => `<button class="btn ghost small" data-tab="${tab}">${label} ${icon("right")}</button>`;

function table(headers, rows, numeric = []) {
  const th = headers.map((h, i) => `<th class="${numeric.includes(i) ? "n" : ""}">${esc(h)}</th>`).join("");
  const body = rows.length
    ? rows.map((r) => `<tr>${r.map((c, i) => `<td class="${numeric.includes(i) ? "n" : ""}">${c}</td>`).join("")}</tr>`).join("")
    : `<tr><td colspan="${headers.length}" class="empty-row">Aucune donnée sur cette période.</td></tr>`;
  return `<div class="table-wrap"><table><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table></div>`;
}
const inlineBar = (v, max) => `<div class="inline-bar"><i style="width:${max ? Math.max(2, (100 * v) / max) : 0}%"></i></div>`;

function hlist(items, { label, value, suffix = " h", max, solid = false, tip, cols = false }) {
  const top = max ?? Math.max(...items.map((x) => x[value]), 0);
  if (!items.length) return '<p class="faint">Aucune donnée.</p>';
  return `<div class="hlist ${cols ? "cols" : ""}">${items.map((x) => `<div class="hrow" ${tip ? tipAttr(tip(x)) : ""}>
    <div class="between"><span>${esc(x[label])}</span><b>${fmt(x[value])}${suffix}</b></div>
    <div class="track ${solid ? "solid" : ""}"><i style="width:${top ? Math.max(1.5, (100 * x[value]) / top) : 0}%"></i></div></div>`).join("")}</div>`;
}

function bars(items, { value, label, tip }) {
  if (!items.length) return '<p class="faint">Aucune donnée.</p>';
  const max = Math.max(...items.map((x) => x[value]), 0.0001);
  const every = Math.ceil(items.length / 16);
  return `<div class="bars">${items.map((x, i) => `<div class="b" ${tipAttr(tip(x))}>
    <i style="height:${Math.max(3, (88 * x[value]) / max)}%"></i><small>${i % every === 0 ? esc(label(x)) : "&nbsp;"}</small></div>`).join("")}</div>`;
}

function sparkline(values) {
  if (values.length < 2) return "";
  const W = 84, H = 28, max = Math.max(...values, 0.0001), min = Math.min(...values);
  const pts = values.map((v, i) => [(i * W) / (values.length - 1), H - 3 - ((H - 6) * (v - min)) / (max - min || 1)]);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">
    <path d="${d} L${W},${H} L0,${H} Z" style="fill:var(--accent-soft)"/><path d="${d}" fill="none" style="stroke:var(--accent)" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}
const meter = (pct) => `<div class="mini-meter"><i style="width:${Math.min(100, pct)}%"></i></div>`;
const kpi = (ic, label, value, foot, extra = "") => `<div class="kpi"><span class="kpi-label">${icon(ic)}${esc(label)}</span>
  <div class="kpi-row"><span class="big-num">${value}</span>${extra}</div><span class="kpi-foot">${foot}</span></div>`;

// Courbe lissée (Catmull-Rom) avec halo, zone en dégradé et survol par point
let gradientSeq = 0;
function lineChart(values, labels, tip) {
  const W = 640, H = 210, L = 34, R = 8, T = 14, B = 26;
  const n = values.length;
  if (!n) return '<p class="faint">Aucune donnée.</p>';
  const rawMax = Math.max(...values, 1);
  const step = Math.pow(10, Math.floor(Math.log10(rawMax)));
  const max = Math.ceil(rawMax / step) * step;
  const x = (i) => L + (n === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (n - 1));
  const y = (v) => T + (H - T - B) * (1 - v / max);
  const pts = values.map((v, i) => [x(i), y(v)]);
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 0; i < n - 1; i++) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, Math.min(H - B, p1[1] + (p2[1] - p0[1]) / 6)];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, Math.min(H - B, p2[1] - (p3[1] - p1[1]) / 6)];
    d += ` C${c1[0]},${c1[1]} ${c2[0]},${c2[1]} ${p2[0]},${p2[1]}`;
  }
  const id = `g${++gradientSeq}`;
  const grid = [0, 0.5, 1].map((f) => {
    const gy = y(max * f);
    return `<line x1="${L}" x2="${W - R}" y1="${gy}" y2="${gy}" style="stroke:var(--grid)" stroke-dasharray="${f ? "3 5" : ""}"/>
      <text x="${L - 8}" y="${gy + 4}" text-anchor="end">${fmt(max * f, 0)}</text>`;
  }).join("");
  const every = Math.ceil(n / 12);
  const xl = labels.map((l, i) => (i % every === 0 ? `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${esc(l)}</text>` : "")).join("");
  const slot = (W - L - R) / Math.max(n - 1, 1);
  const hov = pts.map(([px, py], i) => `<g class="hv" ${tipAttr(tip(i))}>
    <rect class="hl" x="${px - 9}" y="${T}" width="18" height="${H - T - B}" rx="9" style="fill:var(--accent-soft)"/>
    <line x1="${px}" x2="${px}" y1="${T}" y2="${H - B}" style="stroke:var(--line-2)"/>
    <circle cx="${px}" cy="${py}" r="5" style="fill:var(--card);stroke:var(--accent)" stroke-width="2.5"/>
    <rect x="${px - slot / 2}" y="0" width="${slot}" height="${H}" fill="transparent"/></g>`).join("");
  return `<div class="line-chart"><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" style="stop-color:var(--accent);stop-opacity:.35"/><stop offset="1" style="stop-color:var(--accent);stop-opacity:0"/></linearGradient></defs>
    ${grid}${xl}
    <path d="${d} L${pts[n - 1][0]},${H - B} L${pts[0][0]},${H - B} Z" fill="url(#${id})"/>
    <path class="glow" d="${d}" fill="none" style="stroke:var(--accent)" stroke-width="2.4" stroke-linecap="round"/>
    ${hov}</svg></div>`;
}

// Jauge semi-circulaire en points
function gauge(pct, label) {
  const cx = 160, cy = 160, rings = [96, 108, 120, 132, 144];
  let dots = "";
  rings.forEach((r, ri) => {
    const count = Math.round((Math.PI * r) / 11);
    for (let k = 0; k <= count; k++) {
      const f = k / count;
      const a = Math.PI * (1 - f);
      const on = f <= pct / 100;
      const op = on ? 0.45 + 0.55 * (ri / (rings.length - 1)) : 1;
      dots += `<circle cx="${(cx + r * Math.cos(a)).toFixed(1)}" cy="${(cy - r * Math.sin(a)).toFixed(1)}" r="3.1" style="fill:${on ? "var(--accent)" : "var(--card-3)"};opacity:${op.toFixed(2)}"/>`;
    }
  });
  return `<div class="gauge" role="img" aria-label="${esc(label)} : ${fmt(pct)} %"><svg viewBox="0 0 320 168">${dots}</svg>
    <div class="center"><div class="hero-num">${fmt(pct, 0)}<small>%</small></div></div></div>
    <div class="gauge"><div class="scale"><span>0 %</span><span>100 %</span></div></div>`;
}

function heatmap(grid) {
  const max = Math.max(...grid.flat(), 1);
  let html = '<div class="heat"><span></span>' + Array.from({ length: 24 }, (_, h) => `<span class="lbl">${h % 2 === 0 ? h + "h" : ""}</span>`).join("");
  grid.forEach((row, wd) => {
    html += `<span class="lbl y">${WEEKDAYS[wd]}</span>` + row.map((v, h) => {
      const share = v / max;
      const bg = v > 0 ? `color-mix(in oklab, var(--accent) ${Math.round(12 + 88 * share)}%, var(--card-2))` : "var(--card-2)";
      return `<span class="c" style="background:${bg}" ${tipAttr(`<b>${WEEKDAYS[wd]} ${h}h-${h + 1}h</b><br><span class="k">${fmt(v / 60)} h actives cumulées</span>`)}></span>`;
    }).join("");
  });
  const ramp = [0, 0.25, 0.5, 0.75, 1].map((s) => `<i style="background:${s ? `color-mix(in oklab, var(--accent) ${Math.round(12 + 88 * s)}%, var(--card-2))` : "var(--card-2)"}"></i>`).join("");
  return html + `</div><div class="between" style="margin-top:14px"><span class="faint" style="font-size:11px">Heures actives cumulées sur les postes filtrés</span>
    <span class="legend-ramp">moins <span>${ramp}</span> plus</span></div>`;
}

function flow(steps, click = false) {
  return `<div class="flow">${steps.map((s) => `<span class="step ${click ? "click" : ""}">${esc(s)}</span>`).join(`<span class="arrow">${icon("right")}</span>`)}</div>`;
}

function patternList(patterns, { limit = 99 } = {}) {
  if (!patterns.length) return '<p class="faint">Pas encore assez de répétitions sur cette période. Revenez après quelques heures de collecte.</p>';
  const max = Math.max(...patterns.map((p) => p.automation_score), 0.0001);
  return `<div class="seq-list">${patterns.slice(0, limit).map((p, i) => `<div class="seq">
    <span class="rank">${i + 1}</span>
    <div>${flow(p.steps)}
      <div class="meta"><span><b>${fmt(p.per_agent_day)}×</b> / jour-poste</span><span><b>${fmt(p.median_minutes)} min</b> par passage</span>
      <span><b>${fmt(p.occurrences, 0)}</b> occurrences</span><span><b>${p.agents}</b> poste${p.agents > 1 ? "s" : ""}</span><span><b>${fmt(p.total_hours)} h</b> cumulées</span>
      ${p.manual_rekeying ? `<span class="badge hot">${icon("copy")} ${fmt(p.copies_per_occurrence)} copie(s) par passage</span>` : ""}
      ${p.kind === "aller-retour" ? '<span class="badge">aller-retour</span>' : ""}</div></div>
    <div class="score" ${tipAttr("Score d'automatisation : temps cumulé × régularité × copier-coller × nombre de postes")}>
      <b>${fmt(p.automation_score, 0)}</b><small>score</small><div class="track solid"><i style="width:${(100 * p.automation_score) / max}%"></i></div></div>
  </div>`).join("")}</div>`;
}

function clickSequenceList(seqs) {
  if (!seqs.length) return '<p class="faint">Aucune procédure répétée détectée.</p>';
  return `<div class="seq-list">${seqs.map((p, i) => `<div class="seq">
    <span class="rank">${i + 1}</span>
    <div>${flow(p.steps, true)}<div class="meta"><span><b>${fmt(p.per_agent_day)}×</b> / jour-poste</span>
      <span><b>${fmt(p.median_seconds, 0)} s</b> par passage</span><span><b>${fmt(p.occurrences, 0)}</b> occurrences</span><span><b>${p.agents}</b> poste${p.agents > 1 ? "s" : ""}</span></div></div>
    <div class="score"><b>${fmt(p.total_hours)}</b><small>heures</small></div></div>`).join("")}</div>`;
}

function flowRows(transfers, activities = []) {
  if (!transfers.length) return '<p class="faint">Aucun copier-coller entre outils détecté.</p>';
  const cat = Object.fromEntries(activities.map((a) => [a.label, a.category]));
  const max = Math.max(...transfers.map((t) => t.count));
  return `<div class="flows">${transfers.map((t) => `<div class="flowrow" ${tipAttr(`<b>${esc(t.source)} → ${esc(t.target)}</b><br><span class="k">${fmt(t.count, 0)} transferts · ${fmt(t.per_agent_day)} par jour-poste · ${t.agents} poste(s)</span>`)}>
    <div class="app">${avatar(t.source, cat[t.source])}<span>${esc(t.source)}</span></div><span class="arrow">${icon("right")}</span>
    <div class="app">${avatar(t.target, cat[t.target])}<span>${esc(t.target)}</span></div>
    ${inlineBar(t.count, max)}<b>${fmt(t.count, 0)}</b></div>`).join("")}</div>`;
}

const dayLabel = (iso) => `${iso.slice(8)}/${iso.slice(5, 7)}`;
const emptyState = () => `<div class="empty view-in"><h2>Aucune donnée pour l'instant</h2>
  <p>Installez l'agent sur les postes (menu <b>Paramètres</b>) puis revenez dans quelques minutes.<br>Pour une démonstration : <code>python -m workprint_server demo</code></p></div>`;

// -- vues ----------------------------------------------------------------------
const VIEWS = {
  async overview() {
    const o = await api("/api/admin/overview");
    if (!o.agent_days) return emptyState();
    const top = o.top_rekeying || o.top_patterns[0];
    const hours = o.hourly.map((v, h) => ({ v, h })).filter((x, i, a) => a.slice(0, i + 1).some((y) => y.v > 0) && a.slice(i).some((y) => y.v > 0));
    const hourly = hours.length ? hours : o.hourly.map((v, h) => ({ v, h })).slice(8, 19);
    const segs = Array.from({ length: 5 }, (_, i) => `<i class="${o.rekeying_share >= (i + 1) * 20 - 10 ? "on" : ""}"></i>`).join("");
    const days = o.daily.length || 1;
    const peak = o.daily.reduce((a, b) => (b.active_hours > (a?.active_hours ?? -1) ? b : a), null);
    return `<div class="grid view-in">
      <section class="card s12 kpis">
        ${kpi("clock", "Temps actif mesuré", `${fmt(o.active_hours, 0)}<small>h</small>`, `${o.agent_days} jours-poste · ${o.agents_active} poste${o.agents_active > 1 ? "s" : ""}`, sparkline(o.daily.map((d) => d.active_hours)))}
        ${kpi("activity", "Par poste et par jour", `${fmt(o.hours_per_agent_day)}<small>h</small>`, `${fmt(o.idle_hours, 0)} h d'inactivité au total`)}
        ${kpi("repeat", "Temps répétitif", `${fmt(o.repetitive_share, 0)}<small>%</small>`, "dans des enchaînements récurrents", meter(o.repetitive_share))}
        ${kpi("copy", "Avec ressaisie", `${fmt(o.rekeying_share, 0)}<small>%</small>`, `${fmt(o.rekeying_hours, 0)} h · ${fmt(o.copies_per_agent_day)} copies / jour-poste`, meter(o.rekeying_share))}
        ${kpi("swap", "Changements d'outil", `${fmt(o.switches_per_hour)}<small>/h</small>`, "fragmentation du travail")}
        ${kpi("cloud", "Outils et SaaS", `${o.distinct_activities}`, `dont ${o.distinct_saas} services en ligne`)}
      </section>

      ${card("Heures actives par jour", `
        <div class="chart-meta">
          <div><span>Moyenne / jour</span><b>${fmt(o.active_hours / days)} h</b></div>
          <div><span>Jour le plus chargé</span><b>${peak ? `${dayLabel(peak.date)} · ${fmt(peak.active_hours)} h` : "-"}</b></div>
          <div><span>Période</span><b>${o.period.from ? `${dayLabel(o.period.from)} → ${dayLabel(o.period.to)}` : "-"}</b></div>
        </div>
        ${bars(o.daily, { value: "active_hours", label: (d) => dayLabel(d.date), tip: (d) => `<b>${dayLabel(d.date)}</b><br>${fmt(d.active_hours)} h actives<br><span class="k">${d.agents} poste(s) · ${fmt(d.idle_hours)} h d'inactivité</span>` })}`,
        { span: 8, sub: "Total de tous les postes filtrés" })}
      <section class="card s4 insight">
        <div class="between"><span class="tag">${icon("sparkle")} Insight</span></div>
        <div><div class="hero-num">${fmt(o.rekeying_share, 0)}%</div>
          <h3>du temps actif part dans des tâches répétitives avec copier-coller</h3>
          <p>${top ? `Premier candidat : ${esc(top.steps.join(" → "))}, ${fmt(top.per_agent_day)} fois par jour et par poste, ${fmt(top.total_hours)} h cumulées.` : "Pas encore de séquence répétée détectée."}</p>
          <div class="progress">${segs}</div></div>
        <button class="btn small" data-tab="repetitive">Voir les candidats ${icon("right")}</button>
      </section>

      ${card("Une journée type", lineChart(hourly.map((x) => x.v), hourly.map((x) => `${x.h}h`), (i) => `<b>${hourly[i].h}h-${hourly[i].h + 1}h</b><br>${fmt(hourly[i].v)} min actives<br><span class="k">en moyenne par poste et par jour</span>`),
        { span: 6, sub: "Minutes actives par heure, en moyenne par poste et par jour" })}
      ${card("Temps répétitif", gauge(o.repetitive_share, "Temps en enchaînements répétitifs") +
        `<p class="sub" style="text-align:center;margin:12px auto 0">Séquences d'outils revenant au moins 4 fois. Dont <b style="color:var(--ink)">${fmt(o.rekeying_hours, 0)} h</b> avec copier-coller.</p>`,
        { span: 3 })}
      ${card("Temps par catégorie", hlist(o.categories.slice(0, 7), { label: "category", value: "hours", tip: (c) => `<b>${esc(c.category)}</b><br>${fmt(c.hours)} h · ${fmt(c.share)} % du temps` }), { span: 3 })}

      ${card("Top candidats à l'automatisation", patternList(o.top_patterns, { limit: 5 }), { span: 7, sub: "Classés par score : temps cumulé, régularité, copier-coller et postes concernés.", action: linkTo("repetitive") })}
      ${card("Flux de copier-coller", flowRows(o.top_transfers, o.top_activities), { span: 5, sub: "Copie dans un outil, puis passage à un autre dans les 2 minutes.", action: linkTo("repetitive") })}

      ${card("Outils les plus utilisés", hlist(o.top_activities.slice(0, 10), { label: "label", value: "hours", solid: true, cols: true, tip: (a) => `<b>${esc(a.label)}</b><br>${fmt(a.hours)} h · ${a.agents} poste(s)<br><span class="k">${fmt(a.minutes_per_agent_day)} min par jour-poste</span>` }), { span: 12, action: linkTo("tools") })}
    </div>`;
  },

  async repetitive() {
    const minOcc = $("#min-occ")?.value || 4;
    const [d, acts] = await Promise.all([api(`/api/admin/patterns?min_occurrences=${minOcc}`), api("/api/admin/activities")]);
    const control = `<label class="field">Occurrences min. <input type="number" id="min-occ" value="${esc(minOcc)}" min="2" style="width:46px"></label>`;
    const clicks = d.click_actions.length
      ? card("Procédures répétées (suites de clics)", clickSequenceList(d.click_sequences.slice(0, 12)), { span: 8, sub: "Mêmes suites d'actions d'interface : les procédures manuelles les plus précises à automatiser (RPA, macro, intégration)." }) +
        card("Actions les plus fréquentes", hlist(d.click_actions.slice(0, 12).map((a) => ({ ...a, name: `${a.activity} · ${a.action}` })), { label: "name", value: "count", suffix: "", solid: true, tip: (a) => `<b>${esc(a.name)}</b><br>${fmt(a.count, 0)} clics · ${fmt(a.per_agent_day)} par jour-poste` }), { span: 4 })
      : card("Procédures (suites de clics)", `<p class="faint">La capture des clics est désactivée ou n'a encore rien remonté. Elle s'active dans Paramètres → Données collectées.</p>`, { span: 12 });
    return `<div class="grid view-in">
      ${card("Séquences d'outils répétitives", patternList(d.patterns), { span: 8, sub: "Enchaînements de 2 à 4 outils tenant en moins de 15 minutes.", action: control })}
      ${card("Flux de copier-coller", flowRows(d.transfers.slice(0, 15), acts.activities), { span: 4, sub: "Une copie suivie du passage à un autre outil dans les 2 minutes : indice fort de ressaisie." })}
      ${clicks}</div>`;
  },

  async tools() {
    const d = await api("/api/admin/activities");
    const max = Math.max(...d.activities.map((a) => a.hours), 0);
    return `<div class="grid view-in">
      ${card("Catégories", hlist(d.categories, { label: "category", value: "hours", cols: true, tip: (c) => `<b>${esc(c.category)}</b><br>${fmt(c.hours)} h · ${fmt(c.share)} %` }), { span: 8 })}
      ${card("Types de documents", hlist(d.documents.slice(0, 8).map((x) => ({ ...x, name: "." + x.ext })), { label: "name", value: "hours", solid: true, tip: (x) => `<b>${esc(x.name)}</b><br>${fmt(x.hours)} h · ${fmt(x.segments, 0)} ouvertures` }), { span: 4, sub: "Déduits du titre des fenêtres" })}
      ${card("Tous les outils et activités", table(["Outil / activité", "Catégorie", "Volume", "Heures", "Part", "Postes", "min / jour-poste"],
        d.activities.map((a) => [`<div class="name-cell">${avatar(a.label, a.category)}<div>${esc(a.label)}<div class="sub-line">${esc(a.apps.join(", "))}</div></div></div>`,
          `<span class="badge">${esc(a.category)}</span>`, inlineBar(a.hours, max), fmt(a.hours), fmt(a.share) + " %", a.agents, fmt(a.minutes_per_agent_day)]), [3, 4, 5, 6]),
        { span: 12, sub: "Les sites reconnus dans le navigateur apparaissent comme « (web) ». Les outils inconnus sont à nommer dans Étiquetage.", cls: "flush" })}
    </div>`;
  },

  async saas() {
    const noise = $("#noise")?.checked;
    const rows = await api("/api/admin/domains" + (noise ? "?noise=true" : ""));
    const days = Math.max(...rows.map((r) => r.days), 1);
    const tile = (r) => `<div class="tile" ${tipAttr(`<b>${esc(r.label)}</b><br><span class="k">${esc(r.domains.join(", "))}</span>`)}>
      <div class="head">${avatar(r.label, r.category)}<div style="min-width:0"><b>${esc(r.label)}</b><small>${esc(r.category)}${r.labeled ? "" : " · à étiqueter"}</small></div></div>
      <div class="nums"><span><b>${r.agents}</b>postes</span><span><b>${r.days}</b>jours</span><span><b>${fmt(r.samples, 0)}</b>échantillons</span></div>
      <div class="dots">${Array.from({ length: days }, (_, i) => `<i class="${i < r.days ? "on" : ""}"></i>`).join("")}</div>
      <small class="faint">via ${esc(r.apps.join(", "))}</small></div>`;
    const ext = rows.filter((r) => !r.lan), lan = rows.filter((r) => r.lan);
    const toggle = `<label class="field" style="cursor:pointer"><input type="checkbox" id="noise" ${noise ? "checked" : ""}> trafic système</label>`;
    return `<div class="grid view-in">
      ${card(`Services en ligne · ${ext.length}`, ext.length ? `<div class="tiles">${ext.slice(0, 48).map(tile).join("")}</div>` : '<p class="faint">Aucun service détecté.</p>',
        { span: 12, sub: "Connexions observées toutes les 30 s, par application. Les points indiquent les jours d'utilisation.", action: toggle })}
      ${card(`Serveurs internes (réseau local) · ${lan.length}`, lan.length ? `<div class="tiles">${lan.map(tile).join("")}</div>` : '<p class="faint">Aucun serveur interne détecté.</p>',
        { span: 12, sub: "Serveurs de fichiers, ERP ou bases installés dans l'entreprise. Nommez-les dans Étiquetage." })}
    </div>`;
  },

  async rhythms() {
    const d = await api("/api/admin/rhythms");
    const hourly = Array.from({ length: 24 }, (_, h) => d.heatmap.grid.reduce((s, row) => s + row[h], 0) / 60);
    const first = Math.max(0, hourly.findIndex((v) => v > 0) - 1);
    const last = Math.min(23, 23 - [...hourly].reverse().findIndex((v) => v > 0) + 1);
    const span = hourly.some((v) => v > 0) ? hourly.slice(first, last + 1) : hourly;
    const offset = hourly.some((v) => v > 0) ? first : 0;
    return `<div class="grid view-in">
      ${card("Activité par jour et par heure", heatmap(d.heatmap.grid), { span: 12 })}
      ${card("Profil horaire", lineChart(span, span.map((_, i) => `${i + offset}h`), (i) => `<b>${i + offset}h-${i + offset + 1}h</b><br>${fmt(span[i])} h actives cumulées`), { span: 7, sub: "Heures actives cumulées par heure de la journée" })}
      ${card("Actif par jour", bars(d.daily, { value: "active_hours", label: (x) => dayLabel(x.date), tip: (x) => `<b>${dayLabel(x.date)}</b><br>${fmt(x.active_hours)} h actives<br><span class="k">${fmt(x.idle_hours)} h d'inactivité · ${x.agents} poste(s)</span>` }), { span: 5 })}
    </div>`;
  },

  async people() {
    const d = await api("/api/admin/people");
    const named = d.mode === "named";
    const depts = d.departments.length ? `<div class="tiles">${d.departments.map((x) => `<div class="tile">
        <div class="head">${avatar(x.department, x.department)}<div><b>${esc(x.department)}</b><small>${x.agents} poste(s)</small></div></div>
        <div class="big-num">${fmt(x.hours, 0)}<small>h</small></div>
        <small class="faint">${esc(x.top.slice(0, 3).map((t) => t.label).join(" · "))}</small></div>`).join("")}</div>` : '<p class="faint">Aucune donnée.</p>';
    const maxH = Math.max(...d.people.map((p) => p.active_hours), 0);
    const rows = d.people.map((p) => [
      `<div class="name-cell">${avatar(p.name, p.department)}<div>${esc(p.name)}<div class="sub-line">${esc(p.department)}${named && p.machine ? " · " + esc(p.machine) : ""}</div></div></div>`,
      p.days, inlineBar(p.active_hours, maxH), fmt(p.active_hours), fmt(p.hours_per_day), fmt(p.switches_per_hour), fmt(p.copies_per_day),
      `<span class="muted">${esc(p.top_activities.join(", "))}</span>`,
      p.last_seen ? `<span class="muted">${new Date(p.last_seen * 1000).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}</span>` : "-",
      `<button class="btn danger small" data-erase="${esc(p.agent_id)}" data-name="${esc(p.name)}">Effacer</button>`]);
    return `<div class="grid view-in">
      ${card("Par service", depts, { span: 12, sub: named ? "" : `Les services de moins de ${esc(META?.min_group_size ?? 3)} personnes sont regroupés.` })}
      ${card(named ? "Postes (mode nominatif)" : "Postes (mode pseudonymisé)", table([named ? "Salarié" : "Identifiant", "Jours", "Volume", "h actives", "h / jour", "Changements / h", "Copies / jour", "Outils principaux", "Dernier contact", ""], rows, [1, 3, 4, 5, 6]),
        { span: 12, cls: "flush", sub: named ? "Noms affichés : mode nominatif actif, avec l'accord des salariés." : "Les salariés apparaissent sous un identifiant de service : leur nom n'est jamais transmis." })}
    </div>`;
  },

  async labels() {
    const [u, l] = await Promise.all([api("/api/admin/unlabeled"), api("/api/admin/labels")]);
    const opts = l.categories.map((c) => `<option>${esc(c)}</option>`).join("");
    const form = (kind, key, suggestion = "") => `<form class="inline-form" data-kind="${kind}" data-key="${esc(key)}">
      <input name="label" placeholder="Nom lisible" value="${esc(suggestion)}" required><select name="category">${opts}</select><button class="btn small">Enregistrer</button></form>`;
    return `<div class="grid view-in">
      ${card(`Applications non reconnues · ${u.apps.length}`, table(["Exécutable", "Heures", "Postes", "Exemples de titres", "Étiquette"],
        u.apps.map((a) => [`<code>${esc(a.key)}</code><div class="sub-line" style="margin-top:4px">${esc(a.app_name)}</div>`, fmt(a.hours), a.agents, `<span class="titles">${a.sample_titles.map(esc).join("<br>")}</span>`, form("app", a.key, a.app_name)]), [1, 2]),
        { span: 12, cls: "flush", sub: "Nommez et classez les logiciels métier : toutes les analyses sont recalculées immédiatement." })}
      ${card(`Domaines et serveurs non reconnus · ${u.domains.length}`, table(["Domaine / IP", "Postes", "Échantillons", "Applications", "Étiquette"],
        u.domains.map((x) => [`<code>${esc(x.key)}</code> ${x.lan ? '<span class="badge accent">réseau local</span>' : ""}`, x.agents, fmt(x.samples, 0), `<span class="muted">${esc(x.apps.join(", "))}</span>`, form("domain", x.key)]), [1, 2]), { span: 12, cls: "flush" })}
      ${card("Reconnaître un site dans le navigateur", `<form class="inline-form three" data-kind="title"><input name="key" placeholder="mot-clé du titre (ex. geodis)" required><input name="label" placeholder="Nom du service" required><select name="category">${opts}</select><button class="btn small">Ajouter</button></form>`,
        { span: 5, sub: "Si ce mot-clé apparaît dans le titre de l'onglet, le temps passé est attribué à ce service." })}
      ${card(`Étiquettes manuelles · ${l.manual.length}`, table(["Type", "Clé", "Étiquette", "Catégorie"], l.manual.map((m) => [esc({ app: "application", domain: "domaine", title: "titre" }[m.kind]), `<code>${esc(m.key)}</code>`, esc(m.label), `<span class="badge">${esc(m.category)}</span>`])), { span: 7, cls: "flush" })}
    </div>`;
  },

  async settings() {
    const m = await api("/api/admin/meta");
    const p = m.policy;
    const cmd = `powershell -ExecutionPolicy Bypass -File .\\install-agent.ps1 -ServerUrl "${m.server_url}" -EnrollToken "${m.enroll_token}" -AgentExe .\\WorkprintAgent.exe`;
    const tog = (k, label, help, disabled = false) => `<label class="toggle"><input type="checkbox" name="${k}" ${p[k] || disabled ? "checked" : ""} ${disabled ? "disabled" : ""}><span><b>${label}</b><small>${help}</small></span></label>`;
    const seen = m.agents.filter((a) => a.last_seen && Date.now() / 1000 - a.last_seen < 3600).length;
    return `<div class="grid view-in">
      ${card("Politique de collecte", `<form id="policy-form" class="form">
        <label>Entreprise</label><input name="org_name" value="${esc(p.org_name)}">
        <label>Finalité affichée</label><textarea name="purpose">${esc(p.purpose)}</textarea>
        <label>Contact RGPD</label><input name="contact" value="${esc(p.contact)}" placeholder="dpo@entreprise.fr">
        <div class="divider"></div>
        <label>Identification des salariés</label>
        <div class="choice-grid">
          <label class="choice"><input type="radio" name="privacy_mode" value="pseudonymized" ${p.privacy_mode === "pseudonymized" ? "checked" : ""}><b>A · Pseudonymisé</b>
            <small>Le nom n'est jamais transmis. Identifiant « Comptabilité-02 ». Services de moins de ${esc(m.min_group_size)} personnes regroupés. Recommandé.</small></label>
          <label class="choice"><input type="radio" name="privacy_mode" value="named" ${p.privacy_mode === "named" ? "checked" : ""}><b>B · Nominatif</b>
            <small>Nom, compte et poste visibles, pour préparer les entretiens. Exige un accord explicite et une information renforcée.</small></label>
        </div>
        <label>Titres des fenêtres</label>
        <select name="title_mode">
          <option value="redacted" ${p.title_mode === "redacted" ? "selected" : ""}>Expurgés : e-mails, numéros, montants et chemins effacés</option>
          <option value="full" ${p.title_mode === "full" ? "selected" : ""}>Complets</option>
          <option value="none" ${p.title_mode === "none" ? "selected" : ""}>Aucun : nom de l'application seulement</option></select>
        <label>Période d'audit</label><div class="row"><input type="date" name="audit_start" value="${esc(p.audit_start)}" style="width:auto"><span class="faint">→</span><input type="date" name="audit_end" value="${esc(p.audit_end)}" style="width:auto"><span class="faint" style="font-size:12px">la collecte s'arrête seule à la fin</span></div>
        <label>Services proposés</label><input name="departments" value="${esc(p.departments.join(", "))}">
        <div class="divider"></div>
        <label>Données collectées</label><div class="toggles">
          ${tog("_base", "Applications, fenêtres, temps actif, inactivité, verrouillage", "Toujours collecté : c'est la base de l'audit.", true)}
          ${tog("collect_network", "Services en ligne et serveurs contactés", "Noms de domaine par application.")}
          ${tog("collect_clipboard_events", "Évènements de copie", "Le fait qu'une copie a eu lieu, jamais son contenu.")}
          ${tog("collect_clicks", "Éléments cliqués", "Type d'élément et libellé des boutons, menus et onglets. Jamais le contenu d'un champ ou d'une liste.")}
        </div>
        <label>Applications exclues</label><input name="excluded_apps" value="${esc(p.excluded_apps.join(", "))}" placeholder="ex. keepass.exe, appli-banque.exe">
        <span></span><div class="row"><button class="btn">Enregistrer la politique</button><span id="policy-msg"></span></div>
      </form>`, { span: 8, sub: "Envoyée aux agents. Tout changement qui modifie l'information donnée aux salariés leur redemande leur accord." })}
      <div class="stack s4">
        ${card("État du déploiement", `<dl class="kv">
          <dt>Postes enrôlés</dt><dd>${m.agents.length}</dd>
          <dt>Actifs dans l'heure</dt><dd>${seen}</dd>
          <dt>Mode</dt><dd>${p.privacy_mode === "named" ? "B · nominatif" : "A · pseudonymisé"}</dd>
          <dt>Version de la politique</dt><dd>${esc(p.policy_version ?? "-")}</dd>
          <dt>Rétention des données</dt><dd>${esc(m.retention_days)} jours</dd></dl>`, { span: 12 })}
        ${card("Déployer l'agent", `<pre class="cmd">${esc(cmd)}</pre><p class="sub" style="margin-top:10px">Jeton d'enrôlement <code>${esc(m.enroll_token)}</code></p>`,
          { span: 12, sub: "Console PowerShell administrateur, à côté de install-agent.ps1 et WorkprintAgent.exe. Pour un parc : GPO, Intune ou deploy-fleet.ps1." })}
        ${card("Exports", `<div class="toggles"><a class="btn ghost" href="/report?${query()}" target="_blank">${icon("print")} Rapport d'audit imprimable</a>
          <a class="btn ghost" href="/api/admin/export.zip?${query()}">${icon("download")} Archive CSV (Excel)</a></div>`, { span: 12 })}
      </div>
    </div>`;
  },
};

// -- rendu et interactions -------------------------------------------------------
async function render() {
  const view = $("#view");
  const [title, sub] = TITLES[currentTab];
  $("#page-title").textContent = title;
  $("#page-sub").textContent = sub;
  $("#crumb-page").textContent = title;
  document.title = `${title} · Workprint`;
  view.innerHTML = '<div class="skeleton"></div>';
  try {
    view.innerHTML = await VIEWS[currentTab]();
  } catch (e) {
    view.innerHTML = `<div class="empty"><h2>Erreur</h2><p>${esc(e.message)}</p></div>`;
  }
  $("#report-link").href = `/report?${query()}`;
  $("#export-link").href = `/api/admin/export.zip?${query()}`;
}

function setTab(tab) {
  currentTab = tab;
  document.querySelectorAll("#nav [data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  history.replaceState(null, "", "#" + tab);
  window.scrollTo({ top: 0, behavior: "smooth" });
  render();
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("ts-theme", theme);
  $("#theme-toggle").innerHTML = icon(theme === "dark" ? "sun" : "moon");
}

function syncSidebar() {
  document.documentElement.classList.toggle("collapsed", localStorage.getItem("ts-side") === "1" || innerWidth < 900);
}
function toggleSidebar() {
  const collapsed = !document.documentElement.classList.contains("collapsed");
  localStorage.setItem("ts-side", collapsed ? "1" : "0");
  document.documentElement.classList.toggle("collapsed", collapsed);
}
window.addEventListener("resize", syncSidebar);

const isoDay = (d) => d.toLocaleDateString("sv-SE");
function applyPreset(range) {
  document.querySelectorAll("#presets button").forEach((b) => b.classList.toggle("active", b.dataset.range === range));
  if (range === "all") { $("#f-from").value = ""; $("#f-to").value = ""; }
  else {
    const to = new Date(), from = new Date();
    from.setDate(to.getDate() - (Number(range) - 1));
    $("#f-from").value = isoDay(from); $("#f-to").value = isoDay(to);
  }
  render();
}

async function loadMeta() {
  META = await api("/api/admin/meta");
  const org = META.policy.org_name;
  $("#org").textContent = org;
  $("#crumb-org").textContent = org;
  const named = META.policy.privacy_mode === "named";
  $("#status-card").classList.toggle("named", named);
  $("#status-mode").textContent = named ? "Mode B · nominatif" : "Mode A · pseudonymisé";
  const recent = META.agents.filter((a) => a.last_seen && Date.now() / 1000 - a.last_seen < 3600).length;
  $("#status-detail").textContent = `${META.agents.length} poste${META.agents.length > 1 ? "s" : ""} enrôlé${META.agents.length > 1 ? "s" : ""} · ${recent} actif${recent > 1 ? "s" : ""} dans l'heure`;
  $("#status-card").dataset.tip = `<b>${named ? "Mode B · nominatif" : "Mode A · pseudonymisé"}</b><br><span class="k">${esc($("#status-detail").textContent)}</span>`;
  const dept = $("#f-dept"), agent = $("#f-agent");
  const keepD = dept.value, keepA = agent.value;
  dept.innerHTML = '<option value="">Tous</option>' + META.departments.map((d) => `<option>${esc(d)}</option>`).join("");
  agent.innerHTML = '<option value="">Tous</option>' + META.agents.map((a) => `<option value="${esc(a.agent_id)}">${esc(a.name)}</option>`).join("");
  dept.value = keepD; agent.value = keepA;
  api("/api/admin/labels").then((l) => { CATEGORIES = l.categories; }).catch(() => {});
  api("/api/admin/unlabeled").then((u) => {
    const n = u.apps.length + u.domains.length;
    const pill = $("#unlabeled-count");
    pill.textContent = n;
    pill.classList.toggle("hidden", !n);
  }).catch(() => {});
}

// info-bulle unique, suit la souris (menu : seulement quand il est réduit)
const tip = $("#tip");
document.addEventListener("mousemove", (e) => {
  let el = e.target.closest?.("[data-tip]");
  if (el && el.closest(".side") && !document.documentElement.classList.contains("collapsed") && el.closest("#nav, #status-card")) el = null;
  if (!el) { tip.classList.remove("on"); return; }
  if (tip.dataset.src !== el.dataset.tip) { tip.innerHTML = el.dataset.tip; tip.dataset.src = el.dataset.tip; }
  const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
  let x = e.clientX + pad, y = e.clientY + pad;
  if (x + w > innerWidth - 8) x = e.clientX - w - pad;
  if (y + h > innerHeight - 8) y = e.clientY - h - pad;
  tip.style.left = x + "px"; tip.style.top = y + "px";
  tip.classList.add("on");
});
document.addEventListener("mouseleave", () => tip.classList.remove("on"));

document.addEventListener("click", async (e) => {
  const tab = e.target.closest("[data-tab]");
  if (tab) return setTab(tab.dataset.tab);
  const preset = e.target.closest("[data-range]");
  if (preset) return applyPreset(preset.dataset.range);
  if (e.target.closest("#theme-toggle")) return applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  if (e.target.closest("#collapse-toggle")) return toggleSidebar();
  const erase = e.target.closest("[data-erase]");
  if (erase && confirm(`Effacer définitivement toutes les données de « ${erase.dataset.name} » ?`)) {
    await api(`/api/admin/agents/${encodeURIComponent(erase.dataset.erase)}`, { method: "DELETE" });
    await loadMeta();
    render();
  }
});

window.addEventListener("hashchange", () => {
  const hash = location.hash.slice(1);
  if (VIEWS[hash] && hash !== currentTab) setTab(hash);
});

document.addEventListener("change", (e) => {
  if (e.target.matches("#f-from, #f-to")) document.querySelectorAll("#presets button").forEach((b) => b.classList.remove("active"));
  if (e.target.matches(".filters input, .filters select, #noise, #min-occ")) render();
});

document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  if (f.id === "policy-form") {
    const fd = new FormData(f);
    const list = (k) => fd.get(k).split(",").map((s) => s.trim()).filter(Boolean);
    const body = {
      org_name: fd.get("org_name"), purpose: fd.get("purpose"), contact: fd.get("contact"),
      privacy_mode: fd.get("privacy_mode"), title_mode: fd.get("title_mode"),
      audit_start: fd.get("audit_start"), audit_end: fd.get("audit_end"),
      departments: list("departments"), excluded_apps: list("excluded_apps").map((s) => s.toLowerCase()),
      collect_network: fd.has("collect_network"), collect_clipboard_events: fd.has("collect_clipboard_events"),
      collect_clicks: fd.has("collect_clicks"),
    };
    if (body.privacy_mode !== META.policy.privacy_mode &&
        !confirm(body.privacy_mode === "named"
          ? "Passer en mode NOMINATIF : chaque salarié devra redonner son accord, cette fois en sachant que son nom sera visible. Continuer ?"
          : "Passer en mode PSEUDONYMISÉ : les noms seront retirés au prochain contact de chaque agent. Continuer ?")) return;
    try {
      await api("/api/admin/policy", { method: "PUT", body: JSON.stringify(body) });
      $("#policy-msg").innerHTML = '<span class="ok">Enregistré. Les agents appliquent la politique sous une heure ; un nouvel accord est demandé si l\'information change.</span>';
      await loadMeta();
    } catch (err) {
      $("#policy-msg").innerHTML = `<span class="notice">${esc(err.message)}</span>`;
    }
    return;
  }
  if (f.dataset.kind) {
    const fd = new FormData(f);
    await api("/api/admin/labels", { method: "POST", body: JSON.stringify({
      kind: f.dataset.kind, key: fd.get("key") || f.dataset.key, label: fd.get("label"), category: fd.get("category"),
    }) });
    await loadMeta();
    render();
  }
});

(async function init() {
  applyTheme(document.documentElement.dataset.theme || "dark");
  document.querySelectorAll("#nav [data-icon]").forEach((b) => {
    b.insertAdjacentHTML("afterbegin", icon(b.dataset.icon));
    b.dataset.tip = esc(b.querySelector("span").textContent);
  });
  $("#collapse-toggle").innerHTML = icon("sidebar");
  $("#report-link").innerHTML = `${icon("print")} Rapport d'audit`;
  $("#export-link").innerHTML = `${icon("download")} Exporter CSV`;
  const hash = location.hash.slice(1);
  if (VIEWS[hash]) currentTab = hash;
  document.querySelectorAll("#nav [data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === currentTab));
  try { await loadMeta(); } catch (e) { /* affiché par render */ }
  try { CATEGORIES = (await api("/api/admin/labels")).categories; } catch (e) { /* couleurs par défaut */ }
  render();
})();
