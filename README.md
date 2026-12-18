# Credit Card Statement Analyzer (MCP)

Python [Model Context Protocol](https://modelcontextprotocol.io) server for **Claude Desktop** (and other MCP hosts). Upload credit card statement PDFs from multiple banks, get a **spending-by-category** report, and ask follow-up questions powered by **Claude**.

## Features

- Parse **3–4 bank PDFs** (HDFC, ICICI, Axis, SBI, Kotak, and more via auto-detect)
- **Category breakdown** (dining, groceries, transport, shopping, utilities, etc.)
- Highlights **where you spent the most**
- **Q&A** on the report via `ask_about_spending` (uses `ANTHROPIC_API_KEY`)
- Runs over **stdio** for Claude Desktop

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) (recommended) or `pip`
- `ANTHROPIC_API_KEY` — used to structure transactions from PDF text and to answer questions

## Install

```bash
cd /Users/j523/source/CluaudeMCP
uv sync
```

## Claude Desktop configuration

Edit your Claude Desktop config (macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "cc-statements": {
      "command": "/Users/j523/source/CluaudeMCP/.venv/bin/python",
      "args": ["-m", "cc_statement_mcp.server"],
      "env": {
        "ANTHROPIC_API_KEY": "your-key-here",
        "ANTHROPIC_MODEL": "claude-sonnet-4-20250514"
      }
    }
  }
}
```

Use the **venv Python path**—not `uv run`. On locked-down networks, `uv run` tries to rebuild from PyPI every time and the server exits before tools load.

Restart Claude Desktop. You should see tools such as `analyze_statement_pdfs`, `ask_about_spending`, and `get_spending_report`.

### Troubleshooting

| Symptom | Fix |
|--------|-----|
| MCP failed to start / no tools | Use `.venv/bin/python` + `-m cc_statement_mcp.server` (see above). |
| Log: `Failed to build cc-statement-mcp` / `hatchling` | Same—remove `uv run` from Claude config. |
| Analysis returns 401 | Fix `ANTHROPIC_API_KEY` in the `env` block. |
| No `.venv` | Run `uv sync` once on a network that can reach PyPI. |

Log file: `~/Library/Logs/Claude/mcp-server-cc-statements.log`

## MCP tools

| Tool | Purpose |
|------|---------|
| `analyze_statement_pdfs` | Parse PDF paths, categorize spend, return markdown report + `report_id` |
| `get_spending_report` | Fetch markdown for a report |
| `get_spending_report_json` | Structured JSON for dashboards or further analysis |
| `ask_about_spending` | Natural-language Q&A on a saved report |
| `list_supported_banks` | Banks handled by auto-detection / hints |
| `get_spending_charts` | Paths to SVG/PNG charts (bank pie, category bar, monthly trend) |
| `gmail_setup_status` | Whether built-in Gmail OAuth is configured |
| `search_gmail_credit_card_statements` | Download statement PDFs from Gmail (OAuth) |
| `unlock_statement_pdfs` | Decrypt password-protected PDFs before analysis |

Charts are written when you run `analyze_statement_pdfs` (default folder: `~/cc-statement-reports/<report_id>/`):

- **Pie** — total spend per bank (HDFC, SBI, …)
- **Bar** — spend per category (same breakdown as the report table)
- **Monthly trend** — burn-up line chart of total charges per month (`YYYY-MM`)

Open the `.svg` files in a browser or Preview.

The markdown report includes an **Other** section listing uncategorized transactions, and the category table always lists **Other** as a row.

### Gmail and Google MCP (no manual PDF attach)

**Option A — Google MCP in Claude (no extra setup on this server)**  
1. Ask Claude to search Gmail for credit card / e-statement emails and save PDF attachments.  
2. Call `analyze_statement_pdfs` with `gmail_attachment_paths` (or `pdf_paths`) pointing at those files.  
3. If a PDF is locked, pass `pdf_passwords`: `{"filename.pdf": "your-password"}` or use `unlock_statement_pdfs` first.

**Option B — Built-in Gmail fetch**  
```bash
uv sync --extra gmail
# Save Google OAuth client JSON to ~/.config/cc-statement-mcp/gmail_credentials.json
python scripts/gmail_auth.py
```
Then in chat: *“Analyze my cards with `fetch_from_gmail: true` for the last 6 months.”*

Example tool call parameters:

```json
{
  "fetch_from_gmail": true,
  "months_back": 6,
  "bank_names": ["HDFC", "SBI"],
  "pdf_passwords": { "unlocked_hdfc.pdf": "DDMMYYYY" }
}
```

### Example prompts in Claude

1. *“Analyze these statements: `/Users/me/statements/hdfc.pdf`, `/Users/me/statements/icici.pdf` — label the period Oct 2025.”*
2. *“Pull HDFC and SBI statements from Gmail for the last 6 months and build the spending report.”*
3. *“Which category did I overspend on compared to groceries?”* (after analysis; Claude calls `ask_about_spending`.)
4. *“Show the latest report again.”* → `get_spending_report`.

Optional `bank_hints` when filenames are ambiguous:

```json
{"stmt1.pdf": "HDFC", "stmt2.pdf": "ICICI"}
```

## How it works

```mermaid
flowchart TB
  user["User + Claude Desktop"]
  mcp["cc-statement MCP"]
  pdf["pdfplumber text/tables"]
  claude["Claude API"]
  report["Category report"]

  user -->|PDF paths| mcp
  mcp --> pdf
  pdf --> claude
  claude -->|transactions JSON| mcp
  mcp --> report
  user -->|questions| mcp
  mcp --> claude
```

1. **Extract** text and tables from each PDF locally (`pdfplumber`).
2. **Structure** transactions with Claude (multi-bank layouts without maintaining separate parsers).
3. **Categorize** with keyword rules (extensible).
4. **Aggregate** totals, percentages, top merchants, and bank splits.
5. **Answer questions** with Claude using the saved report context.

## Security notes

- PDF paths are validated (must exist, `.pdf` only); content is not executed.
- API keys must come from **environment variables**, not hardcoded in the repo.
- Statement data stays **in process memory** for the MCP server lifetime; restart clears it.

## Development

```bash
uv run mcp dev src/cc_statement_mcp/server.py
```

## License

**BDL (Personal Learning Use Only)** — see [LICENSE](LICENSE).

- **Allowed:** individual, personal, non-commercial use for learning and experimentation.
- **Not allowed:** business, commercial, or organizational use without separate written permission from the copyright holder.