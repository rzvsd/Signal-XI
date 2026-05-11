"""Convert model and risk facts into cautious plain-English explanations."""

from __future__ import annotations

from dataclasses import dataclass, field

from fp.explain.factors import ExplanationFactor, FactorPolarity
from fp.risk.value import Recommendation


@dataclass(frozen=True)
class ExplanationInput:
    recommendation: str
    model_probability: float | None = None
    market_probability: float | None = None
    edge: float | None = None
    uncertainty_buffer: float = 0.0
    home_elo: float | None = None
    away_elo: float | None = None
    expected_home_goals: float | None = None
    expected_away_goals: float | None = None
    missing_data: list[str] = field(default_factory=list)
    caution_notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Explanation:
    positive_factors: list[ExplanationFactor]
    negative_factors: list[ExplanationFactor]
    caution_factors: list[ExplanationFactor]
    summary: str

    def as_dict(self) -> dict[str, object]:
        return {
            "summary": self.summary,
            "positive_factors": [factor.__dict__ for factor in self.positive_factors],
            "negative_factors": [factor.__dict__ for factor in self.negative_factors],
            "caution_factors": [factor.__dict__ for factor in self.caution_factors],
        }


def build_explanation(inputs: ExplanationInput) -> Explanation:
    positives: list[ExplanationFactor] = []
    negatives: list[ExplanationFactor] = []
    cautions: list[ExplanationFactor] = []

    if inputs.home_elo is not None and inputs.away_elo is not None:
        diff = inputs.home_elo - inputs.away_elo
        if abs(diff) >= 25:
            target = positives if diff > 0 else negatives
            side = "Home" if diff > 0 else "Away"
            target.append(
                ExplanationFactor(
                    FactorPolarity.POSITIVE if diff > 0 else FactorPolarity.NEGATIVE,
                    f"{side} team has the stronger Elo profile.",
                    "elo",
                    min(1.0, abs(diff) / 250.0),
                )
            )

    if inputs.expected_home_goals is not None and inputs.expected_away_goals is not None:
        total_goals = inputs.expected_home_goals + inputs.expected_away_goals
        if total_goals >= 2.7:
            positives.append(
                ExplanationFactor(
                    FactorPolarity.POSITIVE,
                    "Poisson goal expectation points to a higher-scoring match.",
                    "poisson",
                    min(1.0, (total_goals - 2.4) / 1.5),
                )
            )
        elif total_goals <= 2.1:
            cautions.append(
                ExplanationFactor(
                    FactorPolarity.CAUTION,
                    "Poisson goal expectation is modest, so attacking markets need caution.",
                    "poisson",
                    0.6,
                )
            )

    if inputs.edge is not None:
        if inputs.edge > 0.025:
            positives.append(
                ExplanationFactor(
                    FactorPolarity.POSITIVE,
                    "Conservative probability is above the clean market probability.",
                    "value",
                    min(1.0, inputs.edge / 0.08),
                )
            )
        else:
            negatives.append(
                ExplanationFactor(
                    FactorPolarity.NEGATIVE,
                    "Edge is too small after the uncertainty buffer.",
                    "value",
                    0.8,
                )
            )

    if inputs.uncertainty_buffer >= 0.07:
        cautions.append(
            ExplanationFactor(
                FactorPolarity.CAUTION,
                "Uncertainty buffer is elevated, so the signal is deliberately conservative.",
                "risk",
                min(1.0, inputs.uncertainty_buffer / 0.2),
            )
        )

    for item in inputs.missing_data:
        cautions.append(ExplanationFactor(FactorPolarity.CAUTION, f"Missing data: {item}.", "data", 0.7))
    for note in inputs.caution_notes:
        cautions.append(ExplanationFactor(FactorPolarity.CAUTION, note, "manual", 0.5))

    summary = _summary(inputs.recommendation)
    return Explanation(positives, negatives, cautions, summary)


def _summary(recommendation: str) -> str:
    if recommendation in {Recommendation.VALUE_CANDIDATE, Recommendation.HIGH_VALUE_CANDIDATE, "VALUE_CANDIDATE", "HIGH_VALUE_CANDIDATE"}:
        return "There is a possible value signal, but it remains advisory and pre-match only."
    if str(recommendation).startswith("BLOCKED"):
        return "No user-facing value signal should be shown because a blocking condition is present."
    return "No strong value signal; the professional answer is to wait or monitor."
