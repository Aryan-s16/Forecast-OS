import assert from "node:assert/strict";
import { access, readFile } from "node:fs/promises";
import test from "node:test";

const root = new URL("../", import.meta.url);
const routes = [
  ["/", "See the next move"],
  ["/dashboard", "Your revenue has momentum"],
  ["/forecast-studio", "Forecast with calibrated confidence"],
  ["/budget-simulator", "Allocate with evidence and guardrails"],
  ["/scenario-lab", "Plan against multiple futures"],
  ["/risk-center", "Make uncertainty visible"],
  ["/insights", "Ground evidence into a decision"],
  ["/reports", "Review evidence, then carry a decision forward"],
  ["/settings", "Control the workspace"],
  ["/data-sources", "Build a trusted data foundation"],
];

async function loadWorker() {
  const workerUrl = new URL("../dist/server/index.js", import.meta.url);
  workerUrl.searchParams.set("test", `${process.pid}-${Date.now()}`);
  return (await import(workerUrl.href)).default;
}

test("server-renders every product route with distinct content", async () => {
  const worker = await loadWorker();
  for (const [path, expectedContent] of routes) {
    const response = await worker.fetch(
      new Request(`http://localhost${path}`, { headers: { accept: "text/html" } }),
      { ASSETS: { fetch: async () => new Response("Not found", { status: 404 }) } },
      { waitUntil() {}, passThroughOnException() {} },
    );
    assert.equal(response.status, 200, `${path} should render successfully`);
    assert.match(response.headers.get("content-type") ?? "", /^text\/html\b/i);
    assert.match(await response.text(), new RegExp(expectedContent));
  }
});

test("uses the ForecastOS application foundation instead of the starter preview", async () => {
  const [layout, provider, shell, packageJson] = await Promise.all([
    readFile(new URL("../app/layout.tsx", import.meta.url), "utf8"),
    readFile(new URL("../components/forecast-provider.tsx", import.meta.url), "utf8"),
    readFile(new URL("../components/app-shell.tsx", import.meta.url), "utf8"),
    readFile(new URL("../package.json", import.meta.url), "utf8"),
  ]);

  assert.match(layout, /ForecastProvider/);
  assert.match(layout, /ForecastOS — Executive Marketing Decisions/);
  assert.match(provider, /forecastos-theme/);
  assert.match(provider, /announce/);
  assert.match(shell, /aria-current/);
  assert.match(shell, /Board view/);
  assert.match(packageJson, /"node": ">=22\.13\.0"/);
  await assert.rejects(access(new URL("../app/_sites-preview", root)));
});
