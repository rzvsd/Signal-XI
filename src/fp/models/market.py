"""Market-implied probability helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from fp.models.base import normalize_probabilities


@dataclass(frozen=True)
class MarketProbability:
    market_type: str
    probabilities: dict[str, float]
    raw_implied_probabilities: dict[str, float]
    overround: float
    method: str = "simple_normalization"

    def __getitem__(self, key: str) -> float:
        return self.probabilities[key]

    def __iter__(self):
        return iter(self.probabilities)

    def __len__(self) -> int:
        return len(self.probabilities)

    def items(self):
        return self.probabilities.items()

    def keys(self):
        return self.probabilities.keys()

    def values(self):
        return self.probabilities.values()

    def get(self, key: str, default: float | None = None) -> float | None:
        return self.probabilities.get(key, default)


def decimal_odds_to_probability(decimal_odds: float) -> float:
    odds = float(decimal_odds)
    if odds <= 1.0:
        raise ValueError("Decimal odds must be greater than 1.0")
    return 1.0 / odds


def clean_market_probabilities(
    odds_by_selection: Mapping[str, float],
    market_type: str = "1X2",
    method: str = "simple_normalization",
) -> MarketProbability:
    if method != "simple_normalization":
        raise ValueError(f"Unsupported market margin method: {method}")
    raw = {str(selection): decimal_odds_to_probability(odds) for selection, odds in odds_by_selection.items()}
    overround = sum(raw.values())
    return MarketProbability(market_type, normalize_probabilities(raw), raw, overround, method)


def best_odds_by_selection(rows: Iterable[Mapping[str, object]]) -> dict[str, float]:
    best: dict[str, float] = {}
    for row in rows:
        selection = str(row["selection_key"])
        odds = float(row["decimal_odds"])
        if odds <= 1.0:
            raise ValueError(f"Invalid decimal odds for {selection}: {odds}")
        best[selection] = max(best.get(selection, 0.0), odds)
    return best
