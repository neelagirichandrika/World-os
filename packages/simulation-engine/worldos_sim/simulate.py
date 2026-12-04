"""Exit-accessibility what-if simulation.

For every machine and workstation in a world snapshot, find the walking route to the nearest
exit before and after a set of modifications (closed zones, disabled or removed objects, moved
objects), and report what changed.

Everything here is deterministic and computed by the spatial engine: same snapshot, same
modifications, same parameters, same engine versions give the same `results_hash`. Findings are
sentences generated from the metrics by templates, never by a language model. The snapshot is
never changed; the "after" world is a separate engine built with SpatialEngine.with_modifications.

This is a geometric reachability check on a grid. It is not an evacuation analysis: no people,
speeds, crowding, smoke, or physical validation.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from worldos_contracts import (
    InitialConditions,
    Metric,
    RouteComparison,
    Simulation,
    SimulationRequest,
    SimulationResults,
    SpatialEntity,
)
from worldos_spatial import LimitExceeded, SpatialEngine, WorldSnapshot
from worldos_spatial import __version__ as SPATIAL_VERSION

from . import __version__ as SIM_VERSION

SUBJECT_TYPES = ("machine", "workstation")
EXIT_TYPE = "exit"
MAX_SUBJECTS = 40
MAX_EXITS = 8
MAX_ROUTES = 200  # subjects x exits, per world state


@dataclass(frozen=True)
class _Best:
    exit_id: UUID
    exit_name: str
    length_m: float
    route: tuple[tuple[float, float, float], ...]


def _m(value: float) -> str:
    return f"{value:.2f} m"


def _best_exit(
    engine: SpatialEngine,
    subject: SpatialEntity,
    exits: list[SpatialEntity],
    radius: float,
) -> tuple[_Best | None, int, list[str]]:
    """Nearest reachable exit by walking length (ties: exit name, then id).

    Returns (best, number of exits reachable, engine warnings)."""
    origin = engine.placed(subject)
    best: _Best | None = None
    reachable = 0
    warnings: list[str] = []
    for ex in sorted(exits, key=lambda e: (e.name.casefold(), str(e.id))):
        outcome = engine.route(origin, engine.placed(ex), radius)
        warnings.extend(outcome.warnings)
        if outcome.route is None:
            continue
        reachable += 1
        candidate = _Best(
            ex.id,
            ex.name,
            outcome.route.length_m,
            tuple((x, 0.0, z) for x, z in outcome.route.points),
        )
        if best is None or candidate.length_m < best.length_m:
            best = candidate
    return best, reachable, warnings


def _canonical_hash(payload: object) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run(
    snapshot: WorldSnapshot,
    request: SimulationRequest,
    *,
    scenario_id: UUID,
    created_at: datetime,
) -> Simulation:
    """Run the scenario. `scenario_id` and `created_at` are injected so the function is pure.

    Raises the spatial engine's typed errors (ReferenceNotFound, AmbiguousReference,
    InvalidQuery for disabling a non-exit) and LimitExceeded for oversized scenarios."""
    radius = request.agent_radius_m
    before_engine = SpatialEngine(snapshot, grid_cell_m=request.grid_cell_m)
    after_engine = before_engine.with_modifications(request.modifications)

    subjects = [e for e in snapshot.entities if e.entity_type in SUBJECT_TYPES]
    exits = [e for e in snapshot.entities if e.entity_type == EXIT_TYPE]
    if len(subjects) > MAX_SUBJECTS:
        raise LimitExceeded(
            f"{len(subjects)} machines/workstations exceeds the limit {MAX_SUBJECTS}"
        )
    if len(exits) > MAX_EXITS:
        raise LimitExceeded(f"{len(exits)} exits exceeds the limit {MAX_EXITS}")
    if len(subjects) * len(exits) > MAX_ROUTES:
        raise LimitExceeded("too many route evaluations for one simulation")

    after_ids = {e.id for e in after_engine.snapshot.entities}
    after_by_id = {e.id: e for e in after_engine.snapshot.entities}
    removed = [s for s in subjects if s.id not in after_ids]
    kept = [s for s in subjects if s.id in after_ids]
    exits_after = [e for e in exits if e.id in after_ids]
    disabled = [e for e in exits_after if e.id in after_engine.disabled_exit_ids]

    metrics: list[Metric] = []
    routes: list[RouteComparison] = []
    findings: list[str] = []
    affected: list[UUID] = []
    newly_unreachable: list[UUID] = []
    engine_warnings: set[str] = set()
    lost_before = lost_after = 0

    for s in sorted(kept, key=lambda e: (e.name.casefold(), str(e.id))):
        b, b_count, b_warn = _best_exit(before_engine, s, exits, radius)
        a, a_count, a_warn = _best_exit(after_engine, after_by_id[s.id], exits_after, radius)
        engine_warnings.update(w for w in b_warn + a_warn if "without geometry" in w)
        if b is None:
            lost_before += 1
        if a is None:
            lost_after += 1
        metrics.append(
            Metric(
                name="route_to_nearest_exit_m",
                subject=s.id,
                before=b.length_m if b else None,
                after=a.length_m if a else None,
                unit="m",
            )
        )
        metrics.append(
            Metric(
                name="reachable_exits",
                subject=s.id,
                before=float(b_count),
                after=float(a_count),
                unit="count",
            )
        )
        routes.append(
            RouteComparison(
                subject_id=s.id,
                subject_name=s.name,
                before_exit_id=b.exit_id if b else None,
                before_exit_name=b.exit_name if b else None,
                before_route=[(x, y, z) for x, y, z in b.route] if b else None,
                after_exit_id=a.exit_id if a else None,
                after_exit_name=a.exit_name if a else None,
                after_route=[(x, y, z) for x, y, z in a.route] if a else None,
            )
        )
        if b is not None and a is None:
            newly_unreachable.append(s.id)
            affected.append(s.id)
            findings.append(
                f"{s.name} has no route to any exit after the change (it was {_m(b.length_m)} "
                f"to {b.exit_name})."
            )
        elif b is None and a is not None:
            affected.append(s.id)
            findings.append(
                f"{s.name} had no route to any exit before and now reaches {a.exit_name} "
                f"({_m(a.length_m)})."
            )
        elif b is None and a is None:
            findings.append(f"{s.name} has no route to any exit, before or after the change.")
        elif b is not None and a is not None:
            delta = a.length_m - b.length_m
            if a.exit_id != b.exit_id:
                affected.append(s.id)
                findings.append(
                    f"{s.name}: nearest exit changes from {b.exit_name} ({_m(b.length_m)}) to "
                    f"{a.exit_name} ({_m(a.length_m)})."
                )
            elif abs(delta) >= 0.005:
                affected.append(s.id)
                direction = "longer" if delta > 0 else "shorter"
                findings.append(
                    f"{s.name}: route to {a.exit_name} is {_m(abs(delta))} {direction} "
                    f"({_m(b.length_m)} to {_m(a.length_m)})."
                )

    metrics.append(
        Metric(
            name="objects_without_exit_route",
            subject=None,
            before=float(lost_before),
            after=float(lost_after),
            unit="count",
        )
    )
    metrics.append(
        Metric(
            name="objects_with_changed_route",
            subject=None,
            before=0.0,
            after=float(len(affected)),
            unit="count",
        )
    )

    if not subjects:
        findings.append(
            "This world has no machines or workstations, so there is nothing to compare."
        )
    elif not exits:
        findings.append("This world has no exit objects, so no route can be evaluated.")
    elif not newly_unreachable and not affected:
        findings.append(
            f"No change: all {len(kept)} evaluated objects keep the same nearest-exit route."
        )
    elif not newly_unreachable:
        findings.append(
            f"All {len(kept)} evaluated objects can still reach an exit; "
            f"{len(affected)} of them have a different route."
        )
    else:
        findings.append(
            f"{len(newly_unreachable)} of {len(kept)} evaluated objects lose access to every exit."
        )
    for s in removed:
        findings.append(f"{s.name} was removed by the scenario and is not part of the comparison.")

    assumptions = [
        f"Agent modelled as a disc of radius {_m(radius)} on a {_m(request.grid_cell_m)} grid; "
        "routes are shortest paths on that grid, measured edge to edge.",
        f"Evaluated objects: {len(kept)} of type machine or workstation. Exits: {len(exits)} "
        f"object(s) of type exit ({len(disabled)} disabled by this scenario).",
        "Other objects marked as obstacles block movement; objects without geometry are ignored.",
        "Geometric reachability only. This is not an evacuation analysis: it has no crowd "
        "behaviour, walking speed, smoke or physical validation, and a route existing does not "
        "certify safe egress.",
        f"Deterministic: same snapshot, modifications and parameters give the same result "
        f"(seed {request.seed} is recorded; nothing random is used).",
    ]
    if engine_warnings:
        assumptions.extend(sorted(engine_warnings))
    if after_engine.blocked_zone_ids:
        names = sorted(z.name for z in snapshot.zones if z.id in after_engine.blocked_zone_ids)
        assumptions.append("Zones treated as blocked: " + ", ".join(names) + ".")

    versions = {"spatial": SPATIAL_VERSION, "simulation": SIM_VERSION}
    body = {
        "metrics": [m.model_dump(mode="json") for m in metrics],
        "newly_unreachable": [str(i) for i in newly_unreachable],
        "affected_entities": [str(i) for i in affected],
        "routes": [r.model_dump(mode="json") for r in routes],
        "findings": findings,
        "engine_versions": versions,
    }
    results = SimulationResults(
        metrics=metrics,
        newly_unreachable=newly_unreachable,
        affected_entities=affected,
        routes=routes,
        findings=findings,
        engine_versions=versions,
        results_hash=_canonical_hash(body),
    )
    return Simulation(
        scenario_id=scenario_id,
        world_id=snapshot.world_id,
        initial_conditions=InitialConditions(
            world_version=snapshot.world_version,
            snapshot_hash=snapshot.snapshot_hash,
            agent_radius_m=radius,
            grid_cell_m=request.grid_cell_m,
            seed=request.seed,
        ),
        modifications=request.modifications,
        results=results,
        status="completed",
        assumptions=assumptions,
        created_at=created_at,
    )


def replay(
    payload: dict[str, object],
    simulation: Simulation,
) -> Simulation:
    """Re-run a stored simulation from its stored snapshot payload.

    The result must have the same `results_hash` as the original; if the payload does not hash
    to the recorded snapshot, the stored data was altered and ValueError is raised."""
    snapshot = WorldSnapshot.from_payload(
        payload, world_version=simulation.initial_conditions.world_version
    )
    if snapshot.snapshot_hash != simulation.initial_conditions.snapshot_hash:
        raise ValueError("stored snapshot does not match the recorded snapshot hash")
    request = SimulationRequest(
        modifications=simulation.modifications,
        agent_radius_m=simulation.initial_conditions.agent_radius_m,
        grid_cell_m=simulation.initial_conditions.grid_cell_m,
        seed=simulation.initial_conditions.seed,
    )
    return run(
        snapshot, request, scenario_id=simulation.scenario_id, created_at=simulation.created_at
    )
