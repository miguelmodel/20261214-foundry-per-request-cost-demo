// Caldova per-request cost demo: front end (no framework, no build step).
const CATS = [
  { key: "input", label: "Uncached input", color: "#2b6cb0" },
  { key: "cached_input", label: "Cached input (cache read)", color: "#38a169" },
  { key: "cache_write_30m", label: "Cache write (30-min TTL)", color: "#805ad5" },
  { key: "cache_write_12h", label: "Cache write (12-hour TTL)", color: "#b794f4" },
  { key: "output", label: "Output (includes reasoning)", color: "#dd6b20" },
];
const state = { config: null, deployment: null, effort: "medium", cacheTtl: "30m", promptId: "quick-lookup", running: false, session: [] };

const $ = (id) => document.getElementById(id);
const usd = (v, d = 6) => `$${(v || 0).toFixed(d)}`;
const int = (v) => (v || 0).toLocaleString("en-US");
const price = (v) => `$${Number(v).toFixed(2)}`;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const modelClass = (dep) => (dep || "").includes("terra") ? "terra" : "sol";
const depLabel = (dep) => state.config?.deployments.find((d) => d.deployment === dep)?.label || dep;

// ---------- Tabs ----------
document.querySelectorAll(".tab").forEach((btn) =>
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${btn.dataset.tab}`));
    if (btn.dataset.tab === "ledger") renderLedger();
    if (btn.dataset.tab === "foundry" && !state.checkLoaded) refreshCheck();
  })
);

// ---------- Init ----------
async function init() {
  state.config = await (await fetch("/api/config")).json();
  const c = state.config;
  state.deployment = c.deployments[0].deployment;
  $("foundry-meta").textContent = `Foundry resource ${c.foundry.account || "(not deployed)"} · project ${c.foundry.project || "-"} · ${c.foundry.region}`;
  renderModels();
  renderEfforts();
  renderPrompts();
  renderPriceTables();
  const pt = c.price_table;
  $("price-source").textContent = `List prices: ${pt.deployment_type} ${pt.processing_tier}, ${pt.region}, ${pt.unit}. Source: Azure Retail Prices API, retrieved ${pt.retrieved_at}.`;
  resetFormula();
  const s = await (await fetch("/api/session")).json();
  state.session = s.records;
  renderSessionMini();
}

function renderModels() {
  $("model-picker").innerHTML = state.config.deployments
    .map((d) => {
      const p = d.prices.short;
      return `<button class="model ${modelClass(d.deployment)} ${d.deployment === state.deployment ? "selected" : ""}" data-dep="${esc(d.deployment)}">
        <div class="model-name">${esc(d.label)} <span class="model-tag">${esc(d.tagline)}</span></div>
        <div class="model-tag">Deployment <code>${esc(d.deployment)}</code> · Global Standard</div>
        <div class="price-chips">
          <span class="price-chip">in ${price(p.input)}</span><span class="price-chip">cached ${price(p.cached_input)}</span>
          <span class="price-chip">cache write ${price(p.cache_write_30m)}</span><span class="price-chip">out ${price(p.output)}</span>
          <span class="price-chip">per 1M tokens</span>
        </div></button>`;
    })
    .join("");
  document.querySelectorAll(".model").forEach((el) =>
    el.addEventListener("click", () => { state.deployment = el.dataset.dep; renderModels(); if (!state.running) resetFormula(); })
  );
}

function renderEfforts() {
  $("effort-picker").innerHTML = state.config.reasoning_efforts
    .map((e) => `<button data-effort="${e}" class="${e === state.effort ? "selected" : ""}">${e}</button>`)
    .join("");
  document.querySelectorAll("#effort-picker button").forEach((b) =>
    b.addEventListener("click", () => { state.effort = b.dataset.effort; renderEfforts(); })
  );
  const ttlLabel = { "30m": "30 minutes", "12h": "12 hours" };
  $("ttl-picker").innerHTML = state.config.cache_ttls
    .map((t) => `<button data-ttl="${t}" class="${t === state.cacheTtl ? "selected" : ""}">${ttlLabel[t] || t}</button>`)
    .join("");
  document.querySelectorAll("#ttl-picker button").forEach((b) =>
    b.addEventListener("click", () => { state.cacheTtl = b.dataset.ttl; renderEfforts(); })
  );
}

function renderPrompts() {
  $("prompt-list").innerHTML = state.config.prompts
    .map((p) => `<button class="prompt ${p.id === state.promptId ? "selected" : ""}" data-id="${p.id}">
      <span class="prompt-cat">${esc(p.category)}</span><div class="prompt-title">${esc(p.title)}</div><div class="prompt-desc">${esc(p.description)}</div></button>`)
    .join("");
  document.querySelectorAll(".prompt").forEach((el) =>
    el.addEventListener("click", () => { state.promptId = el.dataset.id; $("custom-prompt").value = ""; renderPrompts(); })
  );
}

// ---------- Formula card ----------
function currentPrices(dep, context = "short") {
  return state.config.deployments.find((d) => d.deployment === dep).prices[context];
}

function resetFormula() {
  const p = currentPrices(state.deployment);
  renderFormulaRows(CATS.map((c) => ({ category: c.key, tokens: 0, price_per_million: p[c.key], usd: 0, estimated: false })), false);
  $("cost-total").textContent = usd(0);
  $("formula-total").textContent = usd(0);
  $("tokens-total").textContent = "0";
  $("reasoning-tokens").textContent = "–";
  document.querySelector(".big-cost").classList.remove("estimating", "exact");
  $("cost-sub").textContent = "USD";
  $("cost-mode").className = "chip idle";
  $("cost-mode").textContent = "waiting";
  $("formula-text").textContent = "cost = Σ (tokens × list price per 1M) ÷ 1,000,000";
  $("raw-usage").textContent = "–";
}

function renderFormulaRows(lines, flash) {
  $("formula-rows").innerHTML = lines
    .map((l) => {
      const cat = CATS.find((c) => c.key === l.category);
      const zero = !l.tokens ? "zero" : "";
      const est = l.estimated ? "estimated" : "";
      return `<tr class="${flash ? "flash" : ""} ${zero}">
        <td><span class="cat-dot" style="background:${cat.color}"></span>${cat.label}</td>
        <td class="num ${est}">${l.estimated ? "≈ " : ""}${int(l.tokens)}</td>
        <td class="num">× ${price(l.price_per_million)}</td>
        <td class="num ${est}">${usd(l.usd)}</td></tr>`;
    })
    .join("");
}

function showEstimate(dep, inTok, outTok, estUsd) {
  const p = currentPrices(dep);
  const lines = CATS.map((c) => {
    const tokens = c.key === "input" ? inTok : c.key === "output" ? outTok : 0;
    return { category: c.key, tokens, price_per_million: p[c.key], usd: (tokens * p[c.key]) / 1e6, estimated: tokens > 0 };
  });
  renderFormulaRows(lines, false);
  const big = document.querySelector(".big-cost");
  big.classList.add("estimating");
  big.classList.remove("exact");
  $("cost-total").textContent = usd(estUsd);
  $("formula-total").textContent = usd(estUsd);
  $("tokens-total").textContent = `≈ ${int(inTok + outTok)}`;
  $("reasoning-tokens").textContent = "pending (reported with the final usage)";
  $("cost-sub").textContent = "USD · live estimate";
  $("cost-mode").className = "chip run";
  $("cost-mode").textContent = "estimating while streaming";
  $("formula-text").textContent =
    `Live estimate (before Foundry reports usage):\n` +
    `  input  ≈ ${int(inTok)} tok × ${price(p.input)}/1M (assumed uncached)\n` +
    `  output ≈ ${int(outTok)} tok × ${price(p.output)}/1M (visible text only;\n` +
    `           reasoning tokens arrive with the final usage)\n` +
    `  ≈ ${usd(estUsd)}`;
}

function showExact(record) {
  const cost = record.cost;
  renderFormulaRows(cost.lines, true);
  const big = document.querySelector(".big-cost");
  big.classList.remove("estimating");
  big.classList.add("exact");
  $("cost-total").textContent = usd(cost.total_usd);
  $("cost-sub").textContent = `USD · ${cost.context_tier} context · prices ${cost.price_version}`;
  $("formula-total").textContent = usd(cost.total_usd);
  const totalTok = cost.lines.reduce((a, l) => a + l.tokens, 0);
  $("tokens-total").textContent = int(totalTok);
  $("reasoning-tokens").textContent = int(cost.reasoning_tokens);
  $("cost-mode").className = "chip ok";
  $("cost-mode").textContent = "exact · from Foundry usage";
  const nz = cost.lines.filter((l) => l.tokens > 0);
  const terms = nz.map((l) => `${int(l.tokens)} × ${price(l.price_per_million)}`);
  const vals = nz.map((l) => usd(l.usd));
  $("formula-text").textContent =
    `cost = ( ${terms.join("\n       + ")} ) ÷ 1,000,000\n` +
    `     = ${vals.join(" + ")}\n` +
    `     = ${usd(cost.total_usd)}\n\n` +
    `input_tokens ${int(cost.usage.input_tokens)} = uncached ${int(cost.usage.input_tokens - cost.usage.cached_tokens - cost.usage.cache_write_tokens)}` +
    ` + cached ${int(cost.usage.cached_tokens)} + cache write ${int(cost.usage.cache_write_tokens)}\n` +
    `output_tokens ${int(cost.usage.output_tokens)} includes ${int(cost.reasoning_tokens)} reasoning tokens`;
  $("raw-usage").textContent = JSON.stringify(record.usage_raw, null, 2);
}

// ---------- Running requests ----------
async function runOne(deployment, promptId, customPrompt) {
  const prompt = state.config.prompts.find((p) => p.id === promptId);
  const title = customPrompt ? "Custom prompt" : prompt.title;
  state.running = true;
  setButtons();
  $("resp-title").textContent = title;
  $("resp-meta").innerHTML = `<span class="model-pill ${modelClass(deployment)}">${esc(depLabel(deployment))}</span> · reasoning effort <b>${state.effort}</b> · cache TTL <b>${state.cacheTtl}</b> · ${esc(customPrompt || prompt.prompt)}`;
  $("resp-status").className = "chip run";
  $("resp-status").textContent = "Thinking…";
  $("resp-body").innerHTML = `<p class="thinking">The model is reasoning. Reasoning tokens are billed as output tokens</p>`;
  let text = "";
  let finalRecord = null;
  try {
    const resp = await fetch("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ deployment, prompt_id: promptId, custom_prompt: customPrompt || null, reasoning_effort: state.effort, cache_ttl: state.cacheTtl }),
    });
    if (!resp.ok) throw new Error(await resp.text());
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        if (!chunk.startsWith("data: ")) continue;
        const ev = JSON.parse(chunk.slice(6));
        if (ev.type === "start") {
          showEstimate(deployment, ev.estimated_input_tokens, 0, ev.estimated_usd);
        } else if (ev.type === "delta") {
          text += ev.text;
          $("resp-status").textContent = "Streaming…";
          $("resp-body").innerHTML = md(text);
        } else if (ev.type === "estimate") {
          showEstimate(deployment, ev.estimated_input_tokens, ev.estimated_output_tokens, ev.estimated_usd);
        } else if (ev.type === "final") {
          finalRecord = ev.record;
          showExact(ev.record);
          $("resp-status").className = "chip ok";
          $("resp-status").textContent = `Done · ${(ev.record.latency_ms / 1000).toFixed(1)} s`;
        } else if (ev.type === "error") {
          throw new Error(ev.message);
        }
      }
    }
  } catch (err) {
    $("resp-status").className = "chip err";
    $("resp-status").textContent = "Failed (not billed)";
    $("resp-body").innerHTML += `<p class="status error">${esc(err.message)}</p>`;
    $("cost-mode").className = "chip err";
    $("cost-mode").textContent = "failed · not billed";
  } finally {
    state.running = false;
    setButtons();
    if (finalRecord) state.session.push(finalRecord);
    renderSessionMini();
  }
  return finalRecord;
}

function setButtons() {
  $("run-btn").disabled = state.running;
  $("run-all-btn").disabled = state.running || state.batch;
}

$("run-btn").addEventListener("click", () => {
  const custom = $("custom-prompt").value.trim();
  runOne(state.deployment, custom ? null : state.promptId, custom || null);
});

$("run-all-btn").addEventListener("click", async () => {
  const deps = $("run-all-scope").value === "both" ? state.config.deployments.map((d) => d.deployment) : [state.deployment];
  const jobs = deps.flatMap((dep) => state.config.prompts.map((p) => ({ dep, p })));
  state.batch = true;
  setButtons();
  let i = 0;
  const startTotal = state.session.reduce((a, r) => a + (r.total_usd || 0), 0);
  for (const job of jobs) {
    i += 1;
    $("batch-progress").textContent = `Batch ${i}/${jobs.length}: ${depLabel(job.dep)} · ${job.p.title}`;
    state.deployment = job.dep;
    state.promptId = job.p.id;
    renderModels();
    renderPrompts();
    await runOne(job.dep, job.p.id, null);
  }
  const batchTotal = state.session.reduce((a, r) => a + (r.total_usd || 0), 0) - startTotal;
  $("batch-progress").textContent = `Batch done: ${jobs.length} requests · ${usd(batchTotal)} total · ${usd(batchTotal / jobs.length)} average`;
  state.batch = false;
  setButtons();
});

// ---------- Session views ----------
function summarize(records) {
  const s = { total: 0, count: 0, byModel: {}, tokens: Object.fromEntries(CATS.map((c) => [c.key, 0])), usdByCat: Object.fromEntries(CATS.map((c) => [c.key, 0])), reasoning: 0 };
  for (const r of records) {
    if (!r.cost) continue;
    s.count += 1;
    s.total += r.cost.total_usd;
    const m = (s.byModel[r.deployment] ||= { total: 0, count: 0 });
    m.total += r.cost.total_usd;
    m.count += 1;
    s.reasoning += r.cost.reasoning_tokens;
    for (const l of r.cost.lines) { s.tokens[l.category] += l.tokens; s.usdByCat[l.category] += l.usd; }
  }
  return s;
}

function renderSessionMini() {
  const s = summarize(state.session);
  $("s-total").textContent = usd(s.total);
  $("s-count").textContent = s.count;
  $("s-avg").textContent = usd(s.count ? s.total / s.count : 0);
  $("s-models").innerHTML = Object.entries(s.byModel)
    .map(([dep, m]) => `<div class="s-model"><span><span class="model-pill ${modelClass(dep)}">${esc(depLabel(dep))}</span> × ${m.count}</span><span>${usd(m.total)} (avg ${usd(m.total / m.count)})</span></div>`)
    .join("");
  drawCumulative($("s-chart"), state.session.filter((r) => r.cost), 320, 90);
}

function drawCumulative(svg, records, w, h) {
  if (!records.length) { svg.innerHTML = `<text x="${w / 2}" y="${h / 2}" text-anchor="middle" font-size="11" fill="#8a97a6">No requests yet</text>`; return; }
  const total = records.reduce((a, r) => a + r.cost.total_usd, 0);
  const bw = w / records.length;
  let cum = 0;
  const pts = [];
  let bars = "";
  records.forEach((r, i) => {
    const bh = (r.cost.total_usd / total) * (h - 10);
    bars += `<rect x="${i * bw + 1}" y="${h - bh}" width="${Math.max(bw - 2, 1)}" height="${bh}" fill="${modelClass(r.deployment) === "sol" ? "#6b4fd8" : "#d9822b"}" opacity=".55"><title>${esc(r.prompt_title)}: ${usd(r.cost.total_usd)}</title></rect>`;
    cum += r.cost.total_usd;
    pts.push(`${(i + 1) * bw},${h - (cum / total) * (h - 6) - 2}`);
  });
  svg.innerHTML = `${bars}<polyline points="0,${h - 2} ${pts.join(" ")}" fill="none" stroke="#0f7b8a" stroke-width="2" />`;
}

async function renderLedger() {
  let source = state.session;
  if ($("ledger-scope").value === "all") {
    source = (await (await fetch("/api/session?scope=all")).json()).records;
  }
  const recs = source.filter((r) => r.cost);
  const s = summarize(recs);
  const totalTok = Object.values(s.tokens).reduce((a, b) => a + b, 0);
  $("ledger-kpis").innerHTML = [
    ["total cost", usd(s.total)],
    ["requests", s.count],
    ["avg cost / request", usd(s.count ? s.total / s.count : 0)],
    ["tokens", int(totalTok)],
    ["reasoning tokens (in output)", int(s.reasoning)],
  ].map(([l, v]) => `<div class="kpi"><div class="kpi-value">${v}</div><div class="kpi-label">${l}</div></div>`).join("");
  drawCumulative($("ledger-chart"), recs, 640, 180);
  const maxUsd = Math.max(...Object.values(s.usdByCat), 1e-12);
  $("ledger-categories").innerHTML = CATS.map((c) => `<div class="bar-row"><span><span class="cat-dot" style="background:${c.color}"></span>${c.label}</span>
      <div class="bar-bg"><div class="bar" style="width:${(s.usdByCat[c.key] / maxUsd) * 100}%;background:${c.color}"></div></div>
      <span class="num" style="text-align:right;font-family:var(--mono)">${usd(s.usdByCat[c.key])}</span></div>`).join("");
  let cum = 0;
  const tok = (r, k) => r.cost.lines.find((l) => l.category === k)?.tokens || 0;
  $("ledger-rows").innerHTML = source.map((r, i) => {
    if (!r.cost) {
      return `<tr class="muted"><td>${i + 1}</td><td>${r.completed_at.slice(11, 19)}</td><td><span class="model-pill ${modelClass(r.deployment)}">${esc(depLabel(r.deployment))}</span></td>
        <td>${r.reasoning_effort}</td><td>${esc(r.prompt_title)}</td><td colspan="5">${esc(r.status)} · ${esc((r.error || "").split(" - ")[0])}</td><td class="num">not billed</td><td class="num">${usd(cum)}</td><td></td></tr>`;
    }
    cum += r.cost.total_usd;
    return `<tr><td>${i + 1}</td><td>${r.completed_at.slice(11, 19)}</td><td><span class="model-pill ${modelClass(r.deployment)}">${esc(depLabel(r.deployment))}</span></td>
      <td>${r.reasoning_effort}${r.cache_ttl ? ` · ${r.cache_ttl}` : ""}</td><td>${esc(r.prompt_title)}</td>
      <td class="num">${int(tok(r, "input"))}</td><td class="num">${int(tok(r, "cached_input"))}</td>
      <td class="num">${int(tok(r, "cache_write_30m") + tok(r, "cache_write_12h"))}</td><td class="num">${int(tok(r, "output"))}</td>
      <td class="num">${int(r.cost.reasoning_tokens)}</td><td class="num">${usd(r.cost.total_usd)}</td><td class="num">${usd(cum)}</td><td class="num">${(r.latency_ms / 1000).toFixed(1)} s</td></tr>`;
  }).join("") || `<tr><td colspan="13" class="muted">No requests yet. Run a prompt on the Live demo tab.</td></tr>`;
  $("ledger-foot").innerHTML = recs.length ? `<tr><td colspan="5">Total (${recs.length} requests)</td><td class="num">${int(s.tokens.input)}</td><td class="num">${int(s.tokens.cached_input)}</td>
    <td class="num">${int(s.tokens.cache_write_30m + s.tokens.cache_write_12h)}</td><td class="num">${int(s.tokens.output)}</td><td class="num">${int(s.reasoning)}</td><td class="num">${usd(s.total)}</td><td></td><td></td></tr>` : "";
}

$("ledger-scope").addEventListener("change", renderLedger);

$("reset-session").addEventListener("click", async () => {
  await fetch("/api/session/reset", { method: "POST" });
  state.session = [];
  renderLedger();
  renderSessionMini();
});

// ---------- Foundry check ----------
const statusLabel = { match: "✔ match", differs: "≠ differs", pending: "… pending (lag)", "no-data": "no data", error: "error" };
const statusHtml = (s) => `<span class="status ${s}">${statusLabel[s] || s}</span>`;

async function refreshCheck() {
  state.checkLoaded = true;
  $("refresh-check").disabled = true;
  $("check-window").textContent = "Querying Azure Monitor, the cost control and Azure Cost Management…";
  try {
    const d = await (await fetch("/api/foundry-check")).json();
    renderCheck(d);
  } catch (err) {
    $("check-window").textContent = `Failed: ${err.message}`;
  } finally {
    $("refresh-check").disabled = false;
  }
}
$("refresh-check").addEventListener("click", refreshCheck);

function renderCheck(d) {
  $("check-window").innerHTML = `Window: <b>${d.window.start}</b> → <b>${d.window.end}</b> (UTC) · ${d.app.billed_requests} requests logged by the app`;
  const mon = d.monitor;
  const billedDays = d.billed.days || [];
  const billedTotal = billedDays.reduce((a, x) => a + x.billed, 0);
  const billedApp = billedDays.reduce((a, x) => a + (x.billed ? x.app : 0), 0);
  const cc = d.cost_control;
  $("check-summary").innerHTML = [
    ["App estimate (sum of logged requests)", usd(d.app.usd)],
    ["Foundry cost control (sum of callCost)", cc.status === "ok" && cc.events?.length ? usd(cc.foundry_total_usd) : "–"],
    ["Foundry estimated cost (Azure Monitor)", mon.status === "ok" ? usd(mon.foundry_estimated_usd) : "–"],
    ["Billed (Cost Management)", billedTotal ? `${usd(billedTotal)} vs app ${usd(billedApp)}` : "pending (8–24 h)"],
  ].map(([l, v]) => `<div class="check-kpi"><div class="v">${v}</div><div class="l">${l}</div></div>`).join("");

  if (mon.status !== "ok") {
    $("check-tokens").innerHTML = `<p class="status error">${esc(mon.message || mon.status)}</p>`;
    $("check-cost").innerHTML = "";
  } else {
    const cats = [["input", "Uncached input"], ["cached_input", "Cached input"], ["cache_write", "Cache write"], ["output", "Output"]];
    $("check-tokens").innerHTML = Object.entries(mon.deployments).map(([dep, x]) => `
      <h4><span class="model-pill ${modelClass(dep)}">${esc(depLabel(dep))}</span> ${statusHtml(x.token_status)} · requests: app ${x.app_requests} / Azure Monitor ${x.monitor_requests}</h4>
      <table class="check-table"><thead><tr><th>Category</th><th class="num">App (from usage)</th><th class="num">Azure Monitor</th></tr></thead><tbody>
      ${cats.map(([k, l]) => `<tr><td>${l}</td><td class="num">${int(x.app_tokens[k])}</td><td class="num">${int(x.monitor_tokens[k])}</td></tr>`).join("")}
      </tbody></table>`).join("") || `<p class="muted">No requests in the window.</p>`;
    $("check-cost").innerHTML = `<table class="check-table"><thead><tr><th>Deployment</th><th class="num">App estimate</th><th class="num">Foundry estimate</th><th class="num">Difference</th><th></th></tr></thead><tbody>
      ${Object.entries(mon.deployments).map(([dep, x]) => `<tr><td><span class="model-pill ${modelClass(dep)}">${esc(depLabel(dep))}</span></td><td class="num">${usd(x.app_usd)}</td><td class="num">${usd(x.foundry_estimated_usd)}</td>
        <td class="num">${x.foundry_estimated_usd ? (((x.app_usd - x.foundry_estimated_usd) / x.foundry_estimated_usd) * 100).toFixed(2) + "%" : "–"}</td><td>${statusHtml(x.cost_status)}</td></tr>`).join("")}
      <tr><td><b>Total</b></td><td class="num"><b>${usd(mon.app_usd)}</b></td><td class="num"><b>${usd(mon.foundry_estimated_usd)}</b></td><td></td><td></td></tr></tbody></table>
      <p class="muted">Metrics can lag a few minutes behind the latest requests.</p>`;
  }

  if (cc.status === "ok") {
    const deps = cc.applies_to?.additionalInfo?.values?.join(", ") || "all deployments";
    const rows = (cc.matches || []).map((m, i) => {
      const e = m.event;
      const delta = e ? m.app_usd - e.callCost : null;
      return `<tr><td>${i + 1}</td><td>${m.completed_at.slice(11, 19)}</td><td><span class="model-pill ${modelClass(m.deployment)}">${esc(depLabel(m.deployment))}</span></td>
        <td>${esc(m.prompt_title)}</td><td class="num">${int(m.input_tokens)}</td><td class="num">${int(m.cached_tokens)}</td><td class="num">${int(m.output_tokens)}</td>
        <td class="num">${usd(m.app_usd, 8)}</td><td class="num">${e ? usd(e.callCost, 8) : "–"}</td><td class="num">${delta == null ? "–" : usd(delta, 8)}</td>
        <td class="num">${e ? usd(e.totalConsumed, 6) : "–"}</td><td>${statusHtml(m.status)}${m.note ? `<div class="muted" style="white-space:normal;max-width:260px">${esc(m.note)}</div>` : ""}</td></tr>`;
    }).join("");
    const nMatch = (cc.matches || []).filter((m) => m.status === "match").length;
    $("check-cc").innerHTML = `
      <p><b>${nMatch} of ${(cc.matches || []).length}</b> app requests match Foundry's per-request cost.
      App total for matched requests <b>${usd(cc.matched_app_usd || 0, 8)}</b> vs. Foundry <b>${usd(cc.matched_foundry_usd || 0, 8)}</b>.
      Cost control <code>${esc(cc.name)}</code> on ${esc(deps)}: budget ${usd(cc.budget_usd, 2)} ${esc(cc.time_grain)}, track-only, running total <b>${cc.running_total_usd != null ? usd(cc.running_total_usd, 6) : "–"}</b>.</p>
      ${cc.events_error ? `<p class="status error">${esc(cc.events_error)}</p>` : ""}
      <div class="table-wrap"><table class="check-table"><thead><tr><th>#</th><th>Time (UTC)</th><th>Model</th><th>Prompt</th><th class="num">Input</th><th class="num">Cached</th><th class="num">Output</th>
      <th class="num">App estimate</th><th class="num">Foundry callCost</th><th class="num">Δ</th><th class="num">Foundry running total</th><th></th></tr></thead>
      <tbody>${rows || `<tr><td colspan="12" class="muted">No requests in the window yet.</td></tr>`}</tbody></table></div>
      ${(cc.unmatched_events || []).length ? `<h4 style="margin-top:12px">Foundry recorded ${cc.unmatched_events.length} request(s) that the app didn't log</h4>
        <table class="check-table"><thead><tr><th>Time (UTC)</th><th>Deployment</th><th class="num">Input</th><th class="num">Cached</th><th class="num">Output</th><th class="num">Foundry callCost</th></tr></thead><tbody>
        ${cc.unmatched_events.map((e) => `<tr><td>${esc(String(e.TimeGenerated).slice(11, 19))}</td><td>${esc(e.deployment)}</td><td class="num">${int(e.inputTokens)}</td><td class="num">${int(e.cachedTokens)}</td><td class="num">${int(e.outputTokens)}</td><td class="num">${usd(e.callCost, 8)}</td></tr>`).join("")}
        </tbody></table><p class="muted">For example, a request sent from another app or the Foundry playground, or a request whose response the app never received.</p>` : ""}
      <p class="muted">Cost-control events reach Application Insights within a minute or two. The running total also covers requests sent before this window (since the cost control's period start).</p>`;
  } else {
    $("check-cc").innerHTML = `<p class="muted">${esc(cc.message || cc.status)}</p>`;
  }

  const b = d.billed;
  if (b.status === "error") {
    $("check-billed").innerHTML = `<p class="muted">${esc(b.message)}</p><p class="muted">Billed cost appears 8 to 24 hours after usage anyway. Requests logged by the app so far: ${usd(d.app.usd)}.</p>`;
  } else if (!billedDays.length || !billedTotal) {
    $("check-billed").innerHTML = `<p class="muted">No billed cost yet for the Foundry resource. Azure Cost Management shows cost 8 to 24 hours after usage, so check back tomorrow. Requests logged by the app so far: ${usd(d.app.usd)}.</p>` + billedTable(billedDays);
  } else {
    $("check-billed").innerHTML = billedTable(billedDays);
  }
}

function billedTable(days) {
  if (!days.length) return "";
  return `<table class="check-table"><thead><tr><th>Day (UTC)</th><th class="num">App estimate</th><th class="num">Billed</th><th></th></tr></thead><tbody>
    ${days.map((x) => `<tr><td>${x.date}</td><td class="num">${usd(x.app)}</td><td class="num">${x.billed ? usd(x.billed) : "–"}</td><td>${statusHtml(x.status)}</td></tr>
      ${(x.meters || []).map((m) => `<tr><td class="muted">&nbsp;&nbsp;↳ ${esc(m.meter)}</td><td class="num muted">${Number(m.quantity || 0).toFixed(6)} units</td><td class="num muted">${usd(m.cost)}</td><td></td></tr>`).join("")}`).join("")}
    </tbody></table>`;
}

// ---------- How it works: price tables ----------
function renderPriceTables() {
  const pt = state.config.price_table;
  $("price-meta").innerHTML = `${esc(pt.deployment_type)} deployment, ${esc(pt.processing_tier)} processing, region <code>${esc(pt.region)}</code>, ${esc(pt.unit)}, ${esc(pt.currency)}. Retrieved ${esc(pt.retrieved_at)} from the <a href="https://learn.microsoft.com/rest/api/cost-management/retail-prices/azure-retail-prices" target="_blank">Azure Retail Prices API</a>. Check them on the <a href="${esc(pt.pricing_page)}" target="_blank">Azure OpenAI pricing page</a>. Long-context rates apply above ${int(pt.long_context_threshold_tokens)} input tokens.`;
  $("price-tables").innerHTML = state.config.deployments.map((d) => `
    <div><h4><span class="model-pill ${modelClass(d.deployment)}">${esc(d.label)}</span></h4>
    <table><thead><tr><th>Category</th><th class="num">Short context</th><th class="num">Long context</th><th>Meter (short context)</th></tr></thead><tbody>
    ${CATS.map((c) => `<tr><td>${c.label}</td><td class="num">${price(d.prices.short[c.key])}</td><td class="num">${price(d.prices.long[c.key])}</td><td><code>${esc(d.prices.meters?.short?.[c.key] || "")}</code></td></tr>`).join("")}
    </tbody></table></div>`).join("");
}

// ---------- Minimal markdown renderer (tables, headings, lists, bold, code) ----------
function md(src) {
  const lines = esc(src).split("\n");
  let html = "";
  let i = 0;
  const inline = (s) => s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>").replace(/(^|\W)\*(\S.*?)\*(?=\W|$)/g, "$1<i>$2</i>");
  while (i < lines.length) {
    const line = lines[i];
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const row = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => inline(c.trim()));
      html += `<table><thead><tr>${row(line).map((c) => `<th>${c}</th>`).join("")}</tr></thead><tbody>`;
      i += 2;
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) { html += `<tr>${row(lines[i]).map((c) => `<td>${c}</td>`).join("")}</tr>`; i++; }
      html += "</tbody></table>";
      continue;
    }
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) { html += `<h${h[1].length + 1}>${inline(h[2])}</h${h[1].length + 1}>`; i++; continue; }
    if (/^\s*([-*]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      html += ordered ? "<ol>" : "<ul>";
      while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) { html += `<li>${inline(lines[i].replace(/^\s*([-*]|\d+\.)\s+/, ""))}</li>`; i++; }
      html += ordered ? "</ol>" : "</ul>";
      continue;
    }
    if (line.trim() === "") { i++; continue; }
    html += `<p>${inline(line)}</p>`;
    i++;
  }
  return html;
}

init();
