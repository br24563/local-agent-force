"""Tests for main.py's Api class.

Uses the app_module/fake_roster fixtures from conftest.py, which install a
lightweight fake crewai before importing main.py fresh. Api.window stays
None throughout (pywebview genuinely isn't installed here either), which
exercises the same "no window" console-mode code paths Api already falls
back to in production — so these tests are checking real production
behavior, not a separate test-only branch.
"""


def _api_with_recorder(app_module):
    """Builds an Api with _push overridden to record calls instead of
    printing, so assertions don't need to parse stdout."""
    api = app_module.Api()
    pushed = []
    api._push = lambda sender, text: pushed.append((sender, text))
    return api, pushed


# ---- built-in commands -------------------------------------------------------
def test_help_command(app_module):
    api, pushed = _api_with_recorder(app_module)
    api._route("help", api._generation)
    assert pushed == [("system", app_module.HELP_TEXT)]


def test_unknown_mode_lists_valid_modes(app_module):
    api, pushed = _api_with_recorder(app_module)
    api._route("mode bogus", api._generation)
    sender, text = pushed[0]
    assert sender == "system"
    assert "Unsupported mode" in text
    assert "review" in text


def test_valid_mode_switch(app_module):
    api, pushed = _api_with_recorder(app_module)
    api._route("mode edit", api._generation)
    assert pushed == [("system", "Mode set to 'edit'.")]


def test_status_reports_no_uploads_initially(app_module):
    api, pushed = _api_with_recorder(app_module)
    api._route("status", api._generation)
    assert "No uploaded files" in pushed[0][1]


def test_not_ready_message_before_initialize(app_module):
    api, pushed = _api_with_recorder(app_module)
    api._handle_message("hello", api._generation)
    assert pushed == [("system", "Still starting up — one moment…")]


def test_not_ready_message_after_failed_init(app_module):
    api, pushed = _api_with_recorder(app_module)
    api.init_error = "boom"
    api._handle_message("hello", api._generation)
    assert "previously failed" in pushed[0][1]


# ---- uploads -----------------------------------------------------------------
def test_upload_command_stages_file(app_module, tmp_path):
    api, pushed = _api_with_recorder(app_module)
    target = tmp_path / "note.txt"
    target.write_text("hello")

    api._route(f"upload {target}", api._generation)

    staged = list(app_module.UPLOADS_DIR.glob("*"))
    assert [p.name for p in staged] == ["note.txt"]
    assert any("Uploaded" in text for _sender, text in pushed)


def test_list_uploads_after_staging(app_module, tmp_path):
    api, pushed = _api_with_recorder(app_module)
    target = tmp_path / "note.txt"
    target.write_text("hello")
    api._route(f"upload {target}", api._generation)

    pushed.clear()
    api._route("list uploads", api._generation)
    assert "note.txt" in pushed[0][1]


def test_clear_uploads(app_module, tmp_path):
    api, pushed = _api_with_recorder(app_module)
    target = tmp_path / "note.txt"
    target.write_text("hello")
    api._route(f"upload {target}", api._generation)

    pushed.clear()
    api._route("clear uploads", api._generation)
    assert list(app_module.UPLOADS_DIR.glob("*")) == []
    assert "cleared" in pushed[0][1].lower()


# ---- cancellation --------------------------------------------------------------
def test_cancel_when_idle_is_a_noop(app_module):
    api = app_module.Api()
    assert api.cancel_request() == {"status": "idle"}


def test_cancel_when_busy_bumps_generation_and_frees_ui(app_module):
    api, pushed = _api_with_recorder(app_module)
    api.busy = True
    gen_before = api._generation

    result = api.cancel_request()

    assert result == {"status": "cancelled"}
    assert api.busy is False
    assert api._generation == gen_before + 1
    assert any("Cancelled" in text for _sender, text in pushed)


# ---- direct-answer fast path ---------------------------------------------------
def test_answer_directly_uses_direct_model(app_module):
    api, pushed = _api_with_recorder(app_module)
    api.direct_model = app_module.LLM(model="fake")
    api._remember("user", "what's 2+2")

    api._answer_directly("what's 2+2", api._generation)

    assert any("FAKE_LLM_REPLY: what's 2+2" in text for _sender, text in pushed)


def test_answer_directly_discards_result_if_cancelled_mid_call(app_module):
    api, pushed = _api_with_recorder(app_module)
    api.direct_model = app_module.LLM(model="fake")
    stale_gen = api._generation
    api._generation += 1  # simulate a cancel/new request racing ahead

    api._answer_directly("what's 2+2", stale_gen)

    assert not any("assistant" == sender for sender, _text in pushed)


def test_route_dispatches_simple_prompt_to_direct_answer(app_module, fake_roster):
    api, pushed = _api_with_recorder(app_module)
    api.ready = True
    api.direct_model = app_module.LLM(model="fake")
    api.full_roster = fake_roster

    api._route("hi there", api._generation)

    assert any("FAKE_LLM_REPLY" in text for _sender, text in pushed)


# ---- full specialist pipeline ---------------------------------------------------
def test_run_agent_pipeline_selects_and_runs_specialists(app_module, fake_roster):
    api, pushed = _api_with_recorder(app_module)
    api.full_roster = fake_roster

    api._run_agent_pipeline("help me with sensor fusion kalman telemetry", api._generation)

    assert any("FAKE_CREW_RESULT" in text for sender, text in pushed if sender == "assistant")
    assert any("Selected specialists" in text for _sender, text in pushed)


def test_run_agent_pipeline_no_match_reports_clearly(app_module):
    api, pushed = _api_with_recorder(app_module)
    api.full_roster = []  # default is already [], but explicit for clarity

    api._run_agent_pipeline("anything at all", api._generation)

    assert any("No specialists could be matched" in text for _sender, text in pushed)


def test_edit_like_request_requires_confirmation(app_module, fake_roster):
    api, pushed = _api_with_recorder(app_module)
    api.full_roster = fake_roster
    api._confirm = lambda message: False  # simulate the user declining

    api._run_agent_pipeline("fix this regex pattern extraction bug", api._generation)

    assert any("not approved" in text for _sender, text in pushed)
    assert not any(sender == "assistant" for sender, _text in pushed)


def test_edit_like_request_proceeds_when_confirmed(app_module, fake_roster):
    api, pushed = _api_with_recorder(app_module)
    api.full_roster = fake_roster
    api._confirm = lambda message: True

    api._run_agent_pipeline("fix this regex pattern extraction bug", api._generation)

    assert any(sender == "assistant" for sender, _text in pushed)


def test_pipeline_result_discarded_if_cancelled_mid_run(app_module, fake_roster):
    api, pushed = _api_with_recorder(app_module)
    api.full_roster = fake_roster
    stale_gen = api._generation
    api._generation += 1  # simulate a cancel racing ahead of the (fake) crew run

    api._run_agent_pipeline("help me with sensor fusion kalman telemetry", stale_gen)

    assert not any(sender == "assistant" for sender, _text in pushed)


# ---- roster isolation between instances -----------------------------------------
def test_full_roster_is_not_shared_between_api_instances(app_module, fake_roster):
    """Regression test: full_roster used to be a module-level global that
    every Api instance (and every request thread) read/wrote, so setting it
    on one instance could silently affect another. It's now per-instance
    state (see Api.__init__), so two Api objects must stay independent."""
    api_one = app_module.Api()
    api_two = app_module.Api()

    api_one.full_roster = fake_roster

    assert api_one.full_roster == fake_roster
    assert api_two.full_roster == []


# ---- initialization ------------------------------------------------------------
def test_initialize_worker_success(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "resolve_local_ollama_model", lambda *a, **k: "fake-model:1b")
    api, pushed = _api_with_recorder(app_module)

    api._initialize_worker()

    assert api.ready is True
    assert api.init_error is None
    assert api.direct_model is not None
    assert api.full_roster  # non-empty — populated by the real get_mega_roster()
    assert any("Ready" in text and "fake-model:1b" in text for _sender, text in pushed)


def test_initialize_worker_failure_sets_init_error(app_module, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("ollama not running")

    monkeypatch.setattr(app_module, "resolve_local_ollama_model", boom)
    api, pushed = _api_with_recorder(app_module)

    api._initialize_worker()

    assert api.ready is False
    assert "ollama not running" in api.init_error
    assert any("Startup failed" in text for _sender, text in pushed)


# ---- standalone helper functions ------------------------------------------------
def test_wsl_detection_false_when_not_linux(app_module, tmp_path, monkeypatch):
    # No /proc/version at all (as on Windows/macOS) → not WSL.
    monkeypatch.chdir(tmp_path)
    assert app_module._looks_like_wsl_without_display() is False


def test_wsl_detection_true_when_wsl_and_no_display(app_module, monkeypatch):
    monkeypatch.setattr(
        app_module.Path, "read_text",
        lambda self, *a, **k: "Linux version ... Microsoft ..." if str(self) == "/proc/version" else "",
    )
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert app_module._looks_like_wsl_without_display() is True


def test_wsl_detection_false_when_display_present(app_module, monkeypatch):
    monkeypatch.setattr(
        app_module.Path, "read_text",
        lambda self, *a, **k: "Linux version ... Microsoft ..." if str(self) == "/proc/version" else "",
    )
    monkeypatch.setenv("DISPLAY", ":0")
    assert app_module._looks_like_wsl_without_display() is False


def test_pywebview_hint_mentions_webview2_on_windows(app_module, monkeypatch):
    monkeypatch.setattr(app_module.platform, "system", lambda: "Windows")
    assert "WebView2" in app_module._pywebview_install_hint()


def test_pywebview_hint_mentions_pyobjc_on_macos(app_module, monkeypatch):
    monkeypatch.setattr(app_module.platform, "system", lambda: "Darwin")
    assert "PyObjC" in app_module._pywebview_install_hint()


def test_pywebview_hint_mentions_apt_on_linux(app_module, monkeypatch):
    monkeypatch.setattr(app_module.platform, "system", lambda: "Linux")
    assert "apt install" in app_module._pywebview_install_hint()


# ---- conversation memory ---------------------------------------------------------
def test_history_accumulates_across_direct_answer_turns(app_module):
    api, pushed = _api_with_recorder(app_module)
    api.ready = True
    api.direct_model = app_module.LLM(model="fake")

    api._route("first question", api._generation)
    api._route("second question", api._generation)

    roles_and_content = [(turn["role"], turn["content"]) for turn in api.history]
    assert ("user", "first question") in roles_and_content
    assert ("user", "second question") in roles_and_content
    assert any(role == "assistant" for role, _content in roles_and_content)


def test_history_is_capped_at_max_history_messages(app_module):
    api, pushed = _api_with_recorder(app_module)
    api.ready = True
    api.direct_model = app_module.LLM(model="fake")

    for i in range(app_module.MAX_HISTORY_MESSAGES + 5):
        api._route(f"question {i}", api._generation)

    assert len(api.history) <= app_module.MAX_HISTORY_MESSAGES


def test_new_chat_clears_history(app_module):
    api, pushed = _api_with_recorder(app_module)
    api._remember("user", "something")
    api._remember("assistant", "a reply")

    api._route("new chat", api._generation)

    assert api.history == []
    assert any("cleared" in text.lower() for _sender, text in pushed)


def test_direct_answer_sends_prior_history_to_the_model(app_module):
    api, pushed = _api_with_recorder(app_module)
    api.ready = True

    sent_messages = []

    class RecordingLLM:
        def call(self, messages):
            sent_messages.append(messages)
            return "FAKE_LLM_REPLY: ok"

    api.direct_model = RecordingLLM()

    api._route("first turn", api._generation)
    api._route("second turn", api._generation)

    # The second call's messages should include the first turn's user+assistant
    # content, not just "second turn" in isolation.
    second_call_contents = [m["content"] for m in sent_messages[1]]
    assert "first turn" in second_call_contents
    assert "second turn" in second_call_contents


def test_pipeline_includes_history_in_task_descriptions(app_module, fake_roster, monkeypatch):
    captured_descriptions = []
    real_task = app_module.Task

    def recording_task(*args, **kwargs):
        captured_descriptions.append(kwargs.get("description", ""))
        return real_task(*args, **kwargs)

    monkeypatch.setattr(app_module, "Task", recording_task)

    api, pushed = _api_with_recorder(app_module)
    api.full_roster = fake_roster
    api._remember("user", "earlier question about sensor fusion")
    api._remember("assistant", "earlier answer about kalman filters")

    api._run_agent_pipeline("help me with sensor fusion kalman telemetry", api._generation)

    assert any("earlier question about sensor fusion" in desc for desc in captured_descriptions)


# ---- parallel/sequential toggle -----------------------------------------------
def test_force_sequential_disables_parallel_drafting(app_module, fake_roster, monkeypatch):
    monkeypatch.setattr(app_module, "FORCE_SEQUENTIAL", True)
    captured = []
    real_task = app_module.Task

    def recording_task(*args, **kwargs):
        captured.append(kwargs)
        return real_task(*args, **kwargs)

    monkeypatch.setattr(app_module, "Task", recording_task)

    api, pushed = _api_with_recorder(app_module)
    api.full_roster = fake_roster
    api._run_agent_pipeline("regex pattern sensor fusion kalman telemetry", api._generation)

    assert not any(kwargs.get("async_execution") for kwargs in captured)
    assert not any("drafting in parallel" in text for _sender, text in pushed)
