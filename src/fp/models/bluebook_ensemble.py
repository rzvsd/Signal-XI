"""Bluebook-aligned market ensemble for production predictions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import exp, factorial
from statistics import mean, pstdev
from typing import Iterable, Mapping

from fp.models.base import normalize_probabilities
from fp.models.dixon_coles import DixonColesGoalModel
from fp.models.elo import EloEngine
from fp.models.ml_outcome import MLOutcomeModel
from fp.models.poisson import PoissonGoalModel, PoissonPrediction


MARKET_CLASSES = {
    "1X2": ("HOME", "DRAW", "AWAY"),
    "OU_2_5": ("OVER_2_5", "UNDER_2_5"),
    "BTTS": ("GG", "NG"),
}

DEFAULT_MARKET_WEIGHTS = {
    "1X2": {
        "poisson": 0.24,
        "dixon_coles": 0.20,
        "skellam": 0.06,
        "elo": 0.20,
        "davidson": 0.06,
        "dirichlet_result_rates": 0.06,
        "venue_split_form": 0.05,
        "rest_context": 0.03,
        "chance_balance": 0.04,
        "ml_outcome": 0.16,
        "league_personality": 0.08,
        "recent_form": 0.08,
        "style_matchup": 0.05,
        "xg": 0.03,
        "set_piece": 0.02,
    },
    "OU_2_5": {
        "poisson": 0.30,
        "dixon_coles": 0.25,
        "league_personality": 0.20,
        "style_matchup": 0.10,
        "xg": 0.10,
        "set_piece": 0.05,
    },
    "BTTS": {
        "poisson": 0.30,
        "dixon_coles": 0.25,
        "league_personality": 0.20,
        "style_matchup": 0.10,
        "xg": 0.10,
        "set_piece": 0.05,
    },
}


@dataclass(frozen=True)
class EnsembleChannel:
    name: str
    status: str
    configured_weight: float
    probabilities: dict[str, float] | None = None
    reason: str | None = None
    metadata: dict[str, float | int | str | None] | None = None

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "status": self.status,
            "configured_weight": self.configured_weight,
            "probabilities": self.probabilities,
            "reason": self.reason,
            "metadata": self.metadata or {},
        }


@dataclass(frozen=True)
class MarketEnsembleResult:
    market: str
    probabilities: dict[str, float]
    model_weights_used: dict[str, float]
    channels: dict[str, EnsembleChannel]
    disagreement: float
    excluded_models: dict[str, str]

    def as_dict(self) -> dict:
        return {
            "market": self.market,
            "probabilities": self.probabilities,
            "model_weights_used": self.model_weights_used,
            "channels": {name: channel.as_dict() for name, channel in self.channels.items()},
            "disagreement": self.disagreement,
            "excluded_models": self.excluded_models,
        }


@dataclass(frozen=True)
class BluebookPredictionResult:
    markets: dict[str, MarketEnsembleResult]
    poisson_prediction: PoissonPrediction
    dixon_coles_prediction: PoissonPrediction
    notes: list[str]

    def as_dict(self) -> dict:
        return {
            "markets": {market: result.as_dict() for market, result in self.markets.items()},
            "notes": self.notes,
        }


class BluebookMarketEnsemble:
    """Fits every bluebook channel and blends available outputs per market."""

    def __init__(self, weights: Mapping[str, Mapping[str, float]] | None = None) -> None:
        self.weights = {market: dict(model_weights) for market, model_weights in DEFAULT_MARKET_WEIGHTS.items()}
        if weights:
            for market, model_weights in weights.items():
                self.weights[market] = dict(model_weights)
        self.training_rows: list[Mapping[str, object]] = []
        self.poisson = PoissonGoalModel()
        self.dixon_coles = DixonColesGoalModel()
        self.elo = EloEngine()
        self.ml = MLOutcomeModel()

    def fit(self, rows: Iterable[Mapping[str, object]]) -> "BluebookMarketEnsemble":
        self.training_rows = list(rows)
        self.poisson.fit(self.training_rows)
        self.dixon_coles.fit(self.training_rows)
        self.elo.fit(self.training_rows)
        self.ml.fit(self.training_rows)
        return self

    def predict(self, match: Mapping[str, object]) -> BluebookPredictionResult:
        home = str(match["home_team_id"])
        away = str(match["away_team_id"])
        poisson_prediction = self.poisson.predict_match(home, away, match.get("kickoff_utc"))
        dixon_coles_prediction = self.dixon_coles.predict_match(home, away, match.get("kickoff_utc"))
        notes = [
            "Production prediction follows the bluebook ensemble contract.",
            "Unavailable channels are excluded from the blend and reported with explicit reasons.",
        ]
        markets = {
            market: self._predict_market(market, match, poisson_prediction, dixon_coles_prediction)
            for market in MARKET_CLASSES
        }
        return BluebookPredictionResult(markets, poisson_prediction, dixon_coles_prediction, notes)

    def _predict_market(
        self,
        market: str,
        match: Mapping[str, object],
        poisson_prediction: PoissonPrediction,
        dixon_coles_prediction: PoissonPrediction,
    ) -> MarketEnsembleResult:
        configured = self.weights[market]
        channels: dict[str, EnsembleChannel] = {
            name: EnsembleChannel(name, "UNAVAILABLE", weight, reason="channel not evaluated")
            for name, weight in configured.items()
        }
        channels["poisson"] = EnsembleChannel(
            "poisson",
            "READY",
            configured["poisson"],
            _market_probabilities(poisson_prediction, market),
            metadata={
                "home_expected_goals": poisson_prediction.expected_home_goals,
                "away_expected_goals": poisson_prediction.expected_away_goals,
            },
        )
        channels["dixon_coles"] = EnsembleChannel(
            "dixon_coles",
            "READY",
            configured["dixon_coles"],
            _market_probabilities(dixon_coles_prediction, market),
            metadata={
                "low_score_corrected": "true",
                "home_expected_goals": dixon_coles_prediction.expected_home_goals,
                "away_expected_goals": dixon_coles_prediction.expected_away_goals,
            },
        )
        if market == "1X2":
            channels["skellam"] = EnsembleChannel(
                "skellam",
                "READY",
                configured.get("skellam", 0.0),
                _skellam_1x2(
                    poisson_prediction.expected_home_goals,
                    poisson_prediction.expected_away_goals,
                    self.poisson.max_goals,
                ),
                reason="goal-difference distribution derived from Poisson means",
                metadata={
                    "home_expected_goals": poisson_prediction.expected_home_goals,
                    "away_expected_goals": poisson_prediction.expected_away_goals,
                    "max_margin": self.poisson.max_goals,
                },
            )
        if market == "1X2":
            channels["elo"] = EnsembleChannel(
                "elo",
                "READY",
                configured["elo"],
                self.elo.predict_1x2(str(match["home_team_id"]), str(match["away_team_id"])).probabilities,
            )
            channels["davidson"] = self._davidson_channel(match, configured)
            channels["dirichlet_result_rates"] = self._dirichlet_result_rates_channel(match, configured)
            channels["venue_split_form"] = self._venue_split_form_channel(match, configured)
            channels["rest_context"] = self._rest_context_channel(match, configured)
            channels["chance_balance"] = self._chance_balance_channel(match, configured)
            channels["ml_outcome"] = EnsembleChannel(
                "ml_outcome",
                "READY",
                configured["ml_outcome"],
                self.ml.predict_1x2(match).probabilities,
            )
            channels["recent_form"] = self._recent_form_channel(match, configured)
        channels["league_personality"] = self._league_personality_channel(market, match, configured)
        channels["style_matchup"] = self._style_matchup_channel(market, match, configured)
        if "xg" in configured:
            channels["xg"] = self._xg_channel(market, match, configured)
        if "set_piece" in configured:
            channels["set_piece"] = self._set_piece_channel(market, match, configured)
        return self._blend_market(market, channels)

    def _league_personality_channel(
        self, market: str, match: Mapping[str, object], configured: Mapping[str, float]
    ) -> EnsembleChannel:
        rows = _league_rows(self.training_rows, str(match.get("competition_id") or ""))
        if len(rows) < 8:
            return EnsembleChannel(
                "league_personality",
                "UNAVAILABLE",
                configured.get("league_personality", 0.0),
                reason="not enough prior league matches for league personality",
                metadata={"sample_size": len(rows)},
            )
        home_wins = sum(1 for row in rows if float(row["home_goals"]) > float(row["away_goals"]))
        draws = sum(1 for row in rows if float(row["home_goals"]) == float(row["away_goals"]))
        away_wins = len(rows) - home_wins - draws
        over = sum(1 for row in rows if float(row["home_goals"]) + float(row["away_goals"]) > 2.5)
        btts = sum(1 for row in rows if float(row["home_goals"]) > 0 and float(row["away_goals"]) > 0)
        metadata = {"sample_size": len(rows)}
        if market == "1X2":
            probabilities = normalize_probabilities(
                {"HOME": home_wins + 1.0, "DRAW": draws + 1.0, "AWAY": away_wins + 1.0}
            )
        elif market == "OU_2_5":
            probabilities = normalize_probabilities(
                {"OVER_2_5": over + 1.0, "UNDER_2_5": len(rows) - over + 1.0}
            )
        else:
            probabilities = normalize_probabilities({"GG": btts + 1.0, "NG": len(rows) - btts + 1.0})
        return EnsembleChannel(
            "league_personality",
            "READY",
            configured.get("league_personality", 0.0),
            probabilities,
            metadata=metadata,
        )

    def _recent_form_channel(self, match: Mapping[str, object], configured: Mapping[str, float]) -> EnsembleChannel:
        home = _recent_form_profile(self.training_rows, str(match["home_team_id"]), self.elo)
        away = _recent_form_profile(self.training_rows, str(match["away_team_id"]), self.elo)
        sample_size = min(home["sample_size"], away["sample_size"])
        if sample_size < 3:
            return EnsembleChannel(
                "recent_form",
                "UNAVAILABLE",
                configured.get("recent_form", 0.0),
                reason="not enough recent matches for both teams",
                metadata={"home_sample_size": home["sample_size"], "away_sample_size": away["sample_size"]},
            )
        home_score = home["score"] + 0.04
        away_score = away["score"]
        draw = 0.70 + max(0.0, 0.55 - abs(home_score - away_score))
        probabilities = normalize_probabilities(
            {
                "HOME": max(0.05, 1.0 + home_score),
                "DRAW": max(0.05, draw),
                "AWAY": max(0.05, 1.0 + away_score),
            }
        )
        return EnsembleChannel(
            "recent_form",
            "READY",
            configured.get("recent_form", 0.0),
            probabilities,
            reason="recent form adjusted for opponent strength",
            metadata={
                "home_recent_points_per_match": home["points_per_match"],
                "away_recent_points_per_match": away["points_per_match"],
                "home_recent_goal_diff": home["goal_diff"],
                "away_recent_goal_diff": away["goal_diff"],
                "home_opponent_rating": home["opponent_rating"],
                "away_opponent_rating": away["opponent_rating"],
                "home_sample_size": home["sample_size"],
                "away_sample_size": away["sample_size"],
            },
        )

    def _davidson_channel(self, match: Mapping[str, object], configured: Mapping[str, float]) -> EnsembleChannel:
        home = str(match["home_team_id"])
        away = str(match["away_team_id"])
        home_rating = self.elo.rating(home) + self.elo.home_advantage
        away_rating = self.elo.rating(away)
        home_strength = 10.0 ** ((home_rating - self.elo.default_rating) / 400.0)
        away_strength = 10.0 ** ((away_rating - self.elo.default_rating) / 400.0)
        draw_rate = max(0.08, min(0.36, self.elo.observed_draw_rate))
        draw_parameter = max(0.05, min(1.20, (2.0 * draw_rate) / max(0.01, 1.0 - draw_rate)))
        draw_strength = draw_parameter * (home_strength * away_strength) ** 0.5
        probabilities = normalize_probabilities(
            {
                "HOME": home_strength,
                "DRAW": draw_strength,
                "AWAY": away_strength,
            }
        )
        return EnsembleChannel(
            "davidson",
            "READY",
            configured.get("davidson", 0.0),
            probabilities,
            reason="Bradley-Terry-Davidson paired-comparison model with explicit draw mass",
            metadata={
                "home_rating_with_advantage": home_rating,
                "away_rating": away_rating,
                "observed_draw_rate": self.elo.observed_draw_rate,
                "draw_parameter": draw_parameter,
            },
        )

    def _dirichlet_result_rates_channel(
        self, match: Mapping[str, object], configured: Mapping[str, float]
    ) -> EnsembleChannel:
        rows = _league_rows(self.training_rows, str(match.get("competition_id") or ""))
        if len(rows) < 12:
            return EnsembleChannel(
                "dirichlet_result_rates",
                "UNAVAILABLE",
                configured.get("dirichlet_result_rates", 0.0),
                reason="not enough prior league matches for result-rate smoothing",
                metadata={"sample_size": len(rows)},
            )
        home = str(match["home_team_id"])
        away = str(match["away_team_id"])
        league = _side_result_counts(rows)
        home_side = _team_side_result_counts(rows, home, side="home")
        away_side = _team_side_result_counts(rows, away, side="away")
        prior_strength = 5.0
        home_score = (
            home_side["wins"]
            + away_side["losses"]
            + prior_strength * league["home_rate"]
            + 1.0
        )
        draw_score = (
            home_side["draws"]
            + away_side["draws"]
            + prior_strength * league["draw_rate"]
            + 1.0
        )
        away_score = (
            home_side["losses"]
            + away_side["wins"]
            + prior_strength * league["away_rate"]
            + 1.0
        )
        probabilities = normalize_probabilities({"HOME": home_score, "DRAW": draw_score, "AWAY": away_score})
        return EnsembleChannel(
            "dirichlet_result_rates",
            "READY",
            configured.get("dirichlet_result_rates", 0.0),
            probabilities,
            reason="Dirichlet-smoothed home/away result-rate model",
            metadata={
                "league_sample_size": len(rows),
                "home_home_sample_size": home_side["sample_size"],
                "away_away_sample_size": away_side["sample_size"],
                "league_home_rate": league["home_rate"],
                "league_draw_rate": league["draw_rate"],
                "league_away_rate": league["away_rate"],
            },
        )

    def _venue_split_form_channel(
        self, match: Mapping[str, object], configured: Mapping[str, float]
    ) -> EnsembleChannel:
        home_rows = _venue_result_rows(self.training_rows, str(match["home_team_id"]), side="home")
        away_rows = _venue_result_rows(self.training_rows, str(match["away_team_id"]), side="away")
        if len(home_rows) < 3 or len(away_rows) < 3:
            return EnsembleChannel(
                "venue_split_form",
                "UNAVAILABLE",
                configured.get("venue_split_form", 0.0),
                reason="not enough recent home/away split matches",
                metadata={"home_home_sample_size": len(home_rows), "away_away_sample_size": len(away_rows)},
            )
        home_recent = home_rows[-6:]
        away_recent = away_rows[-6:]
        home_strength = 1.0 + mean(row["points"] for row in home_recent) / 3.0
        home_strength += mean(row["goal_diff"] for row in home_recent) / 4.0
        away_strength = 1.0 + mean(row["points"] for row in away_recent) / 3.0
        away_strength += mean(row["goal_diff"] for row in away_recent) / 4.0
        draw = 0.72 + max(0.0, 0.55 - abs(home_strength - away_strength))
        probabilities = normalize_probabilities(
            {
                "HOME": max(0.05, home_strength + 0.04),
                "DRAW": max(0.05, draw),
                "AWAY": max(0.05, away_strength),
            }
        )
        return EnsembleChannel(
            "venue_split_form",
            "READY",
            configured.get("venue_split_form", 0.0),
            probabilities,
            reason="rolling home-at-home versus away-away venue form",
            metadata={
                "home_home_sample_size": len(home_rows),
                "away_away_sample_size": len(away_rows),
                "home_recent_points": mean(row["points"] for row in home_recent),
                "away_recent_points": mean(row["points"] for row in away_recent),
                "home_recent_goal_diff": mean(row["goal_diff"] for row in home_recent),
                "away_recent_goal_diff": mean(row["goal_diff"] for row in away_recent),
            },
        )

    def _rest_context_channel(
        self, match: Mapping[str, object], configured: Mapping[str, float]
    ) -> EnsembleChannel:
        kickoff = _parse_kickoff(match.get("kickoff_utc") or match.get("date"))
        if kickoff is None:
            return EnsembleChannel(
                "rest_context",
                "UNAVAILABLE",
                configured.get("rest_context", 0.0),
                reason="kickoff timestamp unavailable for rest context",
            )
        home_last = _last_team_kickoff_before(self.training_rows, str(match["home_team_id"]), kickoff)
        away_last = _last_team_kickoff_before(self.training_rows, str(match["away_team_id"]), kickoff)
        if home_last is None or away_last is None:
            return EnsembleChannel(
                "rest_context",
                "UNAVAILABLE",
                configured.get("rest_context", 0.0),
                reason="not enough prior appearances for rest context",
                metadata={"home_has_prior": home_last is not None, "away_has_prior": away_last is not None},
            )
        home_rest = max(0.0, (kickoff - home_last).total_seconds() / 86400.0)
        away_rest = max(0.0, (kickoff - away_last).total_seconds() / 86400.0)
        rest_edge = max(-5.0, min(5.0, home_rest - away_rest))
        adjustment = max(-0.18, min(0.18, rest_edge * 0.025))
        home_score = 1.04 + adjustment - (0.08 if home_rest < 4 else 0.0)
        away_score = 1.00 - adjustment - (0.08 if away_rest < 4 else 0.0)
        draw = max(0.10, min(0.34, self.elo.observed_draw_rate * (1.0 + 0.18 if home_rest < 4 and away_rest < 4 else 1.0)))
        probabilities = normalize_probabilities(
            {"HOME": max(0.05, home_score), "DRAW": draw, "AWAY": max(0.05, away_score)}
        )
        return EnsembleChannel(
            "rest_context",
            "READY_PROXY",
            configured.get("rest_context", 0.0),
            probabilities,
            reason="weak rest-day context from prior league appearances only",
            metadata={"home_rest_days": home_rest, "away_rest_days": away_rest, "rest_edge": rest_edge},
        )

    def _chance_balance_channel(
        self, match: Mapping[str, object], configured: Mapping[str, float]
    ) -> EnsembleChannel:
        rows = [row for row in self.training_rows if _has_chance_volume(row)]
        home_rows = _team_chance_rows(rows, str(match["home_team_id"]))
        away_rows = _team_chance_rows(rows, str(match["away_team_id"]))
        if len(home_rows) < 3 or len(away_rows) < 3:
            return EnsembleChannel(
                "chance_balance",
                "UNAVAILABLE",
                configured.get("chance_balance", 0.0),
                reason="not enough prior shots/corners for chance balance",
                metadata={"home_chance_sample_size": len(home_rows), "away_chance_sample_size": len(away_rows)},
            )
        home_recent = home_rows[-6:]
        away_recent = away_rows[-6:]
        home_for = mean(row["chance_for"] for row in home_recent)
        away_against = mean(row["chance_against"] for row in away_recent)
        away_for = mean(row["chance_for"] for row in away_recent)
        home_against = mean(row["chance_against"] for row in home_recent)
        home_xg = max(0.20, min(3.50, (home_for + away_against) * 0.052))
        away_xg = max(0.20, min(3.50, (away_for + home_against) * 0.050))
        probabilities = self.poisson.market_1x2(self.poisson.scoreline_matrix(home_xg, away_xg))
        return EnsembleChannel(
            "chance_balance",
            "READY_PROXY",
            configured.get("chance_balance", 0.0),
            probabilities,
            reason="shot/corner chance-volume balance converted through Poisson 1X2",
            metadata={
                "home_chance_sample_size": len(home_rows),
                "away_chance_sample_size": len(away_rows),
                "home_chance_xg_proxy": home_xg,
                "away_chance_xg_proxy": away_xg,
            },
        )

    def _style_matchup_channel(
        self, market: str, match: Mapping[str, object], configured: Mapping[str, float]
    ) -> EnsembleChannel:
        home = _team_profile(self.training_rows, str(match["home_team_id"]))
        away = _team_profile(self.training_rows, str(match["away_team_id"]))
        sample_size = min(home["sample_size"], away["sample_size"])
        if sample_size < 3:
            return EnsembleChannel(
                "style_matchup",
                "UNAVAILABLE",
                configured.get("style_matchup", 0.0),
                reason="not enough prior team history for style matchup",
                metadata={"home_sample_size": home["sample_size"], "away_sample_size": away["sample_size"]},
            )
        if market == "1X2":
            home_strength = 1.0 + home["points_rate"] + home["goals_for"] - away["goals_against"]
            away_strength = 1.0 + away["points_rate"] + away["goals_for"] - home["goals_against"]
            draw = 0.75 + max(0.0, 1.0 - abs(home_strength - away_strength))
            probabilities = normalize_probabilities(
                {"HOME": max(0.05, home_strength), "DRAW": max(0.05, draw), "AWAY": max(0.05, away_strength)}
            )
        elif market == "OU_2_5":
            over_signal = (home["over_rate"] + away["over_rate"]) / 2
            probabilities = normalize_probabilities(
                {"OVER_2_5": max(0.05, over_signal), "UNDER_2_5": max(0.05, 1.0 - over_signal)}
            )
        else:
            gg_signal = (home["btts_rate"] + away["btts_rate"]) / 2
            probabilities = normalize_probabilities({"GG": max(0.05, gg_signal), "NG": max(0.05, 1.0 - gg_signal)})
        return EnsembleChannel(
            "style_matchup",
            "READY_PROXY",
            configured.get("style_matchup", 0.0),
            probabilities,
            reason="uses goal/form style proxy until richer event data is available",
            metadata={"home_sample_size": home["sample_size"], "away_sample_size": away["sample_size"]},
        )

    def _xg_channel(
        self, market: str, match: Mapping[str, object], configured: Mapping[str, float]
    ) -> EnsembleChannel:
        rows = [row for row in self.training_rows if _has_xg(row)]
        home_rows = _team_xg_rows(rows, str(match["home_team_id"]))
        away_rows = _team_xg_rows(rows, str(match["away_team_id"]))
        if len(home_rows) < 3 or len(away_rows) < 3:
            return EnsembleChannel(
                "xg",
                "UNAVAILABLE",
                configured.get("xg", 0.0),
                reason="team rolling xG is not available for both teams",
                metadata={"home_xg_sample_size": len(home_rows), "away_xg_sample_size": len(away_rows)},
            )
        home_xg = mean(row["xg_for"] for row in home_rows[-5:])
        away_xg = mean(row["xg_for"] for row in away_rows[-5:])
        uses_proxy = any(row.get("source") == "shot_volume_proxy" for row in [*home_rows[-5:], *away_rows[-5:]])
        score_matrix = self.poisson.scoreline_matrix(home_xg, away_xg)
        if market == "1X2":
            probabilities = self.poisson.market_1x2(score_matrix)
        elif market == "OU_2_5":
            probabilities = self.poisson.market_over_under_25(score_matrix)
        else:
            btts = self.poisson.market_btts(score_matrix)
            probabilities = {"GG": btts["YES"], "NG": btts["NO"]}
        return EnsembleChannel(
            "xg",
            "READY_PROXY" if uses_proxy else "READY",
            configured.get("xg", 0.0),
            probabilities,
            reason="uses shot/corner volume proxy until true shot-location xG feed is available"
            if uses_proxy
            else None,
            metadata={
                "home_rolling_xg": home_xg,
                "away_rolling_xg": away_xg,
                "home_xg_sample_size": len(home_rows),
                "away_xg_sample_size": len(away_rows),
            },
        )

    def _set_piece_channel(
        self, market: str, match: Mapping[str, object], configured: Mapping[str, float]
    ) -> EnsembleChannel:
        rows = [row for row in self.training_rows if _has_set_piece(row)]
        home_rows = _team_set_piece_rows(rows, str(match["home_team_id"]))
        away_rows = _team_set_piece_rows(rows, str(match["away_team_id"]))
        if len(home_rows) < 3 or len(away_rows) < 3:
            return EnsembleChannel(
                "set_piece",
                "UNAVAILABLE",
                configured.get("set_piece", 0.0),
                reason="set-piece data is not available for both teams",
                metadata={"home_set_piece_sample_size": len(home_rows), "away_set_piece_sample_size": len(away_rows)},
            )
        home_edge = mean(row["corners_for"] for row in home_rows[-5:]) - mean(
            row["corners_against"] for row in away_rows[-5:]
        )
        away_edge = mean(row["corners_for"] for row in away_rows[-5:]) - mean(
            row["corners_against"] for row in home_rows[-5:]
        )
        if market == "1X2":
            probabilities = normalize_probabilities(
                {"HOME": max(0.05, 1.0 + home_edge / 10), "DRAW": 0.70, "AWAY": max(0.05, 1.0 + away_edge / 10)}
            )
        elif market == "OU_2_5":
            pressure = max(0.05, min(0.95, 0.50 + (home_edge + away_edge) / 30))
            probabilities = {"OVER_2_5": pressure, "UNDER_2_5": 1.0 - pressure}
        else:
            pressure = max(0.05, min(0.95, 0.50 + (home_edge + away_edge) / 35))
            probabilities = {"GG": pressure, "NG": 1.0 - pressure}
        return EnsembleChannel(
            "set_piece",
            "READY",
            configured.get("set_piece", 0.0),
            probabilities,
            metadata={"home_set_piece_edge": home_edge, "away_set_piece_edge": away_edge},
        )

    @staticmethod
    def _blend_market(market: str, channels: Mapping[str, EnsembleChannel]) -> MarketEnsembleResult:
        classes = MARKET_CLASSES[market]
        eligible = {
            name: channel
            for name, channel in channels.items()
            if channel.probabilities is not None and channel.configured_weight > 0
        }
        excluded = {
            name: channel.reason or channel.status
            for name, channel in channels.items()
            if channel.probabilities is None or channel.configured_weight <= 0
        }
        weighted = {key: 0.0 for key in classes}
        weights_used = {name: channel.configured_weight for name, channel in eligible.items()}
        weight_total = sum(weights_used.values())
        if weight_total <= 0:
            probabilities = {key: 1.0 / len(classes) for key in classes}
            return MarketEnsembleResult(market, probabilities, {}, dict(channels), 0.0, excluded)
        for channel in eligible.values():
            normalized = normalize_probabilities(channel.probabilities or {})
            for key in classes:
                weighted[key] += normalized.get(key, 0.0) * channel.configured_weight
        probabilities = normalize_probabilities(weighted)
        return MarketEnsembleResult(
            market,
            probabilities,
            normalize_probabilities(weights_used),
            dict(channels),
            _disagreement([channel.probabilities or {} for channel in eligible.values()], classes),
            excluded,
        )


def _market_probabilities(prediction: PoissonPrediction, market: str) -> dict[str, float]:
    if market == "BTTS":
        probabilities = prediction.markets[market].probabilities
        return {"GG": probabilities["YES"], "NG": probabilities["NO"]}
    return prediction.markets[market].probabilities


def _skellam_1x2(home_xg: float, away_xg: float, max_margin: int = 10) -> dict[str, float]:
    home_goal_distribution = [_poisson_probability(home_xg, goals) for goals in range(max_margin + 1)]
    away_goal_distribution = [_poisson_probability(away_xg, goals) for goals in range(max_margin + 1)]
    home = 0.0
    draw = 0.0
    away = 0.0
    for home_goals, home_probability in enumerate(home_goal_distribution):
        for away_goals, away_probability in enumerate(away_goal_distribution):
            probability = home_probability * away_probability
            if home_goals > away_goals:
                home += probability
            elif home_goals < away_goals:
                away += probability
            else:
                draw += probability
    return normalize_probabilities({"HOME": home, "DRAW": draw, "AWAY": away})


def _poisson_probability(lam: float, goals: int) -> float:
    return exp(-max(0.0, lam)) * (max(0.0, lam) ** goals) / factorial(goals)


def _league_rows(rows: list[Mapping[str, object]], competition_id: str) -> list[Mapping[str, object]]:
    league = [row for row in rows if str(row.get("competition_id") or "") == competition_id]
    return league or rows


def _side_result_counts(rows: list[Mapping[str, object]]) -> dict[str, float | int]:
    home_wins = 0
    draws = 0
    away_wins = 0
    for row in rows:
        home_goals = float(row["home_goals"])
        away_goals = float(row["away_goals"])
        if home_goals > away_goals:
            home_wins += 1
        elif home_goals < away_goals:
            away_wins += 1
        else:
            draws += 1
    total = max(1, home_wins + draws + away_wins)
    return {
        "home_wins": home_wins,
        "draws": draws,
        "away_wins": away_wins,
        "home_rate": home_wins / total,
        "draw_rate": draws / total,
        "away_rate": away_wins / total,
        "sample_size": total,
    }


def _team_side_result_counts(
    rows: list[Mapping[str, object]],
    team_id: str,
    side: str,
) -> dict[str, float | int]:
    wins = 0
    draws = 0
    losses = 0
    for row in rows:
        home_goals = float(row["home_goals"])
        away_goals = float(row["away_goals"])
        if side == "home" and str(row.get("home_team_id")) == team_id:
            goals_for, goals_against = home_goals, away_goals
        elif side == "away" and str(row.get("away_team_id")) == team_id:
            goals_for, goals_against = away_goals, home_goals
        else:
            continue
        if goals_for > goals_against:
            wins += 1
        elif goals_for < goals_against:
            losses += 1
        else:
            draws += 1
    return {"wins": wins, "draws": draws, "losses": losses, "sample_size": wins + draws + losses}


def _venue_result_rows(rows: list[Mapping[str, object]], team_id: str, side: str) -> list[dict[str, float]]:
    result = []
    for row in rows:
        home_goals = float(row["home_goals"])
        away_goals = float(row["away_goals"])
        if side == "home" and str(row.get("home_team_id")) == team_id:
            goals_for, goals_against = home_goals, away_goals
        elif side == "away" and str(row.get("away_team_id")) == team_id:
            goals_for, goals_against = away_goals, home_goals
        else:
            continue
        points = 3.0 if goals_for > goals_against else 1.0 if goals_for == goals_against else 0.0
        result.append({"points": points, "goal_diff": goals_for - goals_against})
    return result


def _team_profile(rows: list[Mapping[str, object]], team_id: str) -> dict[str, float | int]:
    team_rows: list[dict[str, float]] = []
    for row in rows:
        if row.get("home_goals") is None or row.get("away_goals") is None:
            continue
        home_goals = float(row["home_goals"])
        away_goals = float(row["away_goals"])
        if str(row.get("home_team_id")) == team_id:
            goals_for, goals_against = home_goals, away_goals
        elif str(row.get("away_team_id")) == team_id:
            goals_for, goals_against = away_goals, home_goals
        else:
            continue
        points = 3.0 if goals_for > goals_against else 1.0 if goals_for == goals_against else 0.0
        team_rows.append(
            {
                "goals_for": goals_for,
                "goals_against": goals_against,
                "points": points,
                "over": 1.0 if goals_for + goals_against > 2.5 else 0.0,
                "btts": 1.0 if goals_for > 0 and goals_against > 0 else 0.0,
            }
        )
    recent = team_rows[-5:]
    if not recent:
        return {
            "sample_size": 0,
            "goals_for": 1.25,
            "goals_against": 1.25,
            "points_rate": 1.2,
            "over_rate": 0.5,
            "btts_rate": 0.5,
        }
    return {
        "sample_size": len(team_rows),
        "goals_for": mean(row["goals_for"] for row in recent),
        "goals_against": mean(row["goals_against"] for row in recent),
        "points_rate": mean(row["points"] for row in recent),
        "over_rate": mean(row["over"] for row in recent),
        "btts_rate": mean(row["btts"] for row in recent),
    }


def _recent_form_profile(
    rows: list[Mapping[str, object]], team_id: str, elo: EloEngine, window: int = 6
) -> dict[str, float | int]:
    team_rows: list[dict[str, float]] = []
    for row in rows:
        if row.get("home_goals") is None or row.get("away_goals") is None:
            continue
        home_goals = float(row["home_goals"])
        away_goals = float(row["away_goals"])
        if str(row.get("home_team_id")) == team_id:
            goals_for, goals_against = home_goals, away_goals
            opponent = str(row.get("away_team_id"))
        elif str(row.get("away_team_id")) == team_id:
            goals_for, goals_against = away_goals, home_goals
            opponent = str(row.get("home_team_id"))
        else:
            continue
        points = 3.0 if goals_for > goals_against else 1.0 if goals_for == goals_against else 0.0
        team_rows.append(
            {
                "points": points,
                "goal_diff": goals_for - goals_against,
                "opponent_rating": elo.rating(opponent),
            }
        )
    recent = team_rows[-window:]
    if not recent:
        return {
            "sample_size": 0,
            "points_per_match": 1.2,
            "goal_diff": 0.0,
            "opponent_rating": elo.default_rating,
            "score": 0.0,
        }
    points_per_match = mean(row["points"] for row in recent)
    goal_diff = mean(row["goal_diff"] for row in recent)
    opponent_rating = mean(row["opponent_rating"] for row in recent)
    score = (points_per_match - 1.2) / 2.4 + max(-0.35, min(0.35, goal_diff / 5.0))
    score += max(-0.25, min(0.25, (opponent_rating - elo.default_rating) / 600.0))
    return {
        "sample_size": len(team_rows),
        "points_per_match": points_per_match,
        "goal_diff": goal_diff,
        "opponent_rating": opponent_rating,
        "score": score,
    }


def _has_xg(row: Mapping[str, object]) -> bool:
    return (
        row.get("home_xg") is not None
        and row.get("away_xg") is not None
        or row.get("home_shots") is not None
        and row.get("away_shots") is not None
    )


def _team_xg_rows(rows: list[Mapping[str, object]], team_id: str) -> list[dict[str, float]]:
    result = []
    for row in rows:
        home_xg, away_xg, source = _row_xg_values(row)
        if str(row.get("home_team_id")) == team_id:
            result.append({"xg_for": home_xg, "xg_against": away_xg, "source": source})
        elif str(row.get("away_team_id")) == team_id:
            result.append({"xg_for": away_xg, "xg_against": home_xg, "source": source})
    return result


def _row_xg_values(row: Mapping[str, object]) -> tuple[float, float, str]:
    if row.get("home_xg") is not None and row.get("away_xg") is not None:
        return float(row["home_xg"]), float(row["away_xg"]), "true_xg"
    home_shots = float(row.get("home_shots") or 0.0)
    away_shots = float(row.get("away_shots") or 0.0)
    home_corners = float(row.get("home_corners") or 0.0)
    away_corners = float(row.get("away_corners") or 0.0)
    return (
        max(0.05, min(4.0, home_shots * 0.075 + home_corners * 0.025)),
        max(0.05, min(4.0, away_shots * 0.075 + away_corners * 0.025)),
        "shot_volume_proxy",
    )


def _has_chance_volume(row: Mapping[str, object]) -> bool:
    return (
        row.get("home_shots") is not None
        and row.get("away_shots") is not None
        and row.get("home_corners") is not None
        and row.get("away_corners") is not None
    )


def _team_chance_rows(rows: list[Mapping[str, object]], team_id: str) -> list[dict[str, float]]:
    result = []
    for row in rows:
        home_chance = float(row["home_shots"]) + 0.35 * float(row["home_corners"])
        away_chance = float(row["away_shots"]) + 0.35 * float(row["away_corners"])
        if str(row.get("home_team_id")) == team_id:
            result.append({"chance_for": home_chance, "chance_against": away_chance})
        elif str(row.get("away_team_id")) == team_id:
            result.append({"chance_for": away_chance, "chance_against": home_chance})
    return result


def _has_set_piece(row: Mapping[str, object]) -> bool:
    keys = {"home_corners", "away_corners"}
    return all(row.get(key) is not None for key in keys)


def _team_set_piece_rows(rows: list[Mapping[str, object]], team_id: str) -> list[dict[str, float]]:
    result = []
    for row in rows:
        if str(row.get("home_team_id")) == team_id:
            result.append({"corners_for": float(row["home_corners"]), "corners_against": float(row["away_corners"])})
        elif str(row.get("away_team_id")) == team_id:
            result.append({"corners_for": float(row["away_corners"]), "corners_against": float(row["home_corners"])})
    return result


def _parse_kickoff(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if value is None:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _last_team_kickoff_before(
    rows: list[Mapping[str, object]],
    team_id: str,
    kickoff: datetime,
) -> datetime | None:
    appearances = []
    for row in rows:
        if team_id not in {str(row.get("home_team_id")), str(row.get("away_team_id"))}:
            continue
        prior = _parse_kickoff(row.get("kickoff_utc") or row.get("date"))
        if prior is not None and prior < kickoff:
            appearances.append(prior)
    return max(appearances, default=None)


def _disagreement(probability_rows: list[Mapping[str, float]], classes: tuple[str, ...]) -> float:
    if len(probability_rows) <= 1:
        return 0.0
    spreads = []
    for key in classes:
        spreads.append(pstdev([row.get(key, 0.0) for row in probability_rows]))
    return max(0.0, min(1.0, sum(spreads) / len(spreads)))
