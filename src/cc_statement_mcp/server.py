from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from cc_statement_mcp.analysis import run_statement_analysis
from cc_statement_mcp.charts import generate_report_charts
from cc_statement_mcp.gmail_fetch import (
    build_gmail_query,
    fetch_statement_pdfs_from_gmail,
    format_gmail_fetch_summary,
    gmail_configured,
)
from cc_statement_mcp.pdf_unlock import PdfPasswordRequired, is_pdf_encrypted, unlock_pdf_to
from cc_statement_mcp.qa import answer_spending_question
from cc_statement_mcp.security import (
    PathValidationError,
    validate_output_directory,
    validate_pdf_path,
)
from cc_statement_mcp.session_store import get_report

mcp = MCPServer(
    "cc-statement-analyzer",
    instructions=(
        "Analyze credit card statement PDFs from local files, Gmail, or paths supplied "
        "after Google MCP downloads attachments. Supports password-protected PDFs via "
        "pdf_passwords. Requires ANTHROPIC_API_KEY for extraction and Q&A."
    ),
)

SUPPORTED_BANKS = [
    "HDFC",
    "ICICI",
    "Axis",
    "SBI",
    "Kotak",
    "Amex",
    "Citi",
    "HSBC",
    "IDFC First",
    "Unknown (auto-detect)",
]

_INGEST_CACHE = Path.home() / "cc-statement-reports" / "ingest-cache"


@mcp.tool()
async def list_supported_banks() -> str:
    """List banks commonly supported via auto-detection and optional hints."""
    return "Supported / auto-detected banks:\n- " + "\n- ".join(SUPPORTED_BANKS)


@mcp.tool()
async def gmail_setup_status() -> str:
    """Check whether built-in Gmail fetch is configured (optional; Google MCP can supply paths instead)."""
    token = Path.home() / ".config" / "cc-statement-mcp" / "gmail_token.json"
    lines = [
        f"Built-in Gmail OAuth configured: **{gmail_configured()}**",
        f"Token path: `{token}`",
        "",
        "Without OAuth you can still use **Google MCP** in Claude to find emails, save PDF "
        "attachments to disk, then call `analyze_statement_pdfs` with those paths or "
        "`gmail_attachment_paths`.",
        "",
        "To enable built-in Gmail: save OAuth client JSON and run `scripts/gmail_auth.py`.",
    ]
    return "\n".join(lines)


@mcp.tool()
async def search_gmail_credit_card_statements(
    months_back: Annotated[int, Field(ge=1, le=36)] = 6,
    gmail_query: Annotated[
        str | None,
        Field(description="Extra Gmail search terms appended to the default statement query."),
    ] = None,
    bank_names: Annotated[
        list[str] | None,
        Field(description="Optional bank names to narrow search (HDFC, SBI, …)."),
    ] = None,
    max_messages: Annotated[int, Field(ge=1, le=100)] = 30,
) -> str:
    """
    Download credit card statement PDF attachments from Gmail (requires Gmail OAuth).
    Returns local file paths to pass into analyze_statement_pdfs.
    """
    if not gmail_configured():
        return (
            "Gmail is not authorized for cc-statements. Use Google MCP to fetch attachments "
            "and pass paths to analyze_statement_pdfs, or run scripts/gmail_auth.py."
        )
    query = build_gmail_query(months_back, gmail_query or "", bank_names)
    out = _INGEST_CACHE / "gmail"
    try:
        attachments = fetch_statement_pdfs_from_gmail(
            out,
            months_back=months_back,
            extra_query=gmail_query or "",
            bank_names=bank_names,
            max_messages=max_messages,
        )
    except Exception as exc:
        return f"Gmail search failed: {exc}"
    return format_gmail_fetch_summary(attachments, query)


@mcp.tool()
async def unlock_statement_pdfs(
    pdf_paths: Annotated[list[str], Field(min_length=1, max_length=20)],
    pdf_passwords: Annotated[
        dict[str, str] | None,
        Field(
            description='Passwords keyed by PDF filename, e.g. {"hdfc_oct.pdf": "DDMMYYYY"}.',
        ),
    ] = None,
) -> str:
    """
    Unlock password-protected statement PDFs and write decrypted copies to the ingest cache.
  Returns paths to use with analyze_statement_pdfs.
    """
    cache = _INGEST_CACHE / "unlocked"
    cache.mkdir(parents=True, exist_ok=True)
    lines = ["## Unlocked PDFs", ""]
    needed: list[str] = []

    for raw in pdf_paths:
        try:
            src = validate_pdf_path(raw)
        except PathValidationError as exc:
            lines.append(f"- {raw}: {exc}")
            continue
        dest = cache / f"unlocked_{src.name}"
        try:
            if is_pdf_encrypted(src):
                unlock_pdf_to(src, dest, passwords=pdf_passwords)
                lines.append(f"- `{src.name}` → `{dest}` (decrypted)")
            else:
                dest.write_bytes(src.read_bytes())
                lines.append(f"- `{src.name}` → `{dest}` (not encrypted)")
        except PdfPasswordRequired:
            needed.append(src.name)
            lines.append(f"- `{src.name}`: **password required**")

    if needed:
        lines.extend(
            [
                "",
                "## Provide passwords",
                "Re-call with pdf_passwords for:",
            ]
        )
        for n in needed:
            lines.append(f'- `"{n}": "<password>"`')
    return "\n".join(lines)


@mcp.tool()
async def analyze_statement_pdfs(
    pdf_paths: Annotated[
        list[str] | None,
        Field(
            description="Absolute paths to statement PDFs. Optional if fetch_from_gmail is true.",
        ),
    ] = None,
    gmail_attachment_paths: Annotated[
        list[str] | None,
        Field(
            description="PDF paths saved earlier by Google MCP or search_gmail_credit_card_statements.",
        ),
    ] = None,
    fetch_from_gmail: Annotated[
        bool,
        Field(
            description="If true, download statement PDFs from Gmail for past months_back.",
        ),
    ] = False,
    months_back: Annotated[int, Field(ge=1, le=36)] = 6,
    gmail_query: Annotated[str | None, Field(description="Extra Gmail search filter.")] = None,
    bank_names: Annotated[
        list[str] | None,
        Field(description="Banks to include in Gmail search."),
    ] = None,
    pdf_passwords: Annotated[
        dict[str, str] | None,
        Field(description="Passwords for encrypted PDFs, keyed by filename."),
    ] = None,
    bank_hints: Annotated[
        dict[str, str] | None,
        Field(
            description="Optional map of filename -> bank name (e.g. {'hdfc_oct.pdf': 'HDFC'}).",
        ),
    ] = None,
    period_label: Annotated[
        str,
        Field(description="Label for the combined report period, e.g. 'Oct–Nov 2025'."),
    ] = "Combined statements",
    charts_output_dir: Annotated[
        str | None,
        Field(description="Directory for chart SVG/PNG output."),
    ] = None,
) -> str:
    """
    Parse PDF statements (local, Gmail, or Google MCP paths), categorize spend, return report.
    Unlocks password-protected PDFs when pdf_passwords are supplied.
    """
    result, _report = await run_statement_analysis(
        pdf_paths=pdf_paths,
        gmail_attachment_paths=gmail_attachment_paths,
        fetch_from_gmail=fetch_from_gmail,
        months_back=months_back,
        gmail_query=gmail_query,
        bank_names=bank_names,
        max_gmail_messages=40,
        pdf_passwords=pdf_passwords,
        bank_hints=bank_hints,
        period_label=period_label,
        charts_output_dir=charts_output_dir,
        ingest_cache_dir=_INGEST_CACHE,
    )
    return result or "Analysis failed."


@mcp.tool()
async def get_spending_report(
    report_id: Annotated[
        str | None,
        Field(description="Report id from analyze_statement_pdfs; omit for the latest report."),
    ] = None,
) -> str:
    """Return the markdown spending report for a given or latest report_id."""
    report = get_report(report_id)
    if report is None:
        return "No report found. Run analyze_statement_pdfs first."
    return report.markdown


@mcp.tool()
async def get_spending_report_json(
    report_id: Annotated[
        str | None,
        Field(description="Report id; omit for the latest report."),
    ] = None,
) -> str:
    """Return structured JSON summary (categories, banks, sample transactions) for a report."""
    report = get_report(report_id)
    if report is None:
        return json.dumps({"error": "No report found. Run analyze_statement_pdfs first."})
    return json.dumps(report.to_context_dict(), indent=2)


@mcp.tool()
async def get_spending_charts(
    report_id: Annotated[
        str | None,
        Field(description="Report id; omit for the latest report."),
    ] = None,
    charts_output_dir: Annotated[
        str | None,
        Field(description="Override chart output directory (optional)."),
    ] = None,
) -> str:
    """Return paths to pie (banks), bar (categories), and monthly trend chart SVGs."""
    report = get_report(report_id)
    if report is None:
        return "No report found. Run analyze_statement_pdfs first."

    if charts_output_dir is not None:
        try:
            out_dir = validate_output_directory(charts_output_dir)
        except PathValidationError as exc:
            return f"Invalid charts_output_dir: {exc}"
        chart_paths = generate_report_charts(report, out_dir / report.report_id)
        report.chart_paths = chart_paths
    elif not report.chart_paths:
        out_dir = validate_output_directory(None)
        chart_paths = generate_report_charts(report, out_dir / report.report_id)
        report.chart_paths = chart_paths
    else:
        chart_paths = report.chart_paths

    lines = [f"Charts for report `{report.report_id}`:", ""]
    labels = {
        "banks_pie": "Pie — spend by bank (HDFC, SBI, …)",
        "categories_bar": "Bar — spend by category (SVG)",
        "categories_bar_png": "Bar — spend by category (PNG)",
        "monthly_trend": "Monthly spend trend (burn-up)",
    }
    for key, label in labels.items():
        path = chart_paths.get(key)
        if path:
            lines.append(f"- **{label}:** `{path}`")
        elif not key.endswith("_png"):
            lines.append(f"- **{label}:** _not generated (insufficient data)_")
    err = chart_paths.get("categories_bar_error")
    if err:
        lines.append(f"- **Category chart error:** {err}")
    return "\n".join(lines)


@mcp.tool()
async def ask_about_spending(
    question: Annotated[str, Field(description="Natural language question about the spending report.")],
    report_id: Annotated[
        str | None,
        Field(description="Report to query; defaults to the most recently generated report."),
    ] = None,
) -> str:
    """Answer a question about spending using Claude and the saved report data."""
    report = get_report(report_id)
    if report is None:
        return (
            "No spending report in memory. Run analyze_statement_pdfs first, "
            "then ask your question."
        )
    try:
        return await answer_spending_question(report, question)
    except Exception as exc:
        return f"Could not answer question: {exc}"


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()