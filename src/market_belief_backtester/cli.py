from __future__ import annotations

import argparse
from pathlib import Path

from .ai_extract import (
    DEFAULT_DEEPSEEK_BASE_URL,
    DEFAULT_DEEPSEEK_MODEL,
    DeepSeekExtractor,
    extract_posts_to_files,
    load_prompt,
)
from .backtest import run_backtest
from .ingestion import load_statements_csv
from .market_data import fetch_prices_for_statements
from .prices import CsvPriceStore
from .profiles import apply_profile_defaults, profile_paths
from .report import render_markdown_report
from .sources import fetch_futu_profile, fetch_rss_items, fetch_web_page, import_statement_csv
from .visual_report import generate_visual_report
from .zhihu import ZhihuClient, ZhihuRequestError, clean_paid_posts, fetch_user_posts, load_cookie


def main() -> None:
    parser = argparse.ArgumentParser(prog="mbt", description="市场观点采集、AI 结构化和回测工具。")
    subparsers = parser.add_subparsers(dest="command")

    fetch_parser = subparsers.add_parser("zhihu-fetch", help="采集知乎用户公开回答和文章，并保存到本地。")
    _add_profile_arg(fetch_parser)
    fetch_parser.add_argument("--user", required=True, help="知乎用户主页地址或 people 后面的 token。")
    fetch_parser.add_argument("--out-dir", default="work/zhihu_posts", help="帖子保存目录。")
    fetch_parser.add_argument("--cookie-file", help="可选，保存知乎 Cookie 的文本文件。")
    fetch_parser.add_argument("--cookie", help="可选，直接传入知乎 Cookie。")
    fetch_parser.add_argument("--max-pages", type=int, default=3, help="每类内容最多采集页数。")
    fetch_parser.add_argument("--limit", type=int, default=20, help="每页条数。")
    fetch_parser.add_argument("--sleep", type=float, default=1.5, help="请求间隔秒数。")
    fetch_parser.add_argument("--no-answers", action="store_true", help="不采集回答。")
    fetch_parser.add_argument("--no-articles", action="store_true", help="不采集文章。")
    fetch_parser.add_argument(
        "--include-paid-excerpts",
        action="store_true",
        help="保留付费专栏露出的开头片段。默认会跳过，避免污染回测。",
    )
    fetch_parser.set_defaults(func=_cmd_zhihu_fetch)

    clean_parser = subparsers.add_parser("zhihu-clean-paid", help="清理已经保存的付费专栏片段。")
    _add_profile_arg(clean_parser)
    clean_parser.add_argument("--dir", default="work/zhihu_posts", help="知乎帖子保存目录。")
    clean_parser.add_argument("--dry-run", action="store_true", help="只检查，不移动文件。")
    clean_parser.set_defaults(func=_cmd_zhihu_clean_paid)

    rss_parser = subparsers.add_parser("rss-fetch", help="采集 RSS/Atom 发言源，并保存成 Markdown。")
    _add_profile_arg(rss_parser)
    rss_parser.add_argument("--feed-url", required=True, help="RSS/Atom feed URL。")
    rss_parser.add_argument("--out-dir", default="work/source_posts", help="保存目录。")
    rss_parser.add_argument("--author", default="", help="默认作者名，例如 示例作者。")
    rss_parser.add_argument("--source-type", default="rss", help="来源类型标签，例如 trump-rss。")
    rss_parser.add_argument("--max-items", type=int, default=50, help="最多保存条数。")
    rss_parser.set_defaults(func=_cmd_rss_fetch)

    web_parser = subparsers.add_parser("web-fetch", help="采集单个公开网页，并保存成 Markdown。")
    _add_profile_arg(web_parser)
    web_parser.add_argument("--url", required=True, help="公开网页 URL。")
    web_parser.add_argument("--out-dir", default="work/source_posts", help="保存目录。")
    web_parser.add_argument("--author", default="", help="作者名。")
    web_parser.add_argument("--title", default="", help="手工指定标题。")
    web_parser.add_argument("--published-at", default="", help="手工指定发布时间，ISO 8601。")
    web_parser.add_argument("--source-type", default="web", help="来源类型标签。")
    web_parser.set_defaults(func=_cmd_web_fetch)

    futu_parser = subparsers.add_parser("futu-fetch", help="采集富途牛牛公开 profile 页面，并保存成 Markdown。")
    _add_profile_arg(futu_parser)
    futu_parser.add_argument("--url", required=True, help="富途牛牛 profile 页面 URL。")
    futu_parser.add_argument("--out-dir", default="work/source_posts", help="保存目录。")
    futu_parser.add_argument("--author", default="", help="作者名。")
    futu_parser.add_argument("--auth-header", default="", help="可选，请求头，例如 Cookie: ... 或 Authorization: Bearer ...")
    futu_parser.add_argument("--max-items", type=int, default=50, help="最多保存条数。")
    futu_parser.set_defaults(func=_cmd_futu_fetch)

    csv_import_parser = subparsers.add_parser("statement-csv-import", help="导入外部发言 CSV，并保存成 Markdown。")
    _add_profile_arg(csv_import_parser)
    csv_import_parser.add_argument("--csv", required=True, help="CSV 路径，支持 title/author/published_at/url/text 字段。")
    csv_import_parser.add_argument("--out-dir", default="work/source_posts", help="保存目录。")
    csv_import_parser.add_argument("--author", default="", help="默认作者名。")
    csv_import_parser.add_argument("--source-type", default="csv", help="来源类型标签。")
    csv_import_parser.set_defaults(func=_cmd_statement_csv_import)

    price_parser = subparsers.add_parser("fetch-prices", help="根据 AI 判断表自动下载相关标的历史行情。")
    _add_profile_arg(price_parser)
    price_parser.add_argument("--statements", default="outputs/statements_ai.csv", help="AI 生成的判断 CSV。")
    price_parser.add_argument("--asset-map", default="data/asset_map.csv", help="标的到行情代码的映射表。")
    price_parser.add_argument("--out", default="data/prices_market.csv", help="行情 CSV 输出路径。")
    price_parser.add_argument("--errors-csv", default="outputs/price_errors.csv", help="行情下载错误记录。")
    price_parser.add_argument("--start", help="可选，强制起始日期，格式 YYYY-MM-DD。")
    price_parser.add_argument("--end", help="可选，强制结束日期，格式 YYYY-MM-DD。")
    price_parser.add_argument("--sleep", type=float, default=0.8, help="每个标的下载间隔秒数。")
    price_parser.set_defaults(func=_cmd_fetch_prices)

    visual_parser = subparsers.add_parser("visual-report", help="生成带行情走势和观点标注的可视化回测报告。")
    _add_profile_arg(visual_parser)
    visual_parser.add_argument("--statements", default="outputs/statements_ai.csv", help="AI 生成的判断 CSV。")
    visual_parser.add_argument("--prices", default="data/prices_market.csv", help="行情 CSV。")
    visual_parser.add_argument("--out-html", default="outputs/visual_backtest_report.html", help="HTML 图表报告输出。")
    visual_parser.add_argument("--results-csv", default="outputs/backtest_results.csv", help="逐条回测明细 CSV。")
    visual_parser.add_argument("--summary-csv", default="outputs/accuracy_by_asset.csv", help="分标的准确率 CSV。")
    visual_parser.add_argument("--report-title", default="市场观点回测可视化报告", help="HTML 报告标题。")
    visual_parser.add_argument("--neutral-band", type=float, default=0.01, help="震荡容忍区间，例如 0.01 表示正负 1%%。")
    visual_parser.set_defaults(func=_cmd_visual_report)

    extract_parser = subparsers.add_parser("extract-judgments", help="调用 DeepSeek，把帖子压缩成可回测判断。")
    _add_profile_arg(extract_parser)
    extract_parser.add_argument("--input-dir", default="work/zhihu_posts", help="帖子目录，优先读取其中的 text/*.md。")
    extract_parser.add_argument("--out-jsonl", default="outputs/judgments.jsonl", help="结构化判断 JSONL 输出。")
    extract_parser.add_argument("--out-csv", default="outputs/statements_ai.csv", help="可直接回测的言论 CSV 输出。")
    extract_parser.add_argument("--analysis-csv", default="outputs/ai_analysis.csv", help="给人看的归纳分析 CSV 输出。")
    extract_parser.add_argument("--errors-csv", default="outputs/ai_errors.csv", help="AI 调用失败记录 CSV。")
    extract_parser.add_argument("--asset-map", default="data/asset_map.csv", help="二次标的映射候选表。")
    extract_parser.add_argument("--asset-resolution-csv", default="outputs/asset_resolutions.csv", help="UNKNOWN 标的二次映射审计表。")
    extract_parser.add_argument("--cache-dir", default="work/ai_cache", help="AI 结果缓存目录，用于断点续跑。")
    extract_parser.add_argument("--prompt-file", help="自定义提示词文件；默认使用内置提示词。")
    extract_parser.add_argument("--model", default=DEFAULT_DEEPSEEK_MODEL, help="DeepSeek 模型名。")
    extract_parser.add_argument("--base-url", default=DEFAULT_DEEPSEEK_BASE_URL, help="OpenAI 兼容 API base URL。")
    extract_parser.add_argument("--timeout", type=int, default=60, help="单次 API 请求超时秒数。")
    extract_parser.add_argument("--limit", type=int, help="只分析前 N 个 Markdown 文件，适合先试跑。")
    extract_parser.add_argument("--force", action="store_true", help="忽略缓存，强制重新调用 AI。")
    extract_parser.set_defaults(func=_cmd_extract_judgments)

    backtest_parser = subparsers.add_parser("backtest", help="根据言论 CSV 和行情 CSV 生成回测报告。")
    _add_profile_arg(backtest_parser)
    _add_backtest_args(backtest_parser)
    backtest_parser.set_defaults(func=_cmd_backtest)

    profile_parser = subparsers.add_parser("profile-paths", help="查看某个博主 profile 的所有输入输出路径。")
    profile_parser.add_argument("--profile", required=True, help="归档代号，例如 example_profile。")
    profile_parser.set_defaults(func=_cmd_profile_paths)

    _add_backtest_args(parser, required=False)
    args = parser.parse_args()

    if hasattr(args, "func"):
        apply_profile_defaults(args)
        args.func(args)
        return
    if args.statements and args.prices:
        _cmd_backtest(args)
        return
    parser.print_help()


def _add_profile_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--profile", help="归档代号。设置后自动使用独立 work/data/outputs 路径。")


def _add_backtest_args(parser: argparse.ArgumentParser, required: bool = True) -> None:
    parser.add_argument("--statements", required=required, help="带时间戳的市场观点 CSV。")
    parser.add_argument("--prices", required=required, help="历史收盘价 CSV。")
    parser.add_argument("--out", default="outputs/backtest_report.md", help="Markdown 报告输出路径。")
    parser.add_argument(
        "--neutral-band",
        type=float,
        default=0.01,
        help="震荡容忍区间，例如 0.01 表示正负 1%%。",
    )


def _cmd_backtest(args: argparse.Namespace) -> None:
    statements = load_statements_csv(args.statements)
    prices = CsvPriceStore.from_csv(args.prices)
    results = run_backtest(statements, prices, neutral_band=args.neutral_band)
    report = render_markdown_report(results)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    print(f"已写入 {out_path}，共回测 {len(results)} 条判断。")


def _cmd_profile_paths(args: argparse.Namespace) -> None:
    paths = profile_paths(args.profile)
    print(f"profile：{paths.profile}")
    print(f"知乎归档：{paths.zhihu_posts}")
    print(f"AI缓存：{paths.ai_cache}")
    print(f"行情数据：{paths.prices}")
    print(f"AI归纳表：{paths.ai_analysis}")
    print(f"可回测判断：{paths.statements}")
    print(f"AI原始JSONL：{paths.judgments}")
    print(f"AI错误记录：{paths.ai_errors}")
    print(f"标的映射审计：{paths.asset_resolutions}")
    print(f"行情错误记录：{paths.price_errors}")
    print(f"Markdown回测报告：{paths.backtest_report}")
    print(f"HTML可视化报告：{paths.visual_report}")
    print(f"逐条回测明细：{paths.backtest_results}")
    print(f"分标的准确率：{paths.accuracy_by_asset}")


def _cmd_zhihu_fetch(args: argparse.Namespace) -> None:
    cookie = load_cookie(cookie=args.cookie, cookie_file=args.cookie_file)
    client = ZhihuClient(cookie=cookie)
    try:
        posts = fetch_user_posts(
            user_url_or_token=args.user,
            out_dir=args.out_dir,
            client=client,
            include_answers=not args.no_answers,
            include_articles=not args.no_articles,
            max_pages=args.max_pages,
            limit=args.limit,
            sleep_seconds=args.sleep,
            skip_paid_excerpts=not args.include_paid_excerpts,
        )
    except ZhihuRequestError as exc:
        print(f"知乎采集失败：\n{exc}")
        return
    print(f"已保存 {len(posts)} 篇知乎内容到 {args.out_dir}")
    print(f"索引文件：{Path(args.out_dir) / 'index.csv'}")
    errors_path = Path(args.out_dir) / "fetch_errors.txt"
    if errors_path.exists():
        print(f"部分内容采集失败，详情见：{errors_path}")
    skipped_path = Path(args.out_dir) / "skipped_paid.csv"
    if skipped_path.exists():
        print(f"已跳过的付费/锁定内容列表：{skipped_path}")


def _cmd_zhihu_clean_paid(args: argparse.Namespace) -> None:
    skipped = clean_paid_posts(args.dir, dry_run=args.dry_run)
    action = "识别到" if args.dry_run else "已移出"
    print(f"{action} {len(skipped)} 篇付费专栏或锁定片段。")
    if skipped:
        print(f"清单：{Path(args.dir) / 'skipped_paid.csv'}")
        if not args.dry_run:
            print(f"被移出的 Markdown：{Path(args.dir) / 'skipped_paid_text'}")


def _cmd_rss_fetch(args: argparse.Namespace) -> None:
    items = fetch_rss_items(
        feed_url=args.feed_url,
        out_dir=args.out_dir,
        author=args.author,
        source_type=args.source_type,
        max_items=args.max_items,
    )
    print(f"已保存 {len(items)} 条 RSS/Atom 发言到 {args.out_dir}")


def _cmd_web_fetch(args: argparse.Namespace) -> None:
    items = fetch_web_page(
        url=args.url,
        out_dir=args.out_dir,
        author=args.author,
        title=args.title,
        published_at=args.published_at,
        source_type=args.source_type,
    )
    print(f"已保存 {len(items)} 条网页发言到 {args.out_dir}")


def _cmd_futu_fetch(args: argparse.Namespace) -> None:
    items = fetch_futu_profile(
        profile_url=args.url,
        out_dir=args.out_dir,
        author=args.author,
        auth_header=args.auth_header,
        max_items=args.max_items,
    )
    print(f"已保存 {len(items)} 条富途牛牛 profile 内容到 {args.out_dir}")


def _cmd_statement_csv_import(args: argparse.Namespace) -> None:
    items = import_statement_csv(
        csv_path=args.csv,
        out_dir=args.out_dir,
        default_author=args.author,
        default_source_type=args.source_type,
    )
    print(f"已导入 {len(items)} 条 CSV 发言到 {args.out_dir}")


def _cmd_fetch_prices(args: argparse.Namespace) -> None:
    from datetime import date

    start = date.fromisoformat(args.start) if args.start else None
    end = date.fromisoformat(args.end) if args.end else None
    prices, errors = fetch_prices_for_statements(
        statements_csv=args.statements,
        asset_map_csv=args.asset_map,
        out_csv=args.out,
        errors_csv=args.errors_csv,
        start=start,
        end=end,
        sleep_seconds=args.sleep,
    )
    print(f"已写入行情 {len(prices)} 行：{args.out}")
    if errors:
        print(f"有 {len(errors)} 个标的下载失败，详情见：{args.errors_csv}")


def _cmd_visual_report(args: argparse.Namespace) -> None:
    evaluated, summaries = generate_visual_report(
        statements_csv=args.statements,
        prices_csv=args.prices,
        out_html=args.out_html,
        results_csv=args.results_csv,
        summary_csv=args.summary_csv,
        neutral_band=args.neutral_band,
        report_title=args.report_title,
    )
    backtested = sum(1 for item in evaluated if item.status == "backtested")
    correct = sum(1 for item in evaluated if item.correct)
    accuracy = correct / backtested if backtested else 0
    pending = sum(1 for item in evaluated if item.status == "pending")
    print(f"已生成可视化报告：{args.out_html}")
    print(f"逐条明细：{args.results_csv}")
    print(f"分标的准确率：{args.summary_csv}")
    print(f"已回测 {backtested} 条，命中 {correct} 条，总体准确率 {accuracy:.1%}；未到期 {pending} 条。")


def _cmd_extract_judgments(args: argparse.Namespace) -> None:
    import os

    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        print("缺少 DEEPSEEK_API_KEY。请先运行：$env:DEEPSEEK_API_KEY=\"你的 key\"")
        return
    prompt = load_prompt(args.prompt_file)
    extractor = DeepSeekExtractor(
        api_key=api_key,
        base_url=args.base_url,
        model=args.model,
        timeout=args.timeout,
    )
    judgments = extract_posts_to_files(
        input_dir=args.input_dir,
        out_jsonl=args.out_jsonl,
        out_csv=args.out_csv,
        analysis_csv=args.analysis_csv,
        extractor=extractor,
        prompt=prompt,
        cache_dir=args.cache_dir,
        errors_csv=args.errors_csv,
        asset_map_csv=args.asset_map,
        asset_resolution_csv=args.asset_resolution_csv,
        limit=args.limit,
        force=args.force,
    )
    print(f"已抽取 {len(judgments)} 条市场判断")
    print(f"归纳分析 CSV：{args.analysis_csv}")
    print(f"JSONL：{args.out_jsonl}")
    print(f"回测 CSV：{args.out_csv}")
    print(f"标的映射审计：{args.asset_resolution_csv}")
    print(f"错误记录：{args.errors_csv}")


if __name__ == "__main__":
    main()
