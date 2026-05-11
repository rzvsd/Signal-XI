from fp.api.services import _signal_confidence_payload
from fp.models.bluebook_ensemble import BluebookMarketEnsemble


def test_low_top_probability_value_is_labeled_as_value_lean() -> None:
    payload = _signal_confidence_payload(
        {
            "recommendation_flag": "HIGH_VALUE_CANDIDATE",
            "probabilities": {"HOME": 0.368, "DRAW": 0.276, "AWAY": 0.356},
        }
    )

    assert payload["signal_label"] == "Value lean, high variance"
    assert payload["signal_confidence"] == "LOW_CONFIDENCE_VALUE"


def test_recent_form_channel_can_push_against_poor_recent_form() -> None:
    rows = []
    for index in range(6):
        rows.append(
            {
                "kickoff_utc": f"2026-01-{index + 1:02d}",
                "competition_id": "competition:eng:test",
                "home_team_id": "team:strong-opponent",
                "away_team_id": "team:home",
                "home_goals": 2,
                "away_goals": 0,
            }
        )
        rows.append(
            {
                "kickoff_utc": f"2026-02-{index + 1:02d}",
                "competition_id": "competition:eng:test",
                "home_team_id": "team:away",
                "away_team_id": "team:strong-opponent",
                "home_goals": 2,
                "away_goals": 1,
            }
        )

    prediction = BluebookMarketEnsemble().fit(rows).predict(
        {
            "competition_id": "competition:eng:test",
            "home_team_id": "team:home",
            "away_team_id": "team:away",
        }
    )
    channel = prediction.markets["1X2"].channels["recent_form"]

    assert channel.status == "READY"
    assert channel.probabilities["AWAY"] > channel.probabilities["HOME"]
    assert channel.metadata["away_recent_points_per_match"] > channel.metadata["home_recent_points_per_match"]
