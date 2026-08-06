"""Tests for roster_data.py — no crewai needed, since this data has zero
dependency on it. These are the tests that actually verify the roster
content itself, not just the routing logic that consumes it."""
from collections import Counter

from roster_data import ROSTER_CATEGORIES, build_role_keyword_pairs, extract_keywords


def test_every_role_is_unique():
    """Duplicate role names would silently break the router's exact-role
    lookups (e.g. 'Python Pandas Software Expert') and make Task/Agent
    assignment ambiguous."""
    roles = [role for role, _keywords, _llm in build_role_keyword_pairs()]
    duplicates = [role for role, count in Counter(roles).items() if count > 1]
    assert duplicates == [], f"duplicate roster roles: {duplicates}"


def test_every_agent_has_nonempty_keywords():
    """An agent with zero keywords is unreachable by dynamic_workforce_router's
    keyword-overlap matching — it could only ever be picked by the generic
    'Software Expert' fallback, defeating the point of having it."""
    empty = [role for role, keywords, _llm in build_role_keyword_pairs() if not keywords]
    assert empty == [], f"roles with no routing keywords: {empty}"


def test_llm_selector_is_always_valid():
    valid = {"planner", "editor"}
    invalid = [(role, llm) for role, _keywords, llm in build_role_keyword_pairs() if llm not in valid]
    assert invalid == []


def test_router_dependency_roles_exist():
    """dynamic_workforce_router (routing.py) hardcodes lookups for these
    exact role strings — if roster_data.py's templates ever drift, routing
    silently degrades instead of erroring, so pin them here explicitly."""
    roles = {role for role, _keywords, _llm in build_role_keyword_pairs()}
    assert "Python Pandas Software Expert" in roles
    assert "Brevity & Conciseness Specialist" in roles
    assert "Markdown Hierarchy Specialist" in roles


def test_python_pandas_expert_has_simple_script_trigger_words():
    pairs = {role: keywords for role, keywords, _llm in build_role_keyword_pairs()}
    trigger_words = {"python", "script", "simple", "basic", "beginner", "game"}
    assert trigger_words <= pairs["Python Pandas Software Expert"]


def test_roster_size_is_138():
    """Not a magic requirement — just pins the current known-good count so
    an accidental duplicate/removal during editing shows up as a failing
    test instead of a silent roster size change."""
    assert len(build_role_keyword_pairs()) == 138


def test_no_two_roles_share_identical_keyword_sets():
    """Two agents with byte-identical keyword sets would always tie in the
    router's overlap scoring — not necessarily wrong, but worth knowing
    about rather than discovering by surprise."""
    seen = {}
    collisions = []
    for role, keywords, _llm in build_role_keyword_pairs():
        key = frozenset(keywords)
        if key in seen:
            collisions.append((seen[key], role))
        else:
            seen[key] = role
    assert collisions == [], f"roles with identical keyword sets: {collisions}"


def test_extract_keywords_filters_stopwords():
    keywords = extract_keywords("Senior Engineer", "systems design and the for with")
    assert keywords == set()  # every word here is a stopword or too short


def test_extract_keywords_keeps_distinctive_terms():
    keywords = extract_keywords("Ray Tracing", "geometric optical path modeling")
    assert {"tracing", "geometric", "optical", "modeling"} <= keywords


def test_all_categories_have_at_least_one_domain():
    empty_categories = [c.name for c in ROSTER_CATEGORIES if not c.domains]
    assert empty_categories == []
