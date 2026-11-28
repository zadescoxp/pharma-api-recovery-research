const path = require("node:path");
const hre = require("hardhat");
const { createApp } = require("../src/app");
const { JsonlEventStore } = require("../src/event-store");

const ROLE_NAMES = [
  "COLLECTOR_ROLE",
  "IDENTIFIER_ROLE",
  "ASSESSOR_ROLE",
  "LAB_ROLE",
  "DISPATCHER_ROLE",
  "DISPOSER_ROLE",
];

async function main() {
  const [deployer] = await hre.ethers.getSigners();
  const factory = await hre.ethers.getContractFactory("MedicineLifecycleLedger");
  const contract = await factory.deploy();
  await contract.waitForDeployment();

  for (const roleName of ROLE_NAMES) {
    await (
      await contract.setRole(await contract[roleName](), deployer.address, true)
    ).wait();
  }

  const port = Number(process.env.PORT ?? 3000);
  const storePath =
    process.env.EVENT_STORE_PATH ?? path.join(__dirname, "..", "data", "events.jsonl");
  const app = createApp({
    contract,
    eventStore: new JsonlEventStore(storePath),
    authDisabled: true,
  });

  app.listen(port, () => {
    process.stdout.write(`Local permissioned EVM started in-process.\n`);
    process.stdout.write(`Contract: ${contract.target}\n`);
    process.stdout.write(`API and dashboard: http://127.0.0.1:${port}\n`);
    process.stdout.write("Local mode disables API keys; the contract still enforces roles.\n");
  });
}

main().catch((error) => {
  process.stderr.write(`${error.stack ?? error.message}\n`);
  process.exitCode = 1;
});
