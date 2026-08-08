"""Tests for routing.py.

These only need `pip install pytest` — no crewai, pywebview, or Ollama
required, since routing.py has no dependency on any of them.
"""
from dataclasses import dataclass
from typing import Set

import pytest

from routing import (
    dynamic_workforce_router,
    extract_workspace_targets,
    looks_simple,
    normalize_final_output,
    split_path_args,
    user_request_is_edit_like,
)


# ---- test doubles ---------------------------------------------------------
# dynamic_workforce_router / looks_simple only need `.agent.role` and
# `.keywords` — these stand-ins avoid pulling in crewai just to test routing.
@dataclass
class FakeAgent:
    role: str


@dataclass
class FakeEntry:
    agent: FakeAgent
    keywords: Set[str]


def make_pool():
    return [
        FakeEntry(FakeAgent("Ray Tracing Optical Engineer"), {"ray", "tracing", "optical", "geometric", "aberration"}),
        FakeEntry(
            FakeAgent("Python Pandas Software Expert"),
            {"python", "dataframe", "pandas", "script", "simple", "basic", "beginner", "game"},
        ),
        FakeEntry(FakeAgent("RegEx Software Expert"), {"regex", "pattern", "extraction"}),
        FakeEntry(FakeAgent("Brevity & Conciseness Specialist"), {"brevity", "conciseness", "filler"}),
    ]


# ---- user_request_is_edit_like ---------------------------------------------
@pytest.mark.parametrize("prompt", [
    "fix this bug",
    "please REWRITE the function",
    "can you update my roster.py",
    "improve the quality of this",
])
def test_edit_like_prompts_detected(prompt):
    assert user_request_is_edit_like(prompt) is True


@pytest.mark.parametrize("prompt", [
    "what does this function do",
    "explain ray tracing",
    "hi there",
])
def test_non_edit_prompts_not_flagged(prompt):
    assert user_request_is_edit_like(prompt) is False


# ---- normalize_final_output ------------------------------------------------
def test_normalize_strips_headings_and_bullets():
    raw = "## Heading\n- point one\n* point two\n\n\n\nExtra blank lines"
    result = normalize_final_output(raw)
    assert "##" not in result
    assert "- point one" not in result
    assert "point one" in result
    assert "\n\n\n" not in result


def test_normalize_preserves_code_block_contents():
    raw = "Explanation:\n```python\n# a comment\n- not a bullet\n```\nDone"
    result = normalize_final_output(raw)
    assert "# a comment" in result
    assert "- not a bullet" in result


# ---- split_path_args --------------------------------------------------------
def test_split_path_args_handles_quoted_spaces():
    assert split_path_args('"my file.py" other.py') == ["my file.py", "other.py"]


def test_split_path_args_empty_string():
    assert split_path_args("") == []


# ---- extract_workspace_targets ---------------------------------------------
def test_extract_workspace_targets_finds_existing_file(tmp_path):
    target = tmp_path / "example.py"
    target.write_text("print('hi')")
    result = extract_workspace_targets(f"please review {target.name}", tmp_path)
    assert target.resolve() in result


def test_extract_workspace_targets_ignores_files_outside_workspace_root(tmp_path):
    outside_dir = tmp_path.parent / "outside_probe_dir"
    outside_dir.mkdir(exist_ok=True)
    outside_file = outside_dir / "secret.py"
    outside_file.write_text("SECRET = 1")
    try:
        workspace = tmp_path / "workspace"
        workspace.mkdir()
        prompt = f"read {outside_file}"
        result = extract_workspace_targets(prompt, workspace)
        assert outside_file.resolve() not in result
    finally:
        outside_file.unlink(missing_ok=True)
        outside_dir.rmdir()


def test_extract_workspace_targets_ignores_nonexistent_files(tmp_path):
    result = extract_workspace_targets("edit missing.py", tmp_path)
    assert result == []


def test_extract_workspace_targets_this_file_reference(tmp_path):
    current = tmp_path / "main.py"
    current.write_text("# entrypoint")
    result = extract_workspace_targets("fix a bug in this file", tmp_path, current_file=current)
    assert current in result


# ---- dynamic_workforce_router -----------------------------------------------
def test_router_picks_python_expert_for_simple_script_request():
    pool = make_pool()
    team = dynamic_workforce_router("write a simple python script", pool)
    roles = [agent.role for agent in team]
    assert "Python Pandas Software Expert" in roles


def test_router_matches_keyword_overlap():
    pool = make_pool()
    team = dynamic_workforce_router("help with ray tracing aberration calculations", pool)
    roles = [agent.role for agent in team]
    assert "Ray Tracing Optical Engineer" in roles


def test_router_appends_writing_specialist_when_present():
    pool = make_pool()
    team = dynamic_workforce_router("help with regex pattern extraction", pool)
    roles = [agent.role for agent in team]
    assert roles[-1] == "Brevity & Conciseness Specialist"


def test_router_falls_back_to_any_software_expert_on_total_miss():
    pool = [FakeEntry(FakeAgent("RegEx Software Expert"), {"regex"})]
    team = dynamic_workforce_router("completely unrelated gibberish zzz", pool)
    assert len(team) == 1
    assert team[0].role == "RegEx Software Expert"


def test_router_empty_pool_returns_empty_team():
    assert dynamic_workforce_router("anything", []) == []


# ---- looks_simple ------------------------------------------------------------
def test_looks_simple_true_for_short_generic_prompt():
    pool = make_pool()
    assert looks_simple("hi, how are you?", pool) is True


def test_looks_simple_false_for_long_prompt():
    pool = make_pool()
    long_prompt = " ".join(["word"] * 30)
    assert looks_simple(long_prompt, pool) is False


def test_looks_simple_false_for_strong_keyword_match():
    pool = make_pool()
    assert looks_simple("ray tracing optical aberration", pool) is False


def test_looks_simple_true_with_empty_pool():
    assert looks_simple("anything at all", []) is True


# ---- additional coverage: split_path_args edge case -------------------------
def test_split_path_args_falls_back_on_unbalanced_quotes():
    # An unterminated quote makes shlex.split raise ValueError; the
    # function should fall back to a plain whitespace split rather than
    # propagating the exception.
    result = split_path_args('unterminated "quote file.py')
    assert result != []


# ---- additional coverage: extract_workspace_targets edge cases --------------
def test_extract_workspace_targets_ignores_non_code_extensions(tmp_path):
    target = tmp_path / "image.png"
    target.write_bytes(b"\x89PNG")
    result = extract_workspace_targets(f"look at {target.name}", tmp_path)
    assert result == []


# ---- additional coverage: read_workspace_context -----------------------------
def test_read_workspace_context_returns_empty_when_nothing_referenced(tmp_path):
    from routing import read_workspace_context

    assert read_workspace_context("just chatting, no files here", tmp_path) == ""


def test_read_workspace_context_includes_file_contents(tmp_path):
    from routing import read_workspace_context

    target = tmp_path / "sample.py"
    target.write_text("def f():\n    return 1\n")
    context = read_workspace_context(f"review {target.name}", tmp_path)
    assert "sample.py" in context
    assert "def f():" in context


# ---- additional coverage: dynamic_workforce_router exact-match specialist ---
def test_router_prefers_exact_writing_specialist_match():
    pool = [
        FakeEntry(FakeAgent("RegEx Software Expert"), {"regex", "pattern"}),
        FakeEntry(FakeAgent("Brevity & Conciseness Specialist"), {"brevity"}),
        FakeEntry(FakeAgent("Executive Framing Specialist"), {"framing"}),
    ]
    team = dynamic_workforce_router("help with regex pattern matching", pool)
    roles = [agent.role for agent in team]
    # The exact-match branch should pick Brevity over the generic
    # endswith("Specialist") fallback (Executive Framing).
    assert roles[-1] == "Brevity & Conciseness Specialist"


# ---- configurable technical team size ----------------------------------------
def test_router_respects_larger_max_technical_team():
    pool = [
        FakeEntry(FakeAgent("Ray Tracing Optical Engineer"), {"ray", "tracing"}),
        FakeEntry(FakeAgent("RegEx Software Expert"), {"regex", "pattern"}),
        FakeEntry(FakeAgent("Brevity & Conciseness Specialist"), {"brevity"}),
    ]
    team = dynamic_workforce_router("ray tracing and regex pattern work", pool, max_technical_team=3)
    roles = [agent.role for agent in team]
    # Both keyword-matched technical agents should be present (not capped
    # at 2), plus the writing specialist appended after them.
    assert "Ray Tracing Optical Engineer" in roles
    assert "RegEx Software Expert" in roles
    assert roles[-1] == "Brevity & Conciseness Specialist"


def test_router_default_max_technical_team_still_caps_at_two():
    pool = [
        FakeEntry(FakeAgent("Ray Tracing Optical Engineer"), {"ray", "tracing"}),
        FakeEntry(FakeAgent("RegEx Software Expert"), {"regex", "pattern"}),
        FakeEntry(FakeAgent("Sensor Fusion AI Scientist"), {"sensor", "fusion"}),
    ]
    team = dynamic_workforce_router("ray tracing regex pattern sensor fusion", pool)
    assert len(team) == 2


# ---- stemmed keyword fallback ---------------------------------------------------
def test_router_matches_via_stemmed_fallback_when_exact_form_differs():
    # Keyword is "filter" (singular/base form); prompt uses "filters" — an
    # exact bag-of-words match would miss this entirely.
    pool = [FakeEntry(FakeAgent("Sensor Fusion AI Scientist"), {"filter"})]
    team = dynamic_workforce_router("please tune these filters for me", pool)
    assert team and team[0].role == "Sensor Fusion AI Scientist"


def test_looks_simple_false_for_stemmed_keyword_match():
    pool = [FakeEntry(FakeAgent("Sensor Fusion AI Scientist"), {"filter", "model"})]
    # "filters" and "models" are inflected forms of the stored keywords —
    # exact overlap is 0, but the stemmed fallback should still find 2,
    # which meets the default SIMPLE_KEYWORD_THRESHOLD of 2.
    assert looks_simple("tell me about these sensor filters and models", pool) is False


def test_stemming_does_not_override_an_existing_exact_match():
    # Regression guard: when an exact match already exists, the stemmed
    # fallback must not be consulted (and can't accidentally change scoring).
    pool = make_pool()
    team = dynamic_workforce_router("help with ray tracing aberration calculations", pool)
    roles = [agent.role for agent in team]
    assert "Ray Tracing Optical Engineer" in roles


# ---- configurable thresholds -------------------------------------------------
def test_simple_word_limit_is_overridable_via_env_var(monkeypatch):
    import importlib

    import routing as routing_module

    monkeypatch.setenv("WORKSPACE_SIMPLE_WORD_LIMIT", "3")
    try:
        importlib.reload(routing_module)
        assert routing_module.SIMPLE_WORD_LIMIT == 3
    finally:
        monkeypatch.delenv("WORKSPACE_SIMPLE_WORD_LIMIT", raising=False)
        importlib.reload(routing_module)  # restore the default for later tests
