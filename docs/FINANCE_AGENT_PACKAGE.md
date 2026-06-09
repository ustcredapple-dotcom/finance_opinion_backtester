# Finance Opinion Backtester Agent 包说明

这个目录可以被人直接运行，也可以交给另一个 AI 继续改造成 agent 包。

## 入口

GUI 入口：

```powershell
.\scripts\run_gui.cmd
```

命令行入口：

```powershell
$env:PYTHONPATH="src"
python -m market_belief_backtester.cli --help
```

## 核心流水线

1. `zhihu-fetch`：输入知乎主页，保存公开回答和文章。
2. `zhihu-clean-paid`：跳过或移出付费专栏片段。
3. `extract-judgments`：调用 DeepSeek，把文章整理成可回测判断。
4. `fetch-prices`：下载相关标的日线行情。
5. `visual-report`：生成价格曲线和观点节点叠加的 HTML 报告。

GUI 文件：

```text
src/market_belief_backtester/gui_app.py
```

底层模块：

```text
src/market_belief_backtester/zhihu.py
src/market_belief_backtester/ai_extract.py
src/market_belief_backtester/market_data.py
src/market_belief_backtester/visual_report.py
src/market_belief_backtester/profiles.py
```

## 多博主目录结构

每个博主一个 profile。例如 `meng`：

```text
work/profiles/meng/zhihu_posts/          爬到的知乎内容
work/profiles/meng/ai_cache/             AI 分析缓存
data/profiles/meng/prices_market.csv     行情数据
outputs/profiles/meng/ai_analysis.csv    给人看的 AI 归纳表
outputs/profiles/meng/statements_ai.csv  给回测用的判断表
outputs/profiles/meng/visual_backtest_report.html  最终图表报告
```

这个结构由：

```text
src/market_belief_backtester/profiles.py
```

统一管理。

## AI 接口

文章分析 AI 使用 OpenAI 兼容接口：

```text
POST {base_url}/chat/completions
```

默认：

```text
base_url = https://api.deepseek.com
model = deepseek-chat
```

提示词：

```text
prompts/deepseek_judgment_extraction.md
```

如果以后要增加“HTML 报告润色 AI”，建议新增独立模块：

```text
src/market_belief_backtester/report_polish_ai.py
```

不要把 HTML 生成逻辑直接塞进 GUI；GUI 只负责调度。

## 数据源

行情目前默认来自 Yahoo Finance Chart 接口。标的映射表：

```text
data/asset_map.csv
```

如果某个标的下载失败，先看：

```text
outputs/profiles/<profile>/price_errors.csv
```

再补 `data/asset_map.csv`。

## 给 AI 的维护原则

1. 保持 GUI 只是调度器，业务逻辑放在模块里。
2. 每个博主必须用独立 profile 目录，不要混写全局 outputs。
3. Cookie 和 API Key 不要写进输出报告，不要提交到公开仓库。
4. 付费/锁定内容不要进入 AI 分析和回测。
5. HTML 标题必须使用博主显示名，例如 `梦中的桃花源观点回测可视化报告`，不能写死某个人名。
