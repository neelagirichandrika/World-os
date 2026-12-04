"""POST /worlds/{id}/ai-query: question -> validated SpatialQuery -> run_query() -> grounded answer.

The model never touches the engine. Its reply is validated by worldos_ai.interpret, references
are mapped to ids of this world only, and execution goes through WorldService.run_query, the
same function behind POST /queries (auth, capability checks, limits included).
"""

import logging
from uuid import UUID, uuid4

from worldos_ai import (
    LLMProvider,
    ProviderError,
    ProviderRateLimited,
    WorldCatalog,
    engine_summary,
    evidence_lines,
    interpret,
    model_explanation,
    standard_assumptions,
)
from worldos_contracts import AiQueryRequest, AiQueryResponse, Candidate, QueryResult, SpatialQuery
from worldos_contracts.api import AiIntent
from worldos_spatial import (
    AmbiguousReference,
    InvalidGeometry,
    InvalidQuery,
    InvalidRadius,
    LimitExceeded,
    MissingGeometry,
    ReferenceNotFound,
)

from worldos_api.auth import User
from worldos_api.config import Settings
from worldos_api.errors import ProblemError
from worldos_api.ratelimit import SlidingWindowLimiter
from worldos_api.services import WorldService

log = logging.getLogger("worldos.api.ai")

INTENTS: dict[str, AiIntent] = {
    "find_within_distance": "radius_search",
    "find_nearest": "nearest",
    "distance": "distance",
    "objects_in_zone": "zone_containment",
    "intersections": "intersection",
    "route": "route",
    "obstacles_on_route": "obstacles_on_route",
}
_UNSUPPORTED_EXPLANATION = "I can't answer that with the available spatial operations."


class AiQueryService:
    def __init__(
        self, worlds: WorldService, provider: LLMProvider | None, settings: Settings
    ) -> None:
        self.worlds = worlds
        self.provider = provider
        self.limiter = SlidingWindowLimiter(settings.ai_query_rate_per_minute)

    @property
    def configured(self) -> bool:
        return self.provider is not None

    def ask(self, world_id: UUID, body: AiQueryRequest, user: User) -> AiQueryResponse:
        world = self.worlds.get_world(world_id, user)  # 404 for unknown or foreign worlds
        if user.anonymous:
            # The public demo never spends language-model calls.
            raise ProblemError(
                403,
                "forbidden",
                "AI questions are not available in the public demo; use the quick queries",
            )
        retry = self.limiter.check(user.sub)
        if retry is not None:
            raise ProblemError(
                429,
                "rate_limited",
                f"at most {self.limiter.limit} AI questions per minute",
                headers={"Retry-After": str(retry)},
            )
        if self.provider is None:
            raise ProblemError(
                503,
                "llm_not_configured",
                "No language model is configured on this server. Set WORLDOS_LLM_PROVIDER, "
                "WORLDOS_LLM_BASE_URL and WORLDOS_LLM_MODEL (see DEVELOPMENT.md).",
                title="AI not configured",
            )
        # Fail before spending a model call when the query could not run anyway.
        if world.status == "processing":
            raise ProblemError(409, "world_not_ready", "world is still processing")
        if not world.capabilities.metric_scale:
            raise ProblemError(
                409, "capability_missing", "this world has no calibrated metric coordinates"
            )

        query_id = uuid4()
        catalog = WorldCatalog.build(
            world.id,
            self.worlds.repo.all_entities(world.id),
            self.worlds.repo.all_zones(world.id),
        )
        try:
            interp = interpret(body.question, catalog, self.provider)
        except ProviderRateLimited as exc:
            headers = {"Retry-After": str(exc.retry_after_s)} if exc.retry_after_s else {}
            raise ProblemError(
                503,
                "llm_rate_limited",
                "The language model provider is rate limiting requests; try again shortly.",
                headers=headers,
            ) from exc
        except ProviderError as exc:
            log.warning("ai-query %s: provider failure: %s", query_id, exc)
            raise ProblemError(
                502,
                "llm_unavailable",
                "The language model provider did not return a usable answer.",
                title="AI unavailable",
            ) from exc

        model = f"{self.provider.name}:{interp.model}"
        base = {
            "query_id": query_id,
            "world_id": world.id,
            "question": body.question,
            "model": model,
        }
        warnings: list[str] = []
        if interp.attempts > 1:
            warnings.append(
                f"The model's first reply failed validation; attempt {interp.attempts} was used."
            )
        if catalog.truncated:
            warnings.append(
                f"The model saw {len(catalog.entities)} of {catalog.total_entities} objects by "
                "name; others can only be reached by type."
            )

        if interp.status == "clarify":
            self._log(query_id, world.id, user, "needs_clarification", "clarification", interp)
            return AiQueryResponse(
                **base,
                status="needs_clarification",
                intent="clarification",
                clarification=interp.clarification,
                explanation=interp.clarification or "More detail is needed.",
                warnings=warnings,
            )
        if interp.status == "unsupported" or interp.query is None:
            self._log(query_id, world.id, user, "unsupported", "unsupported", interp)
            return AiQueryResponse(
                **base,
                status="unsupported",
                intent="unsupported",
                reason=interp.reason,
                explanation=interp.reason or _UNSUPPORTED_EXPLANATION,
                warnings=warnings,
            )

        query = interp.query
        intent = INTENTS[query.query_type]
        try:
            result = self.worlds.run_query(world_id, query, user)
        except AmbiguousReference as exc:
            text = (
                f"Several objects match {exc.value!r}: "
                + ", ".join(c.name for c in exc.candidates[:8])
                + ". Which one do you mean?"
            )
            return self._clarify(base, query, intent, text, list(exc.candidates), warnings)
        except ReferenceNotFound as exc:
            text = (
                f"No {exc.kind} named {exc.value!r} exists in this world. Which object do you mean?"
            )
            return self._clarify(base, query, intent, text, [], warnings)
        except (
            MissingGeometry,
            InvalidQuery,
            InvalidRadius,
            LimitExceeded,
            InvalidGeometry,
        ) as exc:
            reason = f"The spatial engine cannot run this query: {exc}"
            self._log(query_id, world.id, user, "unsupported", intent, interp)
            return AiQueryResponse(
                **base,
                status="unsupported",
                intent=intent,
                query=query,
                reason=reason,
                explanation=reason,
                warnings=warnings,
            )

        response = self._answer(
            base, body, query, intent, result, catalog, interp.assumptions, warnings
        )
        self._log(query_id, world.id, user, "ok", intent, interp)
        return response

    # ------------------------------------------------------------------ helpers
    def _answer(
        self,
        base: dict[str, object],
        body: AiQueryRequest,
        query: SpatialQuery,
        intent: AiIntent,
        result: QueryResult,
        catalog: WorldCatalog,
        model_assumptions: tuple[str, ...],
        warnings: list[str],
    ) -> AiQueryResponse:
        summary = engine_summary(result, catalog)
        explanation, source = summary, "engine_summary"
        if body.explain and self.provider is not None:
            try:
                text, problems = model_explanation(
                    body.question, result, summary, catalog, self.provider
                )
                if text is not None:
                    explanation, source = text, "model_checked"
                else:
                    warnings.append(
                        "The model's explanation was rejected by the grounding check ("
                        + "; ".join(problems[:3])
                        + "); the engine summary is shown instead."
                    )
            except ProviderError:
                warnings.append(
                    "The model could not phrase an explanation; the engine summary is shown."
                )
        return AiQueryResponse.model_validate(
            {
                **base,
                "status": "ok",
                "intent": intent,
                "query": query,
                "result": result,
                "matched_entity_ids": [i.entity_id for i in result.items],
                "evidence": evidence_lines(result),
                "explanation": explanation,
                "explanation_source": source,
                "assumptions": standard_assumptions(result)
                + [f"Interpretation: {a}" for a in model_assumptions],
                "warnings": [*result.warnings, *warnings],
            }
        )

    @staticmethod
    def _clarify(
        base: dict[str, object],
        query: SpatialQuery,
        intent: AiIntent,
        text: str,
        candidates: list[Candidate],
        warnings: list[str],
    ) -> AiQueryResponse:
        return AiQueryResponse.model_validate(
            {
                **base,
                "status": "needs_clarification",
                "intent": "clarification",
                "query": query,
                "clarification": text,
                "candidates": candidates,
                "explanation": text,
                "warnings": [*warnings, f"Interpreted as a {intent.replace('_', ' ')} query."],
            }
        )

    @staticmethod
    def _log(
        query_id: UUID, world_id: UUID, user: User, status: str, intent: str, interp: object
    ) -> None:
        # The question text is user data and is not logged.
        attempts = getattr(interp, "attempts", 0)
        tokens = (getattr(interp, "prompt_tokens", 0), getattr(interp, "completion_tokens", 0))
        log.info(
            "ai-query %s world=%s user=%s status=%s intent=%s attempts=%s tokens=%s/%s",
            query_id,
            world_id,
            user.sub,
            status,
            intent,
            attempts,
            *tokens,
        )
