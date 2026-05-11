from __future__ import annotations

from fp.data_sources.base import JsonProviderAdapter, ProviderSnapshot


class FootballDataOrgAdapter(JsonProviderAdapter):
    provider_name = "football-data.org"
    base_url = "https://api.football-data.org/v4"

    def fetch_matches(
        self,
        competition_code: str,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> ProviderSnapshot:
        key = self.require_key()
        params = {}
        if date_from:
            params["dateFrom"] = date_from
        if date_to:
            params["dateTo"] = date_to
        endpoint = f"competitions/{competition_code}/matches"
        payload = self.fetch_json(
            f"{self.base_url}/{endpoint}",
            headers={"X-Auth-Token": key},
            params=params,
            timeout=30,
        )
        return self.snapshot(endpoint, payload)
