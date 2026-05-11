"""Walk-forward split utilities that never random-shuffle football matches."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Mapping


@dataclass(frozen=True)
class WalkForwardFold:
    train: list[Mapping[str, object]]
    validation: list[Mapping[str, object]]
    test: list[Mapping[str, object]]
    fold_index: int


class WalkForwardSplitter:
    def __init__(self, train_size: int, validation_size: int, test_size: int, step_size: int | None = None) -> None:
        if train_size <= 0 or validation_size <= 0 or test_size <= 0:
            raise ValueError("train_size, validation_size, and test_size must be positive")
        self.train_size = train_size
        self.validation_size = validation_size
        self.test_size = test_size
        self.step_size = step_size or test_size

    def split(self, matches: Iterable[Mapping[str, object]]) -> list[WalkForwardFold]:
        rows = sorted(list(matches), key=self._sort_key)
        folds: list[WalkForwardFold] = []
        start = 0
        fold_index = 0
        width = self.train_size + self.validation_size + self.test_size
        while start + width <= len(rows):
            train_end = start + self.train_size
            validation_end = train_end + self.validation_size
            folds.append(
                WalkForwardFold(
                    rows[start:train_end],
                    rows[train_end:validation_end],
                    rows[validation_end : validation_end + self.test_size],
                    fold_index,
                )
            )
            fold_index += 1
            start += self.step_size
        return folds

    @staticmethod
    def _sort_key(row: Mapping[str, object]) -> tuple[str, str, str]:
        kickoff = row.get("kickoff_utc", row.get("date", ""))
        kickoff_key = kickoff.isoformat() if isinstance(kickoff, datetime) else str(kickoff)
        return (kickoff_key, str(row.get("home_team_id", "")), str(row.get("away_team_id", "")))
