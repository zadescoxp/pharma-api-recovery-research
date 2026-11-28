require("dotenv").config();

const path = require("node:path");
const { createApp } = require("./app");
const { contractFromEnvironment } = require("./contract-client");
const { JsonlEventStore } = require("./event-store");

const port = Number(process.env.PORT ?? 3000);
const eventStorePath = process.env.EVENT_STORE_PATH ?? path.join(__dirname, "..", "data", "events.jsonl");
const contract = contractFromEnvironment();
const eventStore = new JsonlEventStore(eventStorePath);
const app = createApp({
  contract,
  eventStore,
  authDisabled: process.env.AUTH_DISABLED === "true",
});

app.listen(port, () => {
  process.stdout.write(`Ledger API and dashboard: http://127.0.0.1:${port}\n`);
});
