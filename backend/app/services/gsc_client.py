import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import quote, urlencode

import httpx

from app.clock import utcnow
from app.config import Settings
from app.services.matching import SiteEntry, parse_site_list
from app.services.windows import backoff_seconds

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GSC_SITES_URL = "https://www.googleapis.com/webmasters/v3/sites"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class OAuthError(Exception):
    pass


class OAuthRevoked(OAuthError):
    pass


class GscApiError(Exception):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class OAuthTokens:
    access_token: str
    refresh_token: str | None
    expires_at: object
    scopes: str


def authorization_url(state: str, settings: Settings) -> str:
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": settings.gsc_scope,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def _token_from_payload(payload: dict, fallback_refresh: str | None = None) -> OAuthTokens:
    access = payload.get("access_token")
    if not access:
        raise OAuthError("O Google não devolveu um token de acesso.")
    expires_in = int(payload.get("expires_in") or 3600)
    return OAuthTokens(
        access_token=access,
        refresh_token=payload.get("refresh_token") or fallback_refresh,
        expires_at=utcnow() + timedelta(seconds=expires_in),
        scopes=payload.get("scope") or "",
    )


def _raise_for_token_response(response: httpx.Response) -> dict:
    if response.status_code < 400:
        return response.json()
    message = "Falha ao renovar o acesso ao Google."
    try:
        body = response.json()
        error = body.get("error")
        if isinstance(error, str):
            if error == "invalid_grant":
                raise OAuthRevoked("O acesso foi revogado ou expirou. Conecte a conta novamente.")
            message = error
        elif isinstance(error, dict) and error.get("message"):
            message = error["message"]
    except OAuthRevoked:
        raise
    except Exception:
        message = "Falha ao renovar o acesso ao Google."
    raise OAuthError(message)


def exchange_authorization_code(code: str, settings: Settings, http: httpx.Client | None = None) -> OAuthTokens:
    owns_client = http is None
    http = http or httpx.Client(timeout=30)
    try:
        response = http.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        payload = _raise_for_token_response(response)
        tokens = _token_from_payload(payload)
        if not tokens.refresh_token:
            raise OAuthError(
                "O Google não enviou um refresh token. Repita a conexão e aceite o consentimento de leitura."
            )
        return tokens
    finally:
        if owns_client:
            http.close()


def refresh_access_token(
    refresh_token: str, settings: Settings, http: httpx.Client | None = None
) -> OAuthTokens:
    owns_client = http is None
    http = http or httpx.Client(timeout=30)
    try:
        response = http.post(
            GOOGLE_TOKEN_URL,
            data={
                "refresh_token": refresh_token,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "grant_type": "refresh_token",
            },
        )
        payload = _raise_for_token_response(response)
        return _token_from_payload(payload, fallback_refresh=refresh_token)
    finally:
        if owns_client:
            http.close()


def google_error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except Exception:
        return f"O Google respondeu com o status {response.status_code}."
    error = body.get("error")
    if isinstance(error, dict) and error.get("message"):
        return str(error["message"])
    if isinstance(error, str):
        return error
    return f"O Google respondeu com o status {response.status_code}."


class GoogleSearchConsoleClient:
    def __init__(
        self,
        access_token_supplier: Callable[[bool], str],
        *,
        rate_limiter,
        max_retries: int,
        backoff_base: float,
        backoff_cap: float,
        http: httpx.Client | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self._supplier = access_token_supplier
        self._token: str | None = None
        self.rate_limiter = rate_limiter
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self.http = http or httpx.Client(timeout=60)
        self.sleeper = sleeper
        self.rng = rng or random.Random()
        self._owns_http = http is None

    def close(self) -> None:
        if self._owns_http:
            self.http.close()

    def _headers(self) -> dict[str, str]:
        if not self._token:
            self._token = self._supplier(False)
        return {"Authorization": f"Bearer {self._token}"}

    def _delay(self, failed_attempt: int, retry_after: str | None) -> float:
        base = backoff_seconds(failed_attempt, self.backoff_base, self.backoff_cap, retry_after)
        return base * self.rng.uniform(0.8, 1.2)

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        refreshed = False
        attempt = 0
        while True:
            attempt += 1
            self.rate_limiter.acquire()
            try:
                response = self.http.request(method, url, headers=self._headers(), **kwargs)
            except httpx.TransportError as exc:
                if attempt >= self.max_retries:
                    raise GscApiError("Falha de rede ao falar com o Google.") from exc
                self.sleeper(self._delay(attempt, None))
                continue

            if response.status_code == 401 and not refreshed:
                refreshed = True
                self._token = self._supplier(True)
                continue

            if response.status_code in RETRYABLE_STATUS and attempt < self.max_retries:
                self.sleeper(self._delay(attempt, response.headers.get("Retry-After")))
                continue

            if response.status_code >= 400:
                raise GscApiError(google_error_message(response), response.status_code)
            return response

    def list_sites(self) -> list[SiteEntry]:
        response = self.request("GET", GSC_SITES_URL)
        return parse_site_list(response.json())

    def query_page(self, site_url: str, body: dict) -> dict:
        encoded = quote(site_url, safe="")
        url = f"{GSC_SITES_URL}/{encoded}/searchAnalytics/query"
        response = self.request("POST", url, json=body)
        payload = response.json()
        if not isinstance(payload, dict):
            raise GscApiError("Resposta inesperada do Search Console.")
        return payload
