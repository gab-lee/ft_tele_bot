"""Small async client for the 42 intra API (client_credentials flow)."""

import asyncio
import time
from typing import Any

import httpx

BASE_URL = "https://api.intra.42.fr"
# The intra allows about 2 requests per second per app.
MIN_INTERVAL = 0.55


class IntraError(Exception):
    """Raised when the 42 API returns an error the user should see."""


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

    async def _get_token(self) -> str:
        if self._token and time.monotonic() < self._token_expires - 60:
            return self._token
        resp = await self._http.post(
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

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        async with self._lock:
            wait = MIN_INTERVAL - (time.monotonic() - self._last_call)
            if wait > 0:
                await asyncio.sleep(wait)
            token = await self._get_token()
            resp = await self._http.get(
                path,
                params=params,
                headers={"Authorization": f"Bearer {token}"},
            )
            self._last_call = time.monotonic()
        if resp.status_code == 404:
            raise IntraError("Not found on the intra.")
        if resp.status_code == 401:
            self._token = None
            raise IntraError("The 42 API refused the token. Try again.")
        if resp.status_code == 429:
            raise IntraError("The 42 API rate limit was hit. Wait a moment.")
        if resp.status_code >= 400:
            raise IntraError(f"42 API error (HTTP {resp.status_code}).")
        return resp.json()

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
