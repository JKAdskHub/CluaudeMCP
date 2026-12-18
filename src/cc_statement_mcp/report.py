from __future__ import annotations

import uuid
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from cc_statement_mcp.charts import aggregate_monthly_spend, generate_report_charts
from cc_statement_mcp.models import (
    BankSummary,
    CategorySummary,
    SpendingCategory,
    SpendingReport,
    Transaction,
)


def _charge_amount(amount: Decimal) -> Decimal:
    return amount if amount > 0 else Decimal("0")


def _credit_amount(amount: Decimal) -> Decimal:
    return abs(amount) if amount < 0 else Decimal("0")


def build_spending_report(
    transactions: list[Transaction],
    period_label: str = "Combined statements",
    charts_output_dir: Path | None = None,
) -> SpendingReport:
    report_id = str(uuid.uuid4())[:8]

    total_spend = sum((_charge_amount(t.amount) for t in transactions), Decimal("0"))
    total_credits = sum((_credit_amount(t.amount) for t in transactions), Decimal("0"))

    by_cat: dict[SpendingCategory, list[Transaction]] = defaultdict(list)
    by_bank: dict[str, list[Transaction]] = defaultdict(list)

    for tx in transactions:
        by_cat[tx.category].append(tx)
        bank_key = tx.bank or "Unknown"
        by_bank[bank_key].append(tx)

    category_summaries: list[CategorySummary] = []
    category_totals: dict[SpendingCategory, Decimal] = {}
    for category in SpendingCategory:
        txs = by_cat.get(category, [])
        cat_total = sum((_charge_amount(t.amount) for t in txs), Decimal("0"))
        category_totals[category] = cat_total
        if cat_total <= 0:
            continue
        pct = float(cat_total / total_spend * 100) if total_spend > 0 else 0.0
        merchants: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        for t in txs:
            if t.amount <= 0:
                continue
            key = (t.merchant or t.description)[:60]
            merchants[key] += t.amount
        top = [m for m, _ in sorted(merchants.items(), key=lambda x: x[1], reverse=True)[:5]]
        category_summaries.append(
            CategorySummary(
                category=category,
                total=cat_total,
                transaction_count=len([t for t in txs if t.amount > 0]),
                percent_of_spend=round(pct, 2),
                top_merchants=top,
            )
        )

    category_summaries.sort(key=lambda s: s.total, reverse=True)

    bank_summaries: list[BankSummary] = []
    for bank, txs in sorted(by_bank.items()):
        spend = sum((_charge_amount(t.amount) for t in txs), Decimal("0"))
        bank_summaries.append(
            BankSummary(
                bank=bank,
                total_spend=spend,
                transaction_count=len(txs),
            )
        )
    bank_summaries.sort(key=lambda b: b.total_spend, reverse=True)

    monthly_summaries = aggregate_monthly_spend(transactions)
    other_transactions = [
        t for t in transactions if t.category == SpendingCategory.OTHER and t.amount > 0
    ]

    insights = _build_insights(category_summaries, bank_summaries, total_spend)
    markdown = _render_markdown(
        report_id,
        period_label,
        total_spend,
        total_credits,
        category_summaries,
        category_totals,
        banks=bank_summaries,
        insights=insights,
        other_transactions=other_transactions,
        monthly_summaries=monthly_summaries,
        chart_paths={},
    )

    report = SpendingReport(
        report_id=report_id,
        period_label=period_label,
        transactions=transactions,
        category_summaries=category_summaries,
        bank_summaries=bank_summaries,
        total_spend=total_spend,
        total_credits=total_credits,
        insights=insights,
        monthly_summaries=monthly_summaries,
        chart_paths={},
        markdown=markdown,
    )

    if charts_output_dir is not None:
        chart_dir = charts_output_dir / report_id
        chart_paths = generate_report_charts(report, chart_dir)
        report.chart_paths = chart_paths
        report.markdown = _render_markdown(
            report_id,
            period_label,
            total_spend,
            total_credits,
            category_summaries,
            category_totals,
            banks=bank_summaries,
            insights=insights,
            other_transactions=other_transactions,
            monthly_summaries=monthly_summaries,
            chart_paths=chart_paths,
        )

    return report


def _build_insights(
    categories: list[CategorySummary],
    banks: list[BankSummary],
    total_spend: Decimal,
) -> list[str]:
    insights: list[str] = []
    if not categories or total_spend <= 0:
        return ["No charge transactions found to summarize."]

    with_spend = [c for c in categories if c.total > 0]
    if not with_spend:
        return ["No charge transactions found to summarize."]

    top = with_spend[0]
    insights.append(
        f"Highest spend category: {top.category.value} "
        f"({top.percent_of_spend}% of total, {top.total})."
    )
    if len(with_spend) > 1:
        second = with_spend[1]
        insights.append(
            f"Second highest: {second.category.value} "
            f"({second.percent_of_spend}% of total)."
        )
    if banks:
        insights.append(
            f"Most spend on card: {banks[0].bank} ({banks[0].total_spend})."
        )
    dining = next((c for c in categories if c.category == SpendingCategory.DINING), None)
    shopping = next((c for c in categories if c.category == SpendingCategory.SHOPPING), None)
    if dining and shopping and dining.total > shopping.total:
        insights.append("Dining spend exceeds shopping this period.")
    other = next((c for c in categories if c.category == SpendingCategory.OTHER), None)
    if other and other.total > 0 and other.percent_of_spend >= 10:
        insights.append(
            f"Other category is {other.percent_of_spend}% of spend — review uncategorized merchants."
        )
    return insights


def _render_markdown(
    report_id: str,
    period_label: str,
    total_spend: Decimal,
    total_credits: Decimal,
    categories: list[CategorySummary],
    category_totals: dict[SpendingCategory, Decimal],
    *,
    banks: list[BankSummary],
    insights: list[str],
    other_transactions: list[Transaction],
    monthly_summaries: list,
    chart_paths: dict[str, str],
) -> str:
    lines = [
        f"# Spending report `{report_id}`",
        "",
        f"**Period:** {period_label}",
        f"**Total charges:** {total_spend}",
        f"**Total credits/refunds:** {total_credits}",
        "",
        "## By category",
        "",
        "| Category | Amount | % of spend | Txns | Top merchants |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    summary_by_cat = {s.category: s for s in categories}
    for category in SpendingCategory:
        summary = summary_by_cat.get(category)
        total = category_totals.get(category, Decimal("0"))
        if summary is not None and summary.total > 0:
            merchants = "; ".join(summary.top_merchants[:3]) if summary.top_merchants else "—"
            pct = summary.percent_of_spend
            count = summary.transaction_count
        else:
            merchants = "—"
            pct = 0.0 if total_spend > 0 else 0.0
            count = 0
        lines.append(
            f"| {category.value} | {total} | {pct}% | {count} | {merchants} |"
        )

    lines.extend(["", "## By bank", ""])
    for b in banks:
        lines.append(f"- **{b.bank}:** {b.total_spend} ({b.transaction_count} transactions)")

    lines.extend(["", "## Other (uncategorized spend)", ""])
    if other_transactions:
        lines.extend(
            [
                "Transactions classified as **Other** (not matched to a spending category):",
                "",
                "| Date | Bank | Description | Amount |",
                "| --- | --- | --- | ---: |",
            ]
        )
        for tx in sorted(other_transactions, key=lambda t: t.amount, reverse=True)[:30]:
            date_s = tx.transaction_date.isoformat() if tx.transaction_date else "—"
            bank = tx.bank or "—"
            desc = (tx.merchant or tx.description)[:80].replace("|", "/")
            lines.append(f"| {date_s} | {bank} | {desc} | {tx.amount} |")
        if len(other_transactions) > 30:
            lines.append(f"\n*Showing 30 of {len(other_transactions)} Other transactions.*")
    else:
        lines.append("_No uncategorized (Other) charges in this period._")

    if monthly_summaries:
        lines.extend(["", "## By month", ""])
        for m in monthly_summaries:
            lines.append(f"- **{m.month}:** {m.total}")

    if chart_paths:
        lines.extend(["", "## Charts", ""])
        labels = {
            "banks_pie": "Pie chart — spend by bank (SVG)",
            "categories_bar": "Bar chart — spend by category (SVG)",
            "categories_bar_png": "Bar chart — spend by category (PNG, best for Claude/Preview)",
            "monthly_trend": "Monthly spend trend (burn-up, SVG)",
        }
        for key, label in labels.items():
            path = chart_paths.get(key)
            if path:
                lines.append(f"- **{label}:** `{path}`")
        for key, msg in chart_paths.items():
            if key.endswith("_error"):
                lines.append(f"- **Chart error ({key}):** {msg}")
        lines.append("")
        lines.append(
            "Prefer the **categories_bar_png** path if the category SVG does not display."
        )

    lines.extend(["", "## Insights", ""])
    for item in insights:
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "Use `ask_about_spending` with this `report_id` to ask follow-up questions.",
            "Use `get_spending_charts` to regenerate or list chart file paths.",
        ]
    )
    return "\n".join(lines)