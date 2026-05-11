"""Post-match prediction review without mutating stored predictions."""

from __future__ import annotations

from dataclasses import dataclass, field

from fp.review.labels import ReviewLabel


@dataclass(frozen=True)
class PostMatchFacts:
    selection_key: str
    predicted_probability: float
    conservative_probability: float
    market_probability_at_forecast: float | None
    actual_outcome: str
    edge_at_forecast: float | None = None
    closing_market_probability: float | None = None
    red_card_flag: bool = False
    penalty_flag: bool = False
    injury_distortion_flag: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ReviewRecord:
    review_label: ReviewLabel
    was_outcome_correct: bool
    prediction_quality_good: bool
    closing_line_value: float | None
    review_notes: list[str]


def review_prediction(facts: PostMatchFacts) -> ReviewRecord:
    if not facts.actual_outcome:
        return ReviewRecord(ReviewLabel.REVIEW_NOT_READY, False, False, None, ["Match outcome is not available yet."])

    was_correct = facts.selection_key == facts.actual_outcome
    closing_line_value = None
    if facts.closing_market_probability is not None and facts.market_probability_at_forecast is not None:
        closing_line_value = facts.closing_market_probability - facts.market_probability_at_forecast

    noisy = facts.red_card_flag or facts.penalty_flag or facts.injury_distortion_flag
    notes = list(facts.notes)
    if noisy:
        notes.append("Match had major distortion flags; exclude from strict learning reports.")
        return ReviewRecord(ReviewLabel.NOISY_MATCH_EXCLUDE_FROM_LEARNING, was_correct, True, closing_line_value, notes)

    prediction_quality_good = _quality_good(facts, closing_line_value)
    if prediction_quality_good and was_correct:
        label = ReviewLabel.GOOD_PREDICTION_GOOD_OUTCOME
    elif prediction_quality_good and not was_correct:
        label = ReviewLabel.GOOD_PREDICTION_BAD_OUTCOME
        notes.append("Prediction quality can be good even when the match outcome goes against it.")
    elif not prediction_quality_good and was_correct:
        label = ReviewLabel.BAD_PREDICTION_GOOD_OUTCOME
        notes.append("Outcome was correct, but the pre-match edge was weak or unsupported.")
    else:
        label = ReviewLabel.BAD_PREDICTION_BAD_OUTCOME
    return ReviewRecord(label, was_correct, prediction_quality_good, closing_line_value, notes)


def _quality_good(facts: PostMatchFacts, closing_line_value: float | None) -> bool:
    edge_good = facts.edge_at_forecast is not None and facts.edge_at_forecast >= 0.025
    probability_good = facts.conservative_probability >= 0.52 or facts.predicted_probability >= 0.58
    market_confirmed = closing_line_value is not None and closing_line_value >= 0.01
    return edge_good or (probability_good and market_confirmed)
