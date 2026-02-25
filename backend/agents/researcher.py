"""
agents/researcher.py
--------------------
Researcher Agent

Responsibility:
  Build search queries from the user's input, run them against
  all available search engines, and populate PipelineState with
  raw snippets and initial name candidates.

  If the first round of results yields no candidates, the agent
  automatically refines queries (removes quotes, broadens terms)
  and retries — up to MAX_ATTEMPTS times.
"""

from __future__ import annotations

import logging
from typing import List

from backend.models import PipelineState
from backend.query_builder import build_queries, expand_designation
from backend.searcher import search_all, SearchResult
from backend.extractor import extract_candidates

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2   # initial + 1 refinement retry


class ResearcherAgent:
    """
    Autonomously searches for a person matching the query's
    company + designation, retrying with refined queries when
    initial results are weak.
    """

    def run(self, state: PipelineState) -> PipelineState:
        company     = state.query.company
        designation = state.query.designation
        full_title  = expand_designation(designation)

        state.log(f"[Researcher] Starting search for: {company!r} + {designation!r}")
        state.log(f"[Researcher] Expanded title: {full_title!r}")

        for attempt in range(1, MAX_ATTEMPTS + 1):
            state.attempts = attempt

            if attempt == 1:
                queries = build_queries(company, designation)
            else:
                # Refinement: drop quotes, add broader terms
                queries = self._refined_queries(company, designation, full_title)
                state.log(f"[Researcher] Attempt {attempt}: refining queries — {queries}")

            state.queries_used.extend(queries)
            state.log(f"[Researcher] Queries: {queries}")

            raw_results: List[SearchResult] = search_all(
                queries, max_results_per_query=5
            )

            # Store raw snippets as plain dicts for the pipeline state
            state.raw_snippets = [
                {
                    "title":   r.title,
                    "snippet": r.snippet,
                    "url":     r.url,
                    "source":  r.source,
                }
                for r in raw_results
            ]

            state.log(f"[Researcher] Retrieved {len(raw_results)} raw results")

            # Extract name candidates from snippets + pages
            candidates = extract_candidates(
                raw_results,
                designation=designation,
                fetch_pages=(attempt == 1) and state.query.fetch_pages,
            )

            state.candidates = candidates
            state.log(f"[Researcher] Extracted {len(candidates)} candidate names")

            if candidates:
                state.log("[Researcher] Candidates found — handing off to Validator")
                break
            else:
                state.log(f"[Researcher] No candidates on attempt {attempt}, retrying…")

        if not state.candidates:
            state.log("[Researcher] Exhausted all attempts with no candidates found")

        return state

    # ------------------------------------------------------------------ #

    @staticmethod
    def _refined_queries(company: str, designation: str, full_title: str) -> List[str]:
        """Broader fallback queries without strict quoting."""
        return [
            f"{company} {full_title}",
            f"{company} {designation} who is",
            f"{company} leadership team {full_title}",
        ]
