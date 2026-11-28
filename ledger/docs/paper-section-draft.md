# Draft — Section 7: Traceability ledger

## 7.1 Design objective and architecture

The traceability layer provides a tamper-evident history of the framework's identification,
hazard, feasibility, quantity, recovery, and destination decisions. It is not used to infer
medicine identity or to calculate a reuse route. Instead, it preserves the successive outputs
of those modules and attributes every state change to an authorized organizational role. This
separation is important because a blockchain can establish consistency and provenance of
submitted records but cannot establish that an OCR result, physical count, or laboratory
observation was correct at its source.

We implemented a permissioned-EVM prototype in Solidity and Hardhat. This design retains
Ethereum's compact smart-contract and event model for reproducibility while assuming that
writer wallets are enrolled by a consortium rather than anonymous public participants. The
choice also permits a direct methodological comparison with the Ethereum and IPFS prototype
of Debe et al. [1]. Their work verifies returned medicines intended for resale or donation;
our ledger instead links expired-medicine identification to a hazard gate and API reuse or
disposal decision. Public mainnet deployment was rejected because the use case requires known
institutional writers, privacy, predictable operation, and governance by regulators,
collection sites, laboratories, and waste handlers.

The full shared record remains off-chain. Before each write, the REST interface validates the
stage-specific schema, removes the top-level ledger receipt, serializes the remaining JSON in
canonical key order, and computes a SHA-256 digest. The ledger receipt is excluded because a
transaction hash cannot exist before the transaction that commits the record hash; including
it would create a circular dependency. The separate `record_id` digest, record digest,
lifecycle stage, actor wallet, timestamp, quantities, and sequence number are written or
emitted on-chain. Consequently, medicine names, OCR text, site details, evidence identifiers,
routes, and destination details are not disclosed to ledger peers. The prototype uses a local
append-only JSONL adapter for off-chain snapshots, which can be replaced with encrypted
institutional object or database storage without changing the contract.

## 7.2 Contract and access control

The contract recognizes seven events: collected, identified, gated, tested, recovered,
dispatched, and disposed. Its transition rules implement two valid branches. An item accepted
for evaluation follows collected–identified–gated–tested and can then be recovered and
dispatched. An unsafe, unsupported, or failed item may be disposed after gating, testing, or
recovery. Dispatched and disposed states are terminal, preventing repeated or contradictory
outcomes. Each transition updates the latest aggregate state and emits the immutable version
hash for later reconstruction.

Six operational roles apply least privilege. Collectors register intake, the P1 identification
service records OCR and dataset matching, the P2 assessment service records the hazard and
routing decision, approved laboratories record testing and recovery, dispatchers record
transfer, and authorized waste operators record disposal. A separate administrator can grant
or revoke roles but cannot write an operational event unless explicitly assigned that role.
The interface additionally requires stage-specific writer credentials and a separate auditor
credential for full-record reads; cross-origin browser access is off unless explicitly allowed.
A pilot should replace static credentials with institutional OIDC or mutual TLS, apply
record-level read policy, and hold signing keys in a KMS or HSM.

## 7.3 Verification and security properties

The verification endpoint re-canonicalizes every stored snapshot and compares it with the
off-chain digest and corresponding contract event. A modified snapshot, omitted local event,
or divergent on-chain hash therefore fails verification. Contract checks reject unauthorized
actors, skipped stages, duplicate terminal actions, empty hashes, collection-total changes,
and inconsistent aggregate quantities. The design limits each intake batch to 100 records to
bound execution. It does not eliminate compromised inputs, stolen authorized keys, denial of
service, or collusion among consortium members. Production use would require independent
contract review, multisignature governance, key rotation and incident response, redundant
nodes, encrypted versioned storage, retention rules, monitoring, and jurisdiction-specific
privacy assessment.

## 7.4 Evaluation method

Automated tests cover the reuse and disposal branches, every role boundary, invalid
transitions, quantity invariants, batch intake, deterministic hashing, REST validation, and
end-to-end integrity verification. The load runner deployed a fresh contract and registered
10,000 independent collection records in 200 transactions of 50 records. On the tested
machine, the run completed in 1.355 s (7,382.29 records/s). Mean and p95 batch-confirmation
latencies were 4.36 ms and 5.33 ms, respectively, and mean collection cost was 52,246 gas per
record. A six-event recovery-and-dispatch path consumed 289,446 gas, while a four-event
gated-disposal path consumed 203,889 gas. We measured separate paths because reporting one
artificial seven-event path would combine mutually exclusive outcomes. All 14 contract, hash,
and API tests passed. These numbers describe Hardhat's in-process development EVM and show
reproducibility and relative contract cost; they are not production capacity or fiat-cost
claims. The experiment must be repeated on the selected multi-node consortium before any
deployment-level comparison with [1]. Full machine-readable results are preserved in
`results/load-test.json`.

## Reference

[1] M. Debe, K. Salah, R. Jayaraman, and J. Arshad, “Blockchain-Based Verifiable
Tracking of Resellable Returned Drugs,” *IEEE Access*, vol. 8, pp. 205848–205862,
2020. DOI: [10.1109/ACCESS.2020.3037363](https://doi.org/10.1109/ACCESS.2020.3037363).
