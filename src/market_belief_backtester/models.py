from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum


class Direction(str, Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"

    @property
    def side(self) -> int:
        if self is Direction.BULLISH:
            return 1
        if self is Direction.BEARISH:
            return -1
        return 0


@dataclass(frozen=True)
class Statement:
    id: str
    author: str
    published_at: datetime
    source_url: str
    text: str
    asset: str
    direction: Direction
    horizon_days: int
    confidence: float | None = None


@dataclass(frozen=True)
class PricePoint:
    date: date
    asset: str
    close: float


@dataclass(frozen=True)
class BacktestResult:
    statement: Statement
    entry_date: date
    entry_close: float
    exit_date: date
    exit_close: float
    raw_return: float
    signal_return: float
    correct: bool
