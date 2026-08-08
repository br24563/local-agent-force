"""Tests for ollama_utils.py — subprocess is mocked, so these run without a
real Ollama install."""
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from ollama_utils import (
    get_installed_ollama_models,
    resolve_local_ollama_model,
)


def _fake_list_result(models):
    header = "NAME\tID\tSIZE\tMODIFIED\n"
    rows = "".join(f"{m}\tabc123\t2.0GB\t1 day ago\n" for m in models)
    return MagicMock(stdout=header + rows, returncode=0)


def test_get_installed_ollama_models_parses_names():
    with patch("subprocess.run", return_value=_fake_list_result(["qwen2.5:3b", "llama3.1"])):
        models = get_installed_ollama_models()
    assert models == {"qwen2.5:3b", "llama3.1"}


def test_get_installed_ollama_models_missing_binary_raises_clear_error():
    with patch("subprocess.run", side_effect=FileNotFoundError()):
        with pytest.raises(RuntimeError, match="ollama' command wasn't found"):
            get_installed_ollama_models()


def test_get_installed_ollama_models_service_down_raises_clear_error():
    err = subprocess.CalledProcessError(1, ["ollama", "list"], stderr="connection refused")
    with patch("subprocess.run", side_effect=err):
        with pytest.raises(RuntimeError, match="is the Ollama service running"):
            get_installed_ollama_models()


def test_resolve_prefers_already_installed_preferred_model():
    with patch("subprocess.run", return_value=_fake_list_result(["qwen2.5:3b", "llama3.1"])):
        result = resolve_local_ollama_model("qwen2.5:3b", ["llama3.1", "phi3"])
    assert result == "qwen2.5:3b"


def test_resolve_falls_back_to_installed_fallback_when_preferred_missing():
    with patch("subprocess.run", return_value=_fake_list_result(["llama3.1"])):
        result = resolve_local_ollama_model("qwen2.5:3b", ["llama3.1", "phi3"])
    assert result == "llama3.1"


def test_resolve_raises_when_nothing_installed_and_pull_fails():
    list_result = _fake_list_result([])
    pull_result = MagicMock(returncode=1, stderr="model not found", stdout="")

    def fake_run(cmd, **kwargs):
        if cmd[:2] == ["ollama", "list"]:
            return list_result
        return pull_result

    with patch("subprocess.run", side_effect=fake_run):
        with pytest.raises(RuntimeError):
            resolve_local_ollama_model("qwen2.5:3b", ["llama3.1"])


def test_get_installed_ollama_models_generic_error_wrapped():
    with patch("subprocess.run", side_effect=RuntimeError("weird platform error")):
        with pytest.raises(RuntimeError, match="Unable to query local Ollama catalog"):
            get_installed_ollama_models()


def test_ensure_ollama_model_still_missing_after_successful_pull():
    from ollama_utils import ensure_ollama_model

    list_result = _fake_list_result([])
    pull_result = MagicMock(returncode=0, stderr="", stdout="pulled")

    def fake_run(cmd, **kwargs):
        return pull_result if cmd[:2] == ["ollama", "pull"] else list_result

    with patch("subprocess.run", side_effect=fake_run):
        with pytest.raises(RuntimeError, match="still unavailable after pull"):
            ensure_ollama_model("qwen2.5:3b")


def test_get_installed_ollama_models_timeout_raises_clear_error():
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd=["ollama", "list"], timeout=15)):
        with pytest.raises(RuntimeError, match="did not respond within"):
            get_installed_ollama_models()


def test_ensure_ollama_model_pull_timeout_raises_clear_error():
    from ollama_utils import ensure_ollama_model

    list_result = _fake_list_result([])

    def fake_run(cmd, **kwargs):
        if cmd[:2] == ["ollama", "list"]:
            return list_result
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=1800)

    with patch("subprocess.run", side_effect=fake_run):
        with pytest.raises(RuntimeError, match="did not finish within"):
            ensure_ollama_model("qwen2.5:3b")


def test_resolve_falls_back_to_any_installed_model_when_chain_exhausted():
    # Neither the preferred model nor its fallbacks are installed or
    # pullable, but something else is installed — should return that
    # rather than raising.
    list_result = _fake_list_result(["some-other-model"])
    pull_result = MagicMock(returncode=1, stderr="not found", stdout="")

    def fake_run(cmd, **kwargs):
        return pull_result if cmd[:2] == ["ollama", "pull"] else list_result

    with patch("subprocess.run", side_effect=fake_run):
        result = resolve_local_ollama_model("qwen2.5:3b", ["llama3.1"])
    assert result == "some-other-model"
