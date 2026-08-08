"""Entry point for the Local Workspace app.

Opens a pywebview popup (ui_template.html) that routes prompts to either a
fast single-model answer or a CrewAI specialist team (roster.py), running
against a local Ollama model. Falls back to a plain console REPL if
pywebview isn't available or can't create a window in the current
environment (see run_console() and main()).
"""
import json
import logging
import os
import platform
import sys
import threading
import time
from pathlib import Path
from typing import List, Optional

from ollama_utils import resolve_local_ollama_model
from routing import (
    dynamic_workforce_router,
    extract_workspace_targets,
    looks_simple,
    normalize_final_output,
    read_workspace_context,
    split_path_args,
    user_request_is_edit_like,
)
from uploads import clear_uploads, list_uploads_text, stage_uploads

# Make console output UTF-8 regardless of the host's default codepage —
# without this, printing emoji/arrows on a Windows terminal using a legacy
# codepage (cp1252 etc.) can raise UnicodeEncodeError and crash before
# anything useful happens. Not all streams support reconfigure() (e.g. some
# redirected/piped setups), so this is best-effort.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except (AttributeError, ValueError):
        pass

# Enforce absolute local privacy boundaries
os.environ["CREWAI_DISABLE_TELEMETRY"] = "True"
# litellm (CrewAI's LLM backend) requires *some* value in OPENAI_API_KEY even
# when every model is routed through a local Ollama endpoint below. This is
# never sent anywhere real — it only satisfies that check. If a task or agent
# is ever misconfigured to call an actual OpenAI-backed model, this fake key
# will make that call fail loudly instead of silently succeeding.
os.environ["OPENAI_API_KEY"] = "local"

# These three imports must come after the os.environ calls above — crewai
# reads CREWAI_DISABLE_TELEMETRY/OPENAI_API_KEY at import time.
try:
    from crewai import LLM, Crew, Task  # noqa: E402
except ImportError:
    print(
        "❌ Missing dependency: crewai.\n\n"
        "    pip install crewai\n\n"
        "(This project also expects a local Ollama install — see https://ollama.com)"
    )
    sys.exit(1)

try:
    from roster import RosterEntry, get_mega_roster  # noqa: E402 — roster.py imports crewai too
except ImportError:
    print("❌ Error: Could not find 'roster.py'. Ensure it is in the same directory as main.py.")
    sys.exit(1)

try:
    import webview  # noqa: E402 — kept alongside the other optional/guarded imports for readability
    WEBVIEW_AVAILABLE = True
except ImportError:
    webview = None
    WEBVIEW_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("workspace")

# Persistent file log alongside the console output — once the popup is the
# primary interface there's no terminal scrollback to go back and read, so
# exceptions/tracebacks (logger.exception calls throughout this file) need
# somewhere durable to land. Degrades to console-only logging if the
# directory can't be created (e.g. read-only filesystem) rather than
# crashing the app over a logging nicety.
try:
    from logging.handlers import RotatingFileHandler

    _log_dir = Path.cwd() / ".workspace_logs"
    _log_dir.mkdir(parents=True, exist_ok=True)
    _file_handler = RotatingFileHandler(
        _log_dir / "workspace.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    _file_handler.setLevel(logging.INFO)
    _file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(_file_handler)
except OSError:
    logger.warning("Could not set up file logging — continuing with console output only.")

SCRIPT_DIR = Path(__file__).resolve().parent
CURRENT_FILE = Path(__file__).resolve()

# Respects Ollama's own OLLAMA_HOST convention if it's set (e.g. Ollama
# running in a container, on a different machine, or a non-default port),
# and otherwise defaults to the standard local endpoint.
OLLAMA_BASE_URL = os.environ.get("OLLAMA_HOST") or "http://localhost:11434"
if not OLLAMA_BASE_URL.startswith(("http://", "https://")):
    OLLAMA_BASE_URL = f"http://{OLLAMA_BASE_URL}"

UPLOADS_DIR = Path.cwd() / ".workspace_uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOADS_PER_REQUEST = 100
# Per-file and total-batch size caps for staged uploads — without these, a
# single large file (or a folder upload that happens to sweep one up) could
# get copied into the context sent to a local model with no limit at all.
# Defaults are generous for source/text files but not unbounded; override
# via env vars for a workflow that legitimately needs larger inputs.
MAX_UPLOAD_FILE_BYTES = int(os.environ.get("WORKSPACE_MAX_UPLOAD_FILE_MB", "25")) * 1_000_000
MAX_UPLOAD_TOTAL_BYTES = int(os.environ.get("WORKSPACE_MAX_UPLOAD_TOTAL_MB", "200")) * 1_000_000
WORKSPACE_ROOT = Path.cwd().resolve()

# Model selection: override with WORKSPACE_MODEL / WORKSPACE_MODEL_FALLBACKS
# env vars (comma-separated) without editing code, e.g. for a machine with
# more RAM that can run a bigger model.
PREFERRED_MODEL = os.environ.get("WORKSPACE_MODEL", "qwen2.5:3b")
FALLBACK_MODELS = [
    m.strip() for m in os.environ.get("WORKSPACE_MODEL_FALLBACKS", "llama3.1,phi3").split(",") if m.strip()
]

VALID_MODES = {
    "ask", "upload", "review", "summarize", "explain",
    "plan", "edit", "compare", "search", "run",
}

# How many recent messages (user+assistant turns combined) to keep and feed
# back into both the direct-answer path and the specialist pipeline. Keeps
# multi-turn context without letting it grow unbounded — override via env
# var if you want more/less memory.
MAX_HISTORY_MESSAGES = int(os.environ.get("WORKSPACE_HISTORY_MESSAGES", "12"))

# Whether CrewAI's async_execution parallelism actually helps depends on
# whether the local Ollama server serves concurrent requests or just queues
# them — that can't be verified without a real Ollama install measuring
# real wall-clock time, so it's not assumed here either way. Set this to
# measure it yourself: run the same multi-specialist prompt with and
# without it and compare "Completed in Xm Ys" between runs.
FORCE_SEQUENTIAL = os.environ.get("WORKSPACE_FORCE_SEQUENTIAL", "").strip().lower() in ("1", "true", "yes")

HELP_TEXT = (
    "Available commands:\n"
    "  help                    Show this command guide\n"
    "  upload [path] [path]    Upload files, or open a picker with no path\n"
    "                          (or click the + button)\n"
    "  list uploads            List files currently staged for upload\n"
    "  status                  Show staged upload state and current mode\n"
    "  clear uploads           Remove all staged uploads\n"
    "  new chat                Clear conversation history and start fresh\n"
    "  review / summarize / explain / plan / edit / compare / search / run\n"
    "                          Switch workflow mode\n"
    "  mode <name>             Select a workflow mode directly\n"
    "  exit                    Close the window\n\n"
    "Short, general questions get answered directly. Longer or more specific\n"
    "requests automatically bring in the matching specialist team. Recent\n"
    "conversation history is remembered across messages until 'new chat'."
)

def _load_ui_template() -> str:
    """Locates ui_template.html across both ways this app can end up
    running:
    - cloned/editable: sits right next to main.py (SCRIPT_DIR)
    - `pip install .` (non-editable): setuptools' data-files config places
      it at sys.prefix, *not* next to main.py in site-packages — verified
      by actually building and installing the wheel, not assumed.
    """
    candidates = [
        SCRIPT_DIR / "ui_template.html",
        Path(sys.prefix) / "ui_template.html",
    ]
    for candidate in candidates:
        try:
            return candidate.read_text(encoding="utf-8")
        except OSError:
            continue
    print(
        "❌ Error: Could not find 'ui_template.html'. Looked in:\n"
        + "\n".join(f"  - {c}" for c in candidates)
    )
    sys.exit(1)


HTML = _load_ui_template()

# =====================================================================
# 🖥️ PYWEBVIEW BRIDGE — everything the popup UI calls into
# =====================================================================
class Api:
    """The pywebview JS-API bridge. Every public method here is callable
    from ui_template.html as `pywebview.api.<method>(...)`. Also usable with
    no window bound at all (see run_console()), in which case the same
    routing logic drives a plain terminal REPL instead."""

    def __init__(self) -> None:
        self.window = None  # type: Optional["webview.Window"]
        self.ready: bool = False
        self.init_error: Optional[str] = None
        self.direct_model = None  # type: Optional[LLM]  # set by initialize(); used for the 'broad' fast path
        self._generation: int = 0  # bumped on every new request and on cancel; invalidates in-flight results
        self.busy: bool = False    # True only while an actual message pipeline is running (not during startup)
        self.history: List[dict] = []  # recent {"role", "content"} turns, capped at MAX_HISTORY_MESSAGES
        # Instance state rather than a module-level global: main.py used to
        # populate a module global `full_roster` from the background init
        # thread, which two Api instances (e.g. across tests, or in any
        # future multi-window scenario) would silently share and race on.
        # Owning it per-instance removes that hazard entirely.
        self.full_roster: List["RosterEntry"] = []

    def bind(self, window: "webview.Window") -> None:
        self.window = window

    # ---- low-level UI push helpers -----------------------------------
    # Every one of these degrades to plain print()/input() when there's no
    # window bound, so the same Api drives both the popup and the console
    # fallback in run_console() below.
    def _push(self, sender: str, text: str) -> None:
        """Append a chat message. `sender` is 'user', 'assistant', or 'system'."""
        if not self.window:
            label = {"user": "you", "assistant": "assistant", "system": "•"}.get(sender, sender)
            print(f"\n[{label}] {text}")
            return
        self.window.evaluate_js(
            f"appendMessage({json.dumps(sender)}, {json.dumps(text)})"
        )

    def _set_busy(self, busy: bool) -> None:
        if not self.window:
            return
        self.window.evaluate_js(f"setBusy({'true' if busy else 'false'})")

    def _confirm(self, message: str) -> bool:
        """Shows the in-page confirmation modal and blocks until answered
        (evaluate_js awaits the JS Promise askConfirm() returns), or falls
        back to a plain console prompt when there's no window."""
        if not self.window:
            print(f"\n{message}")
            try:
                decision = input("Proceed? [y/N]: ").strip().lower()
            except EOFError:
                return False
            return decision in ("y", "yes")
        result = self.window.evaluate_js(f"askConfirm({json.dumps(message)})")
        return bool(result)

    # ---- lifecycle -----------------------------------------------------
    def initialize(self) -> dict:
        """Called by the page once it's loaded; resolves the local model and
        builds the agent roster in the background so the window opens instantly."""
        threading.Thread(target=self._initialize_worker, daemon=True).start()
        return {"status": "started"}

    def _initialize_worker(self) -> None:
        try:
            self._push("system", "Setting up local models…")
            model_name = resolve_local_ollama_model(PREFERRED_MODEL, FALLBACK_MODELS)
            planner_model = LLM(model=f"ollama/{model_name}", base_url=OLLAMA_BASE_URL)
            editor_model = LLM(model=f"ollama/{model_name}", base_url=OLLAMA_BASE_URL)
            self.full_roster = get_mega_roster(planner_model, editor_model)
            self.direct_model = editor_model
            self.ready = True
            self._push("system", f"Ready — using local model '{model_name}'. Type 'help' for commands.")
        except Exception as exc:
            logger.exception("Startup failed")
            self.init_error = str(exc)
            self._push(
                "system",
                f"Startup failed: {exc}\n\n"
                "Common cause: Ollama isn't running. Start it with 'ollama serve' "
                "in another terminal (or check it's on your PATH), then restart this app.",
            )
        finally:
            self._set_busy(False)

    def close_app(self) -> dict:
        if self.window:
            self.window.destroy()
        return {"status": "closing"}

    # ---- conversation memory ---------------------------------------------
    def _remember(self, role: str, content: str) -> None:
        self.history.append({"role": role, "content": content})
        if len(self.history) > MAX_HISTORY_MESSAGES:
            self.history = self.history[-MAX_HISTORY_MESSAGES:]

    def _clear_history(self) -> str:
        self.history = []
        return "Conversation history cleared."

    # ---- message entry point -------------------------------------------
    def send_message(self, text: str) -> dict:
        self._generation += 1
        my_gen = self._generation
        threading.Thread(target=self._handle_message, args=(text, my_gen), daemon=True).start()
        return {"status": "queued"}

    def cancel_request(self) -> dict:
        """Called by the button that replaces Send while a request is
        in-flight. A blocking model call already in progress can't be force-
        stopped from here — there's no interrupt hook into litellm/Ollama's
        HTTP call — so this works by invalidating the generation token
        instead: the background thread keeps running to completion, but
        every gen-checked push below is skipped, so nothing stale reaches
        the chat, and the UI is freed up immediately."""
        if not self.busy:
            return {"status": "idle"}
        self._generation += 1
        self.busy = False
        self._push(
            "system",
            "Cancelled. A model call already in progress can't be force-stopped, so it may "
            "keep running briefly in the background, but its result won't be shown.",
        )
        self._set_busy(False)
        return {"status": "cancelled"}

    def _handle_message(self, text: str, my_gen: int) -> None:
        if not self.ready:
            if self.init_error:
                self._push("system", "Startup previously failed — fix the issue above and restart the app.")
            else:
                self._push("system", "Still starting up — one moment…")
            return
        self.busy = True
        self._set_busy(True)
        try:
            self._route(text, my_gen)
        except Exception as exc:
            if my_gen == self._generation:
                logger.exception("Error handling message")
                self._push("system", f"Error: {exc}")
        finally:
            if my_gen == self._generation:
                self.busy = False
                self._set_busy(False)

    def _route(self, user_goal: str, my_gen: int) -> None:
        """Dispatch a single message: built-in commands first, then either
        the fast direct-answer path or the full specialist pipeline."""
        text_lower = user_goal.strip().lower()

        if text_lower in ("help", "?"):
            self._push("system", HELP_TEXT)
            return
        if text_lower == "status":
            self._push("system", "Upload staging area:\n" + self._list_uploads_text())
            return
        if text_lower in ("clear uploads", "clear upload"):
            self._push("system", self._clear_uploads())
            return
        if text_lower in ("list uploads", "uploaded files", "show uploads"):
            self._push("system", self._list_uploads_text())
            return
        if text_lower in ("review", "summarize", "explain", "plan", "edit", "compare", "search", "run"):
            self._push("system", f"Mode set to '{text_lower}'. Upload files or ask a direct question to continue.")
            return
        if text_lower.startswith("mode "):
            mode_name = text_lower.split("mode ", 1)[1].strip()
            if mode_name in VALID_MODES:
                self._push("system", f"Mode set to '{mode_name}'.")
            else:
                self._push("system", "Unsupported mode. Use one of: " + ", ".join(sorted(VALID_MODES)))
            return
        if text_lower in ("new chat", "clear chat", "reset"):
            self._push("system", self._clear_history())
            return
        if text_lower in ("exit", "quit"):
            self._push("system", "Closing workspace…")
            self.close_app()
            return
        if text_lower.startswith("upload"):
            self._handle_upload(user_goal)
            return
        if not user_goal.strip():
            return

        self._remember("user", user_goal)

        if user_request_is_edit_like(user_goal) or not looks_simple(user_goal, self.full_roster):
            self._run_agent_pipeline(user_goal, my_gen)
        else:
            self._answer_directly(user_goal, my_gen)

    def _answer_directly(self, user_goal: str, my_gen: int) -> None:
        """The 'broad' fast path: a single plain completion, no Task/Crew
        overhead and no specialist selection. Falls back to the full
        pipeline if the direct call itself fails for any reason."""
        self._push("system", "Answering directly…")
        try:
            # _route() only reaches here once self.ready is True, which is
            # only set alongside direct_model in _initialize_worker — so
            # this should never actually be None. Asserting makes that
            # invariant explicit instead of risking a silent AttributeError.
            assert self.direct_model is not None, "direct_model used before initialize() completed"
            system_message = {
                "role": "system",
                "content": (
                    "You are a concise local assistant. Answer directly and plainly "
                    "in a sentence or two unless the question clearly needs more. "
                    "No headings, no bullet outlines, no filler."
                ),
            }
            # self.history already ends with this turn's user message — it
            # was recorded in _route() before dispatch — so this sends the
            # full recent conversation, not just the latest message.
            messages = [system_message] + self.history
            response_text = self.direct_model.call(messages)
        except Exception:
            if my_gen != self._generation:
                return  # cancelled while the model was responding
            logger.exception("Direct-answer call failed; falling back to the specialist pipeline")
            self._push("system", "Quick-answer path failed — routing to the full specialist team instead.")
            self._run_agent_pipeline(user_goal, my_gen)
            return
        if my_gen != self._generation:
            return  # cancelled while the model was responding; discard the stale result
        final_answer = normalize_final_output(response_text)
        self._remember("assistant", final_answer)
        self._push("assistant", final_answer)

    # ---- uploads ---------------------------------------------------------
    def _list_uploads_text(self) -> str:
        return list_uploads_text(UPLOADS_DIR)

    def _clear_uploads(self) -> str:
        return clear_uploads(UPLOADS_DIR)

    def _handle_upload(self, user_goal: str) -> None:
        text = user_goal.strip()
        if text.lower() == "upload":
            if self.window:
                picked = self.window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=True)
                if not picked:
                    self._push("system", "Upload was cancelled or no files were selected.")
                    return
                raw_paths = list(picked)
            else:
                try:
                    typed = input("Enter file or folder path(s) to upload (space-separated): ").strip()
                except EOFError:
                    typed = ""
                if not typed:
                    self._push("system", "Upload failed: no file path was provided.")
                    return
                raw_paths = split_path_args(typed)
        else:
            raw_payload = text[len("upload "):].strip()
            raw_paths = split_path_args(raw_payload)

        self._process_upload_paths(raw_paths)

    def _process_upload_paths(self, raw_paths: List[str]) -> None:
        """Stage the given files/folders and post a summary. Shared by the
        text 'upload' command, the console prompt, and the attach-button
        file picker."""
        messages, _ = stage_uploads(
            raw_paths,
            UPLOADS_DIR,
            MAX_UPLOADS_PER_REQUEST,
            max_file_bytes=MAX_UPLOAD_FILE_BYTES,
            max_total_bytes=MAX_UPLOAD_TOTAL_BYTES,
        )
        self._push("system", "\n".join(messages) if messages else "Nothing was uploaded.")

    def pick_files(self) -> dict:
        """Called by the + menu's 'Attach files…' option — opens a native
        multi-file picker directly, without going through the text command."""
        threading.Thread(target=self._pick_files_worker, daemon=True).start()
        return {"status": "queued"}

    def _pick_files_worker(self) -> None:
        if not self.window:
            self._push("system", "The file picker needs the popup window — use 'upload <path>' in console mode.")
            return
        self._set_busy(True)
        try:
            picked = self.window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=True)
            if not picked:
                self._push("system", "Upload was cancelled or no files were selected.")
                return
            self._process_upload_paths(list(picked))
        except Exception as exc:
            logger.exception("File picker failed")
            self._push("system", f"File picker failed: {exc}")
        finally:
            self._set_busy(False)

    # ---- the actual agent workflow ---------------------------------------
    def _run_agent_pipeline(self, user_goal: str, my_gen: int) -> None:
        """Runs the full CrewAI specialist pipeline for one request: routes
        to a team, gates edit-like requests behind confirmation, runs the
        drafters (in parallel when there's more than one), then a synthesis
        pass, and posts the final result if this request hasn't been
        superseded or cancelled in the meantime."""
        workspace_targets = extract_workspace_targets(user_goal, WORKSPACE_ROOT, current_file=CURRENT_FILE)
        workspace_context = read_workspace_context(user_goal, WORKSPACE_ROOT, current_file=CURRENT_FILE)
        if workspace_context:
            self._push("system", "Reading code context from referenced workspace files…")

        # self.history already ends with this turn's user message (recorded
        # in _route() before dispatch). Exclude that last entry here since
        # it's already stated explicitly in each task's description below —
        # this is just the *prior* turns for continuity.
        history_context = "\n".join(
            f"{turn['role']}: {turn['content']}" for turn in self.history[:-1]
        )

        if user_request_is_edit_like(user_goal):
            files_list = "\n".join(f"- {p}" for p in workspace_targets) if workspace_targets else \
                "(no specific files matched — this applies to the general request)"
            approved = self._confirm(
                f"This looks like an edit request:\n\n\"{user_goal}\"\n\n"
                f"Files that may be touched:\n{files_list}\n\nProceed?"
            )
            if not approved:
                self._push("system", "Edit not approved — no changes made.")
                return

        strike_team = dynamic_workforce_router(user_goal, self.full_roster)
        if not strike_team:
            self._push(
                "system",
                "No specialists could be matched to that request. Try rephrasing, or be more specific.",
            )
            return

        # The router appends a writing/synthesis specialist last, when one is
        # found. That agent needs everyone else's output, so it can't start
        # until they're done — but the technical drafters ahead of it don't
        # depend on each other, so they can run concurrently.
        if strike_team[-1].role.endswith("Specialist"):
            parallel_workers, synthesis_worker = strike_team[:-1], strike_team[-1]
        else:
            parallel_workers, synthesis_worker = strike_team, None

        run_in_parallel = len(parallel_workers) > 1 and not FORCE_SEQUENTIAL
        self._push(
            "system",
            "Selected specialists: " + ", ".join(worker.role for worker in strike_team)
            + (" (drafting in parallel)" if run_in_parallel else ""),
        )

        def build_task(worker, is_synthesis, context_tasks=None):
            if is_synthesis:
                desc = (
                    f'Organize and refine the technical material to directly address: "{user_goal}". '
                    f'Produce a concise, executive-style final response with professional wording. '
                    f'Use plain prose and minimal formatting. Do not add outline headings, decorative separators, '
                    f'or repetitive markdown framing.'
                )
                expected = "A concise, professional, executive-style response with no decorative outline formatting."
            else:
                desc = (
                    f'Generate the technical implementation or analysis needed for: "{user_goal}". '
                    f'Focus on accurate, directly usable domain-specific output and keep the final answer concise.'
                )
                expected = "Accurate, production-ready technical output with concise presentation."

            if workspace_context:
                desc += (
                    f'\n\nRelevant workspace code context to incorporate when forming the answer:\n'
                    f'{workspace_context}'
                )
            if history_context:
                desc += (
                    f'\n\nRecent conversation for context (most recent last):\n'
                    f'{history_context}'
                )

            kwargs = {"description": desc, "expected_output": expected, "agent": worker}
            if not is_synthesis and run_in_parallel:
                # Lets the crew move on to kicking off the next drafter
                # immediately instead of waiting for this one to finish.
                kwargs["async_execution"] = True
            if context_tasks:
                # Forces this task to wait for — and read — the listed
                # tasks' outputs before it runs, even though they're async.
                kwargs["context"] = context_tasks
            return Task(**kwargs)

        task_pipeline = [build_task(worker, is_synthesis=False) for worker in parallel_workers]
        if synthesis_worker:
            task_pipeline.append(
                build_task(synthesis_worker, is_synthesis=True, context_tasks=task_pipeline or None)
            )

        stable_crew = Crew(agents=strike_team, tasks=task_pipeline, verbose=False)

        start_time = time.time()
        try:
            result = stable_crew.kickoff()
        except Exception as exc:
            if my_gen != self._generation:
                return  # cancelled while the crew was running
            logger.exception("Crew execution failed")
            self._push("system", f"The specialist workflow failed to complete: {exc}")
            return
        elapsed = time.time() - start_time

        if my_gen != self._generation:
            return  # cancelled while the crew was running; discard the stale result

        final_answer = normalize_final_output(result)
        self._remember("assistant", final_answer)
        self._push("assistant", final_answer)
        self._push("system", f"Completed in {int(elapsed // 60)}m {int(elapsed % 60)}s")


# =====================================================================
# 🔄 STARTUP — GUI popup with a console fallback for any environment
# =====================================================================
def _looks_like_wsl_without_display() -> bool:
    """WSL (even WSL2) only shows Linux GUI apps if WSLg is enabled, which
    needs Windows 11 or an updated Windows 10, plus 'wsl --update'. Without
    it there's no DISPLAY/WAYLAND_DISPLAY at all, and any GTK/WebKit window
    creation will fail. Detect that case so we can explain it instead of
    just dumping a Tcl/GTK error."""
    try:
        version_info = Path("/proc/version").read_text().lower()
    except OSError:
        return False
    if "microsoft" not in version_info:
        return False
    return not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def run_console() -> None:
    """Text-mode fallback with the exact same commands and routing as the
    popup — used whenever pywebview isn't installed, WSL has no graphical
    session available, or window creation fails for any other reason. This
    guarantees the app is runnable even on a bare WSL Ubuntu install with no
    GUI stack at all."""
    print("Local multi-domain workspace ready. (console mode — no popup UI)")
    print(HELP_TEXT)

    api = Api()
    api._initialize_worker()  # synchronous here; no window to open early
    if not api.ready:
        print("\nExiting — resolve the startup error above and re-run.")
        return

    while True:
        try:
            user_goal = input("\n📝 What would you like to work on?\n> ")
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            return

        if user_goal.strip().lower() in ("exit", "quit"):
            print("Goodbye!")
            return

        try:
            api._route(user_goal, api._generation)
        except Exception:
            logger.exception("Error handling message")
            print("❌ Something went wrong handling that request — see the log above.")


def _pywebview_install_hint() -> str:
    system = platform.system()
    if system == "Windows":
        return (
            "  pip install pywebview\n"
            "Windows uses the built-in WebView2 runtime, present on most\n"
            "Windows 10/11 installs. If it's missing, get it from:\n"
            "  https://developer.microsoft.com/microsoft-edge/webview2/\n"
        )
    if system == "Darwin":
        return (
            "  pip install pywebview\n"
            "On macOS this needs PyObjC, which pip normally pulls in "
            "automatically. If window creation still fails, try:\n"
            "  pip install pywebview pyobjc\n"
        )
    return (
        "  pip install pywebview\n"
        "On Linux/WSL you'll also need a WebKit backend, e.g.:\n"
        "  sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1\n"
        "(package name may be gir1.2-webkit2-4.0 on some Ubuntu versions)\n"
    )


def main() -> None:
    print(f"Workspace root: {WORKSPACE_ROOT}")
    print(f"Ollama endpoint: {OLLAMA_BASE_URL}")

    if not WEBVIEW_AVAILABLE:
        print(
            "pywebview isn't installed, so the popup UI can't start.\n"
            + _pywebview_install_hint()
            + "Continuing in console mode for now.\n"
        )
        run_console()
        return

    if _looks_like_wsl_without_display():
        print(
            "This looks like WSL with no graphical session available "
            "(no DISPLAY or WAYLAND_DISPLAY set).\n"
            "To get the popup working: from PowerShell on Windows, run\n"
            "  wsl --update\n"
            "then restart WSL. That enables WSLg (needs Windows 11, or an\n"
            "updated Windows 10), which lets Linux GUI apps like this one\n"
            "show up as native windows.\n"
            "Continuing in console mode for now.\n"
        )
        run_console()
        return

    api = Api()
    try:
        window = webview.create_window(
            "Local Workspace",
            html=HTML,
            js_api=api,
            width=420,
            height=640,
            min_size=(360, 480),
            frameless=True,
            easy_drag=False,
            background_color="#FAF9F6",
        )
        api.bind(window)
        # debug=True enables the WebKit inspector — on the GTK/WSL backend,
        # right-click anywhere in the window and choose "Inspect Element" to
        # open it. The Console tab will show CSS parse errors or JS
        # exceptions, which is the fastest way to see what's actually wrong
        # instead of guessing from a description.
        webview.start(debug=True)
    except Exception as exc:
        logger.exception("Could not start the popup UI")
        print(
            f"\n❌ Could not start the popup UI ({exc}).\n"
            + _pywebview_install_hint()
            + "Falling back to console mode.\n"
        )
        run_console()


if __name__ == "__main__":
    main()
