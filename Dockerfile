# syntax=docker/dockerfile:1.7

FROM debian:trixie-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_INSTALL_DIR=/python \
    UV_PYTHON_PREFERENCE=only-managed

RUN uv python install 3.15

WORKDIR /app

COPY pyproject.toml uv.lock README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project --no-dev

COPY cord_mcp ./cord_mcp
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable


FROM debian:trixie-slim AS runtime

LABEL org.opencontainers.image.title="cord-mcp" \
      org.opencontainers.image.description="Discord Bot MCP server with live Gateway state caching and SQLite FTS5 search" \
      org.opencontainers.image.source="https://github.com/rayakame/cord-mcp" \
      org.opencontainers.image.licenses="MIT"

RUN DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 cordmcp \
    && useradd --system --uid 10001 --gid cordmcp --home-dir /data --no-create-home cordmcp \
    && mkdir -p /data \
    && chown -R cordmcp:cordmcp /data

COPY --from=builder --chown=root:root /python /python
COPY --from=builder --chown=root:root /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    CORD_MCP_TRANSPORT=streamable-http \
    CORD_MCP_HOST=0.0.0.0 \
    CORD_MCP_PORT=8000 \
    CORD_MCP_DB_PATH=/data/messages.db

VOLUME ["/data"]
EXPOSE 8000

USER cordmcp:cordmcp
WORKDIR /data

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; port = os.environ.get('CORD_MCP_PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=3).read()"]

ENTRYPOINT ["cord-mcp"]
CMD ["serve"]
