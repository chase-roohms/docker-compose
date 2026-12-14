FROM python:3.12-slim AS proxy

# The proxy uses MCP SDK 1.x; Analytics uses 2.x. Keep their environments separate.
RUN python -m venv /opt/proxy \
    && /opt/proxy/bin/pip install --no-cache-dir mcp-proxy==0.15.2 \
    && python -m venv /opt/server \
    && useradd --create-home --uid 10001 mcp

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY healthcheck.py /opt/healthcheck.py
EXPOSE 8000
ENTRYPOINT ["/opt/proxy/bin/mcp-proxy", "--host", "0.0.0.0", "--port", "8000", "--stateless", "--pass-environment", "--initialization-timeout", "60"]

FROM proxy AS analytics
RUN /opt/server/bin/pip install --no-cache-dir analytics-mcp==1.1.1
USER mcp
WORKDIR /home/mcp
CMD ["--", "/opt/server/bin/analytics-mcp", "--transport", "stdio"]

FROM proxy AS search-console
RUN /opt/server/bin/pip install --no-cache-dir mcp-google-search-console==4.0.0 \
    && mkdir /reports && chown mcp:mcp /reports
USER mcp
WORKDIR /reports
CMD ["--", "/opt/server/bin/mcp-google-search-console", "serve"]

# Build gavxm/ani-mcp v0.15.8 from its original source and dependency lockfile.
FROM node:24-bookworm-slim AS ani-build
WORKDIR /build
ADD --checksum=sha256:b7559ec019ee3a1ab5b57a952aae3e2f5eb3cd522fc23fe7daa43e828ef710d0 \
    https://codeload.github.com/gavxm/ani-mcp/tar.gz/af4e721637a6b85ad8c739a70a7787965c3b5d72 /tmp/ani-mcp.tar.gz
RUN tar -xzf /tmp/ani-mcp.tar.gz --strip-components=1 \
    && npm ci --no-audit --no-fund \
    && npm run build \
    && npm prune --omit=dev --no-audit --no-fund

FROM proxy AS anilist
COPY --from=ani-build /usr/local/bin/node /usr/local/bin/node
WORKDIR /opt/ani-mcp
COPY --from=ani-build /build/package.json ./
COPY --from=ani-build /build/node_modules ./node_modules
COPY --from=ani-build /build/dist ./dist
COPY --chmod=755 run-ani-mcp.sh /opt/run-ani-mcp.sh
USER mcp
CMD ["--", "/opt/run-ani-mcp.sh"]

# Upstream lodordev/mcp-tautulli 1.3.1, with FastMCP from its uv.lock.
FROM proxy AS tautulli
RUN /opt/server/bin/pip install --no-cache-dir "fastmcp==3.2.3" \
    "mcp-tautulli @ https://files.pythonhosted.org/packages/dc/79/b9b6217369d2bd0967a037568a2d06e009bed0e239776c47e7dea0004125/mcp_tautulli-1.3.1-py3-none-any.whl#sha256=31a1086434715803fb32cc057781ca95255613f7b9071dd9cae28d29897bf0d0"
USER mcp
WORKDIR /home/mcp
CMD ["--", "/opt/server/bin/mcp-tautulli"]
