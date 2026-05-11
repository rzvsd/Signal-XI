"""Educational benchmark runner kept separate from production recommendations."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from time import perf_counter
from typing import Callable, Iterable, Mapping

from fp.backtest.metrics import accuracy, calibration_buckets_for_selection, log_loss, multiclass_brier_score
from fp.backtest.splitter import WalkForwardSplitter
from fp.models.bluebook_ensemble import BluebookMarketEnsemble
from fp.models.dixon_coles import DixonColesGoalModel
from fp.models.elo import EloEngine
from fp.models.ensemble import EnsembleModel
from fp.models.ml_outcome import MLOutcomeModel
from fp.models.poisson import PoissonGoalModel


CLASSES_1X2 = ("HOME", "DRAW", "AWAY")
CLASSES_OU_2_5 = ("OVER_2_5", "UNDER_2_5")
CLASSES_BTTS = ("GG", "NG")


@dataclass(frozen=True)
class BenchmarkReport:
    market: str
    educational_only: bool
    metrics: dict[str, dict[str, float]]
    confusion_matrices: dict[str, dict[str, dict[str, int]]]
    calibration_tables: dict[str, dict[str, list[dict[str, float | int]]]]
    breakdowns: dict[str, dict[str, dict[str, dict[str, float | int]]]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def run_educational_benchmark(
    matches: Iterable[Mapping[str, object]],
    market: str = "1X2",
    splitter: WalkForwardSplitter | None = None,
) -> BenchmarkReport:
    market_key = _normalize_market(market)
    rows = list(matches)
    splitter = splitter or WalkForwardSplitter(train_size=max(2, len(rows) // 2), validation_size=1, test_size=1)
    folds = splitter.split(rows)
    if not folds:
        raise ValueError("Not enough matches for the configured walk-forward splitter")

    candidates = _candidates_for_market(market_key)
    classes = _classes_for_market(market_key)
    metrics: dict[str, dict[str, float]] = {}
    confusion: dict[str, dict[str, dict[str, int]]] = {}
    calibration: dict[str, dict[str, list[dict[str, float | int]]]] = {}
    breakdowns: dict[str, dict[str, dict[str, dict[str, float | int]]]] = {}
    notes = ["Educational benchmark only. Results cannot produce user-facing recommendations."]

    for name, predictor in candidates.items():
        started = perf_counter()
        probability_rows: list[dict[str, float]] = []
        outcomes: list[str] = []
        meta_rows: list[Mapping[str, object]] = []
        for fold in folds:
            train = list(fold.train) + list(fold.validation)
            for match in fold.test:
                probability_rows.append(predictor(train, match))
                outcomes.append(_outcome_for_market(match, market_key))
                meta_rows.append(match)
        predicted_labels = [max(row, key=row.get) for row in probability_rows]
        metrics[name] = {
            "accuracy_secondary": accuracy(predicted_labels, outcomes),
            f"brier_{market_key.lower()}": multiclass_brier_score(probability_rows, outcomes, classes),
            "log_loss": log_loss(probability_rows, outcomes),
            "runtime_seconds": perf_counter() - started,
            "sample_size": float(len(outcomes)),
        }
        confusion[name] = _confusion_matrix(predicted_labels, outcomes, classes)
        calibration[name] = {
            selection: [
                bucket.__dict__
                for bucket in calibration_buckets_for_selection(probability_rows, outcomes, selection, bucket_count=5)
            ]
            for selection in classes
        }
        breakdowns[name] = _breakdowns(predicted_labels, outcomes, meta_rows)
    return BenchmarkReport(market_key, True, metrics, confusion, calibration, breakdowns, notes)


def _normalize_market(market: str) -> str:
    key = market.upper().replace("-", "_").replace("/", "_")
    aliases = {
        "1X2": "1X2",
        "ONE_X_TWO": "1X2",
        "OU_2_5": "OU_2_5",
        "OVER_UNDER_2_5": "OU_2_5",
        "TOTAL_GOALS_2_5": "OU_2_5",
        "BTTS": "BTTS",
        "GG_NG": "BTTS",
        "GGNG": "BTTS",
    }
    if key not in aliases:
        raise ValueError("Offline educational benchmark supports 1X2, OU_2_5, and BTTS")
    return aliases[key]


def _classes_for_market(market: str) -> tuple[str, ...]:
    if market == "1X2":
        return CLASSES_1X2
    if market == "OU_2_5":
        return CLASSES_OU_2_5
    return CLASSES_BTTS


def _candidates_for_market(
    market: str,
) -> dict[str, Callable[[list[Mapping[str, object]], Mapping[str, object]], dict[str, float]]]:
    if market == "1X2":
        return {
            "naive_league_frequency": lambda train, match: _league_frequency_predict(train, match, market),
            "poisson": lambda train, match: _poisson_predict(train, match, market),
            "dixon_coles": lambda train, match: _dixon_coles_predict(train, match, market),
            "elo": _elo_predict,
            "poisson_elo_blend": _poisson_elo_blend_predict,
            "ml_outcome": _ml_predict,
            "bluebook_ensemble": lambda train, match: _bluebook_predict(train, match, market),
        }
    return {
        "naive_league_frequency": lambda train, match: _league_frequency_predict(train, match, market),
        "poisson": lambda train, match: _poisson_predict(train, match, market),
        "dixon_coles": lambda train, match: _dixon_coles_predict(train, match, market),
        "bluebook_ensemble": lambda train, match: _bluebook_predict(train, match, market),
    }


def _league_frequency_predict(
    train: list[Mapping[str, object]], match: Mapping[str, object], market: str = "1X2"
) -> dict[str, float]:
    counts = {key: 1.0 for key in _classes_for_market(market)}
    for row in train:
        counts[_outcome_for_market(row, market)] += 1.0
    total = sum(counts.values())
    return {key: value / total for key, value in counts.items()}


def _poisson_predict(
    train: list[Mapping[str, object]], match: Mapping[str, object], market: str = "1X2"
) -> dict[str, float]:
    model = PoissonGoalModel().fit(train)
    prediction = model.predict_match(str(match["home_team_id"]), str(match["away_team_id"]))
    return _market_probabilities(prediction.markets, market)


def _dixon_coles_predict(
    train: list[Mapping[str, object]], match: Mapping[str, object], market: str = "1X2"
) -> dict[str, float]:
    model = DixonColesGoalModel().fit(train)
    prediction = model.predict_match(str(match["home_team_id"]), str(match["away_team_id"]))
    return _market_probabilities(prediction.markets, market)


def _elo_predict(train: list[Mapping[str, object]], match: Mapping[str, object]) -> dict[str, float]:
    model = EloEngine().fit(train)
    return model.predict_1x2(str(match["home_team_id"]), str(match["away_team_id"])).probabilities


def _poisson_elo_blend_predict(train: list[Mapping[str, object]], match: Mapping[str, object]) -> dict[str, float]:
    poisson = _poisson_predict(train, match)
    elo = _elo_predict(train, match)
    return EnsembleModel({"poisson": 0.55, "elo": 0.45}).blend({"poisson": poisson, "elo": elo}).prediction.probabilities


def _ml_predict(train: list[Mapping[str, object]], match: Mapping[str, object]) -> dict[str, float]:
    return MLOutcomeModel().fit(train).predict_1x2(match).probabilities


def _bluebook_predict(
    train: list[Mapping[str, object]], match: Mapping[str, object], market: str = "1X2"
) -> dict[str, float]:
    return BluebookMarketEnsemble().fit(train).predict(match).markets[market].probabilities


def _outcome_1x2(match: Mapping[str, object]) -> str:
    home = float(match["home_goals"])
    away = float(match["away_goals"])
    if home > away:
        return "HOME"
    if home < away:
        return "AWAY"
    return "DRAW"


def _outcome_for_market(match: Mapping[str, object], market: str) -> str:
    if market == "1X2":
        return _outcome_1x2(match)
    home = float(match["home_goals"])
    away = float(match["away_goals"])
    if market == "OU_2_5":
        return "OVER_2_5" if home + away > 2.5 else "UNDER_2_5"
    return "GG" if home > 0 and away > 0 else "NG"


def _market_probabilities(markets: Mapping[str, object], market: str) -> dict[str, float]:
    if market == "1X2":
        return markets["1X2"].probabilities
    if market == "OU_2_5":
        return markets["OU_2_5"].probabilities
    btts = markets["BTTS"].probabilities
    return {"GG": btts["YES"], "NG": btts["NO"]}


def _confusion_matrix(predicted: list[str], actual: list[str], classes: tuple[str, ...]) -> dict[str, dict[str, int]]:
    matrix = {row: {col: 0 for col in classes} for row in classes}
    for pred, outcome in zip(predicted, actual):
        matrix[outcome][pred] += 1
    return matrix


def _breakdowns(
    predicted: list[str],
    actual: list[str],
    rows: list[Mapping[str, object]],
) -> dict[str, dict[str, dict[str, float | int]]]:
    groups: dict[str, dict[str, list[tuple[str, str]]]] = {"season": {}, "month": {}, "competition": {}}
    for pred, outcome, row in zip(predicted, actual, rows):
        season = str(row.get("season_id") or "unknown")
        competition = str(row.get("competition_id") or "unknown")
        month = _month_key(row.get("kickoff_utc") or row.get("date"))
        groups["season"].setdefault(season, []).append((pred, outcome))
        groups["competition"].setdefault(competition, []).append((pred, outcome))
        groups["month"].setdefault(month, []).append((pred, outcome))
    return {
        scope: {
            key: {
                "sample_size": len(pairs),
                "correct": sum(1 for pred, outcome in pairs if pred == outcome),
                "accuracy": sum(1 for pred, outcome in pairs if pred == outcome) / len(pairs),
            }
            for key, pairs in sorted(values.items())
            if pairs
        }
        for scope, values in groups.items()
    }


def _month_key(value: object) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m")
    text = str(value or "unknown")
    if len(text) >= 7:
        return text[:7]
    return text or "unknown"
