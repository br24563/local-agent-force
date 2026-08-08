"""Prompt routing and workspace-context helpers.

Deliberately has no import-time dependency on crewai or roster.py — every
function here works with plain data (strings, paths) or duck-typed "pool
entries" that only need an `.agent.role` and a `.keywords` set. That keeps
this module testable and reusable without needing crewai/pywebview/Ollama
installed; main.py is what wires it up to the real roster and agents.
"""
import os
import re
from pathlib import Path
from shlex import split as shlex_split
from typing import Any, List, Optional, Sequence

# Only these extensions are eligible for the "read referenced file into
# context" feature — keeps prompt-driven file discovery from wandering
# outside recognizable source/text files.
CODE_FILE_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css",
    ".json", ".md", ".txt", ".yaml", ".yml",
}

# Routing gate between the fast "broad" direct-answer path and the full
# specialist crew: prompts at or under this word count, whose best keyword
# match against any single agent is below the threshold, get answered
# directly. Longer or more specific-sounding prompts get the full pipeline.
# Both are guesses, not measured against real usage — override via env vars
# to tune without touching code once you have a feel for where they're
# misfiring (e.g. a short-but-specific prompt routing direct when it
# shouldn't, or vice versa).
SIMPLE_WORD_LIMIT = int(os.environ.get("WORKSPACE_SIMPLE_WORD_LIMIT", "18"))
SIMPLE_KEYWORD_THRESHOLD = int(os.environ.get("WORKSPACE_SIMPLE_KEYWORD_THRESHOLD", "2"))

# How many keyword-matched technical drafters dynamic_workforce_router will
# select before appending the writing/synthesis specialist. The 138-entry
# roster can only ever be reached through this cap, so it's worth being able
# to tune without editing code — e.g. raising it for prompts that
# legitimately span more domains, at the cost of more parallel model calls
# per request.
MAX_TECHNICAL_TEAM_SIZE = int(os.environ.get("WORKSPACE_MAX_SPECIALISTS", "2"))

_EDIT_TERMS = (
    "edit", "change", "modify", "fix", "update", "rewrite", "refactor",
    "patch", "improve", "adjust", "replace", "save", "write", "convert",
)

_FILE_REFERENCE_TOKENS = ("this file", "current file", "the file")

_FILE_PATTERN = re.compile(
    r'(?<![A-Za-z0-9_])([A-Za-z0-9_./-]+\.(?:py|js|ts|tsx|jsx|html|css|json|md|txt|ya?ml))',
    re.IGNORECASE,
)


def split_path_args(text: str) -> List[str]:
    """Split a space-separated list of file/folder paths from user input.
    shlex.split() in posix mode treats backslashes as escape characters,
    which silently mangles Windows paths like C:\\Users\\name\\file.py — so
    on Windows this parses in non-posix mode instead (keeps quotes, which
    are then stripped manually, matching posix-mode behavior elsewhere)."""
    try:
        parts = shlex_split(text, posix=(os.name != "nt"))
    except ValueError:
        parts = text.split()
    return [p.strip().strip('"\'') for p in parts if p.strip()]


def extract_workspace_targets(
    user_prompt: str,
    workspace_root: Path,
    current_file: Optional[Path] = None,
) -> List[Path]:
    """Find likely source files referenced in the user request. Restricted to
    known text/code extensions and to paths inside workspace_root, so a
    prompt can't be worded to pull arbitrary files from elsewhere on disk
    into the agent context. `current_file` (if given) is returned when the
    prompt refers to "this file" / "the file" generically."""
    candidate_paths: List[Path] = []
    normalized_prompt = str(user_prompt).replace('\\', '/')

    for match in _FILE_PATTERN.finditer(normalized_prompt):
        candidate = match.group(1).strip().strip('"\'')
        if not candidate:
            continue

        resolved = Path(candidate)
        if not resolved.is_absolute():
            resolved = workspace_root / resolved
        try:
            resolved = resolved.resolve()
        except OSError:
            continue

        if resolved.suffix.lower() not in CODE_FILE_EXTENSIONS:
            continue
        if workspace_root not in resolved.parents and resolved != workspace_root:
            continue
        if resolved.exists():
            candidate_paths.append(resolved)

    if current_file and any(token in normalized_prompt.lower() for token in _FILE_REFERENCE_TOKENS):
        if current_file not in candidate_paths:
            candidate_paths.append(current_file)

    deduped: List[Path] = []
    seen = set()
    for path in candidate_paths:
        if path not in seen:
            deduped.append(path)
            seen.add(path)
    return deduped


def read_workspace_context(
    user_prompt: str,
    workspace_root: Path,
    current_file: Optional[Path] = None,
    max_files: int = 3,
    max_lines_per_file: int = 120,
) -> str:
    """Read a small, relevant excerpt from any code files referenced by the prompt."""
    target_files = extract_workspace_targets(user_prompt, workspace_root, current_file)
    if not target_files:
        return ""

    context_blocks = []
    for file_path in target_files[:max_files]:
        try:
            text = file_path.read_text(encoding='utf-8', errors='replace')
            lines = text.splitlines()
            preview = "\n".join(lines[:max_lines_per_file])
            context_blocks.append(
                f"===== FILE: {file_path.name} =====\n"
                f"PATH: {file_path}\n\n"
                f"{preview[:4000]}"
            )
        except Exception as exc:
            context_blocks.append(f"===== FILE: {file_path.name} =====\nERROR: {exc}")

    return "\n\n".join(context_blocks)


def user_request_is_edit_like(user_prompt: str) -> bool:
    """Roughly detect when the prompt is asking for a code/data modification instead of mere explanation."""
    prompt_lower = user_prompt.lower()
    return any(term in prompt_lower for term in _EDIT_TERMS)


def normalize_final_output(text: Any) -> str:
    """Remove decorative markdown outline noise from final agent output,
    without touching the inside of fenced code blocks."""
    text = str(text).strip()
    parts = re.split(r'(```.*?```)', text, flags=re.DOTALL)
    for i, part in enumerate(parts):
        if part.startswith('```'):
            continue
        part = re.sub(r'^\s*#{1,6}\s*', '', part, flags=re.MULTILINE)
        part = re.sub(r'^\s*[-*+]\s+', '', part, flags=re.MULTILINE)
        part = re.sub(r'\n{3,}', '\n\n', part)
        parts[i] = part
    return "".join(parts).strip()


def _stem(word: str) -> str:
    """Small, dependency-free suffix stripper — not a real stemmer, just
    enough to fold common plural/gerund/tense variants (e.g. 'filter' /
    'filters', 'matched' / 'matches') onto a comparable form. Doesn't handle
    every case (e.g. silent-e plurals like 'trace'/'traces' still miss) —
    it's a cheap net that catches the common patterns, not a full stemmer.
    Used only as a *fallback* when an exact keyword match fails, so routing
    isn't defeated by a prompt using a slightly different word form than
    whatever the fixed roster keyword list happens to contain."""
    if len(word) > 6 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 5 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 5 and word.endswith("es"):
        return word[:-2]
    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]
    if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _stem_all(words):
    return {_stem(w) for w in words}


def _keyword_overlap(entry_keywords, prompt_words, prompt_stems) -> int:
    """Exact keyword overlap first; only falls back to a stemmed comparison
    when the exact match is empty, so prompts that already match exactly
    (the common case, and what the existing test suite exercises) are
    scored identically to before — stemming only recovers matches that
    would otherwise be missed entirely."""
    overlap = entry_keywords & prompt_words
    if overlap:
        return len(overlap)
    return len(_stem_all(entry_keywords) & prompt_stems)


def dynamic_workforce_router(
    user_prompt: str, pool: Sequence[Any], max_technical_team: int = MAX_TECHNICAL_TEAM_SIZE
) -> list:
    """Assembles a micro-strike team using explicit per-agent keywords (set up
    in roster.py) rather than generic words parsed out of role names.

    `pool` entries only need `.agent.role: str` and `.keywords: set[str]` —
    real RosterEntry objects satisfy this, and so do simple test doubles.
    Returns the list of `.agent` objects for the selected team."""
    prompt_words = set(re.findall(r"[a-zA-Z]+", user_prompt.lower()))
    prompt_stems = _stem_all(prompt_words)
    selected = []

    if prompt_words & {"simple", "basic", "script", "beginner", "game"}:
        for entry in pool:
            if entry.agent.role == "Python Pandas Software Expert":
                selected.append(entry)
                break

    if not selected:
        scored = []
        for entry in pool:
            overlap = _keyword_overlap(entry.keywords, prompt_words, prompt_stems)
            if overlap:
                scored.append((overlap, entry))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        selected = [entry for _, entry in scored[:max_technical_team]]

    if not selected:
        for entry in pool:
            if "Software Expert" in entry.agent.role:
                selected.append(entry)
                break

    writing_specialist = None
    for entry in pool:
        if entry.agent.role in ("Brevity & Conciseness Specialist", "Markdown Hierarchy Specialist"):
            writing_specialist = entry
            break
    if not writing_specialist:
        for entry in pool:
            if entry.agent.role.endswith("Specialist"):
                writing_specialist = entry
                break

    technical_team = selected[:max_technical_team]
    if writing_specialist and writing_specialist not in technical_team:
        technical_team.append(writing_specialist)

    return [entry.agent for entry in technical_team]


def looks_simple(user_prompt: str, pool: Sequence[Any]) -> bool:
    """Cheap gate that decides whether a prompt is broad/casual enough to
    answer directly, or specific enough to warrant spinning up the full
    specialist crew. Two signals: prompt length, and how strongly it
    overlaps with any single agent's keywords (a strong single-agent match
    means the request has a clear specific target). `pool` entries only
    need a `.keywords: set[str]` attribute."""
    words = re.findall(r"[a-zA-Z]+", user_prompt.lower())
    if len(words) > SIMPLE_WORD_LIMIT:
        return False
    if not pool:
        return True
    prompt_words = set(words)
    prompt_stems = _stem_all(prompt_words)
    best_overlap = max(
        (_keyword_overlap(entry.keywords, prompt_words, prompt_stems) for entry in pool), default=0
    )
    return best_overlap < SIMPLE_KEYWORD_THRESHOLD
