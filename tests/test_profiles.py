from __future__ import annotations

from argparse import Namespace
from unittest import TestCase

from market_belief_backtester.profiles import apply_profile_defaults, normalize_profile, profile_paths


class ProfileTests(TestCase):
    def test_normalize_profile_from_zhihu_url(self) -> None:
        profile = normalize_profile("https://www.zhihu.com/people/meng-zhong-de-tao-hua-yuan")

        self.assertEqual(profile, "meng-zhong-de-tao-hua-yuan")

    def test_normalize_profile_keeps_chinese_name(self) -> None:
        profile = normalize_profile("奥特之父")

        self.assertEqual(profile, "奥特之父")

    def test_profile_paths_are_isolated(self) -> None:
        paths = profile_paths("taohuayuan")

        self.assertEqual(str(paths.zhihu_posts), "work\\profiles\\taohuayuan\\zhihu_posts")
        self.assertEqual(str(paths.visual_report), "outputs\\profiles\\taohuayuan\\visual_backtest_report.html")

    def test_apply_profile_defaults_for_extract(self) -> None:
        args = Namespace(command="extract-judgments", profile="taohuayuan")

        apply_profile_defaults(args)

        self.assertEqual(args.input_dir, "work\\profiles\\taohuayuan\\zhihu_posts")
        self.assertEqual(args.out_csv, "outputs\\profiles\\taohuayuan\\statements_ai.csv")
