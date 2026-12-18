#!/usr/bin/env python3
"""One-time Gmail OAuth for cc-statement-mcp (read-only)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cc_statement_mcp.gmail_fetch import _credentials_path, _token_path, _gmail_service  # noqa: E402


def main() -> None:
    creds = _credentials_path()
    token = _token_path()
    print(f"Credentials JSON: {creds}")
    print(f"Token will be saved to: {token}")
    if not creds.is_file():
        print(
            "\nMissing credentials file. Create a Google Cloud OAuth desktop client and save as:\n"
            f"  {creds}\n"
        )
        raise SystemExit(1)
    _gmail_service()
    print("\nGmail authorized successfully.")


if __name__ == "__main__":
    main()