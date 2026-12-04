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

await check("Run simulation explains why it is disabled before a change is chosen", async () => {
  await page.getByRole("link", { name: "Simulate" }).click();
  await page.getByTestId("demo-sim-note").waitFor();
  const run = page.getByRole("button", { name: "Run simulation" });
  await page.getByTestId("suggested-scenarios").waitFor({ timeout: 15_000 });
  assert(await run.isDisabled(), "Run should wait for a change");
  const reason = await page.getByTestId("run-reason").innerText();
  assert(/Add at least one change/.test(reason), `no reason shown: ${reason}`);
  // The zone picker lists the walkway (the zone routes use) first.
  await page.locator("aside select").first().selectOption("block_zone");
  const first = await page.locator("aside select").nth(1).locator("option").first().innerText();
  assert(first === "Main Pathway", `first zone option is ${first}`);
});

await check(
  "a suggested scenario runs on the engine and changes routes, nothing saved",
  async () => {
    const worldBefore = await page.evaluate(async () => {
      const id = location.pathname.split("/")[2];
      return (await (await fetch(`/api/v1/worlds/${id}`)).json()).version;
    });
    await page.getByTestId("suggested-scenarios").getByText("Block Main Pathway").click();
    await page.getByTestId("modifications").getByText("Block Main Pathway").waitFor();
    const run = page.getByRole("button", { name: "Run simulation" });
    assert(await run.isEnabled(), "Run should be enabled after picking a scenario");
    await run.click();
    const panel = page.getByTestId("sim-results");
    await panel.waitFor({ timeout: 30_000 });
    const text = await panel.innerText();
    assert(/route_to_nearest_exit_m/.test(text), "metrics missing");
    // Blocking the walkway lengthens Machine B's route (5.40 m -> 6.35 m, computed by the engine).
    assert(
      /Machine B: route to Emergency Exit is 0\.95 m longer/.test(text),
      `finding missing: ${text}`,
    );
    const done = await page.getByTestId("sim-done").innerText();
    assert(/not saved/.test(done), `success notice: ${done}`);
    const after = await page.evaluate(async () => {
      const id = location.pathname.split("/")[2];
      const sims = (await (await fetch(`/api/v1/worlds/${id}/simulations`)).json()).items.length;
      const version = (await (await fetch(`/api/v1/worlds/${id}`)).json()).version;
      return { sims, version };
    });
    assert(after.sims === 0, `${after.sims} simulation(s) were stored`);
    assert(after.version === worldBefore, "the world changed");
    // Disabling the only exit leaves every machine without a route ("no route", not 0 m).
    await page.getByTestId("suggested-scenarios").getByText("Disable Emergency Exit").click();
    await run.click();
    await page.getByText("lose access to every exit").first().waitFor({ timeout: 30_000 });
    assert(
      (await page.getByTestId("sim-results").innerText()).includes("no route"),
      "null shown as 0",
    );
  },
);

await check("a deep link to the simulation screen loads the app directly", async () => {
  const url = page.url();
  await page.goto(url, { waitUntil: "networkidle" });
  await page.getByTestId("suggested-scenarios").waitFor({ timeout: 20_000 });
});

await check("simulate stays usable on a small screen", async () => {
  await page.setViewportSize({ width: 820, height: 700 });
  await page.waitForTimeout(400);
  const run = page.getByRole("button", { name: "Run simulation" });
  await run.scrollIntoViewIfNeeded();
  assert(await run.isVisible(), "Run button not visible at 820 px");
  await page.setViewportSize({ width: 1600, height: 900 });
});

await check("manage is a working read-only details screen", async () => {
  await page.getByRole("link", { name: "Manage" }).click();
  await page.getByText("Read-only public demo").first().waitFor();
  const entities = page.getByTestId("entities");
  await entities.getByText("Machine A").waitFor();
  const rows = await entities.locator("tbody tr").count();
  assert(rows === 11, `entities lists ${rows} rows, expected 11`);
  const zoneRows = await page.getByTestId("zones").locator("tbody tr").count();
  assert(zoneRows === 3, `zones lists ${zoneRows} rows, expected 3`);
  assert((await page.getByTestId("add-entity").count()) === 0, "entity form rendered");
  for (const name of ["Create entity", "Cancel"]) {
    assert((await page.getByRole("button", { name }).count()) === 0, `${name} shown`);
  }
  await page
    .getByTestId("demo-add-disabled")
    .getByText("Creation is off in the public demo")
    .waitFor();
  assert((await page.getByLabel("World name").count()) === 0, "rename field shown");
  for (const name of ["Add entity", "Add zone", "Import world…", "Delete world…", "Share"]) {
    assert((await page.getByRole("button", { name, exact: true }).count()) === 0, `${name} shown`);
  }
  assert((await page.getByText("Saving:").count()) === 0, "contradictory save text shown");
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
