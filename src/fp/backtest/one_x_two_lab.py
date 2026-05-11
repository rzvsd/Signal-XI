"""Experimental 1X2 strategy lab.

This module is intentionally isolated from production selection logic. It evaluates
draw-risk suppression, segment gates, calibration, and value filters on historical
walk-forward forecasts, then emits a research artifact only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from math import exp
from statistics import mean, pstdev
from time import perf_counter
from typing import Iterable, Mapping, Sequence

from fp.backtest.ensemble_optimizer import (
    DEFAULT_COMPETITION_ID,
    DEFAULT_SEASON_IDS,
    CachedForecast,
    _blend_channels,
    _build_cache,
    _channel_agreement,
    _fair_market_probabilities,
    _scope_rows,
)
from fp.backtest.metrics import (
    calibration_buckets_for_selection,
    expected_calibration_error,
    log_loss,
    multiclass_brier_score,
)
from fp.models.bluebook_ensemble import DEFAULT_MARKET_WEIGHTS, MARKET_CLASSES
from fp.models.calibration import temperature_scale_multiclass


EXPERIMENT_ARTIFACT = "experiments/1x2_strategy_lab/latest.json"
ONE_X_TWO_CLASSES = MARKET_CLASSES["1X2"]


@dataclass(frozen=True)
class DrawRiskModel:
    feature_names: tuple[str, ...]
    coefficients: tuple[float, ...]
    intercept: float
    model_type: str
    fallback_reason: str | None = None

    def predict(self, features: Sequence[float]) -> float:
        score = self.intercept + sum(coef * value for coef, value in zip(self.coefficients, features))
        if score >= 0:
            z = exp(-score)
            return 1.0 / (1.0 + z)
        z = exp(score)
        return z / (1.0 + z)


@dataclass(frozen=True)
class LabRule:
    rule_id: str
    min_home_probability: float
    min_away_probability: float
    min_margin: float
    min_edge: float
    max_draw_risk: float
    max_disagreement: float
    min_home_draw_ratio: float
    min_away_draw_ratio: float
    underdogs_enabled: bool = False


@dataclass(frozen=True)
class LabPick:
    match_id: str
    season_id: str
    competition_id: str
    kickoff_utc: str
    selection: str
    outcome: str
    segment: str
    probability: float
    draw_probability: float
    draw_risk_score: float
    disagreement: float
    odds: float | None
    edge: float | None
    correct: bool


def run_one_x_two_strategy_lab(
    rows: Iterable[Mapping[str, object]],
    season_ids: Iterable[str] = DEFAULT_SEASON_IDS,
    competition_id: str = DEFAULT_COMPETITION_ID,
    min_train_matches: int = 120,
    stake: float = 10.0,
    max_test_matches: int | None = None,
) -> dict:
    started = perf_counter()
    season_filter = tuple(str(season) for season in season_ids)
    scoped_rows = _scope_rows(rows, season_filter, competition_id)
    cache = _build_cache(
        scoped_rows,
        market="1X2",
        min_train_matches=min_train_matches,
        max_test_matches=max_test_matches,
    )
    if not cache:
        return {
            "run_status": "NO_DATA",
            "generated_at": datetime.now(UTC).isoformat(),
            "research_only": True,
            "artifact_contract": "experiment-only; does not modify production picks or accepted O/U and GG/NG strategies",
            "competition_id": competition_id,
            "season_ids": list(season_filter),
            "training_match_count": len(scoped_rows),
            "tested_games": 0,
            "acceptance_status": "FAILED",
            "failure_reason": "No leakage-safe 1X2 forecast cache could be built.",
        }

    optimization_cache, holdout_cache = _outer_split(cache)
    inner_train, inner_validation = _outer_split(optimization_cache)
    weights = DEFAULT_MARKET_WEIGHTS["1X2"]
    draw_model = _fit_draw_risk_model(inner_train, weights)
    temperature = _fit_temperature(inner_train, weights)
    candidate_rules = _candidate_rules()
    evaluated = [
        _evaluate_rule(
            inner_validation,
            weights=weights,
            draw_model=draw_model,
            temperature=temperature,
            rule=rule,
            stake=stake,
            min_selected=max(8, int(len(inner_validation) * 0.08)),
        )
        for rule in candidate_rules
    ]
    ranked = sorted(evaluated, key=_rule_score, reverse=True)
    best_rule = ranked[0]["_rule_object"] if ranked else _candidate_rules()[0]
    baseline = _evaluate_baseline(holdout_cache, weights, stake=stake, temperature=temperature)
    experiment = _evaluate_rule(
        holdout_cache,
        weights=weights,
        draw_model=draw_model,
        temperature=temperature,
        rule=best_rule,
        stake=stake,
        min_selected=0,
        include_picks=True,
    )
    experiment.pop("_rule_object", None)
    acceptance = _acceptance_status(experiment, baseline)
    diagnostics = _diagnostics(
        optimization_cache=optimization_cache,
        holdout_cache=holdout_cache,
        weights=weights,
        draw_model=draw_model,
        temperature=temperature,
        stake=stake,
    )
    payload = {
        "run_status": "READY",
        "generated_at": datetime.now(UTC).isoformat(),
        "research_only": True,
        "artifact_contract": "experiment-only; does not modify production picks or accepted O/U and GG/NG strategies",
        "competition_id": competition_id,
        "season_ids": list(season_filter),
        "training_match_count": len(scoped_rows),
        "tested_games": len(cache),
        "optimization_games": len(optimization_cache),
        "holdout_games": len(holdout_cache),
        "inner_train_games": len(inner_train),
        "inner_validation_games": len(inner_validation),
        "weights_source": "production_bluebook_baseline_inputs_only",
        "calibration_layer": {
            "type": "temperature_scaling_selection_only",
            "temperature": temperature,
            "scope": "1X2 lab probabilities only; production O/U and GG/NG are untouched",
        },
        "draw_risk_model": {
            "model_type": draw_model.model_type,
            "feature_names": list(draw_model.feature_names),
            "coefficients": list(draw_model.coefficients),
            "intercept": draw_model.intercept,
            "fallback_reason": draw_model.fallback_reason,
        },
        "baseline": baseline,
        "experiment": experiment,
        "diagnostics": diagnostics,
        "top_inner_rules": [_compact_rule_result(result) for result in ranked[:8]],
        "acceptance": acceptance,
        "acceptance_status": acceptance["status"],
        "notes": [
            "1X2 Strategy Lab is isolated from production picks and accepted O/U/GG strategy locks.",
            "Draw risk is used as a suppression filter, not as a forced draw-pick engine.",
            "Thresholds are tuned on an inner validation split and evaluated on an unseen holdout split.",
            "Promotion to production requires explicit approval after reviewing this artifact.",
        ],
        "runtime_seconds": perf_counter() - started,
    }
    return payload


def _outer_split(cache: list[CachedForecast]) -> tuple[list[CachedForecast], list[CachedForecast]]:
    if len(cache) <= 1:
        return cache, cache
    split_index = max(1, int(len(cache) * 0.70))
    if split_index >= len(cache):
        split_index = len(cache) - 1
    return cache[:split_index], cache[split_index:]


def _candidate_rules() -> list[LabRule]:
    rules = []
    for label, home_floor, away_floor in (
        ("v3_relaxed_a", 0.55, 0.50),
        ("v3_mid", 0.56, 0.50),
        ("v3_current_b", 0.58, 0.52),
        ("v3_strict_c", 0.60, 0.55),
    ):
        rules.extend(_candidate_rules_for_confidence(home_floor, away_floor, label=label))
    return rules


def _candidate_rules_for_confidence(home_floor: float, away_floor: float, label: str) -> list[LabRule]:
    rules = []
    for min_edge in (-0.02, 0.00, 0.02, 0.03, 0.05):
        for max_draw_risk in (0.30, 0.35, 0.38):
            for max_disagreement in (0.35, 0.50, 0.70):
                for home_ratio in (1.30, 1.40, 1.55):
                    for away_ratio in (1.20, 1.30, 1.45):
                        for min_margin in (0.015, 0.025):
                            rules.append(
                                LabRule(
                                    rule_id=(
                                        f"1x2_lab_{label}:home{home_floor:.2f}:away{away_floor:.2f}:"
                                        f"edge{min_edge:.2f}:draw{max_draw_risk:.2f}:"
                                        f"hr{home_ratio:.2f}:ar{away_ratio:.2f}:"
                                        f"margin{min_margin:.3f}:dis{max_disagreement:.2f}:underdogs_off"
                                    ),
                                    min_home_probability=home_floor,
                                    min_away_probability=away_floor,
                                    min_margin=min_margin,
                                    min_edge=min_edge,
                                    max_draw_risk=max_draw_risk,
                                    max_disagreement=max_disagreement,
                                    min_home_draw_ratio=home_ratio,
                                    min_away_draw_ratio=away_ratio,
                                )
                            )
    return rules


def _base_rule(
    rule_id: str,
    home_floor: float = 0.58,
    away_floor: float = 0.52,
    home_ratio: float = 1.40,
    away_ratio: float = 1.30,
    draw_risk: float = 0.38,
    edge: float = 0.00,
    disagreement: float = 0.70,
) -> LabRule:
    return LabRule(
        rule_id=rule_id,
        min_home_probability=home_floor,
        min_away_probability=away_floor,
        min_margin=0.025,
        min_edge=edge,
        max_draw_risk=draw_risk,
        max_disagreement=disagreement,
        min_home_draw_ratio=home_ratio,
        min_away_draw_ratio=away_ratio,
    )


def _diagnostics(
    optimization_cache: list[CachedForecast],
    holdout_cache: list[CachedForecast],
    weights: Mapping[str, float],
    draw_model: DrawRiskModel,
    temperature: float,
    stake: float,
) -> dict:
    confidence_scenarios = {
        "A_slightly_relaxed_confidence": _base_rule(
            "diagnostic:A_confidence_home0.55_away0.50",
            home_floor=0.55,
            away_floor=0.50,
            home_ratio=1.40,
            away_ratio=1.30,
            draw_risk=0.38,
        ),
        "B_current_confidence": _base_rule(
            "diagnostic:B_confidence_home0.58_away0.52",
            home_floor=0.58,
            away_floor=0.52,
            home_ratio=1.40,
            away_ratio=1.30,
            draw_risk=0.38,
        ),
        "C_stricter_confidence": _base_rule(
            "diagnostic:C_confidence_home0.60_away0.55",
            home_floor=0.60,
            away_floor=0.55,
            home_ratio=1.40,
            away_ratio=1.30,
            draw_risk=0.38,
        ),
    }
    ratio_scenarios = {
        "current_ratio_home1.40_away1.30": _base_rule(
            "diagnostic:ratio_current_home1.40_away1.30",
            home_floor=0.58,
            away_floor=0.52,
            home_ratio=1.40,
            away_ratio=1.30,
            draw_risk=0.38,
        ),
        "relaxed_ratio_home1.20_away1.10": _base_rule(
            "diagnostic:ratio_relaxed_home1.20_away1.10",
            home_floor=0.58,
            away_floor=0.52,
            home_ratio=1.20,
            away_ratio=1.10,
            draw_risk=0.38,
        ),
    }
    return {
        "purpose": (
            "Diagnose binding 1X2 gates before interpreting ROI. Scenario counts are "
            "candidate-volume diagnostics, not production promotion rules."
        ),
        "probability_distributions": {
            "optimization": _probability_distribution(optimization_cache, weights, draw_model, temperature),
            "holdout": _probability_distribution(holdout_cache, weights, draw_model, temperature),
        },
        "confidence_floor_scenarios": {
            name: _diagnostic_result(holdout_cache, weights, draw_model, temperature, rule, stake)
            for name, rule in confidence_scenarios.items()
        },
        "draw_ratio_isolation_scenarios": {
            name: _diagnostic_result(holdout_cache, weights, draw_model, temperature, rule, stake)
            for name, rule in ratio_scenarios.items()
        },
        "binding_gate_audit": _binding_gate_audit(
            holdout_cache,
            weights,
            draw_model,
            temperature,
            confidence_scenarios["B_current_confidence"],
        ),
    }


def _diagnostic_result(
    cache: list[CachedForecast],
    weights: Mapping[str, float],
    draw_model: DrawRiskModel,
    temperature: float,
    rule: LabRule,
    stake: float,
) -> dict:
    result = _evaluate_rule(
        cache,
        weights=weights,
        draw_model=draw_model,
        temperature=temperature,
        rule=rule,
        stake=stake,
        min_selected=0,
    )
    result.pop("_rule_object", None)
    return {
        "rule": result["rule"],
        "selected_bets": result["selected_bets"],
        "selection_rate": result["selection_rate"],
        "winrate": result["winrate"],
        "roi": result["roi"],
        "roi_sample_status": result["roi_sample_status"],
        "roi_interpretable": result["roi_interpretable"],
        "no_signal_reasons": result["no_signal_reasons"],
        "segment_breakdown": result["segment_breakdown"],
    }


def _probability_distribution(
    cache: list[CachedForecast],
    weights: Mapping[str, float],
    draw_model: DrawRiskModel,
    temperature: float,
) -> dict:
    rows = []
    for item in cache:
        probabilities = _probabilities(item, weights, temperature)
        selection = max(probabilities, key=probabilities.get)
        draw_risk = draw_model.predict(_draw_features(item, weights))
        rows.append(
            {
                "home": probabilities.get("HOME", 0.0),
                "draw": probabilities.get("DRAW", 0.0),
                "away": probabilities.get("AWAY", 0.0),
                "top": probabilities.get(selection, 0.0),
                "draw_risk": draw_risk,
            }
        )
    return {
        "games": len(rows),
        "home_probability": _distribution_stats([row["home"] for row in rows]),
        "draw_probability": _distribution_stats([row["draw"] for row in rows]),
        "away_probability": _distribution_stats([row["away"] for row in rows]),
        "top_probability": _distribution_stats([row["top"] for row in rows]),
        "draw_risk": _distribution_stats([row["draw_risk"] for row in rows]),
        "threshold_counts": {
            "home_gte_0_55": sum(1 for row in rows if row["home"] >= 0.55),
            "home_gte_0_58": sum(1 for row in rows if row["home"] >= 0.58),
            "home_gte_0_60": sum(1 for row in rows if row["home"] >= 0.60),
            "away_gte_0_50": sum(1 for row in rows if row["away"] >= 0.50),
            "away_gte_0_52": sum(1 for row in rows if row["away"] >= 0.52),
            "away_gte_0_55": sum(1 for row in rows if row["away"] >= 0.55),
            "draw_risk_lte_0_38": sum(1 for row in rows if row["draw_risk"] <= 0.38),
        },
        "histograms": {
            "home": _histogram([row["home"] for row in rows]),
            "draw": _histogram([row["draw"] for row in rows]),
            "away": _histogram([row["away"] for row in rows]),
            "draw_risk": _histogram([row["draw_risk"] for row in rows]),
        },
    }


def _distribution_stats(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"min": None, "mean": None, "max": None}
    ordered = sorted(values)
    return {
        "min": ordered[0],
        "mean": mean(ordered),
        "p25": _percentile(ordered, 0.25),
        "p50": _percentile(ordered, 0.50),
        "p75": _percentile(ordered, 0.75),
        "max": ordered[-1],
    }


def _percentile(ordered: list[float], quantile: float) -> float:
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * quantile)))
    return ordered[index]


def _histogram(values: list[float]) -> dict[str, int]:
    bins = {
        "0.00-0.20": 0,
        "0.20-0.30": 0,
        "0.30-0.38": 0,
        "0.38-0.45": 0,
        "0.45-0.52": 0,
        "0.52-0.58": 0,
        "0.58-0.65": 0,
        "0.65-1.00": 0,
    }
    for value in values:
        if value < 0.20:
            bins["0.00-0.20"] += 1
        elif value < 0.30:
            bins["0.20-0.30"] += 1
        elif value < 0.38:
            bins["0.30-0.38"] += 1
        elif value < 0.45:
            bins["0.38-0.45"] += 1
        elif value < 0.52:
            bins["0.45-0.52"] += 1
        elif value < 0.58:
            bins["0.52-0.58"] += 1
        elif value < 0.65:
            bins["0.58-0.65"] += 1
        else:
            bins["0.65-1.00"] += 1
    return bins


def _binding_gate_audit(
    cache: list[CachedForecast],
    weights: Mapping[str, float],
    draw_model: DrawRiskModel,
    temperature: float,
    rule: LabRule,
) -> dict:
    stages = {
        "available_games": len(cache),
        "non_draw_top_label": 0,
        "margin_pass": 0,
        "draw_risk_pass": 0,
        "disagreement_pass": 0,
        "market_odds_present": 0,
        "market_edge_pass": 0,
        "confidence_pass": 0,
        "selected_draw_ratio_pass": 0,
        "final_candidates": 0,
    }
    for item in cache:
        probabilities = _probabilities(item, weights, temperature)
        ordered = sorted(probabilities.items(), key=lambda pair: pair[1], reverse=True)
        selection, probability = ordered[0]
        runner_up = ordered[1][1] if len(ordered) > 1 else 0.0
        if selection == "DRAW":
            continue
        stages["non_draw_top_label"] += 1
        if probability - runner_up < rule.min_margin:
            continue
        stages["margin_pass"] += 1
        draw_risk = draw_model.predict(_draw_features(item, weights))
        if draw_risk > rule.max_draw_risk:
            continue
        stages["draw_risk_pass"] += 1
        _, agreement = _channel_agreement(item.channels, selection)
        if 1.0 - agreement > rule.max_disagreement:
            continue
        stages["disagreement_pass"] += 1
        odds = item.odds.get(selection)
        if odds is None:
            continue
        stages["market_odds_present"] += 1
        if probability * odds - 1.0 < rule.min_edge:
            continue
        stages["market_edge_pass"] += 1
        if selection == "HOME" and probability < rule.min_home_probability:
            continue
        if selection == "AWAY" and probability < rule.min_away_probability:
            continue
        stages["confidence_pass"] += 1
        draw = max(0.01, probabilities.get("DRAW", 0.0), draw_risk)
        ratio = probability / draw
        if selection == "HOME" and ratio < rule.min_home_draw_ratio:
            continue
        if selection == "AWAY" and ratio < rule.min_away_draw_ratio:
            continue
        stages["selected_draw_ratio_pass"] += 1
        stages["final_candidates"] += 1
    return stages


def _fit_draw_risk_model(cache: list[CachedForecast], weights: Mapping[str, float]) -> DrawRiskModel:
    feature_names = _draw_feature_names()
    features = [_draw_features(item, weights) for item in cache]
    labels = [1 if item.outcome == "DRAW" else 0 for item in cache]
    if len(set(labels)) < 2 or len(labels) < 12:
        return _fallback_draw_model(feature_names, "not enough draw/non-draw history for logistic regression")
    try:
        from sklearn.linear_model import LogisticRegression

        model = LogisticRegression(max_iter=1000, random_state=17)
        model.fit(features, labels)
        return DrawRiskModel(
            feature_names=feature_names,
            coefficients=tuple(float(value) for value in model.coef_[0]),
            intercept=float(model.intercept_[0]),
            model_type="logistic_regression_natural_frequency",
        )
    except Exception as exc:  # pragma: no cover - defensive fallback for minimal environments
        return _fallback_draw_model(feature_names, f"sklearn logistic regression unavailable: {exc}")


def _fit_temperature(cache: list[CachedForecast], weights: Mapping[str, float]) -> float:
    if not cache:
        return 1.0
    candidates = (0.85, 1.0, 1.15, 1.30, 1.50, 1.75, 2.0)
    scored = []
    outcomes = [item.outcome for item in cache]
    for temperature in candidates:
        probability_rows = [_probabilities(item, weights, temperature) for item in cache]
        scored.append((log_loss(probability_rows, outcomes), temperature))
    return min(scored, key=lambda pair: pair[0])[1]


def _probabilities(
    item: CachedForecast,
    weights: Mapping[str, float],
    temperature: float = 1.0,
) -> dict[str, float]:
    probabilities = _blend_channels(item.channels, weights, ONE_X_TWO_CLASSES)
    if abs(temperature - 1.0) < 1e-9:
        return probabilities
    return temperature_scale_multiclass(probabilities, temperature=temperature)


def _fallback_draw_model(feature_names: tuple[str, ...], reason: str) -> DrawRiskModel:
    return DrawRiskModel(
        feature_names=feature_names,
        coefficients=(2.4, 1.6, 1.4, -1.2, -0.8, 0.8, 1.0, 0.4),
        intercept=-1.6,
        model_type="heuristic_logistic_fallback",
        fallback_reason=reason,
    )


def _draw_feature_names() -> tuple[str, ...]:
    return (
        "ensemble_draw_probability",
        "average_channel_draw_probability",
        "fair_market_draw_probability",
        "top_probability",
        "top_margin",
        "ensemble_disagreement",
        "tight_strength_proxy",
        "draw_probability_spread",
    )


def _draw_features(item: CachedForecast, weights: Mapping[str, float]) -> list[float]:
    probabilities = _probabilities(item, weights)
    ordered = sorted(probabilities.values(), reverse=True)
    top_probability = ordered[0]
    top_margin = ordered[0] - ordered[1] if len(ordered) > 1 else 0.0
    draw_values = [channel.get("DRAW", 0.0) for channel in item.channels.values() if channel]
    avg_channel_draw = mean(draw_values) if draw_values else probabilities.get("DRAW", 0.0)
    draw_spread = pstdev(draw_values) if len(draw_values) > 1 else 0.0
    fair_market_draw = _fair_market_probabilities(item.odds).get("DRAW", 0.0)
    _, agreement = _channel_agreement(item.channels, max(probabilities, key=probabilities.get))
    home_away_gap = abs(probabilities.get("HOME", 0.0) - probabilities.get("AWAY", 0.0))
    return [
        probabilities.get("DRAW", 0.0),
        avg_channel_draw,
        fair_market_draw,
        top_probability,
        top_margin,
        1.0 - agreement,
        1.0 - min(1.0, home_away_gap * 2.0),
        draw_spread,
    ]


def _evaluate_baseline(
    cache: list[CachedForecast],
    weights: Mapping[str, float],
    stake: float,
    temperature: float = 1.0,
) -> dict:
    picks = []
    selected_rows = []
    for item in cache:
        probabilities = _probabilities(item, weights, temperature)
        selection = max(probabilities, key=probabilities.get)
        picks.append(_pick_from_item(item, probabilities, selection, "BASELINE_TOP_LABEL", None))
        selected_rows.append(probabilities)
    return _summarize_picks(cache, picks, weights, stake=stake, selected_probability_rows=selected_rows)


def _evaluate_rule(
    cache: list[CachedForecast],
    weights: Mapping[str, float],
    draw_model: DrawRiskModel,
    temperature: float,
    rule: LabRule,
    stake: float,
    min_selected: int,
    include_picks: bool = False,
) -> dict:
    picks = []
    selected_rows = []
    no_signal_reasons: dict[str, int] = {}
    for item in cache:
        probabilities = _probabilities(item, weights, temperature)
        ordered = sorted(probabilities.items(), key=lambda pair: pair[1], reverse=True)
        selection, probability = ordered[0]
        runner_up = ordered[1][1] if len(ordered) > 1 else 0.0
        draw_risk = draw_model.predict(_draw_features(item, weights))
        _, agreement = _channel_agreement(item.channels, selection)
        disagreement = 1.0 - agreement
        odds = item.odds.get(selection)
        edge = probability * odds - 1.0 if odds is not None else None
        segment, reason = _segment_for_pick(
            probabilities=probabilities,
            selection=selection,
            probability=probability,
            margin=probability - runner_up,
            draw_risk=draw_risk,
            disagreement=disagreement,
            edge=edge,
            rule=rule,
        )
        if segment == "NO_SIGNAL":
            no_signal_reasons[reason] = no_signal_reasons.get(reason, 0) + 1
            continue
        picks.append(_pick_from_item(item, probabilities, selection, segment, draw_risk))
        selected_rows.append(probabilities)
    summary = _summarize_picks(cache, picks, weights, stake=stake, selected_probability_rows=selected_rows)
    summary["_rule_object"] = rule
    summary["rule"] = _rule_dict(rule)
    summary["no_signal_reasons"] = no_signal_reasons
    summary["objective_score"] = _rule_score(summary, min_selected=min_selected)
    if include_picks:
        summary["sample_picks"] = [_pick_dict(pick) for pick in picks[:50]]
    return summary


def _segment_for_pick(
    probabilities: Mapping[str, float],
    selection: str,
    probability: float,
    margin: float,
    draw_risk: float,
    disagreement: float,
    edge: float | None,
    rule: LabRule,
) -> tuple[str, str]:
    if probabilities.get("DRAW", 0.0) >= max(probabilities.values()):
        return "NO_SIGNAL", "draw_is_argmax"
    if margin < rule.min_margin:
        return "NO_SIGNAL", "low_margin"
    if draw_risk > rule.max_draw_risk:
        return "NO_SIGNAL", "high_draw_risk"
    if disagreement > rule.max_disagreement:
        return "NO_SIGNAL", "model_disagreement"
    if edge is None:
        return "NO_SIGNAL", "missing_market_odds"
    if edge < rule.min_edge:
        return "NO_SIGNAL", "market_edge_too_small"
    home = probabilities.get("HOME", 0.0)
    away = probabilities.get("AWAY", 0.0)
    draw = max(0.01, probabilities.get("DRAW", 0.0), draw_risk)
    selected_draw_ratio = probability / draw
    if selection == "HOME" and probability < rule.min_home_probability:
        return "NO_SIGNAL", "low_home_confidence"
    if selection == "AWAY" and probability < rule.min_away_probability:
        return "NO_SIGNAL", "low_away_confidence"
    if selection == "HOME" and selected_draw_ratio < rule.min_home_draw_ratio:
        return "NO_SIGNAL", "home_draw_ratio_too_low"
    if selection == "AWAY" and selected_draw_ratio < rule.min_away_draw_ratio:
        return "NO_SIGNAL", "away_draw_ratio_too_low"
    if max(home, away) >= 0.60 and draw_risk <= min(rule.max_draw_risk, 0.30):
        return "NON_DRAW_FAVORITE_LOW_DRAW_RISK", "selected"
    if selection == "HOME":
        return "HOME_FAVORITE_VALUE", "selected"
    if selection == "AWAY":
        return "AWAY_FAVORITE_VALUE", "selected"
    if rule.underdogs_enabled:
        return "UNDERDOG_VALUE_STRICT", "selected"
    return "NO_SIGNAL", "underdogs_suspended"


def _pick_from_item(
    item: CachedForecast,
    probabilities: Mapping[str, float],
    selection: str,
    segment: str,
    draw_risk: float | None,
) -> LabPick:
    odds = item.odds.get(selection)
    probability = probabilities.get(selection, 0.0)
    _, agreement = _channel_agreement(item.channels, selection)
    return LabPick(
        match_id=item.match_id,
        season_id=item.season_id,
        competition_id=item.competition_id,
        kickoff_utc=item.kickoff_utc,
        selection=selection,
        outcome=item.outcome,
        segment=segment,
        probability=probability,
        draw_probability=probabilities.get("DRAW", 0.0),
        draw_risk_score=draw_risk if draw_risk is not None else 0.0,
        disagreement=1.0 - agreement,
        odds=odds,
        edge=probability * odds - 1.0 if odds is not None else None,
        correct=item.outcome == selection,
    )


def _summarize_picks(
    cache: list[CachedForecast],
    picks: list[LabPick],
    weights: Mapping[str, float],
    stake: float,
    selected_probability_rows: list[Mapping[str, float]] | None = None,
) -> dict:
    probability_rows = [_blend_channels(item.channels, weights, ONE_X_TWO_CLASSES) for item in cache]
    outcomes = [item.outcome for item in cache]
    selected_rows = selected_probability_rows or []
    selected_outcomes = [pick.outcome for pick in picks]
    correct = sum(1 for pick in picks if pick.correct)
    staked = sum(stake for pick in picks if pick.odds is not None)
    profit_loss = sum(
        stake * (pick.odds - 1.0) if pick.correct and pick.odds is not None else -stake
        for pick in picks
        if pick.odds is not None
    )
    calibration = _calibration_summary(selected_rows or probability_rows, selected_outcomes or outcomes)
    roi = profit_loss / staked if staked > 0 else None
    roi_sample_status = _roi_sample_status(len(picks))
    return {
        "available_games": len(cache),
        "selected_bets": len(picks),
        "selection_rate": len(picks) / len(cache) if cache else 0.0,
        "correct": correct,
        "winrate": correct / len(picks) if picks else None,
        "roi": roi,
        "roi_sample_status": roi_sample_status,
        "roi_interpretable": roi is not None and roi_sample_status == "INTERPRETABLE",
        "staked": staked,
        "profit_loss": profit_loss,
        "brier": multiclass_brier_score(selected_rows or probability_rows, selected_outcomes or outcomes, ONE_X_TWO_CLASSES),
        "log_loss": log_loss(selected_rows or probability_rows, selected_outcomes or outcomes),
        "ece": calibration["ece"],
        "calibration": calibration,
        "segment_breakdown": _segment_breakdown(picks),
    }


def _calibration_summary(probability_rows: list[Mapping[str, float]], outcomes: list[str]) -> dict:
    per_class = {}
    ece_values = []
    for label in ONE_X_TWO_CLASSES:
        buckets = calibration_buckets_for_selection(probability_rows, outcomes, label)
        ece = expected_calibration_error(buckets)
        ece_values.append(ece)
        per_class[label] = {
            "ece": ece,
            "buckets": [
                {
                    "lower": bucket.lower,
                    "upper": bucket.upper,
                    "count": bucket.count,
                    "mean_predicted": bucket.mean_predicted,
                    "observed_rate": bucket.observed_rate,
                    "calibration_gap": bucket.calibration_gap,
                }
                for bucket in buckets
            ],
        }
    return {"ece": mean(ece_values) if ece_values else 0.0, "per_class": per_class}


def _segment_breakdown(picks: list[LabPick]) -> dict[str, dict[str, float | int | None]]:
    segments = sorted({pick.segment for pick in picks})
    return {
        segment: {
            "selected_bets": len(segment_picks),
            "correct": sum(1 for pick in segment_picks if pick.correct),
            "winrate": (
                sum(1 for pick in segment_picks if pick.correct) / len(segment_picks)
                if segment_picks
                else None
            ),
            "roi": _segment_roi(segment_picks),
        }
        for segment in segments
        for segment_picks in [[pick for pick in picks if pick.segment == segment]]
    }


def _segment_roi(picks: list[LabPick], stake: float = 10.0) -> float | None:
    staked = sum(stake for pick in picks if pick.odds is not None)
    if staked <= 0:
        return None
    profit = sum(
        stake * (pick.odds - 1.0) if pick.correct and pick.odds is not None else -stake
        for pick in picks
        if pick.odds is not None
    )
    return profit / staked


def _roi_sample_status(selected_bets: int) -> str:
    if selected_bets < 40:
        return "INSUFFICIENT_SAMPLE"
    if selected_bets < 80:
        return "DIRECTIONAL_ONLY"
    return "INTERPRETABLE"


def _rule_score(result: dict, min_selected: int = 0) -> float:
    selected = int(result.get("selected_bets") or 0)
    winrate = result.get("winrate")
    roi = result.get("roi")
    ece = float(result.get("ece") or 0.0)
    if selected <= 0 or winrate is None:
        return -999.0
    if min_selected and selected < min_selected:
        return -100.0 + float(winrate) + min(0.10, selected / max(1, min_selected) * 0.10)
    return float(winrate) + max(-0.20, min(0.20, float(roi or 0.0))) - ece


def _acceptance_status(experiment: dict, baseline: dict) -> dict:
    selected = int(experiment.get("selected_bets") or 0)
    winrate = experiment.get("winrate")
    roi = experiment.get("roi")
    ece = float(experiment.get("ece") or 0.0)
    brier_ok = float(experiment.get("brier") or 999.0) <= float(baseline.get("brier") or 999.0)
    log_loss_ok = float(experiment.get("log_loss") or 999.0) <= float(baseline.get("log_loss") or 999.0)
    checks = {
        "winrate_at_least_55": winrate is not None and winrate >= 0.55,
        "roi_positive": roi is not None and roi > 0.0,
        "ece_at_most_03": ece <= 0.03,
        "brier_not_worse_than_baseline": brier_ok,
        "log_loss_not_worse_than_baseline": log_loss_ok,
        "experimental_volume_at_least_80": selected >= 80,
        "production_volume_at_least_200": selected >= 200,
        "production_winrate_at_least_58": winrate is not None and winrate >= 0.58,
        "production_roi_at_least_2pct": roi is not None and roi >= 0.02,
        "production_ece_at_most_025": ece <= 0.025,
        "roi_sample_interpretable": experiment.get("roi_sample_status") == "INTERPRETABLE",
    }
    if all(
        checks[key]
        for key in (
            "production_volume_at_least_200",
            "production_winrate_at_least_58",
            "production_roi_at_least_2pct",
            "production_ece_at_most_025",
            "roi_sample_interpretable",
            "brier_not_worse_than_baseline",
            "log_loss_not_worse_than_baseline",
        )
    ):
        status = "PRODUCTION_READY_CANDIDATE"
    elif all(
        checks[key]
        for key in (
            "winrate_at_least_55",
            "roi_positive",
            "ece_at_most_03",
            "brier_not_worse_than_baseline",
            "log_loss_not_worse_than_baseline",
            "experimental_volume_at_least_80",
            "roi_sample_interpretable",
        )
    ):
        status = "EXPERIMENTAL_CANDIDATE"
    else:
        status = "FAILED"
    warnings = []
    if selected < 200:
        warnings.append("Selected 1X2 volume is below the production-promotion volume requirement.")
    if selected < 40:
        warnings.append(
            "INSUFFICIENT SAMPLE: ROI is recorded for accounting but is not interpretable below 40 selected bets."
        )
    return {"status": status, "checks": checks, "warnings": warnings}


def _compact_rule_result(result: dict) -> dict:
    return {
        "rule": result["rule"],
        "selected_bets": result["selected_bets"],
        "winrate": result["winrate"],
        "roi": result["roi"],
        "ece": result["ece"],
        "objective_score": result["objective_score"],
        "segment_breakdown": result["segment_breakdown"],
    }


def _rule_dict(rule: LabRule) -> dict:
    return {
        "rule_id": rule.rule_id,
        "min_home_probability": rule.min_home_probability,
        "min_away_probability": rule.min_away_probability,
        "min_margin": rule.min_margin,
        "min_edge": rule.min_edge,
        "max_draw_risk": rule.max_draw_risk,
        "max_disagreement": rule.max_disagreement,
        "min_home_draw_ratio": rule.min_home_draw_ratio,
        "min_away_draw_ratio": rule.min_away_draw_ratio,
        "underdogs_enabled": rule.underdogs_enabled,
    }


def _pick_dict(pick: LabPick) -> dict:
    return {
        "match_id": pick.match_id,
        "season_id": pick.season_id,
        "competition_id": pick.competition_id,
        "kickoff_utc": pick.kickoff_utc,
        "selection": pick.selection,
        "outcome": pick.outcome,
        "segment": pick.segment,
        "probability": pick.probability,
        "draw_probability": pick.draw_probability,
        "draw_risk_score": pick.draw_risk_score,
        "disagreement": pick.disagreement,
        "odds": pick.odds,
        "edge": pick.edge,
        "correct": pick.correct,
    }
