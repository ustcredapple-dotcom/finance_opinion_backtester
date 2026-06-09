from __future__ import annotations

from argparse import Namespace
from unittest import TestCase

from market_belief_backtester.profiles import apply_profile_defaults, normalize_profile, profile_paths


class ProfileTests(TestCase):
    def test_normalize_profile_from_zhihu_url(self) -> None:
        profile = normalize_profile("https://www.zhihu.com/people/example-token")

        self.assertEqual(profile, "example-token")

    def test_normalize_profile_from_futu_url(self) -> None:
        profile = normalize_profile("https://q.futunn.com/profile/232693481?foo=bar")

        self.assertEqual(profile, "futu_232693481")

    def test_normalize_profile_keeps_chinese_name(self) -> None:
        profile = normalize_profile("奥特之父")

        self.assertEqual(profile, "奥特之父")

    def test_profile_paths_are_isolated(self) -> None:
        paths = profile_paths("example_profile")

        self.assertEqual(str(paths.zhihu_posts), "work\\profiles\\example_profile\\zhihu_posts")
        self.assertEqual(str(paths.visual_report), "outputs\\profiles\\example_profile\\visual_backtest_report.html")

    def test_apply_profile_defaults_for_extract(self) -> None:
        args = Namespace(command="extract-judgments", profile="example_profile")

        apply_profile_defaults(args)

        self.assertEqual(args.input_dir, "work\\profiles\\example_profile\\zhihu_posts")
        self.assertEqual(args.out_csv, "outputs\\profiles\\example_profile\\statements_ai.csv")
