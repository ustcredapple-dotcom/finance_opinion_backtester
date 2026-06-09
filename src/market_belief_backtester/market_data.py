from __future__ import annotations

import csv
import json
import time
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


YAHOO_CHART_BASE_URL = "https://query1.finance.yahoo.com/v8/finance/chart"


@dataclass(frozen=True)
class AssetMapping:
    asset: str
    provider: str
    symbol: str
    name: str = ""
    note: str = ""


@dataclass(frozen=True)
class DailyPrice:
    date: date
    asset: str
    open: float | None
    high: float | None
    low: float | None
    raw_close: float | None
    close: float
    adj_close: float | None
    volume: int | None
    provider: str
    symbol: str
    name: str = ""
    note: str = ""


@dataclass(frozen=True)
class PriceFetchError:
    asset: str
    provider: str
    symbol: str
    error: str


def fetch_prices_for_statements(
    statements_csv: str | Path,
    asset_map_csv: str | Path,
    out_csv: str | Path,
    errors_csv: str | Path,
    start: date | None = None,
    end: date | None = None,
    sleep_seconds: float = 0.8,
    progress: Callable[[str], None] | None = None,
) -> tuple[list[DailyPrice], list[PriceFetchError]]:
    needs = read_statement_price_needs(statements_csv)
    if not needs:
        write_prices_csv([], out_csv)
        write_price_errors_csv([], errors_csv)
        return [], []

    assets = sorted(needs)
    start_date = start or min(need[0] for need in needs.values())
    requested_end = end or max(need[1] for need in needs.values())
    today = datetime.now().date()
    end_date = min(requested_end, today)

    mappings = load_asset_map(asset_map_csv)
    all_prices: list[DailyPrice] = []
    errors: list[PriceFetchError] = []

    total = len(assets)
    for index, asset in enumerate(assets, start=1):
        mapping = mappings.get(asset)
        if progress:
            progress(f"行情正在下载 ({index}/{total})：{asset}")
        if mapping is None:
            errors.append(PriceFetchError(asset=asset, provider="", symbol="", error="asset_map.csv 中没有这个标的映射"))
            if progress:
                progress(f"行情失败：{asset} -> asset_map.csv 中没有这个标的映射")
            continue
        try:
            if mapping.provider.lower() != "yahoo":
                raise ValueError(f"暂不支持 provider={mapping.provider}")
            all_prices.extend(fetch_yahoo_daily(mapping, start_date, end_date))
            message = f"完成行情：{asset} -> {mapping.symbol}"
            print(message)
            if progress:
                progress(message)
        except Exception as exc:
            errors.append(
                PriceFetchError(
                    asset=asset,
                    provider=mapping.provider,
                    symbol=mapping.symbol,
                    error=str(exc),
                )
            )
            message = f"行情失败：{asset} -> {mapping.symbol}: {exc}"
            print(message)
            if progress:
                progress(message)
        if index < len(assets):
            time.sleep(sleep_seconds)

    write_prices_csv(all_prices, out_csv)
    write_price_errors_csv(errors, errors_csv)
    return all_prices, errors


def read_statement_price_needs(path: str | Path) -> dict[str, tuple[date, date]]:
    needs: dict[str, tuple[date, date]] = {}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            published_at = _parse_datetime(row.get("published_at") or "")
            if published_at is None:
                continue
            horizon_days = _parse_int(row.get("horizon_days"), default=30)
            start = published_at.date() - timedelta(days=90)
            end = published_at.date() + timedelta(days=horizon_days + 30)
            for asset in split_asset_field(row.get("asset") or ""):
                if asset not in needs:
                    needs[asset] = (start, end)
                else:
                    old_start, old_end = needs[asset]
                    needs[asset] = (min(old_start, start), max(old_end, end))
    return needs


def split_asset_field(value: str) -> list[str]:
    assets = []
    for item in re.split(r"[,，/、;；]+", value):
        asset = item.strip().upper()
        if asset and asset != "UNKNOWN":
            assets.append(asset)
    return assets


def load_asset_map(path: str | Path) -> dict[str, AssetMapping]:
    mappings: dict[str, AssetMapping] = {}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        required = {"asset", "provider", "symbol"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} 缺少字段：{', '.join(sorted(missing))}")
        for row in reader:
            asset = (row.get("asset") or "").strip().upper()
            symbol = (row.get("symbol") or "").strip()
            provider = (row.get("provider") or "").strip().lower()
            if not asset or not symbol or not provider:
                continue
            mappings[asset] = AssetMapping(
                asset=asset,
                provider=provider,
                symbol=symbol,
                name=(row.get("name") or "").strip(),
                note=(row.get("note") or "").strip(),
            )
    return mappings


def fetch_yahoo_daily(mapping: AssetMapping, start: date, end: date) -> list[DailyPrice]:
    if end < start:
        return []
    period1 = _to_utc_timestamp(start)
    period2 = _to_utc_timestamp(end + timedelta(days=1))
    params = urlencode(
        {
            "period1": str(period1),
            "period2": str(period2),
            "interval": "1d",
            "events": "history",
            "includeAdjustedClose": "true",
        }
    )
    url = f"{YAHOO_CHART_BASE_URL}/{mapping.symbol}?{params}"
    payload = _get_json(url)
    return parse_yahoo_chart(payload, mapping)


def parse_yahoo_chart(payload: dict[str, Any], mapping: AssetMapping) -> list[DailyPrice]:
    chart = payload.get("chart") or {}
    errors = chart.get("error")
    if errors:
        raise ValueError(json.dumps(errors, ensure_ascii=False))

    results = chart.get("result") or []
    if not results:
        raise ValueError("Yahoo 返回空结果")
    result = results[0]
    timestamps = result.get("timestamp") or []
    indicators = result.get("indicators") or {}
    quote_items = indicators.get("quote") or []
    adj_items = indicators.get("adjclose") or []
    if not quote_items:
        raise ValueError("Yahoo 返回结果缺少 quote")

    quote = quote_items[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []
    adj_closes = (adj_items[0].get("adjclose") if adj_items else None) or []

    prices: list[DailyPrice] = []
    for index, timestamp in enumerate(timestamps):
        raw_close = _value_at(closes, index)
        adj_close = _value_at(adj_closes, index)
        close = adj_close if adj_close is not None else raw_close
        if close is None:
            continue
        prices.append(
            DailyPrice(
                date=datetime.fromtimestamp(int(timestamp), tz=timezone.utc).date(),
                asset=mapping.asset,
                open=_to_float(_value_at(opens, index)),
                high=_to_float(_value_at(highs, index)),
                low=_to_float(_value_at(lows, index)),
                raw_close=_to_float(raw_close),
                close=float(close),
                adj_close=_to_float(adj_close),
                volume=_to_int(_value_at(volumes, index)),
                provider=mapping.provider,
                symbol=mapping.symbol,
                name=mapping.name,
                note=mapping.note,
            )
        )
    return prices


def write_prices_csv(prices: list[DailyPrice], path: str | Path) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    unique = {(price.date, price.asset): price for price in prices}
    with out_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "date",
                "asset",
                "name",
                "open",
                "high",
                "low",
                "raw_close",
                "close",
                "adj_close",
                "volume",
                "provider",
                "symbol",
                "note",
            ],
        )
        writer.writeheader()
        for price in sorted(unique.values(), key=lambda item: (item.asset, item.date)):
            writer.writerow(
                {
                    "date": price.date.isoformat(),
                    "asset": price.asset,
                    "name": price.name,
                    "open": _fmt_float(price.open),
                    "high": _fmt_float(price.high),
                    "low": _fmt_float(price.low),
                    "raw_close": _fmt_float(price.raw_close),
                    "close": f"{price.close:.8g}",
                    "adj_close": _fmt_float(price.adj_close),
                    "volume": "" if price.volume is None else str(price.volume),
                    "provider": price.provider,
                    "symbol": price.symbol,
                    "note": price.note,
                }
            )


def write_price_errors_csv(errors: list[PriceFetchError], path: str | Path) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["asset", "provider", "symbol", "error"])
        writer.writeheader()
        for error in errors:
            writer.writerow(error.__dict__)


def _get_json(url: str) -> dict[str, Any]:
    request = Request(
        url,
        headers={
            "Accept": "application/json,text/plain,*/*",
            "User-Agent": "Mozilla/5.0 market-belief-backtester/0.1",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {body[:500]}") from exc
    except URLError as exc:
        raise RuntimeError(str(exc)) from exc


def _parse_datetime(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:
        return None


def _parse_int(value: str | None, default: int) -> int:
    try:
        return int(value or default)
    except ValueError:
        return default


def _to_utc_timestamp(value: date) -> int:
    return int(datetime(value.year, value.month, value.day, tzinfo=timezone.utc).timestamp())


def _value_at(values: list[Any], index: int) -> Any:
    if index >= len(values):
        return None
    return values[index]


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _fmt_float(value: float | None) -> str:
    return "" if value is None else f"{value:.8g}"
