from __future__ import annotations

import csv
import html
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from .ingestion import load_statements_csv
from .market_data import split_asset_field
from .models import Direction, PricePoint, Statement
from .prices import CsvPriceStore


@dataclass(frozen=True)
class PriceBar:
    date: date
    open: float
    high: float
    low: float
    close: float
    adjusted_close: float
    volume: int | None = None


@dataclass(frozen=True)
class PriceSeries:
    points: list[PricePoint]
    bars: list[PriceBar] | None = None
    provider: str = ""
    symbol: str = ""
    name: str = ""
    note: str = ""


@dataclass(frozen=True)
class EvaluatedStatement:
    statement: Statement
    asset: str
    status: str
    entry_date: date | None = None
    entry_close: float | None = None
    exit_date: date | None = None
    exit_close: float | None = None
    raw_return: float | None = None
    signal_return: float | None = None
    correct: bool | None = None


@dataclass(frozen=True)
class AssetSummary:
    asset: str
    total: int
    backtested: int
    pending: int
    correct: int
    accuracy: float | None
    avg_signal_return: float | None


def generate_visual_report(
    statements_csv: str | Path,
    prices_csv: str | Path,
    out_html: str | Path,
    results_csv: str | Path,
    summary_csv: str | Path,
    neutral_band: float = 0.01,
    report_title: str = "市场观点回测可视化报告",
) -> tuple[list[EvaluatedStatement], list[AssetSummary]]:
    statements = _expand_statements(load_statements_csv(statements_csv))
    price_series = _load_price_series(prices_csv)
    price_points = [point for series in price_series.values() for point in series.points]
    price_store = CsvPriceStore(price_points)
    max_price_dates = {
        asset: max(point.date for point in series.points)
        for asset, series in price_series.items()
        if series.points
    }

    evaluated = [
        _evaluate_statement(statement, price_store, max_price_dates, neutral_band)
        for statement in statements
    ]
    summaries = _summarize(evaluated)

    write_results_csv(evaluated, results_csv, price_series)
    write_summary_csv(summaries, summary_csv, price_series)
    Path(out_html).parent.mkdir(parents=True, exist_ok=True)
    Path(out_html).write_text(
        render_html_report(evaluated, summaries, price_series, neutral_band, report_title),
        encoding="utf-8",
    )
    return evaluated, summaries


def _expand_statements(statements: list[Statement]) -> list[Statement]:
    expanded: list[Statement] = []
    for statement in statements:
        assets = split_asset_field(statement.asset)
        if not assets:
            expanded.append(statement)
            continue
        for asset in assets:
            expanded.append(
                Statement(
                    id=statement.id if len(assets) == 1 else f"{statement.id}_{asset}",
                    author=statement.author,
                    published_at=statement.published_at,
                    source_url=statement.source_url,
                    text=statement.text,
                    asset=asset,
                    direction=statement.direction,
                    horizon_days=statement.horizon_days,
                    confidence=statement.confidence,
                )
            )
    return expanded


def _load_price_series(path: str | Path) -> dict[str, PriceSeries]:
    grouped: dict[str, list[PricePoint]] = defaultdict(list)
    bars: dict[str, list[PriceBar]] = defaultdict(list)
    meta: dict[str, tuple[str, str, str, str]] = {}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            asset = row["asset"].strip().upper()
            adjusted_close = float(row["close"])
            raw_close = _parse_float(row.get("raw_close")) or adjusted_close
            open_value = _parse_float(row.get("open")) or raw_close
            high_value = _parse_float(row.get("high")) or max(open_value, raw_close)
            low_value = _parse_float(row.get("low")) or min(open_value, raw_close)
            row_date = date.fromisoformat(row["date"].strip())
            grouped[asset].append(
                PricePoint(
                    date=row_date,
                    asset=asset,
                    close=adjusted_close,
                )
            )
            bars[asset].append(
                PriceBar(
                    date=row_date,
                    open=open_value,
                    high=high_value,
                    low=low_value,
                    close=raw_close,
                    adjusted_close=adjusted_close,
                    volume=_parse_int(row.get("volume")),
                )
            )
            if asset not in meta:
                meta[asset] = (
                    (row.get("provider") or "").strip(),
                    (row.get("symbol") or "").strip(),
                    (row.get("name") or "").strip(),
                    (row.get("note") or "").strip(),
                )
    return {
        asset: PriceSeries(
            points=sorted(items, key=lambda item: item.date),
            bars=sorted(bars.get(asset, []), key=lambda item: item.date),
            provider=meta.get(asset, ("", "", "", ""))[0],
            symbol=meta.get(asset, ("", "", "", ""))[1],
            name=meta.get(asset, ("", "", "", ""))[2],
            note=meta.get(asset, ("", "", "", ""))[3],
        )
        for asset, items in grouped.items()
    }


def _evaluate_statement(
    statement: Statement,
    price_store: CsvPriceStore,
    max_price_dates: dict[str, date],
    neutral_band: float,
) -> EvaluatedStatement:
    entry = price_store.first_on_or_after(statement.asset, statement.published_at.date())
    if entry is None:
        return EvaluatedStatement(statement=statement, asset=statement.asset, status="no_price")

    if statement.direction is Direction.NEUTRAL:
        return EvaluatedStatement(
            statement=statement,
            asset=statement.asset,
            status="display_only",
            entry_date=entry.date,
            entry_close=entry.close,
        )

    exit_target = entry.date + timedelta(days=statement.horizon_days)
    exit_point = price_store.first_on_or_after(statement.asset, exit_target)
    if exit_point is None:
        max_date = max_price_dates.get(statement.asset)
        status = "pending" if max_date is not None and exit_target > max_date else "missing_exit"
        return EvaluatedStatement(
            statement=statement,
            asset=statement.asset,
            status=status,
            entry_date=entry.date,
            entry_close=entry.close,
        )

    raw_return = (exit_point.close / entry.close) - 1
    signal_return = raw_return * statement.direction.side
    correct = _is_correct(statement.direction, raw_return, neutral_band)
    return EvaluatedStatement(
        statement=statement,
        asset=statement.asset,
        status="backtested",
        entry_date=entry.date,
        entry_close=entry.close,
        exit_date=exit_point.date,
        exit_close=exit_point.close,
        raw_return=raw_return,
        signal_return=signal_return,
        correct=correct,
    )


def _is_correct(direction: Direction, raw_return: float, neutral_band: float) -> bool:
    if direction is Direction.BULLISH:
        return raw_return > neutral_band
    if direction is Direction.BEARISH:
        return raw_return < -neutral_band
    return False


def _summarize(evaluated: list[EvaluatedStatement]) -> list[AssetSummary]:
    by_asset: dict[str, list[EvaluatedStatement]] = defaultdict(list)
    for item in evaluated:
        by_asset[item.asset].append(item)

    summaries: list[AssetSummary] = []
    for asset, items in by_asset.items():
        backtested = [item for item in items if item.status == "backtested"]
        correct = sum(1 for item in backtested if item.correct)
        pending = sum(1 for item in items if item.status == "pending")
        avg_signal = (
            sum(item.signal_return or 0 for item in backtested) / len(backtested)
            if backtested
            else None
        )
        summaries.append(
            AssetSummary(
                asset=asset,
                total=len(items),
                backtested=len(backtested),
                pending=pending,
                correct=correct,
                accuracy=(correct / len(backtested) if backtested else None),
                avg_signal_return=avg_signal,
            )
        )
    return sorted(summaries, key=lambda item: (item.backtested, item.total), reverse=True)


def write_results_csv(
    evaluated: list[EvaluatedStatement],
    path: str | Path,
    price_series: dict[str, PriceSeries] | None = None,
) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "id",
                "asset",
                "name",
                "published_at",
                "direction",
                "horizon_days",
                "status",
                "entry_date",
                "entry_close",
                "exit_date",
                "exit_close",
                "raw_return",
                "signal_return",
                "correct",
                "text",
                "source_url",
            ],
        )
        writer.writeheader()
        for item in evaluated:
            statement = item.statement
            writer.writerow(
                {
                    "id": statement.id,
                    "asset": item.asset,
                    "name": (price_series or {}).get(item.asset, PriceSeries(points=[])).name,
                    "published_at": statement.published_at.isoformat(),
                    "direction": statement.direction.value,
                    "horizon_days": statement.horizon_days,
                    "status": item.status,
                    "entry_date": item.entry_date.isoformat() if item.entry_date else "",
                    "entry_close": _fmt_number(item.entry_close),
                    "exit_date": item.exit_date.isoformat() if item.exit_date else "",
                    "exit_close": _fmt_number(item.exit_close),
                    "raw_return": _fmt_percent_value(item.raw_return),
                    "signal_return": _fmt_percent_value(item.signal_return),
                    "correct": "" if item.correct is None else str(item.correct),
                    "text": statement.text,
                    "source_url": statement.source_url,
                }
            )


def write_summary_csv(
    summaries: list[AssetSummary],
    path: str | Path,
    price_series: dict[str, PriceSeries] | None = None,
) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "asset",
                "name",
                "total",
                "backtested",
                "pending",
                "correct",
                "accuracy",
                "avg_signal_return",
            ],
        )
        writer.writeheader()
        for item in summaries:
            writer.writerow(
                {
                    "asset": item.asset,
                    "name": (price_series or {}).get(item.asset, PriceSeries(points=[])).name,
                    "total": item.total,
                    "backtested": item.backtested,
                    "pending": item.pending,
                    "correct": item.correct,
                    "accuracy": _fmt_percent_value(item.accuracy),
                    "avg_signal_return": _fmt_percent_value(item.avg_signal_return),
                }
            )


def render_html_report(
    evaluated: list[EvaluatedStatement],
    summaries: list[AssetSummary],
    price_series: dict[str, PriceSeries],
    neutral_band: float,
    report_title: str = "市场观点回测可视化报告",
) -> str:
    backtested = [item for item in evaluated if item.status == "backtested"]
    correct = sum(1 for item in backtested if item.correct)
    pending = sum(1 for item in evaluated if item.status == "pending")
    accuracy = correct / len(backtested) if backtested else None
    avg_signal = sum(item.signal_return or 0 for item in backtested) / len(backtested) if backtested else None
    verdict = _verdict(accuracy, len(backtested), avg_signal)

    chart_sections = []
    for summary in summaries:
        if summary.backtested == 0 and summary.pending == 0:
            continue
        series = price_series.get(summary.asset, PriceSeries(points=[]))
        asset_statements = [item for item in evaluated if item.asset == summary.asset]
        chart_sections.append(_render_asset_section(summary, series, asset_statements))

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>{html.escape(report_title)}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif; margin: 0; color: #1f2933; background: #f6f7f9; }}
    header {{ background: #102a43; color: white; padding: 28px 36px; }}
    main {{ padding: 24px 36px 40px; max-width: 1280px; margin: 0 auto; }}
    h1 {{ margin: 0 0 8px; font-size: 28px; }}
    h2 {{ margin-top: 28px; }}
    .summary {{ display: grid; grid-template-columns: repeat(5, minmax(140px, 1fr)); gap: 12px; }}
    .metric {{ background: white; border: 1px solid #d9e2ec; border-radius: 8px; padding: 14px; }}
    .metric b {{ display: block; font-size: 22px; margin-top: 4px; }}
    .verdict {{ background: #fff7ed; border: 1px solid #fdba74; border-radius: 8px; padding: 16px; margin: 18px 0; }}
    table {{ width: 100%; border-collapse: collapse; background: white; border: 1px solid #d9e2ec; }}
    th, td {{ padding: 8px 10px; border-bottom: 1px solid #e5e7eb; text-align: left; vertical-align: top; }}
    th {{ background: #eef2f7; }}
    .asset {{ background: white; border: 1px solid #d9e2ec; border-radius: 8px; padding: 16px; margin: 18px 0; }}
    .chart-wrap {{ position: relative; border: 1px solid #d7dee8; border-radius: 8px; background: #fbfdff; padding: 10px; margin: 10px 0 12px; box-shadow: inset 0 1px 0 rgba(255,255,255,0.9); }}
    .chart {{ width: 100%; height: 440px; display: block; background: #ffffff; cursor: grab; border-radius: 6px; }}
    .chart:active {{ cursor: grabbing; }}
    .toolbar {{ display: flex; gap: 6px; align-items: center; flex-wrap: wrap; margin-bottom: 8px; color: #52616f; }}
    .toolbar button {{ border: 1px solid #c8d3df; background: #ffffff; padding: 4px 9px; border-radius: 6px; cursor: pointer; color: #23313f; font-weight: 600; }}
    .toolbar button:hover {{ background: #eef6ff; border-color: #8fb8e8; }}
    .tooltip {{ position: fixed; pointer-events: none; display: none; max-width: 420px; background: rgba(15, 23, 42, 0.94); color: white; padding: 8px 10px; border-radius: 6px; font-size: 12px; line-height: 1.45; z-index: 20; }}
    .table-scroll {{ max-height: 520px; overflow: auto; border: 1px solid #d9e2ec; border-radius: 8px; background: white; }}
    .table-scroll table {{ border: 0; }}
    .table-scroll thead th {{ position: sticky; top: 0; z-index: 1; }}
    .legend span {{ display: inline-block; margin-right: 18px; }}
    .bull {{ color: #15803d; }}
    .bear {{ color: #b91c1c; }}
    .neutral {{ color: #6b7280; }}
    .muted {{ color: #64748b; }}
    .small {{ font-size: 13px; }}
    a {{ color: #1d4ed8; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .chart-link {{ cursor: pointer; }}
    .day-groups {{ display: grid; gap: 12px; margin-top: 12px; }}
    .day-group {{ border: 1px solid #d9e2ec; border-radius: 8px; background: #ffffff; overflow: hidden; }}
    .day-summary {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 12px; background: #f8fafc; border-bottom: 1px solid #e5e7eb; }}
    .day-summary b {{ font-size: 15px; }}
    .day-counts {{ white-space: nowrap; color: #475569; font-size: 13px; }}
    .day-list {{ margin: 0; padding: 0; list-style: none; }}
    .day-item {{ display: grid; grid-template-columns: 138px 78px 72px 88px 92px minmax(240px, 1fr); gap: 8px; padding: 9px 12px; border-top: 1px solid #eef2f7; font-size: 13px; align-items: start; }}
    .day-item:first-child {{ border-top: 0; }}
    .day-time {{ color: #475569; }}
    .day-text {{ line-height: 1.45; }}
    @media (max-width: 860px) {{
      .day-item {{ grid-template-columns: 1fr; gap: 4px; }}
      .day-summary {{ align-items: flex-start; flex-direction: column; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>{html.escape(report_title)}</h1>
    <div>生成时间：{html.escape(datetime.now().isoformat(timespec="seconds"))}；看涨/看跌命中容忍区间：±{neutral_band:.1%}；neutral 仅展示不计入准确率</div>
  </header>
  <main>
    <section class="summary">
      <div class="metric">总判断数<b>{len(evaluated)}</b></div>
      <div class="metric">已完成回测<b>{len(backtested)}</b></div>
      <div class="metric">未到期<b>{pending}</b></div>
      <div class="metric">总体准确率<b>{_fmt_percent_display(accuracy)}</b></div>
      <div class="metric">平均信号收益<b>{_fmt_percent_display(avg_signal)}</b></div>
    </section>
    <section class="verdict">
      <b>结论：</b>{html.escape(verdict)}
    </section>
    <h2>分标的准确率</h2>
    {_render_summary_table(summaries, price_series)}
    <h2>行情走势与观点节点</h2>
    <div class="legend small">
      <span class="bull">▲ 当日总体看涨</span>
      <span class="bear">▼ 当日总体看跌</span>
      <span class="neutral">● 当日中性观察</span>
      <span class="muted">■ 多空混合；图中数字是当天判断条数，点击跳到当天明细</span>
    </div>
    {''.join(chart_sections)}
  </main>
  {_interactive_chart_script()}
</body>
</html>
"""


def _render_summary_table(summaries: list[AssetSummary], price_series: dict[str, PriceSeries] | None = None) -> str:
    rows = []
    for item in summaries:
        series = (price_series or {}).get(item.asset)
        name = series.name if series else ""
        rows.append(
            "<tr>"
            f"<td>{html.escape(item.asset)}</td>"
            f"<td>{html.escape(name)}</td>"
            f"<td>{item.total}</td>"
            f"<td>{item.backtested}</td>"
            f"<td>{item.pending}</td>"
            f"<td>{item.correct}</td>"
            f"<td>{_fmt_percent_display(item.accuracy)}</td>"
            f"<td>{_fmt_percent_display(item.avg_signal_return)}</td>"
            "</tr>"
        )
    return (
        "<table><thead><tr>"
        "<th>标的</th><th>中文名</th><th>判断数</th><th>已回测</th><th>未到期</th><th>命中</th><th>准确率</th><th>平均信号收益</th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def _render_asset_section(
    summary: AssetSummary,
    series: PriceSeries,
    statements: list[EvaluatedStatement],
) -> str:
    chart = _render_interactive_chart(summary.asset, series, statements)
    details = _render_statement_table(statements)
    yahoo_url = yahoo_finance_url(series.symbol) if series.provider == "yahoo" and series.symbol else ""
    display_name = f"{summary.asset}｜{series.name}" if series.name else summary.asset
    asset_title = html.escape(display_name)
    if yahoo_url:
        asset_title = f'<a href="{html.escape(yahoo_url)}" target="_blank" rel="noopener noreferrer">{asset_title}</a>'
    return f"""
    <section class="asset">
      <h3>{asset_title}：准确率 {_fmt_percent_display(summary.accuracy)}，已回测 {summary.backtested}/{summary.total}</h3>
      <p class="small muted">行情源：{_render_price_source_link(series)}{_render_note(series)}</p>
      {chart}
      {details}
    </section>
    """


def _render_interactive_chart(asset: str, series: PriceSeries, statements: list[EvaluatedStatement]) -> str:
    bars = series.bars or []
    if not bars:
        return "<p>没有行情数据。</p>"
    chart_id = f"chart_{_safe_dom_id(asset)}"
    payload = {
        "asset": asset,
        "name": series.name,
        "symbol": series.symbol,
        "sourceUrl": yahoo_finance_url(series.symbol) if series.provider == "yahoo" and series.symbol else "",
        "bars": [
            {
                "date": bar.date.isoformat(),
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "adjustedClose": bar.adjusted_close,
                "volume": bar.volume,
            }
            for bar in bars
        ],
        "statements": [_statement_chart_payload(item) for item in statements],
        "dailyGroups": _daily_group_payload(asset, statements),
    }
    return f"""
      <div class="chart-wrap" data-chart-id="{html.escape(chart_id)}">
        <div class="toolbar">
          <button type="button" data-range="30">1月</button>
          <button type="button" data-range="90">3月</button>
          <button type="button" data-range="180">6月</button>
          <button type="button" data-range="365">1年</button>
          <button type="button" data-range="all">全部</button>
          <span class="small muted">滚轮缩放，拖动平移，点击观点点打开原文</span>
        </div>
        <canvas id="{html.escape(chart_id)}" class="chart"></canvas>
        <script type="application/json" id="{html.escape(chart_id)}_data">{_json_script_payload(payload)}</script>
      </div>
    """


def _statement_chart_payload(item: EvaluatedStatement) -> dict[str, object]:
    statement = item.statement
    return {
        "date": (item.entry_date or statement.published_at.date()).isoformat(),
        "publishedAt": statement.published_at.isoformat(timespec="minutes"),
        "direction": statement.direction.value,
        "horizonDays": statement.horizon_days,
        "status": item.status,
        "correct": item.correct,
        "rawReturn": item.raw_return,
        "text": statement.text,
        "sourceUrl": statement.source_url,
    }


def _daily_group_payload(asset: str, statements: list[EvaluatedStatement]) -> list[dict[str, object]]:
    grouped: dict[date, list[EvaluatedStatement]] = defaultdict(list)
    for item in statements:
        grouped[item.statement.published_at.date()].append(item)

    payload = []
    for day, items in sorted(grouped.items()):
        sorted_items = sorted(items, key=lambda item: item.statement.published_at)
        bullish = sum(1 for item in sorted_items if item.statement.direction is Direction.BULLISH)
        bearish = sum(1 for item in sorted_items if item.statement.direction is Direction.BEARISH)
        neutral = sum(1 for item in sorted_items if item.statement.direction is Direction.NEUTRAL)
        aggregate_direction = _daily_aggregate_direction(sorted_items)
        chart_date = next(
            (item.entry_date for item in sorted_items if item.entry_date is not None),
            sorted_items[0].statement.published_at.date(),
        )
        payload.append(
            {
                "date": day.isoformat(),
                "chartDate": chart_date.isoformat(),
                "anchor": _daily_anchor(asset, day),
                "total": len(sorted_items),
                "bullish": bullish,
                "bearish": bearish,
                "neutral": neutral,
                "direction": aggregate_direction,
                "summary": _daily_summary_text(day, sorted_items),
            }
        )
    return payload


def _render_svg_chart(series: PriceSeries, statements: list[EvaluatedStatement]) -> str:
    prices = series.points
    width = 1120
    height = 330
    left = 60
    right = 24
    top = 24
    bottom = 44
    plot_w = width - left - right
    plot_h = height - top - bottom
    if not prices:
        return "<p>没有行情数据。</p>"

    dates = [point.date for point in prices]
    closes = [point.close for point in prices]
    min_date = min(dates)
    max_date = max(dates)
    min_close = min(closes)
    max_close = max(closes)
    if min_close == max_close:
        min_close *= 0.99
        max_close *= 1.01

    def x_for(value: date) -> float:
        span = max((max_date - min_date).days, 1)
        return left + ((value - min_date).days / span) * plot_w

    def y_for(value: float) -> float:
        return top + (1 - ((value - min_close) / (max_close - min_close))) * plot_h

    points = " ".join(f"{x_for(point.date):.1f},{y_for(point.close):.1f}" for point in prices)
    price_url = yahoo_finance_url(series.symbol) if series.provider == "yahoo" and series.symbol else ""
    polyline = f'<polyline points="{points}" fill="none" stroke="#2563eb" stroke-width="2"><title>点击查看 Yahoo Finance 原始行情：{html.escape(series.symbol)}</title></polyline>'
    if price_url:
        polyline = f'<a class="chart-link" href="{html.escape(price_url)}" target="_blank" rel="noopener noreferrer">{polyline}</a>'
    svg_parts = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img">',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height - bottom}" stroke="#cbd5e1"/>',
        f'<line x1="{left}" y1="{height - bottom}" x2="{width - right}" y2="{height - bottom}" stroke="#cbd5e1"/>',
        polyline,
        f'<text x="{left}" y="{height - 12}" font-size="12" fill="#64748b">{min_date.isoformat()}</text>',
        f'<text x="{width - right - 82}" y="{height - 12}" font-size="12" fill="#64748b">{max_date.isoformat()}</text>',
        f'<text x="8" y="{top + 4}" font-size="12" fill="#64748b">{max_close:.2f}</text>',
        f'<text x="8" y="{height - bottom}" font-size="12" fill="#64748b">{min_close:.2f}</text>',
    ]

    price_by_date = {point.date: point.close for point in prices}
    sorted_prices = sorted(prices, key=lambda item: item.date)
    for item in statements:
        marker_date = item.entry_date or item.statement.published_at.date()
        if marker_date < min_date or marker_date > max_date:
            continue
        close = price_by_date.get(marker_date) or _nearest_close(sorted_prices, marker_date)
        if close is None:
            continue
        color = _direction_color(item.statement.direction)
        fill = color if item.status == "backtested" else "white"
        stroke_width = "2.5" if item.correct else "1.5"
        title = html.escape(
            f"{item.statement.published_at.date().isoformat()} {item.statement.direction.value} "
            f"{item.statement.horizon_days}天：{item.statement.text}"
        )
        marker = (
            f'<circle cx="{x_for(marker_date):.1f}" cy="{y_for(close):.1f}" r="5" '
            f'fill="{fill}" stroke="{color}" stroke-width="{stroke_width}"><title>{title}</title></circle>'
        )
        if item.statement.source_url:
            marker = (
                f'<a class="chart-link" href="{html.escape(item.statement.source_url)}" target="_blank" rel="noopener noreferrer">'
                f"{marker}</a>"
            )
        svg_parts.append(marker)
    svg_parts.append("</svg>")
    return "".join(svg_parts)


def _render_statement_table(statements: list[EvaluatedStatement]) -> str:
    if not statements:
        return "<p>没有判断明细。</p>"

    grouped: dict[date, list[EvaluatedStatement]] = defaultdict(list)
    for item in statements:
        grouped[item.statement.published_at.date()].append(item)

    sections = []
    asset = statements[0].asset
    for day, items in sorted(grouped.items()):
        sorted_items = sorted(items, key=lambda item: item.statement.published_at)
        bullish = sum(1 for item in sorted_items if item.statement.direction is Direction.BULLISH)
        bearish = sum(1 for item in sorted_items if item.statement.direction is Direction.BEARISH)
        neutral = sum(1 for item in sorted_items if item.statement.direction is Direction.NEUTRAL)
        rows = []
        for item in sorted_items:
            statement = item.statement
            result = _display_result(item)
            rows.append(
                "<li class='day-item'>"
                f"<span class='day-time'>{statement.published_at.isoformat(timespec='minutes')}</span>"
                f"<span class='{_direction_class(statement.direction)}'>{statement.direction.value}</span>"
                f"<span>{statement.horizon_days}天</span>"
                f"<span>{_fmt_percent_display(item.raw_return)}</span>"
                f"<span>{html.escape(result)}</span>"
                f"<span class='day-text'>{_render_statement_link(statement)}</span>"
                "</li>"
            )
        sections.append(
            f"<section class='day-group' id='{html.escape(_daily_anchor(asset, day))}'>"
            "<div class='day-summary'>"
            f"<b>{html.escape(_daily_summary_text(day, sorted_items))}</b>"
            f"<span class='day-counts'>共 {len(sorted_items)} 条：看涨 {bullish}，看跌 {bearish}，中性 {neutral}</span>"
            "</div>"
            f"<ul class='day-list'>{''.join(rows)}</ul>"
            "</section>"
        )
    return "<div class='day-groups'>" + "".join(sections) + "</div>"


def _interactive_chart_script() -> str:
    return r"""
<script>
(() => {
  const tooltip = document.createElement("div");
  tooltip.className = "tooltip";
  document.body.appendChild(tooltip);

  const colorFor = (direction) => direction === "bullish" ? "#0b63ce" : direction === "bearish" ? "#7c3aed" : "#475569";
  const dailyColorFor = (direction) => direction === "bullish" ? "#2563eb" : direction === "bearish" ? "#7c3aed" : direction === "mixed" ? "#b45309" : "#475569";
  const fmt = (value) => Number.isFinite(value) ? value.toFixed(2) : "N/A";
  const fmtPct = (value) => Number.isFinite(value) ? (value * 100).toFixed(1) + "%" : "N/A";
  function drawStatementMarker(ctx, x, y, direction, color, filled) {
    const size = 4.8;
    ctx.beginPath();
    if (direction === "bullish") {
      ctx.moveTo(x, y - size);
      ctx.lineTo(x + size * 0.9, y + size * 0.8);
      ctx.lineTo(x - size * 0.9, y + size * 0.8);
      ctx.closePath();
    } else if (direction === "bearish") {
      ctx.moveTo(x, y + size);
      ctx.lineTo(x + size * 0.9, y - size * 0.8);
      ctx.lineTo(x - size * 0.9, y - size * 0.8);
      ctx.closePath();
    } else {
      ctx.moveTo(x, y - size);
      ctx.lineTo(x + size, y);
      ctx.lineTo(x, y + size);
      ctx.lineTo(x - size, y);
      ctx.closePath();
    }
    ctx.fillStyle = filled ? color : "rgba(255,255,255,0.96)";
    ctx.shadowColor = "rgba(15, 23, 42, 0.22)";
    ctx.shadowBlur = 4;
    ctx.shadowOffsetY = 1;
    ctx.fill();
    ctx.shadowColor = "transparent";
  }
  function drawDailyMarker(ctx, x, y, group) {
    const radius = Math.max(9, Math.min(17, 8 + Math.sqrt(group.total || 1) * 1.6));
    const direction = group.direction || "neutral";
    ctx.beginPath();
    if (direction === "bullish") {
      ctx.moveTo(x, y - radius);
      ctx.lineTo(x + radius * 0.95, y + radius * 0.82);
      ctx.lineTo(x - radius * 0.95, y + radius * 0.82);
      ctx.closePath();
    } else if (direction === "bearish") {
      ctx.moveTo(x, y + radius);
      ctx.lineTo(x + radius * 0.95, y - radius * 0.82);
      ctx.lineTo(x - radius * 0.95, y - radius * 0.82);
      ctx.closePath();
    } else if (direction === "mixed") {
      ctx.rect(x - radius * 0.8, y - radius * 0.8, radius * 1.6, radius * 1.6);
    } else {
      ctx.arc(x, y, radius, 0, Math.PI * 2);
    }
    ctx.fillStyle = dailyColorFor(direction);
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = "#ffffff";
    ctx.stroke();
    ctx.fillStyle = "#ffffff";
    ctx.font = "700 11px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(String(group.total || ""), x, y + 0.5);
    ctx.textAlign = "start";
    ctx.textBaseline = "alphabetic";
    return radius;
  }

  function initChart(canvas) {
    const dataEl = document.getElementById(canvas.id + "_data");
    if (!dataEl) return;
    const data = JSON.parse(dataEl.textContent);
    const ctx = canvas.getContext("2d");
    const state = { start: 0, end: data.bars.length - 1, dragging: false, lastX: 0, markers: [], dailyMarkers: [] };

    function resize() {
      const rect = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.max(360, Math.floor(rect.width * dpr));
      canvas.height = Math.max(320, Math.floor(rect.height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      draw();
    }

    function visibleBars() {
      return data.bars.slice(state.start, state.end + 1);
    }

    function setRange(days) {
      if (days === "all") {
        state.start = 0;
        state.end = data.bars.length - 1;
      } else {
        state.end = data.bars.length - 1;
        state.start = Math.max(0, state.end - Number(days));
      }
      draw();
    }

    function draw() {
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      ctx.clearRect(0, 0, w, h);
      const pad = { left: 58, right: 28, top: 20, bottom: 52 };
      const plotW = w - pad.left - pad.right;
      const plotH = h - pad.top - pad.bottom;
      const bars = visibleBars();
      if (!bars.length) return;

      const maxHigh = Math.max(...bars.map(b => b.high));
      const minLow = Math.min(...bars.map(b => b.low));
      const yMin = minLow - (maxHigh - minLow) * 0.06;
      const yMax = maxHigh + (maxHigh - minLow) * 0.06;
      const xForIndex = (i) => pad.left + (bars.length === 1 ? plotW / 2 : (i / (bars.length - 1)) * plotW);
      const yFor = (v) => pad.top + (1 - (v - yMin) / Math.max(yMax - yMin, 1e-9)) * plotH;

      ctx.strokeStyle = "#e1e8f0";
      ctx.lineWidth = 1;
      ctx.strokeRect(pad.left, pad.top, plotW, plotH);
      ctx.fillStyle = "#64748b";
      ctx.font = "12px -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif";
      ctx.fillText(fmt(yMax), 8, pad.top + 12);
      ctx.fillText(fmt(yMin), 8, pad.top + plotH);
      ctx.fillText(bars[0].date, pad.left, h - 16);
      ctx.fillText(bars[bars.length - 1].date, Math.max(pad.left + 100, w - pad.right - 90), h - 16);

      const barW = Math.max(2, Math.min(10, plotW / Math.max(bars.length, 1) * 0.56));
      bars.forEach((bar, i) => {
        const x = xForIndex(i);
        const up = bar.close >= bar.open;
        ctx.strokeStyle = up ? "rgba(72,132,86,0.68)" : "rgba(184,82,70,0.68)";
        ctx.fillStyle = up ? "rgba(72,132,86,0.50)" : "rgba(184,82,70,0.50)";
        ctx.beginPath();
        ctx.moveTo(x, yFor(bar.high));
        ctx.lineTo(x, yFor(bar.low));
        ctx.stroke();
        const yOpen = yFor(bar.open);
        const yClose = yFor(bar.close);
        const bodyY = Math.min(yOpen, yClose);
        const bodyH = Math.max(1, Math.abs(yOpen - yClose));
        ctx.fillRect(x - barW / 2, bodyY, barW, bodyH);
      });

      state.markers = [];
      state.dailyMarkers = [];
      const visibleDateToIndex = new Map(bars.map((b, i) => [b.date, i]));
      function localIndexForDate(dateText) {
        let localIndex = visibleDateToIndex.get(dateText);
        if (localIndex !== undefined) return localIndex;
        const target = Date.parse(dateText);
        let best = -1, bestDist = Infinity;
        bars.forEach((b, i) => {
          const dist = Math.abs(Date.parse(b.date) - target);
          if (dist < bestDist) { bestDist = dist; best = i; }
        });
        return best;
      }

      (data.dailyGroups || []).forEach((group) => {
        const localIndex = localIndexForDate(group.chartDate || group.date);
        if (localIndex < 0 || localIndex >= bars.length) return;
        const bar = bars[localIndex];
        const x = xForIndex(localIndex);
        const y = Math.max(pad.top + 18, yFor(bar.high) - 20);
        const radius = drawDailyMarker(ctx, x, y, group);
        state.dailyMarkers.push({ x, y, r: radius, group, bar });
      });

    }

    function markerAt(clientX, clientY) {
      const rect = canvas.getBoundingClientRect();
      const x = clientX - rect.left;
      const y = clientY - rect.top;
      const daily = state.dailyMarkers.find(m => Math.hypot(m.x - x, m.y - y) <= m.r + 4);
      if (daily) return daily;
      return state.markers.find(m => Math.hypot(m.x - x, m.y - y) <= m.r + 3);
    }

    canvas.addEventListener("mousemove", (event) => {
      if (state.dragging) {
        const dx = event.clientX - state.lastX;
        state.lastX = event.clientX;
        const visible = state.end - state.start + 1;
        const step = Math.round(-dx / Math.max(canvas.clientWidth, 1) * visible);
        if (step) {
          state.start = Math.max(0, Math.min(data.bars.length - visible, state.start + step));
          state.end = state.start + visible - 1;
          draw();
        }
        return;
      }
      const marker = markerAt(event.clientX, event.clientY);
      if (!marker) {
        tooltip.style.display = "none";
        return;
      }
      const b = marker.bar;
      if (marker.group) {
        const g = marker.group;
        tooltip.innerHTML = `<b>${g.summary}</b><br>` +
          `看涨 ${g.bullish}，看跌 ${g.bearish}，中性 ${g.neutral}<br>` +
          `K线 ${b.date}: O ${fmt(b.open)} H ${fmt(b.high)} L ${fmt(b.low)} C ${fmt(b.close)}<br>` +
          `点击跳到当天明细`;
      } else {
        const s = marker.statement;
        tooltip.innerHTML = `<b>${s.publishedAt}</b><br>${s.direction} / ${s.horizonDays}天 / ${s.status}<br>` +
          `K线 ${b.date}: O ${fmt(b.open)} H ${fmt(b.high)} L ${fmt(b.low)} C ${fmt(b.close)}<br>` +
          `实际涨跌：${fmtPct(s.rawReturn)}<br>${String(s.text || "").slice(0, 180)}`;
      }
      tooltip.style.display = "block";
      tooltip.style.left = Math.min(event.clientX + 14, window.innerWidth - 440) + "px";
      tooltip.style.top = Math.min(event.clientY + 14, window.innerHeight - 160) + "px";
    });
    canvas.addEventListener("mouseleave", () => { tooltip.style.display = "none"; state.dragging = false; });
    canvas.addEventListener("mousedown", (event) => { state.dragging = true; state.lastX = event.clientX; });
    window.addEventListener("mouseup", () => { state.dragging = false; });
    canvas.addEventListener("click", (event) => {
      const marker = markerAt(event.clientX, event.clientY);
      if (marker?.group?.anchor) {
        document.getElementById(marker.group.anchor)?.scrollIntoView({ behavior: "smooth", block: "start" });
      } else if (marker && marker.statement.sourceUrl) {
        window.open(marker.statement.sourceUrl, "_blank", "noopener,noreferrer");
      }
    });
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      const visible = state.end - state.start + 1;
      const nextVisible = Math.max(12, Math.min(data.bars.length, Math.round(visible * (event.deltaY > 0 ? 1.18 : 0.82))));
      const rect = canvas.getBoundingClientRect();
      const anchor = (event.clientX - rect.left) / Math.max(rect.width, 1);
      const center = state.start + visible * anchor;
      state.start = Math.max(0, Math.min(data.bars.length - nextVisible, Math.round(center - nextVisible * anchor)));
      state.end = state.start + nextVisible - 1;
      draw();
    }, { passive: false });

    const wrap = canvas.closest(".chart-wrap");
    wrap?.querySelectorAll("[data-range]").forEach(btn => btn.addEventListener("click", () => setRange(btn.dataset.range)));
    setRange("all");
    new ResizeObserver(resize).observe(canvas);
    resize();
  }

  document.querySelectorAll("canvas.chart").forEach(initChart);
})();
</script>
"""


def _daily_anchor(asset: str, day: date) -> str:
    return f"day_{_safe_dom_id(asset)}_{day.isoformat().replace('-', '_')}"


def _daily_aggregate_direction(items: list[EvaluatedStatement]) -> str:
    bullish = sum(1 for item in items if item.statement.direction is Direction.BULLISH)
    bearish = sum(1 for item in items if item.statement.direction is Direction.BEARISH)
    if bullish > bearish:
        return "bullish"
    if bearish > bullish:
        return "bearish"
    if bullish and bearish:
        return "mixed"
    return "neutral"


def _daily_summary_text(day: date, items: list[EvaluatedStatement]) -> str:
    bullish = sum(1 for item in items if item.statement.direction is Direction.BULLISH)
    bearish = sum(1 for item in items if item.statement.direction is Direction.BEARISH)
    neutral = sum(1 for item in items if item.statement.direction is Direction.NEUTRAL)
    dominant = "中性观察"
    if bullish > bearish and bullish >= neutral:
        dominant = "整体偏看涨"
    elif bearish > bullish and bearish >= neutral:
        dominant = "整体偏看跌"
    elif bullish and bearish:
        dominant = "多空混合"
    return f"{day.isoformat()}：{dominant}，共 {len(items)} 条判断"


def _nearest_close(prices: list[PricePoint], target: date) -> float | None:
    for point in prices:
        if point.date >= target:
            return point.close
    return None


def _parse_float(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _parse_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def _safe_dom_id(value: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", value)
    return safe.strip("_") or "asset"


def _json_script_payload(value: object) -> str:
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def _render_note(series: PriceSeries) -> str:
    if not series.note:
        return ""
    return f"；说明：{html.escape(series.note)}"


def _direction_color(direction: Direction) -> str:
    if direction is Direction.BULLISH:
        return "#15803d"
    if direction is Direction.BEARISH:
        return "#b91c1c"
    return "#6b7280"


def _display_result(item: EvaluatedStatement) -> str:
    if item.status == "display_only":
        return "仅展示"
    if item.status == "pending":
        return "未到期"
    if item.correct is True:
        return "命中"
    if item.correct is False:
        return "未命中"
    return item.status


def _direction_class(direction: Direction) -> str:
    if direction is Direction.BULLISH:
        return "bull"
    if direction is Direction.BEARISH:
        return "bear"
    return "neutral"


def _verdict(accuracy: float | None, count: int, avg_signal_return: float | None) -> str:
    if count < 30:
        return "样本还太少，暂时不应该据此形成信任结论。"
    if accuracy is None:
        return "没有足够的已到期样本，暂时无法判断。"
    if accuracy >= 0.6 and (avg_signal_return or 0) > 0:
        return "已到期样本表现较好，但仍只能作为参考，不能单独作为投资依据。"
    if accuracy >= 0.5:
        return "命中率接近或略高于随机水平，只适合作为一个观点来源，不能盲信。"
    return "按当前已到期样本看，整体命中率偏低，不建议盲目信任；最多把她的观点当作待验证假设。"


def _fmt_percent_value(value: float | None) -> str:
    return "" if value is None else f"{value:.6f}"


def _fmt_percent_display(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.1%}"


def _fmt_number(value: float | None) -> str:
    return "" if value is None else f"{value:.8g}"


def yahoo_finance_url(symbol: str) -> str:
    return f"https://finance.yahoo.com/quote/{symbol.replace('^', '%5E')}/history"


def _render_price_source_link(series: PriceSeries) -> str:
    if not series.symbol:
        return "未知"
    label = f"{series.provider or 'unknown'} / {series.symbol}"
    if series.provider == "yahoo":
        return f'<a href="{html.escape(yahoo_finance_url(series.symbol))}" target="_blank" rel="noopener noreferrer">{html.escape(label)}</a>'
    return html.escape(label)


def _render_statement_link(statement: Statement) -> str:
    text = html.escape(statement.text[:120])
    if statement.source_url:
        return f'<a href="{html.escape(statement.source_url)}" target="_blank" rel="noopener noreferrer">{text}</a>'
    return text
