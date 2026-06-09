# 市场观点回测工具

这个工具用来收集一位市场评论者的公开言论，给每条言论打时间戳、标的、方向和观察周期，然后把它们和真实行情价格对照，回测这些判断的命中率。

当前版本已经包含三段流程：

1. 从知乎用户主页采集可访问的回答和文章，保存到本地。
2. 调用 DeepSeek，把帖子正文压缩成可回测的市场判断。
3. 用历史行情 CSV 回测这些判断。

注意：知乎没有稳定公开的研究 API。这里使用的是公开页面可访问接口，不绕过登录、验证码或反爬限制；如果内容需要登录，你需要使用自己账号可合法访问的 Cookie。

## GUI 启动

可以直接启动桌面 GUI：

```powershell
.\scripts\run_gui.cmd
```

GUI 会让你输入：

- 博主归档名，例如 `meng`
- 报告显示名，例如 `梦中的桃花源`
- 知乎主页链接
- DeepSeek API Key
- Cookie 文件或 Cookie 内容

每个博主的数据会自动进入独立目录。更详细的 agent 包说明见 `docs/FINANCE_AGENT_PACKAGE.md`。

## 一步一步使用

## 多博主独立归档

建议每个博主都使用一个独立 `--profile`。设置后，工具会自动把每一步放进不同文件夹：

| 类型 | 示例路径 |
| --- | --- |
| 知乎原文 | `work/profiles/taohuayuan/zhihu_posts/` |
| AI 缓存 | `work/profiles/taohuayuan/ai_cache/` |
| 行情数据 | `data/profiles/taohuayuan/prices_market.csv` |
| AI 分析结果 | `outputs/profiles/taohuayuan/ai_analysis.csv` |
| 回测图表 | `outputs/profiles/taohuayuan/visual_backtest_report.html` |

查看某个博主的完整路径：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli profile-paths --profile taohuayuan
```

例如测试“梦中的桃花源”，推荐流程是：

```powershell
cd C:\Users\ustcr\Documents\Codex\2026-06-08\v
$env:PYTHONPATH="src"

python -m market_belief_backtester.cli zhihu-fetch --profile taohuayuan --user "https://www.zhihu.com/people/meng-zhong-de-tao-hua-yuan" --cookie-file work/zhihu_cookie.txt --max-pages 10
python -m market_belief_backtester.cli zhihu-clean-paid --profile taohuayuan

$env:DEEPSEEK_API_KEY="你的 DeepSeek API Key"
python -m market_belief_backtester.cli extract-judgments --profile taohuayuan --limit 3 --prompt-file prompts/deepseek_judgment_extraction.md
```

确认前三篇分析正常后，去掉 `--limit 3` 全量分析：

```powershell
python -m market_belief_backtester.cli extract-judgments --profile taohuayuan --prompt-file prompts/deepseek_judgment_extraction.md
python -m market_belief_backtester.cli fetch-prices --profile taohuayuan --asset-map data/asset_map.csv
python -m market_belief_backtester.cli visual-report --profile taohuayuan
```

最终结果会在：

```text
outputs/profiles/taohuayuan/
```

### 1. 采集知乎帖子

先找到作者的知乎主页地址，例如：

```text
https://www.zhihu.com/people/某个用户token
```

然后运行：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli zhihu-fetch --user "https://www.zhihu.com/people/某个用户token" --out-dir work/zhihu_posts --max-pages 5
```

如果知乎要求登录，把你浏览器里的 Cookie 保存到一个文本文件，例如 `work/zhihu_cookie.txt`，然后运行：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli zhihu-fetch --user "https://www.zhihu.com/people/某个用户token" --cookie-file work/zhihu_cookie.txt --out-dir work/zhihu_posts --max-pages 5
```

你刚才遇到的 `HTTP 401` / `AuthenticationInvalidClient` 就属于这种情况：知乎不接受未登录的程序请求。

Cookie 获取方式：

1. 用浏览器打开知乎并登录。
2. 按 `F12` 打开开发者工具。
3. 打开 `Network` 面板。
4. 刷新知乎页面。
5. 点任意一个 `www.zhihu.com` 请求。
6. 在 `Headers` 里找到 `Request Headers` 下面的 `Cookie`。
7. 只复制 `Cookie:` 后面的长字符串，保存到 `work/zhihu_cookie.txt`。

然后重新运行：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli zhihu-fetch --user "https://www.zhihu.com/people/lrc-8" --cookie-file work/zhihu_cookie.txt --out-dir work/zhihu_posts --max-pages 5
```

注意：Cookie 相当于你的登录凭证，不要发给别人，也不要提交到公开仓库。

采集结果会放在：

| 路径 | 内容 |
| --- | --- |
| `work/zhihu_posts/raw/` | 原始 JSON，方便以后复核 |
| `work/zhihu_posts/text/` | 清洗后的 Markdown 正文 |
| `work/zhihu_posts/index.csv` | 已保存帖子的索引 |
| `work/zhihu_posts/skipped_paid.csv` | 被跳过的付费专栏或锁定片段 |

默认会跳过付费专栏露出的开头片段，因为这类内容不完整，容易让 AI 误判作者真实观点。如果你确实想保留这些开头片段，可以加：

```powershell
--include-paid-excerpts
```

如果你之前已经爬过一批内容，可以清理已经保存下来的付费片段：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli zhihu-clean-paid --dir work/zhihu_posts
```

这条命令不会删除文件，只会把识别出的付费片段从 `text/` 移到 `skipped_paid_text/`。

### 2. 调用 DeepSeek 压缩成判断

先设置 API Key：

```powershell
$env:DEEPSEEK_API_KEY="你的 DeepSeek API Key"
```

然后运行：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli extract-judgments --input-dir work/zhihu_posts --out-jsonl outputs/judgments.jsonl --out-csv outputs/statements_ai.csv
```

建议先小批量试跑：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli extract-judgments --input-dir work/zhihu_posts --limit 3
```

输出文件：

| 路径 | 内容 |
| --- | --- |
| `outputs/ai_analysis.csv` | 给人看的归纳分析 CSV |
| `outputs/judgments.jsonl` | AI 抽取的完整结构化判断 |
| `outputs/statements_ai.csv` | 可以直接进入回测的言论 CSV |
| `outputs/ai_errors.csv` | AI 调用失败记录 |
| `work/ai_cache/` | AI 输出缓存，用于断点续跑 |

默认模型是 `deepseek-chat`。如果你想换模型：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli extract-judgments --input-dir work/zhihu_posts --model deepseek-chat
```

如果你想编辑提示词，可以改 `prompts/deepseek_judgment_extraction.md`，然后运行：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli extract-judgments --input-dir work/zhihu_posts --prompt-file prompts/deepseek_judgment_extraction.md
```

给另一个 AI 接手项目时，可以直接给它看 `docs/AI_HANDOFF.md`。

也可以用 PowerShell 脚本少敲一点命令：

```powershell
.\scripts\run_ai_analysis.ps1 -ApiKey "你的 DeepSeek API Key" -Limit 3
```

确认没问题后全量运行：

```powershell
.\scripts\run_ai_analysis.ps1 -ApiKey "你的 DeepSeek API Key"
```

### 3. 回测

准备行情 CSV 后运行：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli backtest --statements outputs/statements_ai.csv --prices data/prices_sample.csv --out outputs/backtest_report.md
```

## 下载行情

AI 分析完成后，可以自动下载相关标的行情：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli fetch-prices --statements outputs/statements_ai.csv --asset-map data/asset_map.csv --out data/prices_market.csv
```

输出文件：

| 路径 | 内容 |
| --- | --- |
| `data/prices_market.csv` | 回测可用行情，字段是 `date,asset,close,provider,symbol` |
| `outputs/price_errors.csv` | 下载失败或缺少映射的标的 |
| `data/asset_map.csv` | 标的映射表，可手工补充 |

默认行情源使用 Yahoo Finance Chart 接口。常见映射包括：

| AI 标的 | 行情代码 | 含义 |
| --- | --- | --- |
| `CL` | `CL=F` | WTI 原油期货 |
| `XAUUSD` | `GC=F` | COMEX 黄金期货，近似代替现货黄金 |
| `XAGUSD` | `SI=F` | COMEX 白银期货，近似代替现货白银 |
| `SPX` | `^GSPC` | 标普 500 |
| `NDX` | `^NDX` | 纳斯达克 100 |
| `CSI300` | `000300.SS` | 沪深 300 |
| `BTC` | `BTC-USD` | 比特币美元 |

如果 `outputs/price_errors.csv` 里出现某个标的缺少映射，就在 `data/asset_map.csv` 里补一行。

行情下载完后，用真实行情回测：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli backtest --statements outputs/statements_ai.csv --prices data/prices_market.csv --out outputs/backtest_report.md
```

生成带走势图和观点节点的 HTML 报告：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli visual-report --statements outputs/statements_ai.csv --prices data/prices_market.csv --out-html outputs/visual_backtest_report.html --results-csv outputs/backtest_results.csv --summary-csv outputs/accuracy_by_asset.csv
```

输出文件：

| 路径 | 内容 |
| --- | --- |
| `outputs/visual_backtest_report.html` | 带价格曲线和观点节点的可视化报告 |
| `outputs/backtest_results.csv` | 每条判断的入场价、出场价、实际涨跌和命中结果 |
| `outputs/accuracy_by_asset.csv` | 分标的准确率和平均信号收益 |

## 数据格式

言论 CSV 示例见 `data/statements_sample.csv`：

| 字段 | 含义 |
| --- | --- |
| `id` | 唯一编号 |
| `author` | 作者，例如 `环中星鉴` |
| `published_at` | 发布时间，ISO 8601 格式，例如 `2024-01-03T10:15:00+08:00` |
| `source_url` | 原文链接 |
| `text` | 原始观点摘录 |
| `asset` | 标的代码，例如 `XAUUSD`、`CSI300`、`SPY` |
| `direction` | `bullish`、`bearish`、`neutral` |
| `horizon_days` | 观察周期，单位为天 |
| `confidence` | 可选，主观置信度，0 到 1 |

行情 CSV 示例见 `data/prices_sample.csv`：

| 字段 | 含义 |
| --- | --- |
| `date` | 交易日期，`YYYY-MM-DD` |
| `asset` | 标的代码，需要和言论 CSV 对齐 |
| `close` | 收盘价 |

## 手工样例运行

在项目根目录执行：

```powershell
python -m market_belief_backtester.cli backtest --statements data/statements_sample.csv --prices data/prices_sample.csv --out outputs/backtest_report.md
```

如果没有安装成本地包，需要先临时设置 Python 路径：

```powershell
$env:PYTHONPATH="src"; python -m market_belief_backtester.cli backtest --statements data/statements_sample.csv --prices data/prices_sample.csv --out outputs/backtest_report.md
```

在 Codex 桌面环境里，如果 `python` 不在 PATH，可以使用内置 Python：

```powershell
$env:PYTHONPATH="src"; C:\Users\ustcr\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m market_belief_backtester.cli backtest --statements data/statements_sample.csv --prices data/prices_sample.csv --out outputs/backtest_report.md
```

运行测试：

```powershell
$env:PYTHONPATH="src"; python -m unittest discover -s tests
```

## 当前评分规则

每条观点从发布时间当天或之后第一个可用交易日作为入场价，按 `horizon_days` 找到目标日期当天或之后第一个可用交易日作为出场价。

- `bullish`：观察期收益率大于 `neutral_band` 算命中。
- `bearish`：观察期收益率小于 `-neutral_band` 算命中。
- `neutral`：观察期收益率绝对值小于等于 `neutral_band` 算命中。

默认 `neutral_band` 是 `0.01`，也就是正负 1%。可以用 `--neutral-band 0.02` 改成正负 2%。

## 建议的下一步

1. 先收集 30 到 100 条言论，人工填入 CSV，校准“方向”和“观察周期”的标注标准。
2. 接入真实行情源，例如黄金现货、沪深 300、标普 500、纳指、个股行情。
3. 做知乎采集器。优先保存原文、发布时间、URL 和截图或 HTML 快照，方便之后复核。
4. 引入自动分类，把自然语言观点转成 `asset`、`direction`、`horizon_days`。
5. 增加更严格的统计指标，例如基准收益、最大回撤、分年份命中率、显著性检验。

## 注意

知乎内容采集可能涉及登录、反爬、平台规则和版权边界。建议先从你自己能合法访问、可人工保存的公开内容开始，并保留原始链接和时间戳，避免只依赖二次转述。
