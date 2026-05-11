from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Iterable

from fp.canonical.ids import canonical_team_id, normalize_name


COUNTRY_ALIASES = {
    "england": "eng",
    "english": "eng",
    "eng": "eng",
    "gb-eng": "eng",
    "spain": "esp",
    "espana": "esp",
    "esp": "esp",
    "germany": "deu",
    "deutschland": "deu",
    "deu": "deu",
    "italy": "ita",
    "italia": "ita",
    "ita": "ita",
    "france": "fra",
    "fra": "fra",
}


@dataclass(frozen=True)
class TeamIdentityResolution:
    canonical_team_id: str
    display_name: str
    country_code: str | None
    normalized_name: str
    provider: str
    provider_team_id: str
    provider_team_name: str
    confidence: float
    source: str
    verified: bool
    aliases: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TeamAliasSeed:
    country_code: str
    canonical_slug: str
    display_name: str
    aliases: tuple[str, ...]
    verified: bool = True


ALIAS_SEEDS: tuple[TeamAliasSeed, ...] = (
    TeamAliasSeed(
        "eng",
        "manchester-united",
        "Manchester United",
        (
            "Manchester United",
            "Manchester United FC",
            "Man United",
            "Man Utd",
            "Man U",
            "Manchester Utd",
            "Man. United",
        ),
    ),
    TeamAliasSeed(
        "eng",
        "manchester-city",
        "Manchester City",
        ("Manchester City", "Manchester City FC", "Man City", "Man City FC", "Man. City"),
    ),
    TeamAliasSeed(
        "eng",
        "tottenham-hotspur",
        "Tottenham Hotspur",
        ("Tottenham Hotspur", "Tottenham", "Spurs", "Tottenham Hotspur FC"),
    ),
    TeamAliasSeed(
        "eng",
        "brighton-and-hove-albion",
        "Brighton and Hove Albion",
        ("Brighton", "Brighton & Hove Albion", "Brighton and Hove Albion", "Brighton Hove Albion"),
    ),
    TeamAliasSeed(
        "eng",
        "wolverhampton-wanderers",
        "Wolverhampton Wanderers",
        ("Wolves", "Wolverhampton", "Wolverhampton Wanderers", "Wolverhampton Wanderers FC"),
    ),
    TeamAliasSeed(
        "eng",
        "nottingham-forest",
        "Nottingham Forest",
        ("Nottingham Forest", "Nott'm Forest", "Nottm Forest", "Nottingham Forest FC"),
    ),
    TeamAliasSeed(
        "eng",
        "newcastle-united",
        "Newcastle United",
        ("Newcastle", "Newcastle United", "Newcastle United FC"),
    ),
    TeamAliasSeed(
        "eng",
        "west-ham-united",
        "West Ham United",
        ("West Ham", "West Ham United", "West Ham United FC"),
    ),
    TeamAliasSeed("eng", "leeds-united", "Leeds United", ("Leeds", "Leeds United", "Leeds United FC")),
    TeamAliasSeed("eng", "leicester-city", "Leicester City", ("Leicester", "Leicester City", "Leicester City FC")),
    TeamAliasSeed(
        "eng",
        "sheffield-united",
        "Sheffield United",
        ("Sheffield United", "Sheffield Utd", "Sheffield United FC"),
    ),
    TeamAliasSeed("eng", "afc-bournemouth", "AFC Bournemouth", ("Bournemouth", "AFC Bournemouth")),
)


def normalize_country_code(country_code: str | None) -> str | None:
    if country_code is None:
        return None
    normalized = normalize_name(str(country_code))
    return COUNTRY_ALIASES.get(normalized, normalized or None)


def team_identity_key(name: str) -> str:
    key = normalize_name(name)
    key = re.sub(r"\butd\b", "united", key)
    key = re.sub(r"\band\b", "and", key)
    key = re.sub(r"-+", "-", key)
    return key.strip("-")


def resolve_team_identity(
    team_name: str,
    country_code: str | None = None,
    provider: str | None = None,
    provider_team_id: str | int | None = None,
) -> TeamIdentityResolution:
    country = normalize_country_code(country_code)
    provider_name = str(team_name).strip()
    provider_key = str(provider_team_id) if provider_team_id is not None else team_identity_key(provider_name)
    normalized_name = team_identity_key(provider_name)
    seed = _seed_by_alias(country, normalized_name)
    if seed is not None:
        canonical_id = canonical_team_id(seed.canonical_slug, seed.country_code)
        return TeamIdentityResolution(
            canonical_team_id=canonical_id,
            display_name=seed.display_name,
            country_code=seed.country_code,
            normalized_name=normalized_name,
            provider=provider or "unknown",
            provider_team_id=provider_key,
            provider_team_name=provider_name,
            confidence=1.0,
            source="seed_alias",
            verified=seed.verified,
            aliases=tuple(sorted({team_identity_key(alias) for alias in seed.aliases})),
        )

    canonical_id = canonical_team_id(provider_name, country)
    return TeamIdentityResolution(
        canonical_team_id=canonical_id,
        display_name=provider_name,
        country_code=country,
        normalized_name=normalized_name,
        provider=provider or "unknown",
        provider_team_id=provider_key,
        provider_team_name=provider_name,
        confidence=0.82,
        source="normalized_fallback",
        verified=False,
    )


def known_team_alias_resolutions(provider: str = "seed") -> list[TeamIdentityResolution]:
    resolutions: list[TeamIdentityResolution] = []
    for seed in ALIAS_SEEDS:
        for alias in seed.aliases:
            resolutions.append(resolve_team_identity(alias, seed.country_code, provider=provider))
    return resolutions


def equivalent_team_ids(team_name: str, country_code: str | None = None) -> set[str]:
    resolution = resolve_team_identity(team_name, country_code)
    ids = {resolution.canonical_team_id}
    for alias in resolution.aliases:
        ids.add(canonical_team_id(alias, resolution.country_code))
    return ids


def country_from_competition_id(competition_id: str | None, fallback: str | None = None) -> str | None:
    if not competition_id:
        return normalize_country_code(fallback)
    parts = str(competition_id).split(":")
    if len(parts) >= 2 and parts[0] == "competition":
        return normalize_country_code(parts[1])
    return normalize_country_code(fallback)


def _seed_by_alias(country_code: str | None, normalized_name: str) -> TeamAliasSeed | None:
    for seed in _candidate_seeds(country_code):
        seed_aliases = {team_identity_key(alias) for alias in seed.aliases}
        if normalized_name == seed.canonical_slug or normalized_name in seed_aliases:
            return seed
    return None


def _candidate_seeds(country_code: str | None) -> Iterable[TeamAliasSeed]:
    for seed in ALIAS_SEEDS:
        if country_code is None or seed.country_code == country_code:
            yield seed
