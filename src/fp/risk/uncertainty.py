"""Uncertainty buffer calculations for conservative probabilities."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UncertaintyInput:
    model_disagreement: float = 0.0
    league_calibration_gap: float = 0.0
    league_goal_volatility: float = 0.0
    low_sample_size: bool = False
    missing_current_odds: bool = False
    stale_current_data: bool = False
    promoted_or_relegated_team: bool = False
    market_volatility: float = 0.0


def compute_uncertainty_buffer(
    inputs: UncertaintyInput,
    base_buffer: float = 0.015,
    max_buffer: float = 0.30,
) -> float:
    buffer = base_buffer
    buffer += 0.40 * _bounded(inputs.model_disagreement)
    buffer += 0.35 * _bounded(inputs.league_calibration_gap)
    buffer += 0.08 * _bounded(inputs.league_goal_volatility)
    buffer += 0.08 if inputs.low_sample_size else 0.0
    buffer += 0.04 if inputs.missing_current_odds else 0.0
    buffer += 0.08 if inputs.stale_current_data else 0.0
    buffer += 0.05 if inputs.promoted_or_relegated_team else 0.0
    buffer += 0.20 * _bounded(inputs.market_volatility)
    return max(0.0, min(max_buffer, buffer))


def conservative_probability(calibrated_probability: float, uncertainty_buffer: float) -> float:
    return max(0.0, min(1.0, float(calibrated_probability) - float(uncertainty_buffer)))


def _bounded(value: float) -> float:
    return max(0.0, min(1.0, float(value)))
