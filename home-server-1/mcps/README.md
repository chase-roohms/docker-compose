# MCPs

Dedicated Docker Compose stack for Model Context Protocol servers on `home-server-1`. This stack runs **Gramps Web MCP**, **LegendKeeper MCP**, **Google Analytics MCP**, **Google Search Console MCP**, and **AniList MCP**.

For the Google services, follow [Google setup and LiteLLM/tunnel integration](GOOGLE-SETUP.md)
first: enable the APIs, mount the service-account keys, and set the two Google proxy
tokens. Set the AniList proxy token below before running any Compose commands. The guide includes the incremental commands for an already-running stack.

Gramps Web itself remains in `../gramps/`, and LiteLLM remains in `../lite-llm/`. Neither existing stack needs to be modified.

## Setup

1. Ensure Gramps Web is running on host port **8991** and you can sign in. Have a LegendKeeper API key for your project ready.
2. Copy the example configuration, then fill in your Gramps credentials, tree UUID, and LegendKeeper API key:

   ```bash
   cd ~/docker/docker-compose/home-server-1/mcps
   cp .env.example .env
   chmod 600 .env
   nano .env
   ```

   - `GRAMPS_USERNAME` / `GRAMPS_PASSWORD`: a Gramps Web account with access to your family tree (prefer a dedicated account).
   - `GRAMPS_TREE_ID`: tree UUID from Gramps Web settings, or from `GET /api/metadata/`.
   - `MCP_API_KEY`: independently generated MCP server key, at least 16 characters; e.g. `openssl rand -base64 32`.
   - `MCP_BIND_IP`: the LAN address on which `home-server-1` should accept MCP connections. The example uses `192.168.1.113`, taken from the existing Gramps configuration.
   - `GRAMPS_READ_ONLY=true`: protects your tree while verifying the integration. Change to `false` only when ready to allow writes.
   - `LEGENDKEEPER_API_KEY`: project API key from LegendKeeper **Project Settings → Developers → API Keys** (a paid project owner is required by LegendKeeper's API).
   - `LEGENDKEEPER_MCP_AUTH_TOKEN`: separate random bearer token for the LegendKeeper HTTP endpoint, e.g. `openssl rand -hex 32`.
   - `LEGENDKEEPER_READ_ONLY=true`: starts with only read tools available. Change to `false` and recreate the service when you intentionally want editing capabilities.
   - `LEGENDKEEPER_MCP_PORT=8993`: published LAN port for LegendKeeper.

3. Validate and start:

   ```bash
   docker compose config --quiet
   docker compose pull gramps-mcp legendkeeper-mcp
   docker compose up -d gramps-mcp legendkeeper-mcp
   docker compose ps
   docker compose logs --tail=100 gramps-mcp legendkeeper-mcp
   ```

4. Confirm the MCP container is healthy (the `/health` endpoint checks Gramps Web authentication):

   ```bash
   curl -i "http://192.168.1.113:8992/health"
   curl -i "http://192.168.1.113:8993/healthz"
   ```

Before starting LegendKeeper, you can verify its credentials independently with `docker compose run --rm legendkeeper-mcp check`. The published `/healthz` endpoint checks process health; it is not a substitute for testing API credentials.

## AniList

The local Python MCP server runs behind the same authenticated HTTP proxy as
the Google services. It uses fixed [AniList GraphQL](https://docs.anilist.co/)
operations. Its five read tools read profiles, paginated anime and manga lists, search
results, title details and recommendations. Use `get_list` to confirm entries
when profile statistics lag behind list changes.

Merge the five `ANILIST_*` settings from `.env.example` into the existing private
`.env`. Generate a unique `ANILIST_MCP_AUTH_TOKEN` with `openssl rand -hex 32`.
Compose checks this required variable even for commands targeting other services.
Set `ANILIST_USERNAME` to use a public profile by default, or supply a username
on each profile/list call. No AniList login is needed for public data.

### Optional account access

Leave `ANILIST_ACCESS_TOKEN` empty for public reads. To connect an account,
use a personal [AniList OAuth client](https://docs.anilist.co/guide/auth/)
and set its access token in the private mode-600 `.env`. Keep this token out of
LiteLLM and Git. AniList tokens have broad access and expire after a year.
Repeat authorization and recreate the container to renew. All callers share
the token owner's identity, including access to private entries.

Keep `ANILIST_READ_ONLY=true` for reads only. To enable list management,
set `ANILIST_USERNAME` to the owner's exact username and `ANILIST_READ_ONLY=false`,
recreate the service and refresh the plugin's tools. A token is also required.
If the configured username differs from the signed-in account, edits fail.
Only grant access to callers trusted to edit this account.

- `add_to_watchlist` adds a new anime or manga to Planning and leaves existing entries alone.
- `update_list_entry` changes the selected status, episode/chapter progress, manga volume count
  or score. Scores use a 0–100 scale. Use 80 for 8/10 or 0 to clear.
- `remove_list_entry` deletes the entry, including its progress and rating. It requires
  `confirm=true` and matching media and entry IDs from `get_media`.

Run the offline edit tests without credentials from this directory after building:

```bash
docker run --rm --network none -i --entrypoint /opt/server/bin/python \
  -e PYTHONPATH=/opt local/anilist-mcp:2-proxy0.15.2 - < test_anilist.py
```

### Deploy and verify

```bash
docker compose config --quiet
docker compose up -d --build --no-deps anilist-mcp
docker compose ps anilist-mcp
# After startup, check HTTP authentication, discovery and live AniList reads
docker compose exec -T anilist-mcp /opt/server/bin/python - < check_anilist.py
```

Register `anilist` in LiteLLM using Streamable HTTP, the LAN URL
`http://192.168.1.113:8996/mcp` (adjust IP and port if changed), and the
`ANILIST_MCP_AUTH_TOKEN` bearer value. Keep access restricted. Add the new
server ID to the existing tunnel key's MCP permissions, preserving all other
grants. Verify `get_list` and `search_media` through that key, then refresh the
existing HomeLab plugin's tools. The proxy health check does not call AniList.

## Register in LiteLLM

Use **MCP Servers → Add** in your existing LiteLLM admin interface:

| Field | Value |
| --- | --- |
| Name | `gramps` |
| Transport | Streamable HTTP |
| URL | `http://192.168.1.113:8992/mcp` |
| Authentication | Bearer token |
| Token | The `MCP_API_KEY` value from your private `.env` |

Add a second MCP server in the LiteLLM UI:

| Field | Value |
| --- | --- |
| Name | `legendkeeper` |
| Transport | Streamable HTTP |
| URL | `http://192.168.1.113:8993/mcp` |
| Authentication | Bearer token |
| Token | The `LEGENDKEEPER_MCP_AUTH_TOKEN` value from `.env` |

If `MCP_BIND_IP`, `GRAMPS_MCP_PORT`, or `LEGENDKEEPER_MCP_PORT` changed, substitute your actual URLs. LiteLLM already runs on the same server and can reach the published LAN endpoint without a new Docker network.

Then verify with your existing LiteLLM virtual key:

```bash
curl -sS http://localhost:4000/mcp-rest/tools/list \
  -H "Authorization: Bearer YOUR_LITELLM_VIRTUAL_KEY"
```

After LiteLLM lists Gramps and LegendKeeper tools, grant the existing LiteLLM virtual key access to the new LegendKeeper tools, then restart the existing OpenAI tunnel client to retry MCP initialization. ChatGPT's tunnel connects to LiteLLM; **do not point the OpenAI tunnel at either MCP service directly** if you want one aggregated gateway.

## Security and future writes

- All MCP endpoints bind to the **LAN IP only**, not to a public reverse proxy. Do **not** forward ports 8992–8996 on the router. Each has its own bearer token; keep them out of Git. Google keys and report storage are covered in [Google setup](GOOGLE-SETUP.md).
- `.env` is excluded by the repository's root `.gitignore`. Docker administrators can inspect container environment variables.
- **Read-only is enabled by default for all five services.** After backing up your tree, set `GRAMPS_READ_ONLY=false` and recreate the Gramps service to enable create/update tools. Set `LEGENDKEEPER_READ_ONLY=false` and recreate LegendKeeper only when you want its write tools.
- For safety, `GRAMPS_CONFIRMATION=required` with stateless HTTP prevents delete, merge and undo tools from executing even after read-only is disabled. Only revisit these settings if you deliberately want those operations and understand the confirmation behavior.
- Gramps and LegendKeeper need no local data volume here. Gramps Web stores the family tree; LegendKeeper stores the campaign data. Their MCP services communicate with their APIs.
- LegendKeeper image uploading from local disk is not configured in this stack. URL-based upload support depends on LegendKeeper MCP settings.

## Upstream

- [Scormave/gramps-web-mcp](https://github.com/Scormave/gramps-web-mcp)
- [Official MCP installation reference](https://github.com/Scormave/gramps-web-mcp/blob/main/GrampsWeb.Mcp/docs/INSTALLATION.md)
- [MCP HTTP authentication reference](https://github.com/Scormave/gramps-web-mcp/blob/main/GrampsWeb.Mcp/docs/CONFIGURATION.md#http-authentication)

- [chase-roohms/legendkeeper-mcp](https://github.com/chase-roohms/legendkeeper-mcp)
