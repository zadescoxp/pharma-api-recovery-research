const STAGES = Object.freeze({
  collected: 1,
  identified: 2,
  gated: 3,
  tested: 4,
  recovered: 5,
  dispatched: 6,
  disposed: 7,
});

const STAGE_NAMES = Object.freeze(
  Object.fromEntries(Object.entries(STAGES).map(([name, value]) => [value, name])),
);

const STAGE_ROLES = Object.freeze({
  collected: "collector",
  identified: "identifier",
  gated: "assessor",
  tested: "lab",
  recovered: "lab",
  dispatched: "dispatcher",
  disposed: "disposer",
});

const ROUTES = Object.freeze([
  "recover_and_purify",
  "crude_extract_industrial",
  "mineral_agriculture",
  "compost",
  "safe_disposal",
]);

function asUint32(value, fieldName, { required = false } = {}) {
  if (value === undefined || value === null) {
    if (required) throw new TypeError(`${fieldName} is required`);
    return 0;
  }
  if (!Number.isInteger(value) || value < 0 || value > 4_294_967_295) {
    throw new TypeError(`${fieldName} must be an integer from 0 to 4294967295`);
  }
  return value;
}

function extractQuantities(record) {
  const collected = asUint32(
    record.collection?.units_collected,
    "collection.units_collected",
    { required: true },
  );
  if (collected === 0) {
    throw new TypeError("collection.units_collected must be greater than zero");
  }

  const tested = asUint32(record.quantities?.units_tested, "quantities.units_tested");
  const recovered = asUint32(
    record.quantities?.units_recovered,
    "quantities.units_recovered",
  );
  const defaultLeft = collected - tested - recovered;
  const left = asUint32(
    record.quantities?.units_left ?? (defaultLeft >= 0 ? defaultLeft : undefined),
    "quantities.units_left",
    { required: defaultLeft < 0 },
  );

  if (tested + recovered + left > collected) {
    throw new TypeError(
      "units_tested + units_recovered + units_left cannot exceed units_collected",
    );
  }

  return { collected, tested, recovered, left };
}

function validateRecord(record, stage, pathRecordId) {
  if (!record || typeof record !== "object" || Array.isArray(record)) {
    throw new TypeError("record must be a JSON object");
  }
  if (typeof record.record_id !== "string" || !record.record_id.trim()) {
    throw new TypeError("record.record_id must be a non-empty string");
  }
  if (record.record_id !== pathRecordId) {
    throw new TypeError("URL recordId must equal record.record_id");
  }
  if (!STAGES[stage]) {
    throw new TypeError(`stage must be one of: ${Object.keys(STAGES).join(", ")}`);
  }
  if (!record.collection || typeof record.collection !== "object") {
    throw new TypeError("record.collection is required");
  }

  const quantities = extractQuantities(record);

  if (STAGES[stage] >= STAGES.identified) {
    if (!Array.isArray(record.identification?.apis) || record.identification.apis.length === 0) {
      throw new TypeError("identification.apis must contain at least one API");
    }
    if (!record.identification?.dosage_form) {
      throw new TypeError("identification.dosage_form is required");
    }
  }

  if (STAGES[stage] >= STAGES.gated) {
    if (typeof record.assessment?.gate?.passed !== "boolean") {
      throw new TypeError("assessment.gate.passed must be a boolean");
    }
    if (record.assessment.route && !ROUTES.includes(record.assessment.route)) {
      throw new TypeError(`assessment.route must be one of: ${ROUTES.join(", ")}`);
    }
  }

  if (stage === "tested" && quantities.tested === 0) {
    throw new TypeError("quantities.units_tested must be greater than zero for tested");
  }
  if (
    ["tested", "recovered", "dispatched"].includes(stage) &&
    record.assessment.gate.passed !== true
  ) {
    throw new TypeError(`${stage} requires assessment.gate.passed to be true`);
  }
  if (["recovered", "dispatched"].includes(stage) && quantities.recovered === 0) {
    throw new TypeError(
      `quantities.units_recovered must be greater than zero for ${stage}`,
    );
  }
  if (stage === "dispatched") {
    if (!record.destination?.type || !record.destination?.receiver_id) {
      throw new TypeError(
        "destination.type and destination.receiver_id are required for dispatched",
      );
    }
  }

  return quantities;
}

module.exports = {
  ROUTES,
  STAGES,
  STAGE_NAMES,
  STAGE_ROLES,
  extractQuantities,
  validateRecord,
};
