from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime


def normalize_name(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = value.lower()
    value = re.sub(r"\b(a\.?f\.?c\.?|f\.?c\.?|c\.?f\.?)\b", "", value)
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-")


def team_id(display_name: str) -> str:
    return f"team:{normalize_name(display_name)}"


def canonical_team_id(display_name: str, country_code: str | None = None) -> str:
    slug = normalize_name(display_name)
    if not slug:
        raise ValueError("display_name is required for canonical team id")
    if country_code:
        return f"team:{normalize_name(country_code)}:{slug}"
    return team_id(display_name)


def canonical_competition_id(country_code: str, league_name: str) -> str:
    country = normalize_name(country_code)
    league = normalize_name(league_name)
    if not country or not league:
        raise ValueError("country_code and league_name are required")
    return f"competition:{country}:{league}"


def canonical_season_id(season_label: str) -> str:
    season = normalize_name(season_label)
    if not season:
        raise ValueError("season_label is required")
    return f"season:{season}"


def match_id(
    competition_id: str,
    season_id: str,
    kickoff: datetime | date | str,
    home_team_id: str,
    away_team_id: str,
) -> str:
    if isinstance(kickoff, datetime):
        day = kickoff.date().isoformat()
    elif isinstance(kickoff, date):
        day = kickoff.isoformat()
    else:
        day = str(kickoff)[:10]
    return f"{competition_id}:{season_id}:{day}:{home_team_id}:{away_team_id}"


def canonical_match_id(
    competition_id: str,
    season_id: str,
    kickoff_utc: datetime,
    home_team_id: str,
    away_team_id: str,
) -> str:
    if isinstance(kickoff_utc, datetime) and kickoff_utc.tzinfo is None:
        raise ValueError("kickoff_utc must be timezone-aware")
    raw = match_id(competition_id, season_id, kickoff_utc, home_team_id, away_team_id)
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]
    return f"match:{digest}"
