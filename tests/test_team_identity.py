from pathlib import Path

from fp.canonical.team_identity import resolve_team_identity
from fp.config import Settings
from fp.sample_data import sample_matches
from fp.storage.sqlite_store import SQLiteStore


def test_team_identity_resolves_provider_aliases_to_one_team() -> None:
    variants = [
        resolve_team_identity("Man United", "ENG", provider="football-data.co.uk"),
        resolve_team_identity("Man Utd", "England", provider="api-football"),
        resolve_team_identity("Manchester United FC", "ENG", provider="football-data.org"),
    ]

    assert {variant.canonical_team_id for variant in variants} == {"team:eng:manchester-united"}
    assert all(variant.verified for variant in variants)
    assert variants[0].display_name == "Manchester United"


def test_team_identity_handles_style_aliases() -> None:
    assert resolve_team_identity("Wolves", "ENG").canonical_team_id == "team:eng:wolverhampton-wanderers"
    assert resolve_team_identity("Nott'm Forest", "ENG").canonical_team_id == "team:eng:nottingham-forest"
    assert resolve_team_identity("Brighton & Hove Albion FC", "ENG").canonical_team_id == (
        "team:eng:brighton-and-hove-albion"
    )


def test_sqlite_team_identity_report_groups_aliases(tmp_path: Path) -> None:
    store = SQLiteStore(Settings(database_url=f"sqlite:///{tmp_path / 'signal_xi.db'}"))
    store.upsert_matches(sample_matches())

    report = store.team_identity_report()

    assert report["alias_count"] > 0
    brighton = next(row for row in report["teams"] if row["team_id"] == "team:eng:brighton-and-hove-albion")
    assert "Brighton" in brighton["aliases"]
    assert brighton["match_count"] > 0
