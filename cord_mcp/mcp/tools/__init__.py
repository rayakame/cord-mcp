"""Registration entrypoint for all Cord MCP MCP tools."""

from __future__ import annotations

from typing import Any

from cord_mcp.mcp.common import EngineGetter
from cord_mcp.mcp.protocol import MCPServer
from cord_mcp.mcp.tools.channels_threads import register_channels_threads_tools
from cord_mcp.mcp.tools.discovery import register_discovery_tools
from cord_mcp.mcp.tools.guild_admin import register_guild_admin_tools
from cord_mcp.mcp.tools.messages_read import register_messages_read_tools
from cord_mcp.mcp.tools.messages_write import register_messages_write_tools
from cord_mcp.mcp.tools.moderation import register_moderation_tools

__all__ = ["register_all_tools"]


def register_all_tools(server: MCPServer[Any], get_engine: EngineGetter) -> None:
    """Register all 6 Cord MCP Discord MCP tool suites on `server`."""
    register_discovery_tools(server, get_engine)
    register_messages_read_tools(server, get_engine)
    register_messages_write_tools(server, get_engine)
    register_channels_threads_tools(server, get_engine)
    register_guild_admin_tools(server, get_engine)
    register_moderation_tools(server, get_engine)
