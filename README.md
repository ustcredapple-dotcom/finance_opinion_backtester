# Finance Opinion Backtester

Finance Opinion Backtester 是一个本地化的财经观点回测工具。它可以采集公开发言，调用大模型把文本整理成结构化市场判断，下载相关行情数据，并生成带 K 线图、原文链接、判断明细和准确率统计的 HTML 报告。

这个项目适合用于研究一个公开发言源在股票、指数、黄金、原油、外汇、债券、加密货币等市场上的判断表现。它只做文本结构化、行情对照和回测展示，不构成投资建议。

## 功能概览

- 桌面 GUI：输入信息源、API Key 和必要认证信息后，一键完成采集、AI 分析、行情下载和 HTML 报告生成。
- 多信息源：支持知乎主页、RSS/Atom、单网页、富途牛牛 profile 页面和外部 CSV 导入。
- 独立归档：每个分析对象使用一个 `profile`，原文、AI 缓存、行情、CSV 和 HTML 报告互不混淆。
- AI 抽取：调用 DeepSeek 或其他 OpenAI 兼容接口，把长文本整理为 `asset / direction / horizon_days / summary` 等字段。
- 标的映射：先保留 AI 抽取出的原始标的名，再尝试映射到可下载行情的股票、ETF、指数或商品代码。
- 行情下载：默认使用 Yahoo Finance Chart 接口，并通过 `data/asset_map.csv` 管理标的映射。
- 可视化回测：HTML 报告包含可缩放、可拖动的 K 线图；图上按日期聚合同一天的观点，并可跳转到原文和当日明细。
- 中性观点处理：`neutral` 观点只展示，不计入命中率，避免把背景描述强行当作预测。

## 快速开始

### 方式一：运行 GUI

如果你使用打包版本，直接运行发布包里的：

```text
FinanceOpinionBacktester.exe
```

如果你从源码启动：

```powershell
.\scripts\run_gui.cmd
```

GUI 里通常需要填写：

- `归档名`：用于生成文件夹名，例如 `example_profile`。
- `报告显示名`：HTML 报告标题中显示的名称。
- `对象类型`：选择“影响者”或“跟随者”。
- `信息源`：可多选知乎、RSS/Atom、网页。
- `DeepSeek API Key`：用于 AI 抽取。
- `认证信息`：只有对应信息源需要时才填写，例如知乎 Cookie。
- `分析方式`：选择覆盖重来，或只补充新增内容。

### 方式二：命令行运行

命令行适合自动化流程，或者交给另一个 AI agent 接手。

```powershell
$env:PYTHONPATH="src"
```

查看某个 profile 的归档路径：

```powershell
python -m market_belief_backtester.cli profile-paths --profile example_profile
```

## 标准流程

### 1. 采集公开发言

采集知乎主页：

```powershell
python -m market_belief_backtester.cli zhihu-fetch `
  --profile example_profile `
  --user "https://www.zhihu.com/people/example-token" `
  --cookie-file work/zhihu_cookie.txt `
  --max-pages 10
```

采集 RSS/Atom：

```powershell
python -m market_belief_backtester.cli rss-fetch `
  --profile example_profile `
  --feed-url "https://example.com/feed.xml" `
  --author "示例作者" `
  --max-items 200
```

采集单个网页：

```powershell
python -m market_belief_backtester.cli web-fetch `
  --profile example_profile `
  --url "https://example.com/article.html" `
  --author "示例作者"
```

采集富途牛牛 profile 页面：

```powershell
python -m market_belief_backtester.cli futu-fetch `
  --profile example_profile `
  --url "https://q.futunn.com/profile/example-id" `
  --author "示例作者"
```

如果页面需要登录态，可以传入请求头：

```powershell
python -m market_belief_backtester.cli futu-fetch `
  --profile example_profile `
  --url "https://q.futunn.com/profile/example-id" `
  --author "示例作者" `
  --auth-header "Cookie: your_cookie_here"
```

导入外部发言 CSV：

```powershell
python -m market_belief_backtester.cli statement-csv-import `
  --profile example_profile `
  --csv data/external_statements.csv `
  --author "示例作者"
```

外部 CSV 建议包含这些字段：`title, author, published_at, url, text`。

### 2. 调用 AI 抽取市场判断

```powershell
$env:DEEPSEEK_API_KEY="your_api_key"

python -m market_belief_backtester.cli extract-judgments `
  --profile example_profile `
  --prompt-file prompts/deepseek_judgment_extraction.md
```

第一次调试时，可以先限制数量：

```powershell
python -m market_belief_backtester.cli extract-judgments `
  --profile example_profile `
  --limit 5 `
  --prompt-file prompts/deepseek_judgment_extraction.md
```

如果修改了提示词或想重新分析，加入：

```powershell
--force
```

### 3. 下载相关行情

```powershell
python -m market_belief_backtester.cli fetch-prices `
  --profile example_profile `
  --asset-map data/asset_map.csv
```

如果某些标的缺少映射，程序会把错误写到：

```text
outputs/profiles/<profile>/price_errors.csv
```

你可以在 `data/asset_map.csv` 中补充映射后重新下载。

### 4. 生成 HTML 回测报告

```powershell
python -m market_belief_backtester.cli visual-report --profile example_profile
```

如果 AI 分析和行情已经完成，只是 HTML 生成失败或想重做报告，可以直接重新执行这一步，不需要重新调用 AI。

## 输出结构

每个 profile 会独立保存数据：

```text
work/profiles/<profile>/zhihu_posts/text/        # 采集到的 Markdown 文本
work/profiles/<profile>/source_posts/text/       # RSS、网页、CSV 导入文本
work/profiles/<profile>/ai_cache/                # AI 调用缓存
data/profiles/<profile>/prices_market.csv        # 行情数据
outputs/profiles/<profile>/ai_analysis.csv       # 给人阅读的 AI 归纳表
outputs/profiles/<profile>/judgments.jsonl       # AI 原始结构化结果
outputs/profiles/<profile>/statements_ai.csv     # 可回测判断表
outputs/profiles/<profile>/asset_resolutions.csv # 标的映射审计
outputs/profiles/<profile>/backtest_results.csv  # 逐条回测结果
outputs/profiles/<profile>/accuracy_by_asset.csv # 分标的准确率
outputs/profiles/<profile>/visual_backtest_report.html
```

## HTML 报告说明

报告会展示：

- 总体准确率、已回测数量、未到期数量和平均信号收益。
- 每个标的的准确率表。
- 每个标的的 K 线图。
- 同一天的多条判断会合并成一个日标记：
  - 看涨多于看跌：总体看涨。
  - 看跌多于看涨：总体看跌。
  - 看涨和看跌数量相同：多空混合。
  - 只有中性：中性观察。
- 点击日标记可以跳到当天明细。
- 明细中保留 DeepSeek 提取的判断文字、原文链接、行情源链接和回测结果。

命中率规则：

- `bullish`：观察期收益大于容忍区间，算命中。
- `bearish`：观察期收益小于负容忍区间，算命中。
- `neutral`：只展示，不计入命中率。

默认容忍区间是 `±1%`。

## 信息源说明

### 知乎

知乎没有稳定公开的研究 API。程序只访问你自己账号可以正常访问的内容，不绕过登录、验证码、付费墙或平台限制。

如果遇到 401/403，需要在浏览器登录后复制 Request Headers 里的完整 Cookie，并通过 GUI 或 `--cookie-file` 传入。Cookie 等同于登录凭证，不要提交到 GitHub，也不要分享给他人。

付费专栏露出的不完整片段默认会跳过，避免用残缺文本污染 AI 判断。

### RSS/Atom

RSS/Atom 适合采集新闻站、博客、公告、公开发言流等内容。不同站点返回条数可能有限，具体取决于 feed 本身。

### 网页

单网页采集适合临时导入公开文章、公告、演讲稿或访谈页面。网页解析不保证适配所有站点，必要时可以把内容整理成 CSV 后导入。

### 富途牛牛

富途 OpenAPI 主要面向行情和交易能力，不保证提供社区 profile 发言的公开稳定接口。本项目的富途入口会先把公开 profile 页面作为网页信息源采集；如果页面由客户端动态加载、需要登录态或地区访问受限，可以传入 Cookie/header，或者把页面内容整理成 CSV 后导入。

### CSV

CSV 导入适合接入其他平台或自定义采集器。只要能提供发布时间、原文链接和文本，就可以进入同一套 AI 分析和回测流程。

## 标的映射

常见标的映射在：

```text
data/asset_map.csv
```

这个文件负责把 AI 抽取出的资产名映射到行情源代码，例如股票代码、ETF、指数、商品期货、汇率或加密货币代码。

如果 AI 提取出宽泛概念，例如某个行业、区域市场、宏观事件或人物相关资产，程序会尽量映射到代表性指数、ETF 或具体可交易标的。映射结果会写入审计表，方便人工复核。

## 给 AI Agent 接手

可以把这些文件作为 agent 上下文：

```text
docs/AI_HANDOFF.md
docs/FINANCE_AGENT_PACKAGE.md
prompts/deepseek_judgment_extraction.md
data/asset_map.csv
src/market_belief_backtester/
```

核心流程是：

1. 把信息源采集成 Markdown 或 CSV。
2. 调用 AI 抽取结构化判断。
3. 对无法识别或宽泛标的做二次映射。
4. 下载行情数据。
5. 生成回测 CSV 和 HTML 报告。
6. 保留原文链接、行情链接和映射审计，方便 benchmark。

## 测试

```powershell
$env:PYTHONPATH="src"
python -m unittest discover -s tests
```

## 隐私与安全

不要提交以下内容：

- `work/`
- `outputs/`
- `data/profiles/`
- Cookie 文件
- API Key
- AI 缓存
- 本地打包产物

`.gitignore` 已默认忽略这些内容。

## 免责声明

本工具用于研究公开文本、行情数据和历史回测结果之间的关系。AI 抽取可能误判，行情源也可能存在缺失、延迟或映射偏差。报告结论应以原文、时间戳、行情数据和人工复核为准，不应直接作为投资依据。
