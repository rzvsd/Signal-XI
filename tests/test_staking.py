import pytest

from fp.risk.staking import fractional_kelly_stake


def test_fractional_kelly_stake_caps_exposure() -> None:
    decision = fractional_kelly_stake(
        bankroll=1000,
        selection_key="HOME",
        model_probability=0.56,
        decimal_odds=2.2,
        edge=0.05,
        kelly_multiplier=0.25,
        max_stake_fraction=0.01,
    )

    assert decision.stake_amount == 10.0
    assert decision.recommended_fraction == 0.01
    assert "Stake capped" in decision.reasons[0]


def test_fractional_kelly_blocks_low_edge_or_bad_bankroll() -> None:
    decision = fractional_kelly_stake(
        bankroll=1000,
        selection_key="HOME",
        model_probability=0.52,
        decimal_odds=2.0,
        edge=0.01,
    )
    assert decision.stake_amount == 0.0

    with pytest.raises(ValueError):
        fractional_kelly_stake(
            bankroll=0,
            selection_key="HOME",
            model_probability=0.52,
            decimal_odds=2.0,
            edge=0.04,
        )
