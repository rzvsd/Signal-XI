from __future__ import annotations

from fp.canonical.schemas import CanonicalMatch


class ValidationError(ValueError):
    pass


def validate_match(match: CanonicalMatch) -> None:
    errors: list[str] = []
    if match.home_team_id == match.away_team_id:
        errors.append("home and away team must differ")
    if match.status == "FINISHED" and (match.home_goals is None or match.away_goals is None):
        errors.append("finished matches require goals")
    if match.kickoff_utc.tzinfo is None:
        errors.append("kickoff_utc must be timezone-aware")
    if errors:
        raise ValidationError("; ".join(errors))


def validate_match_row(row: dict) -> list[str]:
    errors: list[str] = []
    if not row.get("home_team") or not row.get("away_team"):
        errors.append("home_team and away_team are required")
    if row.get("home_team") == row.get("away_team"):
        errors.append("home_team must differ from away_team")
    if row.get("status", "FINISHED") in {"FINISHED", "FINAL"}:
        if row.get("home_goals") is None or row.get("away_goals") is None:
            errors.append("finished matches require scores")
    return errors


def validate_probability_sum(probabilities: dict[str, float], tolerance: float = 1e-6) -> None:
    total = sum(probabilities.values())
    if abs(total - 1.0) > tolerance:
        raise ValueError(f"Probabilities sum to {total}, not 1")


def validate_decimal_odds(decimal_odds: float) -> None:
    if decimal_odds <= 1:
        raise ValueError("Decimal odds must be greater than 1")
