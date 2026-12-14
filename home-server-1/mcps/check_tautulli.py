"""Run inside tautulli-mcp with the proxy interpreter. Makes live read calls."""

import asyncio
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
            tools = {tool.name for tool in (await session.list_tools()).tools}
            assert len(tools) == 19 and all(t.startswith("tautulli_") for t in tools)
            print("Tools discovered:", len(tools))
            for name, marker in (
                ("tautulli_status", "Reachable: yes"),
                ("tautulli_activity", "active stream"),
                ("tautulli_library_stats", "Library statistics:"),
            ):
                assert name in tools
                result = await session.call_tool(name, {})
                assert not result.isError and marker in result.content[0].text, name
                print(name, "OK")


asyncio.run(check())
