from __future__ import annotations

from pathlib import Path

from cc_statement_mcp.categorize import categorize_all
from cc_statement_mcp.ingest import ingest_statement_pdfs
from cc_statement_mcp.models import SpendingReport
from cc_statement_mcp.pdf_extract import parse_statement_pdf
from cc_statement_mcp.report import build_spending_report
from cc_statement_mcp.security import PathValidationError, validate_output_directory
from cc_statement_mcp.session_store import save_report


async def run_statement_analysis(
    *,
    pdf_paths: list[str] | None,
    gmail_attachment_paths: list[str] | None,
    fetch_from_gmail: bool,
    months_back: int,
    gmail_query: str | None,
    bank_names: list[str] | None,
    max_gmail_messages: int,
    pdf_passwords: dict[str, str] | None,
    bank_hints: dict[str, str] | None,
    period_label: str,
    charts_output_dir: str | None,
    ingest_cache_dir: Path,
) -> tuple[str | None, SpendingReport | None]:
    """Ingest PDFs, parse, report. Returns error message or None on success."""
    ingest = ingest_statement_pdfs(
        pdf_paths=pdf_paths,
        gmail_attachment_paths=gmail_attachment_paths,
        fetch_from_gmail=fetch_from_gmail,
        months_back=months_back,
        gmail_query=gmail_query,
        bank_names=bank_names,
        max_gmail_messages=max_gmail_messages,
        cache_dir=ingest_cache_dir,
        pdf_passwords=pdf_passwords,
    )

    parts: list[str] = []
    if ingest.gmail_summary:
        parts.append(ingest.gmail_summary)
        parts.append("")

    if ingest.passwords_needed and not ingest.ready_paths:
        parts.append("## Passwords required")
        for name in ingest.passwords_needed:
            parts.append(f"- `{name}`")
        parts.append(
            "\nCall again with `pdf_passwords` like "
            '`{"statement.pdf": "your-password"}` (key by filename).'
        )
        if ingest.warnings:
            parts.append("\n## Notes\n" + "\n".join(f"- {w}" for w in ingest.warnings))
        return "\n".join(parts), None

    if not ingest.ready_paths:
        parts.append("No PDFs available to analyze.")
        if ingest.warnings:
            parts.append("\n".join(f"- {w}" for w in ingest.warnings))
        parts.append(
            "\nProvide `pdf_paths`, set `fetch_from_gmail=true` (after Gmail auth), "
            "or pass files downloaded via Google MCP in `gmail_attachment_paths`."
        )
        return "\n".join(parts), None

    hints = bank_hints or {}
    all_tx = []
    periods: list[str] = []
    errors: list[str] = list(ingest.warnings)

    password_by_name = pdf_passwords or {}

    for path in ingest.ready_paths:
        hint = hints.get(path.name) or hints.get(str(path))
        pwd = password_by_name.get(path.name) or password_by_name.get(path.stem)
        try:
            txs, period = await parse_statement_pdf(path, bank_hint=hint, pdf_password=pwd)
            all_tx.extend(txs)
            if period:
                periods.append(period)
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")

    if not all_tx:
        return "Failed to parse statements:\n" + "\n".join(errors), None

    labeled = period_label
    if periods:
        labeled = (
            period_label if period_label != "Combined statements" else " / ".join(periods[:4])
        )

    categorized = categorize_all(all_tx)
    try:
        out_dir = validate_output_directory(charts_output_dir)
    except PathValidationError as exc:
        return f"Invalid charts_output_dir: {exc}", None

    report = build_spending_report(
        categorized,
        period_label=labeled,
        charts_output_dir=out_dir,
    )
    save_report(report)

    parts.append(report.markdown)
    if errors:
        parts.append("\n## Warnings\n" + "\n".join(f"- {e}" for e in errors))
    if ingest.passwords_needed:
        parts.append("\n## Skipped (password required)")
        for name in ingest.passwords_needed:
            parts.append(f"- `{name}`")
    parts.append(
        f"\n**report_id:** `{report.report_id}` — use with `ask_about_spending`."
    )
    return "\n".join(parts), report