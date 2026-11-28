const fs = require("node:fs/promises");
const path = require("node:path");
const { performance } = require("node:perf_hooks");
const hre = require("hardhat");

const COUNT = Number(process.env.RECORD_COUNT ?? 10_000);
const BATCH_SIZE = Number(process.env.BATCH_SIZE ?? 50);

function percentile(values, fraction) {
  const ordered = [...values].sort((left, right) => left - right);
  const index = Math.min(ordered.length - 1, Math.ceil(ordered.length * fraction) - 1);
  return ordered[index] ?? 0;
}

function mean(values) {
  return values.reduce((sum, value) => sum + value, 0) / (values.length || 1);
}

function hash(value) {
  return hre.ethers.sha256(hre.ethers.toUtf8Bytes(value));
}

async function grantAllRoles(contract, account) {
  for (const roleName of [
    "COLLECTOR_ROLE",
    "IDENTIFIER_ROLE",
    "ASSESSOR_ROLE",
    "LAB_ROLE",
    "DISPATCHER_ROLE",
    "DISPOSER_ROLE",
  ]) {
    await (await contract.setRole(await contract[roleName](), account, true)).wait();
  }
}

async function appendMeasured(contract, values) {
  const started = performance.now();
  const transaction = await contract.appendEvent(...values);
  const receipt = await transaction.wait();
  return {
    latency_ms: performance.now() - started,
    gas_used: Number(receipt.gasUsed),
    fee_wei: (receipt.gasUsed * (receipt.gasPrice ?? 0n)).toString(),
  };
}

async function measureLifecycles(contract) {
  const recoveryId = hash("benchmark-recovery-lifecycle");
  const disposalId = hash("benchmark-disposal-lifecycle");
  const recoveryStages = [
    [1, 30, 0, 0, 30],
    [2, 30, 0, 0, 30],
    [3, 30, 0, 0, 30],
    [4, 30, 5, 0, 25],
    [5, 30, 5, 20, 5],
    [6, 30, 5, 20, 5],
  ];
  const disposalStages = [
    [1, 30, 0, 0, 30],
    [2, 30, 0, 0, 30],
    [3, 30, 0, 0, 30],
    [7, 30, 0, 0, 30],
  ];

  const run = async (recordId, stages, prefix) => {
    const measurements = [];
    for (let index = 0; index < stages.length; index += 1) {
      const [stage, collected, tested, recovered, left] = stages[index];
      measurements.push(
        await appendMeasured(contract, [
          recordId,
          stage,
          hash(`${prefix}-snapshot-${index + 1}`),
          collected,
          tested,
          recovered,
          left,
        ]),
      );
    }
    return {
      event_count: measurements.length,
      total_gas: measurements.reduce((sum, item) => sum + item.gas_used, 0),
      total_fee_wei: measurements
        .reduce((sum, item) => sum + BigInt(item.fee_wei), 0n)
        .toString(),
      mean_event_latency_ms: mean(measurements.map((item) => item.latency_ms)),
      events: measurements,
    };
  };

  return {
    recovery_and_dispatch: await run(recoveryId, recoveryStages, "recovery"),
    gated_disposal: await run(disposalId, disposalStages, "disposal"),
  };
}

function resultMarkdown(result) {
  const recovery = result.lifecycle_cost.recovery_and_dispatch;
  const disposal = result.lifecycle_cost.gated_disposal;
  return `# Ledger load-test result

Generated: ${result.generated_at}

| Metric | Result |
|---|---:|
| Simulated collection records | ${result.bulk_collection.records.toLocaleString("en-US")} |
| Batch size / transactions | ${result.bulk_collection.batch_size} / ${result.bulk_collection.transactions} |
| Total duration | ${result.bulk_collection.duration_seconds.toFixed(3)} s |
| Throughput | ${result.bulk_collection.throughput_records_per_second.toFixed(2)} records/s |
| Mean batch confirmation latency | ${result.bulk_collection.latency_ms.mean.toFixed(2)} ms |
| p95 batch confirmation latency | ${result.bulk_collection.latency_ms.p95.toFixed(2)} ms |
| Mean gas per collected record | ${result.bulk_collection.gas.mean_per_record.toFixed(0)} gas |
| Recovery-and-dispatch lifecycle | ${recovery.total_gas.toLocaleString("en-US")} gas (${recovery.event_count} events) |
| Gated-disposal lifecycle | ${disposal.total_gas.toLocaleString("en-US")} gas (${disposal.event_count} events) |

These measurements are from Hardhat's in-process development EVM and are reproducibility
results, not production capacity claims. Fee totals use the development chain's effective gas
price and must not be presented as a fiat deployment cost. Run the same script against the
selected consortium network before reporting production performance.
`;
}

async function main() {
  if (!Number.isInteger(COUNT) || COUNT <= 0) throw new Error("RECORD_COUNT must be positive");
  if (!Number.isInteger(BATCH_SIZE) || BATCH_SIZE <= 0 || BATCH_SIZE > 100) {
    throw new Error("BATCH_SIZE must be an integer from 1 to 100");
  }

  const [deployer] = await hre.ethers.getSigners();
  const factory = await hre.ethers.getContractFactory("MedicineLifecycleLedger");
  const contract = await factory.deploy();
  await contract.waitForDeployment();
  await grantAllRoles(contract, deployer.address);

  const latencies = [];
  let totalGas = 0;
  let totalFee = 0n;
  let submitted = 0;
  const bulkStarted = performance.now();

  while (submitted < COUNT) {
    const size = Math.min(BATCH_SIZE, COUNT - submitted);
    const ids = [];
    const recordHashes = [];
    const quantities = [];
    for (let offset = 0; offset < size; offset += 1) {
      const number = submitted + offset;
      ids.push(hash(`load-record-${number}`));
      recordHashes.push(hash(`load-record-${number}-collected`));
      quantities.push((number % 30) + 1);
    }
    const started = performance.now();
    const transaction = await contract.collectBatch(ids, recordHashes, quantities);
    const receipt = await transaction.wait();
    latencies.push(performance.now() - started);
    totalGas += Number(receipt.gasUsed);
    totalFee += receipt.gasUsed * (receipt.gasPrice ?? 0n);
    submitted += size;
    if (submitted % 1_000 === 0 || submitted === COUNT) {
      process.stdout.write(`confirmed ${submitted}/${COUNT} records\n`);
    }
  }

  const durationMs = performance.now() - bulkStarted;
  const lifecycleCost = await measureLifecycles(contract);
  const network = await hre.ethers.provider.getNetwork();
  const result = {
    generated_at: new Date().toISOString(),
    environment: {
      network: hre.network.name,
      chain_id: Number(network.chainId),
      node_version: process.version,
      contract_address: await contract.getAddress(),
      note: "Hardhat in-process development EVM; not a production network benchmark",
    },
    bulk_collection: {
      records: COUNT,
      batch_size: BATCH_SIZE,
      transactions: latencies.length,
      duration_seconds: durationMs / 1_000,
      throughput_records_per_second: COUNT / (durationMs / 1_000),
      latency_ms: {
        mean: mean(latencies),
        p50: percentile(latencies, 0.5),
        p95: percentile(latencies, 0.95),
        max: Math.max(...latencies),
      },
      gas: {
        total: totalGas,
        mean_per_record: totalGas / COUNT,
        development_chain_fee_wei: totalFee.toString(),
      },
    },
    lifecycle_cost: lifecycleCost,
  };

  const resultsDirectory = path.join(__dirname, "..", "results");
  await fs.mkdir(resultsDirectory, { recursive: true });
  await Promise.all([
    fs.writeFile(
      path.join(resultsDirectory, "load-test.json"),
      `${JSON.stringify(result, null, 2)}\n`,
      "utf8",
    ),
    fs.writeFile(
      path.join(resultsDirectory, "load-test.md"),
      resultMarkdown(result),
      "utf8",
    ),
  ]);
  process.stdout.write(`${resultMarkdown(result)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack ?? error.message}\n`);
  process.exitCode = 1;
});
