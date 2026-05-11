"""Shared model contracts and probability helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Mapping


OUTCOMES_1X2 = ("HOME", "DRAW", "AWAY")
OU25_OUTCOMES = ("OVER_2_5", "UNDER_2_5")
BTTS_OUTCOMES = ("YES", "NO")


@dataclass(frozen=True)
class Prediction:
    """Generic market prediction produced by a model."""

    market_type: str
    probabilities: dict[str, float]
    model_name: str
    model_version: str = "0.1.0"
    metadata: dict[str, object] = field(default_factory=dict)

    def normalized(self) -> "Prediction":
        return Prediction(
            market_type=self.market_type,
            probabilities=normalize_probabilities(self.probabilities),
            model_name=self.model_name,
            model_version=self.model_version,
            metadata=dict(self.metadata),
        )


def normalize_probabilities(probabilities: Mapping[str, float]) -> dict[str, float]:
    """Return a normalized probability mapping with defensive validation."""

    cleaned: dict[str, float] = {}
    for key, value in probabilities.items():
        numeric = float(value)
        if not isfinite(numeric) or numeric < 0:
            raise ValueError(f"Invalid probability for {key!r}: {value!r}")
        cleaned[str(key)] = numeric

    total = sum(cleaned.values())
    if total <= 0:
        raise ValueError("At least one probability must be positive")

    return {key: value / total for key, value in cleaned.items()}


def clamp_probability(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def require_probability_vector(
    probabilities: Mapping[str, float], expected_keys: tuple[str, ...] | None = None
) -> dict[str, float]:
    normalized = normalize_probabilities(probabilities)
    if expected_keys is not None and set(normalized) != set(expected_keys):
        raise ValueError(
            f"Expected probability keys {sorted(expected_keys)}, got {sorted(normalized)}"
        )
    return normalized
