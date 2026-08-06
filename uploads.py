"""File-upload staging — pure logic, no crewai/pywebview dependency.

Copies user-referenced files/folders into a staging directory that gets
included in agent context. Kept separate from main.py's Api class so the
cap-enforcement and path-resolution logic can be unit tested directly.
"""
import shutil
from pathlib import Path
from typing import List, Optional, Tuple


def stage_uploads(
    raw_paths: List[str],
    uploads_dir: Path,
    max_uploads: int,
    cwd: Optional[Path] = None,
) -> Tuple[List[str], bool]:
    """Copy the given files/folders into uploads_dir. Returns
    (status_messages, uploaded_any). max_uploads is enforced across the
    *whole* batch — passing several folders that are each under the limit
    can't be used to upload more files than the cap allows in total."""
    cwd = cwd or Path.cwd()
    if not raw_paths:
        return (["Upload failed: no file path was provided."], False)

    messages: List[str] = []
    all_candidates: List[Path] = []
    for raw_path in raw_paths:
        source_path = Path(raw_path).expanduser()
        if not source_path.is_absolute():
            source_path = (cwd / source_path).resolve()

        if source_path.is_dir():
            all_candidates.extend(sorted(p for p in source_path.rglob("*") if p.is_file()))
        else:
            all_candidates.append(source_path)

    if len(all_candidates) > max_uploads:
        messages.append(
            f"This request covers {len(all_candidates)} files. Uploading only the first {max_uploads}."
        )
        all_candidates = all_candidates[:max_uploads]

    uploaded_any = False
    for candidate in all_candidates:
        if not candidate.exists() or not candidate.is_file():
            messages.append(f"Upload failed: '{candidate}' does not resolve to an existing file.")
            continue

        target_path = uploads_dir / candidate.name
        counter = 1
        while target_path.exists():
            target_path = uploads_dir / f"{candidate.stem}_{counter}{candidate.suffix}"
            counter += 1

        try:
            shutil.copy2(candidate, target_path)
        except OSError as exc:
            messages.append(f"Upload failed for '{candidate}': {exc}")
            continue

        messages.append(f"Uploaded '{candidate.name}'.")
        uploaded_any = True

    if uploaded_any:
        messages.append("You can now refer to these uploaded files in follow-up requests.")
    return messages, uploaded_any


def list_uploads_text(uploads_dir: Path) -> str:
    uploaded = sorted(uploads_dir.glob("*"))
    if not uploaded:
        return "No uploaded files are currently staged."
    lines = ["Staged uploaded files:"] + [f"  - {item.name}" for item in uploaded]
    return "\n".join(lines)


def clear_uploads(uploads_dir: Path) -> str:
    uploaded = sorted(uploads_dir.glob("*"))
    if not uploaded:
        return "No uploaded files are staged to clear."
    for item in uploaded:
        if item.is_file():
            item.unlink()
        else:
            shutil.rmtree(item, ignore_errors=True)
    return "Staged uploads were cleared."
