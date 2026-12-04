// Quick visual capture of the main screens (no assertions). Same prerequisites as smoke.mjs.
// Run: node e2e/shots.mjs   -> e2e/out/shot-*.png
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const BASE = process.env.E2E_BASE_URL ?? "http://127.0.0.1:4173";
const OUT = resolve(dirname(fileURLToPath(import.meta.url)), "out");
mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch({
  channel: process.env.E2E_BROWSER ?? "msedge",
  headless: true,
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
});
const page = await (await browser.newContext({ viewport: { width: 1600, height: 900 } })).newPage();
page.setDefaultTimeout(20_000);
const shot = (n) => page.screenshot({ path: resolve(OUT, `shot-${n}.png`) });

await page.goto(BASE, { waitUntil: "networkidle" });
await page.waitForTimeout(800);
await shot("1-home");
await page.getByRole("button", { name: "Import world" }).click();
await page.waitForTimeout(300);
await shot("2-import");
await page.getByRole("dialog").getByRole("button", { name: "Import", exact: true }).click();
await page.waitForURL(/\/worlds\/[0-9a-f-]{36}$/);
await page.waitForFunction(() => window.__worldos?.stats().entities === 11);
await page.waitForTimeout(800);
await shot("3-explorer");
await page.locator("[data-entity-id]", { hasText: "Machine A" }).first().click();
await page
  .getByRole("tabpanel")
  .getByRole("button", { name: /Emergency Exit/ })
  .waitFor();
await page.waitForTimeout(500);
await shot("4-inspector");
await page.locator(".suggestions button", { hasText: "Route from" }).click();
await page.getByTestId("results").getByText("walking distance", { exact: false }).waitFor();
await page.waitForTimeout(500);
await shot("5-route");
await page.getByRole("link", { name: "Simulate" }).click();
await page.waitForFunction(() => window.__worldos?.stats().entities === 11);
await page.locator("select").first().selectOption("block_zone");
await page.getByRole("combobox").nth(1).selectOption({ label: "Main Pathway" });
await page.getByRole("button", { name: "Add to scenario" }).click();
await page.waitForTimeout(600);
await shot("6-simulate");
await page.getByRole("link", { name: "Manage" }).click();
await page.getByRole("heading", { name: "World details" }).waitFor();
await page.waitForTimeout(300);
await shot("7-manage");
await browser.close();
console.log("shots written");
