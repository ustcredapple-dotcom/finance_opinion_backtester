from __future__ import annotations

from datetime import datetime
from unittest import TestCase

from market_belief_backtester.backtest import run_backtest
from market_belief_backtester.models import Direction, PricePoint, Statement
from market_belief_backtester.prices import CsvPriceStore


class BacktestTests(TestCase):
    def test_bullish_statement_is_correct_when_price_rises_past_band(self) -> None:
        statement = _statement("XAUUSD", Direction.BULLISH, horizon_days=7)
        store = CsvPriceStore(
            [
                PricePoint(statement.published_at.date(), "XAUUSD", 100.0),
                PricePoint(statement.published_at.date().replace(day=8), "XAUUSD", 103.0),
            ]
        )

        result = run_backtest([statement], store, neutral_band=0.01)[0]

        self.assertTrue(result.correct)
        self.assertEqual(round(result.signal_return, 4), 0.03)

    def test_bearish_statement_is_correct_when_price_falls_past_band(self) -> None:
        statement = _statement("CSI300", Direction.BEARISH, horizon_days=7)
        store = CsvPriceStore(
            [
                PricePoint(statement.published_at.date(), "CSI300", 100.0),
                PricePoint(statement.published_at.date().replace(day=8), "CSI300", 96.0),
            ]
        )

        result = run_backtest([statement], store, neutral_band=0.01)[0]

        self.assertTrue(result.correct)
        self.assertEqual(round(result.signal_return, 4), 0.04)

    def test_neutral_statement_is_correct_inside_band(self) -> None:
        statement = _statement("XAUUSD", Direction.NEUTRAL, horizon_days=7)
        store = CsvPriceStore(
            [
                PricePoint(statement.published_at.date(), "XAUUSD", 100.0),
                PricePoint(statement.published_at.date().replace(day=8), "XAUUSD", 100.5),
            ]
        )

        result = run_backtest([statement], store, neutral_band=0.01)[0]

        self.assertTrue(result.correct)
        self.assertEqual(result.signal_return, 0)


def _statement(asset: str, direction: Direction, horizon_days: int) -> Statement:
    return Statement(
        id=f"{asset}-{direction.value}",
        author="Example Author",
        published_at=datetime.fromisoformat("2024-01-01T10:00:00+08:00"),
        source_url="https://example.com",
        text="sample",
        asset=asset,
        direction=direction,
        horizon_days=horizon_days,
        confidence=None,
    )

