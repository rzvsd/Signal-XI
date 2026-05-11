"""Value signal decision rules."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from fp.risk.uncertainty import conservative_probability
from fp.types import RecommendationFlag


class Recommendation(StrEnum):
    NO_SIGNAL = "NO_SIGNAL"
    WATCH = "WATCH"
    VALUE_CANDIDATE = "VALUE_CANDIDATE"
    HIGH_VALUE_CANDIDATE = "HIGH_VALUE_CANDIDATE"
    BLOCKED_DATA_STALE = "BLOCKED_DATA_STALE"
    BLOCKED_MODEL_DRIFT = "BLOCKED_MODEL_DRIFT"
    BLOCKED_MARKET_TOO_EFFICIENT = "BLOCKED_MARKET_TOO_EFFICIENT"
    BLOCKED_DATA_INCOMPLETE = "BLOCKED_DATA_INCOMPLETE"


@dataclass(frozen=True)
class ValueAssessment:
    recommendation: Recommendation
    calibrated_probability: float
    conservative_probability: float
    market_probability: float | None
    edge: float | None
    reasons: list[str]


def evaluate_value_signal(
    calibrated_probability: float,
    market_probability: float | None,
    uncertainty_buffer: float,
    *,
    is_calibrated: bool = True,
    data_stale: bool = False,
    data_incomplete: bool = False,
    model_drift: bool = False,
    min_edge_threshold: float = 0.025,
    high_value_threshold: float = 0.06,
    watch_edge_threshold: float = 0.01,
) -> ValueAssessment:
    p_calibrated = max(0.0, min(1.0, float(calibrated_probability)))
    p_conservative = conservative_probability(p_calibrated, uncertainty_buffer)

    if data_incomplete:
        return ValueAssessment(
            Recommendation.BLOCKED_DATA_INCOMPLETE,
            p_calibrated,
            p_conservative,
            market_probability,
            None,
            ["Data is incomplete, so no value signal is allowed."],
        )
    if data_stale:
        return ValueAssessment(
            Recommendation.BLOCKED_DATA_STALE,
            p_calibrated,
            p_conservative,
            market_probability,
            None,
            ["Current data is stale, so the recommendation is blocked."],
        )
    if model_drift:
        return ValueAssessment(
            Recommendation.BLOCKED_MODEL_DRIFT,
            p_calibrated,
            p_conservative,
            market_probability,
            None,
            ["Recent model health suggests drift; wait for review."],
        )
    if not is_calibrated:
        return ValueAssessment(
            Recommendation.NO_SIGNAL,
            p_calibrated,
            p_conservative,
            market_probability,
            None,
            ["Model is not calibrated, so value labels are disabled."],
        )
    if market_probability is None:
        return ValueAssessment(
            Recommendation.WATCH,
            p_calibrated,
            p_conservative,
            None,
            None,
            ["Market probability is missing; monitor but do not mark value."],
        )

    p_market = max(0.0, min(1.0, float(market_probability)))
    edge = p_conservative - p_market
    if edge >= high_value_threshold:
        return ValueAssessment(
            Recommendation.HIGH_VALUE_CANDIDATE,
            p_calibrated,
            p_conservative,
            p_market,
            edge,
            ["Conservative edge remains high after uncertainty."],
        )
    if edge >= min_edge_threshold:
        return ValueAssessment(
            Recommendation.VALUE_CANDIDATE,
            p_calibrated,
            p_conservative,
            p_market,
            edge,
            ["Conservative edge clears the minimum value threshold."],
        )
    if edge >= watch_edge_threshold:
        return ValueAssessment(
            Recommendation.WATCH,
            p_calibrated,
            p_conservative,
            p_market,
            edge,
            ["Small edge remains after uncertainty, but not enough for value."],
        )
    return ValueAssessment(
        Recommendation.BLOCKED_MARKET_TOO_EFFICIENT if abs(edge) < watch_edge_threshold else Recommendation.NO_SIGNAL,
        p_calibrated,
        p_conservative,
        p_market,
        edge,
        ["Market is efficient or edge is too small after uncertainty."],
    )


def decide_value(
    model_probability: float,
    market_probability: float | None = None,
    *,
    decimal_odds: float | None = None,
    uncertainty_buffer: float = 0.0,
    min_edge: float = 0.025,
    is_calibrated: bool = True,
    data_stale: bool = False,
    data_incomplete: bool = False,
    model_drift: bool = False,
) -> ValueAssessment:
    """Compatibility wrapper used by the early scaffold tests.

    If a clean market probability is not supplied, decimal odds are converted
    directly. Callers that have a full market should still remove overround
    first with fp.models.market.clean_market_probabilities.
    """

    if market_probability is None and decimal_odds is not None:
        market_probability = 1.0 / float(decimal_odds)
    if market_probability is None:
        result = evaluate_value_signal(
            model_probability,
            None,
            uncertainty_buffer,
            is_calibrated=is_calibrated,
            data_stale=data_stale,
            data_incomplete=data_incomplete,
            model_drift=model_drift,
            min_edge_threshold=min_edge,
            watch_edge_threshold=min_edge,
        )
        return _with_scaffold_flag(result)
    return _with_scaffold_flag(
        evaluate_value_signal(
            model_probability,
            market_probability,
            uncertainty_buffer,
            is_calibrated=is_calibrated,
            data_stale=data_stale,
            data_incomplete=data_incomplete,
            model_drift=model_drift,
            min_edge_threshold=min_edge,
            watch_edge_threshold=min_edge,
        )
    )


def _with_scaffold_flag(result: ValueAssessment) -> ValueAssessment:
    return ValueAssessment(
        RecommendationFlag(result.recommendation.value),
        result.calibrated_probability,
        result.conservative_probability,
        result.market_probability,
        result.edge,
        result.reasons,
    )
