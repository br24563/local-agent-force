"""Builds the CrewAI Agent roster for the Local Workspace app.

All the actual domain/role/keyword data lives in roster_data.py (which has
no crewai dependency, so it's independently testable). This module's only
job is turning that data into real Agent objects — no agents make any LLM
calls at import time, they're all just configured and dormant until
main.py selects and runs a subset of them per request.
"""
from dataclasses import dataclass, field
from typing import List, Set

from crewai import Agent

from roster_data import ROSTER_CATEGORIES, extract_keywords


@dataclass
class RosterEntry:
    """Pairs a CrewAI Agent with the keywords that should trigger it, so the
    router in main.py doesn't have to reverse-engineer intent from role text."""
    agent: Agent
    keywords: Set[str] = field(default_factory=set)


def get_mega_roster(planner_llm, editor_llm) -> List[RosterEntry]:
    """
    Returns the full roster of hyper-specialized local AI agents, each paired
    with routing keywords. All agents share your low-overhead Ollama
    endpoints and remain dormant (no LLM calls made here) until selected by
    the router in main.py.
    """
    llms = {"planner": planner_llm, "editor": editor_llm}
    roster: List[RosterEntry] = []

    for category in ROSTER_CATEGORIES:
        llm = llms[category.llm]
        for domain, focus in category.domains:
            role = category.role_template.format(domain=domain)
            keywords = extract_keywords(domain, focus) | category.extra_keywords_by_role.get(role, set())
            roster.append(RosterEntry(
                agent=Agent(
                    role=role,
                    goal=category.goal_template.format(domain=domain, focus=focus),
                    backstory=category.backstory,
                    llm=llm,
                    allow_delegation=False,
                ),
                keywords=keywords,
            ))

    return roster
