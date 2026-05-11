from fp.models.elo import EloEngine
from fp.models.market import clean_market_probabilities
from fp.risk.value import decide_value
from fp.types import RecommendationFlag


def test_elo_winner_gains_rating() -> None:
    elo = EloEngine()
    before = elo.rating("A")
    elo.update("A", "B", 2, 0)
    assert elo.rating("A") > before
    assert elo.rating("B") < before


def test_market_probabilities_clean_overround() -> None:
    clean = clean_market_probabilities({"HOME": 2.0, "DRAW": 3.5, "AWAY": 4.0})
    assert abs(sum(clean.values()) - 1) < 1e-9


def test_no_signal_when_edge_too_small() -> None:
    decision = decide_value(0.51, 0.50, decimal_odds=2.0, min_edge=0.03)
    assert decision.recommendation in {
        RecommendationFlag.NO_SIGNAL,
        RecommendationFlag.BLOCKED_MARKET_TOO_EFFICIENT,
    }

