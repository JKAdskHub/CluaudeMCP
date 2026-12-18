from __future__ import annotations

from cc_statement_mcp.models import SpendingReport

_reports: dict[str, SpendingReport] = {}
_last_report_id: str | None = None


def save_report(report: SpendingReport) -> None:
    global _last_report_id
    _reports[report.report_id] = report
    _last_report_id = report.report_id


def get_report(report_id: str | None) -> SpendingReport | None:
    rid = report_id or _last_report_id
    if not rid:
        return None
    return _reports.get(rid)