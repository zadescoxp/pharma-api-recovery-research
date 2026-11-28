const crypto = require("node:crypto");
const canonicalize = require("canonicalize");

function withoutLedger(record) {
  if (!record || typeof record !== "object" || Array.isArray(record)) {
    throw new TypeError("record must be a JSON object");
  }

  const copy = structuredClone(record);
  delete copy.ledger;
  return copy;
}

function canonicalRecord(record) {
  const serialized = canonicalize(withoutLedger(record));
  if (!serialized) {
    throw new TypeError("record could not be canonicalized");
  }
  return serialized;
}

function sha256Bytes32(value) {
  return `0x${crypto.createHash("sha256").update(value).digest("hex")}`;
}

function hashRecord(record) {
  return sha256Bytes32(canonicalRecord(record));
}

function hashRecordId(recordId) {
  if (typeof recordId !== "string" || !recordId.trim()) {
    throw new TypeError("record_id must be a non-empty string");
  }
  return sha256Bytes32(recordId);
}

module.exports = {
  canonicalRecord,
  hashRecord,
  hashRecordId,
  withoutLedger,
};
