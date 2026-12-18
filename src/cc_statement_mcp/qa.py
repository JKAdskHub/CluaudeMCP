from __future__ import annotations

import json

from cc_statement_mcp.claude_client import ClaudeClient, get_claude_client
from cc_statement_mcp.models import SpendingReport

QA_SYSTEM = """You are a personal finance assistant answering questions about credit card spending.
Use ONLY the report JSON provided. If the data is insufficient, say what is missing.
Be concise, use currency from the data, and cite categories or banks when relevant.
Do not invent transactions not in the data."""


async def answer_spending_question(
    report: SpendingReport,
    question: str,
    client: ClaudeClient | None = None,
) -> str:
    claude = client or get_claude_client()
    context = json.dumps(report.to_context_dict(), indent=2)
    user = f"Report data:\n{context}\n\nUser question:\n{question.strip()}"
    return await claude.complete_text(QA_SYSTEM, user, max_tokens=2048)