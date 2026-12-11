"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const usd = (v, dp = 0) => v == null || !isFinite(v) ? "—" :
  "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: dp, maximumFractionDigits: dp });
const price = (v) => v == null ? "—" : "$" + (Math.abs(v) >= 1 ? v.toLocaleString("en-US", { maximumFractionDigits: 4 })
  : v.toPrecision(4));
const pct = (v, dp = 2) => v == null || !isFinite(v) ? "—" : Number(v).toFixed(dp) + "%";
const slipCls = (s, budget) => s <= budget ? "slip-ok" : s <= budget * 2.5 ? "slip-warn" : "slip-bad";

function exitRow(label, row, budget, isYou) {
  const d = row.deepest_pool, a = row.all_pools;
  return `<tr class="${isYou ? "you" : ""}">
    <td>${esc(label)}</td>
    <td>${usd(d.proceeds_usd)}</td>
    <td class="${slipCls(d.slippage_pct, budget)}">${pct(d.slippage_pct)}</td>
    <td>${pct(d.price_impact_pct)}</td>
    <td>${usd(a.proceeds_usd)}</td>
    <td class="${slipCls(a.slippage_pct, budget)}">${pct(a.slippage_pct)}</td>
    <td>${usd(d.cost_usd)} / ${usd(a.cost_usd)}</td></tr>`;
}

function render(d) {
  const t = d.token, l = d.liquidity, b = d.inputs.budget_pct;
  const you = d.your_position;
  const rows = d.exit_table.map((r) => exitRow(usd(r.size_usd) + " exit", r, b, false)).join("")
    + exitRow(`Your position · ${usd(you.size_usd)}`, you, b, true);
  const maxRows = d.max_safe.map((m) => `<tr>
      <td>≤ ${m.budget_pct}% slippage${m.budget_pct === b ? " (your budget)" : ""}</td>
      <td>${usd(m.deepest_pool.max_size_usd)}</td>
      <td>${usd(m.all_pools.max_size_usd)}</td>
      <td>${m.deepest_pool.max_tokens != null ? Number(m.deepest_pool.max_tokens).toLocaleString("en-US", { maximumFractionDigits: 2 }) + " " + esc(t.symbol) : "—"}</td>
    </tr>`).join("");
  const pools = l.top_pools.map((p) => `<tr>
      <td>${esc(p.name)}<br><span class="hint">${esc(p.dex)}</span></td>
      <td>${usd(p.reserve_usd)}</td>
      <td>${pct(p.reserve_usd / l.total_reserve_usd * 100, 1)}</td>
      <td>${usd(p.volume_24h_usd)}</td>
      <td>${p.price_usd ? price(p.price_usd) : "—"}</td>
      <td class="mono">${esc(p.address.slice(0, 8))}…</td></tr>`).join("");
  const flags = d.flags.map((f) => `<div class="flag">
      <span class="sev ${esc(f.severity)}">${esc(f.severity)}</span>
      <div><b>${esc(f.title)}</b><p>${esc(f.evidence)}</p></div></div>`).join("");

  $("results").innerHTML = `
    <div class="verdict ${esc(d.verdict_level)}">${esc(d.verdict)}
      <small>${esc(t.symbol)} · ${esc(t.name)} · mint <span class="mono">${esc(t.mint)}</span>
      · checked ${esc(d.generated_at)} · logged as decision ${esc(d.log_id)}</small></div>

    <div class="grid">
      <div class="stat"><div class="k">Price (live)</div><div class="v">${price(t.price_usd)}</div>
        <div class="s">${esc(t.price_source || "")} · 24h ${pct(t.change_24h_pct)} · 7d ${pct(t.change_7d_pct)}</div></div>
      <div class="stat"><div class="k">Market cap</div><div class="v">${usd(t.market_cap_usd)}</div>
        <div class="s">FDV ${usd(t.fdv_usd)} · 24h volume ${usd(t.volume_24h_usd)}</div></div>
      <div class="stat"><div class="k">Total pool reserve</div><div class="v">${usd(l.total_reserve_usd)}</div>
        <div class="s">${l.pool_count} Solana pools · ${pct(l.reserve_pct_of_mcap)} of market cap</div></div>
      <div class="stat"><div class="k">Deepest pool reserve</div><div class="v">${usd(l.deepest_pool_reserve_usd)}</div>
        <div class="s">${pct(l.top_pool_share_pct, 1)} of all reserve · pool 24h volume ${usd(l.pool_volume_24h_usd)}</div></div>
      <div class="stat"><div class="k">Your exit, estimated</div>
        <div class="v">${usd(you.deepest_pool.proceeds_usd)} <span class="s">– ${usd(you.all_pools.proceeds_usd)}</span></div>
        <div class="s">from ${usd(you.size_usd)} spot value · slippage
          <span class="${slipCls(you.deepest_pool.slippage_pct, b)}">${pct(you.deepest_pool.slippage_pct)}</span> deepest /
          <span class="${slipCls(you.all_pools.slippage_pct, b)}">${pct(you.all_pools.slippage_pct)}</span> split</div></div>
    </div>

    <section class="card">
      <h2>Exit cost at size — estimate</h2>
      <p class="hint">Proceeds if you sold that much spot value now. “Deepest pool” = one route
      (conservative). “All pools split” = spread across every pool in proportion to reserve
      (optimistic bound). A real router lands between the two. Cost = spot value − proceeds.</p>
      <table><thead><tr><th>Exit size</th><th>Proceeds · deepest</th><th>Slippage · deepest</th>
      <th>Price impact · deepest</th><th>Proceeds · all pools</th><th>Slippage · all pools</th>
      <th>Cost · deepest / split</th></tr></thead><tbody>${rows}</tbody></table>
    </section>

    <section class="card">
      <h2>Maximum safe position size</h2>
      <p class="hint">Largest position whose modelled exit slippage stays inside each budget —
      size the entry by the exit you can afford, not by conviction.</p>
      <table><thead><tr><th>Slippage budget</th><th>Max size · deepest pool</th>
      <th>Max size · all pools split</th><th>≈ Tokens (deepest)</th></tr></thead>
      <tbody>${maxRows}</tbody></table>
    </section>

    <section class="card"><h2>Risk flags</h2>${flags}</section>

    <section class="card">
      <h2>Top Solana pools behind these numbers</h2>
      <table><thead><tr><th>Pool</th><th>Reserve</th><th>Share</th><th>Volume 24h</th>
      <th>Pool price</th><th>Address</th></tr></thead><tbody>${pools}</tbody></table>
    </section>

    <section class="card">
      <h2>Assumptions — read before trusting any number</h2>
      <ul class="assump">${d.assumptions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>
      <p class="hint">Sources: ${d.sources.map(esc).join(" · ")}<br>${esc(d.disclaimer)}</p>
    </section>`;
  $("results").classList.remove("hidden");
}

async function loadLog() {
  try {
    const r = await fetch("/api/log");
    const d = await r.json();
    if (!d.entries.length) {
      $("log").innerHTML = '<p class="hint">No checks logged yet — run a plan above.</p>';
      return;
    }
    $("log").innerHTML = d.entries.slice(0, 20).map((e) => `<div class="logrow">
      <b>${esc(e.symbol)}</b> · ${usd(e.size_usd)} · budget ${e.budget_pct}% ·
      est. slippage ${pct(e.est_slippage_deepest_pct)} deepest / ${pct(e.est_slippage_all_pools_pct)} split ·
      <span class="${e.verdict_level === "ok" ? "slip-ok" : e.verdict_level === "warn" ? "slip-warn" : "slip-bad"}">${esc(e.verdict_level)}</span>
      <div class="meta">${esc(e.timestamp_utc)} · price ${price(e.price_usd)} ·
      reserve ${usd(e.total_reserve_usd)} across ${e.pool_count} pools ·
      sources: ${e.sources.map(esc).join(", ")}</div>
      <div>${esc(e.verdict)}</div></div>`).join("");
  } catch (_) { /* log is best-effort in the UI */ }
}

async function run(q, size, budget) {
  $("error").textContent = "";
  $("status").textContent = `Fetching live CoinGecko + Solana pool data for ${q}…`;
  $("go").disabled = true;
  try {
    const url = `/api/plan?q=${encodeURIComponent(q)}&size=${encodeURIComponent(size)}&budget=${encodeURIComponent(budget)}`;
    const r = await fetch(url);
    const d = await r.json();
    if (!r.ok || d.error) throw new Error(d.error || `HTTP ${r.status}`);
    render(d);
    $("status").textContent = "";
    loadLog();
  } catch (e) {
    $("status").textContent = "";
    $("error").textContent = e.message;
  } finally {
    $("go").disabled = false;
  }
}

$("form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  run($("q").value.trim(), $("size").value, $("budget").value);
});
document.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => {
  $("q").value = c.dataset.q;
  if (c.dataset.size) $("size").value = c.dataset.size;
  run(c.dataset.q, $("size").value, $("budget").value);
}));
$("clearlog").addEventListener("click", async () => {
  await fetch("/api/log/clear", { method: "POST" });
  loadLog();
});
loadLog();
