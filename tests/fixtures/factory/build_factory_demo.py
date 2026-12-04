"""Builds factory_demo.json, the SYNTHETIC factory used by engine and API tests.

Run:  uv run python tests/fixtures/factory/build_factory_demo.py
A test fails if the committed JSON differs from this script's output.

All data below is invented for demonstration. Floor: x 0..40, z 0..30 meters, Y-up, right-handed.
Entrance and exit are in the south (z=30) and west (x=0) walls.

Expected answers are hand-calculated in `EXPECTED` (footprint distance = shortest horizontal
gap between axis-aligned rectangles). tests/independent.py recomputes them without the engine.
"""

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

OUT = Path(__file__).with_name("factory_demo.json")
WORLD_ID = str(uuid5(NAMESPACE_URL, "worldos:factory-demo:world"))


def uid(name: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"worldos:factory-demo:{name}"))


# name, entity_type, (min x,y,z), (max x,y,z)
BOXES = [
    ("Factory Entrance", "entrance", (19, 0, 29.6), (22, 2.5, 30)),
    ("Emergency Exit", "exit", (0, 0, 13), (0.4, 2.2, 15)),
    ("Machine A", "machine", (3, 0, 11), (6, 2.2, 15)),
    ("Machine B", "machine", (4, 0, 19), (7, 2.2, 22)),
    ("Machine C", "machine", (28, 0, 10), (32, 2.5, 14)),
    ("Conveyor Belt", "conveyor", (10, 0, 17), (26, 0.9, 18.2)),
    ("Pallet Rack 1", "storage_rack", (31, 0, 22), (33, 3, 24)),
    ("Pallet Rack 2", "storage_rack", (34, 0, 25), (36, 3, 27)),
    ("Staging Cart", "cart", (29, 0, 21), (31, 1, 23)),
    ("Hazmat Cabinet", "cabinet", (27, 0, 7), (28.5, 1.8, 8.5)),
]

# name, kind, polygon (x, z), y_min, y_max
ZONES = [
    ("Storage Zone", "work_area", [(30, 20), (39, 20), (39, 29), (30, 29)], 0, 4),
    ("Restricted Zone", "restricted", [(26, 6), (34, 6), (34, 12), (26, 12)], 0, 4),
    ("Main Pathway", "walkway", [(1, 15), (39, 15), (39, 17), (1, 17)], 0, 3),
]

# Hand calculation (meters). Gaps are along each axis; distance = hypot(dx, dz).
EXPECTED = {
    "q1_machines_within_5m_of_emergency_exit": {
        # Exit rect x 0..0.4, z 13..15.
        # Machine A x 3..6, z 11..15: dx = 3-0.4 = 2.6, dz = 0 (z ranges overlap)   -> 2.6
        # Machine B x 4..7, z 19..22: dx = 3.6, dz = 19-15 = 4 -> sqrt(12.96+16) -> 5.381 (outside)
        # Machine C x 28..32: dx = 27.6 (outside)
        "radius_m": 5,
        "result": [{"name": "Machine A", "distance_m": 2.6}],
    },
    "q2_machine_closest_to_entrance": {
        # Entrance rect x 19..22, z 29.6..30.
        # A: dx = 19-6 = 13, dz = 29.6-15 = 14.6 -> 19.55
        # B: dx = 19-7 = 12, dz = 29.6-22 = 7.6  -> sqrt(144+57.76) = 14.2042
        # C: dx = 28-22 = 6, dz = 29.6-14 = 15.6 -> sqrt(36+243.36) = 16.7141
        "result": [{"name": "Machine B", "distance_m": 14.204225}],
    },
    "q3_objects_intersecting_restricted_zone": {
        # Zone x 26..34, z 6..12, y 0..4.
        # Machine C x 28..32, z 10..14 overlaps z 10..12 (partly inside)
        # Hazmat Cabinet x 27..28.5, z 7..8.5 is fully inside
        "overlaps": ["Hazmat Cabinet", "Machine C"],
        "fully_inside": ["Hazmat Cabinet"],
    },
    "q4_objects_inside_storage_zone": {
        # Zone x 30..39, z 20..29, y 0..4.
        # Pallet Rack 1 x 31..33, z 22..24 inside; Pallet Rack 2 x 34..36, z 25..27 inside
        # Staging Cart x 29..31, z 21..23 straddles x = 30
        "fully_inside": ["Pallet Rack 1", "Pallet Rack 2"],
        "overlaps": ["Pallet Rack 1", "Pallet Rack 2", "Staging Cart"],
    },
    "q5_nearest_to_machine_a": {
        # Machine A x 3..6, z 11..15.
        # Emergency Exit: dx 2.6, dz 0 -> 2.6
        # Machine B: dx 0 (x ranges overlap), dz = 19-15 = 4 -> 4.0
        # Conveyor Belt x 10..26, z 17..18.2: dx = 4, dz = 2 -> sqrt(20) = 4.472136
        "result": [
            {"name": "Emergency Exit", "distance_m": 2.6},
            {"name": "Machine B", "distance_m": 4.0},
            {"name": "Conveyor Belt", "distance_m": 4.472136},
        ],
    },
    "relationships": {
        # Footprint distances with near_m = 3, adjacent_m = 0.3
        "adjacent_to": [["Pallet Rack 1", "Staging Cart"]],  # share the edge x = 31 for z 22..23
        "near": [
            ["Emergency Exit", "Machine A"],  # 2.6
            ["Machine C", "Hazmat Cabinet"],  # dx 0, dz = 10-8.5 = 1.5
            ["Pallet Rack 1", "Pallet Rack 2"],  # dx 1, dz 1 -> 1.414214
        ],
        "inside": [
            ["Pallet Rack 1", "Storage Zone"],
            ["Pallet Rack 2", "Storage Zone"],
            ["Hazmat Cabinet", "Restricted Zone"],
        ],
    },
    "main_pathway_touching_only": ["Conveyor Belt", "Machine A"],  # touch edges z = 17 and z = 15
}


def build() -> dict[str, object]:
    entities: list[dict[str, object]] = []
    for name, etype, lo, hi in BOXES:
        center = [round((a + b) / 2, 6) for a, b in zip(lo, hi, strict=True)]
        entities.append(
            {
                "id": uid(name),
                "world_id": WORLD_ID,
                "name": name,
                "entity_type": etype,
                "position": center,
                "rotation": [0, 0, 0, 1],
                "bounding_box": {"min": list(lo), "max": list(hi), "frame": "world"},
                "footprint": None,
                "confidence": 1.0,
                "source": "import",
                "is_obstacle": etype not in ("exit", "entrance"),
                "source_node": None,
                "metadata": {"synthetic": True},
            }
        )
    entities.append(
        {
            "id": uid("Unsurveyed Sensor"),
            "world_id": WORLD_ID,
            "name": "Unsurveyed Sensor",
            "entity_type": "sensor",
            "position": [10, 2, 10],
            "rotation": [0, 0, 0, 1],
            "bounding_box": None,
            "footprint": None,
            "confidence": None,
            "source": "import",
            "is_obstacle": False,
            "source_node": None,
            "metadata": {"synthetic": True, "note": "position known, geometry unknown"},
        }
    )
    zones = [
        {
            "id": uid(name),
            "world_id": WORLD_ID,
            "name": name,
            "kind": kind,
            "footprint": [list(p) for p in poly],
            "y_min": y0,
            "y_max": y1,
            "source": "import",
            "metadata": {"synthetic": True},
        }
        for name, kind, poly, y0, y1 in ZONES
    ]
    return {
        "synthetic": True,
        "description": (
            "SYNTHETIC DEMONSTRATION DATA. Invented factory, 40 m x 30 m, meters, Y-up, "
            "right-handed. Not a real site."
        ),
        "world": {
            "id": WORLD_ID,
            "name": "Synthetic Factory (demo)",
            "status": "ready",
            "version": 1,
            "assets": [],
            "coordinate_system": {
                "up_axis": "y",
                "handedness": "right",
                "unit": "meter",
                "unit_scale_applied": 1.0,
            },
            "capabilities": {
                "render": False,
                "metric_scale": True,
                "entities": True,
                "collision": True,
                "semantics": "full",
            },
            "metadata": {"synthetic": True},
            "created_at": "2025-01-01T00:00:00Z",
        },
        "entities": entities,
        "zones": zones,
        "expected": EXPECTED,
    }


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT}")
