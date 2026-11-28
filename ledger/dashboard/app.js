const elements = {
  health: document.querySelector("#health"),
  stage: document.querySelector("#stage"),
  writeApiKey: document.querySelector("#write-api-key"),
  readApiKey: document.querySelector("#read-api-key"),
  recordJson: document.querySelector("#record-json"),
  sampleButton: document.querySelector("#sample-button"),
  writeButton: document.querySelector("#write-button"),
  loadButton: document.querySelector("#load-button"),
  verifyButton: document.querySelector("#verify-button"),
  message: document.querySelector("#message"),
  timeline: document.querySelector("#timeline"),
  summary: document.querySelector("#summary"),
  verification: document.querySelector("#verification-badge"),
};

const sampleRecord = {
  record_id: "demo-record-001",
  collection: {
    site_id: "TB-PUNE-014",
    collected_at: new Date().toISOString(),
    units_collected: 30,
  },
  quantities: { units_tested: 0, units_recovered: 0, units_left: 30 },
  ledger: { tx_hashes: [], record_hash: null },
};

function setMessage(value, isError = false) {
  elements.message.textContent = value;
  elements.message.classList.toggle("error", isError);
}

function setStatus(element, value, kind = "neutral") {
  element.textContent = value;
  element.className = `status ${kind}`;
}

function readRecord() {
  try {
    return JSON.parse(elements.recordJson.value);
  } catch (error) {
    throw new Error(`Record JSON is invalid: ${error.message}`);
  }
}

function formatRecord(record) {
  elements.recordJson.value = JSON.stringify(record, null, 2);
}

function recordId() {
  const record = readRecord();
  if (!record.record_id) throw new Error("record_id is required");
  return record.record_id;
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error ?? JSON.stringify(body));
  return body;
}

function auditorHeaders() {
  return elements.readApiKey.value ? { "x-api-key": elements.readApiKey.value } : {};
}

function timelineItem(event) {
  const item = document.createElement("li");
  item.innerHTML = `
    <div class="event-marker"></div>
    <div class="event-body">
      <div class="event-title">
        <strong>${event.stage}</strong>
        <span>block ${event.block_number}</span>
      </div>
      <div class="event-meta">
        <code>${event.transaction_hash}</code>
        <span>${event.stored_at}</span>
        <span>${Number(event.gas_used).toLocaleString()} gas</span>
      </div>
    </div>`;
  return item;
}

async function loadTimeline() {
  const id = recordId();
  const body = await api(`/api/records/${encodeURIComponent(id)}`, {
    headers: auditorHeaders(),
  });
  elements.timeline.replaceChildren();
  body.events.forEach((event) => elements.timeline.append(timelineItem(event)));
  elements.summary.innerHTML = `
    <div><span>Current stage</span><strong>${body.state.stage}</strong></div>
    <div><span>Events</span><strong>${body.state.event_count}</strong></div>
    <div><span>Collected</span><strong>${body.state.units_collected}</strong></div>
    <div><span>Left</span><strong>${body.state.units_left}</strong></div>`;
  setMessage(`Loaded ${body.events.length} event(s) for ${id}.`);
}

async function writeEvent() {
  const record = readRecord();
  const headers = { "content-type": "application/json" };
  if (elements.writeApiKey.value) headers["x-api-key"] = elements.writeApiKey.value;
  const body = await api(`/api/records/${encodeURIComponent(record.record_id)}/events`, {
    method: "POST",
    headers,
    body: JSON.stringify({ stage: elements.stage.value, record }),
  });
  formatRecord(body.record);
  setMessage(`Confirmed ${body.stage} in block ${body.block_number}.\n${body.transaction_hash}`);
  setStatus(elements.verification, "Needs verification", "warning");
  await loadTimeline();
}

async function verify() {
  const id = recordId();
  const body = await api(`/api/records/${encodeURIComponent(id)}/verify`, {
    headers: auditorHeaders(),
  });
  setStatus(
    elements.verification,
    body.valid ? "Integrity verified" : "Verification failed",
    body.valid ? "success" : "error",
  );
  setMessage(
    `${body.valid ? "PASS" : "FAIL"}: ${body.offchain_event_count} off-chain and ${body.onchain_event_count} on-chain event(s).`,
    !body.valid,
  );
}

async function initialize() {
  formatRecord(sampleRecord);
  const requestedId = new URLSearchParams(window.location.search).get("record_id");
  try {
    const [health, config] = await Promise.all([api("/api/health"), api("/api/config")]);
    setStatus(elements.health, `Chain ${health.chain_id} connected`, "success");
    config.stages.forEach((stage) => {
      const option = document.createElement("option");
      option.value = stage;
      option.textContent = `${stage} · ${config.stage_roles[stage]}`;
      elements.stage.append(option);
    });
    if (requestedId) {
      sampleRecord.record_id = requestedId;
      formatRecord(sampleRecord);
      await loadTimeline();
    }
  } catch (error) {
    setStatus(elements.health, "Disconnected", "error");
    setMessage(error.message, true);
  }
}

elements.sampleButton.addEventListener("click", () => {
  formatRecord({ ...sampleRecord, record_id: `demo-${Date.now()}` });
  setMessage("Fresh collection-stage sample loaded.");
});
elements.writeButton.addEventListener("click", () =>
  writeEvent().catch((error) => setMessage(error.message, true)),
);
elements.loadButton.addEventListener("click", () =>
  loadTimeline().catch((error) => setMessage(error.message, true)),
);
elements.verifyButton.addEventListener("click", () =>
  verify().catch((error) => {
    setStatus(elements.verification, "Verification failed", "error");
    setMessage(error.message, true);
  }),
);

initialize();
