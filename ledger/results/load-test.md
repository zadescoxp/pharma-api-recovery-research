# Ledger load-test result

Generated: 2026-11-28T18:14:36.772Z

| Metric | Result |
|---|---:|
| Simulated collection records | 10,000 |
| Batch size / transactions | 50 / 200 |
| Total duration | 1.355 s |
| Throughput | 7382.29 records/s |
| Mean batch confirmation latency | 4.36 ms |
| p95 batch confirmation latency | 5.33 ms |
| Mean gas per collected record | 52246 gas |
| Recovery-and-dispatch lifecycle | 289,446 gas (6 events) |
| Gated-disposal lifecycle | 203,889 gas (4 events) |

These measurements are from Hardhat's in-process development EVM and are reproducibility
results, not production capacity claims. Fee totals use the development chain's effective gas
price and must not be presented as a fiat deployment cost. Run the same script against the
selected consortium network before reporting production performance.
