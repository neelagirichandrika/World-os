// End-to-end browser check of the real application against a real backend.
//
// Prerequisites (see DEVELOPMENT.md):
//   backend:  WORLDOS_ENV=local WORLDOS_AUTH_MODE=dev uv run uvicorn worldos_api.main:app --app-dir apps/api
//   frontend: VITE_EXPOSE_TEST_HOOKS=true npm run build && npx vite preview --port 4173
// Run:  npm run test:e2e        (uses the installed Microsoft Edge or Chrome, headless)
//
// Screenshots go to e2e/out/. Exit code is 1 if any check fails or an unexpected console error occurs.
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const BASE = process.env.E2E_BASE_URL ?? "http://127.0.0.1:4173";
const OUT = resolve(dirname(fileURLToPath(import.meta.url)), "out");
mkdirSync(OUT, { recursive: true });

const results = [];
const consoleProblems = [];
let currentStep = "setup";
let expectErrors = false;

const browser = await chromium.launch({
  channel: process.env.E2E_BROWSER ?? "msedge",
  headless: true,
  args: [
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
    "--ignore-gpu-blocklist",
    "--enable-webgl",
  ],
});
const context = await browser.newContext({
  viewport: { width: 1600, height: 900 },
  deviceScaleFactor: 1,
});
const page = await context.newPage();
page.setDefaultTimeout(15_000);
const STEP_LIMIT_MS = 90_000;
// Whole-run watchdog: a wedged browser must not hang CI.
const watchdog = setTimeout(() => {
  console.log("\nFAIL  run exceeded 14 minutes, aborting");
  process.exit(2);
}, 14 * 60_000);

page.on("console", (msg) => {
  // "GL Driver Message ... GPU stall" is the software rasterizer (SwiftShader) talking, not the app.
  if (/GL Driver Message/.test(msg.text())) return;
  if (["error", "warning"].includes(msg.type()) && !expectErrors) {
    consoleProblems.push(`[${currentStep}] console.${msg.type()}: ${msg.text()}`);
  }
});
page.on("pageerror", (err) => consoleProblems.push(`[${currentStep}] pageerror: ${err.message}`));

async function step(name, fn, { allowConsoleErrors = false, limitMs = STEP_LIMIT_MS } = {}) {
  currentStep = name;
  expectErrors = allowConsoleErrors;
  let timer;
  try {
    await Promise.race([
      fn(),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error(`step exceeded ${limitMs / 1000} s`)), limitMs);
      }),
    ]);
    results.push({ name, ok: true });
    console.log(`  ok    ${name}`);
  } catch (err) {
    results.push({ name, ok: false, error: err.message });
    console.log(`  FAIL  ${name}\n        ${err.message.split("\n")[0]}`);
    await page.screenshot({ path: resolve(OUT, `FAIL-${results.length}.png`) }).catch(() => {});
  } finally {
    clearTimeout(timer);
    expectErrors = false;
  }
}
function assert(cond, message) {
  if (!cond) throw new Error(message);
}
const shot = (name) => page.screenshot({ path: resolve(OUT, `${name}.png`) });
const hook = (fn, arg) => page.evaluate(fn, arg);
const camera = () => hook(() => window.__worldos.cameraPosition());
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

async function canvasBox() {
  const box = await page.locator("canvas").first().boundingBox();
  assert(box, "canvas has no bounding box");
  return box;
}
async function entityId(name) {
  const id = await page
    .locator("[data-entity-id]", { hasText: name })
    .first()
    .getAttribute("data-entity-id");
  assert(id, `entity ${name} not in hierarchy`);
  return id;
}
async function clickEntity(name) {
  const id = await entityId(name);
  const p = await hook((i) => window.__worldos.screenPositionOf(i), id);
  assert(p, `${name} is not on screen`);
  const box = await canvasBox();
  await page.mouse.click(box.x + p.x, box.y + p.y);
  return id;
}

console.log(`WORLDOS e2e against ${BASE}`);

await step("home screen loads with live API status", async () => {
  await page.goto(BASE, { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "World library" }).waitFor();
  await page.getByText("API online").first().waitFor({ timeout: 10_000 });
  await shot("01-home");
});

await step("import the synthetic factory through the real API", async () => {
  await page.getByRole("button", { name: "Import world" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Import", exact: true }).click();
  await page.waitForURL(/\/worlds\/[0-9a-f-]{36}$/, { timeout: 30_000 });
  await page.waitForFunction(() => window.__worldos?.stats().entities === 11, null, {
    timeout: 20_000,
  });
});

await step("3D world renders: entities, zones, hierarchy", async () => {
  await page.locator("[data-entity-id]", { hasText: "Machine A" }).waitFor();
  const stats = await hook(() => window.__worldos.stats());
  assert(stats.entities === 11, `expected 11 scene entities, got ${stats.entities}`);
  assert(stats.rendered > 0 && stats.drawCalls > 0, "nothing was drawn");
  const types = await page.locator(".list-row[aria-expanded]").allInnerTexts();
  assert(
    types.some((t) => t.includes("Machine")),
    "hierarchy has no Machine group",
  );
  await page.waitForTimeout(600);
  await shot("02-explorer");
});

await step("camera: orbit, zoom, pan and WASD movement change the view", async () => {
  const box = await canvasBox();
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height * 0.3;
  const c0 = await camera();
  await page.mouse.move(cx, cy);
  await page.mouse.down();
  await page.mouse.move(cx + 180, cy + 40, { steps: 8 });
  await page.mouse.up();
  await page.waitForTimeout(400);
  const c1 = await camera();
  assert(dist(c0, c1) > 1, `orbit drag did not move the camera (${dist(c0, c1).toFixed(3)} m)`);

  await page.mouse.wheel(0, -400);
  await page.waitForTimeout(400);
  const c2 = await camera();
  assert(dist(c1, c2) > 0.5, "wheel zoom did not move the camera");

  await page.locator("canvas").first().focus();
  const before = await camera();
  await page.keyboard.down("KeyW");
  await page.waitForTimeout(500);
  await page.keyboard.up("KeyW");
  const afterW = await camera();
  assert(
    dist(before, afterW) > 0.8,
    `W did not move the camera (${dist(before, afterW).toFixed(3)} m)`,
  );
  await page.keyboard.down("KeyD");
  await page.waitForTimeout(400);
  await page.keyboard.up("KeyD");
  const afterD = await camera();
  assert(dist(afterW, afterD) > 0.5, "D did not strafe the camera");

  await page.mouse.move(cx, cy);
  await page.mouse.down({ button: "right" });
  await page.mouse.move(cx + 120, cy + 30, { steps: 6 });
  await page.mouse.up({ button: "right" });
  await page.waitForTimeout(300);
  const afterPan = await camera();
  assert(dist(afterD, afterPan) > 0.3, "right-drag did not pan");

  await page.keyboard.press("KeyR"); // frame all
  await page.waitForTimeout(900);
});

await step("coordinate readout follows the pointer", async () => {
  const box = await canvasBox();
  await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.55, { steps: 4 });
  await page.waitForTimeout(300);
  const text = await page.getByTestId("coords").innerText();
  assert(/X\s*-?\d/.test(text) && /Z\s*-?\d/.test(text), `no ground coordinates shown: "${text}"`);
});

await step("click selects an object and the inspector shows backend data", async () => {
  await clickEntity("Machine A");
  await page
    .getByTestId("inspector-name")
    .filter({ hasText: "Machine A" })
    .waitFor({ timeout: 5000 });
  const panel = page.getByRole("tabpanel");
  await panel.getByText("[4.5, 1.1, 13]").waitFor();
  await panel.getByText("[3, 0, 11]").waitFor(); // bounding box min
  await panel.getByText("Machine", { exact: true }).first().waitFor();
  // Nearby list is a real POST /queries result: Emergency Exit is 2.6 m away (footprint).
  await panel.getByRole("button", { name: /Emergency Exit/ }).waitFor({ timeout: 8000 });
  const nearby = await panel.innerText();
  assert(nearby.includes("2.6 m"), "nearby distance 2.6 m missing");
  assert(nearby.includes("Assembly") === false, "unexpected zone text");
  await shot("03-inspector");
});

await step("selection highlights the object in 3D and clicking empty space clears it", async () => {
  const overlays = await hook(() => window.__worldos.engine.overlays.group.children.length);
  assert(overlays >= 1, "no selection overlay in the scene");
  const box = await canvasBox();
  await page.mouse.click(box.x + box.width * 0.5, box.y + box.height * 0.06);
  await page.waitForTimeout(300);
  await page.getByText("Nothing selected").waitFor({ timeout: 4000 });
});

await step("structured query chip: machines within 5 m of the exit", async () => {
  await page.locator(".suggestions button", { hasText: "Machines within 5 m of" }).click();
  const results = page.getByTestId("results");
  await results.getByText("Machine A").first().waitFor({ timeout: 8000 });
  const text = await results.innerText();
  assert(text.includes("2.6 m"), "distance 2.6 m missing");
  assert(!text.includes("Machine B") && !text.includes("Machine C"), "extra machines in result");
  assert(/Evidence/.test(text) && /spatial engine/.test(text), "evidence line missing");
  const highlighted = await hook(() => window.__worldos.engine.overlays.group.children.length);
  assert(highlighted >= 1, "result not highlighted in 3D");
  await page.waitForTimeout(500);
  await shot("04-query-result");
});

await step("restricted zone query reports matches and uncertainty", async () => {
  await page.locator(".suggestions button", { hasText: "Objects in Restricted Zone" }).click();
  const results = page.getByTestId("results");
  await results.getByText("Hazmat Cabinet").first().waitFor({ timeout: 8000 });
  const text = await results.innerText();
  assert(text.includes("Machine C"), "Machine C missing");
  assert(
    /Uncertainty/.test(text) && /no geometry/.test(text),
    "uncertainty about the sensor missing",
  );
  const outline = await hook(() => window.__worldos.engine.queryZone.group.children.length);
  assert(outline === 1, "zone outline not drawn");
  await page.waitForTimeout(400);
  await shot("05-zone-query");
});

await step("nearest-machine query returns a single answer", async () => {
  await page.locator(".suggestions button", { hasText: "Nearest machine to" }).click();
  const results = page.getByTestId("results");
  await results.getByText("Machine B").first().waitFor({ timeout: 8000 });
  assert((await results.innerText()).includes("14.2"), "expected ~14.2 m");
});

await step("route query draws the backend route and reports its length", async () => {
  await page.locator(".suggestions button", { hasText: "Route from" }).click();
  const results = page.getByTestId("results");
  await results.getByText("walking distance", { exact: false }).waitFor({ timeout: 8000 });
  const text = await results.innerText();
  const m = text.match(/([\d.]+) m walking distance/);
  assert(m, `no route length in: ${text}`);
  // Footprint gap between entrance and exit is 23.646 m; a walking route cannot be shorter.
  assert(Number(m[1]) >= 23.64, `route shorter than the gap: ${m[1]}`);
  const drawn = await hook(() => window.__worldos.engine.route.group.children.length);
  assert(drawn >= 1, "route not drawn in the viewport");
  await page.waitForTimeout(500);
  await shot("05b-route");
  await page.locator(".suggestions button", { hasText: "Obstacles between" }).click();
  await results.getByText("Machine B").first().waitFor({ timeout: 8000 });
  assert((await results.innerText()).includes("straight line"), "straight-line note missing");
});

// The AI step follows what the server says about itself. With a configured model it asks a real
// question and checks the engine-computed answer; without one it checks the honest "not
// configured" state and that nothing was sent.
const aiStatus = await page.evaluate(async () => {
  const r = await fetch("/api/v1/health");
  return (await r.json()).ai;
});
console.log(`  (server reports ai=${aiStatus})`);

await step(
  aiStatus === "ready"
    ? "natural-language question is answered by the real model and computed by the engine"
    : "natural-language command says no model is configured and sends nothing",
  async () => {
    const requests = [];
    const onReq = (r) => requests.push(r.url());
    page.on("request", onReq);
    await page
      .getByLabel("Ask WORLDOS")
      .fill("Find all machines within five meters of the emergency exit");
    await page.getByRole("button", { name: "Send question" }).click();
    const results = page.getByTestId("results");
    if (aiStatus === "ready") {
      await results.getByText("Machine A").first().waitFor({ timeout: 170_000 });
      const text = await results.innerText();
      assert(text.includes("2.6 m"), `expected the 2.6 m distance in: ${text}`);
      assert(!text.includes("Machine B"), "Machine B must not be in the answer");
      assert(/Understood as/.test(text), "interpretation line missing");
      assert(/Answer/.test(text) && /engine|checked/.test(text), "labelled answer missing");
      assert(/Evidence/.test(text), "evidence missing");
      const highlighted = await hook(() => window.__worldos.engine.overlays.group.children.length);
      assert(highlighted >= 1, "AI result not highlighted in 3D");
      await shot("06-ai-answer");
    } else {
      await results
        .getByTestId("unavailable")
        .getByText("No language model is configured", { exact: true })
        .waitFor({ timeout: 5000 });
      assert(!requests.some((u) => u.includes("ai-query")), "an ai-query request was sent");
      await shot("06-ai-unavailable");
    }
    page.off("request", onReq);
  },
  { limitMs: 180_000 },
);

if (aiStatus === "ready") {
  await step(
    "an off-topic question is refused instead of being answered with objects",
    async () => {
      const results = page.getByTestId("results");
      await page.getByLabel("Ask WORLDOS").fill("What is the weather like in Paris today?");
      await page.getByRole("button", { name: "Send question" }).click();
      await page.getByTestId("ai-unsupported").waitFor({ timeout: 170_000 });
      assert(
        !(await results.innerText()).includes("Machine A"),
        "unsupported question returned objects",
      );
      await shot("06b-ai-unsupported");
    },
    { limitMs: 180_000 },
  );
}

await step("activity timeline lists events and reopens a past result", async () => {
  const rows = page.locator(".timeline-row");
  assert((await rows.count()) >= 5, "timeline has too few events");
  await page.locator("button.timeline-row", { hasText: "Restricted Zone" }).first().click();
  await page.getByTestId("results").getByText("Hazmat Cabinet").first().waitFor();
});

await step("layers: demo GLB loads, renders and can be removed", async () => {
  await page.getByRole("tab", { name: "Layers" }).click();
  await page.getByRole("button", { name: "Load demo GLB" }).click();
  await page.getByText("loaded", { exact: true }).waitFor({ timeout: 15_000 });
  const info = await hook(() => ({
    loaded: window.__worldos.engine.model.loaded,
    visible: window.__worldos.engine.model.group.visible,
    kids: window.__worldos.engine.model.group.children.length,
  }));
  assert(
    info.loaded && info.visible && info.kids === 1,
    `model state wrong: ${JSON.stringify(info)}`,
  );
  await page.waitForTimeout(500);
  await shot("07-glb-model");
  await page.getByRole("button", { name: "Remove" }).click();
  const after = await hook(() => window.__worldos.engine.model.loaded);
  assert(after === false, "model still loaded after remove");
});

await step(
  "layers: a local glTF file can be previewed (and a broken one reports an error)",
  async () => {
    await page
      .getByTestId("glb-input")
      .setInputFiles(resolve(OUT, "../../public/demo/factory_demo.glb"));
    await page.getByText("loaded", { exact: true }).waitFor({ timeout: 15_000 });
    await page.getByTestId("glb-input").setInputFiles({
      name: "broken.glb",
      mimeType: "model/gltf-binary",
      buffer: Buffer.from("not a glb"),
    });
    await page.getByText("Could not load broken.glb").waitFor({ timeout: 10_000 });
  },
  { allowConsoleErrors: true },
);

await step("simulation workspace: build a scenario and preview it", async () => {
  await page.getByRole("link", { name: "Simulate" }).click();
  await page.getByText("Scenario", { exact: true }).waitFor();
  await page.waitForFunction(() => window.__worldos?.stats().entities === 11, null, {
    timeout: 15_000,
  });
  // Regressions: explorer query highlights and the explorer's model overlay must not carry over.
  const carried = await hook(() => {
    const e = window.__worldos.engine;
    const solid = [...e.entities.visuals.values()]
      .filter((v) => v.hasGeometry)
      .every((v) => v.mesh.material.visible);
    return { highlights: e.content?.highlightIds.length ?? 0, solid, model: e.model.loaded };
  });
  assert(
    carried.highlights === 0,
    `explorer highlights leaked into simulation: ${carried.highlights}`,
  );
  assert(carried.solid && !carried.model, `model overlay state leaked: ${JSON.stringify(carried)}`);
  const kindSelect = page.getByTestId("sim-kind");
  const targetSelect = page.getByTestId("sim-target");
  await kindSelect.selectOption("block_zone");
  await targetSelect.selectOption({ label: "Main Pathway" });
  await page.getByRole("button", { name: "Add to scenario" }).click();
  await page.getByTestId("modifications").getByText("Block Main Pathway").waitFor();
  await kindSelect.selectOption("remove_entity");
  await page.waitForFunction(
    () => document.querySelector('[data-testid="sim-kind"]')?.value === "remove_entity",
  );
  await targetSelect.selectOption({ label: "Machine B" });
  await page.getByRole("button", { name: "Add to scenario" }).click();
  await page.getByTestId("modifications").getByText("Remove Machine B").waitFor();
  assert(
    (await page.getByText("Running simulations is not available on this server").count()) === 0,
    "simulations should be available on this backend",
  );
  await page.waitForTimeout(500);
  const hidden = await hook(
    () =>
      [...window.__worldos.engine.entities.visuals.values()].filter((v) => !v.mesh.visible).length,
  );
  assert(hidden === 1, `after-preview should hide the removed entity, hidden=${hidden}`);
  await shot("08-simulation");
  await page.getByRole("button", { name: "Before" }).click();
  await page.waitForTimeout(300);
  const hiddenBefore = await hook(
    () =>
      [...window.__worldos.engine.entities.visuals.values()].filter((v) => !v.mesh.visible).length,
  );
  assert(hiddenBefore === 0, "before view should show everything");
  await page.getByRole("button", { name: /After/ }).click();
});

await step(
  "simulation runs on the backend, shows metrics and draws before/after routes",
  async () => {
    const run = page.getByRole("button", { name: "Run simulation" });
    assert(await run.isEnabled(), "run button should be enabled with modifications");
    await run.click();
    const panel = page.getByTestId("sim-results");
    await panel.waitFor({ timeout: 30_000 });
    const text = await panel.innerText();
    assert(/route_to_nearest_exit_m/.test(text), "route metric missing");
    assert(/Machine A/.test(text) && /Machine C/.test(text), "evaluated machines missing");
    assert(!/Machine B\s+\d/.test(text), "removed Machine B must not have metrics");
    assert(/Machine B was removed/.test(text), "removal finding missing");
    assert(/not an evacuation analysis/.test(text), "assumptions must be visible with results");
    assert(/results [0-9a-f]{8}/.test(text), "results hash line missing");
    // After state: the selected route is drawn in pink and the before route in grey.
    await page.waitForFunction(
      () => window.__worldos.engine.route.group.children.length >= 1,
      null,
      {
        timeout: 5000,
      },
    );
    const drawn = await hook(() => ({
      after: window.__worldos.engine.route.group.children.length,
      before: window.__worldos.engine.baselineRoute.group.children.length,
    }));
    assert(drawn.after >= 1 && drawn.before >= 1, `routes not drawn: ${JSON.stringify(drawn)}`);
    await page.waitForTimeout(500);
    await shot("08b-simulation-result");
    // Switching to Before keeps one route and removes the grey baseline.
    await page.getByRole("button", { name: "Before" }).click();
    await page.waitForTimeout(300);
    const beforeOnly = await hook(() => ({
      main: window.__worldos.engine.route.group.children.length,
      baseline: window.__worldos.engine.baselineRoute.group.children.length,
    }));
    assert(
      beforeOnly.main >= 1 && beforeOnly.baseline === 0,
      `before view: ${JSON.stringify(beforeOnly)}`,
    );
    await page.getByRole("button", { name: /After/ }).click();
    // The run appears in history and reopens without running again.
    await page
      .getByText(/change\(s\)/)
      .first()
      .waitFor({ timeout: 8000 });
  },
);

await step("simulation history reopens a stored result", async () => {
  const requests = [];
  const onReq = (r) => r.method() === "POST" && requests.push(r.url());
  page.on("request", onReq);
  await page.locator("button.list-row", { hasText: "change(s)" }).first().click();
  await page.getByTestId("sim-results").waitFor();
  page.off("request", onReq);
  assert(!requests.some((u) => u.includes("simulations")), "history click ran a new simulation");
});

await step(
  "manage: details, history, sharing, add an entity",
  async () => {
    await page.getByRole("link", { name: "Manage" }).click();
    await page.getByRole("heading", { name: "World details" }).waitFor();
    await page.getByLabel("World name").waitFor();
    // History lists the changes made through the API, newest first.
    const history = page.getByTestId("history");
    await history.getByText("simulation run").first().waitFor({ timeout: 8000 });
    await history.getByText("created").first().waitFor();
    // Share with a second user as a viewer; that user can read but not edit.
    const members = page.getByTestId("members");
    await members.getByText("owner", { exact: true }).waitFor();
    await page.getByLabel("User id").fill("e2e-viewer");
    await page.getByRole("button", { name: "Share", exact: true }).click();
    await members.getByText("e2e-viewer").waitFor({ timeout: 8000 });
    const asViewer = await page.evaluate(async () => {
      const id = location.pathname.split("/")[2];
      const h = { "X-Dev-User": "e2e-viewer", "Content-Type": "application/json" };
      const read = await fetch(`/api/v1/worlds/${id}`, { headers: h });
      const write = await fetch(`/api/v1/worlds/${id}/entities`, {
        method: "POST",
        headers: h,
        body: JSON.stringify({ name: "nope", position: [0, 0, 0] }),
      });
      return [read.status, write.status];
    });
    assert(asViewer[0] === 200 && asViewer[1] === 403, `viewer access: ${asViewer}`);
    await page.getByRole("button", { name: "Remove e2e-viewer" }).click();
    await members.getByText("e2e-viewer").waitFor({ state: "detached", timeout: 8000 });
    // Add an entity from the Entities section; it is stored by the API and listed right away.
    const entitiesPanel = page.getByTestId("entities");
    const before = await entitiesPanel.locator("tbody tr").count();
    await entitiesPanel.getByRole("button", { name: "Add entity" }).click();
    const form = page.getByTestId("add-entity");
    await form.getByLabel("Entity name").fill("E2E Test Press");
    await form.getByLabel("Entity type").fill("machine");
    await form.getByLabel("Position X").fill("10");
    await form.getByLabel("Position Y").fill("1");
    await form.getByLabel("Position Z").fill("10");
    await form.getByLabel("Size X").fill("2");
    await form.getByLabel("Size Y").fill("2");
    await form.getByLabel("Size Z").fill("2");
    await form.getByRole("button", { name: "Create entity" }).click();
    await page.getByTestId("entity-added").getByText("Added E2E Test Press").waitFor({
      timeout: 8000,
    });
    await entitiesPanel.locator("tbody tr", { hasText: "E2E Test Press" }).waitFor({
      timeout: 8000,
    });
    assert(
      (await entitiesPanel.locator("tbody tr").count()) === before + 1,
      "entity list did not grow by one",
    );
    const stored = await page.evaluate(async () => {
      const id = location.pathname.split("/")[2];
      const items = (await (await fetch(`/api/v1/worlds/${id}/entities?limit=200`)).json()).items;
      return items.filter((e) => e.name === "E2E Test Press").map((e) => e.source);
    });
    assert(stored.length === 1 && stored[0] === "user", `entity not stored: ${stored}`);
    // Zone creation: invalid corners are refused in the form, valid ones are stored by the API.
    const zones = page.getByTestId("add-zone");
    await page.getByLabel("Zone name").fill("E2E Loading Bay");
    await page.getByLabel("Second corner X").fill("-1");
    await zones.getByRole("button", { name: "Add zone" }).click();
    await zones.getByText("The second corner must be larger").waitFor();
    await page.getByLabel("Second corner X").fill("6");
    await zones.getByRole("button", { name: "Add zone" }).click();
    await page.getByTestId("zone-added").waitFor({ timeout: 8000 });
    const zoneNames = await page.evaluate(async () => {
      const id = location.pathname.split("/")[2];
      return (await (await fetch(`/api/v1/worlds/${id}/zones`)).json()).items.map((z) => z.name);
    });
    assert(zoneNames.includes("E2E Loading Bay"), `zone not stored: ${zoneNames}`);
    await page.getByTestId("zones").getByText("E2E Loading Bay").waitFor({ timeout: 8000 });
    await shot("09-manage");
    await page.getByRole("link", { name: "Explorer" }).click();
    await page
      .locator("[data-entity-id]", { hasText: "E2E Test Press" })
      .waitFor({ timeout: 10_000 });
    await page.waitForFunction(() => window.__worldos?.stats().entities === 12, null, {
      timeout: 10_000,
    });
  },
  { allowConsoleErrors: true }, // the viewer's rejected write (403) is logged by the browser
);

await step("a world can be renamed", async () => {
  await page.getByRole("link", { name: "Manage" }).click();
  const field = page.getByLabel("World name");
  await field.fill("Renamed by e2e");
  await page.getByRole("button", { name: "Rename", exact: true }).click();
  await page.locator("dd", { hasText: "Renamed by e2e" }).first().waitFor({ timeout: 8000 });
  const name = await page.evaluate(async () => {
    const id = location.pathname.split("/")[2];
    return (await (await fetch(`/api/v1/worlds/${id}`)).json()).name;
  });
  assert(name === "Renamed by e2e", `backend name is ${name}`);
});

await step("a GLB file is imported through the worker and becomes a queryable world", async () => {
  await page.getByRole("link", { name: "WORLDOS home" }).click();
  await page.getByRole("heading", { name: "World library" }).waitFor();
  await page.getByRole("button", { name: "Import world" }).click();
  await page
    .getByTestId("glb-input")
    .setInputFiles(resolve(OUT, "../../public/demo/factory_demo.glb"));
  await page.waitForURL(/\/worlds\/[0-9a-f-]{36}$/, { timeout: 60_000 });
  await page.locator("[data-entity-id]", { hasText: "Machine A" }).waitFor({ timeout: 20_000 });
  const info = await page.evaluate(async () => {
    const id = location.pathname.split("/")[2];
    const list = (await (await fetch(`/api/v1/worlds/${id}/entities?limit=200`)).json()).items;
    return list.map((e) => ({ n: e.name, s: e.source, t: e.entity_type }));
  });
  assert(info.length >= 10, `only ${info.length} entities imported`);
  assert(
    info.every((e) => e.s === "gltf_node"),
    "imported entities must have source gltf_node",
  );
  await page.waitForTimeout(500);
  await shot("08c-glb-import");
});

await step(
  "a world can be deleted from Manage",
  async () => {
    const id = await page.evaluate(() => location.pathname.split("/")[2]);
    await page.getByRole("link", { name: "Manage" }).click();
    await page.getByRole("button", { name: "Delete world…" }).click();
    await page.getByRole("button", { name: "Yes, delete" }).click();
    await page.getByRole("heading", { name: "World library" }).waitFor({ timeout: 10_000 });
    const status = await page.evaluate(
      async (wid) => (await fetch(`/api/v1/worlds/${wid}`)).status,
      id,
    );
    assert(status === 404, `deleted world still answers ${status}`);
    // Back into the factory world for the remaining steps.
    await page.locator(".world-row", { hasText: "Renamed by e2e" }).first().click();
    await page.waitForFunction(() => window.__worldos?.stats().entities >= 11, null, {
      timeout: 15_000,
    });
  },
  { allowConsoleErrors: true },
); // the 404 check on the deleted world is logged by the browser

await step(
  "invalid entity input is refused in the form and never sent",
  async () => {
    // The form now checks the EntityCreate rules (type pattern, finite numbers, positive size)
    // before sending, so the old "API 422 shown in the form" path cannot be reached from the UI.
    // The API's 422 for the same inputs stays covered by apps/api/tests/test_worlds_and_entities.py
    // (test_create_entity_validation), and API errors in this form by the 403 step below.
    await page.getByRole("link", { name: "Manage" }).click();
    const panel = page.getByTestId("entities");
    await panel.getByRole("button", { name: "Add entity" }).click();
    const form = page.getByTestId("add-entity");
    const posts = [];
    const onRequest = (r) => {
      if (r.method() === "POST" && /\/entities$/.test(new URL(r.url()).pathname)) posts.push(r);
    };
    page.on("request", onRequest);
    await form.getByLabel("Entity type").fill("Not Valid!");
    await form.getByLabel("Position X").fill("");
    await form.getByLabel("Position Y").fill("abc");
    await form.getByLabel("Size X").fill("0");
    await form.getByRole("button", { name: "Create entity" }).click();
    await form.getByText("Enter a name.").waitFor();
    await form.getByText("Use 2 to 40 lowercase letters").waitFor();
    await form.getByText("Enter a number for X, Y and Z").waitFor();
    await form.getByText("Each size must be a number greater than 0").waitFor();
    assert(
      (await form.getByLabel("Entity name").getAttribute("aria-invalid")) === "true",
      "invalid name is not marked aria-invalid",
    );
    await page.waitForTimeout(300);
    page.off("request", onRequest);
    assert(posts.length === 0, `invalid form sent ${posts.length} request(s)`);
    await panel.getByRole("button", { name: "Cancel" }).click();
    await form.waitFor({ state: "detached" });
  },
);

await step(
  "a viewer sees the API's 403 when adding an entity, and nothing is stored",
  async () => {
    // Another user owns a world and shares it with this browser's dev user as a viewer.
    const owner = { "X-Dev-User": "e2e-owner", "Content-Type": "application/json" };
    const wid = await page.evaluate(async (h) => {
      const w = await (
        await fetch("/api/v1/worlds", {
          method: "POST",
          headers: h,
          body: JSON.stringify({ name: "E2E shared read-only" }),
        })
      ).json();
      await fetch(`/api/v1/worlds/${w.id}/members/dev-user`, {
        method: "PUT",
        headers: h,
        body: JSON.stringify({ role: "viewer" }),
      });
      return w.id;
    }, owner);
    try {
      await page.goto(`${BASE}/worlds/${wid}/manage`, { waitUntil: "networkidle" });
      const panel = page.getByTestId("entities");
      await panel.getByRole("button", { name: "Add entity" }).click();
      const form = page.getByTestId("add-entity");
      await form.getByLabel("Entity name").fill("Should not exist");
      await form.getByLabel("Position X").fill("1");
      await form.getByLabel("Position Y").fill("0");
      await form.getByLabel("Position Z").fill("1");
      await form.getByRole("button", { name: "Create entity" }).click();
      const alert = form.getByRole("alert");
      await alert.getByText("You are not allowed to add entities to this world").waitFor({
        timeout: 8000,
      });
      await alert.getByText("403 forbidden").waitFor();
      await alert.getByText("this needs the editor role; you are viewer").waitFor();
      const count = await page.evaluate(
        async ([id, h]) =>
          (await (await fetch(`/api/v1/worlds/${id}/entities`, { headers: h })).json()).items
            .length,
        [wid, owner],
      );
      assert(count === 0, `viewer request stored ${count} entities`);
    } finally {
      await page.evaluate(
        async ([id, h]) => fetch(`/api/v1/worlds/${id}`, { method: "DELETE", headers: h }),
        [wid, owner],
      );
    }
    await page.goto(`${BASE}/`, { waitUntil: "networkidle" });
    await page.locator(".world-row", { hasText: "Renamed by e2e" }).first().click();
    await page.waitForFunction(() => window.__worldos?.stats().entities >= 11, null, {
      timeout: 15_000,
    });
  },
  { allowConsoleErrors: true },
); // the refused POST is logged by the browser as a failed request

await step("switching worlds repeatedly frees every WebGL context", async () => {
  await page.getByRole("link", { name: "WORLDOS home" }).click();
  await page.getByRole("heading", { name: "World library" }).waitFor();
  assert((await hook(() => window.__worldosLive())) === 0, "engine still alive on the home screen");
  const rows = page.locator(".world-row");
  assert((await rows.count()) >= 1, "no worlds listed");
  for (let i = 0; i < 12; i += 1) {
    await rows.first().click();
    await page.waitForFunction(() => window.__worldos?.stats().entities >= 11, null, {
      timeout: 15_000,
    });
    assert((await page.locator("canvas").count()) === 1, "more than one canvas in the page");
    assert((await hook(() => window.__worldosLive())) === 1, "leaked engine instance");
    await page.getByRole("link", { name: "WORLDOS home" }).click();
    await page.getByRole("heading", { name: "World library" }).waitFor();
  }
  assert((await hook(() => window.__worldosLive())) === 0, "engines leaked after 12 round trips");
});

await step("recent environments lists the opened world", async () => {
  await page.getByRole("heading", { name: "Recent environments" }).waitFor();
  await page.locator(".chip-link").first().waitFor();
});

await step("responsive: viewport resizes with the window", async () => {
  await page.locator(".world-row").first().click();
  await page.waitForFunction(() => window.__worldos?.stats().entities >= 11, null, {
    timeout: 15_000,
  });
  for (const [w, h] of [
    [1920, 1080],
    [1280, 720],
    [1000, 700],
  ]) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(500);
    const sizes = await page.evaluate(() => {
      const c = document.querySelector("canvas");
      const host = document.querySelector("[data-testid=viewport]");
      return {
        canvas: [c.clientWidth, c.clientHeight],
        host: [host.clientWidth, host.clientHeight],
        buffer: [c.width, c.height],
        aspect: window.__worldos.engine.camera.aspect,
      };
    });
    assert(
      sizes.canvas[0] === sizes.host[0] && sizes.canvas[1] === sizes.host[1],
      `canvas ${sizes.canvas} != host ${sizes.host} at ${w}x${h}`,
    );
    assert(
      Math.abs(sizes.aspect - sizes.host[0] / sizes.host[1]) < 0.01,
      "camera aspect not updated",
    );
    assert(
      sizes.host[0] > 300 && sizes.host[1] > 250,
      `viewport too small at ${w}x${h}: ${sizes.host}`,
    );
    if (w === 1920) await shot("10-explorer-1920");
    if (w === 1280) await shot("11-explorer-1280");
  }
  await page.setViewportSize({ width: 1600, height: 900 });
});

await step(
  "unknown world shows a clear not-found state",
  async () => {
    await page.goto(`${BASE}/worlds/00000000-0000-4000-8000-000000000000`, {
      waitUntil: "networkidle",
    });
    await page.getByText("World not found").waitFor({ timeout: 8000 });
    await shot("12-not-found");
  },
  { allowConsoleErrors: true },
);

await step(
  "backend outage on the home screen shows an error with retry",
  async () => {
    await page.route("**/api/v1/worlds?*", (route) => route.abort());
    await page.goto(BASE, { waitUntil: "load" });
    await page.getByText("Could not load the world library").waitFor({ timeout: 15_000 });
    await page.getByText("Cannot reach the WORLDOS API").first().waitFor();
    await shot("13-backend-down");
    await page.unroute("**/api/v1/worlds?*");
    await page.getByRole("button", { name: "Retry" }).click();
    await page.locator(".world-row").first().waitFor({ timeout: 10_000 });
  },
  { allowConsoleErrors: true },
);

clearTimeout(watchdog);
await browser.close();

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
if (consoleProblems.length) {
  console.log(`\nUnexpected console output (${consoleProblems.length}):`);
  consoleProblems.slice(0, 20).forEach((p) => console.log("  " + p));
} else {
  console.log("No unexpected console errors or warnings.");
}
process.exit(failed.length || consoleProblems.length ? 1 : 0);
