from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime

from .models import BacktestResult


def render_markdown_report(results: list[BacktestResult]) -> str:
    if not results:
        return "# Market Commentary Backtest\n\nNo matched statements were backtested.\n"

    total = len(results)
    correct = sum(1 for result in results if result.correct)
    avg_signal_return = sum(result.signal_return for result in results) / total
    by_asset = _group_by_asset(results)

    lines = [
        "# Market Commentary Backtest",
        "",
        f"Generated at: {datetime.now().isoformat(timespec='seconds')}",
        "",
        "## Summary",
        "",
        f"- Backtested statements: {total}",
        f"- Accuracy: {correct / total:.1%} ({correct}/{total})",
        f"- Average signal return: {avg_signal_return:.2%}",
        "",
        "## By Asset",
        "",
        "| Asset | Statements | Accuracy | Avg signal return |",
        "| --- | ---: | ---: | ---: |",
    ]

    for asset, asset_results in sorted(by_asset.items()):
        count = len(asset_results)
        asset_correct = sum(1 for result in asset_results if result.correct)
        asset_avg = sum(result.signal_return for result in asset_results) / count
        lines.append(f"| {asset} | {count} | {asset_correct / count:.1%} | {asset_avg:.2%} |")

    lines.extend(
        [
            "",
            "## Direction Mix",
            "",
            "| Direction | Count |",
            "| --- | ---: |",
        ]
    )
    direction_counts = Counter(result.statement.direction.value for result in results)
    for direction, count in sorted(direction_counts.items()):
        lines.append(f"| {direction} | {count} |")

    lines.extend(
        [
            "",
            "## Statement Details",
            "",
            "| Published | Asset | Direction | Horizon | Return | Correct | Text | Source |",
            "| --- | --- | --- | ---: | ---: | --- | --- | --- |",
        ]
    )
    for result in sorted(results, key=lambda item: item.statement.published_at):
        statement = result.statement
        text = statement.text.replace("|", "\\|")
        source = f"[link]({statement.source_url})" if statement.source_url else ""
        lines.append(
            "| "
            f"{statement.published_at.isoformat()} | "
            f"{statement.asset} | "
            f"{statement.direction.value} | "
            f"{statement.horizon_days} | "
            f"{result.raw_return:.2%} | "
            f"{'yes' if result.correct else 'no'} | "
            f"{text} | "
            f"{source} |"
        )

    return "\n".join(lines) + "\n"


def _group_by_asset(results: list[BacktestResult]) -> dict[str, list[BacktestResult]]:
    grouped: dict[str, list[BacktestResult]] = defaultdict(list)
    for result in results:
        grouped[result.statement.asset].append(result)
    return grouped
