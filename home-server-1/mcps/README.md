# MCPs

This Compose project runs Gramps Web, LegendKeeper, Google Analytics, Google Search Console, AniList and [Arrchimedes](https://github.com/chase-roohms/arrchimedes) on `home-server-1`.

For the Google services, follow [Google setup and LiteLLM/tunnel integration](GOOGLE-SETUP.md)
first: enable the APIs, mount the service-account keys, and set the two Google proxy
tokens. Set the AniList proxy token and the Arrchimedes token and media credentials below before running any Compose commands. The guide includes the incremental commands for an already-running stack.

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

The [Home Lab fork of ani-mcp](https://github.com/chase-roohms/ani-mcp) publishes
a Linux amd64 image to GHCR after tests pass on main. Compose pins the image
by digest. It includes the non-root server, authenticated Streamable HTTP
proxy and health probe. For upgrades, use the digest of a successful CI run,
update the image reference and run the commands below.

### Exact scores

Pass `scoreRaw` to `anilist_rate` or `anilist_add_to_list` for an integer from 0
to 100. Use `scoreRaw: 97` for 97/100, `scoreRaw: 10` for 10/100 and zero to clear.
The older `score` field accepts 0–10 in tenths or whole numbers 11–100. Both
`score: 9.7` and `score: 97` send 97/100, while `score: 10` sends 100/100.
Send just one field, or omit both during a status-only add. Batch edits keep
the upstream 0–10 scale.

### Account access

Merge the five `ANILIST_*` settings from `.env.example` into the mode-600 private
`.env`. Generate a unique `ANILIST_MCP_AUTH_TOKEN` with `openssl rand -hex 32`.
This bearer token authenticates LiteLLM to the proxy. Compose checks it even
when targeting other services. Existing deployments can keep the same settings.

- **Public reads** use `ANILIST_USERNAME` as the default profile. With the default
  `ANILIST_READ_ONLY=true`, the launcher withholds the account token. Upstream
  still advertises the full catalog, but authenticated actions cannot run.
- **Account access** requires `ANILIST_READ_ONLY=false` and a valid
  [AniList OAuth access token](https://docs.anilist.co/guide/auth/) in
  `ANILIST_ACCESS_TOKEN`. The launcher passes this to ani-mcp as `ANILIST_TOKEN`.
  Keep the account token out of Git and LiteLLM. Renew it before expiry and
  recreate the container. Set the matching username and verify `anilist_whoami`
  before using writes. The token owner is the account edited by all callers.

Only grant access to trusted callers. The upstream catalog includes bulk edits,
deletions, favourites, posts and reactions. Use `anilist_lookup` before adding
a title because `anilist_add_to_list` can also change an existing entry's status.
Use `PLANNING` for the backlog. Deletion accepts an
entry ID or a media ID without a separate confirmation field. Preview bulk edits
with `dryRun: true`. Undo history is shared in memory and lost on restart.

### Deploy and verify

```bash
docker compose config --quiet
docker compose pull anilist-mcp
docker compose up -d --no-deps --wait anilist-mcp
docker compose exec -T anilist-mcp /opt/proxy/bin/python - < check_anilist.py
```

The check verifies HTTP authentication, tool discovery, account mode and live
reads without applying edits. The container health probe checks the proxy only.

Keep the existing LiteLLM registration and tunnel key when upgrading. For a new
installation register `anilist` using Streamable HTTP at
`http://192.168.1.113:8996/mcp` (adjust IP and port as needed) with the
`ANILIST_MCP_AUTH_TOKEN` bearer value. Grant the restricted server only to the AniList tunnel key. Verify `anilist_whoami` and `anilist_list`
through the gateway. Refresh tools in the AniList plugin after upgrading.

## Home Media with Arrchimedes

Arrchimedes handles Sonarr, Radarr, Seerr, Tautulli, Plex, Bazarr, Prowlarr,
qBittorrent and SABnzbd. It joins the existing `lite-llm_default` Docker network
and publishes no host ports. Start LiteLLM first. If the network is renamed, set
`LITELLM_NETWORK` accordingly. Stop and remove the Arrchimedes container before
removing that network. Other MCP services keep their existing LAN endpoints.

1. Copy the Arrchimedes settings from `.env.example` to the private `.env`.
   Generate an independent `ARRCHIMEDES_TOKEN` with `openssl rand -hex 32`.
   Supply each service's base URL and its own credential. Use a Plex token and
   a qBittorrent WebUI API key. Omit credentials for unused integrations.
2. Leave `ARRCHIMEDES_WRITES` empty for read-only use. To enable writes,
   set it to the comma-separated service names in `.env.example`. Choose an
   approval mode below. `ARRCHIMEDES_TOOLS` can further limit discovery
   to specific tool names. Retain a health or list tool for each active service
   when using the verification script.
3. The gitignored `nzb-inbox` is mounted read-only. Place only trusted NZB files
   there with read access for UID 10001. The upload tool checks the file digest
   before submission and submits it paused by default.
4. Start only the media service and test authentication and live reads.

```sh
mkdir -p nzb-inbox
docker compose config --quiet
docker compose pull arrchimedes
docker compose up -d --no-deps --wait arrchimedes
docker compose exec -T arrchimedes python - < check_arrchimedes.py
```

Register `arrchimedes` in LiteLLM as Streamable HTTP at
`http://arrchimedes:8000/mcp` with the dedicated bearer token. Disable public
access and access for all keys. Map each tool name to itself so the service
prefix is preserved. Give only this server ID to the Home Media virtual key.
Follow the [tunnel guide](../openai-mcp-tunnel/) for isolation checks, then
refresh Home Media in ChatGPT. Recheck the mapping after changes to the catalog.

### ChatGPT permissions

Set the Home Media plugin's action permissions in ChatGPT before selecting
`ARRCHIMEDES_APPROVAL=host` in the private `.env`. The low-risk setting lets
ChatGPT handle routine actions automatically and review important changes.
Arrchimedes executes enabled writes immediately when the tool call arrives.
Anyone with the bearer token or a gateway key scoped to this server can
write directly. Keep both credentials private and check tunnel isolation.

Refresh the LiteLLM tool mapping and instructions, then refresh Home Media
in ChatGPT after switching modes. Host mode has no pending requests or
approval commands. Check upstream state before retrying an uncertain write.

### Local review

The default `ARRCHIMEDES_APPROVAL=operator` keeps approval in the container.

A write tool returns a proposal. Review its target, flags and consequences
before acting. From this directory, replace `REQUEST_ID` with the returned ID.

```sh
docker compose exec arrchimedes arrchimedes pending
docker compose exec arrchimedes arrchimedes show REQUEST_ID
docker compose exec arrchimedes arrchimedes approve REQUEST_ID
# Or decline a pending request
docker compose exec arrchimedes arrchimedes reject REQUEST_ID
```

Approval displays the arguments and requires typing `approve`. The client
can check `arrchimedes_status`. The MCP client cannot confirm. Requests
expire after five minutes by default and are discarded on restart. Check
upstream state before retrying any change with an uncertain outcome.

## Register in LiteLLM

Use **MCP Servers → Add** in your existing LiteLLM admin interface:

| Field | Value |
| --- | --- |
| Name | `Gramps` |
| Transport | Streamable HTTP |
| URL | `http://192.168.1.113:8992/mcp` |
| Authentication | Bearer token |
| Token | The `MCP_API_KEY` value from your private `.env` |

Add a second MCP server in the LiteLLM UI:

| Field | Value |
| --- | --- |
| Name | `LegendKeeper` |
| Transport | Streamable HTTP |
| URL | `http://192.168.1.113:8993/mcp` |
| Authentication | Bearer token |
| Token | The `LEGENDKEEPER_MCP_AUTH_TOKEN` value from `.env` |

If `MCP_BIND_IP`, `GRAMPS_MCP_PORT`, or `LEGENDKEEPER_MCP_PORT` changed, substitute your actual URLs. LiteLLM already runs on the same server and can reach the published LAN endpoint without a new Docker network.

Use separate virtual keys for Gramps Genealogy and LegendKeeper.
Match alias case to the gateway registration. The deployed aliases are
`Gramps` and `LegendKeeper`. Follow the [grouped tunnel setup](../openai-mcp-tunnel/)
to verify isolation and refresh the relevant ChatGPT plugin after changes.

## Security and future writes

- Arrchimedes uses a private Docker network. Keep the other MCP ports 8992–8996 restricted to the LAN. Keep their separate bearer tokens out of Git. Google keys and report storage are covered in [Google setup](GOOGLE-SETUP.md).
- `.env` is excluded by the repository's root `.gitignore`. Docker administrators can inspect container environment variables.
- The example configuration starts in read-only mode. After backing up your tree, set `GRAMPS_READ_ONLY=false` and recreate the Gramps service to enable create/update tools. Set `LEGENDKEEPER_READ_ONLY=false` and recreate LegendKeeper only when you want its write tools.
- For safety, `GRAMPS_CONFIRMATION=required` with stateless HTTP prevents delete, merge and undo tools from executing even after read-only is disabled. Only revisit these settings if you deliberately want those operations and understand the confirmation behavior.
- Gramps and LegendKeeper need no local data volume here. Gramps Web stores the family tree; LegendKeeper stores the campaign data. Their MCP services communicate with their APIs.
- LegendKeeper image uploading from local disk is not configured in this stack. URL-based upload support depends on LegendKeeper MCP settings.

## Upstream

- [Scormave/gramps-web-mcp](https://github.com/Scormave/gramps-web-mcp)
- [Official MCP installation reference](https://github.com/Scormave/gramps-web-mcp/blob/main/GrampsWeb.Mcp/docs/INSTALLATION.md)
- [MCP HTTP authentication reference](https://github.com/Scormave/gramps-web-mcp/blob/main/GrampsWeb.Mcp/docs/CONFIGURATION.md#http-authentication)

- [chase-roohms/legendkeeper-mcp](https://github.com/chase-roohms/legendkeeper-mcp)
