const fs = require("node:fs/promises");
const path = require("node:path");

const baseUrl = process.env.API_URL ?? "http://127.0.0.1:3000";

async function postStage(stage, record) {
  const response = await fetch(
    `${baseUrl}/api/records/${encodeURIComponent(record.record_id)}/events`,
    {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ stage, record }),
    },
  );
  const body = await response.json();
  if (!response.ok) throw new Error(`${stage}: ${JSON.stringify(body)}`);
  process.stdout.write(`${stage.padEnd(11)} ${body.transaction_hash}\n`);
  return body.record;
}

async function main() {
  const samplePath = path.join(__dirname, "..", "examples", "shared-record.json");
  let record = JSON.parse(await fs.readFile(samplePath, "utf8"));
  record.record_id = `demo-${Date.now()}`;
  record.collection.collected_at = new Date().toISOString();

  const identification = record.identification;
  const assessment = record.assessment;
  const destination = record.destination;
  delete record.identification;
  delete record.assessment;
  delete record.destination;
  record.quantities = { units_tested: 0, units_recovered: 0, units_left: 30 };

  record = await postStage("collected", record);
  record.identification = identification;
  record = await postStage("identified", record);
  record.assessment = assessment;
  record = await postStage("gated", record);
  record.quantities = { units_tested: 5, units_recovered: 0, units_left: 25 };
  record = await postStage("tested", record);
  record.quantities = { units_tested: 5, units_recovered: 20, units_left: 5 };
  record = await postStage("recovered", record);
  record.destination = destination;
  record = await postStage("dispatched", record);

  const verification = await fetch(
    `${baseUrl}/api/records/${encodeURIComponent(record.record_id)}/verify`,
  ).then((response) => response.json());
  process.stdout.write(`verification ${verification.valid ? "PASS" : "FAIL"}\n`);
  process.stdout.write(`record API ${baseUrl}/api/records/${encodeURIComponent(record.record_id)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack ?? error.message}\n`);
  process.exitCode = 1;
});
