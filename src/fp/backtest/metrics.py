"""Backtest metrics for probability forecasts."""

from __future__ import annotations

from math import log
from typing import Iterable, Mapping, Sequence

from fp.models.calibration import CalibrationBucket, calibration_table
from fp.models.base import normalize_probabilities


def binary_brier_score(probabilities: Iterable[float], outcomes: Iterable[int]) -> float:
    pairs = [(float(p), 1 if int(y) else 0) for p, y in zip(probabilities, outcomes)]
    if not pairs:
        raise ValueError("At least one prediction is required")
    return sum((p - y) ** 2 for p, y in pairs) / len(pairs)


def multiclass_brier_score(
    probability_rows: Iterable[Mapping[str, float]],
    outcomes: Iterable[str],
    classes: Sequence[str],
) -> float:
    pairs = [(normalize_probabilities(row), str(outcome)) for row, outcome in zip(probability_rows, outcomes)]
    if not pairs:
        raise ValueError("At least one prediction is required")
    total = 0.0
    for probabilities, outcome in pairs:
        total += sum((probabilities.get(label, 0.0) - (1.0 if outcome == label else 0.0)) ** 2 for label in classes)
    return total / len(pairs)


def log_loss(
    probability_rows: Iterable[Mapping[str, float]],
    outcomes: Iterable[str],
    epsilon: float = 1e-15,
) -> float:
    pairs = [(normalize_probabilities(row), str(outcome)) for row, outcome in zip(probability_rows, outcomes)]
    if not pairs:
        raise ValueError("At least one prediction is required")
    return -sum(log(max(epsilon, min(1.0 - epsilon, probabilities[outcome]))) for probabilities, outcome in pairs) / len(pairs)


def accuracy(predictions: Iterable[str], outcomes: Iterable[str]) -> float:
    pairs = [(str(pred), str(outcome)) for pred, outcome in zip(predictions, outcomes)]
    if not pairs:
        raise ValueError("At least one prediction is required")
    return sum(1 for pred, outcome in pairs if pred == outcome) / len(pairs)


def calibration_buckets_for_selection(
    probability_rows: Iterable[Mapping[str, float]],
    outcomes: Iterable[str],
    selection: str,
    bucket_count: int = 10,
) -> list[CalibrationBucket]:
    probs = []
    binary_outcomes = []
    for row, outcome in zip(probability_rows, outcomes):
        probs.append(normalize_probabilities(row).get(selection, 0.0))
        binary_outcomes.append(1 if str(outcome) == selection else 0)
    return calibration_table(probs, binary_outcomes, bucket_count)


def expected_calibration_error(buckets: Iterable[CalibrationBucket]) -> float:
    materialized = list(buckets)
    total = sum(bucket.count for bucket in materialized)
    if total <= 0:
        return 0.0
    return sum((bucket.count / total) * bucket.calibration_gap for bucket in materialized)
