from __future__ import annotations

import re

from cc_statement_mcp.models import SpendingCategory, Transaction

_RULES: list[tuple[re.Pattern[str], SpendingCategory]] = [
    (re.compile(r"swiggy|zomato|restaurant|cafe|domino|mcdonald|starbucks|dining|food", re.I), SpendingCategory.DINING),
    (re.compile(r"bigbasket|blinkit|zepto|dmart|grocery|supermarket|reliance fresh|more retail", re.I), SpendingCategory.GROCERIES),
    (re.compile(r"uber|ola|irctc|makemytrip|goibibo|indigo|air india|petrol|fuel|shell|hpcl|ioc|metro rail", re.I), SpendingCategory.TRANSPORT),
    (re.compile(r"amazon|flipkart|myntra|ajio|meesho|retail|mall|decathlon|croma", re.I), SpendingCategory.SHOPPING),
    (re.compile(r"electricity|bescom|water|gas|broadband|jio|airtel|vi\b|phonepe bill|recharge", re.I), SpendingCategory.UTILITIES),
    (re.compile(r"netflix|prime video|hotstar|spotify|youtube|bookmyshow|cinema|gaming|steam", re.I), SpendingCategory.ENTERTAINMENT),
    (re.compile(r"hotel|marriott|taj |airbnb|booking\.com|travel|visa fee|forex", re.I), SpendingCategory.TRAVEL),
    (re.compile(r"hospital|pharmacy|apollo|medplus|1mg|health|doctor|diagnostic", re.I), SpendingCategory.HEALTH),
    (re.compile(r"coursera|udemy|university|school|college|education", re.I), SpendingCategory.EDUCATION),
    (re.compile(r"interest|late fee|annual fee|finance charge|emi interest|gst on fee", re.I), SpendingCategory.FINANCE),
]


def _label_for_transaction(tx: Transaction) -> str:
    return " ".join(
        p
        for p in (tx.merchant, tx.description)
        if p
    )


def categorize_transaction(tx: Transaction) -> SpendingCategory:
    label = _label_for_transaction(tx)
    for pattern, category in _RULES:
        if pattern.search(label):
            return category
    return SpendingCategory.OTHER


def categorize_all(transactions: list[Transaction]) -> list[Transaction]:
    out: list[Transaction] = []
    for tx in transactions:
        cat = categorize_transaction(tx)
        out.append(tx.model_copy(update={"category": cat}))
    return out