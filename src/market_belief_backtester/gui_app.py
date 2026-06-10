from __future__ import annotations

import json
import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.request import Request, urlopen

from .ai_extract import DEFAULT_DEEPSEEK_BASE_URL, DEFAULT_DEEPSEEK_MODEL, DeepSeekExtractor, extract_posts_to_files, load_prompt
from .market_data import fetch_prices_for_statements, read_statement_price_needs
from .profiles import normalize_profile, profile_paths
from .sources import fetch_futu_profile, fetch_rss_items, fetch_web_page
from .visual_report import generate_visual_report
from .zhihu import ZhihuClient, clean_paid_posts, describe_cookie, fetch_user_posts, normalize_cookie_text


APP_TITLE = "Finance Opinion Backtester"
DEFAULT_COOKIE_FILE = Path("work") / "zhihu_cookie.txt"
DEFAULT_PROMPT_FILE = Path("prompts") / "deepseek_judgment_extraction.md"
DEFAULT_ASSET_MAP = Path("data") / "asset_map.csv"


class FinanceBacktesterApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("980x720")
        self.minsize(860, 620)
        self.log_queue: queue.Queue[object] = queue.Queue()
        self.worker: threading.Thread | None = None
        self.status_var = tk.StringVar(value="空闲")
        self.progress_var = tk.DoubleVar(value=0)

        self.profile_var = tk.StringVar(value="example_profile")
        self.display_name_var = tk.StringVar(value="示例作者")
        self.persona_type_var = tk.StringVar(value="跟随者")
        self.horizon_preference_var = tk.StringVar(value="中")
        self.zhihu_url_var = tk.StringVar(value="")
        self.zhihu_source_var = tk.BooleanVar(value=True)
        self.rss_source_var = tk.BooleanVar(value=False)
        self.web_source_var = tk.BooleanVar(value=False)
        self.futu_source_var = tk.BooleanVar(value=False)
        self.rss_url_var = tk.StringVar(value="")
        self.web_url_var = tk.StringVar(value="")
        self.futu_url_var = tk.StringVar(value="")
        self.rss_auth_var = tk.StringVar(value="")
        self.web_auth_var = tk.StringVar(value="")
        self.futu_auth_var = tk.StringVar(value="")
        self.cookie_file_var = tk.StringVar(value=str(DEFAULT_COOKIE_FILE))
        self.api_key_var = tk.StringVar(value=os.environ.get("DEEPSEEK_API_KEY", ""))
        self.model_var = tk.StringVar(value=os.environ.get("DEEPSEEK_MODEL", DEFAULT_DEEPSEEK_MODEL))
        self.base_url_var = tk.StringVar(value=os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL))
        self.max_items_var = tk.IntVar(value=100)
        self.limit_var = tk.StringVar(value="")
        self.show_secret_var = tk.BooleanVar(value=False)
        self.analysis_mode_var = tk.StringVar(value="覆盖重来")

        self._build_ui()
        self.after(120, self._drain_log_queue)

    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=14)
        root.pack(fill="both", expand=True)

        form = ttk.LabelFrame(root, text="输入信息", padding=12)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)

        ttk.Label(form, text="博主归档名").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(form, textvariable=self.profile_var).grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Label(form, text="报告显示名").grid(row=0, column=2, sticky="w", padx=(16, 8), pady=4)
        ttk.Entry(form, textvariable=self.display_name_var).grid(row=0, column=3, sticky="ew", pady=4)

        ttk.Label(form, text="人物类型").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Combobox(
            form,
            textvariable=self.persona_type_var,
            values=["跟随者", "影响者"],
            state="readonly",
            width=12,
        ).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(form, text="观察周期").grid(row=1, column=2, sticky="w", padx=(16, 8), pady=4)
        ttk.Combobox(
            form,
            textvariable=self.horizon_preference_var,
            values=["短", "中", "长"],
            state="readonly",
            width=8,
        ).grid(row=1, column=3, sticky="w", pady=4)

        ttk.Label(form, text="信息源").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=4)
        source_checks = ttk.Frame(form)
        source_checks.grid(row=2, column=1, columnspan=3, sticky="w", pady=4)
        ttk.Checkbutton(source_checks, text="知乎", variable=self.zhihu_source_var).pack(side="left")
        ttk.Checkbutton(source_checks, text="RSS/Atom", variable=self.rss_source_var).pack(side="left", padx=(14, 0))
        ttk.Checkbutton(source_checks, text="网页", variable=self.web_source_var).pack(side="left", padx=(14, 0))
        ttk.Checkbutton(source_checks, text="富途牛牛", variable=self.futu_source_var).pack(side="left", padx=(14, 0))

        ttk.Label(form, text="知乎主页").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(form, textvariable=self.zhihu_url_var).grid(row=3, column=1, columnspan=2, sticky="ew", pady=4)
        ttk.Button(form, text="从主页生成归档名", command=self._fill_profile_from_url).grid(row=3, column=3, sticky="e", padx=(8, 0), pady=4)

        ttk.Label(form, text="知乎 Cookie 文件").grid(row=4, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(form, textvariable=self.cookie_file_var).grid(row=4, column=1, columnspan=2, sticky="ew", pady=4)
        ttk.Button(form, text="选择", command=self._choose_cookie_file).grid(row=4, column=3, sticky="w", padx=(8, 0), pady=4)

        ttk.Label(form, text="知乎 Cookie 内容").grid(row=5, column=0, sticky="nw", padx=(0, 8), pady=4)
        self.cookie_entry = tk.Text(form, height=3, wrap="word")
        self.cookie_entry.grid(row=5, column=1, columnspan=3, sticky="ew", pady=4)

        ttk.Label(form, text="RSS/Atom 地址").grid(row=6, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(form, textvariable=self.rss_url_var).grid(row=6, column=1, columnspan=2, sticky="ew", pady=4)
        ttk.Entry(form, textvariable=self.rss_auth_var).grid(row=6, column=3, sticky="ew", padx=(8, 0), pady=4)

        ttk.Label(form, text="网页地址").grid(row=7, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(form, textvariable=self.web_url_var).grid(row=7, column=1, columnspan=2, sticky="ew", pady=4)
        ttk.Entry(form, textvariable=self.web_auth_var).grid(row=7, column=3, sticky="ew", padx=(8, 0), pady=4)
        ttk.Label(form, text="富途 profile").grid(row=8, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(form, textvariable=self.futu_url_var).grid(row=8, column=1, columnspan=2, sticky="ew", pady=4)
        ttk.Entry(form, textvariable=self.futu_auth_var).grid(row=8, column=3, sticky="ew", padx=(8, 0), pady=4)
        ttk.Label(form, text="右侧验证头可选，如 Cookie: ... 或 Authorization: Bearer ...").grid(row=9, column=1, columnspan=3, sticky="w", pady=(0, 2))

        secret_frame = ttk.LabelFrame(root, text="敏感信息", padding=12)
        secret_frame.pack(fill="x", pady=(10, 0))
        secret_frame.columnconfigure(1, weight=1)
        secret_frame.columnconfigure(3, weight=1)

        ttk.Label(secret_frame, text="DeepSeek API Key").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
        self.api_entry = ttk.Entry(secret_frame, textvariable=self.api_key_var, show="*")
        self.api_entry.grid(row=0, column=1, columnspan=3, sticky="ew", pady=4)

        ttk.Checkbutton(secret_frame, text="显示 API Key", variable=self.show_secret_var, command=self._toggle_secrets).grid(
            row=1, column=1, sticky="w", pady=2
        )

        api_frame = ttk.LabelFrame(root, text="AI 与采集设置", padding=12)
        api_frame.pack(fill="x", pady=(10, 0))
        api_frame.columnconfigure(1, weight=1)
        api_frame.columnconfigure(3, weight=1)

        ttk.Label(api_frame, text="模型").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(api_frame, textvariable=self.model_var).grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Label(api_frame, text="Base URL").grid(row=0, column=2, sticky="w", padx=(16, 8), pady=4)
        ttk.Entry(api_frame, textvariable=self.base_url_var).grid(row=0, column=3, sticky="ew", pady=4)

        ttk.Label(api_frame, text="最大采集条数").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Spinbox(api_frame, from_=1, to=2000, textvariable=self.max_items_var, width=8).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(api_frame, text="AI最多分析篇数").grid(row=1, column=2, sticky="w", padx=(16, 8), pady=4)
        ttk.Entry(api_frame, textvariable=self.limit_var, width=10).grid(row=1, column=3, sticky="w", pady=4)
        ttk.Label(api_frame, text="分析方式").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Combobox(
            api_frame,
            textvariable=self.analysis_mode_var,
            values=["覆盖重来", "补充跳过已有"],
            state="readonly",
            width=16,
        ).grid(row=2, column=1, sticky="w", pady=4)

        buttons = ttk.Frame(root)
        buttons.pack(fill="x", pady=(12, 0))
        ttk.Button(buttons, text="1. 只采集", command=self._start_fetch_only).pack(side="left")
        ttk.Button(buttons, text="2. 全流程生成报告", command=self._start_full_pipeline).pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="3. 从已有文本生成报告", command=self._start_existing_text_pipeline).pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="4. 从AI结果生成HTML", command=self._start_existing_ai_report).pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="打开报告", command=self._open_report).pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="查看归档路径", command=self._show_paths).pack(side="left", padx=(8, 0))

        progress_frame = ttk.LabelFrame(root, text="当前进度", padding=8)
        progress_frame.pack(fill="x", pady=(10, 0))
        ttk.Label(progress_frame, textvariable=self.status_var).pack(anchor="w")
        self.progress_bar = ttk.Progressbar(progress_frame, variable=self.progress_var, maximum=100, mode="determinate")
        self.progress_bar.pack(fill="x", pady=(6, 0))

        log_frame = ttk.LabelFrame(root, text="运行日志", padding=8)
        log_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.log_text = tk.Text(log_frame, height=16, wrap="word")
        self.log_text.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        scrollbar.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=scrollbar.set)

    def _toggle_secrets(self) -> None:
        self.api_entry.configure(show="" if self.show_secret_var.get() else "*")

    def _choose_cookie_file(self) -> None:
        path = filedialog.askopenfilename(title="选择 Cookie 文本文件", filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if path:
            self.cookie_file_var.set(path)

    def _fill_profile_from_url(self) -> None:
        try:
            url = self.zhihu_url_var.get().strip()
            if self.futu_source_var.get() and self.futu_url_var.get().strip():
                url = self.futu_url_var.get().strip()
            elif self.web_source_var.get() and self.web_url_var.get().strip():
                url = self.web_url_var.get().strip()
            elif self.rss_source_var.get() and self.rss_url_var.get().strip() and not url:
                url = self.rss_url_var.get().strip()
            self.profile_var.set(normalize_profile(url))
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))

    def _start_fetch_only(self) -> None:
        self._start_worker(self._run_fetch_only)

    def _start_full_pipeline(self) -> None:
        self._start_worker(self._run_full_pipeline)

    def _start_existing_text_pipeline(self) -> None:
        self._start_worker(self._run_existing_text_pipeline)

    def _start_existing_ai_report(self) -> None:
        self._start_worker(self._run_existing_ai_report)

    def _start_worker(self, target) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP_TITLE, "已有任务正在运行，请等它结束。")
            return
        self.log_text.delete("1.0", "end")
        self._progress_start("准备运行", 1)
        self.worker = threading.Thread(target=target, daemon=True)
        self.worker.start()

    def _run_fetch_only(self) -> None:
        try:
            context = self._context(require_api_key=False)
            self._fetch_and_clean(context)
            self._log("爬取完成。")
        except Exception as exc:
            self._handle_error(exc, stage="只采集信息源")

    def _run_full_pipeline(self) -> None:
        try:
            context = self._context(require_api_key=True)
            self._fetch_and_clean(context)
            self._extract_judgments(context)
            self._fetch_prices(context)
            self._generate_report(context)
            self._log("全流程完成。")
            self._log(f"最终 HTML：{context['paths'].visual_report}")
        except Exception as exc:
            self._handle_error(exc, stage="全流程生成报告")

    def _run_existing_text_pipeline(self) -> None:
        try:
            context = self._context(require_api_key=True)
            text_dir = context["paths"].zhihu_posts / "text"
            md_files = list(text_dir.glob("*.md")) if text_dir.exists() else []
            if not md_files:
                raise ValueError(f"没有找到可分析的 Markdown 文本。请先把文章放到：{text_dir}")
            self._log(f"跳过知乎爬取，使用已有文本：{len(md_files)} 篇。")
            self._extract_judgments(context)
            self._fetch_prices(context)
            self._generate_report(context)
            self._log("已有文本流程完成。")
            self._log(f"最终 HTML：{context['paths'].visual_report}")
        except Exception as exc:
            self._handle_error(exc, stage="从已有文本生成报告")

    def _run_existing_ai_report(self) -> None:
        try:
            context = self._report_context()
            paths = context["paths"]
            if not paths.statements.exists():
                raise ValueError(f"没有找到 AI 判断 CSV：{paths.statements}。请先完成 DeepSeek 分析。")
            self._log(f"跳过采集和 DeepSeek，使用已有 AI 判断：{paths.statements}")
            if not paths.prices.exists() or paths.prices.stat().st_size == 0:
                self._log("没有找到行情 CSV，先根据已有 AI 判断下载行情。")
                self._fetch_prices(context)
            else:
                self._log(f"使用已有行情 CSV：{paths.prices}")
            self._generate_report(context)
            self._log("已有 AI 结果生成 HTML 完成。")
            self._log(f"最终 HTML：{paths.visual_report}")
        except Exception as exc:
            self._handle_error(exc, stage="从AI结果生成HTML")

    def _report_context(self) -> dict:
        profile = normalize_profile(self.profile_var.get())
        paths = profile_paths(profile)
        display_name = self.display_name_var.get().strip() or profile
        return {
            "profile": profile,
            "display_name": display_name,
            "paths": paths,
        }

    def _context(self, require_api_key: bool = True) -> dict:
        profile = normalize_profile(self.profile_var.get())
        paths = profile_paths(profile)
        display_name = self.display_name_var.get().strip() or profile
        api_key = self.api_key_var.get().strip()
        if require_api_key and not api_key:
            raise ValueError("请先输入 DeepSeek API Key")
        selected_sources = self._selected_sources()
        zhihu_url = self.zhihu_url_var.get().strip()
        rss_url = self.rss_url_var.get().strip()
        web_url = self.web_url_var.get().strip()
        futu_url = self.futu_url_var.get().strip()
        if "zhihu" in selected_sources and not zhihu_url:
            raise ValueError("已勾选知乎，请先输入知乎主页链接")
        if "rss" in selected_sources and not rss_url:
            raise ValueError("已勾选 RSS/Atom，请先输入订阅源地址")
        if "web" in selected_sources and not web_url:
            raise ValueError("已勾选网页，请先输入网页地址")
        if "futu" in selected_sources and not futu_url:
            raise ValueError("已勾选富途牛牛，请先输入富途 profile 链接")

        paths.zhihu_posts.mkdir(parents=True, exist_ok=True)
        config = {
            "profile": profile,
            "display_name": display_name,
            "zhihu_url": zhihu_url,
            "rss_url": rss_url,
            "web_url": web_url,
            "futu_url": futu_url,
            "selected_sources": selected_sources,
            "persona_type": self.persona_type_var.get().strip() or "跟随者",
            "horizon_preference": self.horizon_preference_var.get().strip() or "中",
            "max_items": int(self.max_items_var.get()),
            "analysis_mode": self.analysis_mode_var.get().strip() or "覆盖重来",
            "model": self.model_var.get().strip() or DEFAULT_DEEPSEEK_MODEL,
            "base_url": self.base_url_var.get().strip() or DEFAULT_DEEPSEEK_BASE_URL,
        }
        (paths.zhihu_posts.parent / "profile_config.json").write_text(
            json.dumps(config, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {
            "profile": profile,
            "display_name": display_name,
            "zhihu_url": zhihu_url,
            "rss_url": rss_url,
            "web_url": web_url,
            "futu_url": futu_url,
            "rss_auth_header": self.rss_auth_var.get().strip(),
            "web_auth_header": self.web_auth_var.get().strip(),
            "futu_auth_header": self.futu_auth_var.get().strip(),
            "selected_sources": selected_sources,
            "persona_type": config["persona_type"],
            "horizon_preference": config["horizon_preference"],
            "api_key": api_key,
            "cookie": self._load_or_save_cookie(paths) if "zhihu" in selected_sources else None,
            "model": config["model"],
            "base_url": config["base_url"],
            "max_items": config["max_items"],
            "analysis_mode": config["analysis_mode"],
            "limit": self._parse_limit(),
            "force_ai": config["analysis_mode"] == "覆盖重来",
            "paths": paths,
        }

    def _selected_sources(self) -> list[str]:
        sources: list[str] = []
        if self.zhihu_source_var.get():
            sources.append("zhihu")
        if self.rss_source_var.get():
            sources.append("rss")
        if self.web_source_var.get():
            sources.append("web")
        if self.futu_source_var.get():
            sources.append("futu")
        if not sources:
            raise ValueError("请至少勾选一个信息源")
        return sources

    def _load_or_save_cookie(self, paths) -> str | None:
        cookie = normalize_cookie_text(self._cookie_input_text())
        if cookie:
            cookie_path = paths.zhihu_posts.parent / "zhihu_cookie.txt"
            cookie_path.write_text(cookie, encoding="utf-8")
            return cookie
        cookie_file_text = self.cookie_file_var.get().strip()
        if not cookie_file_text:
            return None
        cookie_file = Path(cookie_file_text)
        if cookie_file.exists():
            return normalize_cookie_text(cookie_file.read_text(encoding="utf-8"))
        return None

    def _parse_limit(self) -> int | None:
        value = self.limit_var.get().strip()
        if not value:
            return None
        limit = int(value)
        return limit if limit > 0 else None

    def _fetch_and_clean(self, context: dict) -> None:
        for source in context["selected_sources"]:
            if source == "zhihu":
                self._fetch_zhihu(context)
            elif source == "rss":
                self._fetch_rss(context)
            elif source == "web":
                self._fetch_web(context)
            elif source == "futu":
                self._fetch_futu(context)

    def _fetch_zhihu(self, context: dict) -> None:
        paths = context["paths"]
        self._log(f"开始爬取：{context['zhihu_url']}")
        self._log(describe_cookie(context["cookie"]))
        zhihu_pages = max((context["max_items"] + 19) // 20, 1)
        zhihu_total = max(zhihu_pages * 2, 1)
        zhihu_done = 0
        self._progress_start("知乎正在爬取", zhihu_total)

        def zhihu_progress(message: str) -> None:
            nonlocal zhihu_done
            self._log(message)
            if "返回" in message or "没有返回内容" in message:
                zhihu_done += 1
                self._progress_set(zhihu_done, zhihu_total, "知乎正在爬取")
            elif message.startswith("请求 "):
                self._progress_status(f"知乎正在爬取：{message}")

        client = ZhihuClient(cookie=context["cookie"])
        posts = fetch_user_posts(
            user_url_or_token=context["zhihu_url"],
            out_dir=paths.zhihu_posts,
            client=client,
            include_answers=True,
            include_articles=True,
            max_pages=zhihu_pages,
            limit=20,
            sleep_seconds=1.5,
            skip_paid_excerpts=True,
            progress=zhihu_progress,
        )
        self._log(f"已保存 {len(posts)} 篇公开内容。")
        skipped = clean_paid_posts(paths.zhihu_posts)
        self._log(f"已清理 {len(skipped)} 篇付费/锁定片段。")
        self._progress_done("知乎爬取完成")

    def _fetch_rss(self, context: dict) -> None:
        paths = context["paths"]
        self._log(f"开始采集 RSS/Atom：{context['rss_url']}")
        self._progress_start("RSS 正在采集", 1)
        items = fetch_rss_items(
            feed_url=context["rss_url"],
            out_dir=paths.zhihu_posts,
            author=context["display_name"],
            source_type="rss",
            max_items=context["max_items"],
            auth_header=context["rss_auth_header"],
        )
        self._log(f"已保存 {len(items)} 条 RSS/Atom 发言。")
        self._progress_done("RSS 采集完成")

    def _fetch_web(self, context: dict) -> None:
        paths = context["paths"]
        self._log(f"开始采集网页：{context['web_url']}")
        self._progress_start("网页正在采集", 1)
        items = fetch_web_page(
            url=context["web_url"],
            out_dir=paths.zhihu_posts,
            author=context["display_name"],
            source_type="web",
            auth_header=context["web_auth_header"],
        )
        self._log(f"已保存 {len(items)} 条网页发言。")
        self._progress_done("网页采集完成")

    def _fetch_futu(self, context: dict) -> None:
        paths = context["paths"]
        self._log(f"开始采集富途牛牛：{context['futu_url']}")
        self._progress_start("富途牛牛正在采集", 1)
        items = fetch_futu_profile(
            profile_url=context["futu_url"],
            out_dir=paths.zhihu_posts,
            author=context["display_name"],
            auth_header=context["futu_auth_header"],
            max_items=context["max_items"],
        )
        self._log(f"已保存 {len(items)} 条富途牛牛 profile 内容。")
        self._progress_done("富途牛牛采集完成")

    def _extract_judgments(self, context: dict) -> None:
        paths = context["paths"]
        self._log("开始调用 DeepSeek 分析文本。")
        text_dir = paths.zhihu_posts / "text"
        files = sorted(text_dir.glob("*.md")) if text_dir.exists() else []
        if context["limit"] is not None:
            files = files[: context["limit"]]
        ai_total = max(len(files), 1)
        ai_done = 0
        self._progress_start("DeepSeek 正在处理", ai_total)

        def ai_progress(message: str) -> None:
            nonlocal ai_done
            self._log(message)
            if message.startswith("DeepSeek 正在处理"):
                self._progress_status(message)
            elif message.startswith("完成：") or message.startswith("失败："):
                ai_done += 1
                self._progress_set(ai_done, ai_total, "DeepSeek 正在处理")

        extractor = DeepSeekExtractor(
            api_key=context["api_key"],
            base_url=context["base_url"],
            model=context["model"],
            timeout=60,
        )
        judgments = extract_posts_to_files(
            input_dir=paths.zhihu_posts,
            out_jsonl=paths.judgments,
            out_csv=paths.statements,
            analysis_csv=paths.ai_analysis,
            extractor=extractor,
            prompt=self._analysis_prompt(context),
            cache_dir=paths.ai_cache,
            errors_csv=paths.ai_errors,
            asset_map_csv=DEFAULT_ASSET_MAP,
            asset_resolution_csv=paths.asset_resolutions,
            limit=context["limit"],
            force=context["force_ai"],
            progress=ai_progress,
        )
        self._log(f"AI 分析完成：{len(judgments)} 条判断。")
        self._progress_done("DeepSeek 处理完成")

    def _analysis_prompt(self, context: dict) -> str:
        base_prompt = load_prompt(DEFAULT_PROMPT_FILE)
        selected_sources = set(context.get("selected_sources") or [])
        source_prompt = ""
        horizon_prompt = self._horizon_preference_prompt(context.get("horizon_preference") or "中")
        if "futu" in selected_sources:
            source_prompt += (
                "\n\n信息源规则：富途牛牛/futu 超短线评论。\n"
                "如果 Markdown 头部 type 是 futu，或者正文来自富途牛牛 profile/comment/post，请把它当作盘中/盘前/短线交易语境处理。\n"
                "这类评论里的“反弹、跳空、做空机会、止盈、止损、put/call、盘前、今天、等一下、再看看”等，默认是在预测当天走势，horizon_days=1。\n"
                "如果原文说“这几天、近几天、等几天、短期继续”，horizon_days=3。\n"
                "如果原文说“本周、本周内、周五前”，horizon_days=5。\n"
                "只有原文明说“一周、一个月、半年、某个期权到期日、可以磨半年”等更长时间，才按原文给 7、30、60、90、180 等周期。\n"
                "不要把富途短评的短线判断默认成 7 天或 30 天。\n"
            )
        persona_type = context.get("persona_type") or "跟随者"
        if persona_type == "影响者":
            role_prompt = (
                "\n\n人物类型：影响者。\n"
                "这类人物的发言本身可能改变市场预期，例如总统、监管者、央行官员、企业创始人、大型公司 CEO。"
                "请更积极地识别政策、战争、制裁、关税、监管、利率、能源、重大人物关系对市场的外溢影响。"
                "若事件具有明确方向，输出 bullish/bearish；若只存在强关联但方向不明确，输出 neutral 且 is_actionable=false，用于展示和拉行情。"
            )
        else:
            role_prompt = (
                "\n\n人物类型：跟随者。\n"
                "这类人物主要是在表达市场观点，例如投资博主、分析师、普通财经评论者。"
                "请优先抽取其明确表达的市场方向判断，不要把每个背景信息都强行当作预测。"
                "但如果文中明确提到强相关事件、人物或行业，例如伊朗战争、马斯克、英伟达、银行股、高股息资产，也可以补充输出相关标的的 neutral 观察点，is_actionable=false，只用于展示和拉行情，不计入准确率。"
            )
        return base_prompt + source_prompt + horizon_prompt + role_prompt

    def _horizon_preference_prompt(self, preference: str) -> str:
        normalized = (preference or "中").strip()
        if normalized.startswith("短"):
            return (
                "\n\n观察周期偏好：短。\n"
                "这个设置只用于原文没有明确期限的判断；如果原文写了今天、三天、本周、一个月、半年、长期等明确时间，必须按原文。\n"
                "当原文只是笼统说看多、看空、有机会、见顶、回调、反弹、做多、做空且没有期限时，默认 horizon_label=短线，horizon_days=7。\n"
                "如果文本语境是盘中、盘前、期权短评、日内交易，优先用 horizon_days=1；“这几天/近几天”用 3；“本周”用 5。\n"
            )
        if normalized.startswith("长"):
            return (
                "\n\n观察周期偏好：长。\n"
                "这个设置只用于原文没有明确期限的判断；如果原文写了今天、三天、本周、一个月、半年、长期等明确时间，必须按原文。\n"
                "当原文只是笼统说看多、看空、配置、趋势、景气、低估、高估、持有、周期反转且没有期限时，默认 horizon_label=长期，horizon_days=180。\n"
                "如果语义明显是战略配置、长期持有、产业趋势或宏观周期，但没有给具体天数，可以用 365；不要把明确的短线交易评论硬改成长线。\n"
            )
        return (
            "\n\n观察周期偏好：中。\n"
            "这个设置只用于原文没有明确期限的判断；如果原文写了今天、三天、本周、一个月、半年、长期等明确时间，必须按原文。\n"
            "当原文只是笼统说看多、看空、有机会、回调、趋势、配置且没有期限时，默认 horizon_label=中期，horizon_days=30。\n"
            "如果文本明确是日内/本周短线，则用 1/3/5/7；如果文本明确是长期配置或产业周期，则用 180 或 365。\n"
        )

    def _fetch_prices(self, context: dict) -> None:
        paths = context["paths"]
        self._log("开始下载行情。")
        price_total = max(len(read_statement_price_needs(paths.statements)), 1)
        price_done = 0
        self._progress_start("行情正在下载", price_total)

        def price_progress(message: str) -> None:
            nonlocal price_done
            self._log(message)
            if message.startswith("行情正在下载"):
                self._progress_status(message)
            elif message.startswith("完成行情：") or message.startswith("行情失败："):
                price_done += 1
                self._progress_set(price_done, price_total, "行情正在下载")

        prices, errors = fetch_prices_for_statements(
            statements_csv=paths.statements,
            asset_map_csv=DEFAULT_ASSET_MAP,
            out_csv=paths.prices,
            errors_csv=paths.price_errors,
            sleep_seconds=0.8,
            progress=price_progress,
        )
        self._log(f"行情下载完成：{len(prices)} 行。失败标的：{len(errors)}。")
        self._progress_done("行情下载完成")

    def _generate_report(self, context: dict) -> None:
        paths = context["paths"]
        title = f"{context['display_name']}观点回测可视化报告"
        self._log("开始生成 HTML 回测报告。")
        self._progress_start("正在生成 HTML 报告", 1)
        evaluated, _summaries = generate_visual_report(
            statements_csv=paths.statements,
            prices_csv=paths.prices,
            out_html=paths.visual_report,
            results_csv=paths.backtest_results,
            summary_csv=paths.accuracy_by_asset,
            neutral_band=0.01,
            report_title=title,
        )
        backtested = sum(1 for item in evaluated if item.status == "backtested")
        correct = sum(1 for item in evaluated if item.correct)
        accuracy = correct / backtested if backtested else 0
        self._log(f"报告生成完成：已回测 {backtested} 条，命中 {correct} 条，准确率 {accuracy:.1%}。")
        self._progress_done("HTML 报告生成完成")

    def _open_report(self) -> None:
        try:
            paths = profile_paths(self.profile_var.get())
            if not paths.visual_report.exists():
                messagebox.showinfo(APP_TITLE, f"报告还不存在：{paths.visual_report}")
                return
            webbrowser.open(paths.visual_report.resolve().as_uri())
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))

    def _show_paths(self) -> None:
        try:
            paths = profile_paths(self.profile_var.get())
            messagebox.showinfo(
                APP_TITLE,
                "\n".join(
                    [
                        f"profile: {paths.profile}",
                        f"知乎归档: {paths.zhihu_posts}",
                        f"AI缓存: {paths.ai_cache}",
                        f"行情: {paths.prices}",
                        f"AI归纳: {paths.ai_analysis}",
                        f"标的映射: {paths.asset_resolutions}",
                        f"判断CSV: {paths.statements}",
                        f"HTML报告: {paths.visual_report}",
                    ]
                ),
            )
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))

    def _handle_error(self, exc: Exception, stage: str) -> None:
        message = str(exc)
        self._progress_done(f"{stage}失败")
        self._log(f"失败：{message}")
        self._log("正在解释错误...")
        self._log(self._explain_error(stage, message))

    def _explain_error(self, stage: str, message: str) -> str:
        local_hint = self._local_error_hint(message)
        api_key = self.api_key_var.get().strip()
        if not api_key:
            return local_hint

        try:
            prompt = (
                "你是一个中文软件故障解释助手。请解释这个桌面工具报错的意思，并给出用户下一步应该怎么做。"
                "不要输出代码块，不要要求用户提供 API Key、Cookie 或任何密钥原文。"
                "这个程序有多个信息源：知乎、RSS/Atom、普通网页，也会调用 DeepSeek 和行情接口。"
                "请先根据运行阶段、报错原文和本地初步判断区分问题来源，不要把所有采集错误都解释成 Cookie 问题。"
                "只有当报错明确来自知乎 401/403 或本地判断指向知乎登录时，才提醒用户检查知乎 Cookie。"
                f"\n\n运行阶段：{stage}"
                f"\n报错信息：{self._sanitize_error(message)}"
                f"\n本地初步判断：{local_hint}"
            )
            payload = {
                "model": self.model_var.get().strip() or DEFAULT_DEEPSEEK_MODEL,
                "messages": [
                    {"role": "system", "content": "你只用中文回答，简洁解释软件报错原因和处理步骤。"},
                    {"role": "user", "content": prompt},
                ],
                "stream": False,
                "temperature": 0.2,
            }
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            request = Request(
                f"{(self.base_url_var.get().strip() or DEFAULT_DEEPSEEK_BASE_URL).rstrip('/')}/chat/completions",
                data=data,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
                method="POST",
            )
            with urlopen(request, timeout=30) as response:
                raw = json.loads(response.read().decode("utf-8"))
            content = raw["choices"][0]["message"]["content"].strip()
            return "AI 错误解释：\n" + content
        except Exception as ai_exc:
            return local_hint + f"\n\nAI 错误解释调用失败：{ai_exc}"

    def _local_error_hint(self, message: str) -> str:
        if "not found in prefix map" in message and "prefix" in message:
            return (
                "本地解释：这是 RSS/Atom 命名空间解析问题，不是 Cookie 问题。"
                "订阅源里用了 dc、content 等扩展字段，旧版程序没有正确兼容。"
                "新版已经改成优先识别常见 RSS 扩展，并在遇到未知前缀时按字段名兜底解析。"
            )
        if "归档名不能为空" in message or "profile 不能为空" in message:
            return (
                "本地解释：博主归档名没有生成出有效文件夹名。"
                "现在新版已经支持中文归档名；也可以点“从主页生成归档名”，自动用知乎主页 token。"
            )
        if "DEEPSEEK_API_KEY" in message or "API Key" in message:
            return "本地解释：缺少 DeepSeek API Key。请在窗口里的 DeepSeek API Key 输入框填入 key。"
        if "HTTP 401" in message or "AuthenticationInvalidClient" in message:
            return (
                "本地解释：知乎拒绝未登录请求。请确认 Cookie 真的传进程序："
                "如果用 Cookie 文件，路径是相对于 exe 所在目录；也可以直接粘到“Cookie 内容”。"
                "Cookie 应该是 Request Headers 里 Cookie 后面的长字符串，不要包含“Cookie:”字样。"
                "新版会在日志里显示 Cookie 长度和关键字段，但不会泄露原文。"
            )
        if "HTTP 403" in message and ("10003" in message or "请求参数异常" in message):
            return (
                "本地解释：知乎返回 403/code 10003，表示当前 API 参数或登录态被知乎拒绝。"
                "程序已经会自动换成简化参数重试；如果简化后仍失败，通常有两类原因："
                "一是 Cookie 复制不完整，尤其是手动拖选只复制了可见片段；请在请求头 Cookie 行右键复制值。"
                "二是该知乎接口本身拒绝程序访问。此时可以把公开文章手工保存成 Markdown，放进该博主归档的 text 文件夹，"
                "然后点“从已有文本生成报告”，继续做 AI 分析、行情和回测。"
            )
        if "asset_map.csv" in message or "没有这个标的映射" in message:
            return "本地解释：AI 识别出了一个行情标的，但映射表里没有它。请在 data/asset_map.csv 里补行情代码。"
        if "urlopen error" in message or "WinError 10013" in message:
            return "本地解释：网络请求被系统或权限拦住了。请检查网络、代理、防火墙，或稍后重试。"
        return "本地解释：程序在当前步骤失败了。请看上面的具体报错；如果涉及 Cookie、API Key 或网络，优先检查这些配置。"

    def _sanitize_error(self, message: str) -> str:
        sanitized = message
        api_key = self.api_key_var.get().strip()
        cookie = self._cookie_input_text().strip()
        for secret in [api_key, cookie]:
            if secret:
                sanitized = sanitized.replace(secret, "[已隐藏]")
        return sanitized

    def _cookie_input_text(self) -> str:
        if not hasattr(self, "cookie_entry"):
            return ""
        return self.cookie_entry.get("1.0", "end").strip()

    def _log(self, text: str) -> None:
        self.log_queue.put(text)

    def _progress_start(self, text: str, total: int) -> None:
        self.log_queue.put(("progress_start", text, max(total, 1)))

    def _progress_status(self, text: str) -> None:
        self.log_queue.put(("progress_status", text))

    def _progress_set(self, done: int, total: int, text: str) -> None:
        self.log_queue.put(("progress_set", max(done, 0), max(total, 1), text))

    def _progress_done(self, text: str) -> None:
        self.log_queue.put(("progress_done", text))

    def _drain_log_queue(self) -> None:
        while True:
            try:
                item = self.log_queue.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, tuple):
                event = item[0]
                if event == "progress_start":
                    _event, text, total = item
                    self.progress_bar.configure(maximum=total, mode="determinate")
                    self.progress_var.set(0)
                    self.status_var.set(text)
                elif event == "progress_status":
                    _event, text = item
                    self.status_var.set(text)
                elif event == "progress_set":
                    _event, done, total, text = item
                    self.progress_bar.configure(maximum=total, mode="determinate")
                    self.progress_var.set(min(done, total))
                    percent = done / total if total else 0
                    self.status_var.set(f"{text}：{done}/{total} ({percent:.0%})")
                elif event == "progress_done":
                    _event, text = item
                    self.progress_var.set(self.progress_bar.cget("maximum"))
                    self.status_var.set(text)
                continue
            self.log_text.insert("end", str(item) + "\n")
            self.log_text.see("end")
        self.after(120, self._drain_log_queue)


def main() -> None:
    if getattr(sys, "frozen", False):
        os.chdir(Path(sys.executable).resolve().parent)
    app = FinanceBacktesterApp()
    app.mainloop()


if __name__ == "__main__":
    main()
