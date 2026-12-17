import asyncio

import httpx

from ftbot.intra import IntraClient, IntraError, TokenRejected


def _client(handler: object) -> IntraClient:
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
    http = httpx.AsyncClient(base_url="https://api.intra.42.fr",
                             transport=transport)
    return IntraClient("id", "secret", http=http)


def test_token_is_cached_and_sent() -> None:
    calls = {"token": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            calls["token"] += 1
            return httpx.Response(200, json={"access_token": "abc",
                                             "expires_in": 7200})
        assert request.headers["Authorization"] == "Bearer abc"
        return httpx.Response(200, json={"login": "someone"})

    async def run() -> None:
        client = _client(handler)
        await client.user("someone")
        await client.user("someone")
        await client.close()

    asyncio.run(run())
    assert calls["token"] == 1


def test_not_found_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "abc"})
        return httpx.Response(404)

    async def run() -> None:
        client = _client(handler)
        try:
            await client.user("nobody")
        except IntraError as err:
            assert "Not found" in str(err)
        else:
            raise AssertionError("expected IntraError")
        finally:
            await client.close()

    asyncio.run(run())


def test_code_exchange_and_refresh() -> None:
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/oauth/token"
        form = dict(httpx.QueryParams(request.content.decode()))
        seen.append(form)
        if form["grant_type"] == "refresh_token" and form["refresh_token"] == "bad":
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(200, json={"access_token": "a2",
                                         "refresh_token": "r2",
                                         "expires_in": 7200})

    async def run() -> None:
        client = _client(handler)
        url = client.authorize_url("https://x/oauth/callback", "st")
        assert "scope=public+projects" in url and "state=st" in url
        tokens = await client.exchange_code("c", "https://x/oauth/callback")
        assert tokens.refresh_token == "r2"
        refreshed = await client.refresh("r1")
        assert refreshed.access_token == "a2"
        try:
            await client.refresh("bad")
        except TokenRejected:
            pass
        else:
            raise AssertionError("expected TokenRejected")
        await client.close()

    asyncio.run(run())
    assert seen[0]["grant_type"] == "authorization_code"
    assert seen[0]["redirect_uri"] == "https://x/oauth/callback"
    assert seen[1]["refresh_token"] == "r1"


def test_campus_locations_pages_and_cache() -> None:
    pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "abc"})
        assert request.url.path == "/v2/campus/64/locations"
        assert request.url.params["filter[active]"] == "true"
        page = request.url.params["page[number]"]
        pages.append(page)
        count = 100 if page == "1" else 3
        return httpx.Response(200, json=[{"host": f"h{n}"}
                                         for n in range(count)])

    async def run() -> None:
        client = _client(handler)
        first = await client.campus_locations(64)
        second = await client.campus_locations(64)
        await client.close()
        assert len(first) == len(second) == 103

    asyncio.run(run())
    assert pages == ["1", "2"]
