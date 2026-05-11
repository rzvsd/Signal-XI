from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression

from fp.models.base import clamp_probability


@dataclass(frozen=True)
class ShotXGPrediction:
    event_id: str
    xg: float
    model_name: str
    explanation_factors: dict[str, float | bool | str]


class ShotXGModel:
    """Shot-level expected-goals model for StatsBomb-style event rows."""

    model_name = "shot_xg"
    model_version = "0.1.0"

    def __init__(self) -> None:
        self._model: LogisticRegression | None = None
        self._fitted = False

    def fit(self, rows: list[dict[str, Any]]) -> "ShotXGModel":
        usable = [row for row in rows if "is_goal" in row]
        labels = [int(row["is_goal"]) for row in usable]
        if len(usable) >= 20 and len(set(labels)) == 2:
            self._model = LogisticRegression(max_iter=1000)
            self._model.fit(np.array([self._features(row) for row in usable]), np.array(labels))
        self._fitted = True
        return self

    def predict_shot(self, row: dict[str, Any]) -> ShotXGPrediction:
        if self._model is not None:
            probability = float(self._model.predict_proba([self._features(row)])[0][1])
            source = "logistic_regression"
        else:
            probability = self._heuristic(row)
            source = "heuristic_fallback"
        return ShotXGPrediction(
            event_id=str(row.get("event_id", "")),
            xg=round(clamp_probability(probability), 6),
            model_name=f"{self.model_name}:{source}",
            explanation_factors={
                "distance_to_goal": float(row.get("distance_to_goal", 0.0)),
                "angle_to_goal": float(row.get("angle_to_goal", 0.0)),
                "header": self._is_header(row),
                "under_pressure": bool(row.get("under_pressure", False)),
                "shot_type": str(row.get("shot_type", "Unknown")),
            },
        )

    def predict_many(self, rows: list[dict[str, Any]]) -> list[ShotXGPrediction]:
        return [self.predict_shot(row) for row in rows]

    @staticmethod
    def _features(row: dict[str, Any]) -> list[float]:
        return [
            float(row.get("distance_to_goal", 0.0)),
            float(row.get("angle_to_goal", 0.0)),
            1.0 if ShotXGModel._is_header(row) else 0.0,
            1.0 if bool(row.get("under_pressure", False)) else 0.0,
            1.0 if str(row.get("shot_type", "")).lower() == "penalty" else 0.0,
        ]

    @staticmethod
    def _heuristic(row: dict[str, Any]) -> float:
        distance = float(row.get("distance_to_goal", 30.0))
        angle = float(row.get("angle_to_goal", 0.2))
        logit = -2.5 - 0.085 * distance + 1.65 * angle
        if ShotXGModel._is_header(row):
            logit -= 0.45
        if bool(row.get("under_pressure", False)):
            logit -= 0.25
        if str(row.get("shot_type", "")).lower() == "penalty":
            logit = 1.1
        return 1.0 / (1.0 + math.exp(-logit))

    @staticmethod
    def _is_header(row: dict[str, Any]) -> bool:
        return str(row.get("body_part", "")).lower() == "head"
