from __future__ import annotations

import base64
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

STATEMENT_QUERY_BASE = (
    'has:attachment filename:pdf ('
    '"credit card" OR creditcard OR "e-statement" OR "card statement" OR "statement summary"'
    ")"
)

BANK_QUERY_TERMS: dict[str, str] = {
    "HDFC": "HDFC",
    "ICICI": "ICICI",
    "Axis": "Axis",
    "SBI": "SBI OR \"State Bank\"",
    "Kotak": "Kotak",
    "Amex": "Amex OR \"American Express\"",
    "Citi": "Citi OR Citibank",
    "HSBC": "HSBC",
    "IDFC First": "IDFC",
}


@dataclass
class GmailAttachment:
    message_id: str
    subject: str
    internal_date: datetime
    filename: str
    local_path: Path


def _token_path() -> Path:
    custom = os.environ.get("GMAIL_TOKEN_PATH", "").strip()
    if custom:
        return Path(custom).expanduser()
    return Path.home() / ".config" / "cc-statement-mcp" / "gmail_token.json"


def _credentials_path() -> Path:
    custom = os.environ.get("GMAIL_CREDENTIALS_PATH", "").strip()
    if custom:
        return Path(custom).expanduser()
    return Path.home() / ".config" / "cc-statement-mcp" / "gmail_credentials.json"


def gmail_configured() -> bool:
    return _token_path().is_file()


def build_gmail_query(
    months_back: int = 6,
    extra_query: str = "",
    bank_names: list[str] | None = None,
) -> str:
    parts = [STATEMENT_QUERY_BASE]
    if months_back > 0:
        parts.append(f"newer_than:{months_back * 30}d")
    if bank_names:
        bank_bits = []
        for name in bank_names:
            term = BANK_QUERY_TERMS.get(name, name)
            bank_bits.append(f"({term})")
        if bank_bits:
            parts.append("(" + " OR ".join(bank_bits) + ")")
    if extra_query.strip():
        parts.append(extra_query.strip())
    return " ".join(parts)


def _gmail_service():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise RuntimeError(
            "Gmail support requires optional deps. Install with: "
            "uv sync --extra gmail"
        ) from exc

    scopes = ["https://www.googleapis.com/auth/gmail.readonly"]
    token_file = _token_path()
    creds_file = _credentials_path()
    creds = None
    if token_file.is_file():
        creds = Credentials.from_authorized_user_file(str(token_file), scopes)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    elif not creds or not creds.valid:
        if not creds_file.is_file():
            raise RuntimeError(
                "Gmail not authorized. Download OAuth client JSON to "
                f"{creds_file} and run: python scripts/gmail_auth.py"
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(creds_file), scopes)
        creds = flow.run_local_server(port=0)
        token_file.parent.mkdir(parents=True, exist_ok=True)
        token_file.write_text(creds.to_json(), encoding="utf-8")

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _safe_filename(name: str, message_id: str) -> str:
    base = re.sub(r"[^\w.\-]+", "_", name).strip("_") or "statement.pdf"
    if not base.lower().endswith(".pdf"):
        base += ".pdf"
    return f"{message_id[:8]}_{base}"


def fetch_statement_pdfs_from_gmail(
    output_dir: Path,
    months_back: int = 6,
    extra_query: str = "",
    bank_names: list[str] | None = None,
    max_messages: int = 40,
) -> list[GmailAttachment]:
    """Search Gmail and save credit-card statement PDF attachments locally."""
    service = _gmail_service()
    query = build_gmail_query(months_back, extra_query, bank_names)
    output_dir.mkdir(parents=True, exist_ok=True)

    listed = (
        service.users()
        .messages()
        .list(userId="me", q=query, maxResults=max_messages)
        .execute()
    )
    messages = listed.get("messages") or []
    saved: list[GmailAttachment] = []

    for ref in messages:
        msg = (
            service.users()
            .messages()
            .get(userId="me", id=ref["id"], format="full")
            .execute()
        )
        headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
        subject = headers.get("subject", "(no subject)")
        internal_ms = int(msg.get("internalDate", "0"))
        internal_date = datetime.fromtimestamp(internal_ms / 1000, tz=timezone.utc)

        parts = [msg.get("payload", {})]
        stack = list(msg.get("payload", {}).get("parts", []) or [])
        while stack:
            part = stack.pop()
            stack.extend(part.get("parts") or [])
            parts.append(part)

        for part in parts:
            filename = part.get("filename") or ""
            if not filename.lower().endswith(".pdf"):
                continue
            body = part.get("body") or {}
            att_id = body.get("attachmentId")
            if not att_id:
                continue
            att = (
                service.users()
                .messages()
                .attachments()
                .get(userId="me", messageId=ref["id"], id=att_id)
                .execute()
            )
            data = att.get("data")
            if not data:
                continue
            raw = base64.urlsafe_b64decode(data.encode("utf-8"))
            local_name = _safe_filename(filename, ref["id"])
            path = output_dir / local_name
            path.write_bytes(raw)
            saved.append(
                GmailAttachment(
                    message_id=ref["id"],
                    subject=subject,
                    internal_date=internal_date,
                    filename=filename,
                    local_path=path,
                )
            )

    saved.sort(key=lambda a: a.internal_date, reverse=True)
    return saved


def format_gmail_fetch_summary(attachments: list[GmailAttachment], query: str) -> str:
    if not attachments:
        return (
            "No statement PDF attachments found in Gmail for query:\n"
            f"`{query}`\n\n"
            "Try broader `gmail_query`, increase `months_back`, or attach PDFs manually."
        )
    lines = [
        f"Downloaded **{len(attachments)}** PDF(s) from Gmail.",
        f"Query: `{query}`",
        "",
        "| Date | Subject | File |",
        "| --- | --- | --- |",
    ]
    for att in attachments[:25]:
        date_s = att.internal_date.strftime("%Y-%m-%d")
        subj = att.subject[:60].replace("|", "/")
        lines.append(f"| {date_s} | {subj} | `{att.local_path}` |")
    if len(attachments) > 25:
        lines.append(f"\n*…and {len(attachments) - 25} more.*")
    return "\n".join(lines)