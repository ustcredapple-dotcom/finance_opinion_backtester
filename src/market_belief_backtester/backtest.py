from __future__ import annotations

from datetime import timedelta

from .models import BacktestResult, Direction, Statement
from .prices import CsvPriceStore


def run_backtest(
    statements: list[Statement],
    price_store: CsvPriceStore,
    neutral_band: float = 0.01,
) -> list[BacktestResult]:
    results: list[BacktestResult] = []
    for statement in statements:
        entry = price_store.first_on_or_after(statement.asset, statement.published_at.date())
        if entry is None:
            continue

        exit_target = entry.date + timedelta(days=statement.horizon_days)
        exit_point = price_store.first_on_or_after(statement.asset, exit_target)
        if exit_point is None:
            continue

        raw_return = (exit_point.close / entry.close) - 1
        signal_return = raw_return * statement.direction.side
        correct = _is_correct(statement.direction, raw_return, neutral_band)
        results.append(
            BacktestResult(
                statement=statement,
                entry_date=entry.date,
                entry_close=entry.close,
                exit_date=exit_point.date,
                exit_close=exit_point.close,
                raw_return=raw_return,
                signal_return=signal_return,
                correct=correct,
            )
        )
    return results


def _is_correct(direction: Direction, raw_return: float, neutral_band: float) -> bool:
    if direction is Direction.BULLISH:
        return raw_return > neutral_band
    if direction is Direction.BEARISH:
        return raw_return < -neutral_band
    return abs(raw_return) <= neutral_band
