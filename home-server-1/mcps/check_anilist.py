"""Run inside anilist-mcp with the server interpreter. Makes live read calls."""

import asyncio
import json
import os

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def check():
    url = "http://127.0.0.1:8000"
    token = os.environ["MCP_PROXY_AUTH_TOKEN"]
    async with httpx.AsyncClient() as client:
        for headers in ({}, {"Authorization": "Bearer invalid"}):
            assert (
                await client.get(url + "/healthz", headers=headers)
            ).status_code == 401
            assert (await client.post(url + "/mcp", headers=headers)).status_code == 401
        client.headers["Authorization"] = f"Bearer {token}"
        assert (await client.get(url + "/healthz")).status_code == 204
        bad_host = await client.post(url + "/mcp", headers={"Host": "bad.invalid"})
        assert bad_host.status_code in (400, 403, 421)
        async with (
            streamable_http_client(url + "/mcp", http_client=client) as (
                read,
                write,
                _,
            ),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert all(t.annotations.readOnlyHint for t in tools)
            assert {t.name for t in tools} == {
                "get_profile",
                "get_list",
                "search_media",
                "get_media",
                "get_recommendations",
            }

            async def call(name, **args):
                result = await session.call_tool(name, args)
                assert not result.isError, name
                print(name, "OK")
                return result.structuredContent or json.loads(result.content[0].text)

            search = await call("search_media", title="Cowboy Bebop")
            assert any(m["id"] == 1 for m in search["media"])
            assert (await call("get_media", media_id=1))["id"] == 1
            assert (await call("get_recommendations", media_id=1))["nodes"]
            if os.getenv("ANILIST_USERNAME") or os.getenv("ANILIST_ACCESS_TOKEN"):
                profile = await call("get_profile")
                entries = await call("get_list", limit=5)
                assert profile["id"] and isinstance(entries["mediaList"], list)
                print("Watchlist entries on first page:", len(entries["mediaList"]))
            assert (await session.call_tool("get_list", {"limit": 26})).isError


asyncio.run(check())
