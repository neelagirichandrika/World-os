"""Deterministic what-if simulation on world snapshots, built on the spatial engine.

See docs/SIMULATION.md. Does not import the AI engine or the API.
"""

__version__ = "0.1.0"

from .simulate import (  # noqa: E402
    EXIT_TYPE,
    MAX_EXITS,
    MAX_SUBJECTS,
    SUBJECT_TYPES,
    replay,
    run,
)

__all__ = ["EXIT_TYPE", "MAX_EXITS", "MAX_SUBJECTS", "SUBJECT_TYPES", "replay", "run"]
