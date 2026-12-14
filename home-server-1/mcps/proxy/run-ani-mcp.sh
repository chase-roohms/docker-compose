#!/bin/sh
set -eu

# Upstream enables writes whenever a token is present. Default to public reads.
unset MCP_PROXY_AUTH_TOKEN ANILIST_TOKEN
if [ "${ANILIST_READ_ONLY:-true}" = false ]; then
    export ANILIST_TOKEN="${ANILIST_ACCESS_TOKEN:?Set ANILIST_ACCESS_TOKEN for authenticated access}"
fi
unset ANILIST_ACCESS_TOKEN
export MCP_TRANSPORT=stdio
exec /usr/local/bin/node /opt/ani-mcp/dist/index.js
