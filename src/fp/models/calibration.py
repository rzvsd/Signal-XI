"""Calibration helpers for probability models."""

from __future__ import annotations

from dataclasses import dataclass
from math import exp, log
from typing import Iterable, Mapping, Sequence

from fp.models.base import clamp_probability, normalize_probabilities


@dataclass(frozen=True)
class CalibrationBucket:
    lower: float
    upper: float
    count: int
    mean_predicted: float
    observed_rate: float
    calibration_gap: float


def logit(probability: float) -> float:
    p = min(1.0 - 1e-12, max(1e-12, float(probability)))
    return log(p / (1.0 - p))


def sigmoid(value: float) -> float:
    if value >= 0:
        z = exp(-value)
        return 1.0 / (1.0 + z)
    z = exp(value)
    return z / (1.0 + z)


@dataclass(frozen=True)
class PlattCalibrator:
    slope: float = 1.0
    intercept: float = 0.0

    def predict(self, probability: float) -> float:
        return clamp_probability(sigmoid(self.slope * logit(probability) + self.intercept))


def fit_platt_calibrator(
    probabilities: Sequence[float],
    outcomes: Sequence[int],
    learning_rate: float = 0.05,
    iterations: int = 600,
) -> PlattCalibrator:
    if len(probabilities) != len(outcomes):
        raise ValueError("probabilities and outcomes must have equal length")
    if not probabilities:
        return PlattCalibrator()

    slope = 1.0
    intercept = 0.0
    xs = [logit(p) for p in probabilities]
    ys = [1.0 if int(y) else 0.0 for y in outcomes]
    for _ in range(iterations):
        grad_slope = 0.0
        grad_intercept = 0.0
        for x, y in zip(xs, ys):
            pred = sigmoid(slope * x + intercept)
            error = pred - y
            grad_slope += error * x
            grad_intercept += error
        scale = 1.0 / len(xs)
        slope -= learning_rate * grad_slope * scale
        intercept -= learning_rate * grad_intercept * scale
    return PlattCalibrator(slope, intercept)


def temperature_scale_multiclass(
    probabilities: Mapping[str, float], temperature: float = 1.0
) -> dict[str, float]:
    if temperature <= 0:
        raise ValueError("temperature must be positive")
    normalized = normalize_probabilities(probabilities)
    adjusted = {key: value ** (1.0 / temperature) for key, value in normalized.items()}
    return normalize_probabilities(adjusted)


def calibration_table(
    probabilities: Iterable[float],
    outcomes: Iterable[int],
    bucket_count: int = 10,
) -> list[CalibrationBucket]:
    if bucket_count <= 0:
        raise ValueError("bucket_count must be positive")
    pairs = [(clamp_probability(p), 1 if int(y) else 0) for p, y in zip(probabilities, outcomes)]
    buckets: list[CalibrationBucket] = []
    for idx in range(bucket_count):
        lower = idx / bucket_count
        upper = (idx + 1) / bucket_count
        bucket = [
            (p, y)
            for p, y in pairs
            if (lower <= p < upper) or (idx == bucket_count - 1 and lower <= p <= upper)
        ]
        if not bucket:
            buckets.append(CalibrationBucket(lower, upper, 0, 0.0, 0.0, 0.0))
            continue
        mean_predicted = sum(p for p, _ in bucket) / len(bucket)
        observed_rate = sum(y for _, y in bucket) / len(bucket)
        buckets.append(
            CalibrationBucket(
                lower,
                upper,
                len(bucket),
                mean_predicted,
                observed_rate,
                abs(mean_predicted - observed_rate),
            )
        )
    return buckets
