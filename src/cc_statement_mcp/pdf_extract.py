from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import pdfplumber

from cc_statement_mcp.claude_client import ClaudeClient, get_claude_client
from cc_statement_mcp.models import Transaction

_MAX_CHARS_PER_PDF = 120_000


def extract_text_from_pdf(pdf_path: Path, password: str | None = None) -> str:
    parts: list[str] = []
    open_kwargs: dict[str, str] = {}
    if password:
        open_kwargs["password"] = password
    with pdfplumber.open(pdf_path, **open_kwargs) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if text.strip():
                parts.append(text)
            tables = page.extract_tables() or []
            for table in tables:
                for row in table:
                    if row:
                        cells = [str(c).strip() if c is not None else "" for c in row]
                        line = " | ".join(c for c in cells if c)
                        if line:
                            parts.append(line)
    return "\n".join(parts)


def _guess_bank(bank_hint: str | None, text: str, filename: str) -> str:
    if bank_hint and bank_hint.strip():
        return bank_hint.strip()
    blob = f"{filename}\n{text[:8000]}".upper()
    patterns: list[tuple[str, str]] = [
        (r"\bHDFC\b", "HDFC"),
        (r"\bICICI\b", "ICICI"),
        (r"\bAXIS\b", "Axis"),
        (r"\bSBI\b|\bSTATE BANK\b", "SBI"),
        (r"\bKOTAK\b", "Kotak"),
        (r"\bAMEX\b|AMERICAN EXPRESS", "Amex"),
        (r"\bCITI\b|CITIBANK", "Citi"),
        (r"\bHSBC\b", "HSBC"),
        (r"\bIDFC\b", "IDFC First"),
    ]
    for pattern, name in patterns:
        if re.search(pattern, blob):
            return name
    return "Unknown"


EXTRACTION_SYSTEM = """You extract credit card transactions from bank statement text.
Return ONLY valid JSON (no markdown) as an object:
{
  "statement_period": "human readable period or empty string",
  "currency": "INR or USD etc",
  "transactions": [
    {
      "date": "YYYY-MM-DD or null",
      "description": "as on statement",
      "merchant": "short merchant name or null",
      "amount": number (positive for purchases/charges, negative for credits/refunds/payments)
    }
  ]
}
Rules:
- Include retail purchases, EMIs, fees, subscriptions, fuel, travel, etc.
- Exclude running balance columns; use transaction amounts only.
- If duplicate lines appear, include once.
- If unsure of date, use null.
- amount must be numeric, not string."""


async def parse_statement_pdf(
    pdf_path: Path,
    bank_hint: str | None = None,
    client: ClaudeClient | None = None,
    pdf_password: str | None = None,
) -> tuple[list[Transaction], str]:
    text = extract_text_from_pdf(pdf_path, password=pdf_password)
    if not text.strip():
        return [], ""

    if len(text) > _MAX_CHARS_PER_PDF:
        text = text[:_MAX_CHARS_PER_PDF] + "\n...[truncated]"

    bank = _guess_bank(bank_hint, text, pdf_path.name)
    claude = client or get_claude_client()

    user_payload = (
        f"Bank: {bank}\n"
        f"File: {pdf_path.name}\n\n"
        f"Statement text:\n{text}"
    )

    raw = await claude.complete_json(EXTRACTION_SYSTEM, user_payload)
    period = str(raw.get("statement_period") or "").strip()
    currency = str(raw.get("currency") or "INR").strip() or "INR"
    items = raw.get("transactions") or []

    transactions: list[Transaction] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        desc = str(item.get("description") or "").strip()
        if not desc:
            continue
        amount_raw = item.get("amount")
        try:
            amount = Decimal(str(amount_raw))
        except Exception:
            continue
        date_val = None
        date_s = item.get("date")
        if date_s:
            try:
                from datetime import date as date_cls

                date_val = date_cls.fromisoformat(str(date_s)[:10])
            except ValueError:
                date_val = None
        merchant = item.get("merchant")
        transactions.append(
            Transaction(
                transaction_date=date_val,
                description=desc,
                merchant=str(merchant).strip() if merchant else None,
                amount=amount,
                currency=currency,
                bank=bank,
                source_file=pdf_path.name,
            )
        )
    return transactions, period


def parse_statement_pdf_sync(
    pdf_path: Path,
    bank_hint: str | None = None,
) -> tuple[list[Transaction], str]:
    """Synchronous wrapper when no event loop is active."""
    import asyncio

    return asyncio.run(parse_statement_pdf(pdf_path, bank_hint))