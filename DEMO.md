# WORLDOS demo: factory emergency-exit accessibility

This walks through the main demonstration on the **synthetic** factory (an invented 40 m × 30 m
hall, not scan data). Every number below was produced by the running system and is also asserted
in the test suites. It is a geometric check on a grid. It is **not** an evacuation analysis and
does not certify that any route is safe.

## 0. Start everything (Windows PowerShell, from the repository root)

```powershell
uv sync
npm --prefix apps/web install
Copy-Item .env.example .env        # optional: edit the WORLDOS_LLM_* lines to enable the AI step
```

Terminal 1, the API with persistent storage and dev auth (local use only):

```powershell
$env:WORLDOS_ENV='local'; $env:WORLDOS_AUTH_MODE='dev'
$env:WORLDOS_STORAGE_BACKEND='sqlite'; $env:WORLDOS_SQLITE_PATH='./data/worldos.db'
# Optional, enables natural-language questions. Any OpenAI-compatible server works.
# Example for a local Ollama model (no key needed):
$env:WORLDOS_LLM_PROVIDER='openai_compatible'
$env:WORLDOS_LLM_BASE_URL='http://127.0.0.1:11434/v1'
$env:WORLDOS_LLM_MODEL='qwen3.5:4b'          # use a model you have pulled
$env:WORLDOS_LLM_REASONING_EFFORT='none'     # turns off a local model's slow "thinking" phase
$env:WORLDOS_LLM_TIMEOUT_S='240'
uv run uvicorn worldos_api.main:app --app-dir apps/api
```

Terminal 2, the web app:

```powershell
npm --prefix apps/web run dev        # http://localhost:5173
```

Without the `WORLDOS_LLM_*` lines everything except natural-language questions works, and the
command bar says "AI not configured" instead of pretending.

## 1. Load the factory
Open http://localhost:5173, choose **Import world**, then **Import** next to *Synthetic
demonstration factory*. The explorer opens with 11 objects and 3 zones (storage, restricted,
main pathway). The viewport shows a floor, walls, machines, a conveyor, racks and exit signs. A
note says this is a procedural demonstration model: objects sit on their real bounding boxes and
the extra detail is decoration (toggle it with the factory button in the viewport toolbar).

Orbit with the mouse, zoom with the wheel, move with W A S D, `R` frames the whole world.
Click *Machine A*: the inspector shows its position, bounding box and the nearest objects.

## 2. Ask spatial questions
Click a chip or type in the command bar. Hand-checked answers on this fixture:

| Question | Answer |
|---|---|
| Machines within 5 m of the emergency exit | Machine A, 2.6 m (footprint distance) |
| Machine closest to the entrance | Machine B, 14.2 m |
| Objects inside the restricted zone | Hazmat Cabinet. The Unsurveyed Sensor is reported as "could not be evaluated: no geometry", never as a match |
| Objects overlapping the restricted zone | Hazmat Cabinet, Machine C |
| Route entrance to exit, avoiding the main pathway | 25.72 m (23.93 m without the avoidance) |

With a model configured, type for example *Find all machines within five meters of the emergency
exit*. The model only turns the sentence into a structured query; the spatial engine computes the
answer. The card shows how the question was understood, the answer (labelled as written by the
engine from the result), the evidence line (engine version, world version, snapshot hash),
assumptions and any "did you mean" candidates. A question that is not about the world (for
example the weather) is refused. A local 4B model takes 25 to 120 seconds per question.

## 3. Block the main pathway and compare routes
1. Open **Simulate** (or use the explorer chip *Simulate blocked Main Pathway*).
2. Choose *Block a zone or pathway*, pick *Main Pathway*, **Add to scenario**.
3. Toggle **Before / After (preview)** to see the blocked zone marked red.
4. **Run simulation.**

Result on the demo factory (block Main Pathway):

| Object | Route to nearest exit, before | After |
|---|---|---|
| Machine A | 2.61 m | 2.61 m (unchanged) |
| Machine B | 5.40 m | 6.35 m (+0.95 m) |
| Machine C | 27.95 m | 28.82 m (+0.87 m) |

All three can still reach the Emergency Exit. Click an object under *Routes to the nearest exit*
to draw its route: pink is the selected state, grey is the route before the change. The lengths
are shortest paths on a 0.25 m grid for a 0.4 m agent radius, measured edge to edge, so they are
close to but not equal to straight-line distances (Machine A: 2.61 m against 2.60 m).

Now add *Disable an exit* → *Emergency Exit* as a second scenario. The factory has only one exit,
so all three machines show **no route** (not 0 m) and are listed as newly unreachable.

The run is stored with a content-addressed copy of the world snapshot. The same scenario on the
same world always gives the same `results_hash`, and the original world is never modified.
Reopening a run from **History** shows the stored result without computing again.

## 4. Persistence
Stop the API (Ctrl+C) and start it again with the same two `WORLDOS_STORAGE_BACKEND` /
`WORLDOS_SQLITE_PATH` lines. The world, its entities and the simulation history are still there.
(Without them the API uses memory and starts empty.)

## 5. Import your own GLB
**Import world → Upload** takes a binary glTF (`.glb`). Each mesh node becomes an object using its
real bounds. A type is guessed only from keywords in the node name (machine, exit, conveyor,
rack, ...) with confidence 0.6; everything else stays `unknown`. The file is parsed in a
restricted child process; files with external URIs, wrong lengths or oversized trees are rejected
with a clear message. Try `apps/web/public/demo/factory_demo.glb`.

## What is not in this demo
No PostgreSQL/PostGIS, no Cognito login (dev auth only, localhost), no S3 or AWS deployment, no
Gaussian splats, no `.gltf` upload, no evacuation modelling (people, speed, crowding, smoke).
See `README.md` for the full status.
