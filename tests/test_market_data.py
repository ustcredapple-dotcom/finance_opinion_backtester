from __future__ import annotations

from unittest import TestCase

from market_belief_backtester.market_data import AssetMapping, parse_yahoo_chart


class MarketDataTests(TestCase):
    def test_parse_yahoo_chart_uses_adjusted_close_when_available(self) -> None:
        payload = {
            "chart": {
                "result": [
                    {
                        "timestamp": [1704067200, 1704153600],
                        "indicators": {
                            "quote": [{"close": [100.0, 101.0]}],
                            "adjclose": [{"adjclose": [99.5, 100.5]}],
                        },
                    }
                ],
                "error": None,
            }
        }
        mapping = AssetMapping(asset="SPX", provider="yahoo", symbol="^GSPC")

        prices = parse_yahoo_chart(payload, mapping)

        self.assertEqual(len(prices), 2)
        self.assertEqual(prices[0].asset, "SPX")
        self.assertEqual(prices[0].close, 99.5)
        self.assertEqual(prices[0].date.isoformat(), "2024-01-01")
