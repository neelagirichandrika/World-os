// Walks the main screens of a running app and prints every console error/warning, page error
// and failed request. Default target is the dev server.
// Run: node e2e/console-check.mjs   (E2E_BASE_URL=http://127.0.0.1:4173 for a preview build)
import { chromium } from "playwright-core";

const BASE = process.env.E2E_BASE_URL ?? "http://127.0.0.1:5173";
const problems = [];
const browser = await chromium.launch({
  channel: process.env.E2E_BROWSER ?? "msedge",
  headless: true,
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
});
const page = await (await browser.newContext({ viewport: { width: 1600, height: 900 } })).newPage();
page.setDefaultTimeout(20_000);
let where = "load";
page.on("console", (m) => {
  if (["error", "warning"].includes(m.type()) && !/GL Driver Message/.test(m.text()))
    problems.push(`[${where}] console.${m.type()}: ${m.text()}`);
});
page.on("pageerror", (e) => problems.push(`[${where}] pageerror: ${e.message}`));
let cancelled = 0;
page.on("requestfailed", (r) => {
  // TanStack Query aborts superseded requests (and React StrictMode remounts in dev). Those are
  // cancellations, not failures.
  if (r.failure()?.errorText === "net::ERR_ABORTED") cancelled += 1;
  else problems.push(`[${where}] request failed: ${r.url()} ${r.failure()?.errorText}`);
});
page.on("response", (r) => {
  if (r.status() >= 500) problems.push(`[${where}] HTTP ${r.status()} ${r.url()}`);
});

const step = async (name, fn) => {
  where = name;
  try {
    await fn();
    console.log(`  ok    ${name}`);
  } catch (e) {
    console.log(`  FAIL  ${name}: ${e.message.split("\n")[0]}`);
  }
};

await step("home", async () => {
  await page.goto(BASE, { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "World library" }).waitFor();
});
await step("import demo factory", async () => {
  await page.getByRole("button", { name: "Import world" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Import", exact: true }).click();
  await page.waitForURL(/\/worlds\/[0-9a-f-]{36}$/);
  await page.locator("[data-entity-id]", { hasText: "Machine A" }).first().waitFor();
  await page.waitForTimeout(1000);
});
await step("select an object", async () => {
  await page.locator("[data-entity-id]", { hasText: "Machine A" }).first().click();
  await page.getByTestId("inspector-name").waitFor();
  await page.waitForTimeout(800);
});
await step("run quick queries", async () => {
  for (const label of ["Machines within 5 m of", "Objects in Restricted Zone", "Route from"]) {
    await page.locator(".suggestions button", { hasText: label }).click();
    await page.getByTestId("results").waitFor();
    await page.waitForTimeout(600);
  }
});
await step("layers tab and demo GLB", async () => {
  await page.getByRole("tab", { name: "Layers" }).click();
  await page.getByRole("button", { name: "Load demo GLB" }).click();
  await page.getByText("loaded", { exact: true }).waitFor();
});
await step("simulate", async () => {
  await page.getByRole("link", { name: "Simulate" }).click();
  await page.getByText("Scenario", { exact: true }).waitFor();
  await page.waitForTimeout(800);
});
await step("manage", async () => {
  await page.getByRole("link", { name: "Manage" }).click();
  await page.getByRole("heading", { name: "World details" }).waitFor();
});
await step("back home", async () => {
  await page.getByRole("link", { name: "WORLDOS home" }).click();
  await page.getByRole("heading", { name: "World library" }).waitFor();
  await page.waitForTimeout(500);
});

await browser.close();
console.log(`cancelled (aborted) requests: ${cancelled}`);
console.log(
  problems.length
    ? `\n${problems.length} problem(s):\n  ${problems.join("\n  ")}`
    : "\nNo console errors, warnings, failed requests or 5xx responses.",
);
process.exit(problems.length ? 1 : 0);
