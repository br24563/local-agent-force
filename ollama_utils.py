"""Local Ollama model discovery and resolution.

Pure subprocess-based helpers with no dependency on crewai, pywebview, or
anything else in this project — kept separate so model resolution can be
tested or reused without pulling in the rest of the app.
"""
import logging
import os
import subprocess
from typing import Iterable, Optional, Set

logger = logging.getLogger("workspace.ollama")

# 'ollama list' just queries local state and should return almost
# instantly; a stuck/unresponsive daemon would otherwise hang app startup
# indefinitely with no feedback. 'ollama pull' can legitimately take
# minutes for a multi-GB model on a slow connection, so it gets a much
# longer allowance. Both are overridable via env vars for slow
# machines/links without editing code.
OLLAMA_LIST_TIMEOUT_SECONDS = int(os.environ.get("WORKSPACE_OLLAMA_LIST_TIMEOUT", "15"))
OLLAMA_PULL_TIMEOUT_SECONDS = int(os.environ.get("WORKSPACE_OLLAMA_PULL_TIMEOUT", "1800"))


def get_installed_ollama_models() -> Set[str]:
    """Return the names of locally installed Ollama models."""
    try:
        result = subprocess.run(
            ["ollama", "list"],
            check=True,
            capture_output=True,
            text=True,
            timeout=OLLAMA_LIST_TIMEOUT_SECONDS,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            "The 'ollama' command wasn't found on PATH. Install it from "
            "https://ollama.com and make sure it's on PATH, then restart this app."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"'ollama list' did not respond within {OLLAMA_LIST_TIMEOUT_SECONDS}s. "
            "The Ollama service may be hung or unresponsive — try restarting it "
            "('ollama serve'), or raise WORKSPACE_OLLAMA_LIST_TIMEOUT if it's just slow."
        ) from exc
    except subprocess.CalledProcessError as exc:
        stderr = (exc.stderr or "").strip()
        raise RuntimeError(
            f"'ollama list' failed (is the Ollama service running?): {stderr or exc}"
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"Unable to query local Ollama catalog: {exc}") from exc

    installed_models = set()
    for line in result.stdout.strip().splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        model_name = line.split()[0]
        installed_models.add(model_name)
    return installed_models


def ensure_ollama_model(model_name: str) -> str:
    """Ensure a local Ollama model is present, pulling it if necessary."""
    installed_models = get_installed_ollama_models()
    if model_name in installed_models:
        return model_name

    logger.info("Local Ollama model '%s' not found. Pulling it now...", model_name)
    try:
        pull_result = subprocess.run(
            ["ollama", "pull", model_name],
            capture_output=True,
            text=True,
            timeout=OLLAMA_PULL_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"Pulling Ollama model '{model_name}' did not finish within "
            f"{OLLAMA_PULL_TIMEOUT_SECONDS}s. It may still be downloading in the "
            "background — check with 'ollama list' shortly, or raise "
            "WORKSPACE_OLLAMA_PULL_TIMEOUT for a large model on a slow connection."
        ) from exc
    if pull_result.returncode != 0:
        stderr = pull_result.stderr.strip() or pull_result.stdout.strip()
        raise RuntimeError(
            f"Failed to pull Ollama model '{model_name}'. "
            f"Ensure the model name is valid and the Ollama service is running. {stderr}"
        )

    installed_models = get_installed_ollama_models()
    if model_name not in installed_models:
        raise RuntimeError(
            f"Ollama model '{model_name}' is still unavailable after pull. "
            "Check the model name and local server state."
        )
    return model_name


def resolve_local_ollama_model(
    preferred_model: str, fallback_models: Optional[Iterable[str]] = None
) -> str:
    """Pick the best available local model, using a safe fallback chain:
    prefer an already-installed candidate, then try pulling each candidate
    in order, then fall back to whatever's installed at all."""
    fallback_models = list(fallback_models or [])
    ordered_candidates = [preferred_model] + [
        candidate for candidate in fallback_models if candidate != preferred_model
    ]

    installed_models = get_installed_ollama_models()
    for candidate in ordered_candidates:
        if candidate in installed_models:
            return candidate

    last_error = None
    for candidate in ordered_candidates:
        try:
            return ensure_ollama_model(candidate)
        except RuntimeError as exc:
            last_error = exc
            logger.warning("Unable to resolve local model '%s': %s", candidate, exc)

    if installed_models:
        return next(iter(sorted(installed_models)))

    raise RuntimeError(
        f"No usable local Ollama model available from the preferred chain: "
        f"{ordered_candidates}. Last error: {last_error}"
    )
