"""Poisson expected-goals baseline for football markets."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import exp, factorial
from typing import Iterable, Mapping

from fp.models.base import Prediction, normalize_probabilities


def _value(row: Mapping[str, object], *names: str, default: object = None) -> object:
    for name in names:
        if name in row:
            return row[name]
    return default


def _poisson_pmf(lam: float, goals: int) -> float:
    if lam < 0:
        raise ValueError("Expected goals must be non-negative")
    return exp(-lam) * (lam**goals) / factorial(goals)


@dataclass(frozen=True)
class PoissonPrediction:
    home_team_id: str
    away_team_id: str
    expected_home_goals: float
    expected_away_goals: float
    score_matrix: dict[tuple[int, int], float]
    markets: dict[str, Prediction]

    @property
    def home_expected_goals(self) -> float:
        return self.expected_home_goals

    @property
    def away_expected_goals(self) -> float:
        return self.expected_away_goals

    @property
    def probabilities(self) -> dict[str, float]:
        flat: dict[str, float] = {}
        for prediction in self.markets.values():
            flat.update(prediction.probabilities)
        return flat

    @property
    def most_likely_scorelines(self) -> list[tuple[int, int, float]]:
        ordered = sorted(self.score_matrix.items(), key=lambda item: item[1], reverse=True)
        return [(home, away, probability) for (home, away), probability in ordered[:5]]


class PoissonGoalModel:
    """Explainable Poisson baseline using historical home/away goals only."""

    model_name = "poisson"
    model_version = "0.1.0"

    def __init__(self, max_goals: int = 10, shrinkage_matches: float = 6.0) -> None:
        if max_goals < 3:
            raise ValueError("max_goals must be at least 3")
        self.max_goals = max_goals
        self.shrinkage_matches = float(shrinkage_matches)
        self._fitted = False
        self.global_home_goals = 1.35
        self.global_away_goals = 1.10
        self.team_attack_home: dict[str, float] = {}
        self.team_attack_away: dict[str, float] = {}
        self.team_defense_home: dict[str, float] = {}
        self.team_defense_away: dict[str, float] = {}

    def fit(self, matches: Iterable[Mapping[str, object]]) -> "PoissonGoalModel":
        rows = list(matches)
        completed = [row for row in rows if _value(row, "home_goals") is not None and _value(row, "away_goals") is not None]
        if not completed:
            self._fitted = True
            return self

        total_home = sum(float(_value(row, "home_goals")) for row in completed)
        total_away = sum(float(_value(row, "away_goals")) for row in completed)
        match_count = len(completed)
        self.global_home_goals = max(0.05, total_home / match_count)
        self.global_away_goals = max(0.05, total_away / match_count)

        home_for: dict[str, list[float]] = {}
        home_against: dict[str, list[float]] = {}
        away_for: dict[str, list[float]] = {}
        away_against: dict[str, list[float]] = {}
        for row in completed:
            home = str(_value(row, "home_team_id", "home_team"))
            away = str(_value(row, "away_team_id", "away_team"))
            hg = float(_value(row, "home_goals"))
            ag = float(_value(row, "away_goals"))
            home_for.setdefault(home, []).append(hg)
            home_against.setdefault(home, []).append(ag)
            away_for.setdefault(away, []).append(ag)
            away_against.setdefault(away, []).append(hg)

        self.team_attack_home = self._rates(home_for, self.global_home_goals)
        self.team_attack_away = self._rates(away_for, self.global_away_goals)
        self.team_defense_home = self._rates(home_against, self.global_away_goals)
        self.team_defense_away = self._rates(away_against, self.global_home_goals)
        self._fitted = True
        return self

    def predict_match(
        self, home_team_id: str, away_team_id: str, kickoff_utc: datetime | str | None = None
    ) -> PoissonPrediction:
        if not self._fitted:
            self.fit([])

        home_xg = self.expected_goals(home_team_id, away_team_id, side="home")
        away_xg = self.expected_goals(home_team_id, away_team_id, side="away")
        matrix = self.scoreline_matrix(home_xg, away_xg)
        markets = {
            "1X2": Prediction("1X2", self.market_1x2(matrix), self.model_name, self.model_version),
            "OU_2_5": Prediction("OU_2_5", self.market_over_under_25(matrix), self.model_name, self.model_version),
            "BTTS": Prediction("BTTS", self.market_btts(matrix), self.model_name, self.model_version),
        }
        return PoissonPrediction(
            home_team_id=str(home_team_id),
            away_team_id=str(away_team_id),
            expected_home_goals=home_xg,
            expected_away_goals=away_xg,
            score_matrix=matrix,
            markets=markets,
        )

    def expected_goals(self, home_team_id: str, away_team_id: str, side: str) -> float:
        home = str(home_team_id)
        away = str(away_team_id)
        if side == "home":
            attack = self.team_attack_home.get(home, 1.0)
            defense_allowed = self.team_defense_away.get(away, 1.0)
            return max(0.05, self.global_home_goals * attack * defense_allowed)
        if side == "away":
            attack = self.team_attack_away.get(away, 1.0)
            defense_allowed = self.team_defense_home.get(home, 1.0)
            return max(0.05, self.global_away_goals * attack * defense_allowed)
        raise ValueError("side must be 'home' or 'away'")

    def scoreline_matrix(self, home_xg: float, away_xg: float) -> dict[tuple[int, int], float]:
        matrix: dict[tuple[int, int], float] = {}
        for home_goals in range(self.max_goals + 1):
            hp = _poisson_pmf(home_xg, home_goals)
            for away_goals in range(self.max_goals + 1):
                matrix[(home_goals, away_goals)] = hp * _poisson_pmf(away_xg, away_goals)
        total = sum(matrix.values())
        return {score: probability / total for score, probability in matrix.items()}

    @staticmethod
    def market_1x2(score_matrix: Mapping[tuple[int, int], float]) -> dict[str, float]:
        return normalize_probabilities(
            {
                "HOME": sum(p for (home, away), p in score_matrix.items() if home > away),
                "DRAW": sum(p for (home, away), p in score_matrix.items() if home == away),
                "AWAY": sum(p for (home, away), p in score_matrix.items() if home < away),
            }
        )

    @staticmethod
    def market_over_under_25(score_matrix: Mapping[tuple[int, int], float]) -> dict[str, float]:
        return normalize_probabilities(
            {
                "OVER_2_5": sum(p for (home, away), p in score_matrix.items() if home + away > 2.5),
                "UNDER_2_5": sum(p for (home, away), p in score_matrix.items() if home + away < 2.5),
            }
        )

    @staticmethod
    def market_btts(score_matrix: Mapping[tuple[int, int], float]) -> dict[str, float]:
        yes = sum(p for (home, away), p in score_matrix.items() if home > 0 and away > 0)
        return normalize_probabilities({"YES": yes, "NO": 1.0 - yes})

    def _rates(self, samples: Mapping[str, list[float]], global_average: float) -> dict[str, float]:
        rates: dict[str, float] = {}
        for team, values in samples.items():
            sample_count = len(values)
            observed = sum(values) / sample_count
            shrunk = (
                observed * sample_count + global_average * self.shrinkage_matches
            ) / (sample_count + self.shrinkage_matches)
            rates[team] = max(0.1, shrunk / global_average)
        return rates
