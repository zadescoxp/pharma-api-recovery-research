const fs = require("node:fs");
const path = require("node:path");
const { ethers } = require("ethers");

function loadAbi() {
  const artifactPath = path.join(
    __dirname,
    "..",
    "artifacts",
    "contracts",
    "MedicineLifecycleLedger.sol",
    "MedicineLifecycleLedger.json",
  );
  if (!fs.existsSync(artifactPath)) {
    throw new Error("Contract artifact missing. Run `npm run compile` first.");
  }
  return JSON.parse(fs.readFileSync(artifactPath, "utf8")).abi;
}

function contractFromEnvironment() {
  const rpcUrl = process.env.RPC_URL;
  const privateKey = process.env.PRIVATE_KEY;
  const contractAddress = process.env.CONTRACT_ADDRESS;
  if (!rpcUrl || !privateKey || !contractAddress) {
    throw new Error("RPC_URL, PRIVATE_KEY and CONTRACT_ADDRESS are required");
  }

  const provider = new ethers.JsonRpcProvider(rpcUrl);
  const signer = new ethers.Wallet(privateKey, provider);
  return new ethers.Contract(contractAddress, loadAbi(), signer);
}

module.exports = { contractFromEnvironment, loadAbi };
