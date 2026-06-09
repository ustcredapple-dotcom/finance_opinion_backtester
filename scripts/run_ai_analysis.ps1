param(
    [string]$ApiKey = $env:DEEPSEEK_API_KEY,
    [string]$InputDir = "work/zhihu_posts",
    [string]$Model = "deepseek-chat",
    [int]$Limit = 0,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

if (-not $ApiKey) {
    Write-Host "缺少 DeepSeek API Key。请这样运行：" -ForegroundColor Yellow
    Write-Host '.\scripts\run_ai_analysis.ps1 -ApiKey "你的 key" -Limit 3'
    exit 1
}

$env:DEEPSEEK_API_KEY = $ApiKey
$env:PYTHONPATH = "src"

$argsList = @(
    "-m", "market_belief_backtester.cli",
    "extract-judgments",
    "--input-dir", $InputDir,
    "--analysis-csv", "outputs/ai_analysis.csv",
    "--out-csv", "outputs/statements_ai.csv",
    "--out-jsonl", "outputs/judgments.jsonl",
    "--errors-csv", "outputs/ai_errors.csv",
    "--cache-dir", "work/ai_cache",
    "--prompt-file", "prompts/deepseek_judgment_extraction.md",
    "--model", $Model
)

if ($Limit -gt 0) {
    $argsList += @("--limit", "$Limit")
}

if ($Force) {
    $argsList += "--force"
}

python @argsList
