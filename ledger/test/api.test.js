const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { expect } = require("chai");
const request = require("supertest");
const { ethers } = require("hardhat");
const { createApp } = require("../src/app");
const { JsonlEventStore } = require("../src/event-store");

describe("ledger REST API", function () {
  let ledger;
  let app;
  let temporaryDirectory;

  beforeEach(async function () {
    const [deployer] = await ethers.getSigners();
    const factory = await ethers.getContractFactory("MedicineLifecycleLedger");
    ledger = await factory.deploy();
    await ledger.waitForDeployment();
    for (const roleName of [
      "COLLECTOR_ROLE",
      "IDENTIFIER_ROLE",
      "ASSESSOR_ROLE",
      "LAB_ROLE",
      "DISPATCHER_ROLE",
      "DISPOSER_ROLE",
    ]) {
      await ledger.setRole(await ledger[roleName](), deployer.address, true);
    }
    temporaryDirectory = await fs.mkdtemp(path.join(os.tmpdir(), "medicine-ledger-test-"));
    app = createApp({
      contract: ledger,
      eventStore: new JsonlEventStore(path.join(temporaryDirectory, "events.jsonl")),
      authDisabled: true,
    });
  });

  afterEach(async function () {
    await fs.rm(temporaryDirectory, { recursive: true, force: true });
  });

  it("serves the API without a frontend at the root URL", async function () {
    await request(app).get("/").expect(404);
    await request(app).get("/api/health").expect(200);
  });

  it("writes, reads and verifies a collected record", async function () {
    const record = {
      record_id: "api-record-1",
      collection: {
        site_id: "TB-PUNE-014",
        collected_at: "2026-12-01T10:30:00Z",
        units_collected: 30,
      },
      quantities: { units_tested: 0, units_recovered: 0, units_left: 30 },
    };

    const created = await request(app)
      .post("/api/records/api-record-1/events")
      .send({ stage: "collected", record })
      .expect(201);
    expect(created.body.record.ledger.tx_hashes).to.have.length(1);
    expect(created.body.record_hash).to.match(/^0x[0-9a-f]{64}$/);

    const fetched = await request(app).get("/api/records/api-record-1").expect(200);
    expect(fetched.body.state.stage).to.equal("collected");
    expect(fetched.body.events).to.have.length(1);

    const verified = await request(app)
      .get("/api/records/api-record-1/verify")
      .expect(200);
    expect(verified.body.valid).to.equal(true);
  });

  it("rejects a URL/body record ID mismatch", async function () {
    const response = await request(app)
      .post("/api/records/wrong/events")
      .send({
        stage: "collected",
        record: {
          record_id: "right",
          collection: { units_collected: 1 },
        },
      })
      .expect(400);
    expect(response.body.error).to.contain("must equal");
  });

  it("enforces API keys when authentication is enabled", async function () {
    app = createApp({
      contract: ledger,
      eventStore: new JsonlEventStore(path.join(temporaryDirectory, "secure.jsonl")),
      authDisabled: false,
      apiKeys: { collector: "collector-secret", auditor: "auditor-secret" },
    });
    const payload = {
      stage: "collected",
      record: {
        record_id: "secured",
        collection: { units_collected: 1 },
      },
    };
    await request(app).post("/api/records/secured/events").send(payload).expect(403);
    await request(app)
      .post("/api/records/secured/events")
      .set("x-api-key", "collector-secret")
      .send(payload)
      .expect(201);
    await request(app).get("/api/records/secured").expect(403);
    await request(app)
      .get("/api/records/secured")
      .set("x-api-key", "auditor-secret")
      .expect(200);
  });
});
