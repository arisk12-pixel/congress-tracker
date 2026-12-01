// Congress Tracker : page statique alimentée par data.json (généré chaque jour par GitHub Actions).

const app = document.getElementById("app");
const state = { data: null, filter: "selected", sort: "excess" };

const CHECKS = {
  beats_index: "Bat le S&P 500",
  portfolio: "Portefeuille > seuil",
  copyable: "Publie vite (copiable)",
  active: "Actif sur 12 mois",
  history: "Historique ≥ 12 mois",
};
const SECTOR_FR = {
  defense: "défense", finance: "finance", real_estate_construction: "immobilier/BTP", health: "santé",
  energy: "énergie", utilities: "services publics", materials_mining: "matériaux/mines", tech: "tech",
  telecom_media: "télécoms/médias", transport: "transport", agriculture_food: "agri/alimentaire",
  retail_consumer: "distribution/conso", industrial: "industrie",
};

const pct = (x, signed = true) =>
  x == null ? "—" : `${signed && x > 0 ? "+" : ""}${(x * 100).toFixed(1).replace(".", ",")} %`;
const cls = (x) => (x == null ? "" : x >= 0 ? "pos" : "neg");
const usd = (x) => {
  if (x == null) return "—";
  if (x >= 1e6) return `${(x / 1e6).toFixed(1).replace(".", ",")} M$`;
  if (x >= 1e3) return `${Math.round(x / 1e3)} k$`;
  return `${Math.round(x)} $`;
};
const fmtDate = (s) => (s ? new Date(s + "T00:00:00").toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" }) : "—");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const who = (m) => [m.party, m.district, m.chamber === "senate" ? "Sénat" : "Chambre"].filter(Boolean).join(" · ");

async function load() {
  try {
    const resp = await fetch("data.json", { cache: "no-cache" });
    state.data = await resp.json();
  } catch {
    app.innerHTML = `<p class="empty">Impossible de charger les données.</p>`;
    return;
  }
  const d = state.data;
  document.getElementById("updated").textContent =
    `Mis à jour le ${new Date(d.generated_at).toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" })} · ${d.members.length} élus analysés`;
  route();
}

function route() {
  const slug = decodeURIComponent(location.hash.slice(1));
  const m = slug && state.data.members.find((x) => x.slug === slug);
  m ? renderMember(m) : renderList();
  window.scrollTo(0, 0);
}

// ---------- Liste ----------
function renderList() {
  const d = state.data;
  const c = d.criteria;
  let rows = d.members.filter((m) => state.filter === "all" || m.selected);
  const key = {
    excess: (m) => m.global.excess ?? -9,
    year: (m) => m.year.excess_delayed ?? -9,
    portfolio: (m) => m.portfolio_usd ?? 0,
    recent: (m) => m.last_disclosure ?? "",
  }[state.sort];
  rows = [...rows].sort((a, b) => (key(a) < key(b) ? 1 : key(a) > key(b) ? -1 : 0));
  const nSel = d.members.filter((m) => m.selected).length;

  app.innerHTML = `
    <div class="toolbar">
      <div class="seg" role="group" aria-label="Filtre">
        <button data-filter="selected" aria-pressed="${state.filter === "selected"}">Retenus (${nSel})</button>
        <button data-filter="all" aria-pressed="${state.filter === "all"}">Tous (${d.members.length})</button>
      </div>
      <label class="meta">Trier par
        <select id="sort">
          <option value="excess">Surperformance globale</option>
          <option value="year">Surperf. 12 mois (décalé)</option>
          <option value="portfolio">Portefeuille estimé</option>
          <option value="recent">Dernière déclaration</option>
        </select>
      </label>
    </div>
    <details class="criteria">
      <summary>Critères de sélection</summary>
      <ol>
        <li>Surperformance vs S&P 500 depuis le ${fmtDate(c.start_date)} &gt; ${pct(c.min_excess_return, false)}</li>
        <li>Portefeuille estimé &gt; ${usd(c.min_portfolio_usd)} (sous-estimé : seuls les titres achetés et déclarés depuis 2018 sont connus)</li>
        <li>Sur 12 mois, délai médian entre le trade et sa publication ≤ ${c.max_median_lag_days} jours (sinon on arrive trop tard pour copier)</li>
        <li>Au moins ${c.min_trades_12m} trades d'actions sur 12 mois</li>
        <li>Au moins ${Math.round((c.min_history_days ?? 365) / 30.4)} mois d'historique disponible (sinon les retours ne sont pas représentatifs)</li>
      </ol>
      <p>« Délai-ajusté » = le résultat si l'on avait acheté/vendu le jour de la <em>publication</em> de la déclaration :
        c'est ce que vous obtenez en copiant l'élu.</p>
    </details>
    <div class="cards">${rows.length ? rows.map(card).join("") :
      `<p class="empty">Aucun élu ne remplit tous les critères aujourd'hui. Voir « Tous ».</p>`}</div>`;

  app.querySelectorAll("[data-filter]").forEach((b) =>
    b.addEventListener("click", () => { state.filter = b.dataset.filter; renderList(); }));
  const sel = app.querySelector("#sort");
  sel.value = state.sort;
  sel.addEventListener("change", () => { state.sort = sel.value; renderList(); });
}

function card(m) {
  return `
  <a class="card" href="#${encodeURIComponent(m.slug)}">
    <div class="card-head"><span class="name">${esc(m.name)}</span><span class="meta">${esc(who(m))}</span></div>
    <div class="kpis">
      ${kpi("Surperf. globale", pct(m.global.excess), cls(m.global.excess))}
      ${kpi("12 mois réel / décalé", `${pct(m.year.ret)} / ${pct(m.year.ret_delayed)}`, "")}
      ${kpi("Portefeuille estimé", usd(m.portfolio_usd), "")}
      ${kpi("Trades en chevauchement", m.overlap_pct_12m == null ? "—" : pct(m.overlap_pct_12m, false), "")}
    </div>
    <div class="checks">${chips(m)}</div>
    ${m.truncated ? `<p class="warn">Historique partiel : données disponibles depuis le ${fmtDate(m.coverage_start)}.</p>` : ""}
    ${m.unknown_type_pct > 0.2 ? `<p class="warn">${pct(m.unknown_type_pct, false)} de ses trades ont un type illisible (déclarations scannées ou Sénat) : résultats moins fiables.</p>` : ""}
  </a>`;
}
// true = ✓, false = ✗, null = non applicable (ex. aucun achat sur 12 mois : écart réel/décalé incalculable).
const chips = (m) => Object.entries(CHECKS).map(([k, label]) => {
  const v = m.checks[k];
  if (v == null) return `<span class="chip" title="Pas assez de trades sur 12 mois pour le calculer">– ${label} (n/a)</span>`;
  return `<span class="chip ${v ? "ok" : "ko"}">${v ? "✓" : "✗"} ${label}</span>`;
}).join("");
const kpi = (label, value, c) => `<div class="kpi"><div class="label">${label}</div><div class="value ${c}">${value}</div></div>`;

// ---------- Fiche élu ----------
function renderMember(m) {
  const g = m.global, y = m.year;
  const sideOf = (t) => ((t.type || "").toLowerCase().startsWith("purchase") ? "buy" : (t.type || "").toLowerCase().startsWith("sale") ? "sell" : "other");
  app.innerHTML = `
    <a class="back" href="#">← Retour</a>
    <h1 class="name" style="font-size:22px;margin:4px 0 0">${esc(m.name)}</h1>
    <p class="meta" style="margin:2px 0 0">${esc(who(m))} · dernière déclaration ${fmtDate(m.last_disclosure)} ·
      <a href="${esc(m.tracefour_url)}" rel="noopener">fiche Tracefour</a></p>
    <div class="checks">${chips(m)}</div>
    ${m.truncated ? `<p class="warn">Historique partiel : l'API ne fournit que les 500 derniers trades. Les retours couvrent la période depuis le ${fmtDate(m.coverage_start)}.</p>` : ""}

    <section class="panel">
      <h2>Retour cumulé depuis le premier trade</h2>
      ${m.curve ? `<div class="legend">
          <span><span class="sw" style="border-color:var(--series-1)"></span>Réel (date du trade)</span>
          <span><span class="sw" style="border-color:var(--series-2)"></span>Délai-ajusté (date de publication)</span>
          <span><span class="sw" style="border-color:var(--bench);border-top-style:dashed"></span>S&P 500 (mêmes montants)</span>
        </div><div class="chart-wrap" id="chart"></div>` : `<p class="meta">Pas de courbe pour cet élu.</p>`}
    </section>

    <section class="panel">
      <h2>Indicateurs</h2>
      <table>
        <thead><tr><th></th><th class="num">Réel</th><th class="num">Délai-ajusté</th><th class="num">S&P 500</th></tr></thead>
        <tbody>
          <tr><td>Retour global</td><td class="num ${cls(g.ret)}">${pct(g.ret)}</td><td class="num ${cls(g.ret_delayed)}">${pct(g.ret_delayed)}</td><td class="num">${pct(g.bench)}</td></tr>
          <tr><td>Retour 12 mois</td><td class="num ${cls(y.ret)}">${pct(y.ret)}</td><td class="num ${cls(y.ret_delayed)}">${pct(y.ret_delayed)}</td><td class="num">${pct(y.bench)}</td></tr>
          <tr><td>Surperf. 12 mois</td><td class="num ${cls(y.excess)}">${pct(y.excess)}</td><td class="num ${cls(y.excess_delayed)}">${pct(y.excess_delayed)}</td><td class="num">—</td></tr>
        </tbody>
      </table>
      <p class="meta" style="margin-top:10px">${g.trades} trades d'actions pris en compte · ${usd(g.invested)} investis (estimation) ·
        délai médian de publication ${y.median_lag_days ?? "—"} jours · ${m.skipped_trades} trades ignorés (cours introuvable ou vente sans achat connu)
        ${m.unknown_type_pct ? ` · ${pct(m.unknown_type_pct, false)} de trades de type inconnu (achat ou vente illisible), exclus des calculs` : ""}</p>
    </section>

    <section class="panel">
      <h2>Commissions et chevauchements</h2>
      ${m.committees.length ? `<p>${m.committees.map((c) => esc(c.name)).join(" · ")}</p>
        <p class="meta">Secteurs surveillés : ${m.watched_sectors.map((s) => SECTOR_FR[s] || s).join(", ") || "—"}.
        ${m.overlap_pct_12m == null ? "" : `<strong>${pct(m.overlap_pct_12m, false)}</strong> de ses trades d'actions sur 12 mois sont dans ces secteurs.`}</p>`
        : `<p class="meta">Aucune commission trouvée (élu sans commission, ou ancien élu).</p>`}
    </section>

    ${m.top_positions.length ? `<section class="panel"><h2>Principales positions estimées</h2>
      <table><tbody>${m.top_positions.map((p) => `<tr><td>${esc(p.ticker)}</td><td class="num">${usd(p.value)}</td></tr>`).join("")}</tbody></table>
    </section>` : ""}

    <section class="panel">
      <h2>Dernières déclarations</h2>
      <ul class="trades">${m.recent_trades.map((t) => {
        const s = sideOf(t);
        return `<li>
          <div class="trade-top">
            <span><span class="side-${s}">${s === "buy" ? "Achat" : s === "sell" ? (/partial/i.test(t.type) ? "Vente partielle" : "Vente")
              : t.type === "Exchange" ? "Échange" : `<span title="Type illisible dans la déclaration : trade ignoré dans les calculs">Type inconnu</span>`}</span>
              <strong>${esc(t.ticker || "—")}</strong> <span class="meta">${esc(t.assetType || "")}</span></span>
            <span>${esc(t.amountLabel || "")}</span>
          </div>
          <div class="meta">${esc(t.assetDescription || "")} · ${esc(t.owner || "")}</div>
          <div class="meta">Trade ${fmtDate(t.transactionDate)} → publié ${fmtDate(t.disclosureDate)}
            ${t.sourceLink ? ` · <a href="${esc(t.sourceLink)}" rel="noopener">déclaration</a>` : ""}</div>
          ${t.overlap ? `<div class="checks"><span class="chip overlap">⚠ Secteur surveillé par sa commission (${t.sectors.map((s) => SECTOR_FR[s] || s).join(", ")})</span></div>` : ""}
        </li>`;
      }).join("")}</ul>
    </section>`;

  if (m.curve) {
    const el = document.getElementById("chart");
    drawChart(el, m);
    let w = el.clientWidth;
    new ResizeObserver(() => { if (el.clientWidth !== w) { w = el.clientWidth; drawChart(el, m); } }).observe(el);
  }
}

// ---------- Graphique (SVG, sans bibliothèque) ----------
function drawChart(el, m) {
  // Dessiné à la largeur réelle du conteneur pour garder des libellés lisibles sur téléphone.
  const W = Math.max(280, Math.round(el.clientWidth || 600));
  const H = Math.round(Math.min(340, Math.max(200, W * 0.6))), P = { l: 46, r: 10, t: 12, b: 26 };
  const real = m.curve, delayed = m.curve_delayed || [];
  const all = [...real, ...delayed];
  const xs = all.map((p) => +new Date(p.date));
  const ys = all.flatMap((p) => [p.ret, p.bench]).concat(0);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  let y0 = Math.min(...ys), y1 = Math.max(...ys);
  const pad = (y1 - y0) * 0.08 || 0.05; y0 -= pad; y1 += pad;
  const X = (t) => P.l + ((t - x0) / (x1 - x0 || 1)) * (W - P.l - P.r);
  const Y = (v) => P.t + (1 - (v - y0) / (y1 - y0)) * (H - P.t - P.b);
  const path = (pts, k) => pts.map((p, i) => `${i ? "L" : "M"}${X(+new Date(p.date)).toFixed(1)},${Y(p[k]).toFixed(1)}`).join("");

  const ticks = niceTicks(y0, y1, 5);
  const years = [];
  for (let yr = new Date(x0).getFullYear() + 1; yr <= new Date(x1).getFullYear(); yr++) years.push(yr);

  el.innerHTML = `
    <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Retour cumulé réel, délai-ajusté et S&P 500">
      <g class="grid">${ticks.map((v) => `<line x1="${P.l}" x2="${W - P.r}" y1="${Y(v)}" y2="${Y(v)}"/>`).join("")}</g>
      <line class="zero" x1="${P.l}" x2="${W - P.r}" y1="${Y(0)}" y2="${Y(0)}"/>
      <g class="axis">
        ${ticks.map((v) => `<text x="${P.l - 6}" y="${Y(v) + 4}" text-anchor="end">${Math.round(v * 100)} %</text>`).join("")}
        ${years.map((yr) => `<text x="${X(+new Date(yr, 0, 1))}" y="${H - 8}" text-anchor="middle">${yr}</text>`).join("")}
      </g>
      <path d="${path(real, "bench")}" fill="none" stroke="var(--bench)" stroke-width="2" stroke-dasharray="5 4"/>
      ${delayed.length ? `<path d="${path(delayed, "ret")}" fill="none" stroke="var(--series-2)" stroke-width="2"/>` : ""}
      <path d="${path(real, "ret")}" fill="none" stroke="var(--series-1)" stroke-width="2"/>
      <line id="cross" y1="${P.t}" y2="${H - P.b}" stroke="var(--text-muted)" stroke-width="1" visibility="hidden"/>
      <circle id="dot1" r="4" fill="var(--series-1)" stroke="var(--surface-1)" stroke-width="2" visibility="hidden"/>
      <circle id="dot2" r="4" fill="var(--series-2)" stroke="var(--surface-1)" stroke-width="2" visibility="hidden"/>
      <rect x="${P.l}" y="${P.t}" width="${W - P.l - P.r}" height="${H - P.t - P.b}" fill="transparent" id="hit"/>
    </svg>
    <div class="tip" hidden></div>`;

  const svg = el.querySelector("svg"), tip = el.querySelector(".tip");
  const cross = svg.querySelector("#cross"), d1 = svg.querySelector("#dot1"), d2 = svg.querySelector("#dot2");
  const nearest = (pts, t) => pts.reduce((a, b) => (Math.abs(+new Date(b.date) - t) < Math.abs(+new Date(a.date) - t) ? b : a));
  const move = (ev) => {
    const r = svg.getBoundingClientRect();
    const sx = ((ev.clientX - r.left) / r.width) * W;
    const t = x0 + ((sx - P.l) / (W - P.l - P.r)) * (x1 - x0);
    const a = nearest(real, t), b = delayed.length ? nearest(delayed, t) : null;
    const cx = X(+new Date(a.date));
    cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("visibility", "visible");
    d1.setAttribute("cx", cx); d1.setAttribute("cy", Y(a.ret)); d1.setAttribute("visibility", "visible");
    if (b) { d2.setAttribute("cx", X(+new Date(b.date))); d2.setAttribute("cy", Y(b.ret)); d2.setAttribute("visibility", "visible"); }
    tip.innerHTML = `<strong>${fmtDate(a.date)}</strong><br>Réel ${pct(a.ret)}${b ? `<br>Délai-ajusté ${pct(b.ret)}` : ""}<br>S&P 500 ${pct(a.bench)}`;
    tip.hidden = false;
    const px = (cx / W) * r.width;
    tip.style.left = `${Math.min(Math.max(px + 10, 0), r.width - tip.offsetWidth)}px`;
    tip.style.top = "8px";
  };
  const leave = () => { tip.hidden = true; [cross, d1, d2].forEach((n) => n.setAttribute("visibility", "hidden")); };
  const hit = svg.querySelector("#hit");
  hit.addEventListener("pointermove", move);
  hit.addEventListener("pointerdown", move);
  hit.addEventListener("pointerleave", leave);
}

function niceTicks(lo, hi, n) {
  const step0 = (hi - lo) / n, mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= step0);
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(6));
  return out;
}

window.addEventListener("hashchange", route);
load();
