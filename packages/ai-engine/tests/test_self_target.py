"""A query whose target is its own anchor always answers "nothing" and would read as a finding.
Found with a real model on "find objects near Machine A"; rejected here with feedback."""

import json
from uuid import UUID, uuid4

import pytest
from fake_llm import FakeProvider, q_nearest, q_within, ref
from worldos_ai import WorldCatalog, interpret
from worldos_contracts import SpatialEntity

WORLD = UUID("00000000-0000-4000-8000-0000000000aa")


def _entity(name: str, entity_type: str) -> SpatialEntity:
    return SpatialEntity(
        id=uuid4(),
        world_id=WORLD,
        name=name,
        entity_type=entity_type,
        position=(1, 1, 1),
        bounding_box={"min": (0, 0, 0), "max": (2, 2, 2)},  # type: ignore[arg-type]
        source="user",
    )


@pytest.fixture
def world() -> WorldCatalog:
    ents = [
        _entity("Emergency Exit", "exit"),
        _entity("Machine A", "machine"),
        _entity("Machine B", "machine"),
    ]
    return WorldCatalog.build(WORLD, ents, [])


def _alias(catalog: WorldCatalog, name: str) -> str:
    return next(e.alias for e in catalog.entities if e.name == name)


def test_target_equal_to_anchor_is_rejected_then_corrected(world: WorldCatalog):
    a = _alias(world, "Machine A")
    wrong = q_within(ref("entity_id", a), 3)
    wrong["query"]["target_entity"] = ref("entity_id", a)
    right = q_within(ref("entity_id", a), 3)
    provider = FakeProvider([json.dumps(wrong), json.dumps(right)])
    out = interpret("find objects near Machine A", world, provider)
    assert out.status == "query" and out.attempts == 2 and out.query is not None
    assert out.query.target_entity is None
    feedback = provider.calls[1].user
    assert "never the object the search starts from" in feedback and a in feedback


def test_repeating_the_mistake_is_not_executed(world: WorldCatalog):
    a = _alias(world, "Machine A")
    wrong = q_nearest(ref("entity_id", a))
    wrong["query"]["target_entity"] = ref("entity_id", a)
    bad = json.dumps(wrong)
    out = interpret("closest to Machine A", world, FakeProvider([bad, bad]))
    assert out.status == "unsupported" and out.query is None


def test_a_different_object_as_target_is_allowed(world: WorldCatalog):
    exit_alias = _alias(world, "Emergency Exit")
    b = _alias(world, "Machine B")
    ok = q_within(ref("entity_id", exit_alias), 5)
    ok["query"]["target_entity"] = ref("entity_id", b)  # "is Machine B within 5 m of the exit?"
    out = interpret("is machine b near the exit", world, FakeProvider([json.dumps(ok)]))
    assert out.status == "query" and out.attempts == 1


@pytest.mark.parametrize("target", [None, ref("entity_type", "machine")])
def test_type_or_no_target_is_unaffected(world: WorldCatalog, target: dict[str, str] | None):
    a = _alias(world, "Machine A")
    q = q_within(ref("entity_id", a), 3)
    q["query"]["target_entity"] = target
    assert interpret("question", world, FakeProvider([json.dumps(q)])).status == "query"
