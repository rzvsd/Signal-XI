from __future__ import annotations

from dataclasses import asdict

from fp.features.team_style import TeamStyleProfile


def style_matchup(home_style: dict[str, float], away_style: dict[str, float]) -> dict[str, float]:
    return {
        "home_attack_vs_away_defense": home_style.get("attack_volume_proxy", 1.0)
        - away_style.get("defensive_stability", 1.0),
        "away_attack_vs_home_defense": away_style.get("attack_volume_proxy", 1.0)
        - home_style.get("defensive_stability", 1.0),
        "volatility_matchup": home_style.get("high_scoring_tendency", 2.0)
        + away_style.get("high_scoring_tendency", 2.0),
    }


def build_matchup_features(home: TeamStyleProfile, away: TeamStyleProfile) -> dict[str, float | None | str]:
    if home.as_of_match_id != away.as_of_match_id:
        raise ValueError("style profiles must be computed for the same target match")
    return {
        "canonical_match_id": home.as_of_match_id,
        "home_attack_vs_away_defense": _diff(home.attack_volume, away.away_defensive_weakness),
        "away_attack_vs_home_defense": _diff(away.attack_volume, _invert_stability(home.defensive_stability)),
        "tempo_pressure": _avg(home.high_scoring_tendency, away.high_scoring_tendency),
        "low_block_drag": _avg(home.low_block_tendency, away.low_block_tendency),
        "set_piece_edge_home": _diff(home.set_piece_strength, away.set_piece_weakness),
        "set_piece_edge_away": _diff(away.set_piece_strength, home.set_piece_weakness),
    }


def style_profile_to_dict(profile: TeamStyleProfile) -> dict[str, object]:
    return asdict(profile)


def _diff(left: float | None, right: float | None) -> float | None:
    if left is None or right is None:
        return None
    return left - right


def _avg(left: float | None, right: float | None) -> float | None:
    if left is None or right is None:
        return None
    return (left + right) / 2


def _invert_stability(value: float | None) -> float | None:
    if value is None:
        return None
    return (1 / value) - 1
