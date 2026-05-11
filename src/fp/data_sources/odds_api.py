from __future__ import annotations

from fp.data_sources.base import JsonProviderAdapter, ProviderSnapshot


class TheOddsApiAdapter(JsonProviderAdapter):
    provider_name = "the-odds-api"
    base_url = "https://api.the-odds-api.com/v4"

    def fetch_odds(
        self,
        sport_key: str,
        regions: str = "uk",
        markets: str = "h2h",
        odds_format: str = "decimal",
    ) -> ProviderSnapshot:
        key = self.require_key()
        endpoint = f"sports/{sport_key}/odds"
        payload = self.fetch_json(
            f"{self.base_url}/{endpoint}",
            params={
                "apiKey": key,
                "regions": regions,
                "markets": markets,
                "oddsFormat": odds_format,
            },
            timeout=30,
        )
        return self.snapshot(endpoint, payload)
