from __future__ import annotations

from datetime import date, datetime
from unittest import TestCase

from market_belief_backtester.models import Direction, PricePoint, Statement
from market_belief_backtester.prices import CsvPriceStore
from market_belief_backtester.visual_report import _evaluate_statement, yahoo_finance_url


class VisualReportTests(TestCase):
    def test_yahoo_finance_url_escapes_index_symbol(self) -> None:
        self.assertEqual(
            yahoo_finance_url("^GSPC"),
            "https://finance.yahoo.com/quote/%5EGSPC/history",
        )

    def test_yahoo_finance_url_for_future_symbol(self) -> None:
        self.assertEqual(
            yahoo_finance_url("GC=F"),
            "https://finance.yahoo.com/quote/GC=F/history",
        )

    def test_neutral_statement_is_display_only(self) -> None:
        statement = Statement(
            id="n1",
            author="tester",
            published_at=datetime(2026, 1, 1, 10, 0, 0),
            source_url="https://example.com",
            text="只是中性观察",
            asset="SPX",
            direction=Direction.NEUTRAL,
            horizon_days=30,
            confidence=0.3,
        )
        store = CsvPriceStore(
            [
                PricePoint(date(2026, 1, 1), "SPX", 100),
                PricePoint(date(2026, 2, 1), "SPX", 120),
            ]
        )

        evaluated = _evaluate_statement(statement, store, {"SPX": date(2026, 2, 1)}, 0.01)

        self.assertEqual(evaluated.status, "display_only")
        self.assertIsNone(evaluated.correct)
        self.assertIsNone(evaluated.raw_return)
