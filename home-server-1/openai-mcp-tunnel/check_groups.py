"""Run on the Docker host. Check discovery and isolation without calling tools."""

import json
import subprocess
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

# Prefixes as returned over MCP, before ChatGPT normalizes tool names.
EXPECTED = {
    "anilist": {"anilist": "anilist_"},
    "gramps": {"Gramps": "Gramps-"},
    "legendkeeper": {"LegendKeeper": "LegendKeeper-"},
    "analytics": {
        "google_analytics": "google_analytics-",
        "google_search_console": "google_search_console-",
    },
    "media": {
        "arrchimedes": (
            "sonarr_",
            "radarr_",
            "seerr_",
            "tautulli_",
            "plex_",
            "bazarr_",
            "prowlarr_",
            "qbittorrent_",
            "sabnzbd_",
            "stack_",
            "arrchimedes_",
        ),
    },
}


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


http = build_opener(ProxyHandler({}), LocalOnly())


def discover(port, path, auth):
    params = {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "check-groups", "version": "1"},
    }

    def rpc(method, args):
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": args}
        req = Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(body).encode(),
            headers={
                "Authorization": auth,
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )
        with http.open(req, timeout=30) as response:
            if response.headers.get_content_type() == "text/event-stream":
                for line in response:
                    if line.startswith(b"data:"):
                        message = json.loads(line[5:])
                        if message.get("id") == 1:
                            return message["result"]
                raise RuntimeError("No MCP result")
            return json.load(response)["result"]

    instructions = rpc("initialize", params).get("instructions", "")
    result = rpc("tools/list", {})
    if result.get("nextCursor"):
        raise RuntimeError("Incomplete catalog, check pagination")
    names = [tool["name"] for tool in result["tools"]]
    if not names or len(set(names)) != len(names):
        raise RuntimeError("Empty catalog or duplicate tool name")
    return set(names), instructions


def main():
    config = json.loads(
        subprocess.check_output(["docker", "compose", "config", "--format", "json"])
    )
    keys, tunnels, catalog = set(), set(), set()
    aliases = {alias for group in EXPECTED.values() for alias in group}
    for service, group in EXPECTED.items():
        env = config["services"][service]["environment"]
        url = urlsplit(env["MCP_SERVER_URL"])
        if url.hostname != "host.docker.internal" or url.scheme != "http":
            raise RuntimeError("This check requires LiteLLM on the local Docker host")
        port = url.port or 80
        if url.path != "/mcp/" + ",".join(group):
            raise RuntimeError(f"{service} has an unexpected route")
        auth = env["LITELLM_MCP_AUTH_HEADER"]
        tunnel = env["CONTROL_PLANE_TUNNEL_ID"]
        if auth in keys or tunnel in tunnels:
            raise RuntimeError(f"{service} reuses a key or tunnel")
        keys.add(auth)
        tunnels.add(tunnel)
        names, instructions = discover(port, url.path, auth)
        prefixes = tuple(
            p
            for value in group.values()
            for p in ((value,) if isinstance(value, str) else value)
        )
        if names & catalog or not all(t.startswith(prefixes) for t in names):
            raise RuntimeError(f"{service} has overlapping or unexpected tools")
        for prefix in group.values():
            if not any(t.startswith(prefix) for t in names):
                raise RuntimeError(f"{service} missing tools for {prefix}")
        if service == "media" and names & {"arrchimedes_confirm", "arrchimedes_cancel"}:
            raise RuntimeError("Home Media must keep approvals outside MCP")
        if discover(port, "/mcp", auth) != (names, instructions):
            raise RuntimeError(f"{service} key scope differs from its route")
        for other in sorted(aliases - group.keys()):
            try:
                discover(port, "/mcp/" + other, auth)
            except HTTPError as error:
                if error.code == 403:
                    continue
                raise
            raise RuntimeError(f"{service} can reach {other}")
        catalog.update(names)
        print(f"{service}: {len(names)} tools, other groups denied")
    print(f"{len(catalog)} distinct tools")


if __name__ == "__main__":
    main()
