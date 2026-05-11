import httpx
import pytest

from fp.data_sources.api_football import ApiFootballAdapter
from fp.data_sources.base import (
    AUTH,
    DECODE,
    HTTP_STATUS,
    NETWORK,
    RATE_LIMIT,
    TIMEOUT,
    ProviderConfigError,
    ProviderError,
)
from fp.data_sources.football_data_org import FootballDataOrgAdapter
from fp.data_sources.odds_api import TheOddsApiAdapter
from fp.api.services import ProductReadService


def test_provider_adapters_require_keys_before_live_fetch() -> None:
    with pytest.raises(ProviderConfigError):
        FootballDataOrgAdapter().fetch_matches("PL")
    with pytest.raises(ProviderConfigError):
        TheOddsApiAdapter().fetch_odds("soccer_epl")
    with pytest.raises(ProviderConfigError):
        ApiFootballAdapter().fetch_fixtures(39, 2025)


def test_provider_timeout_is_normalized(monkeypatch) -> None:
    def raise_timeout(url, headers=None, params=None, timeout=None):
        request = httpx.Request("GET", httpx.URL(url, params=params))
        raise httpx.TimeoutException("raw timeout detail", request=request)

    monkeypatch.setattr("fp.data_sources.base.httpx.get", raise_timeout)

    with pytest.raises(ProviderError) as raised:
        FootballDataOrgAdapter("fixture-key").fetch_matches("PL")

    exc = raised.value
    assert exc.provider == "football-data.org"
    assert exc.category == TIMEOUT
    assert exc.status_code is None
    assert exc.retryable is True
    assert "raw timeout detail" not in str(exc)


def test_provider_network_error_is_normalized(monkeypatch) -> None:
    def raise_network(url, headers=None, params=None, timeout=None):
        request = httpx.Request("GET", httpx.URL(url, params=params))
        raise httpx.ConnectError("socket failure", request=request)

    monkeypatch.setattr("fp.data_sources.base.httpx.get", raise_network)

    with pytest.raises(ProviderError) as raised:
        ApiFootballAdapter("fixture-key").fetch_fixtures(39, 2025)

    exc = raised.value
    assert exc.provider == "api-football"
    assert exc.category == NETWORK
    assert exc.retryable is True
    assert "socket failure" not in str(exc)


@pytest.mark.parametrize(
    ("status_code", "expected_category", "expected_retryable"),
    [
        (401, AUTH, False),
        (403, AUTH, False),
        (429, RATE_LIMIT, True),
        (500, HTTP_STATUS, True),
    ],
)
def test_provider_http_status_is_normalized_and_redacted(
    monkeypatch,
    status_code: int,
    expected_category: str,
    expected_retryable: bool,
) -> None:
    secret = "odds-secret-value"

    def return_status(url, headers=None, params=None, timeout=None):
        request = httpx.Request("GET", httpx.URL(url, params=params))
        return httpx.Response(status_code, json={"error": "provider detail"}, request=request)

    monkeypatch.setattr("fp.data_sources.base.httpx.get", return_status)

    with pytest.raises(ProviderError) as raised:
        TheOddsApiAdapter(secret).fetch_odds("soccer_epl")

    exc = raised.value
    message = str(exc)
    assert exc.provider == "the-odds-api"
    assert exc.category == expected_category
    assert exc.status_code == status_code
    assert exc.retryable is expected_retryable
    assert secret not in message
    assert "apiKey=odds-secret-value" not in message
    assert "apiKey=%3Credacted%3E" in message


def test_provider_invalid_json_is_normalized(monkeypatch) -> None:
    def return_invalid_json(url, headers=None, params=None, timeout=None):
        request = httpx.Request("GET", httpx.URL(url, params=params))
        return httpx.Response(200, content=b"not-json", request=request)

    monkeypatch.setattr("fp.data_sources.base.httpx.get", return_invalid_json)

    with pytest.raises(ProviderError) as raised:
        FootballDataOrgAdapter("fixture-key").fetch_matches("PL")

    exc = raised.value
    assert exc.provider == "football-data.org"
    assert exc.category == DECODE
    assert exc.retryable is False
    assert "not-json" not in str(exc)


def test_service_returns_structured_provider_block_without_secret(monkeypatch) -> None:
    secret = "odds-service-secret"
    monkeypatch.setenv("THE_ODDS_API_KEY", secret)

    def return_status(url, headers=None, params=None, timeout=None):
        request = httpx.Request("GET", httpx.URL(url, params=params))
        return httpx.Response(429, json={"message": "quota"}, request=request)

    monkeypatch.setattr("fp.data_sources.base.httpx.get", return_status)

    result = ProductReadService().sync_odds()

    assert result["run_status"] == "BLOCKED_PROVIDER"
    assert result["provider"] == "the-odds-api"
    assert result["category"] == RATE_LIMIT
    assert result["retryable"] is True
    assert result["data_status"] == "UNAVAILABLE"
    assert secret not in str(result)
    assert "apiKey=%3Credacted%3E" in result["redacted_url"]


def test_service_returns_normalization_block(monkeypatch) -> None:
    monkeypatch.setenv("THE_ODDS_API_KEY", "odds-service-secret")

    def return_valid_json(url, headers=None, params=None, timeout=None):
        request = httpx.Request("GET", httpx.URL(url, params=params))
        return httpx.Response(200, json=[{"id": "bad-shape"}], request=request)

    def raise_normalization(payload, raw_path):
        raise ValueError("raw provider structure detail")

    monkeypatch.setattr("fp.data_sources.base.httpx.get", return_valid_json)
    monkeypatch.setattr("fp.api.services.odds_api_events_to_normalized", raise_normalization)

    result = ProductReadService().sync_odds()

    assert result["run_status"] == "BLOCKED_PROVIDER"
    assert result["provider"] == "the-odds-api"
    assert result["category"] == "NORMALIZATION"
    assert result["reason"] == "Provider payload normalization failed."
    assert "raw provider structure detail" not in str(result)


def test_service_returns_fixture_normalization_block(monkeypatch) -> None:
    monkeypatch.setenv("FOOTBALL_DATA_ORG_API_KEY", "fixture-service-secret")

    def return_valid_json(url, headers=None, params=None, timeout=None):
        request = httpx.Request("GET", httpx.URL(url, params=params))
        return httpx.Response(200, json={"matches": []}, request=request)

    def raise_normalization(payload, raw_path):
        raise ValueError("raw fixture detail")

    monkeypatch.setattr("fp.data_sources.base.httpx.get", return_valid_json)
    monkeypatch.setattr("fp.api.services.football_data_org_matches_to_canonical", raise_normalization)

    result = ProductReadService().sync_football_data_org_fixtures()

    assert result["run_status"] == "BLOCKED_PROVIDER"
    assert result["provider"] == "football-data.org"
    assert result["category"] == "NORMALIZATION"
    assert result["reason"] == "Provider payload normalization failed."
    assert "raw fixture detail" not in str(result)
