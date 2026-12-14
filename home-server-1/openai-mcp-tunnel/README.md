# ChatGPT MCP tunnels

The [MCP stack](../mcps/) runs all nine servers together. LiteLLM keeps one
registration per server. This Compose project runs an outbound OpenAI tunnel
client per ChatGPT plugin. Each client has a private LiteLLM virtual key and
an explicit list of server aliases in its URL. No inbound ports are published.

| ChatGPT plugin | Compose service | LiteLLM aliases | Example prompt |
| --- | --- | --- | --- |
| AniList | anilist | anilist | Which anime on my list air this week? |
| Gramps Genealogy | gramps | Gramps | How are these two relatives connected? |
| LegendKeeper | legendkeeper | LegendKeeper | Find my campaign notes about this city. |
| Web Analytics | analytics | google_analytics,google_search_console | Compare GA4 organic visits with Google Search clicks. |
| Home Media | media | tautulli,sonarr,radarr,seerr | What is playing on Plex, and which requested movies are still downloading? |

## New deployment

1. Register each upstream in LiteLLM with the exact aliases above. Disable
   access for all keys. Use the upstream proxy credentials only in LiteLLM.
2. Create five virtual keys named `ChatGPT | <plugin name>`. Give each key
   only its row's server IDs in `object_permission.mcp_servers`. Look up
   the IDs in LiteLLM, as they can differ from aliases. Use
   `allowed_routes=["/mcp","/mcp/{subpath}"]` and
   `models=["no-default-models"]`. Check team and access group inheritance.
   The URL limits discovery. The virtual key enforces access even at /mcp.
3. In LiteLLM, set tool display names on AniList and Tautulli to each
   upstream name verbatim. For example, use
   `tool_name_to_display_name={"anilist_search":"anilist_search", ...}`
   for all AniList tools. This keeps LiteLLM from adding a second prefix.
   Include newly added tools when updating the mapping. These are shared
   registration settings. Test existing clients after changing mappings.
4. Create a [Platform tunnel](https://platform.openai.com/settings/organization/tunnels)
   for each row with the intended ChatGPT workspace and organization only.
   Use a separate runtime API key with Tunnels Read and Use.
5. Copy .env.example to .env, restrict access with `chmod 600 .env` and
   fill in the five tunnel IDs and virtual keys. Keep the shared runtime
   key and base URL in the same file. Docker administrators can inspect the
   environment. Never publish .env or the expanded Compose configuration.

```sh
docker compose config --quiet
docker compose config --services
python3 check_groups.py
docker compose up -d
docker compose ps
```

6. In [ChatGPT Plugins](https://chatgpt.com/plugins) choose Add custom MCP
   server, select the matching tunnel and choose No authentication. The
   tunnel client supplies its own LiteLLM bearer token. Describe the data,
   common tasks and edit capabilities for this group only. Connect the
   plugin, then try a read before using any write tools.

## Verification

Run `python3 check_groups.py` in this directory on the Docker host with
Python 3.9+ and the local LiteLLM HTTP endpoint. It inspects the resolved
Compose configuration in memory and performs MCP initialization and tool
listing. It checks distinct IDs and keys, expected prefixes, scoped versus
unscoped discovery, and a 403 for each unrelated server. It never calls a
tool. The check targets the stateless LiteLLM gateway and fails on pagination.

Confirm each client's loopback /readyz returns 200 and inspect /metrics for
successful tools/list requests after connecting. With LiteLLM v1.106.6,
server/discover can return 400 before ChatGPT successfully uses standard
MCP discovery. Check the subsequent tools/list result and a real read.
After changing a catalog, refresh tools in the affected plugin's settings.

## Migration and rollback

The original docker-compose.yml still works with an existing legacy .env.
The default for new installations in .env.example is compose.groups.yaml.
On Linux, set COMPOSE_FILE in the private .env to select the deployment.

- **Parallel migration** — Keep the existing settings, add the five pairs
  of values, and set `COMPOSE_FILE=docker-compose.yml:compose.groups.yaml`.
  Run `docker compose config --quiet`, then
  `docker compose up -d --no-deps --no-recreate anilist gramps legendkeeper analytics media`.
  Leave tunnel-client running until active chats finish and the new plugins
  pass verification.
- **Grouped only** — Disconnect the aggregate plugin. While both files are
  selected, run `docker compose stop tunnel-client` and
  `docker compose rm -f tunnel-client`. Set `COMPOSE_FILE=compose.groups.yaml`,
  remove legacy credentials from the live file and block the legacy virtual
  key. Verify that only five clients are running.
- **Rollback** — If the old tunnel is retained, restore the parallel file
  setting and original credentials, unblock the legacy key, start only
  tunnel-client and reconnect the original plugin. Refresh its tool list.
  Keep any rollback credentials outside version control with mode 600.

## Adding services

For another related read-only integration,
add the server to the existing MCP stack and register it privately in
LiteLLM. Add its server ID to the media key, append its alias to the
comma-separated media path, and update EXPECTED in check_groups.py.
Run the check, then `docker compose up -d --no-deps media`. Refresh Home
Media and update its description to reflect what is actually available.
Keep request approvals, downloads, deletions or administrative actions on
a separately scoped key and plugin if they require different permissions.

For an unrelated service, add a new group using the same client and
runtime anchors, a new key and tunnel ID, and a new EXPECTED entry.
No other client needs to restart.

[OpenAI tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
and [LiteLLM MCP permissions](https://docs.litellm.ai/docs/mcp_control).
