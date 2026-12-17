import asyncio

import httpx

from ftbot.intra import IntraClient, IntraError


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
