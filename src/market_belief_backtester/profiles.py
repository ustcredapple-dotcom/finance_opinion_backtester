from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


@dataclass(frozen=True)
class ProfilePaths:
    profile: str
    zhihu_posts: Path
    ai_cache: Path
    prices: Path
    ai_analysis: Path
    statements: Path
    judgments: Path
    ai_errors: Path
    asset_resolutions: Path
    price_errors: Path
    backtest_report: Path
    visual_report: Path
    backtest_results: Path
    accuracy_by_asset: Path


def normalize_profile(value: str) -> str:
    value = value.strip()
    parsed = urlparse(value)
    if parsed.netloc:
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) >= 2 and parts[0] == "people":
            value = parts[1]
        elif len(parts) >= 2 and parts[0] == "profile" and "futunn.com" in parsed.netloc.lower():
            value = f"futu_{parts[1]}"
    value = value.lower()
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", value)
    value = re.sub(r"\s+", "-", value)
    value = re.sub(r"-{2,}", "-", value)
    value = value.strip(".-_")
    if not value:
        raise ValueError("归档名不能为空。可以填英文代号，例如 example_profile；也可以点“从主页生成”。")
    return value


def profile_paths(profile: str) -> ProfilePaths:
    slug = normalize_profile(profile)
    work_root = Path("work") / "profiles" / slug
    output_root = Path("outputs") / "profiles" / slug
    data_root = Path("data") / "profiles" / slug
    return ProfilePaths(
        profile=slug,
        zhihu_posts=work_root / "zhihu_posts",
        ai_cache=work_root / "ai_cache",
        prices=data_root / "prices_market.csv",
        ai_analysis=output_root / "ai_analysis.csv",
        statements=output_root / "statements_ai.csv",
        judgments=output_root / "judgments.jsonl",
        ai_errors=output_root / "ai_errors.csv",
        asset_resolutions=output_root / "asset_resolutions.csv",
        price_errors=output_root / "price_errors.csv",
        backtest_report=output_root / "backtest_report.md",
        visual_report=output_root / "visual_backtest_report.html",
        backtest_results=output_root / "backtest_results.csv",
        accuracy_by_asset=output_root / "accuracy_by_asset.csv",
    )


def apply_profile_defaults(args: object) -> None:
    profile = getattr(args, "profile", None)
    if not profile:
        return
    paths = profile_paths(profile)
    command = getattr(args, "command", "")

    if command == "zhihu-fetch":
        setattr(args, "out_dir", str(paths.zhihu_posts))
    elif command in {"rss-fetch", "web-fetch", "futu-fetch", "statement-csv-import"}:
        setattr(args, "out_dir", str(paths.zhihu_posts))
    elif command == "zhihu-clean-paid":
        setattr(args, "dir", str(paths.zhihu_posts))
    elif command == "extract-judgments":
        setattr(args, "input_dir", str(paths.zhihu_posts))
        setattr(args, "analysis_csv", str(paths.ai_analysis))
        setattr(args, "out_csv", str(paths.statements))
        setattr(args, "out_jsonl", str(paths.judgments))
        setattr(args, "errors_csv", str(paths.ai_errors))
        setattr(args, "asset_resolution_csv", str(paths.asset_resolutions))
        setattr(args, "cache_dir", str(paths.ai_cache))
    elif command == "fetch-prices":
        setattr(args, "statements", str(paths.statements))
        setattr(args, "out", str(paths.prices))
        setattr(args, "errors_csv", str(paths.price_errors))
    elif command == "visual-report":
        setattr(args, "statements", str(paths.statements))
        setattr(args, "prices", str(paths.prices))
        setattr(args, "out_html", str(paths.visual_report))
        setattr(args, "results_csv", str(paths.backtest_results))
        setattr(args, "summary_csv", str(paths.accuracy_by_asset))
    elif command == "backtest":
        setattr(args, "statements", str(paths.statements))
        setattr(args, "prices", str(paths.prices))
        setattr(args, "out", str(paths.backtest_report))
