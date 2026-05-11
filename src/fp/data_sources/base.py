from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from fp.storage.artifacts import ArtifactStore


CONFIG = "CONFIG"
TIMEOUT = "TIMEOUT"
NETWORK = "NETWORK"
HTTP_STATUS = "HTTP_STATUS"
RATE_LIMIT = "RATE_LIMIT"
AUTH = "AUTH"
DECODE = "DECODE"
NORMALIZATION = "NORMALIZATION"

SECRET_QUERY_PARAMS = {"apikey", "api_key", "key", "token", "access_token", "auth_token"}


class ProviderError(RuntimeError):
    def __init__(
        self,
        provider: str,
        category: str,
        safe_message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
        redacted_url: str | None = None,
    ) -> None:
        self.provider = provider
        self.category = category
        self.status_code = status_code
        self.retryable = retryable
        self.safe_message = safe_message
        self.redacted_url = redacted_url
        super().__init__(self._message())

    def _message(self) -> str:
        parts = [
            f"provider={self.provider}",
            f"category={self.category}",
            f"retryable={self.retryable}",
            f"message={self.safe_message}",
        ]
        if self.status_code is not None:
            parts.insert(2, f"status_code={self.status_code}")
        if self.redacted_url:
            parts.append(f"url={self.redacted_url}")
        return "; ".join(parts)


class ProviderConfigError(ProviderError):
    def __init__(self, provider: str, safe_message: str) -> None:
        super().__init__(
            provider=provider,
            category=CONFIG,
            safe_message=safe_message,
            retryable=False,
        )


class ProviderNormalizationError(ProviderError):
    def __init__(self, provider: str, safe_message: str, *, redacted_url: str | None = None) -> None:
        super().__init__(
            provider=provider,
            category=NORMALIZATION,
            safe_message=safe_message,
            retryable=False,
            redacted_url=redacted_url,
        )


@dataclass(frozen=True)
class ProviderSnapshot:
    provider: str
    endpoint: str
    fetched_at: str
    raw_path: str
    payload: Any


class JsonProviderAdapter:
    provider_name = "provider"

    def __init__(self, api_key: str | None = None, store: ArtifactStore | None = None) -> None:
        self.api_key = api_key
        self.store = store or ArtifactStore()

    def require_key(self) -> str:
        if not self.api_key:
            raise ProviderConfigError(
                self.provider_name,
                f"{self.provider_name} API key is required for live fetches",
            )
        return self.api_key

    def fetch_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 30,
    ) -> Any:
        try:
            response = httpx.get(url, headers=headers, params=params, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException as exc:
            raise self._provider_error(
                TIMEOUT,
                "Provider request timed out.",
                exc=exc,
                url=url,
                params=params,
                retryable=True,
            ) from exc
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            category = _category_for_status(status_code)
            raise self._provider_error(
                category,
                _safe_status_message(category, status_code),
                exc=exc,
                url=url,
                params=params,
                status_code=status_code,
                retryable=_status_retryable(status_code),
            ) from exc
        except httpx.RequestError as exc:
            raise self._provider_error(
                NETWORK,
                "Provider network request failed.",
                exc=exc,
                url=url,
                params=params,
                retryable=True,
            ) from exc
        except ValueError as exc:
            raise self._provider_error(
                DECODE,
                "Provider response was not valid JSON.",
                url=url,
                params=params,
                retryable=False,
            ) from exc

    def snapshot(self, endpoint: str, payload: Any) -> ProviderSnapshot:
        fetched_at = datetime.now(UTC).isoformat()
        safe_endpoint = endpoint.strip("/").replace("/", "_") or "root"
        path = self.store.write_data(f"raw/{self.provider_name}/{safe_endpoint}.json", payload)
        return ProviderSnapshot(self.provider_name, endpoint, fetched_at, str(path), payload)

    def _provider_error(
        self,
        category: str,
        safe_message: str,
        *,
        exc: httpx.RequestError | httpx.HTTPStatusError | None = None,
        url: str | None = None,
        params: dict[str, Any] | None = None,
        status_code: int | None = None,
        retryable: bool = False,
    ) -> ProviderError:
        request_url = _request_url(exc)
        return ProviderError(
            provider=self.provider_name,
            category=category,
            status_code=status_code,
            retryable=retryable,
            safe_message=safe_message,
            redacted_url=redact_url(str(request_url) if request_url else url, params=params),
        )


def redact_url(url: str | None, *, params: dict[str, Any] | None = None) -> str | None:
    if not url:
        return None
    split = urlsplit(str(url))
    query_items = parse_qsl(split.query, keep_blank_values=True)
    if params and not query_items:
        query_items = [(str(key), str(value)) for key, value in params.items()]
    redacted_items = [
        (key, "<redacted>" if key.lower() in SECRET_QUERY_PARAMS else value)
        for key, value in query_items
    ]
    return urlunsplit(
        (
            split.scheme,
            split.netloc,
            split.path,
            urlencode(redacted_items, doseq=True),
            split.fragment,
        )
    )


def _request_url(exc: httpx.RequestError | httpx.HTTPStatusError | None) -> httpx.URL | None:
    if exc is None:
        return None
    request = getattr(exc, "request", None)
    if request is not None:
        return request.url
    response = getattr(exc, "response", None)
    if response is not None and response.request is not None:
        return response.request.url
    return None


def _category_for_status(status_code: int) -> str:
    if status_code in {401, 403}:
        return AUTH
    if status_code == 429:
        return RATE_LIMIT
    return HTTP_STATUS


def _status_retryable(status_code: int) -> bool:
    return status_code == 429 or 500 <= status_code <= 599


def _safe_status_message(category: str, status_code: int) -> str:
    if category == AUTH:
        return "Provider authentication failed."
    if category == RATE_LIMIT:
        return "Provider rate limit was reached."
    return f"Provider returned HTTP status {status_code}."
