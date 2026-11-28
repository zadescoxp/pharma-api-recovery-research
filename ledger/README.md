# Blockchain lifecycle ledger (P3)

This folder completes the P3 module for the expired-medicine API reuse framework:

- permissioned-EVM smart contract for `collected`, `identified`, `gated`, `tested`,
  `recovered`, `dispatched`, and `disposed` events;
- stage-specific role-based access control and valid-transition enforcement;
- REST API that canonicalizes the team's shared record, writes its SHA-256 hash,
  and returns the transaction receipt;
- append-only local off-chain event store and on-chain/off-chain integrity check;
- small browser dashboard for writing and viewing one item's lifecycle;
- repeatable 10,000-record load test with latency, throughput, gas, and lifecycle cost;
- architecture, security, paper draft, and team-integration documentation.

## Why a permissioned EVM

The prototype uses an EVM contract developed with Hardhat, deployed in a controlled
consortium configuration. An EVM implementation gives a compact, testable prototype and
direct comparison with Debe et al.'s returned-drug Ethereum work, while permissioned
wallet enrollment gives collection sites, OCR services, assessors, laboratories,
dispatchers, and disposal operators controlled write access. A public mainnet is not
appropriate because the framework needs known institutional actors, predictable fees,
and privacy. The prototype therefore reports gas as a reproducible compute measure, not
as a claim about public-chain fiat cost.

## Quick start

Requirements: Node.js 20 or later.

```bash
cd ledger
npm install
npm test
npm run dev
```

`npm run dev` starts an ephemeral local EVM, deploys the contract, grants the development
wallet all six operational roles, and serves both the API and dashboard at
<http://127.0.0.1:3000>. Local mode disables API keys; Solidity role checks remain active.

In a second terminal, exercise the full recovery path:

```bash
cd ledger
npm run demo
```

Run the required benchmark:

```bash
cd ledger
npm run load:test
```

The benchmark defaults to 10,000 independent collection records in batches of 50 and
writes `results/load-test.json` plus `results/load-test.md`. Override only for development,
for example `RECORD_COUNT=100 npm run load:test`.

## API integration contract

The main write endpoint is:

```text
POST /api/records/{record_id}/events
x-api-key: <key assigned to the stage role>
content-type: application/json

{"stage":"identified","record":{...shared record...}}
```

Important endpoints:

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Chain and contract readiness |
| `GET /api/config` | Fixed stages, roles, and reuse routes |
| `POST /api/records/:id/events` | Validate, hash, and record one transition |
| `GET /api/records/:id` | Current chain state plus stored timeline (auditor key) |
| `GET /api/records/:id/verify` | Re-hash every snapshot and compare it with chain events (auditor key) |

The full specification is in [`docs/openapi.yaml`](docs/openapi.yaml), and a valid example
is in [`examples/shared-record.json`](examples/shared-record.json).

P1 and P2 should retain the returned `record` because it includes the new transaction hash.
The top-level `ledger` receipt is excluded from canonical hashing to avoid a circular hash;
all scientific and routing fields remain inside the hash boundary.

## Lifecycle and roles

```mermaid
stateDiagram-v2
    [*] --> Collected
    Collected --> Identified
    Identified --> Gated
    Gated --> Tested: gate passed / evidence supports testing
    Gated --> Disposed: gate failed or safe-disposal route
    Tested --> Recovered: recovery succeeds
    Tested --> Disposed: test or recovery fails
    Recovered --> Dispatched: receiver accepts material
    Recovered --> Disposed: material fails final acceptance
    Dispatched --> [*]
    Disposed --> [*]
```

| Events | Required contract role | Typical owner |
|---|---|---|
| `collected` | `COLLECTOR_ROLE` | take-back site |
| `identified` | `IDENTIFIER_ROLE` | P1 OCR/matching service |
| `gated` | `ASSESSOR_ROLE` | P2 hazard/routing service |
| `tested`, `recovered` | `LAB_ROLE` | approved recovery laboratory |
| `dispatched` | `DISPATCHER_ROLE` | logistics/receiver coordinator |
| `disposed` | `DISPOSER_ROLE` | authorized waste operator |

## Persistent deployment

1. Start a local node with `npx hardhat node` or use an approved consortium EVM RPC.
2. Copy `.env.example` to `.env` and use dedicated development secrets.
3. Deploy with `npm run deploy:local` (or `npx hardhat run scripts/deploy.js --network external`).
4. Put the deployed address in `CONTRACT_ADDRESS`, then run `npm run api`.
5. Set `AUTH_DISABLED=false`, configure `AUDITOR_API_KEY` and an explicit `CORS_ORIGIN`,
   and use separate writer keys and, in production, separate role wallets
   or signer services backed by a KMS/HSM.

Never commit `.env`, production private keys, patient data, pricing data, or the runtime
event store. A real consortium deployment must add TLS, institutional identity enrollment,
backups, retention rules, key rotation, monitoring, and independent contract review.

## Module map

```text
contracts/   Solidity ledger and access control
src/         API, hashing, validation, authentication, and off-chain store
dashboard/   Lifecycle web interface
scripts/     Deployment, demo, and load-test runners
test/        Contract, canonical-hash, and API tests
docs/        Architecture, OpenAPI, paper draft, and team workflow
results/     Reproducible benchmark outputs
```
