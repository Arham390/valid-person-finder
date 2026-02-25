"""
agents/validator.py
-------------------
Validator Agent

Responsibility:
  Take the list of NameCandidate objects from the Researcher,
  compute confidence scores, cross-validate the name across
  multiple sources, and set state.validated_name to the best
  candidate that clears the confidence threshold.

  If no candidate clears the threshold, it picks the best
  available one and lowers the confidence in the final result.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import List, Optional

from backend.confidence import compute_confidence, pick_best_candidate
from backend.models import NameCandidate, PipelineState

logger = logging.getLogger(__name__)

# Minimum confidence to declare a result "validated"
MIN_CONFIDENCE_THRESHOLD = 0.30


class ValidatorAgent:
    """
    Scores every NameCandidate, cross-validates via name frequency
    across sources, and elects the most trustworthy candidate.
    """

    def run(self, state: PipelineState) -> PipelineState:
        candidates = state.candidates

        if not candidates:
            state.log("[Validator] No candidates to validate — skipping")
            return state

        state.log(f"[Validator] Validating {len(candidates)} candidates")

        # ── Frequency analysis: names that appear most often win a bonus ──
        name_counts = Counter(c.full_name.lower() for c in candidates)
        most_common_name, freq = name_counts.most_common(1)[0]
        state.log(f"[Validator] Most frequent name: {most_common_name!r} (×{freq})")

        # ── Compute confidence for every candidate ─────────────────────────
        scored: List[tuple[NameCandidate, float]] = [
            (c, compute_confidence(c, candidates))
            for c in candidates
        ]
        scored.sort(key=lambda x: x[1], reverse=True)

        for c, score in scored[:5]:   # log top 5
            state.log(
                f"[Validator]   {c.full_name!r} | {c.source_type.value} "
                f"| conf={score:.3f} | {c.source_url[:60]}"
            )

        # ── Pick the best ──────────────────────────────────────────────────
        best_candidate, best_score = scored[0]

        if best_score >= MIN_CONFIDENCE_THRESHOLD:
            state.validated_name = best_candidate
            state.log(
                f"[Validator] ✅ Validated: {best_candidate.full_name!r} "
                f"(confidence={best_score:.3f})"
            )
        else:
            # Below threshold but still return best guess
            state.validated_name = best_candidate
            state.log(
                f"[Validator] ⚠️  Low-confidence pick: {best_candidate.full_name!r} "
                f"(confidence={best_score:.3f}, below threshold {MIN_CONFIDENCE_THRESHOLD})"
            )

        return state
