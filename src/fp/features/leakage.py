from __future__ import annotations

from datetime import datetime
from typing import Iterable


FORBIDDEN_TARGET_FIELDS = {
    "home_goals",
    "away_goals",
    "full_time_result",
    "home_shots",
    "away_shots",
    "home_corners",
    "away_corners",
    "closing_odds",
}


class LeakageError(AssertionError):
    """Raised when feature metadata indicates future-data leakage."""


def assert_pre_match_feature(feature_ts: datetime, forecast_ts: datetime, kickoff_utc: datetime) -> None:
    if feature_ts > forecast_ts:
        raise ValueError("feature_ts cannot be after forecast_ts")
    if forecast_ts > kickoff_utc:
        raise ValueError("forecast_ts cannot be after kickoff_utc")


def filter_prior_matches(matches: list[dict], kickoff_key: str, cutoff) -> list[dict]:
    return [match for match in matches if match.get(kickoff_key) < cutoff]


def validate_feature_rows_no_future(rows: Iterable[dict[str, object]]) -> None:
    for row in rows:
        target_ts = row.get("kickoff_utc")
        max_input_ts = row.get("max_input_kickoff_utc")
        if target_ts is None:
            raise LeakageError("feature row is missing kickoff_utc")
        if max_input_ts is not None and not isinstance(max_input_ts, datetime):
            raise LeakageError("max_input_kickoff_utc must be datetime or None")
        if max_input_ts is not None and max_input_ts >= target_ts:
            raise LeakageError(f"feature row {row.get('canonical_match_id')} uses data at or after kickoff")


def validate_no_forbidden_target_fields(row: dict[str, object]) -> None:
    leaked = FORBIDDEN_TARGET_FIELDS.intersection(row)
    if leaked:
        raise LeakageError(f"feature row includes target-match fields: {sorted(leaked)}")
