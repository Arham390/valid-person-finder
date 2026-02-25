"""
agents/crewai_pipeline.py
--------------------------
CrewAI-backed multi-agent pipeline for Valid Person Finder.

Architecture
------------
Three CrewAI Agents with distinct roles mirror the internal agents:
  • Researcher  – builds queries, fetches search results, extracts name candidates
  • Validator   – cross-validates candidates, assigns confidence scores
  • Reporter    – formats the final structured response

The actual intelligence lives in the existing pure-Python modules
(query_builder, searcher, extractor, confidence).  The CrewAI layer
provides the formal agentic framework declared by the task spec.

Usage
-----
    from backend.agents.crewai_pipeline import run_crewai_pipeline
    from backend.models import PersonQuery

    result = run_crewai_pipeline(PersonQuery(company="Facebook", designation="CEO"))
"""

from __future__ import annotations

import json
import logging
from typing import Any

from crewai import Agent, Crew, Task

from backend.models import (
    APIResponse,
    NotFoundResult,
    PersonQuery,
    PersonResult,
    PipelineState,
    SourceType,
)
from backend.query_builder import build_queries, expand_designation
from backend.searcher import search_all
from backend.extractor import extract_candidates
from backend.confidence import compute_confidence, pick_best_candidate

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Agent definitions
# ---------------------------------------------------------------------------

researcher_agent = Agent(
    role="Public Records Researcher",
    goal=(
        "Given a company name and job designation, build smart search queries "
        "and retrieve the most credible public-source snippets that reveal the "
        "full name of the person holding that role."
    ),
    backstory=(
        "You are an expert open-source intelligence analyst specialising in "
        "executive identification. You craft precise search strings, know how "
        "to expand acronyms (CEO → Chief Executive Officer), and can surface "
        "relevant information from LinkedIn indexes, Wikipedia, Crunchbase, "
        "news sites, and company pages — all without paid data access."
    ),
    verbose=True,
    allow_delegation=False,
)

validator_agent = Agent(
    role="Information Validator",
    goal=(
        "Cross-validate the extracted name candidates across multiple independent "
        "sources and assign a calibrated confidence score to the winning candidate."
    ),
    backstory=(
        "You are a meticulous fact-checker. You never trust a single source. "
        "You score each candidate by source credibility and how many independent "
        "URLs corroborate the name, then elect the most trustworthy answer."
    ),
    verbose=True,
    allow_delegation=False,
)

reporter_agent = Agent(
    role="Structured Report Writer",
    goal=(
        "Format the validated result into a clean structured JSON response "
        "containing first name, last name, title, source URL, and confidence score. "
        "Handle the no-result case gracefully."
    ),
    backstory=(
        "You are a precise technical writer who transforms messy intelligence "
        "into well-formed, machine-readable outputs. You never omit required "
        "fields and always flag low-confidence results with appropriate warnings."
    ),
    verbose=True,
    allow_delegation=False,
)


# ---------------------------------------------------------------------------
# Shared state container (passed through task callbacks)
# ---------------------------------------------------------------------------

class _SharedState:
    """Mutable container threaded through the three CrewAI tasks."""
    def __init__(self, query: PersonQuery):
        self.pipeline_state = PipelineState(query=query)
        self.api_response: APIResponse | None = None


# ---------------------------------------------------------------------------
# Task factory helpers
# ---------------------------------------------------------------------------

def _make_researcher_task(shared: _SharedState) -> Task:
    """Build the Researcher task with a callback that runs the real logic."""

    def _execute(_output: Any) -> str:
        state = shared.pipeline_state
        company     = state.query.company
        designation = state.query.designation
        full_title  = expand_designation(designation)

        state.log(f"[CrewAI Researcher] Searching: {company!r} + {designation!r}")
        state.log(f"[CrewAI Researcher] Expanded title: {full_title!r}")

        for attempt in range(1, 3):          # up to 2 attempts
            state.attempts = attempt
            if attempt == 1:
                queries = build_queries(company, designation)
            else:
                queries = [
                    f"{company} {full_title}",
                    f"{company} {designation} who is",
                    f"{company} leadership team {full_title}",
                ]
                state.log(f"[CrewAI Researcher] Retrying with broader queries: {queries}")

            state.queries_used.extend(queries)
            state.log(f"[CrewAI Researcher] Queries: {queries}")

            raw_results = search_all(queries, max_results_per_query=5)
            state.raw_snippets = [
                {"title": r.title, "snippet": r.snippet,
                 "url": r.url, "source": r.source}
                for r in raw_results
            ]
            state.log(f"[CrewAI Researcher] Got {len(raw_results)} results")

            candidates = extract_candidates(
                raw_results,
                designation=designation,
                fetch_pages=(attempt == 1),
            )
            state.candidates = candidates
            state.log(f"[CrewAI Researcher] Extracted {len(candidates)} candidates")

            if candidates:
                break
            state.log(f"[CrewAI Researcher] No candidates on attempt {attempt}, retrying…")

        return json.dumps([c.model_dump() for c in state.candidates], default=str)

    return Task(
        description=(
            f"Search public sources to find who holds the role of "
            f"{shared.pipeline_state.query.designation!r} at "
            f"{shared.pipeline_state.query.company!r}. "
            "Build smart query variations, fetch results from DuckDuckGo and Brave, "
            "and extract all name candidates using regex, spaCy NER, and BeautifulSoup."
        ),
        expected_output=(
            "A JSON array of name candidates, each with first_name, last_name, "
            "source_url, source_type, and the snippet they were extracted from."
        ),
        agent=researcher_agent,
        callback=_execute,
    )


def _make_validator_task(shared: _SharedState) -> Task:
    """Build the Validator task with a callback that runs scoring logic."""

    def _execute(_output: Any) -> str:
        from collections import Counter
        state = shared.pipeline_state
        candidates = state.candidates

        if not candidates:
            state.log("[CrewAI Validator] No candidates — skipping")
            return "No candidates to validate."

        state.log(f"[CrewAI Validator] Validating {len(candidates)} candidates")

        name_counts = Counter(c.full_name.lower() for c in candidates)
        top_name, freq = name_counts.most_common(1)[0]
        state.log(f"[CrewAI Validator] Most frequent: {top_name!r} (×{freq})")

        scored = sorted(
            [(c, compute_confidence(c, candidates)) for c in candidates],
            key=lambda x: x[1],
            reverse=True,
        )
        for c, score in scored[:5]:
            state.log(
                f"[CrewAI Validator]   {c.full_name!r} | {c.source_type.value} "
                f"| conf={score:.3f}"
            )

        best, best_score = scored[0]
        state.validated_name = best
        state.log(
            f"[CrewAI Validator] ✅ Elected: {best.full_name!r} "
            f"(confidence={best_score:.3f})"
        )
        return f"Validated: {best.full_name} | confidence={best_score:.3f}"

    return Task(
        description=(
            "Score and cross-validate the extracted name candidates. "
            "Assign confidence scores based on source credibility (LinkedIn > company > "
            "Wikipedia > news), cross-source corroboration, and snippet verbatim presence. "
            "Elect the highest-confidence name as the validated result."
        ),
        expected_output=(
            "The elected person's full name and their confidence score (0.0–1.0), "
            "with a brief explanation of why this candidate was chosen."
        ),
        agent=validator_agent,
        callback=_execute,
    )


def _make_reporter_task(shared: _SharedState) -> Task:
    """Build the Reporter task with a callback that assembles APIResponse."""

    def _execute(_output: Any) -> str:
        state  = shared.pipeline_state
        validated = state.validated_name
        state.log("[CrewAI Reporter] Generating final output")

        if validated is None:
            state.log("[CrewAI Reporter] ❌ No result")
            shared.api_response = APIResponse(
                success=False,
                error=NotFoundResult(
                    company       = state.query.company,
                    designation   = state.query.designation,
                    queries_tried = state.queries_used,
                    agent_log     = state.agent_log,
                ),
            )
            return "No person found."

        confidence = compute_confidence(validated, state.candidates)
        full_name_lower = validated.full_name.lower()
        all_sources = list({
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
            f"[CrewAI Reporter] ✅ {result.full_name!r} "
            f"| conf={confidence:.3f} | sources={len(all_sources)}"
        )
        shared.api_response = APIResponse(success=True, data=result)
        return result.model_dump_json()

    return Task(
        description=(
            "Take the validated name candidate and format a structured API response. "
            "Include first_name, last_name, full_name, current title, source_url, "
            "source_type, confidence score, and all corroborating URLs. "
            "If no candidate was validated, return a descriptive not-found response."
        ),
        expected_output=(
            "A complete JSON object matching the PersonResult or NotFoundResult schema."
        ),
        agent=reporter_agent,
        callback=_execute,
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run_crewai_pipeline(query: PersonQuery) -> APIResponse:
    """
    Run the full CrewAI multi-agent pipeline for a given query.

    Agents
    ------
    1. ResearcherAgent  – searches and extracts name candidates
    2. ValidatorAgent   – scores and cross-validates, elects best candidate
    3. ReporterAgent    – formats the final APIResponse

    Returns
    -------
    APIResponse  (success=True / PersonResult  OR  success=False / NotFoundResult)
    """
    logger.info(
        "[CrewAI] Pipeline start: company=%r designation=%r",
        query.company, query.designation,
    )

    shared = _SharedState(query)

    researcher_task = _make_researcher_task(shared)
    validator_task  = _make_validator_task(shared)
    reporter_task   = _make_reporter_task(shared)

    crew = Crew(
        agents=[researcher_agent, validator_agent, reporter_agent],
        tasks=[researcher_task, validator_task, reporter_task],
        verbose=True,
    )

    crew.kickoff()

    if shared.api_response is None:
        # Fallback: should never reach here
        return APIResponse(
            success=False,
            error=NotFoundResult(
                company       = query.company,
                designation   = query.designation,
                agent_log     = shared.pipeline_state.agent_log,
            ),
        )

    logger.info(
        "[CrewAI] Pipeline complete: success=%s name=%r",
        shared.api_response.success,
        shared.api_response.data.full_name if shared.api_response.data else None,
    )
    return shared.api_response
