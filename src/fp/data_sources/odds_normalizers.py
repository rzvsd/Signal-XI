from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fp.models.market import clean_market_probabilities


@dataclass(frozen=True)
class NormalizedOddsEvent:
    source_event_id: str
    sport_key: str
    commence_time: str
    home_team: str
    away_team: str
    best_decimal_odds: dict[str, float]
    best_bookmakers: dict[str, str | None]
    clean_probabilities: dict[str, float]
    overround: float
    bookmaker_count: int
    raw_snapshot_path: str | None = None


def odds_api_events_to_normalized(payload: list[dict[str, Any]] | dict[str, Any], raw_snapshot_path: str | None = None) -> list[NormalizedOddsEvent]:
    events = payload if isinstance(payload, list) else payload.get("events", payload.get("response", []))
    normalized = []
    for event in events:
        rows = _selection_rows(event)
        if not rows:
            continue
        best_rows = _best_rows_by_selection(rows)
        best = {selection: float(row["decimal_odds"]) for selection, row in best_rows.items()}
        if set(best) != {"HOME", "DRAW", "AWAY"}:
            continue
        clean = clean_market_probabilities(best)
        normalized.append(
            NormalizedOddsEvent(
                source_event_id=str(event.get("id") or event.get("commence_time") or ""),
                sport_key=str(event.get("sport_key") or ""),
                commence_time=_iso_time(str(event.get("commence_time") or "")),
                home_team=str(event.get("home_team") or ""),
                away_team=str(event.get("away_team") or ""),
                best_decimal_odds=best,
                best_bookmakers={selection: row.get("bookmaker") for selection, row in best_rows.items()},
                clean_probabilities={key: round(value, 6) for key, value in clean.probabilities.items()},
                overround=round(clean.overround, 6),
                bookmaker_count=len(event.get("bookmakers") or []),
                raw_snapshot_path=raw_snapshot_path,
            )
        )
    return normalized


def _best_rows_by_selection(rows: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    best = {}
    for row in rows:
        selection = str(row["selection_key"])
        current = best.get(selection)
        if current is None or float(row["decimal_odds"]) > float(current["decimal_odds"]):
            best[selection] = row
    return best


def _selection_rows(event: dict[str, Any]) -> list[dict[str, object]]:
    rows = []
    home = str(event.get("home_team") or "")
    away = str(event.get("away_team") or "")
    for bookmaker in event.get("bookmakers") or []:
        for market in bookmaker.get("markets") or []:
            if market.get("key") != "h2h":
                continue
            for outcome in market.get("outcomes") or []:
                selection = _selection_key(str(outcome.get("name") or ""), home, away)
                if selection is None:
                    continue
                rows.append(
                    {
                        "selection_key": selection,
                        "decimal_odds": float(outcome["price"]),
                        "bookmaker": bookmaker.get("key"),
                    }
                )
    return rows


def _selection_key(name: str, home: str, away: str) -> str | None:
    if name == home:
        return "HOME"
    if name == away:
        return "AWAY"
    if name.lower() == "draw":
        return "DRAW"
    return None


def _iso_time(value: str) -> str:
    if not value:
        return ""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat()
