from __future__ import annotations

from unittest import TestCase

from market_belief_backtester.market_data import AssetMapping, parse_sina_futures_daily, parse_yahoo_chart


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

    def test_parse_sina_futures_old_array_payload(self) -> None:
        payload = '[["2024-01-02","8000.000","8100.000","7900.000","8050.000","12345"]]'
        mapping = AssetMapping(asset="RAPESEED_OIL", provider="sina_futures", symbol="OI0", name="菜油连续")

        prices = parse_sina_futures_daily(payload, mapping)

        self.assertEqual(len(prices), 1)
        self.assertEqual(prices[0].asset, "RAPESEED_OIL")
        self.assertEqual(prices[0].close, 8050.0)
        self.assertEqual(prices[0].volume, 12345)

    def test_parse_sina_futures_new_jsonp_payload(self) -> None:
        payload = '/*x*/\nvar _UR0=([{"d":"2024-01-02","o":"1800","h":"1820","l":"1790","c":"1810","v":"456"}]);'
        mapping = AssetMapping(asset="UREA", provider="sina_futures", symbol="UR0", name="尿素连续")

        prices = parse_sina_futures_daily(payload, mapping)

        self.assertEqual(len(prices), 1)
        self.assertEqual(prices[0].asset, "UREA")
        self.assertEqual(prices[0].close, 1810.0)
        self.assertEqual(prices[0].provider, "sina_futures")
