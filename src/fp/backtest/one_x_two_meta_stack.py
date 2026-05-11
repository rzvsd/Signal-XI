"""Isolated 1X2 meta-stack research scenario.

This experiment is deliberately not part of production selection. It asks a
single research question: does Signal XI add 1X2 signal beyond the market on
the exact same selected matches?
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from math import log, sqrt
from statistics import mean, pstdev
from time import perf_counter
from typing import Iterable, Mapping, Sequence

from fp.backtest.ensemble_optimizer import (
    DEFAULT_COMPETITION_ID,
    DEFAULT_SEASON_IDS,
    CachedForecast,
    _blend_channels,
    _build_cache,
    _fair_market_probabilities,
    _scope_rows,
)
from fp.backtest.metrics import calibration_buckets_for_selection, log_loss, multiclass_brier_score
from fp.models.base import normalize_probabilities
from fp.models.bluebook_ensemble import DEFAULT_MARKET_WEIGHTS, MARKET_CLASSES
from fp.models.calibration import temperature_scale_multiclass


META_STACK_ARTIFACT = "experiments/1x2_meta_stack/latest.json"
META_STACK_SUMMARY = "experiments/1x2_meta_stack/latest_summary.md"
META_STACK_ACCEPTED_CSV = "experiments/1x2_meta_stack/accepted_bets.csv"
META_STACK_REJECTED_CSV = "experiments/1x2_meta_stack/rejected_matches.csv"
META_STACK_BASELINE_CSV = "experiments/1x2_meta_stack/baseline_comparison.csv"
META_STACK_CALIBRATION_CSV = "experiments/1x2_meta_stack/calibration_by_segment.csv"

ONE_X_TWO_CLASSES = MARKET_CLASSES["1X2"]
DECISION_TIME = "6h_pre_kickoff"
STAKE = 10.0


@dataclass(frozen=True)
class MetaStackConfig:
    min_ev: float = 0.00
    min_market_edge: float = 0.00
    max_entropy: float = 1.02
    min_top_margin: float = 0.035
    max_draw_risk: float = 0.38
    min_selected_draw_margin: float = 0.08
    max_disagreement: float = 0.55
    min_data_quality: float = 0.60
    min_home_probability: float = 0.54
    min_away_probability: float = 0.49
    longshots_enabled: bool = False


@dataclass(frozen=True)
class MetaStackModels:
    temperature: float
    stacker_type: str
    stacker_classes: tuple[str, ...]
    draw_model_type: str
    fallback_reasons: tuple[str, ...]
    stacker: object | None = None
    draw_model: object | None = None


def run_one_x_two_meta_stack(
    rows: Iterable[Mapping[str, object]],
    season_ids: Iterable[str] = DEFAULT_SEASON_IDS,
    competition_id: str = DEFAULT_COMPETITION_ID,
    min_train_matches: int = 120,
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
        return _no_data_payload(scoped_rows, season_filter, competition_id, started)

    optimization_cache, holdout_cache = _outer_split(cache)
    inner_train, inner_validation = _outer_split(optimization_cache)
    models = _fit_models(inner_train)
    config = _choose_config(inner_validation, models)
    baseline = _baseline_suite(holdout_cache, models)
    full = _evaluate_scenario(holdout_cache, models, config, scenario="full_meta_stack", include_rows=True)
    ablations = {
        "full_meta_stack": full["summary"],
        "no_market_meta_stack": _evaluate_scenario(
            holdout_cache, models, config, scenario="no_market_meta_stack"
        )["summary"],
        "market_only_stack": _evaluate_scenario(
            holdout_cache, models, config, scenario="market_only_stack"
        )["summary"],
        "no_draw_head_stack": _evaluate_scenario(
            holdout_cache, models, config, scenario="no_draw_head_stack"
        )["summary"],
        "no_segmentation_stack": _evaluate_scenario(
            holdout_cache, models, config, scenario="no_segmentation_stack"
        )["summary"],
        "no_calibration_stack": _evaluate_scenario(
            holdout_cache, models, config, scenario="no_calibration_stack"
        )["summary"],
    }
    robustness = _robustness(full["accepted"])
    same_selection = _same_selection_market_comparison(full["accepted"])
    status = _status(full["summary"], baseline, same_selection, robustness, ablations)
    payload = {
        "experiment": "1x2_meta_stack",
        "run_status": "READY",
        "status": status["status"],
        "generated_at": datetime.now(UTC).isoformat(),
        "research_only": True,
        "artifact_contract": (
            "research-only; does not change production predictions, Monday scheduler, "
            "Bluebook production weights, accepted O/U 2.5, or GG/NG strategy locks"
        ),
        "decision_time": DECISION_TIME,
        "closing_odds_policy": "Closing odds may be used only for evaluation/CLV, never as model features.",
        "competition_id": competition_id,
        "season_ids": list(season_filter),
        "training_match_count": len(scoped_rows),
        "tested_games": len(cache),
        "optimization_games": len(optimization_cache),
        "holdout_games": len(holdout_cache),
        "inner_train_games": len(inner_train),
        "inner_validation_games": len(inner_validation),
        "config": _config_dict(config),
        "models": {
            "temperature": models.temperature,
            "stacker_type": models.stacker_type,
            "stacker_classes": list(models.stacker_classes),
            "draw_model_type": models.draw_model_type,
            "fallback_reasons": list(models.fallback_reasons),
        },
        "baselines": baseline,
        "model_quality": full["model_quality"],
        "betting_quality": full["summary"],
        "same_selection_market": same_selection,
        "ablation_tests": ablations,
        "robustness_tests": robustness,
        "segment_breakdown": full["segment_breakdown"],
        "odds_band_breakdown": full["odds_band_breakdown"],
        "league_breakdown": full["league_breakdown"],
        "accepted": full["accepted"][:250],
        "rejected": full["rejected"][:250],
        "artifact_files": {
            "json": META_STACK_ARTIFACT,
            "summary": META_STACK_SUMMARY,
            "accepted_bets_csv": META_STACK_ACCEPTED_CSV,
            "rejected_matches_csv": META_STACK_REJECTED_CSV,
            "baseline_comparison_csv": META_STACK_BASELINE_CSV,
            "calibration_by_segment_csv": META_STACK_CALIBRATION_CSV,
        },
        "promotion_reasons": status["promotion_reasons"],
        "failure_reasons": status["failure_reasons"],
        "warnings": status["warnings"],
        "notes": [
            "This is a new testing scenario, not a live 1X2 strategy.",
            "NO_SIGNAL is a final decision, while primary_segment and risk_flags explain match shape.",
            "Same-selection market baselines are the crown test: they score the market on exactly our selected matches.",
            "No experimental result may be promoted into Monday predictions without explicit approval.",
        ],
        "runtime_seconds": perf_counter() - started,
        "_csv_rows": {
            "accepted_bets": full["accepted"],
            "rejected_matches": full["rejected"],
            "baseline_comparison": _baseline_rows(baseline, full["summary"], same_selection),
            "calibration_by_segment": _calibration_rows(full["accepted"]),
        },
        "_summary_markdown": render_meta_stack_summary,
    }
    return payload


def render_meta_stack_summary(payload: Mapping[str, object]) -> str:
    betting = dict(payload.get("betting_quality") or {})
    baselines = dict(payload.get("baselines") or {})
    same = dict(payload.get("same_selection_market") or {})
    lines = [
        "# Signal XI 1X2 Meta-Stack Research Scenario",
        "",
        f"Status: **{payload.get('status')}**",
        "",
        "This report is research-only. It is not wired into production or Monday predictions.",
        "",
        "## Selected Strategy",
        "",
        f"- Selected bets: {betting.get('selected_bets')}",
        f"- Winrate: {_pct(betting.get('winrate'))}",
        f"- ROI: {_pct(betting.get('roi'))}",
        f"- Average odds: {_fmt(betting.get('average_odds'))}",
        f"- Break-even winrate: {_pct(betting.get('break_even_winrate'))}",
        f"- Winrate above break-even: {_pct(betting.get('winrate_above_break_even'))}",
        f"- ECE: {_fmt(betting.get('ece'))}",
        "",
        "## Market Crown Test",
        "",
        f"- Same-selection market favorite winrate: {_pct(same.get('market_favorite_winrate'))}",
        f"- Same-selection market ROI: {_pct(same.get('market_roi'))}",
        f"- Signal ROI edge over same-selection market: {_pct(same.get('roi_delta_vs_market'))}",
        "",
        "## Baselines",
        "",
    ]
    for name, row in baselines.items():
        if isinstance(row, Mapping):
            lines.append(
                f"- {name}: brier {_fmt(row.get('brier'))}, log loss {_fmt(row.get('log_loss'))}, "
                f"winrate {_pct(row.get('winrate'))}, ROI {_pct(row.get('roi'))}"
            )
    lines.extend(["", "## Status Reasons", ""])
    for reason in payload.get("failure_reasons") or []:
        lines.append(f"- {reason}")
    for reason in payload.get("promotion_reasons") or []:
        lines.append(f"- {reason}")
    return "\n".join(lines) + "\n"


def _no_data_payload(
    scoped_rows: list[Mapping[str, object]],
    season_filter: tuple[str, ...],
    competition_id: str,
    started: float,
) -> dict:
    return {
        "experiment": "1x2_meta_stack",
        "run_status": "NO_DATA",
        "status": "FAILED",
        "generated_at": datetime.now(UTC).isoformat(),
        "research_only": True,
        "decision_time": DECISION_TIME,
        "competition_id": competition_id,
        "season_ids": list(season_filter),
        "training_match_count": len(scoped_rows),
        "tested_games": 0,
        "failure_reasons": ["No leakage-safe 1X2 forecast cache could be built."],
        "runtime_seconds": perf_counter() - started,
        "_csv_rows": {
            "accepted_bets": [],
            "rejected_matches": [],
            "baseline_comparison": [],
            "calibration_by_segment": [],
        },
        "_summary_markdown": render_meta_stack_summary,
    }


def _outer_split(cache: list[CachedForecast]) -> tuple[list[CachedForecast], list[CachedForecast]]:
    if len(cache) <= 1:
        return cache, cache
    split_index = max(1, int(len(cache) * 0.70))
    if split_index >= len(cache):
        split_index = len(cache) - 1
    return cache[:split_index], cache[split_index:]


def _fit_models(cache: list[CachedForecast]) -> MetaStackModels:
    temperature = _fit_temperature(cache)
    fallback_reasons: list[str] = []
    stacker = None
    draw_model = None
    stacker_type = "fallback_weighted_bluebook_market_blend"
    draw_model_type = "fallback_heuristic_draw_risk"
    if cache:
        try:
            from sklearn.linear_model import LogisticRegression
            from sklearn.pipeline import Pipeline
            from sklearn.preprocessing import StandardScaler

            stacker = Pipeline(
                [
                    ("scale", StandardScaler()),
                    (
                        "model",
                        LogisticRegression(
                            max_iter=1000,
                            C=0.55,
                            random_state=31,
                        ),
                    ),
                ]
            )
            stacker.fit([_feature_vector(item, use_market=True) for item in cache], [item.outcome for item in cache])
            stacker_type = "regularized_multinomial_logistic_softmax"
        except Exception as exc:  # pragma: no cover - only used in stripped-down environments
            fallback_reasons.append(f"stacker unavailable: {exc}")
            stacker = None
        try:
            from sklearn.linear_model import LogisticRegression
            from sklearn.pipeline import Pipeline
            from sklearn.preprocessing import StandardScaler

            labels = [1 if item.outcome == "DRAW" else 0 for item in cache]
            if len(set(labels)) >= 2:
                draw_model = Pipeline(
                    [
                        ("scale", StandardScaler()),
                        ("model", LogisticRegression(max_iter=1000, C=0.70, random_state=37)),
                    ]
                )
                draw_model.fit([_draw_feature_vector(item) for item in cache], labels)
                draw_model_type = "regularized_logistic_draw_vs_non_draw"
            else:
                fallback_reasons.append("draw head has only one class in training cache")
        except Exception as exc:  # pragma: no cover - only used in stripped-down environments
            fallback_reasons.append(f"draw head unavailable: {exc}")
            draw_model = None
    else:
        fallback_reasons.append("empty training cache")
    return MetaStackModels(
        temperature=temperature,
        stacker_type=stacker_type,
        stacker_classes=tuple(getattr(stacker, "classes_", ONE_X_TWO_CLASSES)) if stacker is not None else ONE_X_TWO_CLASSES,
        draw_model_type=draw_model_type,
        fallback_reasons=tuple(fallback_reasons),
        stacker=stacker,
        draw_model=draw_model,
    )


def _choose_config(cache: list[CachedForecast], models: MetaStackModels) -> MetaStackConfig:
    candidates = [
        MetaStackConfig(max_entropy=1.04, min_top_margin=0.025, max_disagreement=0.65, min_home_probability=0.52),
        MetaStackConfig(),
        MetaStackConfig(min_ev=0.02, min_market_edge=0.01, max_entropy=0.98, min_top_margin=0.045),
        MetaStackConfig(min_ev=0.04, min_market_edge=0.02, max_entropy=0.94, min_top_margin=0.055),
    ]
    scored = []
    for config in candidates:
        result = _evaluate_scenario(cache, models, config, scenario="full_meta_stack")
        summary = result["summary"]
        selected = int(summary.get("selected_bets") or 0)
        winrate = float(summary.get("winrate") or 0.0)
        roi = float(summary.get("roi") or 0.0)
        brier = float(summary.get("brier") or 9.0)
        score = winrate + max(-0.15, min(0.15, roi)) - brier * 0.08
        if selected < max(5, int(len(cache) * 0.04)):
            score -= 0.40
        scored.append((score, config))
    return max(scored, key=lambda item: item[0])[1] if scored else MetaStackConfig()


def _fit_temperature(cache: list[CachedForecast]) -> float:
    if not cache:
        return 1.0
    weights = DEFAULT_MARKET_WEIGHTS["1X2"]
    candidates = (0.85, 1.0, 1.15, 1.30, 1.50, 1.75, 2.0)
    outcomes = [item.outcome for item in cache]
    scored = []
    for temperature in candidates:
        rows = [temperature_scale_multiclass(_blend_channels(item.channels, weights, ONE_X_TWO_CLASSES), temperature) for item in cache]
        scored.append((log_loss(rows, outcomes), temperature))
    return min(scored, key=lambda item: item[0])[1]


def _evaluate_scenario(
    cache: list[CachedForecast],
    models: MetaStackModels,
    config: MetaStackConfig,
    scenario: str,
    include_rows: bool = False,
) -> dict:
    accepted = []
    rejected = []
    probability_rows = []
    outcomes = []
    for item in cache:
        probabilities = _scenario_probabilities(item, models, scenario)
        probability_rows.append(probabilities)
        outcomes.append(item.outcome)
        decision = _decision(item, probabilities, models, config, scenario)
        if decision["decision"] == "NO_SIGNAL":
            rejected.append(decision)
        else:
            accepted.append(decision)
    summary = _betting_summary(cache, accepted, probability_rows, outcomes)
    summary["scenario"] = scenario
    return {
        "summary": summary,
        "model_quality": _model_quality(probability_rows, outcomes),
        "accepted": accepted if include_rows else [],
        "rejected": rejected if include_rows else [],
        "segment_breakdown": _group_breakdown(accepted, "primary_segment"),
        "odds_band_breakdown": _group_breakdown(accepted, "odds_band"),
        "league_breakdown": _group_breakdown(accepted, "competition_id"),
    }


def _scenario_probabilities(item: CachedForecast, models: MetaStackModels, scenario: str) -> dict[str, float]:
    if scenario == "market_only_stack":
        return _market_probabilities(item)
    if models.stacker is not None and scenario != "no_market_meta_stack":
        probabilities = _predict_stacker(item, models, use_market=True)
    elif models.stacker is not None and scenario == "no_market_meta_stack":
        # Keep dimensions stable by neutralizing market features instead of using
        # a separately fitted model; this is an ablation, not a production model.
        probabilities = _predict_stacker(item, models, use_market=False)
    else:
        probabilities = _bluebook_probabilities(item)
    if scenario == "no_calibration_stack":
        return probabilities
    return temperature_scale_multiclass(probabilities, models.temperature)


def _predict_stacker(item: CachedForecast, models: MetaStackModels, use_market: bool) -> dict[str, float]:
    assert models.stacker is not None
    raw = models.stacker.predict_proba([_feature_vector(item, use_market=use_market)])[0]
    classes = [str(label) for label in getattr(models.stacker, "classes_", ONE_X_TWO_CLASSES)]
    return normalize_probabilities({label: float(value) for label, value in zip(classes, raw)})


def _decision(
    item: CachedForecast,
    probabilities: Mapping[str, float],
    models: MetaStackModels,
    config: MetaStackConfig,
    scenario: str,
) -> dict:
    ordered = sorted(probabilities.items(), key=lambda pair: pair[1], reverse=True)
    selection, probability = ordered[0]
    second_selection, second_probability = ordered[1]
    market = _market_probabilities(item)
    market_favorite = max(market, key=market.get)
    odds = item.odds.get(selection)
    market_probability = market.get(selection, 0.0)
    ev = probability * odds - 1.0 if odds is not None else None
    edge = probability - market_probability
    entropy = _entropy(probabilities)
    disagreement = _disagreement(item)
    draw_risk = _draw_risk(item, probabilities, models, scenario)
    data_quality = _data_quality(item)
    primary_segment = _primary_segment(probabilities, market)
    risk_flags = _risk_flags(entropy, disagreement, edge, draw_risk, data_quality, config)
    reject_reason = _reject_reason(
        selection=selection,
        probability=probability,
        second_probability=second_probability,
        ev=ev,
        edge=edge,
        entropy=entropy,
        disagreement=disagreement,
        draw_risk=draw_risk,
        data_quality=data_quality,
        primary_segment=primary_segment,
        config=config,
        scenario=scenario,
    )
    correct = item.outcome == selection
    profit_loss = STAKE * (odds - 1.0) if correct and odds is not None else (-STAKE if odds is not None else 0.0)
    return {
        "match_id": item.match_id,
        "season_id": item.season_id,
        "competition_id": item.competition_id,
        "kickoff_utc": item.kickoff_utc,
        "decision_time": DECISION_TIME,
        "decision": "NO_SIGNAL" if reject_reason else selection,
        "rejection_reason": reject_reason,
        "our_pick": selection,
        "market_favorite_pick": market_favorite,
        "same_as_market_favorite": selection == market_favorite,
        "primary_segment": primary_segment,
        "risk_flags": "|".join(risk_flags),
        "prob_home": probabilities.get("HOME", 0.0),
        "prob_draw": probabilities.get("DRAW", 0.0),
        "prob_away": probabilities.get("AWAY", 0.0),
        "our_probability": probability,
        "second_selection": second_selection,
        "top_margin": probability - second_probability,
        "market_prob_home": market.get("HOME", 0.0),
        "market_prob_draw": market.get("DRAW", 0.0),
        "market_prob_away": market.get("AWAY", 0.0),
        "market_probability": market_probability,
        "actual_odds": odds,
        "edge_vs_clean_market": edge,
        "ev_vs_available_odds": ev,
        "draw_risk": draw_risk,
        "entropy": entropy,
        "disagreement": disagreement,
        "data_quality": data_quality,
        "odds_band": _odds_band(odds),
        "outcome": item.outcome,
        "correct": correct,
        "profit_loss": profit_loss if reject_reason is None else 0.0,
    }


def _reject_reason(
    *,
    selection: str,
    probability: float,
    second_probability: float,
    ev: float | None,
    edge: float,
    entropy: float,
    disagreement: float,
    draw_risk: float,
    data_quality: float,
    primary_segment: str,
    config: MetaStackConfig,
    scenario: str,
) -> str | None:
    if selection == "DRAW":
        return "DRAW_TOP_LABEL_RESEARCH_SKIP"
    if data_quality < config.min_data_quality:
        return "LOW_DATA_QUALITY"
    if ev is None:
        return "MISSING_AVAILABLE_ODDS"
    if ev < config.min_ev:
        return "EV_NOT_POSITIVE"
    if edge < config.min_market_edge:
        return "MARKET_EDGE_TOO_SMALL"
    if entropy > config.max_entropy:
        return "HIGH_ENTROPY"
    if probability - second_probability < config.min_top_margin:
        return "TOP_MARGIN_TOO_SMALL"
    if scenario != "no_draw_head_stack" and draw_risk >= config.max_draw_risk:
        return "DRAW_RISK_VETO"
    if probability - draw_risk < config.min_selected_draw_margin:
        return "SELECTED_TOO_CLOSE_TO_DRAW_RISK"
    if disagreement > config.max_disagreement:
        return "HIGH_MODEL_DISAGREEMENT"
    if selection == "HOME" and probability < config.min_home_probability:
        return "LOW_HOME_CONFIDENCE"
    if selection == "AWAY" and probability < config.min_away_probability:
        return "LOW_AWAY_CONFIDENCE"
    if "LONGSHOT" in primary_segment and not config.longshots_enabled and scenario != "no_segmentation_stack":
        return "LONGSHOT_SUSPENDED"
    return None


def _baseline_suite(cache: list[CachedForecast], models: MetaStackModels) -> dict:
    return {
        "current_signal_xi_1x2": _baseline_metrics(cache, [_bluebook_probabilities(item) for item in cache]),
        "shortest_price_market_favorite": _market_favorite_baseline(cache),
        "shin_clean_market_probability": _baseline_metrics(cache, [_market_probabilities(item) for item in cache]),
        "elo": _channel_baseline(cache, "elo"),
        "poisson": _channel_baseline(cache, "poisson"),
        "dixon_coles": _channel_baseline(cache, "dixon_coles"),
        "skellam": _channel_baseline(cache, "skellam"),
        "meta_stack_probability_all_matches": _baseline_metrics(
            cache, [_scenario_probabilities(item, models, "full_meta_stack") for item in cache]
        ),
    }


def _baseline_metrics(cache: list[CachedForecast], probability_rows: list[Mapping[str, float]]) -> dict:
    outcomes = [item.outcome for item in cache]
    picks = [max(row, key=row.get) for row in probability_rows]
    correct = sum(1 for pick, outcome in zip(picks, outcomes) if pick == outcome)
    return {
        "tested_games": len(cache),
        "correct": correct,
        "winrate": correct / len(cache) if cache else None,
        "brier": multiclass_brier_score(probability_rows, outcomes, ONE_X_TWO_CLASSES) if cache else None,
        "log_loss": log_loss(probability_rows, outcomes) if cache else None,
        "roi": _roi_for_picks(cache, picks),
    }


def _market_favorite_baseline(cache: list[CachedForecast]) -> dict:
    picks = []
    rows = []
    for item in cache:
        market = _market_probabilities(item)
        rows.append(market)
        picks.append(max(market, key=market.get))
    metrics = _baseline_metrics(cache, rows)
    metrics["roi"] = _roi_for_picks(cache, picks)
    return metrics


def _channel_baseline(cache: list[CachedForecast], channel: str) -> dict:
    rows = []
    for item in cache:
        rows.append(normalize_probabilities(item.channels.get(channel) or _bluebook_probabilities(item)))
    return _baseline_metrics(cache, rows)


def _same_selection_market_comparison(accepted: list[dict]) -> dict:
    if not accepted:
        return {
            "selected_bets": 0,
            "market_favorite_winrate": None,
            "market_roi": None,
            "roi_delta_vs_market": None,
            "signal_value_over_market": "NO_SELECTED_BETS",
        }
    market_correct = sum(1 for row in accepted if row["market_favorite_pick"] == row["outcome"])
    market_profit = 0.0
    for row in accepted:
        pick = str(row["market_favorite_pick"])
        odds = _odds_for_pick_from_row(row, pick)
        if odds is None:
            continue
        market_profit += STAKE * (odds - 1.0) if row["outcome"] == pick else -STAKE
    staked = len(accepted) * STAKE
    signal_roi = _sum_float(row["profit_loss"] for row in accepted) / staked if staked else None
    market_roi = market_profit / staked if staked else None
    agree = [row for row in accepted if row["same_as_market_favorite"]]
    disagree = [row for row in accepted if not row["same_as_market_favorite"]]
    delta = signal_roi - market_roi if signal_roi is not None and market_roi is not None else None
    return {
        "selected_bets": len(accepted),
        "market_favorite_correct": market_correct,
        "market_favorite_winrate": market_correct / len(accepted),
        "market_roi": market_roi,
        "signal_roi": signal_roi,
        "roi_delta_vs_market": delta,
        "signal_value_over_market": "YES" if delta is not None and delta > 0 else "NO",
        "agreed_with_market": _mini_result(agree),
        "disagreed_with_market": _mini_result(disagree),
    }


def _odds_for_pick_from_row(row: Mapping[str, object], pick: str) -> float | None:
    if pick == row.get("our_pick"):
        return _float_or_none(row.get("actual_odds"))
    # Historical accepted rows do not carry all raw odds. Use inverse clean market
    # probability as a fair-odds approximation for same-selection diagnostics.
    probability = _float_or_none(row.get(f"market_prob_{pick.lower()}"))
    if probability is None or probability <= 0:
        return None
    return 1.0 / probability


def _mini_result(rows: list[Mapping[str, object]]) -> dict:
    if not rows:
        return {"count": 0, "winrate": None, "roi": None}
    correct = sum(1 for row in rows if row["correct"])
    profit = _sum_float(row["profit_loss"] for row in rows)
    return {"count": len(rows), "winrate": correct / len(rows), "roi": profit / (len(rows) * STAKE)}


def _model_quality(probability_rows: list[Mapping[str, float]], outcomes: list[str]) -> dict:
    if not probability_rows:
        return {"brier": None, "log_loss": None, "ece": None, "class_reliability": {}}
    return {
        "brier": multiclass_brier_score(probability_rows, outcomes, ONE_X_TWO_CLASSES),
        "log_loss": log_loss(probability_rows, outcomes),
        "ece": _ece(probability_rows, outcomes),
        "class_reliability": _class_reliability(probability_rows, outcomes),
    }


def _betting_summary(
    cache: list[CachedForecast],
    accepted: list[dict],
    probability_rows: list[Mapping[str, float]],
    outcomes: list[str],
) -> dict:
    selected = len(accepted)
    correct = sum(1 for row in accepted if row["correct"])
    staked = selected * STAKE
    profit = _sum_float(row["profit_loss"] for row in accepted)
    avg_odds = mean([row["actual_odds"] for row in accepted if row.get("actual_odds")]) if accepted else None
    break_even = 1.0 / avg_odds if avg_odds else None
    winrate = correct / selected if selected else None
    return {
        "available_games": len(cache),
        "selected_bets": selected,
        "correct": correct,
        "selection_rate": selected / len(cache) if cache else 0.0,
        "coverage": selected / len(cache) if cache else 0.0,
        "winrate": winrate,
        "average_odds": avg_odds,
        "break_even_winrate": break_even,
        "winrate_above_break_even": winrate - break_even if winrate is not None and break_even is not None else None,
        "roi": profit / staked if staked else None,
        "profit_loss": profit,
        "staked": staked,
        "brier": multiclass_brier_score(probability_rows, outcomes, ONE_X_TWO_CLASSES) if probability_rows else None,
        "log_loss": log_loss(probability_rows, outcomes) if probability_rows else None,
        "ece": _ece(probability_rows, outcomes),
        "bootstrap_roi_ci": _bootstrap_roi_ci(accepted),
        "binomial_winrate_ci": _wilson_interval(correct, selected),
        "max_drawdown": _max_drawdown([float(row["profit_loss"]) for row in accepted]),
        "roi_sample_status": _sample_status(selected),
    }


def _status(
    summary: Mapping[str, object],
    baselines: Mapping[str, Mapping[str, object]],
    same_selection: Mapping[str, object],
    robustness: Mapping[str, object],
    ablations: Mapping[str, Mapping[str, object]],
) -> dict:
    selected = int(summary.get("selected_bets") or 0)
    winrate = _float_or_none(summary.get("winrate"))
    roi = _float_or_none(summary.get("roi"))
    ece = _float_or_none(summary.get("ece")) or 999.0
    brier = _float_or_none(summary.get("brier")) or 999.0
    loss = _float_or_none(summary.get("log_loss")) or 999.0
    baseline = baselines.get("current_signal_xi_1x2", {})
    baseline_brier = _float_or_none(baseline.get("brier")) or 999.0
    baseline_loss = _float_or_none(baseline.get("log_loss")) or 999.0
    same_market_roi = _float_or_none(same_selection.get("market_roi"))
    win_above_break_even = _float_or_none(summary.get("winrate_above_break_even"))
    checks = {
        "selected_winrate_at_least_55": winrate is not None and winrate >= 0.55,
        "roi_positive": roi is not None and roi > 0,
        "winrate_above_break_even_positive": win_above_break_even is not None and win_above_break_even > 0,
        "ece_at_most_03": ece <= 0.03,
        "brier_not_worse_than_current_1x2": brier <= baseline_brier,
        "log_loss_not_worse_than_current_1x2": loss <= baseline_loss,
        "same_selection_market_roi_beaten": (
            roi is not None and same_market_roi is not None and roi > same_market_roi
        ),
        "research_volume_at_least_80": selected >= 80,
        "production_volume_at_least_200": selected >= 200,
        "production_winrate_at_least_58_or_break_even_strong": (
            (winrate is not None and winrate >= 0.58)
            or (win_above_break_even is not None and win_above_break_even >= 0.03)
        ),
        "production_roi_at_least_2pct": roi is not None and roi >= 0.02,
        "production_ece_at_most_025": ece <= 0.025,
        "robustness_not_single_segment": bool(robustness.get("remove_best_segment_roi_ok")),
        "robustness_not_single_league": bool(robustness.get("remove_best_league_roi_ok")),
    }
    failures = [name for name, ok in checks.items() if not ok]
    warnings = []
    if selected < 40:
        warnings.append("INSUFFICIENT SAMPLE: ROI is recorded but not interpretable below 40 selected bets.")
    if ablations.get("market_only_stack", {}).get("roi") == summary.get("roi"):
        warnings.append("Market-only ablation matches the full stack ROI; signal value is not proven.")
    production_keys = (
        "production_volume_at_least_200",
        "production_winrate_at_least_58_or_break_even_strong",
        "production_roi_at_least_2pct",
        "production_ece_at_most_025",
        "same_selection_market_roi_beaten",
        "brier_not_worse_than_current_1x2",
        "log_loss_not_worse_than_current_1x2",
        "robustness_not_single_segment",
        "robustness_not_single_league",
    )
    research_keys = (
        "selected_winrate_at_least_55",
        "roi_positive",
        "winrate_above_break_even_positive",
        "ece_at_most_03",
        "brier_not_worse_than_current_1x2",
        "log_loss_not_worse_than_current_1x2",
        "same_selection_market_roi_beaten",
        "research_volume_at_least_80",
    )
    if all(checks[key] for key in production_keys):
        status = "PRODUCTION_REVIEW_CANDIDATE"
    elif all(checks[key] for key in research_keys):
        status = "RESEARCH_CANDIDATE"
    elif selected > 0:
        status = "DIAGNOSTIC_ONLY"
    else:
        status = "FAILED"
    return {
        "status": status,
        "checks": checks,
        "promotion_reasons": [name for name, ok in checks.items() if ok],
        "failure_reasons": failures,
        "warnings": warnings,
    }


def _robustness(accepted: list[dict]) -> dict:
    if not accepted:
        return {
            "remove_best_segment_roi_ok": False,
            "remove_best_league_roi_ok": False,
            "fold_stability": {"stable_periods": 0, "tested_periods": 0},
        }
    segment_rois = _roi_by_key(accepted, "primary_segment")
    league_rois = _roi_by_key(accepted, "competition_id")
    best_segment = max(segment_rois, key=lambda key: segment_rois[key]["roi"] or -999)
    best_league = max(league_rois, key=lambda key: league_rois[key]["roi"] or -999)
    without_segment = [row for row in accepted if row["primary_segment"] != best_segment]
    without_league = [row for row in accepted if row["competition_id"] != best_league]
    periods = _roi_by_key(accepted, "season_id")
    stable = sum(1 for row in periods.values() if (row["roi"] or -999) >= 0)
    return {
        "best_segment": best_segment,
        "best_league": best_league,
        "remove_best_segment_roi": _rows_roi(without_segment),
        "remove_best_league_roi": _rows_roi(without_league),
        "remove_best_segment_roi_ok": _rows_roi(without_segment) is not None and _rows_roi(without_segment) >= 0,
        "remove_best_league_roi_ok": _rows_roi(without_league) is not None and _rows_roi(without_league) >= 0,
        "fold_stability": {"stable_periods": stable, "tested_periods": len(periods)},
    }


def _feature_vector(item: CachedForecast, use_market: bool) -> list[float]:
    probabilities = _bluebook_probabilities(item)
    market = _market_probabilities(item) if use_market else {key: 1 / 3 for key in ONE_X_TWO_CLASSES}
    channel_names = (
        "poisson",
        "dixon_coles",
        "skellam",
        "elo",
        "davidson",
        "ml_outcome",
        "league_personality",
        "recent_form",
        "venue_split_form",
        "chance_balance",
    )
    features = []
    for key in ONE_X_TWO_CLASSES:
        features.append(probabilities.get(key, 0.0))
        features.append(market.get(key, 0.0))
    for name in channel_names:
        channel = item.channels.get(name) or probabilities
        for key in ONE_X_TWO_CLASSES:
            features.append(channel.get(key, 0.0))
    features.extend(
        [
            _entropy(probabilities),
            _disagreement(item),
            abs(probabilities.get("HOME", 0.0) - probabilities.get("AWAY", 0.0)),
            probabilities.get("DRAW", 0.0),
        ]
    )
    return features


def _draw_feature_vector(item: CachedForecast) -> list[float]:
    probabilities = _bluebook_probabilities(item)
    dc = item.channels.get("dixon_coles") or probabilities
    davidson = item.channels.get("davidson") or probabilities
    market = _market_probabilities(item)
    home_away_gap = abs(probabilities.get("HOME", 0.0) - probabilities.get("AWAY", 0.0))
    total_goal_proxy = 1.0 - min(0.95, probabilities.get("DRAW", 0.0))
    draw_values = [channel.get("DRAW", 0.0) for channel in item.channels.values() if channel]
    return [
        davidson.get("DRAW", 0.0),
        dc.get("DRAW", 0.0),
        market.get("DRAW", 0.0),
        probabilities.get("DRAW", 0.0),
        1.0 - min(1.0, home_away_gap * 2.0),
        1.0 / max(0.05, total_goal_proxy),
        _disagreement(item),
        mean(draw_values) if draw_values else probabilities.get("DRAW", 0.0),
    ]


def _draw_risk(
    item: CachedForecast,
    probabilities: Mapping[str, float],
    models: MetaStackModels,
    scenario: str,
) -> float:
    if scenario == "no_draw_head_stack":
        return probabilities.get("DRAW", 0.0)
    if models.draw_model is not None:
        return float(models.draw_model.predict_proba([_draw_feature_vector(item)])[0][1])
    market = _market_probabilities(item)
    return max(
        probabilities.get("DRAW", 0.0),
        mean([market.get("DRAW", 0.0), (item.channels.get("davidson") or probabilities).get("DRAW", 0.0)]),
    )


def _bluebook_probabilities(item: CachedForecast) -> dict[str, float]:
    return _blend_channels(item.channels, DEFAULT_MARKET_WEIGHTS["1X2"], ONE_X_TWO_CLASSES)


def _market_probabilities(item: CachedForecast) -> dict[str, float]:
    shin = _shin_probabilities(item.odds)
    if shin is not None:
        return shin
    fair = _fair_market_probabilities(item.odds)
    if fair:
        return fair
    return {key: 1.0 / len(ONE_X_TWO_CLASSES) for key in ONE_X_TWO_CLASSES}


def _shin_probabilities(odds: Mapping[str, float]) -> dict[str, float] | None:
    try:
        implied = {key: 1.0 / float(value) for key, value in odds.items() if float(value) > 1.0}
    except (TypeError, ValueError):
        return None
    if set(implied) != set(ONE_X_TWO_CLASSES):
        return None
    if sum(implied.values()) <= 1.0:
        return normalize_probabilities(implied)

    def probs(z: float) -> dict[str, float]:
        adjusted = {}
        for key, pi in implied.items():
            adjusted[key] = (sqrt(z * z + 4.0 * (1.0 - z) * pi * pi / sum(implied.values())) - z) / (
                2.0 * (1.0 - z)
            )
        return adjusted

    low, high = 0.0, 0.999999
    for _ in range(80):
        mid = (low + high) / 2.0
        total = sum(probs(mid).values())
        if total > 1.0:
            low = mid
        else:
            high = mid
    candidate = probs((low + high) / 2.0)
    if any(value <= 0 for value in candidate.values()):
        return None
    return normalize_probabilities(candidate)


def _entropy(probabilities: Mapping[str, float]) -> float:
    return -sum(value * log(max(1e-12, value)) for value in normalize_probabilities(probabilities).values())


def _disagreement(item: CachedForecast) -> float:
    values = []
    for label in ONE_X_TWO_CLASSES:
        label_values = [channel.get(label, 0.0) for channel in item.channels.values() if channel]
        if len(label_values) > 1:
            values.append(pstdev(label_values))
    return mean(values) if values else 0.0


def _data_quality(item: CachedForecast) -> float:
    channel_score = min(1.0, len([channel for channel in item.channels.values() if channel]) / 8.0)
    odds_score = 1.0 if set(item.odds) >= set(ONE_X_TWO_CLASSES) else 0.4
    return (channel_score * 0.7) + (odds_score * 0.3)


def _primary_segment(probabilities: Mapping[str, float], market: Mapping[str, float]) -> str:
    home = probabilities.get("HOME", 0.0)
    away = probabilities.get("AWAY", 0.0)
    if home >= 0.50 and home >= away:
        return "HOME_FAVORITE"
    if away >= 0.45 and away > home:
        return "AWAY_FAVORITE"
    if market.get("HOME", 0.0) >= 0.50 and home < 0.36:
        return "AWAY_LONGSHOT"
    if market.get("AWAY", 0.0) >= 0.45 and away < 0.33:
        return "HOME_LONGSHOT"
    return "TOSS_UP"


def _risk_flags(
    entropy: float,
    disagreement: float,
    edge: float,
    draw_risk: float,
    data_quality: float,
    config: MetaStackConfig,
) -> list[str]:
    flags = []
    if draw_risk >= config.max_draw_risk:
        flags.append("DRAW_PRONE")
    if entropy > config.max_entropy:
        flags.append("HIGH_ENTROPY")
    if disagreement > config.max_disagreement:
        flags.append("HIGH_DISAGREEMENT")
    if edge < config.min_market_edge:
        flags.append("MARKET_TOO_EFFICIENT")
    if data_quality < config.min_data_quality:
        flags.append("LOW_DATA_QUALITY")
    return flags


def _model_rows_from_accepted(accepted: list[dict]) -> list[dict[str, float]]:
    return [
        {"HOME": row["prob_home"], "DRAW": row["prob_draw"], "AWAY": row["prob_away"]}
        for row in accepted
    ]


def _ece(probability_rows: list[Mapping[str, float]], outcomes: list[str]) -> float | None:
    if not probability_rows:
        return None
    values = []
    for label in ONE_X_TWO_CLASSES:
        buckets = calibration_buckets_for_selection(probability_rows, outcomes, label)
        total = sum(bucket.count for bucket in buckets)
        values.append(
            sum((bucket.count / total) * bucket.calibration_gap for bucket in buckets) if total else 0.0
        )
    return mean(values)


def _class_reliability(probability_rows: list[Mapping[str, float]], outcomes: list[str]) -> dict:
    return {
        label: [
            {
                "lower": bucket.lower,
                "upper": bucket.upper,
                "count": bucket.count,
                "mean_predicted": bucket.mean_predicted,
                "observed_rate": bucket.observed_rate,
                "calibration_gap": bucket.calibration_gap,
            }
            for bucket in calibration_buckets_for_selection(probability_rows, outcomes, label)
        ]
        for label in ONE_X_TWO_CLASSES
    }


def _group_breakdown(rows: list[dict], key: str) -> dict:
    return _roi_by_key(rows, key)


def _roi_by_key(rows: list[dict], key: str) -> dict:
    groups = sorted({str(row.get(key) or "UNKNOWN") for row in rows})
    result = {}
    for group in groups:
        group_rows = [row for row in rows if str(row.get(key) or "UNKNOWN") == group]
        correct = sum(1 for row in group_rows if row["correct"])
        result[group] = {
            "selected_bets": len(group_rows),
            "correct": correct,
            "winrate": correct / len(group_rows) if group_rows else None,
            "roi": _rows_roi(group_rows),
        }
    return result


def _rows_roi(rows: list[Mapping[str, object]]) -> float | None:
    if not rows:
        return None
    return _sum_float(row.get("profit_loss") for row in rows) / (len(rows) * STAKE)


def _roi_for_picks(cache: list[CachedForecast], picks: Sequence[str]) -> float | None:
    if not picks:
        return None
    profit = 0.0
    staked = 0.0
    for item, pick in zip(cache, picks):
        odds = item.odds.get(pick)
        if odds is None:
            continue
        staked += STAKE
        profit += STAKE * (odds - 1.0) if item.outcome == pick else -STAKE
    return profit / staked if staked else None


def _odds_band(odds: float | None) -> str:
    if odds is None:
        return "missing"
    if odds < 1.50:
        return "1.20-1.50"
    if odds < 1.80:
        return "1.50-1.80"
    if odds < 2.20:
        return "1.80-2.20"
    if odds < 3.00:
        return "2.20-3.00"
    return "3.00+"


def _bootstrap_roi_ci(rows: list[dict]) -> dict[str, float | None]:
    if not rows:
        return {"low": None, "median": None, "high": None}
    profits = [float(row["profit_loss"]) for row in rows]
    estimates = []
    count = len(profits)
    for index in range(200):
        sample = [profits[(index * 17 + offset * 31) % count] for offset in range(count)]
        estimates.append(sum(sample) / (count * STAKE))
    ordered = sorted(estimates)
    return {
        "low": ordered[int(len(ordered) * 0.05)],
        "median": ordered[int(len(ordered) * 0.50)],
        "high": ordered[int(len(ordered) * 0.95) - 1],
    }


def _wilson_interval(correct: int, total: int) -> dict[str, float | None]:
    if total <= 0:
        return {"low": None, "high": None}
    z = 1.96
    p = correct / total
    denom = 1.0 + z * z / total
    centre = p + z * z / (2 * total)
    spread = z * sqrt((p * (1.0 - p) + z * z / (4 * total)) / total)
    return {"low": (centre - spread) / denom, "high": (centre + spread) / denom}


def _max_drawdown(profits: Sequence[float]) -> float:
    peak = 0.0
    equity = 0.0
    max_dd = 0.0
    for profit in profits:
        equity += profit
        peak = max(peak, equity)
        max_dd = min(max_dd, equity - peak)
    return max_dd


def _sample_status(selected: int) -> str:
    if selected < 40:
        return "INSUFFICIENT_SAMPLE"
    if selected < 80:
        return "DIRECTIONAL_ONLY"
    return "INTERPRETABLE"


def _baseline_rows(baselines: Mapping[str, Mapping[str, object]], full_summary: Mapping[str, object], same: Mapping[str, object]) -> list[dict]:
    rows = []
    for name, metrics in baselines.items():
        rows.append({"baseline": name, **{key: metrics.get(key) for key in ("tested_games", "correct", "winrate", "brier", "log_loss", "roi")}})
    rows.append(
        {
            "baseline": "full_meta_stack_selected",
            "tested_games": full_summary.get("selected_bets"),
            "correct": full_summary.get("correct"),
            "winrate": full_summary.get("winrate"),
            "brier": full_summary.get("brier"),
            "log_loss": full_summary.get("log_loss"),
            "roi": full_summary.get("roi"),
        }
    )
    rows.append(
        {
            "baseline": "same_selection_market_favorite",
            "tested_games": same.get("selected_bets"),
            "correct": same.get("market_favorite_correct"),
            "winrate": same.get("market_favorite_winrate"),
            "brier": None,
            "log_loss": None,
            "roi": same.get("market_roi"),
        }
    )
    return rows


def _calibration_rows(accepted: list[dict]) -> list[dict]:
    if not accepted:
        return []
    rows = []
    outcomes = [str(row["outcome"]) for row in accepted]
    probabilities = _model_rows_from_accepted(accepted)
    for segment in sorted({str(row["primary_segment"]) for row in accepted}):
        indexes = [index for index, row in enumerate(accepted) if str(row["primary_segment"]) == segment]
        segment_probabilities = [probabilities[index] for index in indexes]
        segment_outcomes = [outcomes[index] for index in indexes]
        for label in ONE_X_TWO_CLASSES:
            for bucket in calibration_buckets_for_selection(segment_probabilities, segment_outcomes, label):
                rows.append(
                    {
                        "primary_segment": segment,
                        "class": label,
                        "lower": bucket.lower,
                        "upper": bucket.upper,
                        "count": bucket.count,
                        "mean_predicted": bucket.mean_predicted,
                        "observed_rate": bucket.observed_rate,
                        "calibration_gap": bucket.calibration_gap,
                    }
                )
    return rows


def _config_dict(config: MetaStackConfig) -> dict:
    return {
        "min_ev": config.min_ev,
        "min_market_edge": config.min_market_edge,
        "max_entropy": config.max_entropy,
        "min_top_margin": config.min_top_margin,
        "max_draw_risk": config.max_draw_risk,
        "min_selected_draw_margin": config.min_selected_draw_margin,
        "max_disagreement": config.max_disagreement,
        "min_data_quality": config.min_data_quality,
        "min_home_probability": config.min_home_probability,
        "min_away_probability": config.min_away_probability,
        "longshots_enabled": config.longshots_enabled,
    }


def _sum_float(values: Iterable[object]) -> float:
    total = 0.0
    for value in values:
        if value is None:
            continue
        total += float(value)
    return total


def _float_or_none(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fmt(value: object) -> str:
    numeric = _float_or_none(value)
    return "n/a" if numeric is None else f"{numeric:.4f}"


def _pct(value: object) -> str:
    numeric = _float_or_none(value)
    return "n/a" if numeric is None else f"{numeric * 100:.1f}%"
