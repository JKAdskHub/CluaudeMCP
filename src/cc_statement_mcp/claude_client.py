from __future__ import annotations

import json
import os
import re
from typing import Any

from anthropic import AsyncAnthropic

_DEFAULT_MODEL = "claude-sonnet-5-5"


class ClaudeClient:
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise ValueError(
                "ANTHROPIC_API_KEY is required for PDF parsing and Q&A. "
                "Set it in the environment or Claude Desktop mcp config."
            )
        self._client = AsyncAnthropic(api_key=key)
        self._model = model or os.environ.get("ANTHROPIC_MODEL", _DEFAULT_MODEL)

    async def complete_text(self, system: str, user: str, max_tokens: int = 4096) -> str:
        msg = await self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        parts: list[str] = []
        for block in msg.content:
            if block.type == "text":
                parts.append(block.text)
        return "".join(parts)

    async def complete_json(self, system: str, user: str, max_tokens: int = 8192) -> dict[str, Any]:
        text = await self.complete_text(system, user, max_tokens=max_tokens)
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ValueError("Claude did not return valid JSON for extraction") from exc
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object from Claude")
        return data


_client_singleton: ClaudeClient | None = None


def get_claude_client() -> ClaudeClient:
    global _client_singleton
    if _client_singleton is None:
        _client_singleton = ClaudeClient()
    return _client_singleton