const path = require("node:path");
const express = require("express");
const cors = require("cors");
const helmet = require("helmet");

const { authorizeRead, authorizeStage } = require("./auth");
const { hashRecord, hashRecordId } = require("./canonical-record");
const { ROUTES, STAGES, STAGE_NAMES, STAGE_ROLES, validateRecord } = require("./domain");

function serializeState(state) {
  return {
    stage: STAGE_NAMES[Number(state.stage)] ?? "none",
    updated_at_unix: Number(state.updatedAt),
    event_count: Number(state.eventCount),
    units_collected: Number(state.unitsCollected),
    units_tested: Number(state.unitsTested),
    units_recovered: Number(state.unitsRecovered),
    units_left: Number(state.unitsLeft),
    latest_record_hash: state.latestRecordHash,
  };
}

function serializeChainEvent(log) {
  const args = log.args;
  return {
    record_id_hash: args.recordIdHash,
    stage: STAGE_NAMES[Number(args.stage)] ?? `unknown:${args.stage}`,
    record_hash: args.recordHash,
    actor: args.actor,
    timestamp_unix: Number(args.timestamp),
    units_collected: Number(args.unitsCollected),
    units_tested: Number(args.unitsTested),
    units_recovered: Number(args.unitsRecovered),
    units_left: Number(args.unitsLeft),
    sequence: Number(args.sequence),
    transaction_hash: log.transactionHash,
    block_number: log.blockNumber,
  };
}

function createApp({ contract, eventStore, authDisabled = false, apiKeys = {} }) {
  if (!contract) throw new TypeError("contract is required");
  if (!eventStore) throw new TypeError("eventStore is required");

  const app = express();
  app.disable("x-powered-by");
  app.use(helmet({ contentSecurityPolicy: false }));
  app.use(
    cors({
      origin: process.env.CORS_ORIGIN
        ? process.env.CORS_ORIGIN.split(",").map((origin) => origin.trim())
        : false,
    }),
  );
  app.use(express.json({ limit: "1mb" }));
  app.use(express.static(path.join(__dirname, "..", "dashboard")));

  app.get("/api/health", async (_request, response, next) => {
    try {
      const runner = contract.runner;
      const network = await runner.provider.getNetwork();
      response.json({
        status: "ok",
        chain_id: Number(network.chainId),
        contract_address: await contract.getAddress(),
        auth_disabled: authDisabled,
      });
    } catch (error) {
      next(error);
    }
  });

  app.get("/api/config", (_request, response) => {
    response.json({ stages: Object.keys(STAGES), stage_roles: STAGE_ROLES, routes: ROUTES });
  });

  app.post("/api/records/:recordId/events", async (request, response, next) => {
    try {
      const { stage, record } = request.body ?? {};
      const quantities = validateRecord(record, stage, request.params.recordId);
      authorizeStage(stage, request.get("x-api-key"), {
        authDisabled,
        apiKeys,
      });

      const recordIdHash = hashRecordId(record.record_id);
      const recordHash = hashRecord(record);
      const transaction = await contract.appendEvent(
        recordIdHash,
        STAGES[stage],
        recordHash,
        quantities.collected,
        quantities.tested,
        quantities.recovered,
        quantities.left,
      );
      const receipt = await transaction.wait();

      const existingHashes = Array.isArray(record.ledger?.tx_hashes)
        ? record.ledger.tx_hashes
        : [];
      const updatedRecord = structuredClone(record);
      updatedRecord.ledger = {
        ...(record.ledger ?? {}),
        tx_hashes: [...existingHashes, receipt.hash],
        record_hash: `sha256:${recordHash.slice(2)}`,
        contract_address: await contract.getAddress(),
      };

      const storedEvent = {
        schema_version: 1,
        record_id: record.record_id,
        record_id_hash: recordIdHash,
        stage,
        record_hash: recordHash,
        transaction_hash: receipt.hash,
        block_number: receipt.blockNumber,
        gas_used: receipt.gasUsed.toString(),
        stored_at: new Date().toISOString(),
        record: updatedRecord,
      };
      await eventStore.append(storedEvent);

      response.status(201).json(storedEvent);
    } catch (error) {
      next(error);
    }
  });

  app.get("/api/records/:recordId", async (request, response, next) => {
    try {
      authorizeRead(request.get("x-api-key"), { authDisabled, apiKeys });
      const recordIdHash = hashRecordId(request.params.recordId);
      const [events, state] = await Promise.all([
        eventStore.forRecord(request.params.recordId),
        contract.getRecord(recordIdHash),
      ]);
      if (events.length === 0 && Number(state.stage) === 0) {
        return response.status(404).json({ error: "record not found" });
      }
      return response.json({
        record_id: request.params.recordId,
        record_id_hash: recordIdHash,
        state: serializeState(state),
        events,
      });
    } catch (error) {
      return next(error);
    }
  });

  app.get("/api/records/:recordId/verify", async (request, response, next) => {
    try {
      authorizeRead(request.get("x-api-key"), { authDisabled, apiKeys });
      const recordIdHash = hashRecordId(request.params.recordId);
      const storedEvents = await eventStore.forRecord(request.params.recordId);
      const chainLogs = await contract.queryFilter(
        contract.filters.LifecycleEvent(recordIdHash),
        0,
        "latest",
      );
      const chainEvents = chainLogs.map(serializeChainEvent);

      const offchainChecks = storedEvents.map((event) => ({
        stage: event.stage,
        transaction_hash: event.transaction_hash,
        expected: event.record_hash,
        recomputed: hashRecord(event.record),
        valid: event.record_hash === hashRecord(event.record),
      }));
      const chainChecks = storedEvents.map((event, index) => ({
        stage: event.stage,
        stored_hash: event.record_hash,
        chain_hash: chainEvents[index]?.record_hash ?? null,
        valid: event.record_hash === chainEvents[index]?.record_hash,
      }));
      const valid =
        storedEvents.length === chainEvents.length &&
        offchainChecks.every((check) => check.valid) &&
        chainChecks.every((check) => check.valid);

      response.status(valid ? 200 : 409).json({
        record_id: request.params.recordId,
        valid,
        offchain_event_count: storedEvents.length,
        onchain_event_count: chainEvents.length,
        offchain_checks: offchainChecks,
        chain_checks: chainChecks,
        chain_events: chainEvents,
      });
    } catch (error) {
      next(error);
    }
  });

  app.use((error, _request, response, _next) => {
    const validationError = error instanceof TypeError;
    const status = error.status ?? (validationError ? 400 : 500);
    response.status(status).json({
      error: status === 500 ? "ledger operation failed" : error.message,
      ...(process.env.NODE_ENV === "development" ? { detail: error.message } : {}),
    });
  });

  return app;
}

module.exports = { createApp, serializeChainEvent, serializeState };
