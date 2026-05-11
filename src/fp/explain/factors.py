"""Explanation factor data structures."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class FactorPolarity(StrEnum):
    POSITIVE = "positive"
    NEGATIVE = "negative"
    CAUTION = "caution"


@dataclass(frozen=True)
class ExplanationFactor:
    polarity: FactorPolarity
    text: str
    source: str
    weight: float = 1.0
