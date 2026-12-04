// Integrated demo UI: P1 identify -> P2 assess -> P3 ledger.
const $ = (s, el = document) => el.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n, d = 3) => (n === null || n === undefined || n === "" ? "—" : Number(n).toFixed(d));
const pct = (n) => `${Number(n).toFixed(1)}%`;

const S = { ident: null, matchIdx: null, product: null, record: null, ledger: null };

async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  const b = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(b.error || b.detail || `${r.status} ${r.statusText}`);
  return b;
}
function pill(id, cls, text) { const el = $(id); el.className = `pill ${cls}`; el.lastChild.textContent = text; }

// ------------------------------------------------------------ status + tabs
async function loadStatus() {
  try {
    const s = await api("/api/status");
    pill("#st-p1", s.p1.ocr_available ? "ok" : "warn", `P1 · ${s.p1.catalogue_products.toLocaleString()} products${s.p1.ocr_available ? " · OCR ready" : " · no OCR"}`);
    pill("#st-p2", "ok", `P2 · KB ${s.p2.kb_rows} rows`);
    pill("#st-p3", s.p3.ok ? "ok" : "bad", s.p3.ok ? `P3 · chain ${s.p3.chain_id}` : "P3 · ledger offline");
  } catch (e) { pill("#st-p3", "bad", "service offline"); }
}
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("hidden", v.id !== t.dataset.tab));
  if (t.dataset.tab === "catalogue") loadCatalogue();
}));

// ------------------------------------------------------------ step 1
function newRecordId() { $("#rid").value = `item-${new Date().toISOString().slice(0, 10)}-${Math.random().toString(36).slice(2, 8)}`; }
newRecordId();

// ------------------------------------------------------------ step 2: identify
document.querySelectorAll(".segb").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".segb").forEach((x) => x.classList.toggle("active", x === b));
  document.querySelectorAll(".src").forEach((x) => x.classList.toggle("hidden", x.id !== `src-${b.dataset.src}`));
}));

async function loadSamples() {
  const { images } = await api("/api/samples?n=30");
  const box = $("#thumbs");
  box.innerHTML = images.map((n) => `<img loading="lazy" src="/samples/${encodeURIComponent(n)}" data-n="${esc(n)}" alt="sample pack" />`).join("") || '<p class="empty">No sample images in this checkout.</p>';
  box.querySelectorAll("img").forEach((img) => img.addEventListener("click", () => {
    box.querySelectorAll("img").forEach((x) => x.classList.toggle("sel", x === img));
    runIdentify(() => api(`/api/identify/image?sample=${encodeURIComponent(img.dataset.n)}`, { method: "POST" }), img.src);
  }));
}
$("#file").addEventListener("change", (e) => {
  const f = e.target.files[0]; if (!f) return;
  const fd = new FormData(); fd.append("file", f);
  runIdentify(() => api("/api/identify/image", { method: "POST", body: fd }), URL.createObjectURL(f));
});
$("#typeform").addEventListener("submit", (e) => {
  e.preventDefault(); const q = $("#qname").value.trim(); if (!q) return;
  runIdentify(() => api(`/api/identify/search?q=${encodeURIComponent(q)}`), null);
});
document.querySelectorAll(".quick a").forEach((a) => a.addEventListener("click", () => { $("#qname").value = a.dataset.q; $("#typeform").requestSubmit(); }));

async function runIdentify(call, imgSrc) {
  resetFrom(3);
  $("#idresult").classList.add("hidden");
  $("#idbusy").classList.remove("hidden");
  $("#idbusytext").textContent = imgSrc ? "Running PaddleOCR and catalogue matching… (first run loads the OCR models)" : "Matching against the catalogue…";
  try {
    S.ident = await call();
    renderIdent(imgSrc);
  } catch (e) {
    $("#idresult").classList.remove("hidden");
    $("#matches").innerHTML = `<p class="msg err">${esc(e.message)}</p>`;
  } finally { $("#idbusy").classList.add("hidden"); }
}

const bandChip = { high: "ok", medium: "warn", low: "bad", unmatched: "bad" };
const actionChip = { accepted: "ok", manual_review: "warn", rejected: "bad" };
function renderIdent(imgSrc) {
  const r = S.ident, d = r.match_decision || {};
  $("#idresult").classList.remove("hidden");
  const img = $("#idimg"); img.classList.toggle("hidden", !imgSrc); if (imgSrc) img.src = imgSrc;
  $("#ocrfields").innerHTML = `
    <dt>Source</dt><dd>${r.source === "ocr" ? "PaddleOCR on pack image" : "typed name (no OCR)"}</dd>
    <dt>Name line</dt><dd>${esc(r.medicine_name) || "—"}</dd>
    <dt>Batch</dt><dd>${esc(r.batch_number) || "—"}</dd>
    <dt>Expiry</dt><dd>${esc(r.expiry_date) || "—"}</dd>`;
  const band = d.confidence_category || "";
  const action = d.status || "";
  $("#decision").innerHTML = `
    <div>P1 decision: <span class="chip ${actionChip[action] || "info"}">${esc(action || "n/a")}</span>
    ${band ? `<span class="chip ${bandChip[band] || "info"}">similarity ${esc(band)}</span>` : ""}</div>
    ${(d.reasons || []).length ? `<ul class="reasons">${d.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
    ${(r.warnings || []).map((w) => `<p class="msg err">${esc(w)}</p>`).join("")}`;
  $("#rawocr").textContent = r.raw_ocr_text || "";
  const ms = r.top_matches || [];
  $("#matches").innerHTML = ms.length ? ms.map((m, i) => `
    <div class="match" data-i="${i}">
      <span class="conf">${fmt(m.match_confidence, 2)}</span>
      <div><div class="name">${esc(m.product_name)} <span class="chip">${esc(m.dosage_form)}</span></div>
        <div class="comp">${m.api_composition.map((c) => `${esc(c.api_name)} ${esc(c.strength?.raw || "")}`).join(" + ")} · catalogue id ${esc(m.product_id)}</div></div>
      <button class="ghost">Use this</button>
    </div>`).join("") : '<p class="empty">No catalogue match above the similarity cut-off.</p>';
  $("#matches").querySelectorAll(".match").forEach((el) => $("button", el).addEventListener("click", () => chooseMatch(Number(el.dataset.i))));
}

// ------------------------------------------------------------ step 3: assess
function resetFrom(step) {
  if (step <= 3) { S.product = null; $("#step3").classList.add("disabled"); $("#assess").className = "empty"; $("#assess").textContent = "Choose a catalogue match in step 2."; }
  if (step <= 4) { S.record = null; S.ledger = null; $("#step4").classList.add("disabled"); $("#ledger").className = "empty"; $("#ledger").textContent = "Assessment needed first."; }
}

async function chooseMatch(i) {
  resetFrom(3);
  S.matchIdx = i;
  document.querySelectorAll(".match").forEach((el) => el.classList.toggle("sel", Number(el.dataset.i) === i));
  const m = S.ident.top_matches[i];
  $("#assess").innerHTML = '<div class="busy"><span class="spin"></span>Gating and scoring…</div>';
  try {
    S.product = await api(`/api/products/${encodeURIComponent(m.product_id)}`);
    renderAssess();
    await buildRecord();
  } catch (e) { $("#assess").innerHTML = `<p class="msg err">${esc(e.message)}</p>`; }
}

const gateChip = (c) => (c === "pass" ? "ok" : c === "unclassified" ? "warn" : "bad");
const statusChip = { supported: "ok", candidate: "warn", gate: "bad", no_evidence: "bad", below_threshold: "bad", none: "" };
const routeLabel = { recover_and_purify: "Recover & purify", crude_extract_industrial: "Crude extract (industrial)", mineral_agriculture: "Mineral → agriculture", compost: "Compost", safe_disposal: "Safe disposal" };

function renderAssess() {
  const P = S.product, a = P.assessment, prod = P.product;
  $("#step3").classList.remove("disabled");
  const kind = !a.gate.passed ? "bad" : a.route === "safe_disposal" ? "warn" : a.route_status === "supported" ? "ok" : "warn";
  const why = !a.gate.passed ? `Hazard gate failed: <b>${esc(a.gate.reason)}</b>`
    : a.route_reason ? esc(a.route_reason) : a.route_status === "supported" ? `≥1 Grade-A study on waste/unused ${esc(a.anchor_api)} for this route` : "";
  const ingRows = P.ingredients.map((g) => `<tr>
      <td><b>${esc(g.name)}</b>${g.strength_mg != null ? ` <span class="comp">${g.strength_mg} mg</span>` : ""}</td>
      <td>${g.pubchem_cid ? `<a href="https://pubchem.ncbi.nlm.nih.gov/compound/${g.pubchem_cid}" target="_blank" rel="noopener">${g.pubchem_cid}</a>` : "—"}</td>
      <td><code>${esc(g.atc_codes.join(", ") || "—")}</code></td>
      <td><span class="chip ${gateChip(g.gate_class)}">${esc(g.gate_class)}</span>${g.gate_rule ? `<div class="comp">${esc(g.gate_rule)}</div>` : ""}</td>
      <td>${g.kb_api ? esc(g.kb_api) : '<span class="comp">no KB entry</span>'}</td></tr>`).join("");
  const sc = a.feasibility_score;
  const crit = P.criteria.filter((c) => c.value !== null);
  const critBars = crit.length ? `<div class="bars">${crit.map((c) => `
      <div class="bar" title="value ${fmt(c.value)} × weight ${fmt(c.weight)}"><span>${esc(c.key)} · ${esc(c.name)}</span>
        <div class="track"><div class="fill" style="width:${(100 * c.contribution / 0.27).toFixed(1)}%"></div></div>
        <span class="val">${fmt(c.contribution)}</span></div>`).join("")}</div>
      <p class="comp">Bar = weight × criterion value (max = the weight). Weights from AHP pairwise judgments, CR ${"<"} 0.1.</p>` : '<p class="empty">Not scored: the product stops at the gate or has no reuse evidence.</p>';
  const opts = P.options.length ? `<div class="tablewrap"><table><tr><th>Ingredient</th><th>Route</th><th>Status</th><th class="num">Grade-A</th><th class="num">Score</th></tr>
      ${P.options.map((o) => `<tr><td>${esc(o.api)}</td><td>${esc(routeLabel[o.route])}</td><td><span class="chip ${statusChip[o.status] || ""}">${esc(o.status)}</span></td>
        <td class="num">${o.n_grade_A ?? 0}</td><td class="num">${fmt(o.score)}</td></tr>`).join("")}</table></div>
      <p class="comp">Supported routes are preferred over candidates; within a status the higher score wins; below ${P.threshold} → safe disposal.</p>` : "";
  const evid = [...P.evidence, ...P.stability_evidence];
  const evHtml = evid.length ? evid.map((e) => `<div class="ev">
      <div><span class="chip ${e.grade === "A" ? "ok" : "info"}">Grade ${esc(e.grade)}</span> <span class="chip">${esc(e.route)}</span>
        ${e.value ? `<span class="chip info">${esc(e.metric)} = ${esc(e.value)}</span>` : ""}</div>
      <blockquote>“${esc(e.quote)}”</blockquote>
      <div class="meta">${esc(e.first_author)} ${esc(e.year)}, <i>${esc(e.journal)}</i> — ${esc(e.title)} · ${esc(e.figure_location)} ·
        <a href="${esc(e.url)}" target="_blank" rel="noopener">doi:${esc(e.doi)}</a></div></div>`).join("")
    : '<p class="empty">No KB evidence used for this decision.</p>';

  $("#assess").className = "";
  $("#assess").innerHTML = `
    <dl class="kv"><dt>Product</dt><dd>${esc(prod.product_name)} <span class="comp">· ${esc(prod.manufacturer)} · ${esc(prod.pack_size_label)} · ₹${esc(prod.price_inr)}</span></dd></dl>
    <div class="verdict ${kind}">
      <div><div class="lbl">Route</div><div class="big">${esc(routeLabel[a.route] || a.route)}</div></div>
      <div><div class="lbl">Status</div><span class="chip ${statusChip[a.route_status] || ""}">${esc(a.route_status)}</span></div>
      <div><div class="lbl">Feasibility</div><div class="big">${fmt(sc)}</div></div>
      <div style="flex:1;min-width:200px"><div class="lbl">Why</div><div>${why}</div></div>
    </div>
    <h3>Hazard gate (WHO ATC rules)</h3>
    <div class="tablewrap"><table><tr><th>Ingredient</th><th>PubChem CID</th><th>WHO ATC</th><th>Gate</th><th>KB entry</th></tr>${ingRows}</table></div>
    <div class="two">
      <div><h3>Feasibility score</h3>
        ${sc != null ? `<div class="gauge"><div class="fill" style="width:${100 * sc}%"></div><div class="thr" style="left:${100 * P.threshold}%"></div></div>
        <div class="gauge-l"><span>0</span><span>threshold ${P.threshold}</span><span>1</span></div>` : ""}
        ${critBars}</div>
      <div><h3>Route options</h3>${opts || '<p class="empty">No reuse options (gated).</p>'}</div>
    </div>
    <h3>Evidence behind this decision</h3>${evHtml}`;
}

// ------------------------------------------------------------ step 4: ledger
async function buildRecord() {
  const m = S.ident.top_matches[S.matchIdx];
  S.record = await api("/api/records", {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({
      record_id: $("#rid").value.trim(), site_id: $("#site").value.trim(), units_collected: Number($("#units").value),
      product_id: m.product_id,
      identification: { ...S.ident, match_confidence: m.match_confidence, decision: (S.ident.match_decision || {}).status || null },
    }),
  });
  S.ledger = { done: [], events: [], tx: [], verify: null };
  $("#step4").classList.remove("disabled");
  renderLedger();
}

const LIFECYCLE = ["collected", "identified", "gated", "tested", "recovered", "dispatched", "disposed"];
function nextStages() {
  const last = S.ledger.done.at(-1);
  const a = S.record.assessment;
  const reuse = a.gate.passed && a.route !== "safe_disposal";
  if (!last) return ["collected"];
  if (last === "collected") return ["identified"];
  if (last === "identified") return ["gated"];
  if (last === "gated") return reuse ? ["tested", "disposed"] : ["disposed"];
  if (last === "tested") return ["recovered", "disposed"];
  if (last === "recovered") return ["dispatched", "disposed"];
  return [];
}
const DEST = { recover_and_purify: "reference_standard", crude_extract_industrial: "industrial_partner", mineral_agriculture: "agriculture", compost: "compost_facility" };

function snapshot(stage) {
  // What each stage's writer knows: collection first, then P1 identification, then P2 assessment.
  const r = structuredClone(S.record);
  r.ledger = { tx_hashes: [...S.ledger.tx], record_hash: S.ledger.lastHash || null };
  const i = LIFECYCLE.indexOf(stage);
  if (i < 1) delete r.identification;
  if (i < 2) delete r.assessment;
  const units = r.collection.units_collected;
  const q = r.quantities;
  if (stage === "tested") { q.units_tested = Number($("#q-tested").value); q.units_left = units - q.units_tested; }
  if (stage === "recovered") { q.units_recovered = Number($("#q-rec").value); q.units_left = units - q.units_tested - q.units_recovered; }
  if (stage === "dispatched") r.destination = { type: $("#q-dtype").value, receiver_id: $("#q-recv").value };
  if (stage === "disposed") r.disposal = { method: "authorised_incineration", operator_id: "WASTE-OP-02" };
  return r;
}

async function write(stage) {
  const msg = $("#lmsg");
  msg.className = "msg"; msg.textContent = `Writing ${stage}…`;
  try {
    const rec = snapshot(stage);
    const b = await api(`/api/ledger/${encodeURIComponent(rec.record_id)}/events`, {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ stage, record: rec }),
    });
    S.record.quantities = b.record.quantities;
    if (b.record.destination) S.record.destination = b.record.destination;
    S.ledger.tx = b.record.ledger.tx_hashes; S.ledger.lastHash = b.record.ledger.record_hash;
    S.ledger.done.push(stage); S.ledger.verify = null;
    S.ledger.lastRecord = b.record;
    await refreshTimeline();
    renderLedger(`Confirmed <b>${stage}</b> in block ${b.block_number} · gas ${Number(b.gas_used).toLocaleString()}`);
  } catch (e) { msg.className = "msg err"; msg.textContent = e.message; }
}
async function writeAll() {
  for (const s of nextStages().length ? ["collected", "identified", "gated"].filter((x) => !S.ledger.done.includes(x)) : []) await write(s);
}
async function refreshTimeline() {
  const b = await api(`/api/ledger/${encodeURIComponent(S.record.record_id)}`);
  S.ledger.events = b.events; S.ledger.state = b.state;
}
async function verify() {
  try { S.ledger.verify = await api(`/api/ledger/${encodeURIComponent(S.record.record_id)}/verify`); }
  catch (e) { S.ledger.verify = { valid: false, error: e.message }; }
  renderLedger();
}

function renderLedger(note = "") {
  const L = S.ledger, a = S.record.assessment, nexts = nextStages();
  const units = S.record.collection.units_collected;
  const q = S.record.quantities;
  const dests = ["reference_standard", "teaching_lab", "industrial_partner", "agriculture", "compost_facility"];
  const inputs = [];
  if (nexts.includes("tested")) inputs.push(`<label>Units tested<input id="q-tested" type="number" min="1" max="${units}" value="${Math.min(5, units)}" /></label>`);
  if (nexts.includes("recovered")) inputs.push(`<label>Units recovered<input id="q-rec" type="number" min="1" max="${units - q.units_tested}" value="${Math.max(1, units - q.units_tested - 5)}" /></label>`);
  if (nexts.includes("dispatched")) inputs.push(`<label>Destination<select id="q-dtype">${dests.map((d) => `<option ${d === DEST[a.route] ? "selected" : ""}>${d}</option>`).join("")}</select></label><label>Receiver ID<input id="q-recv" value="LAB-07" /></label>`);
  const v = L.verify;
  $("#ledger").className = "";
  $("#ledger").innerHTML = `
    <div class="lifecycle">${LIFECYCLE.map((s) => `<span class="lc ${L.done.includes(s) ? "done" : nexts.includes(s) ? "next" : ""}">${s}</span>`).join("")}</div>
    <p class="comp">Route from P2: <b>${esc(routeLabel[a.route])}</b> (${esc(a.route_status)}). ${a.gate.passed && a.route !== "safe_disposal" ? "Reuse path open: gated → tested → recovered → dispatched." : "Gate or routing sends this lot to disposal after the gated event."}</p>
    <div class="actions">
      ${inputs.join("")}
      ${L.done.length < 3 ? `<button id="b-all">Write collected → identified → gated</button>` : ""}
      ${nexts.map((s) => `<button class="${s === "disposed" && nexts.length > 1 ? "ghost" : ""}" data-s="${s}">Write ${s}</button>`).join("")}
      <button class="ghost" id="b-ver" ${L.done.length ? "" : "disabled"}>Verify integrity</button>
      <button class="ghost" id="b-new">New item</button>
    </div>
    <div id="lmsg" class="msg">${note}</div>
    ${v ? `<div class="verdict ${v.valid ? "ok" : "bad"}" style="margin-top:10px"><div><div class="lbl">Integrity</div><div class="big">${v.valid ? "PASS" : "FAIL"}</div></div>
      <div>${v.error ? esc(v.error) : `${v.offchain_event_count} off-chain snapshot(s) re-hashed and matched to ${v.onchain_event_count} on-chain event(s).`}</div></div>` : ""}
    <div class="two">
      <div><h3>On-chain timeline</h3>
        ${L.state ? `<p class="comp">Chain state: stage <b>${esc(L.state.stage)}</b> · collected ${L.state.units_collected} · tested ${L.state.units_tested} · recovered ${L.state.units_recovered} · left ${L.state.units_left}</p>` : ""}
        <ol class="timeline">${L.events.length ? L.events.map((e) => `<li><span class="dot"></span><div><div class="t">${esc(e.stage)} <span class="comp">block ${e.block_number} · ${Number(e.gas_used).toLocaleString()} gas</span></div>
          <div class="m">tx <code>${esc(e.transaction_hash)}</code><br/>record hash <code>${esc(e.record_hash)}</code><br/>${esc(e.stored_at)}</div></div></li>`).join("") : '<li class="empty">Nothing written yet.</li>'}</ol></div>
      <div><h3>Shared record (latest)</h3><pre>${esc(JSON.stringify(L.lastRecord || S.record, null, 2))}</pre></div>
    </div>`;
  $("#ledger").querySelectorAll("button[data-s]").forEach((b) => b.addEventListener("click", () => write(b.dataset.s)));
  $("#b-all")?.addEventListener("click", writeAll);
  $("#b-ver").addEventListener("click", verify);
  $("#b-new").addEventListener("click", () => { newRecordId(); resetFrom(3); document.querySelectorAll(".match").forEach((el) => el.classList.remove("sel")); window.scrollTo({ top: 0, behavior: "smooth" }); });
}

// ------------------------------------------------------------ catalogue tab
let catLoaded = false;
function bars(entries, max, fmtv = (v) => pct(v)) {
  return `<div class="bars">${entries.map(([k, v]) => `<div class="bar"><span>${esc(k)}</span><div class="track"><div class="fill" style="width:${(100 * v / max).toFixed(1)}%"></div></div><span class="val">${fmtv(v)}</span></div>`).join("")}</div>`;
}
async function loadCatalogue() {
  if (catLoaded) return; catLoaded = true;
  try {
    const o = await api("/api/overview");
    const g = o.gate, r = o.routes, c = o.coverage;
    const gateEntries = Object.entries(g.primary_reason_pct);
    const rx = r.route_x_status.map((x) => [`${routeLabel[x.route] || x.route} · ${x.route_status}`, x.pct]).sort((a, b) => b[1] - a[1]);
    const w = Object.entries(o.weights).map(([k, v]) => [`${k} · ${o.criteria_names[k]}`, v]);
    const cs = o.case_study.filter((x) => x.chosen);
    const mc = o.sensitivity_mc?.pilot_route_kept_share || {};
    $("#cat").className = "";
    $("#cat").innerHTML = `
      <div class="kpis">
        <div class="kpi"><div class="v">${g.products.toLocaleString()}</div><div class="l">products routed (India catalogue)</div></div>
        <div class="kpi"><div class="v">${pct(g.passed_pct)}</div><div class="l">pass the hazard gate</div></div>
        <div class="kpi"><div class="v">${pct(r.reuse_route_supported_pct)}</div><div class="l">get a supported reuse route</div></div>
        <div class="kpi"><div class="v">${c.kb_rows}</div><div class="l">KB rows from ${c.kb_distinct_dois} DOIs (${c.kb_grade_counts.A || 0} Grade A)</div></div>
      </div>
      <div class="two">
        <section class="card"><h3>Gate outcome (primary reason)</h3>${bars(gateEntries, 60)}</section>
        <section class="card"><h3>Route × status, all products</h3>${bars(rx, Math.max(...rx.map((x) => x[1])))}</section>
      </div>
      <div class="two">
        <section class="card"><h3>AHP criterion weights (CR ${o.consistency.CR})</h3>${bars(w, Math.max(...w.map((x) => x[1])), (v) => v.toFixed(3))}</section>
        <section class="card"><h3>Top-50 APIs</h3>
          <dl class="kv"><dt>Product coverage</dt><dd>${pct(c.top50_product_coverage_pct)}</dd>
            <dt>Gated</dt><dd>${c.top50_gated} of 50</dd><dt>Passing with a supported route</dt><dd>${c.top50_passing_with_supported_route} of ${c.top50_passing}</dd>
            <dt>Passing, no reuse evidence</dt><dd>${c.top50_passing_without_any_evidence.length} — <span class="comp">${esc(c.top50_passing_without_any_evidence.join(", "))}</span></dd></dl></section>
      </div>
      <section class="card"><h3>Pilot case study (single-API tablet)</h3><div class="tablewrap"><table>
        <tr><th>API</th><th>Route</th><th>Status</th><th class="num">Score</th>${["S", "M", "Y", "P", "V", "E", "D"].map((k) => `<th class="num">${k}</th>`).join("")}<th class="num">Route kept (MC around AHP)</th><th class="num">Route kept (uniform MC)</th></tr>
        ${cs.map((x) => `<tr><td><b>${esc(x.api)}</b></td><td>${esc(routeLabel[x.routed_to] || x.routed_to)}</td><td><span class="chip ${statusChip[x.status] || ""}">${esc(x.status)}</span></td><td class="num">${fmt(x.score)}</td>
          ${["S", "M", "Y", "P", "V", "E", "D"].map((k) => `<td class="num">${fmt(x[k], 2)}</td>`).join("")}
          <td class="num">${pct(100 * (mc.around_ahp_k50?.[x.api] ?? 0))}</td><td class="num">${pct(100 * (mc.uniform_dirichlet?.[x.api] ?? 0))}</td></tr>`).join("")}
      </table></div></section>
      <section class="card"><h3>Ranking agreement with published recovery yields</h3>
        <p>Spearman ρ, score without Y vs. yield: <b>${o.ranking.spearman_score_without_Y_vs_yield}</b> (n = ${o.ranking.n_apis}; random-baseline p = ${o.ranking.random_baseline_p_ge_observed_without_Y}). <span class="comp">${esc(o.ranking.caveat)}</span></p></section>`;
  } catch (e) { $("#cat").innerHTML = `<p class="msg err">${esc(e.message)}</p>`; catLoaded = false; }
}

loadStatus(); loadSamples(); setInterval(loadStatus, 15000);
