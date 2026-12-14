"""Run inside a media MCP container. Print only tool names and test outcomes."""

import asyncio
import json
import os

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main():
    service = os.environ["MEDIA_SERVICE"]
    url = "http://127.0.0.1:8000/mcp"
    async with httpx.AsyncClient(timeout=30) as client:
        for headers in ({}, {"Authorization": "Bearer wrong"}):
            assert (await client.post(url, headers=headers)).status_code == 401
        client.headers["Authorization"] = "Bearer " + os.environ["MCP_PROXY_AUTH_TOKEN"]
        assert (
            await client.post(url, headers={"Host": "invalid.test"})
        ).status_code in (400, 403, 421)
        async with (
            streamable_http_client(url, http_client=client) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            tools = (await session.list_tools()).tools
            names = {tool.name for tool in tools}
            expected = {"library", "calendar", "queue", "history", "health"}
            if service == "sonarr":
                expected |= {"episodes", "missing"}
            elif service == "seerr":
                expected = {
                    "request_counts",
                    "requests_list",
                    "request_status",
                    "search",
                }
            assert names == expected
            assert all(t.annotations and t.annotations.readOnlyHint for t in tools)

            async def call(name, **args):
                result = await session.call_tool(name, args)
                assert not result.isError and result.content, name
                assert os.environ["MEDIA_API_KEY"] not in str(result)
                print(service, name, "OK")
                return result.structuredContent or json.loads(result.content[0].text)

            if service == "seerr":
                await call("request_counts")
                await call("search", query="Inception")
                requests = await call("requests_list", limit=2)
                if requests["items"]:
                    await call("request_status", request_id=requests["items"][0]["id"])
            else:
                for name in ("health", "queue", "history", "calendar"):
                    await call(name)
                library = await call("library", limit=2)
                if service == "sonarr":
                    await call("missing")
                    if library["items"]:
                        await call(
                            "episodes", series_id=library["items"][0]["id"], limit=2
                        )

            invalid = await session.call_tool(
                "requests_list" if service == "seerr" else "library", {"limit": 100000}
            )
            assert invalid.isError


asyncio.run(main())
