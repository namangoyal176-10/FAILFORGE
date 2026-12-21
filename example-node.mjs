import { createServer } from "node:http";
import { createProbe, mountExpress, scenarios } from "./forge-link.mjs";
import { fileURLToPath } from "node:url";
const expressMode = process.argv[2] === "express";
const port = expressMode ? 18994 : 18993;
function sandbox() {
  const orders = new Set();
  return async (id, dependency) => {
    const deadline = AbortSignal.timeout(80);
    try {
      await dependency(deadline);
    } catch (error) {
      if (deadline.aborted) return [504, orders.size];
      if (error.code === "DEMO_UNAVAILABLE") return [503, orders.size];
      throw error;
    }
    orders.add(id);
    return [200, orders.size];
  };
}
const health = () => ({ ok: true });
const options = {
  port,
  enabled: scenarios,
  ready: async () => health().ok,
  sandbox,
  repo: fileURLToPath(new URL(".", import.meta.url)),
};
if (expressMode) {
  const { default: express } = await import("express");
  const app = express();
  app.get("/health", (_, res) => res.json(health()));
  mountExpress(app, options);
  app.listen(port, "127.0.0.1");
} else {
  const probe = createProbe(options);
  createServer((req, res) => {
    if (req.method === "GET" && req.url === "/health") {
      res.writeHead(200, { "Content-Type": "application/json" });
      return res.end(JSON.stringify(health()));
    }
    return probe(req, res);
  }).listen(port, "127.0.0.1");
}
