from __future__ import annotations

import csv
from bisect import bisect_left
from collections import defaultdict
from datetime import date
from pathlib import Path

from .models import PricePoint


class CsvPriceStore:
    def __init__(self, prices: list[PricePoint]) -> None:
        by_asset: dict[str, list[PricePoint]] = defaultdict(list)
        for price in prices:
            by_asset[price.asset.upper()].append(price)

        self._prices = {
            asset: sorted(points, key=lambda item: item.date)
            for asset, points in by_asset.items()
        }
        self._dates = {
            asset: [point.date for point in points]
            for asset, points in self._prices.items()
        }

    @classmethod
    def from_csv(cls, path: str | Path) -> "CsvPriceStore":
        path = Path(path)
        with path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            required = {"date", "asset", "close"}
            missing = required - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"{path} is missing columns: {', '.join(sorted(missing))}")

            prices = [
                PricePoint(
                    date=date.fromisoformat(row["date"].strip()),
                    asset=row["asset"].strip().upper(),
                    close=float(row["close"]),
                )
                for row in reader
            ]
        return cls(prices)

    def first_on_or_after(self, asset: str, target_date: date) -> PricePoint | None:
        asset_key = asset.upper()
        dates = self._dates.get(asset_key)
        if not dates:
            return None
        index = bisect_left(dates, target_date)
        if index >= len(dates):
            return None
        return self._prices[asset_key][index]
