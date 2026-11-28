const fs = require("node:fs/promises");
const path = require("node:path");
const hre = require("hardhat");

const ROLE_NAMES = [
  "COLLECTOR_ROLE",
  "IDENTIFIER_ROLE",
  "ASSESSOR_ROLE",
  "LAB_ROLE",
  "DISPATCHER_ROLE",
  "DISPOSER_ROLE",
];

async function grantConfiguredRoles(contract, deployerAddress) {
  for (const roleName of ROLE_NAMES) {
    const role = await contract[roleName]();
    const envName = `${roleName.replace("_ROLE", "")}_ADDRESS`;
    const account = process.env[envName] || deployerAddress;
    await (await contract.setRole(role, account, true)).wait();
  }
}

async function main() {
  const [deployer] = await hre.ethers.getSigners();
  const factory = await hre.ethers.getContractFactory("MedicineLifecycleLedger");
  const contract = await factory.deploy();
  await contract.waitForDeployment();
  await grantConfiguredRoles(contract, deployer.address);

  const network = await hre.ethers.provider.getNetwork();
  const deployment = {
    contract: "MedicineLifecycleLedger",
    address: await contract.getAddress(),
    chain_id: Number(network.chainId),
    deployer: deployer.address,
    deployed_at: new Date().toISOString(),
  };
  const target = path.join(__dirname, "..", "deployments", `${hre.network.name}.json`);
  await fs.mkdir(path.dirname(target), { recursive: true });
  await fs.writeFile(target, `${JSON.stringify(deployment, null, 2)}\n`, "utf8");
  process.stdout.write(`${JSON.stringify(deployment, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack ?? error.message}\n`);
  process.exitCode = 1;
});
