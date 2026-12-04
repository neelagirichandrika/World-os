"""Ask the running API real natural-language questions and check the answers.

    uv run python -m worldos_api.live_check [--base-url http://127.0.0.1:8000] [--explain]

Needs a running API with a configured model (see DEVELOPMENT.md) and dev auth. It loads the
SYNTHETIC factory as a fresh world, asks six questions, and compares each answer with values
worked out by hand for that dataset (tests/fixtures/factory/build_factory_demo.py). It is a check
of the real model plus the real pipeline, so it can fail when the model misreads a question;
that is the point. Standard library only.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

FIXTURE = (
    Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "factory" / "factory_demo.json"
)


def call(
    base: str, method: str, path: str, body: Any = None, timeout: float = 300
) -> tuple[int, Any]:
    if not base.startswith(("http://", "https://")):
        raise ValueError("base URL must start with http:// or https://")
    req = urllib.request.Request(  # noqa: S310 - scheme checked above
        f"{base}/api/v1{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Content-Type": "application/json", "X-Dev-User": "live-check"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as err:
        return err.code, json.load(err)


def load_factory(base: str) -> str:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    _, world = call(base, "POST", "/worlds", {"name": "Live check (synthetic)"})
    wid = str(world["id"])
    for z in data["zones"]:
        call(
            base,
            "POST",
            f"/worlds/{wid}/zones",
            {k: z[k] for k in ("name", "kind", "footprint", "y_min", "y_max", "metadata")},
        )
    keys = (
        "name",
        "entity_type",
        "position",
        "rotation",
        "bounding_box",
        "is_obstacle",
        "metadata",
    )
    for e in data["entities"]:
        status, _ = call(base, "POST", f"/worlds/{wid}/entities", {k: e[k] for k in keys})
        if status != 201:
            sys.exit(f"could not create {e['name']}")
    return wid


def names(resp: dict[str, Any]) -> list[str]:
    return [i["name"] for i in (resp.get("result") or {}).get("items", [])]


Check = Callable[[dict[str, Any]], str | None]


def expect_names(expected: list[str], ordered: bool = False) -> Check:
    def check(resp: dict[str, Any]) -> str | None:
        got = names(resp)
        ok = got == expected if ordered else sorted(got) == sorted(expected)
        return None if ok else f"expected {expected}, got {got}"

    return check


def expect_distance(name: str, metres: float) -> Check:
    def check(resp: dict[str, Any]) -> str | None:
        for i in (resp.get("result") or {}).get("items", []):
            if i["name"] == name:
                d = i.get("distance_m")
                return (
                    None
                    if d is not None and abs(d - metres) < 1e-4
                    else f"{name} at {d}, expected {metres}"
                )
        return f"{name} not in result"

    return check


def expect_route_avoiding_pathway(resp: dict[str, Any]) -> str | None:
    result = resp.get("result") or {}
    route = (result.get("geometry") or {}).get("route")
    if not route or not result.get("items"):
        return "no route returned"
    # Main Pathway is the rectangle x 1..39, z 15..17: a route that avoids it never has an
    # interior point inside it. Check every sampled point of every segment.
    for (ax, _, az), (bx, _, bz) in zip(route, route[1:], strict=False):
        for k in range(101):
            x, z = ax + (bx - ax) * k / 100, az + (bz - az) * k / 100
            if 1.0 + 1e-6 < x < 39.0 - 1e-6 and 15.0 + 1e-6 < z < 17.0 - 1e-6:
                return f"route enters Main Pathway at ({x:.2f}, {z:.2f})"
    d = result["items"][0]["distance_m"]
    return None if d > 23.93 else f"route {d} m is not longer than the unrestricted 23.93 m"


QUESTIONS: list[tuple[str, str, list[Check]]] = [
    (
        "Find all machines within five meters of the emergency exit.",
        "radius_search",
        [expect_names(["Machine A"]), expect_distance("Machine A", 2.6)],
    ),
    (
        "Which machine is closest to the entrance?",
        "nearest",
        [expect_names(["Machine B"]), expect_distance("Machine B", 14.204225)],
    ),
    (
        # "inside" means entirely inside (the project's definition). Machine C only overlaps.
        "Show all objects inside the restricted zone.",
        "zone_containment",
        [expect_names(["Hazmat Cabinet"])],
    ),
    (
        # Both readings are valid and return the same objects: "overlap the zone" as zone
        # containment (overlaps mode), or as an intersection with the zone.
        "Which objects overlap the restricted zone?",
        "zone_containment|intersection",
        [expect_names(["Hazmat Cabinet", "Machine C"])],
    ),
    ("Find objects near Machine A.", "radius_search", [expect_names(["Emergency Exit"])]),
    (
        "Which objects intersect the storage zone?",
        "intersection",
        [expect_names(["Pallet Rack 1", "Pallet Rack 2", "Staging Cart"])],
    ),
    (
        (
            "Find an alternative route to the emergency exit while avoiding the main pathway, "
            + "starting from the factory entrance."
        ),
        "route",
        [expect_route_avoiding_pathway],
    ),
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else None)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--explain", action="store_true", help="also ask the model to phrase answers"
    )
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    status, health = call(base, "GET", "/health")
    if status != 200 or health.get("ai") != "ready":
        sys.exit(f"API is not ready for AI queries: {health}")
    wid = load_factory(base)
    print(f"world {wid} (SYNTHETIC factory)\n")

    failures = 0
    for question, intent, checks in QUESTIONS:
        started = time.perf_counter()
        status, resp = call(
            base, "POST", f"/worlds/{wid}/ai-query", {"question": question, "explain": args.explain}
        )
        seconds = time.perf_counter() - started
        problems: list[str] = []
        if status != 200:
            problems.append(f"HTTP {status}: {resp.get('code')} {resp.get('detail')}")
        else:
            if resp["status"] != "ok":
                problems.append(
                    f"status {resp['status']}: {resp.get('clarification') or resp.get('reason')}"
                )
            elif resp["intent"] not in intent.split("|"):
                problems.append(f"intent {resp['intent']}, expected {intent.replace('|', ' or ')}")
            else:
                problems += [p for c in checks if (p := c(resp))]
        mark = "PASS" if not problems else "FAIL"
        failures += bool(problems)
        print(f"[{mark}] {seconds:5.1f}s  {question}")
        if status == 200:
            print(f"        explanation: {resp['explanation']}")
            if resp.get("query"):
                print(f"        query: {resp['query']['query_type']}")
            if resp.get("warnings"):
                print(f"        warnings: {resp['warnings']}")
        for p in problems:
            print(f"        -> {p}")
    print(f"\n{len(QUESTIONS) - failures}/{len(QUESTIONS)} questions answered correctly")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
