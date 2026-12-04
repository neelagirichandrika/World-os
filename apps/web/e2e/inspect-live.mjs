// Inspection of a deployed WORLDOS frontend as an anonymous visitor, using in-app navigation.
// It only reads, except one simulation run, which the public demo computes without saving.
// Usage: node e2e/inspect-live.mjs https://world-os-sigma.vercel.app
import { mkdirSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const BASE = process.argv[2];
const OUT = resolve(dirname(fileURLToPath(import.meta.url)), "out", "live");
mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch({
  channel: process.env.E2E_BROWSER ?? "msedge",
  headless: true,
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const log = [];
page.on("console", (m) => {
  if (m.type() === "error") log.push(`console.error: ${m.text()}`);
});
page.on("response", (r) => {
  if (r.url().includes("/api/") && r.request().method() !== "GET")
    log.push(`${r.status()} ${r.request().method()} ${r.url()}`);
});
const flat = (s) => s.replace(/\n+/g, " | ").slice(0, 900);

await page.goto(BASE, { waitUntil: "networkidle", timeout: 90_000 });
await page.locator(".world-row").first().click();
await page.waitForTimeout(6000);

await page.getByRole("link", { name: "Simulate" }).click();
await page.waitForTimeout(5000);
await page.screenshot({ path: resolve(OUT, "3-simulate-inapp.png") });
const run = page.getByRole("button", { name: /Run simulation/ });
console.log("SIMULATE (in-app) run disabled at start:", await run.isDisabled());
console.log("aside:", flat(await page.locator("aside").first().innerText()));

const selects = page.locator("aside select");
console.log("select count:", await selects.count());
console.log(
  "kind options:",
  flat((await selects.first().locator("option").allInnerTexts()).join(", ")),
);
await selects.first().selectOption("block_zone");
await page.waitForTimeout(500);
console.log(
  "target options:",
  flat((await selects.nth(1).locator("option").allInnerTexts()).join(", ")),
);
await page.getByRole("button", { name: "Add to scenario" }).click();
await page.waitForTimeout(500);
console.log("run disabled after adding a modification:", await run.isDisabled());
if (!(await run.isDisabled())) {
  await run.click();
  await page.waitForTimeout(15000);
  await page.screenshot({ path: resolve(OUT, "3b-simulate-run.png") });
  const res = page.getByTestId("sim-results");
  console.log("results shown:", await res.count());
  if (await res.count()) console.log("results:", flat(await res.innerText()));
  else console.log("results pane:", flat(await page.locator(".results-pane").innerText()));
}

await page.getByRole("link", { name: "Manage" }).click();
await page.waitForTimeout(4000);
await page.screenshot({ path: resolve(OUT, "4-manage-inapp.png"), fullPage: true });
console.log("\nMANAGE:", flat(await page.locator(".manage").innerText()));

console.log("\nWRITE REQUESTS AND ERRORS:\n" + (log.join("\n") || "(none)"));
await browser.close();
