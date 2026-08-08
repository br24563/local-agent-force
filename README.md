# Local Agent Force

[![tests](https://github.com/br24563/local-agent-force/actions/workflows/tests.yml/badge.svg)](https://github.com/br24563/local-agent-force/actions/workflows/tests.yml)
[![python](https://img.shields.io/badge/python-3.10%E2%80%933.13-blue)](pyproject.toml)
[![license](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)
[![Coverage Status](https://img.shields.io/badge/coverage-~74%25-brightgreen)](docs/testing.md)

> A private, local-first multi-agent AI workspace for the desktop. Route simple questions to a fast direct answer, or coordinate specialist agent teams for complex work — all running on your local machine through Ollama. No API keys. No cloud calls. Nothing leaves your computer.

## Overview

**Local Agent Force** bridges the gap between simple LLM completions and production-grade multi-agent orchestration. Every request is intelligently routed:

- **Quick questions** → direct model response (sub-second)
- **Complex tasks** → parallel specialist teams (CrewAI) → synthesized answer

Runs in a small desktop popup or console REPL. Built on **Python 3.10+** with **CrewAI**, **Ollama**, and **pywebview**.

## Key Features

### ⚡ Intelligent Routing
- **Automatic fast-path detection** for simple requests (word count & keyword overlap)
- **No wasted compute** — "hi" doesn't spin up a 4-agent crew
- Thresholds configurable via environment variables

### 🤝 Parallel Agent Orchestration
- Specialists run concurrently via CrewAI's async execution
- Synthesis specialist waits for drafters, reads combined output
- Dependency-ordered execution: no blocking on sequential chains

### 🛡️ Privacy & Security
- **100% local execution** — Ollama runs on your machine
- **CREWAI_DISABLE_TELEMETRY** enforced at startup
- **Path-traversal protection** — workspace boundaries explicitly validated
- **No internet required** — air-gapped operation supported

### 🏗️ Production-Grade Architecture
- **Decoupled core logic** — routing, ollama utils, uploads testable without crewai/pywebview
- **93% branch coverage** across pure-logic modules
- **Comprehensive test suite** — 91 tests with fake-crewai harness
- **mypy-clean** — strict type hints across all modules

### 🎛️ Developer-Friendly
- Built-in **console fallback** for headless environments (WSL, SSH, CI/CD)
- Pre-commit hooks (ruff, mypy)
- `.pre-commit-config.yaml` ready to use
- Rotating file logs (`.workspace_logs/workspace.log`) for troubleshooting

---

## Quick Start

### Requirements
- **Python 3.10–3.13** (crewai's current constraint)
- **Ollama** installed and running locally (https://ollama.com)
- An Ollama model pulled (defaults to `qwen2.5:3b`, auto-pulls on first run)

### Installation

```bash
# Clone and install
git clone https://github.com/br24563/local-agent-force.git
cd local-agent-force
pip install -r requirements.txt
```

**Linux/WSL only** — install WebKit backend:
```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1
# On some Ubuntu versions: gir1.2-webkit2-4.0
```

### Run

```bash
python main.py
```

This opens the popup. If pywebview isn't available or can't create a window (headless, WSL without WSLg, SSH), it falls back to a console REPL with the same commands.

---

## Usage

### In the App (Popup or Console)

| Command | Effect |
|---------|--------|
| `help` | Show all commands |
| `upload <path> [path...]` | Stage files (or open picker with no path) |
| `list uploads` | Show staged files |
| `clear uploads` | Remove all staged |
| `new chat` | Clear history & start fresh |
| `status` | Show upload state |
| `mode <name>` | Switch mode (`review`, `edit`, `plan`, etc.) |
| `exit` | Close |

**Anything else is routed automatically** — conversation history (last 12 turns, configurable) is preserved across messages.

### Configuration

All via environment variables (no code changes):

| Variable | Default | Purpose |
|----------|---------|---------|
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama endpoint (local, remote, Docker, etc.) |
| `WORKSPACE_MODEL` | `qwen2.5:3b` | Preferred local model |
| `WORKSPACE_MODEL_FALLBACKS` | `llama3.1,phi3` | Fallback chain if preferred unavailable |
| `WORKSPACE_HISTORY_MESSAGES` | `12` | Conversation turns to remember |
| `WORKSPACE_SIMPLE_WORD_LIMIT` | `18` | Max words for direct-answer fast path |
| `WORKSPACE_SIMPLE_KEYWORD_THRESHOLD` | `2` | Keyword-overlap score → specialist routing |
| `WORKSPACE_FORCE_SEQUENTIAL` | unset | Set to `1` to disable parallel drafting (A/B timing) |
| `WORKSPACE_MAX_SPECIALISTS` | `2` | Max keyword-matched technical drafters per request (before the writing specialist is appended) |
| `WORKSPACE_MAX_UPLOAD_FILE_MB` | `25` | Per-file size cap for staged uploads |
| `WORKSPACE_MAX_UPLOAD_TOTAL_MB` | `200` | Total size cap for a single upload batch |
| `WORKSPACE_OLLAMA_LIST_TIMEOUT` | `15` | Seconds to wait for `ollama list` before failing with a clear error |
| `WORKSPACE_OLLAMA_PULL_TIMEOUT` | `1800` | Seconds to wait for `ollama pull` before failing with a clear error |

Example:
```bash
export WORKSPACE_MODEL="llama3.1"
export WORKSPACE_HISTORY_MESSAGES="20"
python main.py
```

---

## Architecture

### Module Layout

```
main.py                Entry point — pywebview bridge, startup/console fallback
├─ Api class          JS-to-Python bridge for popup
├─ run_console()      Text-mode alternative
└─ main()             Startup & fallback logic

roster.py             Thin CrewAI Agent builder (imports crewai)
roster_data.py        138 specialist role definitions (pure data — no crewai dependency)

routing.py            Routing logic — prompt analysis, specialist selection (pure functions)
ollama_utils.py       Ollama model discovery/resolution (pure functions)
uploads.py            File staging logic (pure functions)

ui_template.html      Popup UI (HTML/CSS/JS)
tests/                91-test suite with fake-crewai harness
.github/workflows/    CI: tests, type-check, lint on every push
```

### Message Flow

1. **User input** → `Api._route()` checks built-in commands first
2. **Routing decision**:
   - If edit-like or doesn't look simple → call `_run_agent_pipeline()`
   - Otherwise → call `_answer_directly()` (single model call)
3. **Direct answer path**: single model call + context, returns immediately
4. **Pipeline path**:
   - Select team via `dynamic_workforce_router()`
   - Parallel drafters (async via CrewAI) + optional synthesis specialist
   - Synthesis waits for drafters via CrewAI's `context` parameter
5. **Result posting**: gen-token validated before display (handles cancellation)

### Testing & Type Safety

- **91 tests** covering routing, uploads, ollama utils, and the `Api` class itself
- **~74% branch coverage** — include negative cases (e.g., path-traversal rejection)
- **mypy-clean** across all six Python modules
- **Fake-crewai harness** in `conftest.py` — test `Api` without a real Ollama install

```bash
pytest --cov=routing --cov=ollama_utils --cov=uploads --cov=roster_data --cov=main --cov-report=term-missing
mypy main.py roster.py roster_data.py routing.py ollama_utils.py uploads.py --ignore-missing-imports
ruff check main.py roster.py routing.py ollama_utils.py uploads.py
```

---

## Install as a Command

Beyond `python main.py`:

```bash
pip install -e .
local-agent-force   # Run from anywhere
```

Also supports non-editable (`pip install .`) — wheel build verified in CI.

---

## Troubleshooting

### Popup won't open
1. Check console output for error details
2. Ensure pywebview is installed: `pip install pywebview`
3. On macOS, may need: `pip install pywebview pyobjc`
4. On Linux/WSL, may need WebKit backend (see [Installation](#installation) above)

### WSL specifics
- **WSLg required** (needs Windows 11 or updated Windows 10)
- Update with: `wsl --update` (from PowerShell)
- No WSLg? Use console mode, or run Windows Python directly

### Ollama not found
- Install from https://ollama.com
- Start with `ollama serve` in another terminal
- Check it's on your PATH: `which ollama`

### Model resolution errors
- Set `WORKSPACE_MODEL` explicitly: `export WORKSPACE_MODEL=llama3.1`
- Check available models: `ollama list`
- Pre-pull a model: `ollama pull qwen2.5:3b`

---

## Testing

```bash
pip install -e ".[dev]"
pytest --cov=routing --cov=ollama_utils --cov=uploads --cov=roster_data --cov=main --cov-report=term-missing
ruff check main.py roster.py roster_data.py routing.py ollama_utils.py uploads.py tests/
mypy main.py roster.py roster_data.py routing.py ollama_utils.py uploads.py --ignore-missing-imports
```

### CI/CD

- **.github/workflows/tests.yml** — runs all checks on Python 3.10/3.12/3.13
- **.github/dependabot.yml** — auto-updates pinned Action and pip versions
- **.pre-commit-config.yaml** — local ruff/mypy checks before commit

---

## Logging

Console output is mirrored to a rotating log file:
- **Location**: `.workspace_logs/workspace.log`
- **Rotation**: 3 backups, 1 MB each
- **Graceful fallback**: if directory can't be created, logs to console only

---

## Privacy

- ✅ **CREWAI_DISABLE_TELEMETRY** set before crewai import
- ✅ All model calls → local Ollama instance (or `OLLAMA_HOST` if set)
- ✅ Nothing sent to third-party APIs or cloud services
- ✅ Supports air-gapped operation

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, testing practices, and design principles.

### Quick Development
```bash
git clone https://github.com/br24563/local-agent-force.git
cd local-agent-force
pip install -e ".[dev]"
pre-commit install
```

Then run checks before pushing:
```bash
pytest --cov --cov-report=term-missing
ruff check --fix main.py roster.py routing.py ollama_utils.py uploads.py tests/
mypy main.py roster.py routing.py ollama_utils.py uploads.py --ignore-missing-imports
```

---

## License

MIT — see [LICENSE](LICENSE).

---

## Links

- **Repository**: https://github.com/br24563/local-agent-force
- **Issues**: https://github.com/br24563/local-agent-force/issues
- **Contributing**: [CONTRIBUTING.md](CONTRIBUTING.md)
- **Ollama**: https://ollama.com
- **CrewAI**: https://github.com/joaomdmoura/crewai
