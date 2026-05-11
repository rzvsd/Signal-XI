from __future__ import annotations

from io import StringIO

import pytest

from fp.data_sources.football_data_co_uk import parse_csv
from fp.features.feature_store import build_base_feature_rows
from fp.features.leakage import LeakageError, validate_feature_rows_no_future, validate_no_forbidden_target_fields


def _matches():
    csv_text = """Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,HS,AS,HC,AC
E0,01/08/2023,15:00,Alpha,Beta,2,0,H,10,5,7,2
E0,08/08/2023,15:00,Gamma,Alpha,1,1,D,8,8,4,4
E0,15/08/2023,15:00,Alpha,Delta,3,1,H,12,4,6,1
"""
    return parse_csv(StringIO(csv_text), season_label="2023-2024")


def test_base_features_use_only_prior_matches() -> None:
    rows = build_base_feature_rows(_matches())

    validate_feature_rows_no_future(rows)
    assert rows[0]["home_last_5_matches"] == 0
    assert rows[1]["away_last_5_goals_for"] == 2.0
    assert rows[2]["home_last_5_matches"] == 2
    assert rows[2]["home_rest_days"] == 7.0


def test_leakage_checker_rejects_future_input_timestamp() -> None:
    rows = build_base_feature_rows(_matches())
    rows[0]["max_input_kickoff_utc"] = rows[0]["kickoff_utc"]

    with pytest.raises(LeakageError):
        validate_feature_rows_no_future(rows)


def test_forbidden_target_fields_are_rejected() -> None:
    with pytest.raises(LeakageError):
        validate_no_forbidden_target_fields({"canonical_match_id": "m1", "home_goals": 2})

