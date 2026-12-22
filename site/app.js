"use strict";
/* Criée : site statique, sans dépendance. Données dans data/ (générées chaque heure). */

const VERDICT = {
  maintenant: "Vends maintenant",
  vite: "Vends vite",
  attends: "Attends",
  stable: "Prix stable : vends quand tu veux",
  correct: "Prix normal",
  insuffisant: "Pas assez de volume",
  marchand: "Vends au marchand",
  seul: "Personne n'en vend",
};
const VERDICT_ORDER = ["vite", "maintenant", "stable", "correct", "attends", "seul", "insuffisant", "marchand"];
const CONF = ["insuffisante", "faible", "moyenne", "bonne"];
const DAYS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"];
const DAYS_LONG = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"];
const ICON_URL = (name) => `https://render.worldofwarcraft.com/eu/icons/56/${name}.jpg`;
const ICON_FALLBACK = "data:image/svg+xml," + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 56 56"><rect width="56" height="56" fill="#2c2519"/>' +
  '<text x="28" y="36" font-size="24" text-anchor="middle" fill="#6b5a3c" font-family="Georgia">?</text></svg>');

const S = { meta: null, items: {}, house: null, index: {}, rows: [], byId: new Map(), shards: {}, view: null };

/* ---------- utilitaires ---------- */
const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const store = {
  get(k, d) { try { const v = localStorage.getItem("criee." + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("criee." + k, JSON.stringify(v)); } catch (e) { /* stockage indisponible */ } },
};

function money(c, opts = {}) {
  if (c === null || c === undefined || isNaN(c)) return '<span class="money">–</span>';
  c = Math.round(c);
  const neg = c < 0; c = Math.abs(c);
  const g = Math.floor(c / 10000), s = Math.floor((c % 10000) / 100), cu = c % 100;
  const parts = [];
  if (g) parts.push(`<span class="g">${g.toLocaleString("fr-FR")}</span>`);
  if (s && !(opts.short && g >= 100)) parts.push(`<span class="s">${s}</span>`);
  if ((cu || !parts.length) && !(opts.short && g)) parts.push(`<span class="c">${cu}</span>`);
  return `<span class="money">${neg ? "−" : ""}${parts.join("")}</span>`;
}
function moneyTxt(c) {
  if (c === null || c === undefined) return "–";
  c = Math.round(c);
  const g = Math.floor(c / 10000), s = Math.floor((c % 10000) / 100), cu = c % 100;
  return [g && g + "po", s && s + "pa", (cu || (!g && !s)) && cu + "pc"].filter(Boolean).join(" ");
}
function axisMoney(c) {
  if (c >= 10000) return (c / 10000).toLocaleString("fr-FR", { maximumFractionDigits: c >= 1000000 ? 0 : 1 }) + " po";
  if (c >= 100) return (c / 100).toLocaleString("fr-FR", { maximumFractionDigits: c >= 1000 ? 0 : 1 }) + " pa";
  return Math.round(c) + " pc";
}
const pct = (v, digits = 0) => v === null || v === undefined ? "–" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(digits).replace(".", ",")}\u00a0%`;
const num = (v) => v === null || v === undefined ? "–" : Number(v).toLocaleString("fr-FR", { maximumFractionDigits: 1 });
function ago(ts) {
  const m = Math.round((Date.now() / 1000 - ts) / 60);
  if (m < 1) return "à l'instant";
  if (m < 60) return `il y a ${m} min`;
  const h = Math.floor(m / 60);
  if (h < 48) return `il y a ${h} h`;
  return `il y a ${Math.floor(h / 24)} j`;
}
const dateFr = (d) => new Date(d + "T12:00:00Z").toLocaleDateString("fr-FR", { day: "numeric", month: "short" });

function itemInfo(id) {
  const i = S.items[id];
  return i ? { name: i[0], q: i[1], sp: i[2], icon: i[3] } : { name: `Objet ${id}`, q: 1, sp: 0, icon: null };
}
function iconImg(info, big) {
  const src = info.icon ? ICON_URL(info.icon) : ICON_FALLBACK;
  return `<img class="icon${big ? " big" : ""}" src="${src}" alt="" loading="lazy" onerror="this.onerror=null;this.src='${ICON_FALLBACK}'">`;
}
const itemLink = (id) => {
  const i = itemInfo(id);
  return `<a class="name q${i.q}" href="#/objet/${id}">${iconImg(i)}<span>${esc(i.name)}</span></a>`;
};
const badge = (v) => `<span class="badge v-${v}">${VERDICT[v] || v}</span>`;
const confDots = (c) => `<span class="conf" title="Confiance : ${CONF[c]}">${[1, 2, 3].map((i) => `<i class="${c >= i ? "on" : ""}"></i>`).join("")}</span>`;

async function getJSON(path) {
  const r = await fetch(path, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path} : ${r.status}`);
  return r.json();
}

/* ---------- chargement ---------- */
async function loadHouse(id) {
  S.house = id;
  store.set("house", id);
  if (!S.index[id]) S.index[id] = await getJSON(`data/index-${id}.json`);
  const idx = S.index[id];
  const cols = idx.cols;
  S.rows = idx.rows.map((r) => Object.fromEntries(cols.map((c, i) => [c, r[i]])));
  S.byId = new Map(S.rows.map((r) => [r.id, r]));
  renderHouses();
  renderFresh();
}
async function shard(id) {
  const k = `${S.house}/${id % S.meta.shards}`;
  if (!S.shards[k]) S.shards[k] = await getJSON(`data/series/${k}.json`);
  return S.shards[k][id];
}
const extra = async (name) => { const k = "x/" + name; if (!S.shards[k]) S.shards[k] = await getJSON(`data/${name}.json`); return S.shards[k]; };
const ten = (v) => Math.min(9, Math.max(1, Math.round(v * 10)));
const signed = (v, d = 0) => `<span class="${v > 0.005 ? "up" : v < -0.005 ? "down" : ""}">${pct(v, d)}</span>`;
const house = () => S.meta.houses.find((h) => h.id === S.house) || S.meta.houses[0];

function renderHouses() {
  $("#houses").innerHTML = S.meta.houses.map((h) =>
    `<button data-h="${h.id}" class="${h.id === S.house ? "on" : ""}" title="Commission ${Math.round(h.cut * 100)} %">${esc(h.name)}</button>`).join("");
}
function renderFresh() {
  $("#credit").hidden = !S.meta.imported;
  const h = house();
  const el = $("#fresh");
  const old = Date.now() / 1000 - h.snapshot > 3 * 3600;
  el.className = "fresh" + (old ? " old" : "");
  el.textContent = `Relevé ${ago(h.snapshot)}` + (old ? " (prix à rafraîchir)" : "");
}

/* ---------- recherche ---------- */
function setupSearch() {
  const q = $("#q"), box = $("#results");
  let sel = -1, hits = [];
  const close = () => { box.hidden = true; sel = -1; };
  q.addEventListener("input", () => {
    const t = q.value.trim().toLowerCase();
    if (!t) return close();
    const asId = /^\d+$/.test(t) ? Number(t) : null;
    hits = [];
    for (const r of S.rows) {
      const n = itemInfo(r.id).name.toLowerCase();
      const score = r.id === asId ? -1 : n.startsWith(t) ? 0 : n.includes(t) ? 1 : 9;
      if (score < 9) hits.push([score, -(r.qty || 0), r]);
    }
    hits.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    hits = hits.slice(0, 12).map((h) => h[2]);
    box.innerHTML = hits.length ? hits.map((r, i) => {
      const info = itemInfo(r.id);
      return `<a href="#/objet/${r.id}" data-i="${i}">${iconImg(info)}<span class="q${info.q}">${esc(info.name)}</span><span class="r-price">${money(r.min)}</span></a>`;
    }).join("") : '<p class="empty" style="padding:.6rem">Aucun objet trouvé à cet HV.</p>';
    box.hidden = false; sel = -1;
  });
  q.addEventListener("keydown", (e) => {
    const links = [...box.querySelectorAll("a")];
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      sel = Math.max(0, Math.min(links.length - 1, sel + (e.key === "ArrowDown" ? 1 : -1)));
      links.forEach((a, i) => a.classList.toggle("sel", i === sel));
    } else if (e.key === "Enter") {
      const a = links[sel] || links[0];
      if (a) { location.hash = a.getAttribute("href"); q.blur(); close(); }
    } else if (e.key === "Escape") close();
  });
  box.addEventListener("click", () => { close(); q.value = ""; });
  document.addEventListener("click", (e) => { if (!e.target.closest(".search")) close(); });
}

/* ---------- graphiques ---------- */
function tip(html, x, y) {
  const t = $("#tip");
  if (!html) { t.hidden = true; return; }
  t.innerHTML = html; t.hidden = false;
  const w = t.offsetWidth;
  t.style.left = Math.min(window.innerWidth - w - 8, x + 14) + "px";
  t.style.top = (y + 14) + "px";
}

/* lignes : [{y:[], color, dash, width, label}], bande : {lo:[], hi:[]}, barres : {y:[], color} */
function lineChart(el, { x, time, lines, band, bars, floor, labels, fmtY = axisMoney, height = 260 }) {
  const W = Math.max(320, el.clientWidth || 700), H = height, L = 54, R = 10, T = 10, B = bars ? 74 : 26;
  const plotH = H - T - B;
  const ys = [];
  lines.forEach((l) => l.y.forEach((v) => v != null && ys.push(v)));
  if (band) band.hi.concat(band.lo).forEach((v) => v != null && ys.push(v));
  if (!ys.length) { el.innerHTML = '<p class="empty">Pas encore de données à afficher.</p>'; return; }
  let lo = Math.min(...ys), hi = Math.max(...ys);
  if (floor && floor > lo * 0.6 && floor < hi * 1.4) { lo = Math.min(lo, floor); hi = Math.max(hi, floor); }
  const pad = (hi - lo) * 0.08 || hi * 0.1 || 1;
  lo = Math.max(0, lo - pad); hi += pad;
  const n = x.length;
  // time : x = horodatages, placés à l'échelle (les relevés manquants laissent un trou)
  const frac = (i) => n <= 1 ? 0.5 : time ? (x[i] - x[0]) / (x[n - 1] - x[0]) : i / (n - 1);
  const X = (i) => L + frac(i) * (W - L - R);
  const Y = (v) => T + plotH - ((v - lo) / (hi - lo)) * plotH;
  const path = (arr) => {
    let d = "", pen = false;
    arr.forEach((v, i) => {
      if (v == null) { pen = false; return; }
      if (time && i && x[i] - x[i - 1] > 6 * 3600) pen = false;
      d += `${pen ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; pen = true;
    });
    return d;
  };
  let svg = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><g class="grid">`;
  for (let k = 0; k <= 4; k++) {
    const v = lo + ((hi - lo) * k) / 4, y = Y(v);
    svg += `<line x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text class="axis" x="${L - 6}" y="${y + 4}" text-anchor="end">${esc(fmtY(v))}</text>`;
  }
  svg += "</g>";
  const step = Math.max(1, Math.ceil(n / 7));
  for (let i = 0; i < n; i += step) svg += `<text class="axis" x="${X(i)}" y="${T + plotH + 15}" text-anchor="middle">${esc(labels[i])}</text>`;
  if (band) {
    let top = "", bot = "";
    const idx = band.hi.map((v, i) => (v != null && band.lo[i] != null ? i : -1)).filter((i) => i >= 0);
    idx.forEach((i, k) => { top += `${k ? "L" : "M"}${X(i)},${Y(band.hi[i])}`; });
    idx.slice().reverse().forEach((i) => { bot += `L${X(i)},${Y(band.lo[i])}`; });
    if (idx.length) svg += `<path d="${top}${bot}Z" fill="#d4a94a" opacity="0.13"/>`;
  }
  if (floor && floor >= lo && floor <= hi) svg += `<line x1="${L}" x2="${W - R}" y1="${Y(floor)}" y2="${Y(floor)}" stroke="#c8814e" stroke-dasharray="2 4" stroke-width="1.5"/>`;
  for (const l of lines) svg += `<path d="${path(l.y)}" fill="none" stroke="${l.color}" stroke-width="${l.width || 2}" ${l.dash ? `stroke-dasharray="${l.dash}"` : ""} stroke-linejoin="round" stroke-linecap="round"/>`;
  if (bars) {
    const bmax = Math.max(1, ...bars.y.map((v) => v || 0));
    const bw = Math.max(1.5, ((W - L - R) / Math.max(1, n)) * 0.7);
    const base = H - 8, bh = 34;
    svg += `<text class="axis" x="${L - 6}" y="${base - bh + 8}" text-anchor="end">${esc(num(bmax))}</text><text class="axis" x="${L - 6}" y="${base - 2}" text-anchor="end">0</text>`;
    bars.y.forEach((v, i) => {
      const x0 = Math.max(L, X(i) - bw / 2), x1 = Math.min(W - R, X(i) + bw / 2);
      if (v) svg += `<rect x="${x0}" y="${base - (v / bmax) * bh}" width="${Math.max(1, x1 - x0)}" height="${(v / bmax) * bh}" fill="#6b5a3c"/>`;
    });
  }
  svg += `<line class="cursor" x1="0" x2="0" y1="${T}" y2="${T + plotH}" stroke="#efe6d2" stroke-width="1" opacity="0"/>`;
  svg += `<rect x="${L}" y="0" width="${W - L - R}" height="${H}" fill="transparent" class="hit"/></svg>`;
  el.innerHTML = svg;
  const s = el.querySelector("svg"), cur = el.querySelector(".cursor");
  const onMove = (ev) => {
    const p = ev.touches ? ev.touches[0] : ev;
    const r = s.getBoundingClientRect();
    const xi = ((p.clientX - r.left) / r.width) * W;
    let i = 0;
    for (let k = 1; k < n; k++) if (Math.abs(X(k) - xi) < Math.abs(X(i) - xi)) i = k;
    cur.setAttribute("x1", X(i)); cur.setAttribute("x2", X(i)); cur.setAttribute("opacity", 0.35);
    let html = `<b>${esc(labels[i])}</b>`;
    for (const l of lines) if (l.y[i] != null) html += `<br><span style="color:${l.color}">●</span> ${esc(l.label)} : ${money(l.y[i])}`;
    if (band && band.lo[i] != null) html += `<br>Plus bas : ${money(band.lo[i])}`;
    if (bars && bars.y[i]) html += `<br>Ventes estimées : ${num(bars.y[i])}`;
    tip(html, p.clientX, p.clientY);
  };
  s.addEventListener("mousemove", onMove);
  s.addEventListener("touchmove", onMove, { passive: true });
  s.addEventListener("mouseleave", () => { tip(null); cur.setAttribute("opacity", 0); });
}

function rolling(arr, w) {
  return arr.map((_, i) => {
    const win = arr.slice(Math.max(0, i - w + 1), i + 1).filter((v) => v != null).sort((a, b) => a - b);
    if (win.length < Math.min(3, w)) return null;
    const m = win.length >> 1;
    return win.length % 2 ? win[m] : (win[m - 1] + win[m]) / 2;
  });
}

function barRow(values, labels, best, fmt, cls = "") {
  const vals = values.map((v) => (v == null ? null : v));
  const present = vals.filter((v) => v != null);
  if (!present.length) return '<p class="note">Pas encore assez de relevés.</p>';
  const mn = Math.min(...present), mx = Math.max(...present);
  const span = mx - mn || 1;
  const bars = vals.map((v, i) => v == null ? `<div class="na" title="${labels[i]} : pas assez de relevés"></div>`
    : `<div class="${i === best ? "best" : ""}" style="height:${15 + ((v - mn) / span) * 85}%" title="${labels[i]} : ${fmt(v)}"></div>`).join("");
  return `<div class="bars ${cls}">${bars}</div><div class="bar-labels ${cls}">${labels.map((l, i) => `<span>${i % (cls ? 1 : 3) === 0 ? l : ""}</span>`).join("")}</div>`;
}

/* ---------- vues ---------- */
function setTab(name) {
  document.querySelectorAll(".tabs a").forEach((a) => a.classList.toggle("on", a.dataset.tab === name));
}

function startBanner() {
  if (!S.meta.first_day) return "";
  const d = Math.floor((Date.now() - new Date(S.meta.first_day + "T00:00:00Z")) / 86400000);
  if (d >= 7) return "";
  return `<div class="banner">Historique en cours de constitution : ${d} jour${d > 1 ? "s" : ""} sur 7. Les conseils deviennent fiables après une semaine, et vraiment bons vers 4 semaines. Les prix actuels sont déjà justes.</div>`;
}

function table(rows, cols) {
  if (!rows.length) return '<p class="empty">Rien pour le moment.</p>';
  const head = cols.map((c) => `<th class="${c.cls || ""}">${c.t}</th>`).join("");
  const body = rows.map((r) => `<tr>${cols.map((c) => `<td class="${c.cls || ""}">${c.f(r)}</td>`).join("")}</tr>`).join("");
  return `<table class="list"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}
const COL = {
  name: { t: "Objet", f: (r) => itemLink(r.id) },
  verdict: { t: "Conseil", f: (r) => badge(r.verdict) },
  min: { t: "Plus bas", cls: "num", f: (r) => money(r.min) },
  price: { t: "Prix conseillé", cls: "num hide-sm", f: (r) => money(r.price) },
  net: { t: "Net / unité", cls: "num", f: (r) => money(r.net) },
  med30: { t: "Médiane 30 j", cls: "num hide-sm", f: (r) => money(r.med30) },
  trend: { t: "Tendance", cls: "num", f: (r) => `<span class="${r.trend > 0 ? "up" : r.trend < 0 ? "down" : ""}">${pct(r.trend)}</span>` },
  move: { t: "Prévu à 2-6 j", cls: "num", f: (r) => r.fc ? signed(r.fc[2]) : "–" },
  odds: { t: "Réussite", cls: "num hide-sm", f: (r) => r.fc ? `${Math.round(100 * Math.max(r.fc[0], r.fc[1]))} %` : "–" },
  qty: { t: "En vente", cls: "num hide-sm", f: (r) => num(r.qty) },
  sold: { t: "Ventes / jour", cls: "num hide-sm", f: (r) => num(r.sold_day) },
};

function viewHome() {
  setTab("home");
  const ok = S.rows.filter((r) => r.fc && r.min);
  // valeur en jeu : ce que le conseil change, sur une quantité vendable raisonnable
  const stake = (r) => Math.abs(r.fc[2]) * r.mkt * Math.min(r.sold_day || r.qty / 20, 40) * (Math.max(r.fc[0], r.fc[1]) - 0.4);
  const top = (v, n) => ok.filter((r) => v.includes(r.verdict)).sort((a, b) => stake(b) - stake(a)).slice(0, n);
  const h = house();
  return `${startBanner()}
  <div class="card"><h2>Hôtel des ventes ${esc(h.name)}</h2>
    <p class="note" style="margin:0">${num(h.items)} objets suivis · commission ${Math.round(h.cut * 100)} % · relevé ${ago(h.snapshot)}.
    Cherche un objet en haut, ou ajoute tes objets à <a href="#/liste">ta liste</a> pour suivre leur meilleur moment de vente.</p></div>
  <div class="card"><h2>Bon moment pour vendre</h2>
    <p class="note">Le prix baisse en général dans les jours suivants. « Réussite » : part des cas semblables où c'est arrivé.</p>
    ${table(top(["vite", "maintenant"], 20), [COL.name, COL.min, { ...COL.net, cls: "num hide-sm" }, COL.move, COL.odds, COL.qty])}</div>
  <div class="card"><h2>Mieux vaut attendre</h2><p class="note">Prix plus bas que d'habitude, qui remonte en général dans les jours suivants.</p>
    ${table(top(["attends"], 20), [COL.name, COL.min, { t: "Visé", cls: "num", f: (r) => money(r.target) }, { ...COL.move, cls: "num hide-sm" }, COL.odds, COL.qty])}</div>`;
}

async function viewPatches() {
  setTab("patchs");
  const [list, eff] = await Promise.all([extra("patches"), extra(`effects-${S.house}`)]);
  if (!list.length) return '<div class="card"><h2>Patchs</h2><p class="empty">Les notes de patch n\'ont pas encore été lues.</p></div>';
  let html = "", day = null;
  list.forEach((e, n) => {
    if (e.date !== day) { html += `${day ? "</div>" : ""}<div class="card"><h2>${dateFr(e.date)}</h2>`; day = e.date; }
    const w = (id) => Math.abs(eff[n][id] || 0) * Math.log10(10 + (S.byId.get(id)?.qty || 0));
    const pick = (ids, k) => ids.filter((id) => S.byId.has(id)).sort((a, b) => w(b) - w(a)).slice(0, k);
    const chips = [...e.ids.filter((id) => S.byId.has(id)), ...pick(e.wide, 8)]
      .map((id) => `<span class="pchip">${itemLink(id)}${eff[n][id] != null ? signed(eff[n][id]) : ""}</span>`).join("");
    html += `<div class="patch">${e.section ? `<div class="note">${esc(e.section)}</div>` : ""}<p lang="en">${esc(e.text)}</p>${chips ? `<div class="pchips">${chips}</div>` : ""}</div>`;
  });
  return `<div class="card"><h2>Veille des patchs</h2><p class="note" style="margin:0">Lignes des <a href="https://worldofwarcraft.blizzard.com/en-us/news/24315281" target="_blank" rel="noopener">notes officielles de Blizzard</a> qui touchent des objets de l'HV.
    Le pourcentage compare le prix médian des 4 jours suivants à celui des 4 jours précédents à l'HV ${esc(house().name)}. D'autres causes peuvent jouer en même temps.</p></div>${html}</div>`;
}

function viewList() {
  setTab("liste");
  const fav = store.get("fav", []);
  const rows = fav.map((id) => S.byId.get(id) || { id, verdict: "seul" });
  rows.sort((a, b) => VERDICT_ORDER.indexOf(a.verdict) - VERDICT_ORDER.indexOf(b.verdict) || (b.net || 0) - (a.net || 0));
  return `<div class="card"><h2>Ma liste</h2>
    <p class="note">Ajoute un objet avec l'étoile sur sa fiche. La liste est gardée dans ce navigateur.</p>
    ${fav.length ? table(rows, [COL.name, COL.verdict, COL.min, COL.price, COL.net, COL.trend]) : '<p class="empty">Ta liste est vide : cherche un objet et clique sur « Suivre ».</p>'}</div>`;
}

function viewMoves() {
  setTab("mouvements");
  const ok = S.rows.filter((r) => r.trend != null && r.conf >= 1 && (r.sold_day || 0) >= 1);
  const up = ok.filter((r) => r.trend > 0).sort((a, b) => b.trend - a.trend).slice(0, 20);
  const down = ok.filter((r) => r.trend < 0).sort((a, b) => a.trend - b.trend).slice(0, 20);
  return `${startBanner()}<p class="note">Évolution des 3 derniers jours par rapport aux 7 jours d'avant (objets qui se vendent au moins une fois par jour).</p>
  <div class="grid g2">
    <div class="card"><h2>En hausse</h2>${table(up, [COL.name, COL.min, COL.trend])}</div>
    <div class="card"><h2>En baisse</h2>${table(down, [COL.name, COL.min, COL.trend])}</div>
  </div>`;
}

/* bulletin de notes du modèle : ce qu'il prévoyait, ce qui est arrivé */
function reportCard(m) {
  const rep = m.report || [];
  if (!rep.length) return "";
  const range = (r) => r.lo == null ? `moins de ${pct(r.hi)}` : r.hi == null ? `plus de ${pct(r.lo)}` : `${pct(r.lo)} à ${pct(r.hi)}`;
  const part = (family, title) => {
    const rows = rep.filter((r) => r.family === family);
    return rows.length ? `<div><h3>${title}</h3>${table(rows, [
      { t: "Prévision", f: range }, { t: "A baissé", cls: "num", f: (r) => Math.round(r.down * 100) + " %" },
      { t: "A monté", cls: "num", f: (r) => Math.round(r.up * 100) + " %" }, { t: "Variation médiane", cls: "num", f: (r) => signed(r.move) },
      { t: "Cas", cls: "num hide-sm", f: (r) => num(r.n) }])}</div>` : "";
  };
  return `<div class="card"><h2>Les prévisions sont-elles fiables ?</h2>
    <p class="note">Chaque jour passé, le modèle a prévu le prix des 2 à 6 jours suivants avec seulement ce qui était connu ce jour-là. Voici ce qui est vraiment arrivé.</p>
    <div class="grid g2">${part("gros", "Matériaux et consommables, gros volume")}${part("petit", "Matériaux et consommables, petit volume")}${part("equip", "Équipement")}</div></div>`;
}

async function viewMarket() {
  setTab("marche");
  const m = await getJSON(`data/market-${S.house}.json`);
  const vals = m.cells.filter((v) => v != null);
  if (vals.length < 24) return `${reportCard(m)}<div class="card"><h2>Carte du marché</h2><p class="empty">Il faut quelques jours de relevés pour remplir la carte.</p></div>`;
  const mn = Math.min(...vals), mx = Math.max(...vals), span = mx - mn || 1;
  let html = '<div class="heat"><div></div>';
  for (let hh = 0; hh < 24; hh++) html += `<div>${hh % 3 === 0 ? hh + "h" : ""}</div>`;
  for (let d = 0; d < 7; d++) {
    html += `<div class="lab">${DAYS[d]}</div>`;
    for (let hh = 0; hh < 24; hh++) {
      const v = m.cells[d * 24 + hh], n = m.n[d * 24 + hh];
      if (v == null || n < 2) { html += `<div style="background:#1c1811" title="${DAYS_LONG[d]} ${hh}h : pas assez de relevés"></div>`; continue; }
      const t = (v - mn) / span;
      const col = `hsl(${30 + t * 15}, ${45 + t * 30}%, ${16 + t * 34}%)`;
      html += `<div style="background:${col}" title="${DAYS_LONG[d]} ${hh}h : ${pct(v - 1, 1)} par rapport à la semaine (${n} relevés)"></div>`;
    }
  }
  html += "</div>";
  return `${reportCard(m)}<div class="card"><h2>Quand le marché est-il le plus cher ?</h2>
    <p class="note">Pour chaque jour et chaque heure (heure de Paris) : prix médian de tous les objets par rapport à leur médiane de la semaine. Plus c'est clair, plus les prix sont hauts à ce moment-là.</p>${html}</div>`;
}

async function viewItem(id) {
  setTab("");
  const r = S.byId.get(id);
  const info = itemInfo(id);
  const fav = store.get("fav", []);
  const following = fav.includes(id);
  if (!r) return `<div class="card"><h2>${esc(info.name)}</h2><p class="empty">Aucune donnée pour cet objet à l'HV ${esc(house().name)}.</p></div>`;
  const sh = await shard(id) || {};
  const h = house();
  const notes = (sh.patches || []).length ? await Promise.all([extra("patches"), extra(`effects-${S.house}`)]) : null;
  const patchCard = notes ? `<div class="card"><h2>Patchs</h2>${sh.patches.slice(0, 8).map((n) => {
    const e = notes[0][n], v = notes[1][n][id];
    return `<div class="patch"><div class="note">${dateFr(e.date)}${e.section ? " · " + esc(e.section) : ""}${e.ids.includes(id) ? "" : " · vise ce type d'objet"}</div><p lang="en">${esc(e.text)}</p>${v != null ? `<div>Prix après ce patch : <b>${signed(v)}</b></div>` : ""}</div>`;
  }).join("")}<p class="note">Prix médian des 4 jours suivants par rapport aux 4 jours précédents. Notes officielles de Blizzard, en anglais.</p></div>` : "";
  const fresh = notes && sh.patches.map((n) => [notes[0][n], notes[1][n][id]])
    .find(([e, v]) => Date.now() - Date.parse(e.date) < 14 * 86400000 && Math.abs(v || 0) >= 0.12);
  const alert = fresh ? `<div class="warn">Le prix a changé de ${pct(fresh[1])} autour du patch du ${dateFr(fresh[0].date)} : l'ancien niveau peut ne pas revenir.</div>` : "";

  const [down, up, move, cases] = r.fc || [];
  const past = r.fc ? ` (${num(cases)} cas vérifiés). Prévu pour lui : ${pct(move)} d'ici 2 à 6 jours` : "";
  const why = {
    maintenant: `Dans des situations semblables, le prix a baissé ${ten(down)} fois sur 10${past}.`,
    vite: r.med7 < 0.93 * r.med30
      ? `Le prix glisse depuis plusieurs semaines : ${moneyTxt(r.med7)} en médiane cette semaine, ${moneyTxt(r.med30)} sur le mois. Attendre risque de te coûter.`
      : `Le prix baisse (${pct(r.trend)} en 3 jours) et il y a plus d'offre que d'habitude.`,
    attends: `Dans des situations semblables, le prix a remonté ${ten(up)} fois sur 10${past}.`,
    stable: "Le prix bouge très peu d'un jour à l'autre.",
    correct: r.fc && fresh && up >= 0.58 ? "Le prix est bas, mais un patch récent l'a fait chuter : attendre une remontée serait un pari." : r.fc ? `Rien à gagner à attendre ni à se presser : le prix a baissé ${ten(down)} fois sur 10 et monté ${ten(up)} fois sur 10 dans des situations semblables.` : "Le prix est dans la moyenne du mois.",
    insuffisant: "Trop peu d'exemplaires en vente, ou objet trop récent, pour prévoir le prix. Le prix conseillé se base sur les enchères du moment.",
    marchand: `À l'HV, une fois la commission (${Math.round(h.cut * 100)} %) et le dépôt payés, tu gagnerais moins que chez le marchand (${moneyTxt(info.sp)}).`,
    seul: "Aucune enchère en ce moment : tu fixes le prix. Le conseil se base sur la médiane du mois.",
  }[r.verdict] || "";
  const slots = r.vol != null && r.vol >= 0.15 ? {} : sh.slots || {};     // prix trop instable : créneau sans valeur
  const slotTxt = [
    slots.hour != null ? `meilleure heure : <b>${slots.hour} h</b> (${pct(slots.hour_gain, 1)})` : null,
    slots.day != null ? `meilleur jour : <b>${DAYS_LONG[slots.day]}</b> (${pct(slots.day_gain, 1)})` : null,
  ].filter(Boolean).join(" · ");

  const html = `
  <div class="item-head">${iconImg(info, true)}
    <div><h1 class="q${info.q}">${esc(info.name)}</h1>
      <div class="sub">HV ${esc(h.name)} · ${info.sp ? `prix marchand ${money(info.sp)}` : "sans prix marchand"} · <a href="https://www.wowhead.com/forever/item=${id}" target="_blank" rel="noopener">Wowhead</a></div></div>
    <button class="star ${following ? "on" : ""}" id="star">${following ? "★ Suivi" : "☆ Suivre"}</button>
  </div>
  <div class="grid g2">
    <div class="card verdict"><div>${badge(r.verdict)}</div>
      <div class="big">${r.verdict === "marchand" ? `Vends-le au marchand : ${money(info.sp)}` : r.verdict === "attends" && r.target ? `Attends, vise ${money(r.target)}` : r.price ? `Mets-le à ${money(r.price)}` : VERDICT[r.verdict]}</div>
      <div class="why">${why}</div>
      ${r.verdict === "attends" && r.price ? `<div>Si tu veux vendre tout de suite : ${money(r.price)}, soit <b>${money(r.net)}</b> net par unité.</div>` : r.net && r.verdict !== "marchand" ? `<div>Il te reste <b>${money(r.net)}</b> par unité une fois la commission payée.</div>` : ""}
      ${alert}
      <div class="note">Confiance ${CONF[r.conf]}${confDots(r.conf)} · ${sh.ndays || 0} jour${(sh.ndays || 0) > 1 ? "s" : ""} d'historique${slotTxt ? " · " + slotTxt : ""}</div>
    </div>
    <div class="card kv">
      <div><b>Plus bas maintenant</b>${money(r.min)}</div>
      <div><b>Prix du marché</b>${money(r.mkt)}</div>
      <div><b>Médiane 7 jours</b>${money(r.med7)}</div>
      <div><b>Médiane 30 jours</b>${money(r.med30)}</div>
      <div><b>En vente</b>${num(r.qty)}${sh.stock ? ` <span class="note">(${sh.stock > 1 ? "+" : ""}${Math.round((sh.stock - 1) * 100)} % / normale)</span>` : ""}</div>
      <div><b>Ventes estimées / jour</b>${num(r.sold_day)}</div>
      <div><b>Tendance 3 jours</b><span class="${r.trend > 0 ? "up" : r.trend < 0 ? "down" : ""}">${pct(r.trend)}</span></div>
      <div><b>Variabilité</b>${r.vol == null ? "–" : r.vol < 0.05 ? "faible" : r.vol < 0.15 ? "moyenne" : "forte"}</div>
    </div>
  </div>
  <div class="card"><h2>Historique <span class="seg" id="range"><button data-r="7">7 j</button><button data-r="30">30 j</button><button data-r="90">90 j</button></span></h2>
    <div class="chart" id="chart"></div>
    <div class="legend"><span style="--c:#d4a94a">Prix du marché</span><span style="--c:#efe6d2">Plus bas</span><span class="dash" style="--c:#6fa8ef">Médiane 7 j</span><span class="dash" style="--c:#c8814e">Prix marchand + frais</span><span style="--c:#6b5a3c">Ventes estimées</span></div>
    ${S.meta.imported ? '<p class="note">Avant le premier relevé de Criée : <a href="https://umbralmarket.com/forever" target="_blank" rel="noopener">Data by Umbral Market</a> (prix et stock, sans les ventes).</p>' : ""}
  </div>
  <div class="grid g2">
    <div class="card"><h2>Quand vendre ?</h2>
      <h3>Prix selon l'heure <span class="note">(heure de Paris)</span></h3>${barRow(sh.ph || [], [...Array(24).keys()].map((x) => x + "h"), slots.hour, (v) => pct(v - 1, 1))}
      <h3 style="margin-top:1rem">Prix selon le jour</h3>${barRow(sh.pd || [], DAYS, slots.day, (v) => pct(v - 1, 1), "d7")}
      <h3 style="margin-top:1rem">Ventes selon l'heure</h3>${barRow(sh.sh || [], [...Array(24).keys()].map((x) => x + "h"), null, (v) => num(v) + " par relevé")}
      <p class="note">Barres hachurées : pas encore assez de relevés (7 jours pour les heures, 3 semaines pour les jours).</p>
    </div>
    <div class="card"><h2>En vente maintenant</h2>${bookTable(sh.book || [], r.qty)}${sh.gear ? '<p class="note">Équipement : les versions à bonus aléatoire (« of the Bear »…) partagent le même numéro et sont mélangées ici. Compare avec ta version en jeu.</p>' : ""}</div>
  </div>
  ${patchCard}
  <div class="card"><h2>Calculette</h2>
    <div class="calc">
      <label>Quantité<input id="c-qty" type="number" min="1" value="${store.get("calcq", 20)}"></label>
      <label>Prix unitaire : po<input id="c-g" type="number" min="0" value="${r.price ? Math.floor(r.price / 10000) : 0}"></label>
      <label>pa<input id="c-s" type="number" min="0" max="99" value="${r.price ? Math.floor((r.price % 10000) / 100) : 0}"></label>
      <label>pc<input id="c-c" type="number" min="0" max="99" value="${r.price ? r.price % 100 : 0}"></label>
      <label>Durée<select id="c-dur"><option value="12">12 h</option><option value="24" selected>24 h</option><option value="48">48 h</option></select></label>
    </div>
    <div class="calc-out" id="c-out"></div>
  </div>`;
  return { html, after: () => afterItem(id, r, sh, info) };
}

function bookTable(book, total) {
  if (!book.length) return '<p class="empty">Aucune enchère en ce moment.</p>';
  const tot = book.reduce((a, b) => a + b[1], 0);
  const mx = Math.max(...book.map((b) => b[1]));
  let wall = -1;
  book.forEach((b, i) => {
    if (wall < 0 && i > 0 && (b[1] >= 0.2 * (total || tot) || b[0] >= book[i - 1][0] * 1.15)) wall = i;
  });
  let cum = 0;
  const rows = book.map((b, i) => {
    cum += b[1];
    return `<tr><td class="${i === wall ? "wall" : ""}">${money(b[0])}${i === wall ? " ◂ mur" : ""}</td><td class="num">${num(b[1])}<span class="barq" style="width:${(b[1] / mx) * 60}px"></span></td><td class="num hide-sm">${num(cum)}</td></tr>`;
  }).join("");
  return `<table class="list book"><thead><tr><th>Prix unitaire</th><th class="num">Quantité</th><th class="num hide-sm">Cumul</th></tr></thead><tbody>${rows}</tbody></table>
    <p class="note">${book.length > 1 ? `Les ${book.length} prix les plus bas.` : "Un seul prix en vente."} Un « mur » est un gros stock ou un saut de prix : se placer juste en dessous.</p>`;
}

function afterItem(id, r, sh, info) {
  $("#star").addEventListener("click", (e) => {
    let fav = store.get("fav", []);
    fav = fav.includes(id) ? fav.filter((x) => x !== id) : [...fav, id];
    store.set("fav", fav);
    const on = fav.includes(id);
    e.target.classList.toggle("on", on);
    e.target.textContent = on ? "★ Suivi" : "☆ Suivre";
  });
  const draw = (range) => {
    store.set("range", range);
    document.querySelectorAll("#range button").forEach((b) => b.classList.toggle("on", Number(b.dataset.r) === range));
    const el = $("#chart");
    const floor = r.floor && info.sp ? r.floor : null;
    if (range === 7 && sh.h && sh.h.t.length > 1) {
      const x = sh.h.t;
      const labels = x.map((t) => new Date(t * 1000).toLocaleString("fr-FR", { weekday: "short", hour: "2-digit", minute: "2-digit" }));
      lineChart(el, { x, time: true, labels, floor, lines: [
        { y: sh.h.mk, color: "#d4a94a", label: "Prix du marché", width: 2 },
        { y: sh.h.mn, color: "#efe6d2", label: "Plus bas", width: 1.2 },
      ], bars: { y: sh.h.s } });
    } else {
      const n = (sh.mk || []).length, t0 = Date.parse((sh.d0 || "2026-01-01") + "T12:00:00Z");
      const dates = Array.from({ length: n }, (_, i) => new Date(t0 + i * 86400000).toISOString().slice(0, 10));
      const k = Math.min(range, n);
      const sl = (a) => (a || []).slice(-k);
      const mk = sh.mk || [];
      const m7 = rolling(mk, 7).slice(-k);
      lineChart(el, { x: sl(dates), labels: sl(dates).map(dateFr), floor, band: { lo: sl(sh.mn), hi: sl(mk) }, lines: [
        { y: sl(mk), color: "#d4a94a", label: "Prix du marché", width: 2.2 },
        { y: sl(sh.mn), color: "#efe6d2", label: "Plus bas", width: 1 },
        { y: m7, color: "#6fa8ef", label: "Médiane 7 j", dash: "5 4", width: 1.5 },
      ], bars: { y: sl(sh.s) } });
    }
  };
  $("#range").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) draw(Number(b.dataset.r)); });
  draw(store.get("range", 30));
  window.onresize = () => draw(store.get("range", 30));

  const calc = () => {
    const q = Math.max(1, Number($("#c-qty").value) || 1);
    store.set("calcq", q);
    const p = Math.round((Number($("#c-g").value) || 0) * 10000 + (Number($("#c-s").value) || 0) * 100 + (Number($("#c-c").value) || 0));
    const dur = Number($("#c-dur").value);
    const h = house();
    const deposit = Math.max(1, Math.round(info.sp * S.meta.deposit_rate_12h * (dur / 12) * q));
    const gross = p * q, cut = Math.round(gross * h.cut), net = gross - cut, vendor = info.sp * q;
    $("#c-out").innerHTML = `<table class="list"><tbody>
      <tr><td>Vente à l'HV</td><td class="num">${money(gross)}</td></tr>
      <tr><td>Commission (${Math.round(h.cut * 100)} %)</td><td class="num">${money(-cut)}</td></tr>
      <tr><td><b>Tu touches</b></td><td class="num"><b>${money(net)}</b></td></tr>
      <tr><td>Dépôt avancé, rendu si ça se vend (estimation)</td><td class="num">${money(deposit)}</td></tr>
      <tr><td>Au marchand à la place</td><td class="num">${money(vendor)}</td></tr>
      <tr><td>Gain par rapport au marchand</td><td class="num ${net - vendor >= 0 ? "up" : "down"}">${money(net - vendor)}</td></tr>
    </tbody></table>`;
  };
  ["#c-qty", "#c-g", "#c-s", "#c-c", "#c-dur"].forEach((s) => $(s).addEventListener("input", calc));
  calc();
}

/* ---------- routeur ---------- */
async function route() {
  window.onresize = null;
  tip(null);
  const view = $("#view");
  const hash = location.hash.replace(/^#\/?/, "");
  const [page, arg] = hash.split("/");
  try {
    let out;
    if (page === "objet") out = await viewItem(Number(arg));
    else if (page === "liste") out = viewList();
    else if (page === "mouvements") out = viewMoves();
    else if (page === "patchs") out = await viewPatches();
    else if (page === "marche") out = await viewMarket();
    else out = viewHome();
    if (typeof out === "string") out = { html: out };
    view.innerHTML = out.html;
    if (out.after) out.after();
    if (page === "objet") document.title = `${itemInfo(Number(arg)).name} · Criée`;
    else document.title = "Criée · prix de l'HV de WoW Forever";
  } catch (e) {
    console.error(e);
    view.innerHTML = `<div class="card"><p class="empty">Impossible de charger ces données (${esc(e.message)}).</p></div>`;
  }
}

/* page laissée ouverte : on recharge les données quand un nouveau relevé est publié */
async function refresh() {
  if (document.hidden) return;
  try {
    const m = await getJSON("data/meta.json");
    if (m.generated === S.meta.generated) return;
    const items = await getJSON("data/items.json");
    S.meta = m; S.items = items; S.index = {}; S.shards = {};
    await loadHouse(S.house);
    const typing = document.activeElement && document.activeElement.tagName === "INPUT";
    if (!typing) route();
  } catch (e) { /* on réessaiera */ }
}

async function init() {
  try {
    S.meta = await getJSON("data/meta.json");
    S.items = await getJSON("data/items.json");
  } catch (e) {
    $("#view").innerHTML = '<div class="card"><h2>Pas encore de données</h2><p class="note">Le premier relevé n\'a pas encore eu lieu. Reviens dans une heure.</p></div>';
    return;
  }
  if (!S.meta.houses.length) { $("#view").innerHTML = '<p class="empty">Aucun hôtel des ventes relevé pour l\'instant.</p>'; return; }
  const saved = store.get("house", null);
  try {
    await loadHouse(S.meta.houses.some((h) => h.id === saved) ? saved : S.meta.houses[0].id);
  } catch (e) {
    $("#view").innerHTML = `<div class="card"><p class="empty">Impossible de charger les prix (${esc(e.message)}). Recharge la page.</p></div>`;
    return;
  }
  $("#houses").addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    await loadHouse(Number(b.dataset.h));
    route();
  });
  setupSearch();
  window.addEventListener("hashchange", route);
  setInterval(refresh, 5 * 60000);
  setInterval(renderFresh, 60000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  route();
}
init();
