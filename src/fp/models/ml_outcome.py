"""Leakage-safe tabular ML outcome model for 1X2 probabilities."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean
from typing import Iterable, Mapping

from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from fp.models.base import Prediction, normalize_probabilities


CLASSES_1X2 = ("HOME", "DRAW", "AWAY")


def outcome_1x2(row: Mapping[str, object]) -> str:
    home = float(row["home_goals"])
    away = float(row["away_goals"])
    if home > away:
        return "HOME"
    if home < away:
        return "AWAY"
    return "DRAW"


@dataclass(frozen=True)
class FeatureVector:
    values: list[float]
    names: list[str]


class MLOutcomeModel:
    model_name = "ml_outcome"
    model_version = "0.1.0"

    def __init__(self) -> None:
        self.pipeline: Pipeline | None = None
        self.classes_: list[str] = list(CLASSES_1X2)
        self.fallback_probabilities: dict[str, float] = {key: 1 / 3 for key in CLASSES_1X2}
        self.team_history: dict[str, list[dict[str, float]]] = {}
        self.feature_names: list[str] = [
            "home_recent_goal_rate",
            "away_recent_goal_rate",
            "home_recent_concede_rate",
            "away_recent_concede_rate",
            "home_points_rate",
            "away_points_rate",
            "home_advantage",
        ]

    def fit(self, rows: Iterable[Mapping[str, object]]) -> "MLOutcomeModel":
        data = sorted(list(rows), key=self._sort_key)
        labels = [outcome_1x2(row) for row in data]
        self.fallback_probabilities = self._frequency_probabilities(labels)
        self.team_history = {}
        feature_rows: list[list[float]] = []
        for row in data:
            feature_rows.append(self._features_from_history(row, self.team_history).values)
            self._append_history(row)
        if len(data) < 9 or len(set(labels)) < 2:
            self.pipeline = None
            return self
        self.pipeline = Pipeline(
            [
                ("scaler", StandardScaler()),
                (
                    "classifier",
                    LogisticRegression(max_iter=300, random_state=11),
                ),
            ]
        )
        self.pipeline.fit(feature_rows, labels)
        classifier = self.pipeline.named_steps["classifier"]
        self.classes_ = [str(value) for value in classifier.classes_]
        return self

    def predict_1x2(self, row: Mapping[str, object]) -> Prediction:
        if self.pipeline is None:
            probabilities = dict(self.fallback_probabilities)
        else:
            raw = self.pipeline.predict_proba([self._features(row).values])[0]
            probabilities = {key: 0.0 for key in CLASSES_1X2}
            for label, probability in zip(self.classes_, raw, strict=True):
                probabilities[label] = float(probability)
        return Prediction("1X2", normalize_probabilities(probabilities), self.model_name, self.model_version)

    def _features(self, row: Mapping[str, object]) -> FeatureVector:
        return self._features_from_history(row, self.team_history)

    def _features_from_history(
        self, row: Mapping[str, object], history: dict[str, list[dict[str, float]]]
    ) -> FeatureVector:
        home_team = str(row.get("home_team_id", row.get("home_team", "")))
        away_team = str(row.get("away_team_id", row.get("away_team", "")))
        home = self._team_summary(history.get(home_team, []))
        away = self._team_summary(history.get(away_team, []))
        values = [
            home["goals_for"],
            away["goals_for"],
            home["goals_against"],
            away["goals_against"],
            home["points"],
            away["points"],
            1.0,
        ]
        return FeatureVector(values, self.feature_names)

    def _append_history(self, row: Mapping[str, object]) -> None:
        if row.get("home_goals") is None or row.get("away_goals") is None:
            return
        home = str(row.get("home_team_id", row.get("home_team", "")))
        away = str(row.get("away_team_id", row.get("away_team", "")))
        home_goals = float(row["home_goals"])
        away_goals = float(row["away_goals"])
        home_points = 3.0 if home_goals > away_goals else 1.0 if home_goals == away_goals else 0.0
        away_points = 3.0 if away_goals > home_goals else 1.0 if home_goals == away_goals else 0.0
        self.team_history.setdefault(home, []).append(
            {"goals_for": home_goals, "goals_against": away_goals, "points": home_points}
        )
        self.team_history.setdefault(away, []).append(
            {"goals_for": away_goals, "goals_against": home_goals, "points": away_points}
        )

    @staticmethod
    def _team_summary(rows: list[dict[str, float]], window: int = 5) -> dict[str, float]:
        recent = rows[-window:]
        if not recent:
            return {"goals_for": 1.25, "goals_against": 1.25, "points": 1.2}
        return {
            "goals_for": mean(row["goals_for"] for row in recent),
            "goals_against": mean(row["goals_against"] for row in recent),
            "points": mean(row["points"] for row in recent),
        }

    @staticmethod
    def _sort_key(row: Mapping[str, object]) -> str:
        return str(row.get("kickoff_utc", row.get("date", "")))

    @staticmethod
    def _frequency_probabilities(labels: list[str]) -> dict[str, float]:
        counts = {key: 1.0 for key in CLASSES_1X2}
        for label in labels:
            counts[label] += 1.0
        return normalize_probabilities(counts)
