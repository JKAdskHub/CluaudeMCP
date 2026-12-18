from __future__ import annotations

from pathlib import Path


class PathValidationError(ValueError):
    pass


def validate_pdf_path(raw_path: str) -> Path:
    """Resolve and validate a user-supplied PDF path (no shell, no traversal)."""
    if not raw_path or not isinstance(raw_path, str):
        raise PathValidationError("Path must be a non-empty string")

    trimmed = raw_path.strip()
    if "\x00" in trimmed:
        raise PathValidationError("Invalid path")

    path = Path(trimmed).expanduser()
    try:
        resolved = path.resolve(strict=False)
    except OSError as exc:
        raise PathValidationError("Could not resolve path") from exc

    if not resolved.is_file():
        raise PathValidationError(f"Not a file: {resolved}")

    if resolved.suffix.lower() != ".pdf":
        raise PathValidationError("Only PDF files are supported")

    return resolved


def validate_output_directory(raw_path: str | None) -> Path:
    """Resolve a directory for chart output; create it if missing."""
    if raw_path is None or not str(raw_path).strip():
        base = Path.home() / "cc-statement-reports"
    else:
        trimmed = str(raw_path).strip()
        if "\x00" in trimmed:
            raise PathValidationError("Invalid path")
        base = Path(trimmed).expanduser()

    try:
        resolved = base.resolve()
    except OSError as exc:
        raise PathValidationError("Could not resolve output directory") from exc

    resolved.mkdir(parents=True, exist_ok=True)
    if not resolved.is_dir():
        raise PathValidationError(f"Not a directory: {resolved}")
    return resolved