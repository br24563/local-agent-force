"""Shared pytest fixtures.

The big one is `app_module`, which lets tests/test_api.py exercise
main.py's Api class without installing real crewai/pywebview/Ollama. It
works by installing lightweight fake stand-ins for crewai's Agent/Task/
Crew/LLM into sys.modules before importing main.py fresh — main.py and
roster.py then import those fakes exactly as they'd import the real
package, with no code changes needed on their end. pywebview is left
genuinely absent (it isn't installed in this environment either), which
exercises the same "no window" console-mode code paths Api already has
for that case in production.
"""
import sys
import types

import pytest


class FakeAgent:
    """Stand-in for crewai.Agent — stores exactly what was passed in rather
    than the real class's validation/behavior, since tests only need to
    inspect e.g. `.role`, not run an actual agent."""

    def __init__(self, role, goal="", backstory="", llm=None, allow_delegation=False, **_kwargs):
        self.role = role
        self.goal = goal
        self.backstory = backstory
        self.llm = llm
        self.allow_delegation = allow_delegation


class FakeTask:
    """Stand-in for crewai.Task — records its config; FakeCrew.kickoff()
    reads `.agent.role` off these to build a deterministic fake result."""

    def __init__(self, description, expected_output=None, agent=None, async_execution=False, context=None, **_kwargs):
        self.description = description
        self.expected_output = expected_output
        self.agent = agent
        self.async_execution = async_execution
        self.context = context


class FakeCrew:
    """Stand-in for crewai.Crew — kickoff() returns a deterministic string
    built from the task list, so tests can assert on exactly what ran
    without needing a real LLM call anywhere."""

    def __init__(self, agents=None, tasks=None, verbose=False, **_kwargs):
        self.agents = agents or []
        self.tasks = tasks or []
        self.verbose = verbose

    def kickoff(self):
        roles = [task.agent.role for task in self.tasks]
        return "FAKE_CREW_RESULT: " + " + ".join(roles)


class FakeLLM:
    """Stand-in for crewai.LLM — .call() echoes the last user message so
    tests can assert on exactly what was sent, without a real model."""

    def __init__(self, model=None, base_url=None, **_kwargs):
        self.model = model
        self.base_url = base_url

    def call(self, messages):
        last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        return f"FAKE_LLM_REPLY: {last_user}"


def _install_fake_crewai():
    fake_crewai = types.ModuleType("crewai")
    fake_crewai.Agent = FakeAgent
    fake_crewai.Task = FakeTask
    fake_crewai.Crew = FakeCrew
    fake_crewai.LLM = FakeLLM
    sys.modules["crewai"] = fake_crewai


@pytest.fixture
def app_module(monkeypatch, tmp_path):
    """Yields a freshly-imported main module wired to fake crewai. Runs from
    a temp cwd so UPLOADS_DIR/.workspace_uploads never touches the real
    project directory."""
    _install_fake_crewai()
    monkeypatch.delitem(sys.modules, "webview", raising=False)
    for mod_name in ("main", "roster"):
        sys.modules.pop(mod_name, None)

    monkeypatch.chdir(tmp_path)

    import main as main_module

    yield main_module

    for mod_name in ("main", "roster", "crewai"):
        sys.modules.pop(mod_name, None)


@pytest.fixture
def fake_roster(app_module):
    """A small, deterministic roster for router/pipeline tests — real
    RosterEntry objects wrapping FakeAgent, so main.py's own dataclass and
    routing logic are exercised unmodified.

    full_roster now lives on each Api instance (self.full_roster) rather
    than a module-level global — see main.py — so this fixture just returns
    the list; assign it to a specific `api.full_roster` in the test itself.
    """
    from roster import RosterEntry

    return [
        RosterEntry(FakeAgent("RegEx Software Expert"), {"regex", "pattern", "extraction"}),
        RosterEntry(FakeAgent("Sensor Fusion AI Scientist"), {"sensor", "fusion", "kalman", "telemetry"}),
        RosterEntry(FakeAgent("Brevity & Conciseness Specialist"), {"brevity", "conciseness", "filler"}),
    ]
