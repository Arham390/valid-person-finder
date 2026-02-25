"""
confidence.py
-------------
Computes a 0.0–1.0 confidence score for a NameCandidate.

Scoring factors (weighted sum):
  +0.35  Source credibility (LinkedIn > company site > Wikipedia > news > unknown)
  +0.25  Name appears in multiple independent sources
  +0.20  Full name appears verbatim in at least one snippet
  +0.10  Source is from the primary DuckDuckGo engine
  +0.10  Name found via structured data (JSON-LD / spaCy)
"""

from __future__ import annotations

from collections import Counter
from typing import List

from backend.models import NameCandidate, SourceType


# ---------------------------------------------------------------------------
# Source credibility weights
# ---------------------------------------------------------------------------

_SOURCE_WEIGHT: dict[SourceType, float] = {
    SourceType.LINKEDIN:   0.35,
    SourceType.COMPANY:    0.28,
    SourceType.WIKIPEDIA:  0.22,
    SourceType.CRUNCHBASE: 0.22,
    SourceType.NEWS:       0.18,
    SourceType.UNKNOWN:    0.05,
}


def _source_score(candidate: NameCandidate) -> float:
    return _SOURCE_WEIGHT.get(candidate.source_type, 0.05)


def _cross_source_score(candidate: NameCandidate, all_candidates: List[NameCandidate]) -> float:
    """Bonus if the same full name appears across multiple result URLs."""
    full = candidate.full_name.lower()
    distinct_urls = {
        c.source_url
        for c in all_candidates
        if c.full_name.lower() == full and c.source_url != candidate.source_url
    }
    # +0.25 for ≥2 independent URLs, +0.12 for 1 extra, 0 for unique
    if len(distinct_urls) >= 2:
        return 0.25
    if len(distinct_urls) == 1:
        return 0.12
    return 0.0


def _snippet_presence_score(candidate: NameCandidate) -> float:
    """Bonus if the full name appears verbatim in the snippet."""
    full = candidate.full_name.lower()
    if full in candidate.raw_text.lower():
        return 0.20
    # partial: at least the last name in context
    if candidate.last_name.lower() in candidate.raw_text.lower():
        return 0.08
    return 0.0


def _engine_score(candidate: NameCandidate) -> float:
    """Small bonus for DuckDuckGo (primary source, no API limit)."""
    return 0.10 if candidate.engine.value == "duckduckgo" else 0.05


def compute_confidence(
    candidate: NameCandidate,
    all_candidates: List[NameCandidate],
) -> float:
    """
    Return a confidence score in [0.0, 1.0] for ``candidate``
    given the full pool of ``all_candidates``.
    """
    score = (
        _source_score(candidate)
        + _cross_source_score(candidate, all_candidates)
        + _snippet_presence_score(candidate)
        + _engine_score(candidate)
    )
    return round(min(score, 1.0), 3)


def pick_best_candidate(
    candidates: List[NameCandidate],
) -> tuple[NameCandidate, float] | tuple[None, float]:
    """
    From a list of candidates, pick the one with the highest confidence score.

    Returns
    -------
    (best_candidate, confidence_score)  or  (None, 0.0) if list is empty.
    """
    if not candidates:
        return None, 0.0

    scored = [
        (c, compute_confidence(c, candidates))
        for c in candidates
    ]
    best_candidate, best_score = max(scored, key=lambda x: x[1])
    return best_candidate, best_score
