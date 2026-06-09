# 给另一个 AI 的交接说明

这个项目的目标是：收集知乎作者“环中星鉴”的公开完整内容，跳过付费专栏片段，然后调用便宜的 AI API，把每篇内容压缩成可回测的市场判断，并导出 CSV。

## 当前目录

项目根目录：

```text
C:\Users\ustcr\Documents\Codex\2026-06-08\v
```

主要输入：

```text
work\zhihu_posts\text\
```

这里面是已经清洗过的 Markdown 帖子。付费专栏片段已经被移到：

```text
work\zhihu_posts\skipped_paid_text\
```

不要把 `skipped_paid_text` 里的内容送去 AI 分析，因为它们不是完整文章。

## AI 分析命令

先设置 DeepSeek API Key：

```powershell
$env:DEEPSEEK_API_KEY="用户自己的 key"
```

先试跑 3 篇：

```powershell
cd C:\Users\ustcr\Documents\Codex\2026-06-08\v
$env:PYTHONPATH="src"
python -m market_belief_backtester.cli extract-judgments --input-dir work/zhihu_posts --limit 3
```

完整运行：

```powershell
python -m market_belief_backtester.cli extract-judgments --input-dir work/zhihu_posts --analysis-csv outputs/ai_analysis.csv --out-csv outputs/statements_ai.csv --out-jsonl outputs/judgments.jsonl
```

## 输出文件

`outputs/ai_analysis.csv`：给人看的归纳表，字段更丰富。

`outputs/statements_ai.csv`：给回测程序使用的简化表，字段是 `id, author, published_at, source_url, text, asset, direction, horizon_days, confidence`。

`outputs/judgments.jsonl`：完整结构化结果，每行一个 JSON。

`outputs/ai_errors.csv`：失败文件和错误原因。

`work/ai_cache/`：每篇帖子的 AI 输出缓存。再次运行时会跳过已有缓存；如需重跑，加 `--force`。

## 提示词

默认内置提示词在：

```text
src\market_belief_backtester\ai_extract.py
```

可编辑版本在：

```text
prompts\deepseek_judgment_extraction.md
```

如果要使用自定义提示词：

```powershell
python -m market_belief_backtester.cli extract-judgments --input-dir work/zhihu_posts --prompt-file prompts/deepseek_judgment_extraction.md
```

## 关键规则

1. 只结构化作者已经说出的观点，不替作者补充预测。
2. 没有明确未来方向的内容，标成 `neutral`，`is_actionable=false`，`confidence<=0.4`。
3. 同一篇帖子里如果谈多个标的，可以输出多条判断。
4. `asset` 必须尽量标准化：黄金用 `XAUUSD`，沪深 300 用 `CSI300`，标普 500 用 `SPX`，纳斯达克 100 用 `NDX`，比特币用 `BTC`。不确定写 `UNKNOWN`。
5. 不要分析付费片段。运行前可先清理：

```powershell
python -m market_belief_backtester.cli zhihu-clean-paid --dir work/zhihu_posts
```

## DeepSeek API 接口

代码通过 OpenAI 兼容的接口调用：

```text
POST https://api.deepseek.com/chat/completions
```

默认模型：

```text
deepseek-chat
```

可以换模型：

```powershell
python -m market_belief_backtester.cli extract-judgments --model deepseek-chat
```

也可以换兼容 API：

```powershell
python -m market_belief_backtester.cli extract-judgments --base-url "https://你的兼容接口"
```
