# simulation-engine

Exit-accessibility what-if on a world snapshot, built on `worldos_spatial`.

`run(snapshot, request, scenario_id=..., created_at=...)` applies the modifications (block a zone,
disable an exit, remove or move an object) to a copy, then for every `machine` and `workstation`
finds the walking route to the nearest `exit` before and after. It reports per-object route lengths
(`null`, never 0, when no route exists), reachable-exit counts, objects that lose every exit,
objects whose route changed, the routes themselves for drawing, and template-written findings and
assumptions. No language model is involved.

- Pure: `scenario_id` and `created_at` are injected; no randomness, network or database. The same
  snapshot, modifications and parameters give the same `results_hash` (also with entities in a
  different order). The input snapshot is never modified.
- `replay(payload, simulation)` re-runs a stored simulation from its stored snapshot payload and
  raises `ValueError` if the payload no longer matches the recorded snapshot hash.
- Limits: 40 objects, 8 exits, 200 route evaluations per world state (`LimitExceeded`).
- It is a geometric reachability check on a grid, not an evacuation analysis: no people, speeds,
  crowding or smoke, and a route existing does not certify safe egress. The assumptions list says so
  in every result.
