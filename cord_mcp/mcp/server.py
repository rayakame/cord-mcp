"""MCPServer factory and lifecycle orchestration for Cord MCP."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from cord_mcp import __version__
from cord_mcp.config import CordMCPConfig
from cord_mcp.mcp.prompts import register_prompts
from cord_mcp.mcp.protocol import MCPServer
from cord_mcp.mcp.resources import register_resources
from cord_mcp.mcp.tools import register_all_tools
from cord_mcp.runtime.engine import CordMCPEngine

__all__ = ["CORD_MCP_INSTRUCTIONS", "create_mcp_server"]

CORD_MCP_INSTRUCTIONS = """\
Cord MCP is a high-performance Discord MCP server for bot, user, and OAuth2 bearer tokens, backed by a full \
Discord API v10 REST client, a live Discord Gateway state cache in Gateway mode, and a local SQLite FTS5 \
full-text message index.

Recommended workflow:
1. Discovery: Call `list_guilds` -> `get_channel_tree` (or read `discord://guilds` and \
`discord://guilds/{guild_id}/channels`) to map server categories, channels, and active threads.
2. Fast Reading & Search:
   - Use `read_channel_messages` for multi-page channel/thread history (automatically indexed locally).
   - Use `search_messages` for instant BM25 full-text + structured filtering (author, channel, date/ID range, \
mentions, pins, attachments, embeds, links, polls). Set `auto_backfill_if_empty=True` or call \
`backfill_channel_messages` / `backfill_guild_messages` to index older Discord history before searching.
   - Use `get_message_context` to inspect messages around a specific ID along with its resolved reply chain.
3. Safe Writing & Rich Layouts:
   - All Discord Snowflake IDs are passed and returned as strings to preserve 64-bit precision.
   - `@everyone`/`@here` and `@role` pings are disabled by default on `send_message`, `edit_message`, \
`create_forum_post`, and `execute_webhook` unless `allow_everyone=True` or `allow_role_mentions` is explicitly set.
   - When sending Discord Components V2 layouts (`container`, `section`, `text_display`, `media_gallery`, \
`separator`, `file`), omit top-level `content` and `embeds` (put text inside `text_display` components instead).
"""


class _EngineHolder:
    """Thread/task-safe holder managing lazy or pre-started `CordMCPEngine` lifecycle across MCP sessions."""

    __slots__ = (
        "_active_sessions",
        "_config",
        "_engine",
        "_lock",
        "_manage_lifecycle",
        "_started_by_holder",
    )

    def __init__(
        self, *, config: CordMCPConfig | None = None, engine: CordMCPEngine | None = None, manage_lifecycle: bool = True
    ) -> None:
        self._config = config
        self._engine = engine
        self._manage_lifecycle = manage_lifecycle
        self._lock = asyncio.Lock()
        self._active_sessions = 0
        self._started_by_holder = False

    def get(self) -> CordMCPEngine:
        if self._engine is None:
            msg = "CordMCPEngine is not initialized yet. Ensure the MCP server lifespan has entered."
            raise RuntimeError(msg)
        return self._engine

    @asynccontextmanager
    async def session_lifespan(self, _server: MCPServer[CordMCPEngine]) -> AsyncGenerator[CordMCPEngine]:
        async with self._lock:
            if self._engine is None:
                resolved_config = self._config or CordMCPConfig.from_env()
                self._engine = CordMCPEngine(resolved_config)
            if self._manage_lifecycle and self._active_sessions == 0:
                await self._engine.start()
                self._started_by_holder = True
            self._active_sessions += 1
            engine = self._engine

        try:
            yield engine
        finally:
            async with self._lock:
                self._active_sessions = max(0, self._active_sessions - 1)
                if self._manage_lifecycle and self._active_sessions == 0 and self._started_by_holder:
                    self._started_by_holder = False
                    await engine.close()


def create_mcp_server(
    config: CordMCPConfig | None = None,
    *,
    engine: CordMCPEngine | None = None,
    manage_lifecycle: bool = True,
    name: str = "cord-mcp",
) -> MCPServer[CordMCPEngine]:
    """Create and configure a complete Cord MCP Discord `MCPServer` instance.

    Parameters
    ----------
    config
        Optional `CordMCPConfig`. Ignored if `engine` is already provided; otherwise
        loaded lazily from environment variables when the server starts.
    engine
        Optional pre-constructed `CordMCPEngine` (useful for testing or shared HTTP/SSE lifespans).
    manage_lifecycle
        If `True` (default), the server's lifespan starts `engine` when the first session connects
        and closes it when the last session disconnects. Set to `False` if the caller manages
        `async with engine:` externally.
    name
        MCP server implementation name (defaults to `"cord-mcp"`).
    """
    holder = _EngineHolder(config=config, engine=engine, manage_lifecycle=manage_lifecycle)

    log_level = (
        config.log_level if config is not None else (engine.config.log_level if engine is not None else "WARNING")
    )

    server: MCPServer[CordMCPEngine] = MCPServer(
        name=name,
        title="Cord MCP Discord MCP",
        description="Full-featured Discord API v10 MCP server for bot, user, and OAuth2 bearer tokens with SQLite FTS5 search and a Gateway state cache in Gateway mode.",
        instructions=CORD_MCP_INSTRUCTIONS,
        version=__version__,
        log_level=log_level,
        lifespan=holder.session_lifespan,
    )

    register_all_tools(server, holder.get)
    register_resources(server, holder.get)
    register_prompts(server)

    return server
