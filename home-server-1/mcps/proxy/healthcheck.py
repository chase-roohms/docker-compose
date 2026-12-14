"""Probe the authenticated proxy without calling upstream APIs or printing credentials."""

import os
import urllib.request

request = urllib.request.Request(
    "http://127.0.0.1:8000/healthz",
    headers={"Authorization": f"Bearer {os.environ['MCP_PROXY_AUTH_TOKEN']}"},
)
with urllib.request.urlopen(request, timeout=4) as response:
    if response.status != 204:
        raise SystemExit(1)
