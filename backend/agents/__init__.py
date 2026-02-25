"""
agents/__init__.py
Exposes the three agents for easy import.
"""
from backend.agents.researcher import ResearcherAgent
from backend.agents.validator  import ValidatorAgent
from backend.agents.reporter   import ReporterAgent

__all__ = ["ResearcherAgent", "ValidatorAgent", "ReporterAgent"]
