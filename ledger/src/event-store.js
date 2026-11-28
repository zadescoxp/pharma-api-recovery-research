const fs = require("node:fs/promises");
const path = require("node:path");

class JsonlEventStore {
  constructor(filePath) {
    this.filePath = path.resolve(filePath);
    this.writeQueue = Promise.resolve();
  }

  async append(event) {
    const line = `${JSON.stringify(event)}\n`;
    this.writeQueue = this.writeQueue.then(async () => {
      await fs.mkdir(path.dirname(this.filePath), { recursive: true });
      await fs.appendFile(this.filePath, line, { encoding: "utf8", mode: 0o600 });
    });
    return this.writeQueue;
  }

  async all() {
    await this.writeQueue;
    try {
      const content = await fs.readFile(this.filePath, "utf8");
      return content
        .split("\n")
        .filter(Boolean)
        .map((line, index) => {
          try {
            return JSON.parse(line);
          } catch (error) {
            throw new Error(`Invalid event-store JSON on line ${index + 1}: ${error.message}`);
          }
        });
    } catch (error) {
      if (error.code === "ENOENT") return [];
      throw error;
    }
  }

  async forRecord(recordId) {
    return (await this.all()).filter((event) => event.record_id === recordId);
  }
}

module.exports = { JsonlEventStore };
