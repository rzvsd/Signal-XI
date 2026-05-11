from __future__ import annotations

from fp.canonical.schemas import CanonicalMatch
from fp.features.leakage import validate_feature_rows_no_future
from fp.features.rest_days import build_rest_day_features
from fp.features.rolling import build_rolling_features


def build_base_feature_rows(matches: list[CanonicalMatch]) -> list[dict[str, object]]:
    rolling = {row["canonical_match_id"]: row for row in build_rolling_features(matches)}
    rest = {row["canonical_match_id"]: row for row in build_rest_day_features(matches)}
    merged: list[dict[str, object]] = []
    for match in sorted(matches, key=lambda item: item.kickoff_utc):
        row = dict(rolling[match.canonical_match_id])
        rest_row = rest[match.canonical_match_id]
        row.update({k: v for k, v in rest_row.items() if k not in {"canonical_match_id", "kickoff_utc"}})
        max_inputs = [value for value in [rolling[match.canonical_match_id].get("max_input_kickoff_utc"), rest_row.get("max_input_kickoff_utc")] if value]
        row["max_input_kickoff_utc"] = max(max_inputs, default=None)
        merged.append(row)
    validate_feature_rows_no_future(merged)
    return merged
