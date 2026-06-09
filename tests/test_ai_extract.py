from __future__ import annotations

import tempfile
from pathlib import Path
from unittest import TestCase

from market_belief_backtester.ai_extract import Judgment, parse_judgment_json, resolve_unknown_judgments


class AiExtractTests(TestCase):
    def test_parse_judgment_json_normalizes_chinese_direction(self) -> None:
        content = """
        {
          "judgments": [
            {
              "published_at": "2024-01-01T10:00:00+08:00",
              "source_url": "https://example.com",
              "summary": "黄金中期偏强",
              "asset": "xauusd",
              "direction": "看涨",
              "horizon_days": 30,
              "confidence": 0.7,
              "evidence": "黄金仍偏强"
            }
          ]
        }
        """

        judgments = parse_judgment_json(content, source_file="post.md")

        self.assertEqual(len(judgments), 1)
        self.assertEqual(judgments[0].asset, "XAUUSD")
        self.assertEqual(judgments[0].direction, "bullish")

    def test_known_chinese_asset_name_is_resolved(self) -> None:
        content = """
        {
          "judgments": [
            {
              "asset": "UNKNOWN",
              "asset_name": "SK海力士",
              "direction": "bearish",
              "summary": "作者看空SK海力士。",
              "published_at": "2026-01-01T00:00:00+08:00",
              "source_url": "https://example.com"
            }
          ]
        }
        """

        judgments = parse_judgment_json(content)

        self.assertEqual(judgments[0].asset, "SKHYNIX")

    def test_samsung_alias_is_resolved(self) -> None:
        content = """
        {
          "judgments": [
            {
              "asset": "UNKNOWN",
              "asset_name": "三星电子",
              "direction": "bullish",
              "summary": "作者看多三星电子。",
              "published_at": "2026-01-01T00:00:00+08:00",
              "source_url": "https://example.com"
            }
          ]
        }
        """

        judgments = parse_judgment_json(content)

        self.assertEqual(judgments[0].asset, "SAMSUNG")

    def test_hong_kong_and_japan_aliases_are_resolved(self) -> None:
        content = """
        {
          "judgments": [
            {"asset": "UNKNOWN", "asset_name": "恒生科技", "direction": "bearish"},
            {"asset": "UNKNOWN", "asset_name": "日经225", "direction": "bullish"}
          ]
        }
        """

        judgments = parse_judgment_json(content)

        self.assertEqual(judgments[0].asset, "HSTECH")
        self.assertEqual(judgments[1].asset, "NIKKEI")
        self.assertEqual(judgments[0].horizon_days, 30)

    def test_longer_alias_wins_for_us_tech_stocks(self) -> None:
        content = """
        {
          "judgments": [
            {"asset": "UNKNOWN", "asset_name": "美股科技股", "direction": "bearish"}
          ]
        }
        """

        judgments = parse_judgment_json(content)

        self.assertEqual(judgments[0].asset, "US_TECH")

    def test_second_pass_resolves_unknown_using_candidate_map(self) -> None:
        class FakeExtractor:
            def resolve_unknown_assets(self, unresolved, known_assets):
                return {
                    unresolved[0]["id"]: {
                        "asset": "GUANGXIEMEDIA,HENGDIANFILM",
                        "confidence": 0.8,
                        "reason": "影视相关股票代理",
                        "proxy_name": "光线传媒、横店影视",
                    }
                }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset_map = root / "asset_map.csv"
            asset_map.write_text(
                "asset,provider,symbol,name,note\n"
                "GUANGXIEMEDIA,yahoo,300251.SZ,光线传媒,\n"
                "HENGDIANFILM,yahoo,603103.SS,横店影视,\n",
                encoding="utf-8-sig",
            )
            judgments = [
                Judgment(
                    source_file="post.md",
                    published_at="",
                    source_url="",
                    summary="飞驰人生3相关股票可能受益。",
                    asset="UNKNOWN",
                    direction="bullish",
                    horizon_days=30,
                    confidence=0.7,
                    evidence="",
                    asset_name="飞驰人生3相关股票",
                )
            ]

            resolved, audit = resolve_unknown_judgments(
                judgments=judgments,
                extractor=FakeExtractor(),
                asset_map_csv=asset_map,
                cache_dir=root,
                force=True,
            )

        self.assertEqual(resolved[0].asset, "GUANGXIEMEDIA,HENGDIANFILM")
        self.assertEqual(audit[0]["accepted"], "True")
