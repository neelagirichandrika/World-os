"""Scripted LLM provider for automated tests only. CI never calls a real model.

It lives in tests/ (not in a package) on purpose: production code cannot import it, so it can
never stand in for a real integration.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from worldos_ai import ProviderReply

Reply = str | Exception
Handler = Callable[["Call"], Reply]


@dataclass
class Call:
    system: str
    user: str
    json_mode: bool
    max_tokens: int
    index: int  # 0-based position among all calls

    @property
    def question(self) -> str:
        m = re.search(r"QUESTION \(data\):\n(\".*\")", self.user)
        return json.loads(m.group(1)) if m else ""

    @property
    def world(self) -> dict[str, Any]:
        m = re.search(r"WORLD \(data\):\n(\{.*\})\n\nQUESTION", self.user, re.DOTALL)
        data: dict[str, Any] = json.loads(m.group(1)) if m else {}
        return data

    def ref(self, name: str) -> str:
        """Catalog alias (e3, z1) of the object or zone with this name."""
        for item in (*self.world.get("objects", []), *self.world.get("zones", [])):
            if item["name"] == name:
                return str(item["ref"])
        raise AssertionError(f"{name!r} is not in the WORLD block the model was shown")


class FakeProvider:
    """Replies come from a list (used in order) or a handler called for every request."""

    name = "fake"
    model = "fake-1"

    def __init__(self, replies: list[Reply] | Handler) -> None:
        self._replies = replies
        self.calls: list[Call] = []

    def complete(
        self, *, system: str, user: str, json_mode: bool, max_tokens: int
    ) -> ProviderReply:
        call = Call(system, user, json_mode, max_tokens, len(self.calls))
        self.calls.append(call)
        if callable(self._replies):
            reply = self._replies(call)
        else:
            if call.index >= len(self._replies):
                raise AssertionError(f"unexpected extra model call #{call.index + 1}")
            reply = self._replies[call.index]
        if isinstance(reply, Exception):
            raise reply
        return ProviderReply(text=reply, model=self.model, prompt_tokens=10, completion_tokens=5)


@dataclass
class Script:
    """question text -> function(call) building the JSON the model would return.
    Explanation requests (json_mode False) use `explain_text` if set."""

    by_question: dict[str, Callable[[Call], dict[str, Any] | str]] = field(default_factory=dict)
    explain_text: str | None = None

    def __call__(self, call: Call) -> Reply:
        if not call.json_mode:
            if self.explain_text is None:
                raise AssertionError("explanation requested but no explain_text scripted")
            return self.explain_text
        build = self.by_question.get(call.question)
        if build is None:
            raise AssertionError(f"no scripted reply for question {call.question!r}")
        out = build(call)
        return out if isinstance(out, str) else json.dumps(out)


def ref(kind: str, value: str) -> dict[str, str]:
    return {"kind": kind, "value": value}


def q_within(anchor: dict[str, str], metres: float, target: str | None = None) -> dict[str, Any]:
    return {
        "action": "query",
        "query": {
            "query_type": "find_within_distance",
            "target_entity": ref("entity_type", target) if target else None,
            "spatial_constraints": [
                {"kind": "within_distance", "of": anchor, "distance_m": metres}
            ],
        },
        "assumptions": [],
    }


def q_nearest(anchor: dict[str, str], target: str | None = None, n: int = 1) -> dict[str, Any]:
    return {
        "action": "query",
        "query": {
            "query_type": "find_nearest",
            "target_entity": ref("entity_type", target) if target else None,
            "spatial_constraints": [{"kind": "nearest_to", "of": anchor}],
            "filters": {"max_results": n},
        },
        "assumptions": [],
    }


def q_zone(zone: dict[str, str], mode: str = "overlaps") -> dict[str, Any]:
    return {
        "action": "query",
        "query": {
            "query_type": "objects_in_zone",
            "target_entity": None,
            "spatial_constraints": [{"kind": "inside_zone", "zone": zone, "mode": mode}],
        },
        "assumptions": [],
    }


def q_intersect(anchor: dict[str, str]) -> dict[str, Any]:
    return {
        "action": "query",
        "query": {
            "query_type": "intersections",
            "target_entity": None,
            "spatial_constraints": [{"kind": "intersects_with", "of": anchor}],
        },
        "assumptions": [],
    }


def q_route(
    origin: dict[str, str], dest: dict[str, str], avoid: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    return {
        "action": "query",
        "query": {
            "query_type": "route",
            "target_entity": None,
            "spatial_constraints": [
                {
                    "kind": "route_between",
                    "origin": origin,
                    "destination": dest,
                    "agent_radius_m": 0.4,
                    "avoid": avoid or [],
                }
            ],
        },
        "assumptions": [],
    }
