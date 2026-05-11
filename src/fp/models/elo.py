"""Internal Elo engine and 1X2 probability adapter."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Mapping

from fp.models.base import Prediction, normalize_probabilities


def _value(row: Mapping[str, object], *names: str, default: object = None) -> object:
    for name in names:
        if name in row:
            return row[name]
    return default


@dataclass(frozen=True)
class EloMatchRating:
    home_team_id: str
    away_team_id: str
    pre_home_elo: float
    pre_away_elo: float
    expected_home_score: float
    post_home_elo: float
    post_away_elo: float


class EloEngine:
    model_name = "elo"
    model_version = "0.1.0"

    def __init__(
        self,
        default_rating: float = 1500.0,
        k_factor: float = 20.0,
        home_advantage: float = 60.0,
        default_draw_rate: float = 0.27,
    ) -> None:
        self.default_rating = float(default_rating)
        self.k_factor = float(k_factor)
        self.home_advantage = float(home_advantage)
        self.default_draw_rate = float(default_draw_rate)
        self.ratings: dict[str, float] = {}
        self.history: list[EloMatchRating] = []
        self.observed_draw_rate = self.default_draw_rate

    def fit(self, matches: Iterable[Mapping[str, object]]) -> "EloEngine":
        self.ratings = {}
        self.history = []
        rows = sorted(list(matches), key=self._sort_key)
        draws = 0
        completed = 0
        for row in rows:
            if _value(row, "home_goals") is None or _value(row, "away_goals") is None:
                continue
            rating = self.update_match(row)
            self.history.append(rating)
            completed += 1
            if float(_value(row, "home_goals")) == float(_value(row, "away_goals")):
                draws += 1
        if completed:
            self.observed_draw_rate = draws / completed
        return self

    def update_match(self, row: Mapping[str, object]) -> EloMatchRating:
        home = str(_value(row, "home_team_id", "home_team"))
        away = str(_value(row, "away_team_id", "away_team"))
        home_goals = float(_value(row, "home_goals"))
        away_goals = float(_value(row, "away_goals"))
        pre_home = self.rating(home)
        pre_away = self.rating(away)
        expected_home = self.expected_score(pre_home, pre_away)
        actual_home = 1.0 if home_goals > away_goals else 0.5 if home_goals == away_goals else 0.0
        movement = self.k_factor * (actual_home - expected_home)
        post_home = pre_home + movement
        post_away = pre_away - movement
        self.ratings[home] = post_home
        self.ratings[away] = post_away
        return EloMatchRating(home, away, pre_home, pre_away, expected_home, post_home, post_away)

    def update(
        self,
        home_team_id: str,
        away_team_id: str,
        home_goals: int | float,
        away_goals: int | float,
    ) -> EloMatchRating:
        return self.update_match(
            {
                "home_team_id": home_team_id,
                "away_team_id": away_team_id,
                "home_goals": home_goals,
                "away_goals": away_goals,
            }
        )

    def rating(self, team_id: str) -> float:
        return self.ratings.get(str(team_id), self.default_rating)

    def expected_score(self, home_elo: float, away_elo: float) -> float:
        diff = (float(home_elo) + self.home_advantage) - float(away_elo)
        return 1.0 / (1.0 + 10.0 ** (-diff / 400.0))

    def predict_1x2(
        self,
        home_team_id: str,
        away_team_id: str,
        league_draw_rate: float | None = None,
    ) -> Prediction:
        home_rating = self.rating(home_team_id)
        away_rating = self.rating(away_team_id)
        expected_home_score = self.expected_score(home_rating, away_rating)
        closeness = 1.0 - min(1.0, abs((home_rating + self.home_advantage) - away_rating) / 500.0)
        draw_base = self.observed_draw_rate if league_draw_rate is None else float(league_draw_rate)
        draw = max(0.08, min(0.36, draw_base * (0.75 + 0.5 * closeness)))
        home_non_draw = expected_home_score * (1.0 - draw)
        away_non_draw = (1.0 - expected_home_score) * (1.0 - draw)
        return Prediction(
            "1X2",
            normalize_probabilities({"HOME": home_non_draw, "DRAW": draw, "AWAY": away_non_draw}),
            self.model_name,
            self.model_version,
            metadata={"home_elo": home_rating, "away_elo": away_rating, "home_advantage": self.home_advantage},
        )

    @staticmethod
    def _sort_key(row: Mapping[str, object]) -> tuple[str, str, str]:
        kickoff = _value(row, "kickoff_utc", "date", default="")
        if isinstance(kickoff, datetime):
            kickoff_key = kickoff.isoformat()
        else:
            kickoff_key = str(kickoff)
        return (
            kickoff_key,
            str(_value(row, "home_team_id", "home_team", default="")),
            str(_value(row, "away_team_id", "away_team", default="")),
        )
