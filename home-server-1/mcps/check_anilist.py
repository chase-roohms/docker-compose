"""Run inside anilist-mcp with the server interpreter. Makes live read calls."""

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
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            print("Tools discovered:", len(tools))
            assert len(tools) == 55
            assert all(name.startswith("anilist_") for name in tools)
            for name in (
                "add_to_list",
                "update_progress",
                "rate",
                "delete_from_list",
                "batch_update",
                "undo",
                "activity",
                "favourite",
                "react",
            ):
                assert tools["anilist_" + name].annotations.readOnlyHint is False, name
            assert {
                "anilist_taste",
                "anilist_watch_order",
                "anilist_pick",
            } <= tools.keys()

            for name in ("anilist_rate", "anilist_add_to_list"):
                schema = tools[name].inputSchema
                raw = schema["properties"]["scoreRaw"]
                assert (
                    raw["type"] == "integer"
                    and raw["minimum"] == 0
                    and raw["maximum"] == 100
                )
                assert schema["properties"]["score"]["maximum"] == 100
                assert not {"score", "scoreRaw"}.intersection(
                    schema.get("required", [])
                )
            print("Exact 100-point inputs verified")

            async def read(name, **args):
                assert tools[name].annotations.readOnlyHint is True
                result = await session.call_tool(name, args)
                assert not result.isError, name
                print(name, "OK")
                return result.content[0].text

            identity = await read("anilist_whoami")
            username = os.getenv("ANILIST_USERNAME")
            if os.getenv("ANILIST_READ_ONLY", "true") == "false":
                assert identity.startswith("Authenticated as:")
                if username:
                    assert (
                        identity.splitlines()[0].casefold()
                        == f"Authenticated as: {username}".casefold()
                    )
                print("Authenticated account verified")
            else:
                assert "ANILIST_TOKEN is not set" in identity
            search = await read("anilist_search", query="Cowboy Bebop")
            assert "Cowboy Bebop" in search
            if username:
                entries = await read("anilist_list", type="ANIME", limit=5)
                assert username.casefold() in entries.casefold()


asyncio.run(check())
