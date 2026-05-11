from __future__ import annotations

from fp.league.personality import LeaguePersonalityProfile


def profile_to_feature_dict(profile: LeaguePersonalityProfile | None) -> dict[str, float | int | str | None]:
    if profile is None:
        return {
            "league_sample_size": 0,
            "league_avg_home_goals": None,
            "league_avg_away_goals": None,
            "league_home_win_rate": None,
            "league_draw_rate": None,
            "league_away_win_rate": None,
            "league_over_2_5_rate": None,
            "league_btts_rate": None,
            "league_home_advantage_factor": None,
            "league_goal_volatility": None,
            "league_market_efficiency_score": None,
        }
    return {
        "league_sample_size": profile.sample_size,
        "league_avg_home_goals": profile.avg_home_goals,
        "league_avg_away_goals": profile.avg_away_goals,
        "league_home_win_rate": profile.home_win_rate,
        "league_draw_rate": profile.draw_rate,
        "league_away_win_rate": profile.away_win_rate,
        "league_over_2_5_rate": profile.over_2_5_rate,
        "league_btts_rate": profile.btts_rate,
        "league_home_advantage_factor": profile.home_advantage_factor,
        "league_goal_volatility": profile.goal_volatility,
        "league_market_efficiency_score": profile.market_efficiency_score,
        "league_profile_version": profile.profile_version,
    }
