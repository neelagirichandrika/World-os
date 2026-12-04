// Browser check of the read-only public demo, as an anonymous visitor would see it.
//
// Prerequisites:
//   backend:  WORLDOS_ENV=prod WORLDOS_AUTH_MODE=cognito WORLDOS_PUBLIC_DEMO=true \
//             uv run uvicorn worldos_api.main:app --app-dir apps/api
//   frontend: VITE_EXPOSE_TEST_HOOKS=true npm run build && npx vite preview --port 4173
//             (built WITHOUT VITE_DEV_USER: the browser must send no credentials)
// Run:  npm run test:e2e:demo
import { chromium } from "playwright-core";

const BASE = process.env.E2E_BASE_URL ?? "http://127.0.0.1:4173";
const results = [];
const problems = [];
let step = "setup";
let expectErrors = false;

const browser = await chromium.launch({
  channel: process.env.E2E_BROWSER ?? "msedge",
  headless: true,
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
});
const page = await browser.newPage({ viewport: { width: 1600, height: 900 } });
page.setDefaultTimeout(15_000);
page.on("console", (m) => {
  if (/GL Driver Message/.test(m.text())) return;
  if (["error", "warning"].includes(m.type()) && !expectErrors)
    problems.push(`[${step}] ${m.type()}: ${m.text()}`);
});
page.on("pageerror", (e) => problems.push(`[${step}] pageerror: ${e.message}`));

// Every request the browser makes: none may carry credentials, and no write may succeed.
const requests = [];
page.on("request", (r) =>
  requests.push({ url: r.url(), method: r.method(), headers: r.headers() }),
);
const writes = [];
page.on("response", (r) => {
  const m = r.request().method();
  if (["POST", "PUT", "PATCH", "DELETE"].includes(m) && r.url().includes("/api/"))
    writes.push({ m, url: r.url(), status: r.status() });
});

async function check(name, fn, { allowConsoleErrors = false } = {}) {
  step = name;
  expectErrors = allowConsoleErrors;
  try {
    await fn();
    results.push(true);
    console.log(`  ok    ${name}`);
  } catch (err) {
    results.push(false);
    console.log(`  FAIL  ${name}\n        ${String(err.message).split("\n")[0]}`);
  } finally {
    expectErrors = false;
  }
}
const assert = (c, m) => {
  if (!c) throw new Error(m);
};

console.log(`WORLDOS public demo check against ${BASE}`);

await check("home shows the read-only banner and the demo world, no create buttons", async () => {
  await page.goto(BASE, { waitUntil: "networkidle" });
  await page.getByTestId("public-demo-banner").waitFor();
  await page.locator(".world-row", { hasText: "Synthetic Factory (demo)" }).waitFor();
  assert((await page.locator(".world-row").count()) === 1, "more than one world listed");
  assert(
    (await page.getByRole("button", { name: "Import world" }).count()) === 0,
    "Import button shown",
  );
  assert(
    (await page.getByRole("button", { name: "New workspace" }).count()) === 0,
    "New workspace button shown",
  );
});

await check("the demo factory opens and renders in 3D", async () => {
  await page.getByRole("link", { name: "Open the demo factory" }).click();
  await page.waitForFunction(() => window.__worldos?.stats().entities === 11, null, {
    timeout: 30_000,
  });
  await page.locator("[data-entity-id]", { hasText: "Machine A" }).waitFor();
});

await check("a spatial query runs and shows the engine answer", async () => {
  await page.locator(".suggestions button", { hasText: "Machines within 5 m of" }).click();
  const results = page.getByTestId("results");
  await results.getByText("Machine A").first().waitFor({ timeout: 10_000 });
  assert((await results.innerText()).includes("2.6 m"), "2.6 m missing");
});

await check("an AI question is not sent and explains the demo", async () => {
  const before = requests.length;
  await page.getByLabel("Ask WORLDOS").fill("Which machines are near the emergency exit?");
  await page.getByRole("button", { name: "Send question" }).click();
  await page.getByTestId("ai-public-demo").waitFor();
  assert(
    !requests.slice(before).some((r) => r.url.includes("ai-query")),
    "an ai-query request was sent",
  );
});

await check("a simulation runs, shows results and is not saved", async () => {
  await page.getByRole("link", { name: "Simulate" }).click();
  await page.getByTestId("demo-sim-note").waitFor();
  await page.locator("select").first().selectOption("block_zone");
  await page.getByRole("combobox").nth(1).selectOption({ label: "Main Pathway" });
  await page.getByRole("button", { name: "Add to scenario" }).click();
  await page.getByRole("button", { name: "Run simulation" }).click();
  const panel = page.getByTestId("sim-results");
  await panel.waitFor({ timeout: 30_000 });
  assert(/route_to_nearest_exit_m/.test(await panel.innerText()), "metrics missing");
  const stored = await page.evaluate(async () => {
    const id = location.pathname.split("/")[2];
    const r = await fetch(`/api/v1/worlds/${id}/simulations`);
    return (await r.json()).items.length;
  });
  assert(stored === 0, `${stored} simulation(s) were stored`);
});

await check("manage shows read-only notices instead of edit controls", async () => {
  await page.getByRole("link", { name: "Manage" }).click();
  await page.getByText("Read-only public demo").first().waitFor();
  assert((await page.getByLabel("World name").count()) === 0, "rename field shown");
  assert(
    (await page.getByRole("button", { name: "Add entity" }).count()) === 0,
    "add entity shown",
  );
});

await check(
  "the API refuses writes from this browser",
  async () => {
    const codes = await page.evaluate(async () => {
      const id = location.pathname.split("/")[2];
      const j = { "Content-Type": "application/json" };
      const call = (method, path, body) =>
        fetch(`/api/v1${path}`, { method, headers: j, body: body && JSON.stringify(body) }).then(
          (r) => r.status,
        );
      return [
        await call("POST", "/worlds", { name: "x" }),
        await call("PATCH", `/worlds/${id}`, { name: "x" }),
        await call("DELETE", `/worlds/${id}`),
        await call("POST", `/worlds/${id}/entities`, { name: "x", position: [0, 0, 0] }),
      ];
    });
    assert(
      codes.every((c) => c === 403),
      `write status codes: ${codes}`,
    );
  },
  { allowConsoleErrors: true },
);

await check("no request carried credentials and no write succeeded", async () => {
  const withCreds = requests.filter((r) => r.headers.authorization || r.headers["x-dev-user"]);
  assert(withCreds.length === 0, `${withCreds.length} request(s) sent credentials`);
  const allowed = (w) => /\/(queries|simulations)$/.test(new URL(w.url).pathname);
  const bad = writes.filter((w) => w.status < 400 && !allowed(w));
  assert(bad.length === 0, `writes succeeded: ${JSON.stringify(bad)}`);
});

await browser.close();
const failed = results.filter((ok) => !ok).length;
console.log(`\n${results.length - failed}/${results.length} checks passed`);
if (problems.length) {
  console.log(`Unexpected console output (${problems.length}):`);
  problems.slice(0, 10).forEach((p) => console.log("  " + p));
} else console.log("No unexpected console errors or warnings.");
process.exit(failed || problems.length ? 1 : 0);
