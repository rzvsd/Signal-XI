"""Conservative fixed-weight ensemble."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import pstdev
from typing import Mapping

from fp.models.base import Prediction, normalize_probabilities


@dataclass(frozen=True)
class EnsembleResult:
    prediction: Prediction
    model_weights_used: dict[str, float]
    disagreement: float
    excluded_models: dict[str, str]


class EnsembleModel:
    model_name = "ensemble"
    model_version = "0.1.0"

    def __init__(self, weights: Mapping[str, float] | None = None) -> None:
        self.weights = dict(weights or {"poisson": 0.45, "elo": 0.30, "ml_outcome": 0.25})

    def blend(
        self,
        model_predictions: Mapping[str, Mapping[str, float] | Prediction],
        market_type: str = "1X2",
    ) -> EnsembleResult:
        eligible: dict[str, dict[str, float]] = {}
        excluded: dict[str, str] = {}
        all_keys: set[str] = set()
        for model_name, prediction in model_predictions.items():
            probabilities = prediction.probabilities if isinstance(prediction, Prediction) else prediction
            try:
                normalized = normalize_probabilities(probabilities)
            except (TypeError, ValueError) as exc:
                excluded[model_name] = str(exc)
                continue
            if not normalized:
                excluded[model_name] = "empty probability vector"
                continue
            eligible[model_name] = normalized
            all_keys.update(normalized)

        if not eligible:
            raise ValueError("No valid model predictions supplied to ensemble")

        weighted_totals = {key: 0.0 for key in all_keys}
        used_weights: dict[str, float] = {}
        for model_name, probabilities in eligible.items():
            weight = float(self.weights.get(model_name, 1.0))
            if weight <= 0:
                excluded[model_name] = "non-positive configured weight"
                continue
            used_weights[model_name] = weight
            for key in all_keys:
                weighted_totals[key] += probabilities.get(key, 0.0) * weight

        if not used_weights:
            raise ValueError("No positively weighted model predictions supplied to ensemble")

        blended = normalize_probabilities(weighted_totals)
        return EnsembleResult(
            Prediction(market_type, blended, self.model_name, self.model_version),
            normalize_probabilities(used_weights),
            self._disagreement(eligible, all_keys),
            excluded,
        )

    @staticmethod
    def _disagreement(eligible: Mapping[str, Mapping[str, float]], keys: set[str]) -> float:
        if len(eligible) <= 1:
            return 0.0
        spreads = []
        for key in keys:
            values = [probabilities.get(key, 0.0) for probabilities in eligible.values()]
            spreads.append(pstdev(values))
        return max(0.0, min(1.0, sum(spreads) / len(spreads)))
