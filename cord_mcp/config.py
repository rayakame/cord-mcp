"""Configuration model and environment loading for Cord MCP Discord MCP server."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from cord_mcp.token import ResolvedTokenType, TokenTypeSetting

type ConnectionMode = Literal["gateway", "rest"]
type TransportMode = Literal["stdio", "streamable-http", "sse"]
type RateLimitMode = Literal["auto", "normal", "safe"]
type LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})


def _parse_bool(raw: str | None, *, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    lowered = raw.strip().lower()
    if lowered in _TRUE_VALUES:
        return True
    if lowered in _FALSE_VALUES:
        return False
    msg = f"Invalid boolean value {raw!r}; expected one of 1/0, true/false, yes/no, on/off."
    raise ValueError(msg)


def _parse_snowflake_set(raw: str | None) -> frozenset[int] | None:
    if raw is None or not raw.strip():
        return None
    items: set[int] = set()
    for part in raw.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        value = int(cleaned)
        if value <= 0:
            msg = f"Discord Snowflake ID must be positive, got {cleaned!r}."
            raise ValueError(msg)
        items.add(value)
    return frozenset(items) if items else None


def _token_prefix(token: str) -> Literal["bot", "bearer"] | None:
    lowered = token.lower()
    if lowered == "bot" or lowered.startswith("bot "):
        return "bot"
    if lowered == "bearer" or lowered.startswith("bearer "):
        return "bearer"
    return None


def normalize_token(raw_token: str, token_type: TokenTypeSetting = "auto") -> tuple[str, TokenTypeSetting]:
    """Normalize a Discord token, stripping whitespace and any leading prefix."""
    token = raw_token.strip()
    prefix = _token_prefix(token)
    if prefix is not None:
        token = token[len(prefix) :].strip()
        if _token_prefix(token) not in (None, prefix):
            msg = "Discord token has both a 'Bot ' and a 'Bearer ' prefix; keep at most one."
            raise ValueError(msg)
        if token_type == "auto":
            token_type = prefix

    if not token:
        msg = (
            "Discord token is empty. Set DISCORD_TOKEN (or CORD_MCP_TOKEN) in your environment "
            "or pass --token on the CLI."
        )
        raise ValueError(msg)
    return token, token_type


def normalize_bot_token(raw_token: str) -> str:
    """Normalize a Discord token, stripping whitespace and any leading `Bot ` or `Bearer ` prefix."""
    return normalize_token(raw_token)[0]


def default_db_path() -> Path:
    """Return the default persistent SQLite database location for Cord MCP."""
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        return Path(xdg_data).expanduser() / "cord-mcp" / "messages.db"
    return Path.home() / ".local" / "share" / "cord-mcp" / "messages.db"


@dataclass(slots=True, frozen=True)
class CordMCPConfig:
    """Immutable runtime configuration for CordMCPEngine and the MCP server."""

    token: str
    mode: ConnectionMode = "gateway"
    intents: str = "auto"
    db_path: Path | Literal[":memory:"] = field(default_factory=default_db_path)
    startup_sync_timeout: float = 10.0
    auto_index_gateway: bool = True
    auto_index_rest: bool = True
    max_backfill_per_call: int = 5000
    read_only: bool = False
    allowed_guild_ids: frozenset[int] | None = None
    default_allow_user_mentions: bool = True
    default_allow_replied_user_mention: bool = True
    transport: TransportMode = "stdio"
    host: str = "127.0.0.1"
    port: int = 8000
    http_bearer_token: str | None = None
    log_level: LogLevel = "WARNING"
    token_type: TokenTypeSetting = "auto"
    rate_limit_mode: RateLimitMode = "auto"

    def __post_init__(self) -> None:
        if self.token_type not in ("auto", "bot", "user", "bearer"):
            msg = f"Unsupported token type {self.token_type!r}; expected 'auto', 'bot', 'user', or 'bearer'."
            raise ValueError(msg)

        normalized, resolved_type = normalize_token(self.token, self.token_type)
        object.__setattr__(self, "token", normalized)
        object.__setattr__(self, "token_type", resolved_type)

        if self.mode not in ("gateway", "rest"):
            msg = f"Unsupported mode {self.mode!r}; expected 'gateway' or 'rest'."
            raise ValueError(msg)

        if self.rate_limit_mode not in ("auto", "normal", "safe"):
            msg = f"Unsupported rate limit mode {self.rate_limit_mode!r}; expected 'auto', 'normal', or 'safe'."
            raise ValueError(msg)

        if self.transport not in ("stdio", "streamable-http", "sse"):
            msg = f"Unsupported transport {self.transport!r}; expected 'stdio', 'streamable-http', or 'sse'."
            raise ValueError(msg)

        if self.startup_sync_timeout < 0:
            msg = "startup_sync_timeout must be >= 0."
            raise ValueError(msg)

        if self.max_backfill_per_call < 1 or self.max_backfill_per_call > 100_000:
            msg = "max_backfill_per_call must be between 1 and 100000."
            raise ValueError(msg)

        if isinstance(self.db_path, str) and self.db_path != ":memory:":
            object.__setattr__(self, "db_path", Path(self.db_path).expanduser())

        if self.http_bearer_token is not None:
            cleaned_bearer = self.http_bearer_token.strip()
            object.__setattr__(self, "http_bearer_token", cleaned_bearer or None)

    def is_guild_allowed(self, guild_id: int | None) -> bool:
        """Return True if access to the given guild is permitted by `allowed_guild_ids`."""
        if self.allowed_guild_ids is None:
            return True
        if guild_id is None:
            return False
        return int(guild_id) in self.allowed_guild_ids

    def uses_safe_rate_limits(self, resolved_token_type: ResolvedTokenType | TokenTypeSetting) -> bool:
        """Return True when conservative request pacing should be applied."""
        return self.rate_limit_mode == "safe" or (
            self.rate_limit_mode == "auto" and resolved_token_type in ("user", "bearer")
        )

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        token: str | None = None,
        token_type: TokenTypeSetting | None = None,
        mode: ConnectionMode | None = None,
        intents: str | None = None,
        db_path: str | Path | None = None,
        read_only: bool | None = None,
        rate_limit_mode: RateLimitMode | None = None,
        allowed_guild_ids: frozenset[int] | None = None,
        transport: TransportMode | None = None,
        host: str | None = None,
        port: int | None = None,
        http_bearer_token: str | None = None,
        log_level: LogLevel | None = None,
    ) -> CordMCPConfig:
        """Load configuration from environment variables with optional explicit overrides."""
        env = os.environ if environ is None else environ

        resolved_token = (
            token or env.get("CORD_MCP_TOKEN") or env.get("DISCORD_TOKEN") or env.get("DISCORD_BOT_TOKEN") or ""
        )
        raw_token_type = (token_type or env.get("CORD_MCP_TOKEN_TYPE") or "auto").strip().lower()
        if raw_token_type not in ("auto", "bot", "user", "bearer"):
            msg = f"Invalid CORD_MCP_TOKEN_TYPE={raw_token_type!r}; expected 'auto', 'bot', 'user', or 'bearer'."
            raise ValueError(msg)
        resolved_token_type: TokenTypeSetting = raw_token_type

        raw_mode = mode or env.get("CORD_MCP_MODE", "gateway").strip().lower()
        if raw_mode not in ("gateway", "rest"):
            msg = f"Invalid CORD_MCP_MODE={raw_mode!r}; expected 'gateway' or 'rest'."
            raise ValueError(msg)
        resolved_mode: ConnectionMode = "gateway" if raw_mode == "gateway" else "rest"

        resolved_intents = (intents or env.get("CORD_MCP_INTENTS") or "auto").strip()

        raw_db = db_path if db_path is not None else env.get("CORD_MCP_DB_PATH")
        if raw_db is None or (isinstance(raw_db, str) and not raw_db.strip()):
            resolved_db: Path | Literal[":memory:"] = default_db_path()
        elif raw_db == ":memory:" or (isinstance(raw_db, str) and raw_db.strip() == ":memory:"):
            resolved_db = ":memory:"
        else:
            resolved_db = Path(raw_db).expanduser()

        startup_timeout = float(env.get("CORD_MCP_STARTUP_TIMEOUT", "10.0"))
        auto_index_gateway = _parse_bool(env.get("CORD_MCP_AUTO_INDEX_GATEWAY"), default=True)
        auto_index_rest = _parse_bool(env.get("CORD_MCP_AUTO_INDEX_REST"), default=True)
        max_backfill = int(env.get("CORD_MCP_MAX_BACKFILL_PER_CALL", "5000"))

        resolved_read_only = (
            read_only if read_only is not None else _parse_bool(env.get("CORD_MCP_READ_ONLY"), default=False)
        )
        raw_rate_limit_mode = (rate_limit_mode or env.get("CORD_MCP_RATE_LIMIT_MODE") or "auto").strip().lower()
        if raw_rate_limit_mode not in ("auto", "normal", "safe"):
            msg = f"Invalid CORD_MCP_RATE_LIMIT_MODE={raw_rate_limit_mode!r}; expected 'auto', 'normal', or 'safe'."
            raise ValueError(msg)
        resolved_rate_limit_mode: RateLimitMode = raw_rate_limit_mode
        resolved_allowed_guilds = (
            allowed_guild_ids
            if allowed_guild_ids is not None
            else _parse_snowflake_set(env.get("CORD_MCP_ALLOWED_GUILDS"))
        )
        allow_user_mentions = _parse_bool(env.get("CORD_MCP_ALLOW_USER_MENTIONS"), default=True)
        allow_reply_mention = _parse_bool(env.get("CORD_MCP_ALLOW_REPLIED_USER_MENTION"), default=True)

        raw_transport = (transport or env.get("CORD_MCP_TRANSPORT") or "stdio").strip().lower()
        if raw_transport not in ("stdio", "streamable-http", "sse"):
            msg = f"Invalid CORD_MCP_TRANSPORT={raw_transport!r}; expected 'stdio', 'streamable-http', or 'sse'."
            raise ValueError(msg)
        resolved_transport: TransportMode = (
            "stdio"
            if raw_transport == "stdio"
            else ("streamable-http" if raw_transport == "streamable-http" else "sse")
        )

        resolved_host = (host or env.get("CORD_MCP_HOST") or "127.0.0.1").strip()
        resolved_port = port if port is not None else int(env.get("CORD_MCP_PORT", "8000"))
        raw_bearer = http_bearer_token if http_bearer_token is not None else env.get("CORD_MCP_HTTP_BEARER_TOKEN")
        resolved_bearer = raw_bearer.strip() if raw_bearer and raw_bearer.strip() else None

        raw_level = (log_level or env.get("CORD_MCP_LOG_LEVEL") or "WARNING").strip().upper()
        if raw_level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            msg = f"Invalid CORD_MCP_LOG_LEVEL={raw_level!r}."
            raise ValueError(msg)
        resolved_level: LogLevel = raw_level

        return cls(
            token=resolved_token,
            token_type=resolved_token_type,
            mode=resolved_mode,
            intents=resolved_intents,
            db_path=resolved_db,
            startup_sync_timeout=startup_timeout,
            auto_index_gateway=auto_index_gateway,
            auto_index_rest=auto_index_rest,
            max_backfill_per_call=max_backfill,
            rate_limit_mode=resolved_rate_limit_mode,
            read_only=resolved_read_only,
            allowed_guild_ids=resolved_allowed_guilds,
            default_allow_user_mentions=allow_user_mentions,
            default_allow_replied_user_mention=allow_reply_mention,
            transport=resolved_transport,
            host=resolved_host,
            port=resolved_port,
            http_bearer_token=resolved_bearer,
            log_level=resolved_level,
        )
