"""Async client for the 42 intra API.

Two kinds of token are used:
- the app's own token (client_credentials) for public look-ups;
- each person's own token (authorization code flow) for their own data,
  such as upcoming evaluations and evaluation slots.

The intra rate limit is per app (about 2 requests per second), so every
request, whoever's token it uses, goes through one shared limiter.
"""

import asyncio
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

BASE_URL = "https://api.intra.42.fr"
MIN_INTERVAL = 0.55
# "projects" is needed for /v2/me/slots and writing slots.
USER_SCOPE = "public projects"


class IntraError(Exception):
    """Raised when the 42 API returns an error the user should see."""


class TokenRejected(IntraError):
    """A person's token is expired or revoked (HTTP 401)."""


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    refresh_token: str
    expires_at: float  # Unix time


def _error_text(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return ""
    if isinstance(body, dict):
        for key in ("error_description", "message", "error"):
            if body.get(key):
                return str(body[key])[:200]
        return str(body)[:200] if body else ""
    return ""


class IntraClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._http = http or httpx.AsyncClient(base_url=BASE_URL, timeout=15)
        self._token: str | None = None
        self._token_expires = 0.0
        self._lock = asyncio.Lock()
        self._last_call = 0.0

    async def close(self) -> None:
        await self._http.aclose()

    async def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        async with self._lock:
            wait = MIN_INTERVAL - (time.monotonic() - self._last_call)
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                return await self._http.request(method, path, **kwargs)
            except httpx.HTTPError as err:
                raise IntraError("Could not reach the 42 API.") from err
            finally:
                self._last_call = time.monotonic()

    # ---- the app's own token -------------------------------------------

    async def _app_token(self) -> str:
        if self._token and time.monotonic() < self._token_expires - 60:
            return self._token
        resp = await self._send(
            "POST",
            "/oauth/token",
            data={
                "grant_type": "client_credentials",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
            },
        )
        if resp.status_code != 200:
            raise IntraError(
                f"Could not get a 42 API token (HTTP {resp.status_code})."
            )
        body = resp.json()
        self._token = str(body["access_token"])
        self._token_expires = time.monotonic() + float(
            body.get("expires_in", 7200)
        )
        return self._token

    @staticmethod
    def _check(resp: httpx.Response) -> Any:
        if resp.status_code == 204:
            return None
        if resp.status_code == 401:
            raise TokenRejected("The 42 API refused the token.")
        if resp.status_code == 403:
            raise IntraError("The 42 API does not allow this for this account.")
        if resp.status_code == 404:
            raise IntraError("Not found on the intra.")
        if resp.status_code == 429:
            raise IntraError("The 42 API rate limit was hit. Wait a moment.")
        if resp.status_code >= 400:
            detail = _error_text(resp)
            extra = f": {detail}" if detail else ""
            raise IntraError(f"42 API error (HTTP {resp.status_code}){extra}")
        return resp.json()

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        token = await self._app_token()
        resp = await self._send(
            "GET", path, params=params,
            headers={"Authorization": f"Bearer {token}"},
        )
        if resp.status_code == 401:
            self._token = None
            raise IntraError("The 42 API refused the token. Try again.")
        return self._check(resp)

    async def user(self, login: str) -> dict[str, Any]:
        data = await self.get(f"/v2/users/{login}")
        return dict(data)

    async def locations_stats(
        self, login: str, begin_at: str, end_at: str
    ) -> dict[str, str]:
        data = await self.get(
            f"/v2/users/{login}/locations_stats",
            params={"begin_at": begin_at, "end_at": end_at},
        )
        return {str(k): str(v) for k, v in dict(data).items()}

    async def projects(self, login: str) -> list[dict[str, Any]]:
        data = await self.get(
            f"/v2/users/{login}/projects_users",
            params={"page[size]": 100, "sort": "-updated_at"},
        )
        return list(data)

    async def upcoming_evals(self, login: str) -> list[dict[str, Any]]:
        data = await self.get(
            f"/v2/users/{login}/scale_teams",
            params={"filter[future]": "true", "sort": "begin_at"},
        )
        return list(data)

    # ---- each person's own token (authorization code flow) -------------

    def authorize_url(self, redirect_uri: str, state: str) -> str:
        query = urlencode({
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": USER_SCOPE,
            "state": state,
        })
        return f"{BASE_URL}/oauth/authorize?{query}"

    async def _token_request(self, data: dict[str, str]) -> TokenSet:
        data = {
            **data,
            "client_id": self._client_id,
            "client_secret": self._client_secret,
        }
        resp = await self._send("POST", "/oauth/token", data=data)
        if resp.status_code in (400, 401):
            raise TokenRejected("42 did not accept the sign-in. Sign in again.")
        if resp.status_code != 200:
            raise IntraError(f"42 sign-in failed (HTTP {resp.status_code}).")
        body = resp.json()
        refresh = body.get("refresh_token")
        if not refresh:
            raise IntraError("42 sent no refresh token.")
        return TokenSet(
            access_token=str(body["access_token"]),
            refresh_token=str(refresh),
            expires_at=time.time() + float(body.get("expires_in", 7200)),
        )

    async def exchange_code(self, code: str, redirect_uri: str) -> TokenSet:
        return await self._token_request({
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        })

    async def refresh(self, refresh_token: str) -> TokenSet:
        # 42 rotates the refresh token: always store the new one.
        return await self._token_request({
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        })

    async def as_user(
        self,
        access_token: str,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
    ) -> Any:
        resp = await self._send(
            method, path, params=params, data=data,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        return self._check(resp)
