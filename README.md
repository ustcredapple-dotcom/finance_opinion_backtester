# Finance Opinion Backtester

一个用来评估“财经观点是否值得相信”的本地工具。

它会收集某个人的公开发言，调用 DeepSeek 把文本整理成可回测的市场判断，下载相关行情数据，最后生成带 K 线、观点节点、原文链接和准确率统计的 HTML 报告。

这个项目最初用于分析知乎投资博主，现在已经扩展为通用发言源工具：知乎、RSS/Atom、单网页都可以接入。典型用途包括：

- 分析知乎财经博主，例如“梦中的桃花源”。
- 分析影响市场的人物，例如特朗普、央行官员、公司 CEO。
- 对比发言时间点与股票、黄金、原油、指数等行情变化。
- 把每个分析对象的数据独立归档，便于长期 benchmark。

## 当前能力

- 桌面 GUI：输入主页/RSS/网页、DeepSeek API Key、Cookie 后一键生成报告。
- 多信息源：支持知乎、RSS/Atom、普通网页；多个源可以同时勾选。
- 人物类型：
  - `影响者`：适合特朗普、鲍威尔、马斯克、CEO、监管者。会更积极识别政策、战争、人物、行业外溢影响。
  - `跟随者`：适合财经博主、分析师、普通评论者。优先抽取明确市场判断，同时展示强相关标的的 neutral 观察点。
- DeepSeek 抽取：把长文本压缩成 `asset / direction / horizon_days / summary` 等结构化字段。
- 二次标的映射：AI 先提取原名，再把“银行股”“美股科技股”“马斯克”“伊朗战争”等映射到可交易标的或 ETF。
- 行情下载：默认使用 Yahoo Finance Chart 接口，支持美股、A 股、港股、韩股、日经、黄金、原油、美元、加密货币等。
- 可视化报告：
  - K 线图可滚轮缩放、拖动平移、选择时间范围。
  - 图上显示观点节点，点击可打开原文。
  - 同一天多条发言会聚合成日标记，点击跳到当天明细。
  - neutral 只展示，不计入命中率。
- 独立归档：每个 profile 都有自己的原文、AI 缓存、行情、CSV 和 HTML 报告。

## 快速开始

Windows 下直接运行：

```powershell
D:\AI_Agents\finance\finance_opinion_backtester\FinanceOpinionBacktester.exe
```

如果从源码启动：

```powershell
cd D:\AI_Agents\finance\finance_opinion_backtester
.\scripts\run_gui.cmd
```

GUI 里主要填写：

- `博主归档名`：用于文件夹名，例如 `trump`、`meng`。
- `报告显示名`：报告标题里显示的名字，例如 `特朗普`。
- `人物类型`：
  - 特朗普这类选 `影响者`。
  - 知乎财经博主选 `跟随者`。
- `信息源`：可勾选知乎、RSS/Atom、网页。
- `DeepSeek API Key`：用于 AI 抽取。
- `分析方式`：
  - `覆盖重来`：重新调用 AI，覆盖旧缓存，适合改了 prompt 后重跑。
  - `补充跳过已有`：只分析新增内容，省钱。

## 示例：分析特朗普

推荐配置：

- 博主归档名：`trump`
- 报告显示名：`特朗普`
- 人物类型：`影响者`
- 信息源：勾选 `RSS/Atom`
- RSS/Atom 地址：

```text
https://www.trumpstruth.org/feed
```

最大采集条数可以填 `200` 或更多。

说明：Trump's Truth 默认 RSS 只返回最近一批内容。程序对 `trumpstruth.org/feed` 做了补抓：如果默认 feed 不够，会自动按月份请求带 `start_date/end_date` 的 feed，尽量补足你填写的条数。

影响者模式下，DeepSeek 会把政策和事件外溢映射出来。例如：

- 伊朗/中东战争/霍尔木兹 -> `XAUUSD` 黄金、`CL` 原油、`SPY` 美股大盘。
- 马斯克/Elon Musk/Tesla -> `TSLA`。
- 美联储/鲍威尔/降息 -> `US10Y`、`TLT`、`SPY`、`DXY`。

如果只是强相关但没有明确方向，会生成 `neutral` 观察点，只用于展示和拉行情，不计入准确率。

## 示例：分析知乎财经博主

推荐配置：

- 博主归档名：`meng`
- 报告显示名：`梦中的桃花源`
- 人物类型：`跟随者`
- 信息源：勾选 `知乎`
- 知乎主页：填对方主页 URL
- Cookie：如果知乎 401/403，就把浏览器 Request Headers 里的 Cookie 长字符串填入 Cookie 内容框，或保存为 `work\zhihu_cookie.txt`

注意：

- 付费专栏露出的片段默认会跳过，避免 AI 用不完整内容误判。
- 跟随者模式不会把所有背景信息强行当预测，但会把强相关标的作为 neutral 观察点补充展示。

## 输出目录

每个分析对象会按 profile 独立存储：

```text
work/profiles/<profile>/zhihu_posts/text/        # 已采集文本，知乎/RSS/网页都会转成 Markdown
work/profiles/<profile>/ai_cache/                # AI 缓存
data/profiles/<profile>/prices_market.csv        # 行情数据
outputs/profiles/<profile>/ai_analysis.csv       # 给人看的 AI 归纳表
outputs/profiles/<profile>/statements_ai.csv     # 可回测判断表
outputs/profiles/<profile>/backtest_results.csv  # 每条判断的回测结果
outputs/profiles/<profile>/accuracy_by_asset.csv # 分标的准确率
outputs/profiles/<profile>/visual_backtest_report.html
```

GUI 里点“查看归档路径”可以直接看到当前 profile 的所有路径。

## HTML 报告怎么看

报告包含：

- 总体准确率、已回测数量、未到期数量、平均信号收益。
- 分标的准确率表。
- 每个标的的 K 线图。
- 观点节点：
  - 看涨/看跌会进入准确率统计。
  - neutral 只展示，不计入准确率。
  - 单条观点点可以打开原文链接。
  - 同一天多条发言会聚合成日标记，点击跳到当天列表。
- 每天一组明细：当天整体总结 + 按发布时间逐条列出。

判断命中规则：

- `bullish`：观察期收益大于默认容忍区间，算命中。
- `bearish`：观察期收益小于负容忍区间，算命中。
- `neutral`：只展示，不计入准确率。

默认容忍区间是 `±1%`。

## 行情来源

默认行情源是 Yahoo Finance Chart 接口。

常见映射在 `data/asset_map.csv`：

| 代码 | Yahoo symbol | 含义 |
| --- | --- | --- |
| `SPY` | `SPY` | 标普500 ETF，美股大盘代理 |
| `QQQ` | `QQQ` | 纳斯达克100 ETF |
| `XAUUSD` | `GC=F` | COMEX 黄金期货，近似黄金 |
| `CL` | `CL=F` | WTI 原油期货 |
| `DXY` | `DX-Y.NYB` | 美元指数 |
| `US10Y` | `^TNX` | 美国10年期国债收益率 |
| `TLT` | `TLT` | 美国长期国债 ETF |
| `XLE` | `XLE` | 美国能源股 ETF |
| `XLI` | `XLI` | 美国工业股 ETF |
| `XLF` | `XLF` | 美国金融股 ETF |
| `CSI300` | `000300.SS` | 沪深300 |
| `SSE` | `000001.SS` | 上证指数 |
| `HSI` | `^HSI` | 恒生指数 |
| `NIKKEI` | `^N225` | 日经225 |
| `KOSPI` | `^KS11` | 韩国综合指数 |
| `SKHYNIX` | `000660.KS` | SK 海力士 |
| `SAMSUNG` | `005930.KS` | 三星电子 |

如果 `price_errors.csv` 提示缺少映射，就在 `data/asset_map.csv` 里补一行。

## 命令行用法

一般推荐用 GUI。命令行适合自动化或给 AI agent 接手。

查看 profile 路径：

```powershell
$env:PYTHONPATH="src"
python -m market_belief_backtester.cli profile-paths --profile trump
```

采集知乎：

```powershell
python -m market_belief_backtester.cli zhihu-fetch `
  --profile meng `
  --user "https://www.zhihu.com/people/meng-zhong-de-tao-hua-yuan" `
  --cookie-file work/zhihu_cookie.txt `
  --max-pages 10
```

采集 RSS：

```powershell
python -m market_belief_backtester.cli rss-fetch `
  --profile trump `
  --feed-url "https://www.trumpstruth.org/feed" `
  --author "特朗普" `
  --max-items 200
```

采集单网页：

```powershell
python -m market_belief_backtester.cli web-fetch `
  --profile example `
  --url "https://example.com/speech.html" `
  --author "某人"
```

AI 抽取：

```powershell
$env:DEEPSEEK_API_KEY="你的 DeepSeek API Key"
python -m market_belief_backtester.cli extract-judgments `
  --profile trump `
  --prompt-file prompts/deepseek_judgment_extraction.md
```

下载行情：

```powershell
python -m market_belief_backtester.cli fetch-prices `
  --profile trump `
  --asset-map data/asset_map.csv
```

生成 HTML 报告：

```powershell
python -m market_belief_backtester.cli visual-report --profile trump
```

## 给另一个 AI 接手

可以把这些文件交给另一个 AI：

- `docs/AI_HANDOFF.md`
- `docs/FINANCE_AGENT_PACKAGE.md`
- `prompts/deepseek_judgment_extraction.md`
- `data/asset_map.csv`
- `src/market_belief_backtester/`

核心流程是：

1. 把信息源采集成 Markdown。
2. 调 DeepSeek 抽取结构化判断。
3. 对 UNKNOWN 标的做二次映射。
4. 根据 `asset_map.csv` 下载行情。
5. 生成回测 CSV 和 HTML 报告。

## 安全与隐私

不要提交以下内容：

- `work/`
- `outputs/`
- `data/profiles/`
- Cookie 文件
- API key
- 本地 exe
- AI 缓存

`.gitignore` 已经默认忽略这些内容。

Cookie 相当于你的登录凭证，不要发给别人，也不要上传到 GitHub。

## 测试

```powershell
$env:PYTHONPATH="src"
python -m unittest discover -s tests
```

当前测试覆盖：

- Zhihu Cookie 解析与付费片段识别
- RSS/Atom 解析
- Trump’s Truth RSS 日期补抓辅助逻辑
- DeepSeek 结果解析
- 标的行情映射
- neutral 不计入准确率
- Yahoo Finance 原始链接生成

## 免责声明

这个工具只做文本结构化、行情对照和回测展示，不构成投资建议。

AI 抽取可能误判，行情源也可能有缺失或延迟。最终结论应以原文、时间戳、行情数据和人工复核为准。
