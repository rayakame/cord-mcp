"""Command-line interface for the Cord MCP Discord MCP server."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import functools
import json
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cord_mcp import __version__
from cord_mcp.config import ConnectionMode, CordMCPConfig, LogLevel, RateLimitMode, TransportMode, default_db_path
from cord_mcp.discord.applications import TokenType
from cord_mcp.discord.errors import ForbiddenError, HikariError, UnauthorizedError
from cord_mcp.discord.impl.rest import RESTApp, RESTClientImpl
from cord_mcp.mcp.server import create_mcp_server
from cord_mcp.runtime.engine import CordMCPEngine, claim_client_data_dir, release_client_data_dir
from cord_mcp.runtime.serializers import serialize_guild, serialize_user
from cord_mcp.store.message_store import MessageStore
from cord_mcp.token import (
    DEFAULT_PROBE_BUDGET,
    ResolvedTokenType,
    TokenResolutionError,
    TokenTypeSetting,
    open_detected_client,
)


def _configure_stderr_logging(level: str) -> None:
    """Configure root/cord_mcp logging strictly on stderr so stdio JSON-RPC stays clean."""
    numeric = getattr(logging, level.upper(), logging.WARNING)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(numeric)


def _add_common_server_args(parser: argparse.ArgumentParser, *, is_subparser: bool = False) -> None:
    str_default: Any = argparse.SUPPRESS if is_subparser else None
    parser.add_argument(
        "--token",
        default=str_default,
        help="Discord bot/user/OAuth2 token (defaults to CORD_MCP_TOKEN or DISCORD_TOKEN env var).",
    )
    parser.add_argument(
        "--token-type",
        choices=("auto", "bot", "user", "bearer"),
        default=str_default,
        help=(
            "Token type: 'auto' (default; tries bot, then user once if rejected; bearer only for tokens without a dot), "
            "'bot', 'user', or 'bearer'."
        ),
    )
    parser.add_argument(
        "--mode",
        choices=("gateway", "rest"),
        default=str_default,
        help="Discord connection mode: 'gateway' (default, live cache + FTS5 sync) or 'rest'.",
    )
    parser.add_argument(
        "--intents",
        default=str_default,
        help="Gateway intents: 'auto' (default), 'all', 'unprivileged', or comma-separated intent names.",
    )
    parser.add_argument(
        "--rate-limit-mode",
        choices=("auto", "normal", "safe"),
        default=str_default,
        help="REST pacing: 'auto' (default, safe for user and bearer tokens), 'normal', or 'safe'.",
    )
    parser.add_argument(
        "--db-path",
        default=str_default,
        help=f"SQLite FTS5 database path or ':memory:' (default: {default_db_path()}).",
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        default=argparse.SUPPRESS if is_subparser else None,
        help="Block all write, administrative, and moderation tools.",
    )
    parser.add_argument(
        "--allowed-guilds", default=str_default, help="Comma-separated allowlist of Discord Guild Snowflake IDs."
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http", "sse"),
        default=str_default,
        help="MCP transport protocol (default: stdio).",
    )
    parser.add_argument(
        "--host", default=str_default, help="Bind host for streamable-http / sse transports (default: 127.0.0.1)."
    )
    parser.add_argument(
        "--port", type=int, default=str_default, help="Bind port for streamable-http / sse transports (default: 8000)."
    )
    parser.add_argument(
        "--http-bearer-token",
        default=str_default,
        help="Optional Bearer token required on streamable-http / sse requests (defaults to CORD_MCP_HTTP_BEARER_TOKEN).",
    )
    parser.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
        default=str_default,
        help="Stderr logging verbosity (default: WARNING).",
    )


async def _run_serve(args: argparse.Namespace) -> int:
    allowed_guilds: frozenset[int] | None = None
    if args.allowed_guilds:
        allowed_guilds = frozenset(int(part.strip()) for part in args.allowed_guilds.split(",") if part.strip())

    mode: ConnectionMode | None = args.mode
    transport: TransportMode | None = args.transport
    log_level: LogLevel | None = args.log_level
    token_type: TokenTypeSetting | None = args.token_type
    rate_limit_mode: RateLimitMode | None = args.rate_limit_mode

    config = CordMCPConfig.from_env(
        token=args.token,
        token_type=token_type,
        mode=mode,
        intents=args.intents,
        db_path=args.db_path,
        read_only=True if args.read_only else None,
        rate_limit_mode=rate_limit_mode,
        allowed_guild_ids=allowed_guilds,
        transport=transport,
        host=args.host,
        port=args.port,
        http_bearer_token=args.http_bearer_token,
        log_level=log_level,
    )
    _configure_stderr_logging(config.log_level)

    # Start CordMCPEngine once across the entire server process so HTTP/SSE multi-session
    # connections share one Gateway connection and SQLite WAL store cleanly.
    async with CordMCPEngine(config) as engine:
        server = create_mcp_server(config=config, engine=engine, manage_lifecycle=False)
        if config.transport == "stdio":
            await server.run_stdio_async()
        elif config.transport == "streamable-http":
            await server.run_streamable_http_async(
                host=config.host,
                port=config.port,
                auth_token=config.http_bearer_token,
            )
        else:
            await server.run_sse_async(
                host=config.host,
                port=config.port,
                auth_token=config.http_bearer_token,
            )
    return 0


async def _run_tools_catalog(output_json: bool) -> int:
    dummy_cfg = CordMCPConfig(token="catalog-inspection-placeholder", mode="rest", db_path=":memory:")
    server = create_mcp_server(config=dummy_cfg, manage_lifecycle=False)
    tools = await server.list_tools()
    resources = await server.list_resources()
    templates = await server.list_resource_templates()
    prompts = await server.list_prompts()

    if output_json:
        payload: dict[str, Any] = {
            "version": __version__,
            "counts": {
                "tools": len(tools),
                "resources": len(resources),
                "resource_templates": len(templates),
                "prompts": len(prompts),
            },
            "tools": [
                {
                    "name": t.name,
                    "title": t.title,
                    "read_only": bool(t.annotations and t.annotations.read_only_hint),
                    "destructive": bool(t.annotations and t.annotations.destructive_hint),
                    "description": (t.description or "").splitlines()[0] if t.description else "",
                }
                for t in tools
            ],
            "resources": [str(r.uri) for r in resources],
            "resource_templates": [t.uri_template for t in templates],
            "prompts": [p.name for p in prompts],
        }
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        return 0

    lines = [
        f"Cord MCP v{__version__} — MCP Surface",
        f"Tools: {len(tools)} | Static Resources: {len(resources)} | Resource Templates: {len(templates)} | Prompts: {len(prompts)}",
        "",
        "Tools:",
    ]
    for tool in tools:
        mode_tag = (
            "READ"
            if (tool.annotations and tool.annotations.read_only_hint)
            else ("DESTRUCTIVE" if (tool.annotations and tool.annotations.destructive_hint) else "WRITE")
        )
        summary = (tool.description or "").strip().splitlines()[0] if tool.description else ""
        lines.append(f"  - {tool.name} [{mode_tag}]: {summary}")

    lines.append("\nResources:")
    for res in resources:
        lines.append(f"  - {res.uri}: {res.description or ''}")
    for tmpl in templates:
        lines.append(f"  - {tmpl.uri_template}: {tmpl.description or ''}")

    lines.append("\nPrompts:")
    for prompt in prompts:
        lines.append(f"  - {prompt.name}: {prompt.description or ''}")

    sys.stdout.write("\n".join(lines) + "\n")
    return 0


def _resolve_stats_db_path(db_path_raw: str | None) -> Path:
    if db_path_raw and db_path_raw.strip():
        return Path(db_path_raw.strip()).expanduser()
    env_db = os.environ.get("CORD_MCP_DB_PATH")
    if env_db and env_db.strip() and env_db.strip() != ":memory:":
        return Path(env_db.strip()).expanduser()
    return default_db_path()


async def _run_stats(db_path_raw: str | None, guild_id_raw: str | None) -> int:
    db_path = _resolve_stats_db_path(db_path_raw)
    guild_id = int(guild_id_raw) if guild_id_raw else None
    async with MessageStore(db_path) as store:
        stats = await store.get_stats(guild_id=guild_id)
        sync_states = await store.list_sync_states(guild_id=guild_id)
        payload = {
            "db_path": str(db_path),
            "stats": {
                "total_messages": stats.total_messages,
                "total_channels": stats.total_channels,
                "total_guilds": stats.total_guilds,
                "channels_fully_backfilled": stats.channels_fully_backfilled,
                "oldest_message_ms": stats.oldest_message_ms,
                "newest_message_ms": stats.newest_message_ms,
                "db_size_bytes": stats.db_size_bytes,
            },
            "channels": [
                {
                    "channel_id": str(s.channel_id),
                    "guild_id": str(s.guild_id) if s.guild_id is not None else None,
                    "indexed_count": s.indexed_count,
                    "fully_backfilled": s.fully_backfilled,
                    "oldest_message_id": str(s.oldest_message_id) if s.oldest_message_id is not None else None,
                    "newest_message_id": str(s.newest_message_id) if s.newest_message_id is not None else None,
                }
                for s in sync_states
            ],
        }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return 0


async def _run_check_token(
    token_arg: str | None, token_type_arg: TokenTypeSetting | None = None, db_path_arg: str | None = None
) -> int:
    config = CordMCPConfig.from_env(token=token_arg, token_type=token_type_arg, mode="rest", db_path=db_path_arg)
    claim = claim_client_data_dir(config.db_path)
    try:
        return await _check_token(config)
    finally:
        release_client_data_dir(claim)


async def _open_check_client(token: str, token_type: ResolvedTokenType) -> tuple[RESTApp, RESTClientImpl]:
    rest_app = RESTApp()
    await rest_app.start()
    try:
        client = rest_app.acquire(token, TokenType(token_type.title()))
        client.start()
    except BaseException:
        with contextlib.suppress(Exception):
            await rest_app.close()
        raise
    return rest_app, client


async def _check_token(config: CordMCPConfig) -> int:
    try:
        detected = await open_detected_client(
            config.token,
            config.token_type,
            functools.partial(_open_check_client, config.token),
            budget=DEFAULT_PROBE_BUDGET,
        )
    except TokenResolutionError as exc:
        sys.stderr.write(f"Token check failed: {exc}\n")
        return 2

    try:
        if detected.user is None:
            reason = detected.unconfirmed or detected.error
            hint = ""
            if detected.token_type == "bearer" and isinstance(detected.error, UnauthorizedError):
                hint = " A bearer token needs the identify scope for GET /users/@me."
            sys.stderr.write(f"Token check failed: {reason}{hint}\n")
            return 2

        guild_count: int | None = None
        guild_payload: list[dict[str, Any]] | None = None
        guilds_error: str | None = None
        try:
            guilds = await detected.client.fetch_my_guilds()
            guild_count = len(guilds)
            guild_payload = [serialize_guild(g) for g in guilds]
        except ForbiddenError, UnauthorizedError:
            # Only an OAuth2 token can lack the guilds scope; bot and user tokens always may list their guilds.
            if detected.token_type != "bearer":
                raise
            guilds_error = "token lacks the 'guilds' scope"
        payload = {
            "ok": True,
            "token_type": detected.token_type,
            "user": serialize_user(detected.user),
            "bot_user": serialize_user(detected.user),
            "guild_count": guild_count,
            "guilds": guild_payload,
            "guilds_error": guilds_error,
        }
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    except HikariError as exc:
        sys.stderr.write(f"Token check failed: {exc}\n")
        return 2
    finally:
        with contextlib.suppress(Exception):
            await detected.client.close()
        with contextlib.suppress(Exception):
            await detected.rest_app.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level `cord-mcp` CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="cord-mcp",
        description="Cord MCP: High-performance Discord MCP server for bot and user tokens with Gateway cache and SQLite FTS5 search.",
    )
    parser.add_argument("--version", action="version", version=f"cord-mcp {__version__}")
    _add_common_server_args(parser)

    subparsers = parser.add_subparsers(dest="command")

    serve_parser = subparsers.add_parser("serve", help="Run the Cord MCP MCP server (default command).")
    _add_common_server_args(serve_parser, is_subparser=True)

    tools_parser = subparsers.add_parser("tools", help="List all registered MCP tools, resources, and prompts.")
    tools_parser.add_argument("--json", action="store_true", help="Output catalog as JSON.")

    stats_parser = subparsers.add_parser("stats", help="Inspect local SQLite FTS5 message index statistics.")
    stats_parser.add_argument("--db-path", default=argparse.SUPPRESS, help="Path to SQLite database file.")
    stats_parser.add_argument("--guild-id", help="Optional guild Snowflake ID filter.")

    check_parser = subparsers.add_parser("check-token", help="Verify a Discord token and list accessible guilds.")
    check_parser.add_argument(
        "--db-path",
        default=argparse.SUPPRESS,
        help="Path to SQLite database file; client state for user tokens is kept next to it.",
    )
    check_parser.add_argument(
        "--token",
        default=argparse.SUPPRESS,
        help="Discord bot/user/OAuth2 token (defaults to CORD_MCP_TOKEN or DISCORD_TOKEN).",
    )
    check_parser.add_argument(
        "--token-type",
        choices=("auto", "bot", "user", "bearer"),
        default=argparse.SUPPRESS,
        help="Token type (defaults to CORD_MCP_TOKEN_TYPE or auto-detection).",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """Entrypoint for the `cord-mcp` console script."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "tools":
            code = asyncio.run(_run_tools_catalog(output_json=bool(args.json)))
        elif args.command == "stats":
            code = asyncio.run(_run_stats(getattr(args, "db_path", None), args.guild_id))
        elif args.command == "check-token":
            code = asyncio.run(
                _run_check_token(
                    getattr(args, "token", None), getattr(args, "token_type", None), getattr(args, "db_path", None)
                )
            )
        else:
            code = asyncio.run(_run_serve(args))
    except KeyboardInterrupt:
        code = 130
    except ValueError as exc:
        sys.stderr.write(f"Configuration error: {exc}\n")
        code = 2
    raise SystemExit(code)
