# Google Analytics and Search Console through LiteLLM

Both services join the existing path:

```text
ChatGPT → existing OpenAI tunnel → LiteLLM :4000/mcp
                                  ├─ Google Analytics :8994/mcp
                                  └─ Search Console   :8995/mcp
```

Analytics uses Google's official `analytics-mcp==1.1.1`; Search Console uses
the community `mcp-google-search-console==4.0.0` by acamolese. Both run in stdio
mode behind `mcp-proxy==0.15.2`, which provides authenticated, stateless Streamable
HTTP. This deliberately uses Analytics' local Application Default Credentials
(ADC) path: its native HTTP mode expects per-request Google OAuth tokens, not
a static LiteLLM bearer token. The proxy and server have separate Python
environments because they require different MCP SDK major versions.

The two Google connections are read-only. Analytics write tools are disabled;
Search Console requests only `webmasters.readonly`. Each service acts as its
configured service account for every caller. Grant access only to the properties
you want everyone using this LiteLLM key to see; this is not per-user Google login.

## 1. Enable APIs and create credentials

In a Google Cloud project you control, enable:

- Google Analytics Admin API (`analyticsadmin.googleapis.com`)
- Google Analytics Data API (`analyticsdata.googleapis.com`)
- Google Search Console API (`searchconsole.googleapis.com`)

With the optional Google Cloud CLI:

```bash
gcloud services enable analyticsadmin.googleapis.com analyticsdata.googleapis.com \
  searchconsole.googleapis.com --project=YOUR_PROJECT_ID
```

In **IAM & Admin → Service Accounts**, create two dedicated service accounts,
one for Analytics and one for Search Console. No broad Cloud project Editor or
Owner role is needed for reading these products. Under each service account's
**Keys → Add key → Create new key**, download a JSON key. Do not paste JSON keys
into LiteLLM or ChatGPT. This setup needs neither an OAuth consent screen nor a
browser callback, and the Google client libraries refresh access tokens automatically.
If your organization prohibits service-account keys, use an approved credential
approach before deploying; these mounts specifically expect service-account JSON.

Grant product access separately from Cloud IAM:

- **GA4:** Admin → Property access management → Add users. Add the Analytics
  service-account email as **Viewer** on each intended property. Account-level
  Viewer access is also possible if you intend to expose every property there.
  Use the numeric **property ID** for reports, not the `G-...` measurement ID.
- **Search Console:** Settings → Users and permissions → Add user. Add the
  Search Console service-account email. Start with **Restricted** access for
  reporting; if a needed read operation is denied, review Google's permission
  table and grant **Full** only if needed. Do not make it an Owner. The server's
  read-only OAuth scope remains in effect even with Full property access.
  Add access to the exact domain or URL-prefix property you will query.

## 2. Install the private keys and configure Compose

On `home-server-1`, from `home-server-1/mcps`:

```bash
mkdir -p secrets
chmod 700 secrets
# Copy your downloaded JSON keys to these exact paths:
# secrets/google-analytics.json
# secrets/google-search-console.json

# Containers run as UID 10001. On the Linux Docker host, make keys readable
# by that UID without making them world-readable.
sudo chown 10001:10001 secrets/google-analytics.json secrets/google-search-console.json
sudo chmod 400 secrets/google-analytics.json secrets/google-search-console.json
```

`secrets/` is gitignored and outside the Docker build context. The keys are mounted
read-only, and Compose refuses to silently create a directory for a missing key.
For rootless Docker or user-namespace remapping, map host ownership to the
container's UID 10001 instead of using the host UID literally.

For an existing stack, **merge the four new `GOOGLE_*` entries from `.env.example`
into your existing `.env`**; do not overwrite your Gramps or LegendKeeper values.
For a fresh stack, copy `.env.example` and fill in all services' required values.
Generate two separate tokens (`openssl rand -hex 32`, once for each service) and
set `GOOGLE_ANALYTICS_MCP_AUTH_TOKEN` and `GOOGLE_SEARCH_CONSOLE_MCP_AUTH_TOKEN`.
These are proxy passwords, distinct from the Google JSON keys and LiteLLM's key.
Keep `.env` mode `600`.

Defaults are `MCP_BIND_IP=192.168.1.113`, Analytics port `8994`, and Search Console
port `8995`. They use the same LAN binding pattern as Gramps/LegendKeeper. Do not
forward these ports on your router. Bearer tokens cross this trusted LAN hop over
HTTP; use a TLS proxy or private network if that hop is not trusted.

```bash
docker compose config --quiet
docker compose build google-analytics-mcp google-search-console-mcp
docker compose up -d google-analytics-mcp google-search-console-mcp
docker compose ps
docker compose logs --tail=100 google-analytics-mcp google-search-console-mcp
```

These images are built locally, so use `build`, not `pull`, for the Google
services. Packages install at build time; restarts do not download them. Direct
package versions are pinned in `google/Dockerfile`; transitive dependencies and
the Python base image can change on a rebuild. Rebuild and repeat verification
when updating. Existing Gramps and LegendKeeper containers need no restart.

Health checks authenticate to `/healthz` and check the proxy, not Google property
permissions. An unauthenticated request must return `401`:

```bash
curl -i http://192.168.1.113:8994/healthz
curl -i http://192.168.1.113:8995/healthz
```

## 3. Register both servers in LiteLLM

In the existing LiteLLM Admin UI, use **MCP Servers → Add** for each row:

| Field | Analytics | Search Console |
| --- | --- | --- |
| Name / alias | `google_analytics` | `google_search_console` |
| Transport | Streamable HTTP (`http`) | Streamable HTTP (`http`) |
| URL | `http://192.168.1.113:8994/mcp` | `http://192.168.1.113:8995/mcp` |
| Authentication | Bearer token | Bearer token |
| Token | `GOOGLE_ANALYTICS_MCP_AUTH_TOKEN` value | `GOOGLE_SEARCH_CONSOLE_MCP_AUTH_TOKEN` value |

Enter the actual token value without adding `Bearer ` if the UI has a dedicated
bearer-token field. The resulting request must carry `Authorization: Bearer TOKEN`.
Substitute your LAN IP/ports if changed. Use those exact addresses: the proxy's
Host allowlist is generated from the same Compose variables. `localhost` inside
LiteLLM refers to the LiteLLM container, not these services.

Edit the **existing tunnel's dedicated LiteLLM virtual key** and add these two
servers to its MCP permissions while preserving its existing grants. If the key
belongs to a restricted team, grant the servers there as well. Use the server IDs
shown in LiteLLM when configuring `object_permission.mcp_servers` through the API;
UI-created IDs may differ from the friendly aliases. Keep the tunnel on its
dedicated virtual key, not the LiteLLM master key.

Verify discovery using that same virtual key (set `LITELLM_VIRTUAL_KEY` privately
in your shell; it is not a Google token):

```bash
curl --fail-with-body -sS http://localhost:4000/mcp-rest/tools/list \
  -H "Authorization: Bearer $LITELLM_VIRTUAL_KEY"
```

Confirm tools from both new servers, including `get_account_summaries`,
`run_report`, `gsc_sites`, and `gsc_query`. Then use LiteLLM's MCP tool tester to
call `get_account_summaries` and `gsc_sites` with `{}`. A successful tools list
does not verify Google credentials. Check returned properties, then run one
small report on an intended property before relying on the integration.

## 4. Refresh the existing tunnel connection

Keep the current tunnel target at LiteLLM's `/mcp`; no new tunnel or Google callback
URL is needed. Once discovery and actual Google calls work through LiteLLM:

```bash
cd ../openai-mcp-tunnel
docker compose restart tunnel-client
docker compose logs --tail=50 tunnel-client
```

Refresh the existing ChatGPT plugin's tool discovery/reconnect it if the new tools
do not appear. See the [existing tunnel setup](../openai-mcp-tunnel/README.md).
Try: "List my GA4 properties and Search Console sites," then "Compare organic
search clicks and GA4 organic traffic for the last complete month."

## Troubleshooting and reports

- **Compose complains about a missing variable:** merge the new entries into
  `.env`. Required variables are checked even when starting a different service.
- **Missing mount / permission denied:** check exact filenames and whether UID
  10001 can read them. Keep private keys out of build contexts and logs.
- **401 from an MCP port:** check the matching upstream proxy token in LiteLLM.
  **401 from LiteLLM:** check the tunnel's virtual key instead.
- **Invalid Host header:** register the LAN IP/port configured in `.env`, or add
  an explicit `--allowed-host` authority in Compose for your chosen hostname.
- **Healthy but Google calls fail:** enable all required APIs, verify the service
  account email was added to the product, and inspect the returned Google error.
  A Cloud IAM grant alone does not grant GA4 or Search Console property access.
- **No tools through the tunnel:** verify LiteLLM server registration, then key
  and team grants, then retry tunnel discovery. Preserve the existing grants.
- **Search Console property mismatch:** use the exact `gsc_sites` result, such as
  `sc-domain:example.com` or `https://example.com/` (including trailing slash).
- **Search Console HTML reports:** ask `gsc_audit` to write under `/reports`.
  The named volume persists these files; a container path is not a ChatGPT download
  URL. Retrieve a known report with `docker compose cp
  google-search-console-mcp:/reports/report.html ./report.html`.

## References

- [Official Analytics server and authentication](https://github.com/googleanalytics/google-analytics-mcp)
- [Search Console server, scopes and tools](https://github.com/acamolese/google-search-console-mcp)
- [mcp-proxy inbound authentication](https://github.com/sparfenyuk/mcp-proxy/tree/v0.15.2)
- [Google Analytics API setup](https://developers.google.com/analytics/devguides/MCP)
- [Search Console permissions](https://support.google.com/webmasters/answer/7687615)
- [LiteLLM MCP configuration](https://docs.litellm.ai/docs/mcp_config_reference)
- [LiteLLM MCP permissions](https://docs.litellm.ai/docs/mcp_control)
