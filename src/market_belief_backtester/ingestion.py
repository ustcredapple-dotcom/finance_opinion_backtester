from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from .models import Direction, Statement


REQUIRED_STATEMENT_COLUMNS = {
    "id",
    "author",
    "published_at",
    "source_url",
    "text",
    "asset",
    "direction",
    "horizon_days",
}


def load_statements_csv(path: str | Path) -> list[Statement]:
    path = Path(path)
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = REQUIRED_STATEMENT_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} is missing columns: {', '.join(sorted(missing))}")

        statements: list[Statement] = []
        for row_number, row in enumerate(reader, start=2):
            statements.append(_statement_from_row(row, path, row_number))
        return statements


def _statement_from_row(row: dict[str, str], path: Path, row_number: int) -> Statement:
    try:
        confidence_raw = (row.get("confidence") or "").strip()
        return Statement(
            id=row["id"].strip(),
            author=row["author"].strip(),
            published_at=datetime.fromisoformat(row["published_at"].strip()),
            source_url=row["source_url"].strip(),
            text=row["text"].strip(),
            asset=row["asset"].strip().upper(),
            direction=Direction(row["direction"].strip().lower()),
            horizon_days=int(row["horizon_days"]),
            confidence=float(confidence_raw) if confidence_raw else None,
        )
    except Exception as exc:
        raise ValueError(f"Invalid statement row {row_number} in {path}: {exc}") from exc
