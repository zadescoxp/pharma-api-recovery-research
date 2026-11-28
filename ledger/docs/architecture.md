# Ledger architecture and security design

## System boundary

```mermaid
flowchart LR
    A[Collection site] -->|collection snapshot| API
    B[P1 OCR + matching] -->|identification snapshot| API
    C[P2 gate + routing] -->|assessment snapshot| API
    D[Lab / receiver / disposer] -->|quantity and outcome snapshot| API
    API[Ledger REST API] --> V[Schema and transition validation]
    V --> H[Canonical JSON + SHA-256]
    H --> SC[MedicineLifecycleLedger contract]
    H --> OS[(Controlled off-chain JSONL in prototype)]
    SC --> EV[(Consortium EVM event log)]
    OS --> Verify[Lifecycle history and verification API]
    EV --> Verify
```

The API receives the shared record, validates stage-specific fields, removes the top-level
`ledger` receipt, canonicalizes the remaining JSON, and computes SHA-256. It hashes
`record_id` separately, so a human-readable or operational identifier is not published.
The contract stores the latest record hash and aggregate state and emits every version as
an event. The prototype stores full snapshots in a permission-protected local JSONL file;
a deployment should replace that adapter with encrypted institutional object/database
storage while preserving the hash algorithm.

## State and transaction model

Every record begins at `Collected` and moves only through an allowed edge. The normal
reuse branch is collected → identified → gated → tested → recovered → dispatched. The
disposal branch can terminate after gating, testing, or recovery. `Dispatched` and
`Disposed` are terminal states in this prototype. This catches skipped, repeated, and
contradictory lifecycle claims in the contract rather than only in the interface.

The on-chain `RecordState` contains stage, update time, event count, four aggregate
quantities, and the latest record hash. Each `LifecycleEvent` adds the hashed record ID,
actor wallet, record hash, stage, timestamp, quantities, and sequence number. Quantities
use the shared contract's integer "units" semantics; the team must not silently mix packs,
tablets, mass, and volume.

## Authorization

| Contract role | Permitted events |
|---|---|
| `DEFAULT_ADMIN_ROLE` | grant or revoke roles only |
| `COLLECTOR_ROLE` | `Collected` and bounded collection batches |
| `IDENTIFIER_ROLE` | `Identified` |
| `ASSESSOR_ROLE` | `Gated` |
| `LAB_ROLE` | `Tested`, `Recovered` |
| `DISPATCHER_ROLE` | `Dispatched` |
| `DISPOSER_ROLE` | `Disposed` |

The API adds per-role writer keys and a separate auditor key as a first gateway check;
cross-origin browser access is disabled unless an allowed origin is configured. Contract wallet roles are the final
authorization check and cannot be bypassed by direct RPC submission. In a real pilot, each
institution should use a separate signer held in a KMS/HSM, and the API should authenticate
people/services with institutional OIDC or mTLS rather than static API keys.

## Privacy and integrity

Only hashes, aggregate quantities, actors, stages, and timestamps are public to consortium
members. OCR text, medicine names, evidence IDs, site details, routes, and destination
details remain off-chain. The application must reject patient identifiers and retail/API
pricing before storage; this prototype cannot detect every sensitive free-text field.

The verifier provides two checks: it recomputes each off-chain snapshot hash, and it
compares that hash sequence with contract events. Any changed snapshot, removed event, or
different chain value causes verification to fail. This proves integrity relative to the
time of writing; it does not prove that a sensor, OCR output, quantity, or human decision
was true when entered. That oracle limitation must remain explicit in the paper.

## Threats and controls

| Threat | Current control | Production addition |
|---|---|---|
| Unauthorized writer or record reader | contract role, stage API key, auditor API key, restricted CORS | OIDC/mTLS, record-level policy, KMS signers, separate role services |
| Event reordering/skipping | contract transition state machine | governance-approved upgrade/migration process |
| Off-chain alteration | canonical hash and verifier | immutable encrypted object versions and backups |
| Identifier disclosure | SHA-256 of record ID | high-entropy UUIDs and tenant-specific keyed IDs |
| Key compromise | role revocation | rotation, multisig administration, HSM, incident procedure |
| Denial of service | 1 MB request limit, batch bound of 100 | gateway quotas, queues, monitoring, redundant nodes |
| Smart-contract defect | unit/integration tests, simple non-upgradeable design | independent audit, static analysis, formal invariants |
| False source data | actor attribution only | calibrated devices, signed OCR/assessment outputs, audits |

## Deployment recommendation

For research reproduction, Hardhat's in-process EVM is sufficient. For a pilot, use a
permissioned EVM client/network operated by at least the regulator, one collection or
hospital consortium, and one laboratory/disposal consortium. Keep full records in the
jurisdiction's approved data store, run independent RPC nodes, and define who can enroll,
revoke, restore, and audit identities before accepting real medicine records.
