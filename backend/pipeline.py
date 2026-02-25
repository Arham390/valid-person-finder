"""
pipeline.py
-----------
Orchestrates the Valid Person Finder agent pipeline.

If CrewAI is installed AND a valid LLM API key is configured
(OPENAI_API_KEY or equivalent), the pipeline runs through the
formal CrewAI multi-agent framework (Researcher → Validator → Reporter
as crewai.Agent instances inside a crewai.Crew).

Otherwise it transparently falls back to the equivalent pure-Python
agents so the app still works without a paid LLM key.

Usage
-----
    from backend.pipeline import run_pipeline
    from backend.models import PersonQuery

    result = run_pipeline(PersonQuery(company="Facebook", designation="CEO"))
    if result.success:
        print(result.data.full_name)   # "Mark Zuckerberg"
"""

from __future__ import annotations

import logging
import os

from backend.models import APIResponse, PersonQuery, PipelineState

logger = logging.getLogger(__name__)


def _crewai_available() -> bool:
    """
    Return True only if:
      1. crewai is installed, AND
      2. an LLM API key is set (CrewAI requires one to execute tasks).
    """
    try:
        import crewai  # noqa: F401
    except ImportError:
        return False

    # CrewAI uses OpenAI by default; also support Anthropic / Google keys
    for env_var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY"):
        if os.getenv(env_var, "").strip():
            return True

    return False


def run_pipeline(query: PersonQuery) -> APIResponse:
    """
    Execute the full person-finding pipeline for a given query.

    Routing
    -------
    • CrewAI installed + LLM key set  → run_crewai_pipeline()
      (3 formal crewai.Agent objects in a crewai.Crew)

    • Otherwise  → pure-Python fallback
      ResearcherAgent → ValidatorAgent → ReporterAgent
      (identical logic, no external LLM requirement)

    Returns
    -------
    APIResponse with success=True / PersonResult  OR  success=False / NotFoundResult
    """
    logger.info(
        "Pipeline start – company=%r  designation=%r", query.company, query.designation
    )

    if _crewai_available():
        logger.info("Using CrewAI multi-agent framework")
        try:
            from backend.agents.crewai_pipeline import run_crewai_pipeline
            response = run_crewai_pipeline(query)
        except Exception as exc:
            logger.warning("CrewAI pipeline failed (%s) — falling back to Python agents", exc)
            response = _run_python_pipeline(query)
    else:
        logger.info(
            "CrewAI not available or no LLM API key set — "
            "using pure-Python agents (set OPENAI_API_KEY to enable CrewAI)"
        )
        response = _run_python_pipeline(query)

    logger.info(
        "Pipeline complete – success=%s  name=%r  confidence=%s",
        response.success,
        response.data.full_name if response.data else None,
        response.data.confidence if response.data else None,
    )
    return response


# ---------------------------------------------------------------------------
# Pure-Python fallback (no external framework or LLM dependency)
# ---------------------------------------------------------------------------

def _run_python_pipeline(query: PersonQuery) -> APIResponse:
    """
    Fallback pipeline using the native Python agent classes.
    Mirrors the CrewAI pipeline exactly in logic.
    """
    from backend.agents.researcher import ResearcherAgent
    from backend.agents.reporter   import ReporterAgent
    from backend.agents.validator  import ValidatorAgent

    state = PipelineState(query=query)

    state = ResearcherAgent().run(state)
    state = ValidatorAgent().run(state)
    return ReporterAgent().run(state)
