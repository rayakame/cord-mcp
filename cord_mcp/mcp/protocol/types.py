"""Native MCP protocol types, JSON-RPC 2.0 constants, and slotted `msgspec` wire models."""

from __future__ import annotations

from typing import Any, Final, Literal

import msgspec

__all__ = [
    "INTERNAL_ERROR",
    "INVALID_PARAMS",
    "INVALID_REQUEST",
    "LATEST_PROTOCOL_VERSION",
    "METHOD_NOT_FOUND",
    "PARSE_ERROR",
    "RESOURCE_NOT_FOUND",
    "SUPPORTED_PROTOCOL_VERSIONS",
    "AssistantMessage",
    "CallToolResult",
    "MCPError",
    "Message",
    "PromptArgument",
    "PromptInfo",
    "PromptMessageContent",
    "ResourceError",
    "ResourceInfo",
    "ResourceNotFoundError",
    "ResourceTemplateInfo",
    "TextContent",
    "TextResourceContents",
    "ToolAnnotations",
    "ToolError",
    "ToolInfo",
    "UserMessage",
]

# JSON-RPC 2.0 & MCP error codes
PARSE_ERROR: Final[int] = -32700
INVALID_REQUEST: Final[int] = -32600
METHOD_NOT_FOUND: Final[int] = -32601
INVALID_PARAMS: Final[int] = -32602
INTERNAL_ERROR: Final[int] = -32603
RESOURCE_NOT_FOUND: Final[int] = -32002

# Supported MCP handshake protocol versions
SUPPORTED_PROTOCOL_VERSIONS: Final[tuple[str, ...]] = (
    "2024-11-05",
    "2025-03-26",
    "2025-06-18",
    "2025-11-25",
)
LATEST_PROTOCOL_VERSION: Final[str] = "2025-11-25"


# Standard Python BaseException has an implicit __dict__ in CPython, so exception
# subclasses omit __slots__ (matching cord_mcp/discord/errors.py & slotscheck rules).
class MCPError(Exception):
    """JSON-RPC 2.0 / MCP protocol-level error with integer code and optional structured data."""

    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class ToolError(Exception):
    """Tool execution error surfaced to the LLM as `CallToolResult(..., is_error=True)`."""


class ResourceError(Exception):
    """Error raised while reading or serializing an MCP resource."""


class ResourceNotFoundError(ResourceError):
    """Error raised when a requested MCP resource URI does not exist."""


class ToolAnnotations(msgspec.Struct, rename="camel", omit_defaults=True, frozen=True):
    """Behavioral hint annotations attached to an MCP tool definition."""

    title: str | None = None
    read_only_hint: bool | None = None
    destructive_hint: bool | None = None
    idempotent_hint: bool | None = None
    open_world_hint: bool | None = None


class ToolInfo(msgspec.Struct, rename="camel", omit_defaults=True):
    """Wire representation of a registered MCP tool (`tools/list`)."""

    name: str
    description: str
    input_schema: dict[str, Any]
    title: str | None = None
    annotations: ToolAnnotations | None = None


class TextContent(msgspec.Struct, rename="camel"):
    """UTF-8 text content block (`"type": "text"` is always serialized)."""

    text: str
    type: Literal["text"] = "text"


class CallToolResult(msgspec.Struct, rename="camel"):
    """Wire result of `tools/call` (`content` and `isError` are always serialized)."""

    content: list[TextContent]
    is_error: bool = False


class ResourceInfo(msgspec.Struct, rename="camel", omit_defaults=True):
    """Wire representation of a static MCP resource (`resources/list`)."""

    uri: str
    name: str
    title: str | None = None
    description: str | None = None
    mime_type: str | None = None


class ResourceTemplateInfo(msgspec.Struct, rename="camel", omit_defaults=True):
    """Wire representation of a RFC 6570 URI-template MCP resource (`resources/templates/list`)."""

    uri_template: str
    name: str
    title: str | None = None
    description: str | None = None
    mime_type: str | None = None


class TextResourceContents(msgspec.Struct, rename="camel", omit_defaults=True):
    """UTF-8 text resource payload returned inside `resources/read`."""

    uri: str
    text: str
    mime_type: str | None = None


class PromptArgument(msgspec.Struct, rename="camel", omit_defaults=True):
    """Argument metadata for an MCP prompt (`prompts/list`)."""

    name: str
    description: str | None = None
    required: bool = False


class PromptInfo(msgspec.Struct, rename="camel", omit_defaults=True):
    """Wire representation of a registered MCP prompt (`prompts/list`)."""

    name: str
    title: str | None = None
    description: str | None = None
    arguments: list[PromptArgument] | None = None


class PromptMessageContent(msgspec.Struct, rename="camel"):
    """UTF-8 text content block for an MCP prompt message (`"type": "text"` is always serialized)."""

    text: str
    type: Literal["text"] = "text"


class Message(msgspec.Struct, rename="camel"):
    """Single role-tagged message returned by an MCP prompt handler (`prompts/get`)."""

    role: Literal["user", "assistant"]
    content: PromptMessageContent


def UserMessage(content: str) -> Message:
    """Construct a `"user"`-role MCP prompt `Message`."""
    return Message(role="user", content=PromptMessageContent(text=content))


def AssistantMessage(content: str) -> Message:
    """Construct an `"assistant"`-role MCP prompt `Message`."""
    return Message(role="assistant", content=PromptMessageContent(text=content))
