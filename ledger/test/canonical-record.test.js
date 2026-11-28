const { expect } = require("chai");
const { canonicalRecord, hashRecord } = require("../src/canonical-record");

describe("canonical record hashing", function () {
  it("is independent of object key order", function () {
    const left = { record_id: "one", collection: { site_id: "A", units_collected: 2 } };
    const right = { collection: { units_collected: 2, site_id: "A" }, record_id: "one" };
    expect(canonicalRecord(left)).to.equal(canonicalRecord(right));
    expect(hashRecord(left)).to.equal(hashRecord(right));
  });

  it("excludes the top-level ledger receipt to avoid a circular hash", function () {
    const before = { record_id: "one", collection: {}, ledger: { tx_hashes: [] } };
    const after = {
      record_id: "one",
      collection: {},
      ledger: { tx_hashes: ["0x123"], record_hash: "sha256:abc" },
    };
    expect(hashRecord(before)).to.equal(hashRecord(after));
  });

  it("changes when a domain field changes", function () {
    const before = { record_id: "one", quantities: { units_left: 5 } };
    const after = { record_id: "one", quantities: { units_left: 4 } };
    expect(hashRecord(before)).not.to.equal(hashRecord(after));
  });
});
