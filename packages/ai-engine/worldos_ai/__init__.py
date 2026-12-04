"""Natural language -> validated SpatialQuery, and explanations grounded in engine results.

Never computes spatial facts and never imports the spatial engine. The API runs the validated
query through the same run_query() path as POST /queries.
"""

__version__ = "0.1.0"

from .catalog import CatalogEntry, WorldCatalog, clean_text  # noqa: E402
from .explain import (  # noqa: E402
    engine_summary,
    evidence_lines,
    grounding_problems,
    model_explanation,
    standard_assumptions,
)
from .interpret import (  # noqa: E402
    SYSTEM_PROMPT,
    Interpretation,
    UnknownReference,
    build_user_message,
    interpret,
    map_aliases,
    parse_model_output,
)
from .provider import (  # noqa: E402
    LLMProvider,
    ProviderError,
    ProviderRateLimited,
    ProviderReply,
    ProviderUnavailable,
)

__all__ = [
    "SYSTEM_PROMPT",
    "CatalogEntry",
    "Interpretation",
    "LLMProvider",
    "ProviderError",
    "ProviderRateLimited",
    "ProviderReply",
    "ProviderUnavailable",
    "UnknownReference",
    "WorldCatalog",
    "build_user_message",
    "clean_text",
    "engine_summary",
    "evidence_lines",
    "grounding_problems",
    "interpret",
    "map_aliases",
    "model_explanation",
    "parse_model_output",
    "standard_assumptions",
]
