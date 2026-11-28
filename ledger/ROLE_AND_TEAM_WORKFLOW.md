# Your role and how your work joins the team

## Your role: P3, blockchain ledger and interface owner

You own the traceability layer end to end. Your job is not to decide what medicine the
item is (P1) or whether the API is safe and feasible to reuse (P2). Your job is to make
each decision tamper-evident, attributable to an authorized actor, visible as a lifecycle,
and measurable under load.

Your deliverables are:

1. the lifecycle smart contract and role permissions;
2. the REST API used by P1 and P2;
3. the dashboard that shows one item's complete history;
4. integrity verification between the off-chain record and on-chain hash;
5. load-test numbers for latency, throughput, and gas per lifecycle;
6. the traceability-ledger, security, architecture, and evaluation text for the paper.

## How the three modules work together

```mermaid
sequenceDiagram
    participant Site as Collection site
    participant P1 as P1: OCR + identification
    participant P2 as P2: gate + score + route
    participant Lab as Laboratory / destination
    participant P3 as P3: API + ledger

    Site->>P3: collected snapshot
    P1->>P3: identified snapshot with APIs
    P2->>P3: gated snapshot with decision and evidence IDs
    alt gate passes and recovery is supported
        Lab->>P3: tested snapshot
        Lab->>P3: recovered snapshot
        Lab->>P3: dispatched snapshot
    else unsafe, unsupported, or failed test
        Lab->>P3: disposed snapshot
    end
    P3-->>P1: transaction hashes for integrated demo
    P3-->>P2: auditable evidence/route snapshot
```

The shared record is the handoff boundary. Each teammate adds only their owned fields:

- P1 supplies `identification`: OCR text, product match, confidence, API, strength,
  PubChem CID/ATC when available, dosage form, batch, and expiry.
- P2 supplies `assessment`: hazard-gate result, feasibility score, fixed route, and
  evidence identifiers.
- The laboratory and destination supply `quantities` and `destination`.
- Your module supplies `ledger`: transaction hashes, the record hash, contract address,
  actor, timestamp, and auditable lifecycle events.

## Exactly what you need from each teammate

From P1, ask for one valid shared-record JSON example and the base URL or function that
will call your API after collection and identification. Agree that `record_id` remains
stable for the item's entire lifecycle. P1 is the integration owner, so give P1 the API
endpoint, sample payload, response shape, startup command, and one demo transaction.

From P2, ask for the final five route strings, gate schema, quantity meaning, and evidence
ID format. These routes are already fixed in the API. P2's routing output must not be
recomputed by your contract; your ledger proves which P2 output existed at that time.

From the team/faculty, confirm the target deployment model. The present choice is a
permissioned EVM consortium. Ask which institutions would run validators and which body
would administer wallet roles in a real pilot. Do not claim that the local Hardhat network
is a production consortium.

## Day-by-day collaboration

| Day | Your work | Team interaction |
|---|---|---|
| 1 | Freeze chain choice, shared record, stages, roles, hash boundary | Confirm fields/routes with P1 and P2 |
| 2–3 | Contract, tests, API, integrity verifier | Give P1 the OpenAPI file and example; test P2's gated payload |
| 4 | Dashboard and integrated record run | P1 runs one item through all three modules; fix schema mismatches only |
| 5 | 10,000-record benchmark and result tables | Share JSON/Markdown results so P1 can use exact numbers |
| 5–6 | Write traceability, security, architecture, evaluation | P2 supplies shared references; P1 edits for one voice |
| 7 | Reproduce from a clean checkout | Give P1 commands, limitations, and figure/table captions |

## What to say in your presentation

> I own the P3 traceability module. P1 identifies the product and P2 decides the hazard
> gate, feasibility score, and route. My API canonicalizes each version of that shared
> record, stores its SHA-256 hash on a role-controlled EVM ledger, and returns the
> transaction receipt. The full record stays off-chain, so patient or pricing data is not
> exposed. The dashboard reconstructs the lifecycle, and the verifier proves that stored
> snapshots still match the on-chain events. I evaluate this layer on 10,000 simulated
> records and report confirmation latency, throughput, gas, and the cost of each valid
> lifecycle branch.

## What is complete and what still needs team input

Complete in this folder: chain decision, contract, roles, transitions, REST API, canonical
hashing, local event store, verifier, dashboard, automated tests, load-test runner,
architecture/security description, and paper-section draft.

Team-dependent work: P1 must call the API from the integrated pipeline; P2 must confirm
its final payload and evidence IDs; the team must choose real consortium members and the
target journal; and any production claim requires benchmarking on that actual network.
