# Local Workspace

[![tests](https://github.com/YOUR_USERNAME/local-agent-force/actions/workflows/tests.yml/badge.svg)](https://github.com/YOUR_USERNAME/local-agent-force/actions/workflows/tests.yml)
[![python](https://img.shields.io/badge/python-3.10%E2%80%933.13-blue)](pyproject.toml)
[![license](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

> Replace `YOUR_USERNAME/local-agent-force` in the badge above once this is pushed
> to GitHub — see [Publishing to GitHub](#publishing-to-github).

A local-first AI workspace that routes each request to whatever's actually
appropriate for it: a fast single-model reply for a quick question, or a
coordinated team of CrewAI specialist agents — drafting in parallel, then
synthesized — for anything that needs real depth. Runs entirely against a
local Ollama model in a small desktop popup. No API keys, no cloud calls,
nothing leaves the machine.

<p align="center">
  <img src="docs/ui-mockup.svg" width="360" alt="Mockup of the popup UI showing a chat conversation">
  <br>
  <sub>Mockup of the popup UI (not a live screenshot) — cream/clay layout, parallel-specialist routing note, and the direct-answer fast path both shown.</sub>
</p>

## Engineering highlights

A few decisions worth calling out, since they're the parts that took actual
judgment rather than boilerplate:

- **Tiered routing instead of always paying full agent-orchestration cost.**
  Every request used to spin up a full CrewAI crew regardless of how simple
  it was. `routing.looks_simple()` gates on prompt length and keyword
  overlap against the roster, so "hi" gets a direct model call instead of a
  multi-agent pipeline — a real latency/cost tradeoff, not just a UI nicety.
- **Parallel agent execution with correct dependency ordering.** When more
  than one specialist is selected, the technical drafters run concurrently
  via CrewAI's `async_execution`, and the synthesis specialist is wired
  with `context=[...]` so it waits for — and reads — their combined output
  before running. Order-independence was verified before enabling this
  (see the design discussion baked into `_run_agent_pipeline`'s comments).
- **Non-blocking cancellation without a cancel API.** litellm/Ollama's HTTP
  call can't be interrupted mid-flight from Python. Cancel works instead by
  invalidating a generation token — the stale background call is left to
  finish on its own, but every result-posting path checks the token first
  and silently discards anything superseded. UI responsiveness without
  pretending to kill a thread that can't actually be killed.
- **Decoupled, independently testable core logic.** `routing.py`,
  `ollama_utils.py`, and `uploads.py` have zero import-time dependency on
  crewai or pywebview — they're plain functions operating on strings,
  paths, and duck-typed objects. That's what makes 93% branch coverage on
  those modules possible without a real Ollama install, a GUI, or an LLM
  call anywhere in the test suite.
- **A path-traversal boundary that's actually enforced, not just assumed.**
  `extract_workspace_targets` resolves every candidate path and explicitly
  checks it's inside `workspace_root` before it's allowed into agent
  context — covered by a test that plants a file *outside* the workspace
  and confirms it's rejected, not just a test that the happy path works.
- **Graceful multi-environment degradation.** No pywebview, no WebKit
  backend, WSL with no graphical session, or window creation failing for
  any other reason — the app doesn't crash, it falls back to a console
  REPL running through the exact same routing code path, with
  platform-aware install instructions (Windows/macOS/Linux differ).

## Requirements

- Python 3.10–3.13 (crewai's current constraint)
- [Ollama](https://ollama.com) installed and running locally
- An Ollama model pulled — the app defaults to `qwen2.5:3b` and will pull it
  automatically on first run if it's missing

## Setup

```bash
pip install -r requirements.txt
```

On Linux/WSL, pywebview also needs a WebKit backend:

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1
```

(Package may be named `gir1.2-webkit2-4.0` on some Ubuntu versions.)

## Running

```bash
python main.py
```

This opens the popup. If pywebview isn't installed, can't find a WebKit
backend, or there's no graphical session available (e.g. WSL without
WSLg), it automatically falls back to a console REPL with the same
commands and routing — see [Troubleshooting](#troubleshooting) for details
on getting the popup itself working.

### Commands

Inside the app (popup or console):

| Command | Effect |
|---|---|
| `help` | Show the command list |
| `upload <path> [path...]` | Stage files (or open a picker with no path) |
| `list uploads` | Show what's staged |
| `clear uploads` | Remove all staged files |
| `new chat` | Clear conversation history and start fresh |
| `status` | Show upload state |
| `mode <name>` | Switch workflow mode (`review`, `edit`, `plan`, etc.) |
| `exit` | Close |

Anything else is treated as a request and routed automatically. Recent
conversation history (last `WORKSPACE_HISTORY_MESSAGES` turns, default 12)
is remembered and fed back into both the direct-answer path and the
specialist pipeline until `new chat`.

## Configuration

All via environment variables — no code changes needed:

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_HOST` | `http://localhost:11434` | Point at a remote/containerized Ollama instance |
| `WORKSPACE_MODEL` | `qwen2.5:3b` | Preferred local model |
| `WORKSPACE_MODEL_FALLBACKS` | `llama3.1,phi3` | Comma-separated fallback chain if the preferred model can't be resolved |
| `WORKSPACE_HISTORY_MESSAGES` | `12` | How many recent conversation turns to remember |
| `WORKSPACE_SIMPLE_WORD_LIMIT` | `18` | Max prompt word count still eligible for the direct-answer fast path |
| `WORKSPACE_SIMPLE_KEYWORD_THRESHOLD` | `2` | Keyword-overlap score above which a prompt routes to a specialist instead |
| `WORKSPACE_FORCE_SEQUENTIAL` | unset | Set to `1` to disable parallel drafting — useful for A/B timing it against your own Ollama setup (see [Engineering highlights](#engineering-highlights)) |

The two `WORKSPACE_SIMPLE_*` thresholds are reasonable starting guesses,
not values tuned against real usage — if you notice prompts routing to the
wrong path, adjust these and see if it improves before assuming the logic
itself is wrong.

## Architecture

```
main.py           Entry point — pywebview bridge (Api class), startup/console fallback
roster.py         Thin CrewAI Agent builder over roster_data.py
roster_data.py     138 specialist role/domain/keyword definitions (no crewai dependency — testable standalone)
routing.py        Pure prompt-routing/analysis logic (no crewai dependency — testable standalone)
ollama_utils.py   Local Ollama model discovery/resolution (no crewai/pywebview dependency)
uploads.py        File-staging logic (no crewai/pywebview dependency)
ui_template.html  The popup's HTML/CSS/JS
docs/             UI mockup used in this README
tests/            pytest suite, including conftest.py's fake-crewai harness for testing main.py's Api class
```

`routing.py`, `ollama_utils.py`, `uploads.py`, and `roster_data.py`
deliberately have no import-time dependency on crewai or pywebview, so
they're testable and reusable without the full stack installed. `main.py`
and `roster.py` do depend on crewai, but are still tested — `tests/
conftest.py` installs a lightweight fake `crewai` module into `sys.modules`
before importing them fresh, so `Api`'s actual routing/dispatch/upload/
cancellation logic runs for real in tests, just against fake Agent/Task/
Crew/LLM stand-ins instead of the real package.

**Routing flow:** a message comes in → built-in commands are checked first
→ if it looks like an edit request or doesn't match a specific specialist
strongly, it's short-circuited to a direct model call → otherwise
`dynamic_workforce_router` (in `routing.py`) picks a team from `roster.py`
based on keyword overlap, technical drafters run in parallel via CrewAI's
`async_execution`, and a synthesis specialist merges their output. Recent
conversation history is included in both paths.

## Testing

```bash
pip install -e ".[dev]"
pytest --cov=routing --cov=ollama_utils --cov=uploads --cov=roster_data --cov=main --cov-report=term-missing
ruff check main.py roster.py roster_data.py routing.py ollama_utils.py uploads.py tests/
mypy main.py roster.py roster_data.py routing.py ollama_utils.py uploads.py --ignore-missing-imports
```

- **91 tests**, **~74% branch coverage** across all six modules — including
  `main.py`'s `Api` class (routing dispatch, uploads, cancellation,
  conversation memory, the specialist pipeline) via the fake-crewai harness
  above, not just the dependency-free modules.
- **mypy-clean** across all six Python modules.
- **The actual package build is verified**, not assumed — CI runs
  `python -m build --wheel` and this exact check caught a real bug during
  development (`ui_template.html` wasn't reachable from where setuptools'
  `data-files` actually installs it, which is `sys.prefix`, not next to
  `main.py` in site-packages — `main.py` now checks both locations).
- `.pre-commit-config.yaml` runs the same ruff/mypy checks locally before
  commit, so lint errors surface before pushing, not first in CI.
- CI (`.github/workflows/tests.yml`) runs all of the above on every push
  against Python 3.10/3.12/3.13. `.github/dependabot.yml` keeps the pinned
  Action and pip versions current automatically.

## Installing as a command

Beyond `python main.py`, this is also a real installable package:

```bash
pip install -e .
local-agent-force
```

`pip install .` (non-editable) also works and was verified by actually
building and installing the wheel, not just configuring it — see the
`data-files` note above for the one subtlety that required a code fix to
get right.

## Logging

Console output is mirrored to a rotating log file at
`.workspace_logs/workspace.log` (3 backups, 1MB each) — useful once the
popup is the primary interface and there's no terminal scrollback to
scroll back through. If the log directory can't be created (e.g. read-only
filesystem), the app falls back to console-only logging rather than
crashing over it.

## Publishing to GitHub

This repo is ready to push as-is — `.gitignore`, `LICENSE`, and the CI

workflow are already in place. From inside the project folder:

```bash
git init
git add .
git commit -m "Initial commit"
```

Then create the repo on GitHub (pick one):

```bash
# Option A: GitHub CLI, creates the repo and pushes in one step
gh repo create local-agent-force --source=. --public --push

# Option B: create an empty repo at github.com/new first, then:
git remote add origin https://github.com/YOUR_USERNAME/local-agent-force.git
git branch -M main
git push -u origin main
```

Once pushed, replace `YOUR_USERNAME/local-agent-force` in the badge URL at the top
of this file with your actual path, and fill in `[your name]` in
[LICENSE](LICENSE). The tests workflow will run automatically on that
first push — check the **Actions** tab on GitHub to confirm it's green.

## Troubleshooting

**Popup doesn't open / window creation fails.** The console fallback will
tell you why and offer platform-specific install hints. Run with the
inspector open to see the actual cause:

```bash
python main.py
# then right-click inside the window → "Inspect Element" → Console tab
```

**WSL specifically.** WSL only shows Linux GUI apps if WSLg is enabled
(Windows 11, or an updated Windows 10). From PowerShell:

```powershell
wsl --update
```

then restart WSL. If you're developing primarily in WSL but deploying to
Windows, it's often simplest to just run `main.py` with Windows-native
Python directly — that sidesteps the WSL GUI stack entirely.

**Ollama errors on startup.** Usually means the Ollama service isn't
running. Start it with `ollama serve` in another terminal, or confirm
`ollama` is on your `PATH`.

**`ollama` command not found.** Install from https://ollama.com.

## Privacy

`CREWAI_DISABLE_TELEMETRY` is set before crewai is imported. All model
calls go to your local Ollama instance (or wherever `OLLAMA_HOST` points) —
nothing is sent to a third-party API.

## License

MIT — see [LICENSE](LICENSE).
