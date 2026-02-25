"""
agents/reporter.py
------------------
Reporter Agent

Responsibility:
  Take state.validated_name (set by the Validator) and the full
  candidate pool, then produce the final APIResponse — either a
  rich PersonResult or a NotFoundResult.
"""

from __future__ import annotations

import logging
from typing import List

from backend.confidence import compute_confidence
from backend.models import (
    APIResponse,
    NotFoundResult,
    PersonResult,
    PipelineState,
)

logger = logging.getLogger(__name__)


class ReporterAgent:
    """
    Formats the validated name into the final structured API response.
    """

    def run(self, state: PipelineState) -> APIResponse:
        validated = state.validated_name

        state.log("[Reporter] Generating final output")

        # ── No result path ─────────────────────────────────────────────────
        if validated is None:
            state.log("[Reporter] ❌ No validated name — returning NotFoundResult")
            return APIResponse(
                success=False,
                error=NotFoundResult(
                    company       = state.query.company,
                    designation   = state.query.designation,
                    queries_tried = state.queries_used,
                    agent_log     = state.agent_log,
                ),
            )

        # ── Compute final confidence ───────────────────────────────────────
        confidence = compute_confidence(validated, state.candidates)

        # ── Collect all URLs where this name appeared ──────────────────────
        full_name_lower = validated.full_name.lower()
        all_sources: List[str] = list({
            c.source_url
            for c in state.candidates
            if c.full_name.lower() == full_name_lower
        })

        result = PersonResult(
            first_name  = validated.first_name,
            last_name   = validated.last_name,
            full_name   = validated.full_name,
            title       = state.query.designation,
            source_url  = validated.source_url,
            source_type = validated.source_type,
            confidence  = confidence,
            all_sources = all_sources,
            agent_log   = state.agent_log,
        )

        state.log(
            f"[Reporter] ✅ Final result: {result.full_name!r} "
            f"| confidence={confidence:.3f} | sources={len(all_sources)}"
        )

        return APIResponse(success=True, data=result)
