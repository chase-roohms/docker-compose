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

# Upstream lodordev/mcp-tautulli 1.3.1, with FastMCP from its uv.lock.
FROM proxy AS tautulli
RUN /opt/server/bin/pip install --no-cache-dir "fastmcp==3.2.3" \
    "mcp-tautulli @ https://files.pythonhosted.org/packages/dc/79/b9b6217369d2bd0967a037568a2d06e009bed0e239776c47e7dea0004125/mcp_tautulli-1.3.1-py3-none-any.whl#sha256=31a1086434715803fb32cc057781ca95255613f7b9071dd9cae28d29897bf0d0"
USER mcp
WORKDIR /home/mcp
CMD ["--", "/opt/server/bin/mcp-tautulli"]

# The media tools use the same MCP SDK as the proxy.
FROM proxy AS media
RUN /opt/proxy/bin/pip install --no-cache-dir mcp==1.30.0
COPY media.py /opt/media.py
USER mcp
WORKDIR /home/mcp
CMD ["--", "/opt/proxy/bin/python", "/opt/media.py"]
