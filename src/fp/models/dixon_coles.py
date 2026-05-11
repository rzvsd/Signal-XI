"""Dixon-Coles-style low-score correction on top of the Poisson baseline."""

from __future__ import annotations

from typing import Iterable, Mapping

from fp.models.base import Prediction
from fp.models.poisson import PoissonGoalModel, PoissonPrediction


class DixonColesGoalModel(PoissonGoalModel):
    """Lightweight offline MVP Dixon-Coles approximation.

    This is intentionally conservative: it reuses the fitted Poisson expected-goal
    machinery, then applies a small low-score correction before re-normalizing.
    A later phase can replace this with full maximum-likelihood Dixon-Coles.
    """

    model_name = "dixon_coles"
    model_version = "0.1.0"

    def __init__(self, max_goals: int = 10, shrinkage_matches: float = 6.0, low_score_rho: float = 0.08) -> None:
        super().__init__(max_goals=max_goals, shrinkage_matches=shrinkage_matches)
        self.low_score_rho = low_score_rho

    def fit(self, matches: Iterable[Mapping[str, object]]) -> "DixonColesGoalModel":
        super().fit(matches)
        return self

    def predict_match(self, home_team_id: str, away_team_id: str, kickoff_utc=None) -> PoissonPrediction:
        base = super().predict_match(home_team_id, away_team_id, kickoff_utc)
        corrected = {}
        for score, probability in base.score_matrix.items():
            home, away = score
            factor = 1.0
            if (home, away) == (0, 0):
                factor += self.low_score_rho
            elif (home, away) in {(1, 0), (0, 1), (1, 1)}:
                factor += self.low_score_rho / 2
            corrected[score] = probability * factor
        total = sum(corrected.values())
        corrected = {score: probability / total for score, probability in corrected.items()}
        markets = {
            "1X2": Prediction("1X2", self.market_1x2(corrected), self.model_name, self.model_version),
            "OU_2_5": Prediction("OU_2_5", self.market_over_under_25(corrected), self.model_name, self.model_version),
            "BTTS": Prediction("BTTS", self.market_btts(corrected), self.model_name, self.model_version),
        }
        return PoissonPrediction(
            home_team_id=str(home_team_id),
            away_team_id=str(away_team_id),
            expected_home_goals=base.expected_home_goals,
            expected_away_goals=base.expected_away_goals,
            score_matrix=corrected,
            markets=markets,
        )
