"""Run inside Arrchimedes. Read-only health, catalog and approval-boundary checks."""

import json
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from arrchimedes.config import load

http = build_opener(ProxyHandler({}))


def rpc(method, params, token):
    request = Request(
        "http://127.0.0.1:8000/mcp",
        data=json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        ).encode(),
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
    )
    with http.open(request, timeout=100) as response:
        return json.load(response)["result"]


def read(tool, token):
    result = rpc("tools/call", {"name": tool, "arguments": {}}, token)
    if result.get("isError"):
        raise RuntimeError(f"{tool} failed")
    return json.loads(result["content"][0]["text"])


def main():
    settings = load()
    if settings.approval not in ("operator", "host"):
        raise RuntimeError("Home Media supports operator or host approval")
    try:
        rpc("tools/list", {}, "invalid")
    except HTTPError as exc:
        if exc.code != 401:
            raise
    else:
        raise RuntimeError("Server accepted an invalid bearer")

    token = settings.token
    info = rpc(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "home-media-check", "version": "1"},
        },
        token,
    )
    if info["serverInfo"]["name"] != "arrchimedes":
        raise RuntimeError("Unexpected server")
    listing = rpc("tools/list", {}, token)
    tools = listing["tools"]
    names = {t["name"] for t in tools}
    if listing.get("nextCursor") or len(names) != len(tools):
        raise RuntimeError("Duplicate or incomplete catalog")
    if {"arrchimedes_confirm", "arrchimedes_cancel"} & names:
        raise RuntimeError("MCP approval controls must stay disabled")
    if not all(
        t["name"].split("_")[0] in settings.writes
        for t in tools
        if not t["annotations"]["readOnlyHint"]
    ):
        raise RuntimeError("Unexpected write access")

    # Exercise authenticated API calls without printing personal results.
    checks = {
        "sonarr": "sonarr_health",
        "radarr": "radarr_health",
        "seerr": "seerr_request_counts",
        "tautulli": "tautulli_status",
        "plex": "plex_libraries",
        "prowlarr": "prowlarr_health",
        "bazarr": "bazarr_status",
        "qbittorrent": "qbittorrent_transfer",
        "sabnzbd": "sabnzbd_info",
    }
    writes = {
        t["name"].split("_")[0] for t in tools if not t["annotations"]["readOnlyHint"]
    }
    staged = bool(writes) and settings.approval == "operator"
    if ("arrchimedes_status" in names) != staged:
        raise RuntimeError("Proposal controls disagree with the configured mode")
    for tool in tools:
        if tool["annotations"]["readOnlyHint"]:
            continue
        hint = (
            "Stages a change for approval."
            if staged
            else "Executes immediately when called."
        )
        if not tool["description"].endswith(hint):
            raise RuntimeError(f"Unexpected write behavior for {tool['name']}")
    for service in sorted(settings.endpoints):
        check = checks[service]
        if check not in names:
            raise RuntimeError(f"Missing {check}. Check the tool allowlist.")
        read(check, token)
        if service in settings.writes and service not in writes:
            raise RuntimeError(f"No write tools for {service}")
        print(
            service,
            "read passed",
            f"writes enabled ({settings.approval})"
            if service in writes
            else "read only",
        )
    for tool in ("stack_status", "stack_queues"):
        if tool in names and any("error" in row for row in read(tool, token).values()):
            raise RuntimeError(f"{tool} has an upstream error")
    print(f"{len(names)} distinct tools. Bearer and approval checks passed.")


if __name__ == "__main__":
    main()
