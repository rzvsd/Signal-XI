from __future__ import annotations

from dataclasses import dataclass, field

from fp.canonical.ids import normalize_name
from fp.canonical.schemas import CanonicalTeam, TeamAlias
from fp.canonical.team_identity import resolve_team_identity


@dataclass
class TeamMapper:
    """Small in-memory alias mapper for the offline MVP."""

    country_code: str | None = None
    aliases: dict[tuple[str, str], TeamAlias] = field(default_factory=dict)
    teams: dict[str, CanonicalTeam] = field(default_factory=dict)

    def resolve(self, source_system: str, source_team_name: str) -> CanonicalTeam:
        source_team_id = normalize_name(source_team_name)
        key = (source_system, source_team_id)
        if key in self.aliases:
            return self.teams[self.aliases[key].canonical_team_id]

        identity = resolve_team_identity(
            source_team_name,
            self.country_code,
            provider=source_system,
            provider_team_id=source_team_id,
        )
        team = CanonicalTeam(identity.canonical_team_id, identity.display_name, identity.country_code)
        self.teams[identity.canonical_team_id] = team
        self.aliases[key] = TeamAlias(
            source_system=source_system,
            source_team_id=source_team_id,
            source_team_name=source_team_name.strip(),
            canonical_team_id=identity.canonical_team_id,
            confidence=identity.confidence,
        )
        return team
