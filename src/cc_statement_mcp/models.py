from __future__ import annotations

from datetime import date as DateType
from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class SpendingCategory(str, Enum):
    GROCERIES = "Groceries"
    DINING = "Dining & Restaurants"
    TRANSPORT = "Transport & Fuel"
    SHOPPING = "Shopping & Retail"
    UTILITIES = "Utilities & Bills"
    ENTERTAINMENT = "Entertainment & Subscriptions"
    TRAVEL = "Travel & Hotels"
    HEALTH = "Health & Medical"
    EDUCATION = "Education"
    FINANCE = "Fees, Interest & Transfers"
    OTHER = "Other"


class Transaction(BaseModel):
    transaction_date: DateType | None = None
    description: str
    merchant: str | None = None
    amount: Decimal = Field(description="Positive = charge/debit, negative = credit/refund")
    currency: str = "INR"
    bank: str | None = None
    category: SpendingCategory = SpendingCategory.OTHER
    source_file: str | None = None


class CategorySummary(BaseModel):
    category: SpendingCategory
    total: Decimal
    transaction_count: int
    percent_of_spend: float
    top_merchants: list[str] = Field(default_factory=list)


class BankSummary(BaseModel):
    bank: str
    total_spend: Decimal
    transaction_count: int


class MonthlySpendSummary(BaseModel):
    month: str = Field(description="YYYY-MM")
    total: Decimal


class SpendingReport(BaseModel):
    report_id: str
    period_label: str
    transactions: list[Transaction]
    category_summaries: list[CategorySummary]
    bank_summaries: list[BankSummary]
    total_spend: Decimal
    total_credits: Decimal
    insights: list[str] = Field(default_factory=list)
    monthly_summaries: list[MonthlySpendSummary] = Field(default_factory=list)
    chart_paths: dict[str, str] = Field(default_factory=dict)
    markdown: str = ""

    def to_context_dict(self) -> dict[str, Any]:
        return {
            "report_id": self.report_id,
            "period_label": self.period_label,
            "total_spend": str(self.total_spend),
            "total_credits": str(self.total_credits),
            "category_summaries": [
                {
                    "category": s.category.value,
                    "total": str(s.total),
                    "percent": s.percent_of_spend,
                    "count": s.transaction_count,
                    "top_merchants": s.top_merchants,
                }
                for s in self.category_summaries
            ],
            "bank_summaries": [
                {
                    "bank": b.bank,
                    "total_spend": str(b.total_spend),
                    "count": b.transaction_count,
                }
                for b in self.bank_summaries
            ],
            "insights": self.insights,
            "monthly_summaries": [
                {"month": m.month, "total": str(m.total)} for m in self.monthly_summaries
            ],
            "chart_paths": self.chart_paths,
            "sample_transactions": [
                {
                    "date": t.transaction_date.isoformat() if t.transaction_date else None,
                    "description": t.description,
                    "amount": str(t.amount),
                    "category": t.category.value,
                    "bank": t.bank,
                }
                for t in sorted(
                    self.transactions,
                    key=lambda x: abs(x.amount),
                    reverse=True,
                )[:40]
            ],
        }