# Contributing to Local Agent Force

Thank you for your interest in contributing! This document outlines our development practices and contribution workflow.

## Getting Started

### Development Setup

```bash
git clone https://github.com/br24563/local-agent-force.git
cd local-agent-force
pip install -e ".[dev]"
```

This installs the project in editable mode plus dev dependencies (pytest, ruff, mypy).

### Running Tests Locally

```bash
# Full suite with coverage
pytest --cov=routing --cov=ollama_utils --cov=uploads --cov=roster_data --cov=main --cov-report=term-missing

# Or just run a subset
pytest tests/test_routing.py -v
```

### Code Quality Checks

Before pushing, run:

```bash
# Linting (import sort, formatting, simple errors)
ruff check main.py roster.py roster_data.py routing.py ollama_utils.py uploads.py tests/

# Type checking (strict, no stub files needed)
mypy main.py roster.py roster_data.py routing.py ollama_utils.py uploads.py --ignore-missing-imports

# Auto-fix simple issues
ruff check --fix main.py roster.py routing.py ollama_utils.py uploads.py
```

Or install **pre-commit hooks** to run these automatically before every commit:

```bash
pip install pre-commit
pre-commit install
# Now `git commit` validates locally before pushing
```

---

## Design Principles

### 1. Dependency Isolation
- **Core logic modules** (`routing.py`, `ollama_utils.py`, `uploads.py`, `roster_data.py`) have **zero import-time dependencies** on crewai or pywebview
  - This makes them testable without a real Ollama install, GPU, or LLM calls
  - Enables reuse in other projects (CLI tools, batch processing, etc.)
- **Integration modules** (`main.py`, `roster.py`) *do* depend on crewai but are still tested via fake-crewai harness in conftest.py

### 2. Explicit Boundaries
- **Path traversal** is validated, not assumed — `extract_workspace_targets()` resolves every candidate path and confirms it's inside `workspace_root`
- **Generation tokens** guard cancellation — stale results are discarded before posting, not suppressed mid-LLM-call
- **Type hints** across all modules, checked with mypy (strict mode)

### 3. Graceful Degradation
- No pywebview? Fall back to console REPL
- No graphical session (WSL, SSH)? Fall back to console
- Log directory unwritable? Fall back to console-only logging
- Direct-answer call fails? Fall back to full specialist pipeline

---

## Making Changes

### Adding a New Feature

1. **Write a test first** (in the appropriate `tests/test_*.py` file)
   - If it's pure logic (routing, uploads, etc.), add it to the corresponding test file
   - If it touches `Api`, add it to `test_api.py` using the fake-crewai harness
2. **Implement the feature** in the target module
3. **Run the full suite**: `pytest --cov && mypy && ruff check`
4. **Update README** if the feature is user-facing

### Modifying an Existing Function

1. **Find and run its tests**: `pytest tests/test_routing.py::test_looks_simple -v`
2. **Make the change**
3. **Re-run those tests** — they should still pass
4. **Run full suite** before pushing

### Adding a New Dependency

1. Update `requirements.txt` and `pyproject.toml` in parallel
2. Test the build: `python -m build --wheel` (installed automatically by CI)
3. Verify imports work: `python -c "import main; print('OK')"`
4. Update CI versions if needed (`.github/workflows/tests.yml`)

---

## Code Style

### Python

- **Line length**: 120 characters (ruff enforces)
- **Imports**: alphabetically sorted, stdlib → third-party → local (ruff enforces)
- **Type hints**: required on all function signatures (mypy enforces)
- **Docstrings**: required on all public functions and classes
  - Use triple-quote style: `"""One-liner. Multi-line follows if needed."""`
  - See existing code for examples

**Note**: `roster.py` is exempt from line-length rules (E501) because the specialist definitions read better as a scannable table than wrapped.

### Tests

- Use descriptive test names: `test_looks_simple_with_short_prompt_returns_true()`
- Organize with docstrings: `"""Test that looks_simple() correctly classifies short prompts."""`
- Use fixtures for shared setup (see `conftest.py`)
- Aim for one assertion per test where possible (or use pytest.raises for multiple error cases)

---

## Testing Strategy

### Coverage Expectations

- **Routing, ollama_utils, uploads, roster_data**: aim for 90%+ branch coverage
- **main.py, roster.py**: tested via fake-crewai harness in conftest.py, not by mocking at the call site
- **Use negative tests**: not just "happy path works", but "invalid input is rejected"

### Example: Path Traversal Test

```python
def test_extract_workspace_targets_rejects_paths_outside_workspace(tmp_path):
    """Verify that paths outside workspace_root are rejected, not just that valid paths work."""
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    bad_file = outside_dir / "secret.txt"
    bad_file.write_text("danger")
    
    # This should reject the path, not include it
    targets = extract_workspace_targets(f"review {bad_file}", workspace_root)
    assert bad_file not in targets
```

### Running Coverage Reports

```bash
pytest --cov=routing --cov=ollama_utils --cov=uploads --cov=roster_data --cov=main --cov-report=html
open htmlcov/index.html
```

---

## Pull Request Workflow

1. **Create a feature branch**: `git checkout -b feature/your-feature-name`
2. **Make commits**: small, focused commits with clear messages
   - Good: `"routing: add keyword_threshold parameter"`
   - Bad: `"wip"` or `"more changes"`
3. **Push and open a PR** against `main`
   - Link related issues: `Fixes #123`
   - Describe the change and why it's needed
4. **CI runs automatically**:
   - Tests on Python 3.10/3.12/3.13
   - Linting + type checks
   - Coverage report
5. **Address feedback** (if any) and push updates
6. **Squash and merge** once approved (or maintainer will do it)

---

## Reporting Issues

### Bug Reports

Include:
- Python version (`python --version`)
- OS (Windows, macOS, Linux, WSL)
- Ollama version and model (`ollama --version`, `ollama list`)
- Full error message and stack trace (check `.workspace_logs/workspace.log`)
- Steps to reproduce

### Feature Requests

Describe:
- The use case or problem it solves
- Proposed API or behavior
- Any mockups or examples

---

## Documentation

- **README.md**: user-facing setup, commands, config
- **CONTRIBUTING.md** (this file): development workflow
- **Docstrings in code**: explain *why*, not just *what*
- **Test docstrings**: explain the intent of the test

---

## Release Process

(Maintained by repository owner)

1. Update version in `pyproject.toml`
2. Update CHANGELOG (if one exists)
3. Tag the release: `git tag v0.2.0`
4. Push tags: `git push origin v0.2.0`
5. CI/CD publishes to PyPI (if configured)

---

## Questions?

- **Issues**: https://github.com/br24563/local-agent-force/issues
- **Discussions** (if enabled): https://github.com/br24563/local-agent-force/discussions

Happy contributing! 🚀
