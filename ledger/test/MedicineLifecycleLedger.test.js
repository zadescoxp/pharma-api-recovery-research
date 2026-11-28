const { expect } = require("chai");
const { ethers } = require("hardhat");

describe("MedicineLifecycleLedger", function () {
  let ledger;
  let admin;
  let collector;
  let identifier;
  let assessor;
  let lab;
  let dispatcher;
  let disposer;

  const id = (value) => ethers.sha256(ethers.toUtf8Bytes(`id:${value}`));
  const snapshot = (value) => ethers.sha256(ethers.toUtf8Bytes(`snapshot:${value}`));

  beforeEach(async function () {
    [admin, collector, identifier, assessor, lab, dispatcher, disposer] =
      await ethers.getSigners();
    const factory = await ethers.getContractFactory("MedicineLifecycleLedger");
    ledger = await factory.deploy();
    await ledger.waitForDeployment();

    const assignments = [
      ["COLLECTOR_ROLE", collector],
      ["IDENTIFIER_ROLE", identifier],
      ["ASSESSOR_ROLE", assessor],
      ["LAB_ROLE", lab],
      ["DISPATCHER_ROLE", dispatcher],
      ["DISPOSER_ROLE", disposer],
    ];
    for (const [roleName, account] of assignments) {
      await ledger.setRole(await ledger[roleName](), account.address, true);
    }
  });

  async function append(actor, recordId, stage, number, quantities) {
    return ledger
      .connect(actor)
      .appendEvent(recordId, stage, snapshot(number), ...quantities);
  }

  it("records the recovery-and-dispatch lifecycle in order", async function () {
    const recordId = id("recovery");
    await expect(append(collector, recordId, 1, 1, [30, 0, 0, 30]))
      .to.emit(ledger, "LifecycleEvent")
      .withArgs(recordId, 1, snapshot(1), collector.address, anyValue, 30, 0, 0, 30, 1);
    await append(identifier, recordId, 2, 2, [30, 0, 0, 30]);
    await append(assessor, recordId, 3, 3, [30, 0, 0, 30]);
    await append(lab, recordId, 4, 4, [30, 5, 0, 25]);
    await append(lab, recordId, 5, 5, [30, 5, 20, 5]);
    await append(dispatcher, recordId, 6, 6, [30, 5, 20, 5]);

    const state = await ledger.getRecord(recordId);
    expect(state.stage).to.equal(6);
    expect(state.eventCount).to.equal(6);
    expect(state.unitsCollected).to.equal(30);
    expect(state.unitsTested).to.equal(5);
    expect(state.unitsRecovered).to.equal(20);
    expect(state.unitsLeft).to.equal(5);
    expect(state.latestRecordHash).to.equal(snapshot(6));
  });

  it("allows a failed gate to route directly to disposal", async function () {
    const recordId = id("disposal");
    await append(collector, recordId, 1, 1, [12, 0, 0, 12]);
    await append(identifier, recordId, 2, 2, [12, 0, 0, 12]);
    await append(assessor, recordId, 3, 3, [12, 0, 0, 12]);
    await append(disposer, recordId, 7, 4, [12, 0, 0, 12]);
    expect((await ledger.getRecord(recordId)).stage).to.equal(7);
  });

  it("rejects out-of-order lifecycle events", async function () {
    const recordId = id("bad-order");
    await expect(
      append(identifier, recordId, 2, 1, [10, 0, 0, 10]),
    ).to.be.revertedWithCustomError(ledger, "InvalidTransition");
  });

  it("rejects an actor without the stage role", async function () {
    const recordId = id("unauthorized");
    await expect(
      append(identifier, recordId, 1, 1, [10, 0, 0, 10]),
    )
      .to.be.revertedWithCustomError(ledger, "AccessDenied")
      .withArgs(await ledger.COLLECTOR_ROLE(), identifier.address);
  });

  it("rejects inconsistent quantities", async function () {
    const recordId = id("bad-quantity");
    await expect(
      append(collector, recordId, 1, 1, [10, 6, 0, 5]),
    ).to.be.revertedWithCustomError(ledger, "InvalidQuantity");
  });

  it("rejects quantity totals that move backward", async function () {
    const recordId = id("backward-quantity");
    await append(collector, recordId, 1, 1, [10, 0, 0, 10]);
    await append(identifier, recordId, 2, 2, [10, 0, 0, 10]);
    await append(assessor, recordId, 3, 3, [10, 0, 0, 10]);
    await append(lab, recordId, 4, 4, [10, 2, 0, 8]);
    await expect(
      append(lab, recordId, 5, 5, [10, 1, 3, 6]),
    ).to.be.revertedWithCustomError(ledger, "InvalidQuantity");
  });

  it("supports bounded batch collection", async function () {
    const ids = [id("batch-1"), id("batch-2"), id("batch-3")];
    const hashes = [snapshot("batch-1"), snapshot("batch-2"), snapshot("batch-3")];
    await ledger.connect(collector).collectBatch(ids, hashes, [3, 4, 5]);

    expect((await ledger.getRecord(ids[0])).stage).to.equal(1);
    expect((await ledger.getRecord(ids[2])).unitsCollected).to.equal(5);
  });

  it("lets the administrator revoke a role", async function () {
    const role = await ledger.COLLECTOR_ROLE();
    await ledger.connect(admin).setRole(role, collector.address, false);
    expect(await ledger.hasRole(role, collector.address)).to.equal(false);
    await expect(
      append(collector, id("revoked"), 1, 1, [10, 0, 0, 10]),
    ).to.be.revertedWithCustomError(ledger, "AccessDenied");
  });
});

const anyValue = require("@nomicfoundation/hardhat-chai-matchers/withArgs").anyValue;
