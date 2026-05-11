from __future__ import annotations

from fp.data_sources.base import JsonProviderAdapter, ProviderSnapshot


class ApiFootballAdapter(JsonProviderAdapter):
    provider_name = "api-football"
    base_url = "https://v3.football.api-sports.io"

    def fetch_fixtures(self, league: int, season: int, next_count: int | None = None) -> ProviderSnapshot:
        key = self.require_key()
        params: dict[str, int] = {"league": league, "season": season}
        if next_count is not None:
            params["next"] = next_count
        payload = self.fetch_json(
            f"{self.base_url}/fixtures",
            headers={"x-apisports-key": key},
            params=params,
            timeout=30,
        )
        return self.snapshot("fixtures", payload)
