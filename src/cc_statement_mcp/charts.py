from __future__ import annotations

import math
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from cc_statement_mcp.models import MonthlySpendSummary, SpendingCategory, SpendingReport, Transaction

_COLORS = [
    "#4C78A8",
    "#F58518",
    "#E45756",
    "#72B7B2",
    "#54A24B",
    "#EECA3B",
    "#B279A2",
    "#FF9DA6",
    "#9D755D",
    "#BAB0AC",
]


def aggregate_monthly_spend(transactions: list[Transaction]) -> list[MonthlySpendSummary]:
    by_month: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for tx in transactions:
        if tx.transaction_date is None or tx.amount <= 0:
            continue
        key = tx.transaction_date.strftime("%Y-%m")
        by_month[key] += tx.amount
    ordered = sorted(by_month.items())
    return [MonthlySpendSummary(month=k, total=v) for k, v in ordered]


def category_spend_rows(report: SpendingReport) -> list[tuple[str, float]]:
    """Category totals aligned with the report table (all categories with spend > 0)."""
    totals: dict[SpendingCategory, Decimal] = {cat: Decimal("0") for cat in SpendingCategory}
    for tx in report.transactions:
        if tx.amount > 0:
            totals[tx.category] += tx.amount
    rows = [(cat.value, float(amount)) for cat, amount in totals.items() if amount > 0]
    rows.sort(key=lambda item: item[1], reverse=True)
    return rows


def _write_text(path: Path, content: str) -> str:
    path.write_text(content, encoding="utf-8")
    return str(path.resolve())


def _pie_svg(title: str, slices: list[tuple[str, float]]) -> str:
    total = sum(v for _, v in slices)
    if total <= 0:
        return ""
    width, height = 720, 420
    cx, cy, r = 220, 230, 130
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        f'<text x="20" y="32" font-size="18" font-family="system-ui,sans-serif">{escape(title)}</text>',
    ]
    if len(slices) == 1:
        color = _COLORS[0]
        label, value = slices[0]
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}" stroke="white" stroke-width="1"/>')
        pct = 100.0
        parts.append(
            f'<text x="440" y="80" font-size="14" font-family="system-ui,sans-serif">'
            f"{escape(label)} ({pct:.1f}%)</text>"
        )
    else:
        start = -math.pi / 2
        legend_y = 60
        for i, (label, value) in enumerate(slices):
            frac = value / total
            sweep = 2 * math.pi * frac
            end = start + sweep
            x1 = cx + r * math.cos(start)
            y1 = cy + r * math.sin(start)
            x2 = cx + r * math.cos(end)
            y2 = cy + r * math.sin(end)
            large = 1 if sweep > math.pi else 0
            color = _COLORS[i % len(_COLORS)]
            parts.append(
                f'<path d="M{cx},{cy} L{x1:.2f},{y1:.2f} A{r},{r} 0 {large},1 {x2:.2f},{y2:.2f} Z" '
                f'fill="{color}" stroke="white" stroke-width="1"/>'
            )
            pct = frac * 100
            parts.append(
                f'<rect x="430" y="{legend_y}" width="14" height="14" fill="{color}"/>'
                f'<text x="452" y="{legend_y + 12}" font-size="13" font-family="system-ui,sans-serif">'
                f"{escape(label)} ({pct:.1f}%)</text>"
            )
            legend_y += 24
            start = end
    parts.append("</svg>")
    return "\n".join(parts)


def _bar_svg(title: str, rows: list[tuple[str, float]]) -> str:
    if not rows:
        return ""
    max_val = max(v for _, v in rows) or 1.0
    margin_left = 220
    margin_top = 48
    margin_right = 100
    bar_h = 30
    gap = 12
    width = 860
    height = margin_top + len(rows) * (bar_h + gap) + 40
    max_bar = width - margin_left - margin_right
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        f'<text x="20" y="32" font-size="18" font-family="system-ui,sans-serif">{escape(title)}</text>',
    ]
    for i, (label, value) in enumerate(rows):
        y = margin_top + i * (bar_h + gap)
        w = max((value / max_val) * max_bar, 2.0 if value > 0 else 0.0)
        short = label if len(label) <= 28 else label[:26] + "…"
        parts.append(
            f'<text x="12" y="{y + 21}" font-size="12" font-family="system-ui,sans-serif">'
            f"{escape(short)}</text>"
        )
        parts.append(
            f'<rect x="{margin_left}" y="{y}" width="{w:.2f}" height="{bar_h}" fill="#4C78A8" rx="4"/>'
        )
        value_x = margin_left + w + 8
        if value_x + 70 > width:
            value_x = width - 75
        parts.append(
            f'<text x="{value_x:.1f}" y="{y + 21}" font-size="12" '
            f'font-family="system-ui,sans-serif">{value:,.2f}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _bar_png(title: str, rows: list[tuple[str, float]], path: Path) -> str:
    from PIL import Image, ImageDraw, ImageFont

    if not rows:
        return ""
    max_val = max(v for _, v in rows) or 1.0
    margin_left = 240
    margin_top = 56
    margin_right = 110
    bar_h = 28
    gap = 14
    width = 900
    height = margin_top + len(rows) * (bar_h + gap) + 48
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 14)
        title_font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 18)
    except OSError:
        font = ImageFont.load_default()
        title_font = font

    draw.text((20, 16), title, fill="#111111", font=title_font)
    plot_w = width - margin_left - margin_right
    for i, (label, value) in enumerate(rows):
        y = margin_top + i * (bar_h + gap)
        short = label if len(label) <= 32 else label[:30] + "…"
        draw.text((12, y + 6), short, fill="#333333", font=font)
        bar_w = max(int((value / max_val) * plot_w), 2 if value > 0 else 0)
        draw.rounded_rectangle(
            (margin_left, y, margin_left + bar_w, y + bar_h),
            radius=4,
            fill="#4C78A8",
        )
        draw.text(
            (margin_left + bar_w + 10, y + 6),
            f"{value:,.2f}",
            fill="#111111",
            font=font,
        )

    img.save(path, format="PNG")
    return str(path.resolve())


def _line_svg(title: str, points: list[tuple[str, float]]) -> str:
    if not points:
        return ""
    width, height = 720, 400
    margin = dict(l=60, r=30, t=50, b=70)
    plot_w = width - margin["l"] - margin["r"]
    plot_h = height - margin["t"] - margin["b"]
    vals = [v for _, v in points]
    max_v = max(vals) or 1.0
    min_v = 0.0

    def x_at(i: int) -> float:
        if len(points) == 1:
            return margin["l"] + plot_w / 2
        return margin["l"] + (i / (len(points) - 1)) * plot_w

    def y_at(v: float) -> float:
        return margin["t"] + plot_h - ((v - min_v) / (max_v - min_v or 1)) * plot_h

    coords = [(x_at(i), y_at(v)) for i, (_, v) in enumerate(points)]
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area = (
        f"{margin['l']},{margin['t'] + plot_h} "
        + poly
        + f" {coords[-1][0]:.1f},{margin['t'] + plot_h}"
    )
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        f'<text x="20" y="28" font-size="18" font-family="system-ui,sans-serif">{escape(title)}</text>',
        f'<polyline points="{poly}" fill="none" stroke="#E45756" stroke-width="2.5"/>',
        f'<polygon points="{area}" fill="#E45756" fill-opacity="0.12"/>',
    ]
    for i, (label, v) in enumerate(points):
        x, y = coords[i]
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#E45756"/>')
        parts.append(
            f'<text x="{x:.1f}" y="{height - 20}" font-size="11" text-anchor="middle" '
            f'font-family="system-ui,sans-serif" transform="rotate(-35 {x:.1f},{height - 20})">'
            f"{escape(label)}</text>"
        )
    parts.append("</svg>")
    return "\n".join(parts)


def generate_report_charts(report: SpendingReport, output_dir: Path) -> dict[str, str]:
    """Write pie (banks), bar (categories), monthly trend; category also as PNG."""
    output_dir.mkdir(parents=True, exist_ok=True)
    prefix = report.report_id
    paths: dict[str, str] = {}

    banks = [(b.bank, float(b.total_spend)) for b in report.bank_summaries if b.total_spend > 0]
    try:
        pie = _pie_svg("Spend by bank", banks)
        if pie:
            paths["banks_pie"] = _write_text(output_dir / f"{prefix}_banks_pie.svg", pie)
    except OSError as exc:
        paths["banks_pie_error"] = str(exc)

    categories = category_spend_rows(report)
    try:
        bar = _bar_svg("Spend by category", categories)
        if bar:
            paths["categories_bar"] = _write_text(output_dir / f"{prefix}_categories_bar.svg", bar)
        png_path = output_dir / f"{prefix}_categories_bar.png"
        png_written = _bar_png("Spend by category", categories, png_path)
        if png_written:
            paths["categories_bar_png"] = png_written
    except OSError as exc:
        paths["categories_bar_error"] = str(exc)

    monthly = [(m.month, float(m.total)) for m in report.monthly_summaries]
    try:
        line = _line_svg("Monthly spend trend (burn-up)", monthly)
        if line:
            paths["monthly_trend"] = _write_text(output_dir / f"{prefix}_monthly_trend.svg", line)
    except OSError as exc:
        paths["monthly_trend_error"] = str(exc)

    return paths