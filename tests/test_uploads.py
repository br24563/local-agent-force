"""Tests for uploads.py — filesystem-only, no crewai/pywebview/Ollama needed."""
from pathlib import Path

from uploads import clear_uploads, list_uploads_text, stage_uploads


def _make_files(dirpath: Path, count: int, prefix: str = "f"):
    for i in range(count):
        (dirpath / f"{prefix}{i}.txt").write_text("x")


def test_stage_uploads_copies_single_file(tmp_path):
    src = tmp_path / "src.txt"
    src.write_text("hello")
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()

    messages, uploaded_any = stage_uploads([str(src)], uploads_dir, max_uploads=10)

    assert uploaded_any is True
    assert (uploads_dir / "src.txt").read_text() == "hello"
    assert any("Uploaded" in m for m in messages)


def test_stage_uploads_dedupes_name_collisions(tmp_path):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()
    (uploads_dir / "src.txt").write_text("existing")

    src = tmp_path / "src.txt"
    src.write_text("new content")

    stage_uploads([str(src)], uploads_dir, max_uploads=10)

    assert (uploads_dir / "src.txt").read_text() == "existing"
    assert (uploads_dir / "src_1.txt").read_text() == "new content"


def test_stage_uploads_no_paths_returns_failure_message():
    messages, uploaded_any = stage_uploads([], Path("/tmp"), max_uploads=10)
    assert uploaded_any is False
    assert "no file path" in messages[0].lower()


def test_stage_uploads_missing_file_reports_failure(tmp_path):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()
    messages, uploaded_any = stage_uploads([str(tmp_path / "nope.txt")], uploads_dir, max_uploads=10)
    assert uploaded_any is False
    assert any("does not resolve to an existing file" in m for m in messages)


def test_stage_uploads_enforces_cap_globally_across_multiple_folders(tmp_path):
    """Regression test: the cap used to be applied per source path, so two
    folders each just under the limit could together exceed it. It must now
    be enforced once across the whole batch."""
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()

    folder_a = tmp_path / "a"
    folder_b = tmp_path / "b"
    folder_a.mkdir()
    folder_b.mkdir()
    _make_files(folder_a, 6, prefix="a")
    _make_files(folder_b, 6, prefix="b")
    # 6 + 6 = 12 files total, each folder individually under a cap of 10.

    messages, uploaded_any = stage_uploads([str(folder_a), str(folder_b)], uploads_dir, max_uploads=10)

    staged = list(uploads_dir.glob("*"))
    assert len(staged) == 10
    assert any("Uploading only the first 10" in m for m in messages)
    assert uploaded_any is True


def test_stage_uploads_skips_file_over_per_file_limit(tmp_path):
    src = tmp_path / "big.txt"
    src.write_text("x" * 1000)
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()

    messages, uploaded_any = stage_uploads(
        [str(src)], uploads_dir, max_uploads=10, max_file_bytes=500
    )

    assert uploaded_any is False
    assert list(uploads_dir.glob("*")) == []
    assert any("exceeds the per-file limit" in m for m in messages)


def test_stage_uploads_enforces_total_byte_cap_across_files(tmp_path):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    # Three 400-byte files; a 1000-byte total cap should let the first two
    # through (800 bytes) and skip the third (would push total to 1200).
    for name in ("a.txt", "b.txt", "c.txt"):
        (src_dir / name).write_text("x" * 400)

    messages, uploaded_any = stage_uploads(
        [str(src_dir)], uploads_dir, max_uploads=10, max_total_bytes=1000
    )

    staged = list(uploads_dir.glob("*"))
    assert len(staged) == 2
    assert uploaded_any is True
    assert any("total upload limit" in m for m in messages)


def test_stage_uploads_with_no_size_limits_behaves_as_before(tmp_path):
    src = tmp_path / "src.txt"
    src.write_text("hello")
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()

    messages, uploaded_any = stage_uploads([str(src)], uploads_dir, max_uploads=10)

    assert uploaded_any is True
    assert (uploads_dir / "src.txt").read_text() == "hello"


def test_list_uploads_text_empty(tmp_path):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()
    assert "No uploaded files" in list_uploads_text(uploads_dir)


def test_list_uploads_text_lists_staged_files(tmp_path):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()
    (uploads_dir / "one.txt").write_text("x")
    (uploads_dir / "two.txt").write_text("x")
    text = list_uploads_text(uploads_dir)
    assert "one.txt" in text
    assert "two.txt" in text


def test_clear_uploads_removes_all_staged_files(tmp_path):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()
    (uploads_dir / "one.txt").write_text("x")
    (uploads_dir / "sub").mkdir()
    (uploads_dir / "sub" / "two.txt").write_text("x")

    clear_uploads(uploads_dir)

    assert list(uploads_dir.glob("*")) == []


def test_clear_uploads_empty_dir_reports_nothing_to_clear(tmp_path):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()
    result = clear_uploads(uploads_dir)
    assert "nothing" in result.lower() or "no" in result.lower()
