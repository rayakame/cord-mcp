"""Cord MCP: High-performance Discord MCP server built on a streamlined Discord API v10 core."""

from __future__ import annotations

__version__ = "0.1.0"

from cord_mcp.config import CordMCPConfig
from cord_mcp.mcp.server import create_mcp_server
from cord_mcp.runtime.engine import CordMCPEngine
from cord_mcp.store.message_store import MessageStore

__all__ = ["CordMCPConfig", "CordMCPEngine", "MessageStore", "__version__", "create_mcp_server"]
