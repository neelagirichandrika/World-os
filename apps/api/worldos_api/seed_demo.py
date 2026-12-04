"""Load the SYNTHETIC factory demo into a running API through its public endpoints.

    uv run python -m worldos_api.seed_demo [--base-url http://127.0.0.1:8000] [--user dev-user]

Uses only the standard library. The server assigns ids, `source=user` and `confidence=1.0`
(see docs/API_CONTRACT.md), so ids differ from the fixture file. The API must run with
WORLDOS_AUTH_MODE=dev.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

FIXTURE = (
    Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "factory" / "factory_demo.json"
)
ENTITY_FIELDS = (
    "name",
    "entity_type",
    "position",
    "rotation",
    "bounding_box",
    "is_obstacle",
    "metadata",
)
ZONE_FIELDS = ("name", "kind", "footprint", "y_min", "y_max", "metadata")


def _post(url: str, body: dict[str, Any], user: str) -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        raise ValueError("base URL must start with http:// or https://")
    req = urllib.request.Request(  # noqa: S310 - scheme checked above
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "X-Dev-User": user},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
            result: dict[str, Any] = json.load(resp)
            return result
    except urllib.error.HTTPError as err:
        sys.exit(f"{err.code} from {url}: {err.read().decode()[:500]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else None)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--user", default="dev-user")
    parser.add_argument("--fixture", type=Path, default=FIXTURE)
    args = parser.parse_args()

    data = json.loads(args.fixture.read_text(encoding="utf-8"))
    api = f"{args.base_url.rstrip('/')}/api/v1"
    world = _post(
        f"{api}/worlds", {"name": data["world"]["name"], "metadata": {"synthetic": True}}, args.user
    )
    wid = world["id"]
    for z in data["zones"]:
        _post(f"{api}/worlds/{wid}/zones", {k: z[k] for k in ZONE_FIELDS}, args.user)
    for e in data["entities"]:
        _post(f"{api}/worlds/{wid}/entities", {k: e[k] for k in ENTITY_FIELDS}, args.user)
    print(
        f"created SYNTHETIC world {wid} with {len(data['entities'])} entities, "
        f"{len(data['zones'])} zones"
    )
    print(f"try: GET {api}/worlds/{wid}/entities")


if __name__ == "__main__":
    main()
