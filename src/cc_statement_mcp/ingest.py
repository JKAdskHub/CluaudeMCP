from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from cc_statement_mcp.gmail_fetch import (
    build_gmail_query,
    fetch_statement_pdfs_from_gmail,
    format_gmail_fetch_summary,
    gmail_configured,
)
from cc_statement_mcp.pdf_unlock import PdfPasswordRequired, prepare_pdf_for_reading
from cc_statement_mcp.security import PathValidationError, validate_pdf_path


@dataclass
class IngestResult:
    ready_paths: list[Path]
    unlocked_dir: Path
    warnings: list[str]
    passwords_needed: list[str]
    gmail_summary: str | None = None


def _resolve_optional_paths(raw_paths: list[str] | None) -> list[Path]:
    if not raw_paths:
        return []
    resolved: list[Path] = []
    for raw in raw_paths:
        resolved.append(validate_pdf_path(raw))
    return resolved


def ingest_statement_pdfs(
    *,
    pdf_paths: list[str] | None = None,
    gmail_attachment_paths: list[str] | None = None,
    fetch_from_gmail: bool = False,
    months_back: int = 6,
    gmail_query: str | None = None,
    bank_names: list[str] | None = None,
    max_gmail_messages: int = 40,
    cache_dir: Path,
    pdf_passwords: dict[str, str] | None = None,
) -> IngestResult:
    """Collect PDFs from disk and/or Gmail, unlock if needed."""
    warnings: list[str] = []
    passwords_needed: list[str] = []
    gmail_summary: str | None = None

    sources: list[Path] = []
    sources.extend(_resolve_optional_paths(pdf_paths))
    sources.extend(_resolve_optional_paths(gmail_attachment_paths))

    if fetch_from_gmail:
        extra = gmail_query or ""
        query = build_gmail_query(months_back, extra, bank_names)
        if not gmail_configured():
            warnings.append(
                "fetch_from_gmail was requested but Gmail is not authorized. "
                "Either run scripts/gmail_auth.py or use Google MCP in Claude to download "
                "attachments and pass paths via gmail_attachment_paths / pdf_paths."
            )
        else:
            try:
                gmail_dir = cache_dir / "gmail"
                attachments = fetch_statement_pdfs_from_gmail(
                    gmail_dir,
                    months_back=months_back,
                    extra_query=extra,
                    bank_names=bank_names,
                    max_messages=max_gmail_messages,
                )
                gmail_summary = format_gmail_fetch_summary(attachments, query)
                sources.extend(a.local_path for a in attachments)
            except Exception as exc:
                warnings.append(f"Gmail fetch failed: {exc}")

    if not sources:
        return IngestResult(
            ready_paths=[],
            unlocked_dir=cache_dir / "unlocked",
            warnings=warnings or ["No PDF sources found."],
            passwords_needed=[],
            gmail_summary=gmail_summary,
        )

    unlocked_dir = cache_dir / "unlocked"
    ready: list[Path] = []
    seen: set[str] = set()
    for src in sources:
        key = str(src.resolve())
        if key in seen:
            continue
        seen.add(key)
        try:
            dest, _ = prepare_pdf_for_reading(src, unlocked_dir, passwords=pdf_passwords)
            ready.append(dest)
        except PathValidationError as exc:
            warnings.append(str(exc))
        except PdfPasswordRequired:
            passwords_needed.append(src.name)
            warnings.append(
                f"Password required for `{src.name}`. Add to pdf_passwords and retry."
            )

    return IngestResult(
        ready_paths=ready,
        unlocked_dir=unlocked_dir,
        warnings=warnings,
        passwords_needed=passwords_needed,
        gmail_summary=gmail_summary,
    )