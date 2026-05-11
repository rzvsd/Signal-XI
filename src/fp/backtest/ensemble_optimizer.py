"""Walk-forward optimizer for bluebook ensemble weights."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import random
from time import perf_counter
from typing import Iterable, Mapping

from fp.backtest.metrics import accuracy, log_loss, multiclass_brier_score
from fp.models.base import normalize_probabilities
from fp.models.bluebook_ensemble import DEFAULT_MARKET_WEIGHTS, MARKET_CLASSES, BluebookMarketEnsemble


DEFAULT_SEASON_IDS = ("season:2023-2024", "season:2024-2025", "season:2025-2026")
DEFAULT_COMPETITION_ID = "competition:eng:premier-league"


@dataclass(frozen=True)
class CachedForecast:
    match_id: str
    season_id: str
    competition_id: str
    kickoff_utc: str
    market: str
    channels: dict[str, dict[str, float]]
    outcome: str
    odds: dict[str, float]


@dataclass(frozen=True)
class EpochMetrics:
    epoch: int
    weight_source: str
    weights: dict[str, float]
    objective_score: float
    accuracy: float
    correct: int
    tested_games: int
    brier: float
    log_loss: float
    roi: float | None
    staked: float
    profit_loss: float


@dataclass(frozen=True)
class SelectionRule:
    rule_id: str
    min_probability: float
    min_margin: float
    min_agreement: float
    min_channel_count: int
    min_decimal_odds: float | None = None
    min_edge: float | None = None
    max_decimal_odds: float | None = None
    min_market_probability: float | None = None
    max_draw_probability: float | None = None
    allowed_selection: str | None = None


@dataclass(frozen=True)
class SelectionMetrics:
    rule: SelectionRule
    weight_source: str
    selected_bets: int
    available_games: int
    correct: int
    winrate: float | None
    roi: float | None
    staked: float
    profit_loss: float
    avg_probability: float | None
    avg_odds: float | None
    avg_edge: float | None
    objective_score: float


def optimize_bluebook_ensemble(
    rows: Iterable[Mapping[str, object]],
    markets: Iterable[str] = ("1X2", "OU_2_5", "BTTS"),
    season_ids: Iterable[str] = DEFAULT_SEASON_IDS,
    competition_id: str = DEFAULT_COMPETITION_ID,
    epochs: int = 100,
    min_train_matches: int = 120,
    seed: int = 11,
    stake: float = 10.0,
    max_test_matches: int | None = None,
) -> dict:
    started = perf_counter()
    normalized_markets = [_normalize_market(market) for market in markets]
    season_filter = tuple(str(season) for season in season_ids)
    scoped_rows = _scope_rows(rows, season_filter, competition_id)
    market_reports = {}
    for market in normalized_markets:
        cache = _build_cache(
            scoped_rows,
            market=market,
            min_train_matches=min_train_matches,
            max_test_matches=max_test_matches,
        )
        market_reports[market] = _optimize_market(
            cache,
            market=market,
            epochs=max(1, int(epochs)),
            seed=seed,
            stake=stake,
        )
    ready_markets = sum(1 for report in market_reports.values() if report.get("run_status") == "READY")
    payload = {
        "run_status": "READY" if ready_markets else "NO_DATA",
        "generated_at": datetime.now(UTC).isoformat(),
        "research_only": True,
        "competition_id": competition_id,
        "season_ids": list(season_filter),
        "epochs_requested": int(epochs),
        "min_train_matches": int(min_train_matches),
        "training_match_count": len(scoped_rows),
        "markets": market_reports,
        "runtime_seconds": perf_counter() - started,
        "notes": [
            "Research optimizer only. It does not change production ensemble weights automatically.",
            "One epoch means one candidate blend-weight configuration evaluated on cached walk-forward forecasts.",
            "The cache is leakage-safe: every tested match is predicted using only earlier matches.",
            "Best weights are selected on the optimization window and separately scored on the holdout window.",
            "ROI is reported only when historical market odds are available for that market.",
        ],
    }
    return payload


def _build_cache(
    rows: list[Mapping[str, object]],
    market: str,
    min_train_matches: int,
    max_test_matches: int | None,
) -> list[CachedForecast]:
    if max_test_matches is not None and int(max_test_matches) <= 0:
        return []
    cache: list[CachedForecast] = []
    for index, match in enumerate(rows):
        train = rows[:index]
        if len(train) < min_train_matches:
            continue
        prediction = BluebookMarketEnsemble().fit(train).predict(match).markets[market]
        channels = {
            name: normalize_probabilities(channel.probabilities)
            for name, channel in prediction.channels.items()
            if channel.probabilities is not None
        }
        if not channels:
            continue
        cache.append(
            CachedForecast(
                match_id=str(match.get("canonical_match_id") or match.get("match_id") or ""),
                season_id=str(match.get("season_id") or ""),
                competition_id=str(match.get("competition_id") or ""),
                kickoff_utc=str(match.get("kickoff_utc") or match.get("date") or ""),
                market=market,
                channels=channels,
                outcome=_outcome_for_market(match, market),
                odds=_odds_for_market(match, market),
            )
        )
        if max_test_matches is not None and len(cache) >= int(max_test_matches):
            break
    return cache


def _optimize_market(
    cache: list[CachedForecast],
    market: str,
    epochs: int,
    seed: int,
    stake: float,
) -> dict:
    if not cache:
        return {
            "run_status": "NO_DATA",
            "tested_games": 0,
            "epochs_evaluated": 0,
            "best": None,
            "baseline": None,
            "top_epochs": [],
            "channel_coverage": {},
        }
    split_index = max(1, int(len(cache) * 0.70))
    if split_index >= len(cache) and len(cache) > 1:
        split_index = len(cache) - 1
    optimization_cache = cache[:split_index]
    holdout_cache = cache[split_index:] or cache[:]
    rng = random.Random(seed + sum(ord(char) for char in market))
    channel_names = tuple(DEFAULT_MARKET_WEIGHTS[market])
    configs = [("production_baseline", _normalize_weights(DEFAULT_MARKET_WEIGHTS[market]))]
    for _ in range(max(0, epochs - 1)):
        configs.append(("random_search", _random_weights(channel_names, rng)))
    metrics = [
        _evaluate_weights(optimization_cache, market, weights, epoch=index, source=source, stake=stake)
        for index, (source, weights) in enumerate(configs)
    ]
    ranked = sorted(metrics, key=lambda item: item.objective_score, reverse=True)
    baseline_optimization = next(item for item in metrics if item.epoch == 0)
    best_holdout = _evaluate_weights(
        holdout_cache,
        market,
        ranked[0].weights,
        epoch=ranked[0].epoch,
        source=f"{ranked[0].weight_source}_holdout",
        stake=stake,
    )
    baseline_holdout = _evaluate_weights(
        holdout_cache,
        market,
        baseline_optimization.weights,
        epoch=0,
        source="production_baseline_holdout",
        stake=stake,
    )
    baseline_selection_optimization = _evaluate_selection_rule(
        optimization_cache,
        market,
        baseline_optimization.weights,
        _baseline_selection_rule(market),
        source="production_baseline_selection",
        stake=stake,
        min_selected=0,
    )
    baseline_selection_holdout = _evaluate_selection_rule(
        holdout_cache,
        market,
        baseline_optimization.weights,
        _baseline_selection_rule(market),
        source="production_baseline_selection_holdout",
        stake=stake,
        min_selected=0,
    )
    accuracy_lean = (
        _market_favorite_accuracy_lean(optimization_cache, holdout_cache, stake=stake)
        if market == "1X2"
        else None
    )
    weight_candidates = [("production_baseline", baseline_optimization.weights)]
    for item in ranked[:8]:
        weight_candidates.append((f"epoch_{item.epoch}", item.weights))
    optimized_selection = _optimize_selection_layer(
        optimization_cache,
        holdout_cache,
        market,
        weight_candidates,
        seed=seed,
        stake=stake,
    )
    return {
        "run_status": "READY",
        "tested_games": len(cache),
        "optimization_games": len(optimization_cache),
        "holdout_games": len(holdout_cache),
        "epochs_evaluated": len(metrics),
        "best": _metrics_dict(best_holdout),
        "best_optimization": _metrics_dict(ranked[0]),
        "baseline": _metrics_dict(baseline_holdout),
        "baseline_optimization": _metrics_dict(baseline_optimization),
        "selection_optimizer": optimized_selection,
        "accuracy_lean": accuracy_lean,
        "baseline_selection": {
            "optimization": _selection_metrics_dict(baseline_selection_optimization),
            "holdout": _selection_metrics_dict(baseline_selection_holdout),
        },
        "acceptance": _market_acceptance(
            market,
            optimized_selection.get("best"),
            _selection_metrics_dict(baseline_selection_holdout),
            accuracy_lean,
        ),
        "top_epochs": [_metrics_dict(item) for item in ranked[:10]],
        "channel_coverage": _channel_coverage(cache),
    }


def _evaluate_weights(
    cache: list[CachedForecast],
    market: str,
    weights: Mapping[str, float],
    epoch: int,
    source: str,
    stake: float,
) -> EpochMetrics:
    classes = MARKET_CLASSES[market]
    probability_rows = [_blend_channels(item.channels, weights, classes) for item in cache]
    outcomes = [item.outcome for item in cache]
    predictions = [max(row, key=row.get) for row in probability_rows]
    correct = sum(1 for predicted, outcome in zip(predictions, outcomes, strict=True) if predicted == outcome)
    staked = 0.0
    profit_loss = 0.0
    for item, selection in zip(cache, predictions, strict=True):
        odds = item.odds.get(selection)
        if odds is None:
            continue
        staked += stake
        profit_loss += stake * (odds - 1.0) if selection == item.outcome else -stake
    roi = profit_loss / staked if staked > 0 else None
    acc = accuracy(predictions, outcomes)
    brier = multiclass_brier_score(probability_rows, outcomes, classes)
    loss = log_loss(probability_rows, outcomes)
    objective = acc - brier - (0.05 * loss)
    if roi is not None:
        objective += 0.10 * max(-0.50, min(0.50, roi))
    return EpochMetrics(
        epoch=epoch,
        weight_source=source,
        weights=dict(weights),
        objective_score=objective,
        accuracy=acc,
        correct=correct,
        tested_games=len(cache),
        brier=brier,
        log_loss=loss,
        roi=roi,
        staked=staked,
        profit_loss=profit_loss,
    )


def _blend_channels(
    channels: Mapping[str, Mapping[str, float]],
    weights: Mapping[str, float],
    classes: tuple[str, ...],
) -> dict[str, float]:
    weighted = {key: 0.0 for key in classes}
    active_total = 0.0
    for name, probabilities in channels.items():
        weight = float(weights.get(name, 0.0))
        if weight <= 0:
            continue
        active_total += weight
        normalized = normalize_probabilities(probabilities)
        for key in classes:
            weighted[key] += normalized.get(key, 0.0) * weight
    if active_total <= 0:
        return {key: 1.0 / len(classes) for key in classes}
    return normalize_probabilities(weighted)


def _optimize_selection_layer(
    optimization_cache: list[CachedForecast],
    holdout_cache: list[CachedForecast],
    market: str,
    weight_candidates: list[tuple[str, Mapping[str, float]]],
    seed: int,
    stake: float,
) -> dict:
    if not optimization_cache:
        return {"run_status": "NO_DATA", "best": None, "best_optimization": None, "top_rules": []}
    rng = random.Random(seed + 3000 + sum(ord(char) for char in market))
    split_index = max(1, int(len(optimization_cache) * 0.70))
    if split_index >= len(optimization_cache) and len(optimization_cache) > 1:
        split_index = len(optimization_cache) - 1
    rule_train_cache = optimization_cache[:split_index]
    rule_validation_cache = optimization_cache[split_index:] or optimization_cache[:]
    min_train_selected = max(40, int(len(rule_train_cache) * 0.10))
    min_validation_selected = max(20, int(len(rule_validation_cache) * 0.08))
    rules = []
    for index in range(999):
        rules.append(_random_selection_rule(market, rng, index + 1))
    candidates = []
    for weight_name, weights in weight_candidates:
        for rule in rules:
            train_metrics = _evaluate_selection_rule(
                rule_train_cache,
                market,
                weights,
                rule,
                source=f"selection_rule_train:{weight_name}",
                stake=stake,
                min_selected=min_train_selected,
            )
            validation_metrics = _evaluate_selection_rule(
                rule_validation_cache,
                market,
                weights,
                rule,
                source=f"selection_rule_validation:{weight_name}",
                stake=stake,
                min_selected=min_validation_selected,
            )
            candidates.append(
                (
                    _robust_selection_score(market, train_metrics, validation_metrics),
                    train_metrics,
                    validation_metrics,
                    weight_name,
                    dict(weights),
                )
            )
    ranked_candidates = sorted(candidates, key=lambda item: item[0], reverse=True)
    best_train = ranked_candidates[0][1]
    best_validation = ranked_candidates[0][2]
    best_weight_name = ranked_candidates[0][3]
    best_weights = ranked_candidates[0][4]
    best_full_optimization = _evaluate_selection_rule(
        optimization_cache,
        market,
        best_weights,
        best_validation.rule,
        source=f"selection_rule_optimization:{best_weight_name}",
        stake=stake,
        min_selected=0,
    )
    top_rules = [
        _selection_candidate_dict(score, train, validation, weight_name)
        for score, train, validation, weight_name, _ in ranked_candidates[:10]
    ]
    holdout = _evaluate_selection_rule(
        holdout_cache,
        market,
        best_weights,
        best_validation.rule,
        source=f"selection_rule_holdout:{best_weight_name}",
        stake=stake,
        min_selected=0,
    )
    return {
        "run_status": "READY",
        "rule_epochs_evaluated": len(candidates),
        "weight_candidates_evaluated": len(weight_candidates),
        "selected_weight_candidate": best_weight_name,
        "minimum_train_bets": min_train_selected,
        "minimum_validation_bets": min_validation_selected,
        "minimum_holdout_bets_target": max(20, int(len(holdout_cache) * 0.08)),
        "target": _target_for_market(market),
        "best": _selection_metrics_dict(holdout),
        "best_optimization": _selection_metrics_dict(best_full_optimization),
        "best_train": _selection_metrics_dict(best_train),
        "best_validation": _selection_metrics_dict(best_validation),
        "top_rules": top_rules,
        "notes": [
            "This layer optimizes when to bet versus no-bet.",
            "It searches rules across production baseline and the strongest ensemble-weight candidates.",
            "The selected rule must survive an internal validation split before final holdout scoring.",
            "Positive ROI is only enforceable when the historical data has odds for the market.",
        ],
    }


def _unused_selection_template(
    optimization_cache: list[CachedForecast],
    holdout_cache: list[CachedForecast],
    market: str,
    weights: Mapping[str, float],
    stake: float,
) -> dict:
    rule = _baseline_selection_rule(market)
    train_metrics = _evaluate_selection_rule(
        optimization_cache,
        market,
        weights,
        rule,
        source="selection_rule_train",
        stake=stake,
        min_selected=0,
    )
    holdout_metrics = _evaluate_selection_rule(
        holdout_cache,
        market,
        weights,
        rule,
        source="selection_rule_holdout",
        stake=stake,
        min_selected=0,
    )
    return {
        "train": _selection_metrics_dict(train_metrics),
        "holdout": _selection_metrics_dict(holdout_metrics),
    }


def _legacy_selection_layer(
    optimization_cache: list[CachedForecast],
    holdout_cache: list[CachedForecast],
    market: str,
    weights: Mapping[str, float],
    seed: int,
    stake: float,
) -> dict:
    rng = random.Random(seed + 3000 + sum(ord(char) for char in market))
    min_selected = max(60, int(len(optimization_cache) * 0.12))
    rules = [_baseline_selection_rule(market)]
    for index in range(999):
        rules.append(_random_selection_rule(market, rng, index + 1))
    metrics = [
        _evaluate_selection_rule(
            optimization_cache,
            market,
            weights,
            rule,
            source="selection_rule",
            stake=stake,
            min_selected=min_selected,
        )
        for rule in rules
    ]
    ranked = sorted(metrics, key=lambda item: item.objective_score, reverse=True)
    best = ranked[0]
    holdout = _evaluate_selection_rule(
        holdout_cache,
        market,
        weights,
        best.rule,
        source="selection_rule_holdout",
        stake=stake,
        min_selected=0,
    )
    return {
        "run_status": "READY",
        "rule_epochs_evaluated": len(metrics),
        "minimum_optimization_bets": min_selected,
        "minimum_holdout_bets_target": max(20, int(len(holdout_cache) * 0.08)),
        "target": _target_for_market(market),
        "best": _selection_metrics_dict(holdout),
        "best_optimization": _selection_metrics_dict(best),
        "top_rules": [_selection_metrics_dict(item) for item in ranked[:10]],
        "notes": [
            "This layer optimizes when to bet versus no-bet.",
            "The selected rule is chosen on the optimization window and scored on holdout.",
            "Positive ROI is only enforceable when the historical data has odds for the market.",
        ],
    }


def _market_favorite_accuracy_lean(
    optimization_cache: list[CachedForecast],
    holdout_cache: list[CachedForecast],
    stake: float,
) -> dict:
    """Track bookmaker favorite accuracy separately from value betting."""
    thresholds = (0.50, 0.55, 0.60, 0.65, 0.70)
    optimization_rows = [_evaluate_market_favorite_rule(optimization_cache, threshold, stake) for threshold in thresholds]
    holdout_rows = [_evaluate_market_favorite_rule(holdout_cache, threshold, stake) for threshold in thresholds]
    candidates = []
    for optimization, holdout in zip(optimization_rows, holdout_rows, strict=True):
        passes_volume = int(holdout["selected_bets"]) >= 20
        passes_winrate = holdout["winrate"] is not None and float(holdout["winrate"]) >= 0.60
        candidates.append(
            {
                "min_market_probability": holdout["min_market_probability"],
                "optimization": optimization,
                "holdout": holdout,
                "accuracy_target_met": passes_volume and passes_winrate,
                "betting_status": "NOT_BET_SIGNAL",
                "reason": "Bookmaker favorite filters can raise hit-rate, but this is not accepted as a bet unless ROI is positive.",
            }
        )
    qualified = [item for item in candidates if item["accuracy_target_met"]]
    if qualified:
        selected = max(
            qualified,
            key=lambda item: (
                float(item["holdout"]["winrate"] or 0.0),
                int(item["holdout"]["selected_bets"]),
            ),
        )
    else:
        selected = max(
            candidates,
            key=lambda item: (
                float(item["holdout"]["winrate"] or 0.0),
                int(item["holdout"]["selected_bets"]),
            ),
            default=None,
        )
    return {
        "status": "ACCURACY_LEAN_ONLY"
        if selected and selected["accuracy_target_met"]
        else "NO_ACCURACY_LEAN",
        "selected": selected,
        "candidates": candidates,
        "notes": [
            "This is a 1X2 accuracy diagnostic, not a value-bet acceptance gate.",
            "It follows the strongest bookmaker-implied favorite after basic overround removal.",
            "Use it to understand likely match direction; keep stake decisions under the value-bet/no-bet layer.",
        ],
    }


def _evaluate_market_favorite_rule(
    cache: list[CachedForecast],
    min_market_probability: float,
    stake: float,
) -> dict:
    selected = []
    for item in cache:
        if not item.odds:
            continue
        fair_probabilities = _fair_market_probabilities(item.odds)
        if not fair_probabilities:
            continue
        favorite = max(fair_probabilities, key=fair_probabilities.get)
        odds = item.odds[favorite]
        market_probability = fair_probabilities[favorite]
        if market_probability < min_market_probability:
            continue
        selected.append((item, favorite, odds, market_probability))
    selected_count = len(selected)
    correct = sum(1 for item, favorite, _, _ in selected if item.outcome == favorite)
    staked = selected_count * stake
    profit_loss = sum(stake * (odds - 1.0) if item.outcome == favorite else -stake for item, favorite, odds, _ in selected)
    odds_values = [odds for _, _, odds, _ in selected]
    market_probabilities = [probability for _, _, _, probability in selected]
    return {
        "min_market_probability": min_market_probability,
        "selected_bets": selected_count,
        "available_games": len(cache),
        "selection_rate": selected_count / len(cache) if cache else 0.0,
        "correct": correct,
        "winrate": correct / selected_count if selected_count else None,
        "roi": profit_loss / staked if staked > 0 else None,
        "staked": staked,
        "profit_loss": profit_loss,
        "avg_odds": sum(odds_values) / len(odds_values) if odds_values else None,
        "avg_market_probability": sum(market_probabilities) / len(market_probabilities)
        if market_probabilities
        else None,
    }


def _robust_selection_score(market: str, train: SelectionMetrics, validation: SelectionMetrics) -> float:
    if train.objective_score < -100 or validation.objective_score < -100:
        return min(train.objective_score, validation.objective_score)
    train_winrate = train.winrate or 0.0
    validation_winrate = validation.winrate or 0.0
    target = float(_target_for_market(market)["minimum_winrate"])
    if market == "1X2":
        if validation_winrate < target:
            return -100.0 + validation_winrate
        if validation.roi is None or validation.roi <= 0:
            return -90.0 + validation_winrate
    stability_penalty = abs(train_winrate - validation_winrate) * 0.45
    return min(train.objective_score, validation.objective_score) - stability_penalty


def _evaluate_selection_rule(
    cache: list[CachedForecast],
    market: str,
    weights: Mapping[str, float],
    rule: SelectionRule,
    source: str,
    stake: float,
    min_selected: int,
) -> SelectionMetrics:
    classes = MARKET_CLASSES[market]
    selected = []
    for item in cache:
        probabilities = _blend_channels(item.channels, weights, classes)
        ordered = sorted(probabilities.items(), key=lambda pair: pair[1], reverse=True)
        selection, probability = ordered[0]
        runner_up = ordered[1][1] if len(ordered) > 1 else 0.0
        odds = item.odds.get(selection)
        market_probability = _fair_market_probabilities(item.odds).get(selection) if odds is not None else None
        channel_count, agreement = _channel_agreement(item.channels, selection)
        if rule.allowed_selection is not None and selection != rule.allowed_selection:
            continue
        if probability < rule.min_probability:
            continue
        if probability - runner_up < rule.min_margin:
            continue
        if agreement < rule.min_agreement:
            continue
        if channel_count < rule.min_channel_count:
            continue
        if rule.min_decimal_odds is not None and (odds is None or odds < rule.min_decimal_odds):
            continue
        if rule.max_decimal_odds is not None and (odds is None or odds > rule.max_decimal_odds):
            continue
        if rule.min_market_probability is not None and (
            market_probability is None or market_probability < rule.min_market_probability
        ):
            continue
        if rule.max_draw_probability is not None:
            probabilities = _blend_channels(item.channels, weights, classes)
            if probabilities.get("DRAW", 0.0) > rule.max_draw_probability:
                continue
        edge = probability * odds - 1.0 if odds is not None else None
        if rule.min_edge is not None and (edge is None or edge < rule.min_edge):
            continue
        selected.append((item, selection, probability, odds, edge))
    correct = sum(1 for item, selection, _, _, _ in selected if item.outcome == selection)
    staked = 0.0
    profit_loss = 0.0
    odds_values = []
    probabilities = []
    edge_values = []
    for item, selection, probability, odds, edge in selected:
        probabilities.append(probability)
        if edge is not None:
            edge_values.append(edge)
        if odds is None:
            continue
        odds_values.append(odds)
        staked += stake
        profit_loss += stake * (odds - 1.0) if item.outcome == selection else -stake
    selected_count = len(selected)
    winrate = correct / selected_count if selected_count else None
    roi = profit_loss / staked if staked > 0 else None
    objective = _selection_objective(
        winrate=winrate,
        roi=roi,
        selected_bets=selected_count,
        available_games=len(cache),
        min_selected=min_selected,
        market=market,
    )
    return SelectionMetrics(
        rule=rule,
        weight_source=source,
        selected_bets=selected_count,
        available_games=len(cache),
        correct=correct,
        winrate=winrate,
        roi=roi,
        staked=staked,
        profit_loss=profit_loss,
        avg_probability=sum(probabilities) / len(probabilities) if probabilities else None,
        avg_odds=sum(odds_values) / len(odds_values) if odds_values else None,
        avg_edge=sum(edge_values) / len(edge_values) if edge_values else None,
        objective_score=objective,
    )


def _selection_objective(
    winrate: float | None,
    roi: float | None,
    selected_bets: int,
    available_games: int,
    min_selected: int,
    market: str,
) -> float:
    if winrate is None or selected_bets <= 0:
        return -999.0
    if min_selected > 0 and selected_bets < min_selected:
        return -500.0 + winrate
    target = _target_for_market(market)["minimum_winrate"]
    volume = selected_bets / max(1, available_games)
    if market == "1X2" and winrate < float(target):
        roi_bonus = 0.0 if roi is None else max(-0.10, min(0.10, roi)) * 0.15
        return -100.0 + winrate + min(0.05, volume) + roi_bonus
    score = winrate - target + min(0.16, volume)
    if roi is not None:
        score += max(-0.30, min(0.30, roi)) * 1.20
        if market == "1X2" and roi <= 0:
            score -= 0.06
    return score


def _channel_agreement(channels: Mapping[str, Mapping[str, float]], selection: str) -> tuple[int, float]:
    ready = [probabilities for probabilities in channels.values() if probabilities]
    if not ready:
        return 0, 0.0
    agree = sum(1 for probabilities in ready if max(probabilities, key=probabilities.get) == selection)
    return len(ready), agree / len(ready)


def _fair_market_probabilities(odds: Mapping[str, float]) -> dict[str, float]:
    implied = {key: 1.0 / value for key, value in odds.items() if value > 1.0}
    if not implied:
        return {}
    return normalize_probabilities(implied)


def _baseline_selection_rule(market: str) -> SelectionRule:
    return SelectionRule(
        rule_id=f"{market}:all_predictions",
        min_probability=0.0,
        min_margin=0.0,
        min_agreement=0.0,
        min_channel_count=1,
        min_edge=None,
        max_decimal_odds=None,
        min_market_probability=None,
        max_draw_probability=None,
        allowed_selection=None,
    )


def _random_selection_rule(market: str, rng: random.Random, index: int) -> SelectionRule:
    if market == "1X2":
        min_probability = rng.uniform(0.38, 0.68)
        min_margin = rng.uniform(0.015, 0.22)
        min_odds = rng.choice([None, rng.uniform(1.35, 3.40)])
        min_edge = rng.uniform(0.00, 0.16)
        max_odds = rng.choice([None, rng.uniform(1.55, 3.20)])
        min_market_probability = rng.choice([None, rng.uniform(0.30, 0.62)])
        max_draw_probability = rng.choice([None, rng.uniform(0.22, 0.36)])
        allowed_selection = rng.choice([None, None, "HOME", "AWAY"])
    else:
        min_probability = rng.uniform(0.50, 0.74)
        min_margin = rng.uniform(0.015, 0.24)
        min_odds = None
        min_edge = None
        max_odds = None
        min_market_probability = None
        max_draw_probability = None
        allowed_selection = None
    return SelectionRule(
        rule_id=f"{market}:rule:{index}",
        min_probability=min_probability,
        min_margin=min_margin,
        min_agreement=rng.uniform(0.38, 0.90),
        min_channel_count=rng.randint(3, 5),
        min_decimal_odds=min_odds,
        min_edge=min_edge,
        max_decimal_odds=max_odds,
        min_market_probability=min_market_probability,
        max_draw_probability=max_draw_probability,
        allowed_selection=allowed_selection,
    )


def _target_for_market(market: str) -> dict[str, float | str]:
    if market == "1X2":
        return {
            "minimum_winrate": 0.55,
            "strong_winrate": 0.60,
            "stretch_winrate": 0.65,
            "roi_requirement": "positive when odds are available",
        }
    return {
        "minimum_winrate": 0.58,
        "strong_winrate": 0.63,
        "stretch_winrate": 0.65,
        "roi_requirement": "requires market odds feed for this bet type",
    }


def _market_acceptance(
    market: str,
    selection: dict | None,
    baseline: dict | None,
    accuracy_lean: dict | None = None,
) -> dict:
    target = _target_for_market(market)
    minimum_winrate = float(target["minimum_winrate"])
    minimum_bets = 20
    candidates = []
    for name, metrics in (("selection_optimizer", selection), ("all_games_baseline", baseline)):
        if not metrics:
            continue
        selected_bets = int(metrics.get("selected_bets") or 0)
        winrate = metrics.get("winrate")
        roi = metrics.get("roi")
        passes_volume = selected_bets >= minimum_bets
        passes_winrate = winrate is not None and float(winrate) >= minimum_winrate
        passes_roi = market != "1X2" or (roi is not None and float(roi) > 0)
        candidates.append(
            {
                "candidate": name,
                "accepted": passes_volume and passes_winrate and passes_roi,
                "selected_bets": selected_bets,
                "winrate": winrate,
                "roi": roi,
                "checks": {
                    "volume": passes_volume,
                    "winrate": passes_winrate,
                    "roi": passes_roi,
                },
            }
        )
    if market == "1X2" and accuracy_lean:
        lean = accuracy_lean.get("selected") or {}
        holdout = lean.get("holdout") or {}
        candidates.append(
            {
                "candidate": "market_favorite_accuracy_lean",
                "accepted": False,
                "selected_bets": holdout.get("selected_bets"),
                "winrate": holdout.get("winrate"),
                "roi": holdout.get("roi"),
                "checks": {
                    "volume": int(holdout.get("selected_bets") or 0) >= minimum_bets,
                    "winrate": holdout.get("winrate") is not None
                    and float(holdout.get("winrate") or 0.0) >= minimum_winrate,
                    "roi": False,
                },
                "note": "Accuracy lean only; not accepted as a value bet.",
            }
        )
    accepted = next((candidate for candidate in candidates if candidate["accepted"]), None)
    return {
        "status": "ACCEPTED" if accepted else "NOT_ACCEPTED",
        "accepted_candidate": accepted["candidate"] if accepted else None,
        "target": target,
        "minimum_bets": minimum_bets,
        "candidates": candidates,
    }


def _random_weights(channel_names: tuple[str, ...], rng: random.Random) -> dict[str, float]:
    raw = {name: rng.gammavariate(1.4, 1.0) for name in channel_names}
    return normalize_probabilities(raw)


def _normalize_weights(weights: Mapping[str, float]) -> dict[str, float]:
    return normalize_probabilities({str(key): float(value) for key, value in weights.items() if float(value) > 0})


def _metrics_dict(metrics: EpochMetrics) -> dict:
    return {
        "epoch": metrics.epoch,
        "weight_source": metrics.weight_source,
        "weights": metrics.weights,
        "objective_score": metrics.objective_score,
        "accuracy": metrics.accuracy,
        "correct": metrics.correct,
        "tested_games": metrics.tested_games,
        "brier": metrics.brier,
        "log_loss": metrics.log_loss,
        "roi": metrics.roi,
        "staked": metrics.staked,
        "profit_loss": metrics.profit_loss,
    }


def _selection_metrics_dict(metrics: SelectionMetrics) -> dict:
    return {
        "weight_source": metrics.weight_source,
        "rule": {
            "rule_id": metrics.rule.rule_id,
            "min_probability": metrics.rule.min_probability,
            "min_margin": metrics.rule.min_margin,
            "min_agreement": metrics.rule.min_agreement,
            "min_channel_count": metrics.rule.min_channel_count,
            "min_decimal_odds": metrics.rule.min_decimal_odds,
            "min_edge": metrics.rule.min_edge,
            "max_decimal_odds": metrics.rule.max_decimal_odds,
            "min_market_probability": metrics.rule.min_market_probability,
            "max_draw_probability": metrics.rule.max_draw_probability,
            "allowed_selection": metrics.rule.allowed_selection,
        },
        "selected_bets": metrics.selected_bets,
        "available_games": metrics.available_games,
        "selection_rate": metrics.selected_bets / metrics.available_games if metrics.available_games else 0.0,
        "correct": metrics.correct,
        "winrate": metrics.winrate,
        "roi": metrics.roi,
        "staked": metrics.staked,
        "profit_loss": metrics.profit_loss,
        "avg_probability": metrics.avg_probability,
        "avg_odds": metrics.avg_odds,
        "avg_edge": metrics.avg_edge,
        "objective_score": metrics.objective_score,
    }


def _selection_candidate_dict(
    robust_score: float,
    train: SelectionMetrics,
    validation: SelectionMetrics,
    weight_candidate: str,
) -> dict:
    return {
        "robust_score": robust_score,
        "weight_candidate": weight_candidate,
        "train": _selection_metrics_dict(train),
        "validation": _selection_metrics_dict(validation),
    }


def _channel_coverage(cache: list[CachedForecast]) -> dict[str, dict[str, float | int]]:
    channels = sorted({name for item in cache for name in item.channels})
    return {
        name: {
            "matches_ready": sum(1 for item in cache if name in item.channels),
            "coverage": sum(1 for item in cache if name in item.channels) / len(cache),
        }
        for name in channels
    }


def _scope_rows(
    rows: Iterable[Mapping[str, object]],
    season_ids: tuple[str, ...],
    competition_id: str,
) -> list[Mapping[str, object]]:
    filtered = [
        row
        for row in rows
        if str(row.get("season_id") or "") in season_ids
        and str(row.get("competition_id") or "") == competition_id
        and row.get("home_goals") is not None
        and row.get("away_goals") is not None
    ]
    return sorted(filtered, key=lambda row: str(row.get("kickoff_utc") or row.get("date") or ""))


def _normalize_market(market: str) -> str:
    key = str(market).upper().replace("-", "_").replace("/", "_")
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
        raise ValueError("Optimizer supports 1X2, OU_2_5, and BTTS")
    return aliases[key]


def _outcome_for_market(match: Mapping[str, object], market: str) -> str:
    home = float(match["home_goals"])
    away = float(match["away_goals"])
    if market == "1X2":
        if home > away:
            return "HOME"
        if home < away:
            return "AWAY"
        return "DRAW"
    if market == "OU_2_5":
        return "OVER_2_5" if home + away > 2.5 else "UNDER_2_5"
    return "GG" if home > 0 and away > 0 else "NG"


def _odds_for_market(match: Mapping[str, object], market: str) -> dict[str, float]:
    if market != "1X2":
        return {}
    odds = {
        "HOME": _float_or_none(match.get("odds_home")),
        "DRAW": _float_or_none(match.get("odds_draw")),
        "AWAY": _float_or_none(match.get("odds_away")),
    }
    return {key: value for key, value in odds.items() if value is not None}


def _float_or_none(value: object) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 1.0 else None
