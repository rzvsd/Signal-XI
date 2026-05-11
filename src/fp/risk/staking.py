from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StakeDecision:
    selection_key: str
    decimal_odds: float | None
    model_probability: float
    edge: float | None
    kelly_fraction: float
    recommended_fraction: float
    stake_amount: float
    reasons: list[str]


def fractional_kelly_stake(
    *,
    bankroll: float,
    selection_key: str,
    model_probability: float,
    decimal_odds: float | None,
    edge: float | None,
    kelly_multiplier: float = 0.25,
    max_stake_fraction: float = 0.01,
    min_edge: float = 0.025,
) -> StakeDecision:
    if bankroll <= 0:
        raise ValueError("bankroll must be positive")
    p = max(0.0, min(1.0, float(model_probability)))
    reasons: list[str] = []
    if decimal_odds is None:
        return StakeDecision(selection_key, None, p, edge, 0.0, 0.0, 0.0, ["No decimal odds available."])
    odds = float(decimal_odds)
    if odds <= 1.0:
        return StakeDecision(selection_key, odds, p, edge, 0.0, 0.0, 0.0, ["Decimal odds must be above 1.0."])
    if edge is None or edge < min_edge:
        return StakeDecision(selection_key, odds, p, edge, 0.0, 0.0, 0.0, ["Edge is below staking threshold."])

    b = odds - 1.0
    kelly = max(0.0, ((b * p) - (1.0 - p)) / b)
    recommended_fraction = min(max_stake_fraction, kelly * kelly_multiplier)
    if recommended_fraction <= 0:
        reasons.append("Kelly fraction is zero after conservative probability.")
    if recommended_fraction >= max_stake_fraction:
        reasons.append("Stake capped by maximum exposure rule.")
    else:
        reasons.append("Stake sized by fractional Kelly.")
    return StakeDecision(
        selection_key=selection_key,
        decimal_odds=odds,
        model_probability=p,
        edge=edge,
        kelly_fraction=round(kelly, 6),
        recommended_fraction=round(recommended_fraction, 6),
        stake_amount=round(bankroll * recommended_fraction, 2),
        reasons=reasons,
    )

