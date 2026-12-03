# Security Policy

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues.

Instead, submit a private report via **[GitHub Security Advisories](https://github.com/rayakame/cord-mcp/security/advisories/new)**. Include a minimal reproduction, affected configuration/tools, and potential impact. You can expect an initial response within 72 hours.

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `0.1.x` | Yes |

## Security Model & Operational Hardening

`cord-mcp` exposes Discord account capabilities to LLM hosts over the Model Context Protocol (MCP). When deploying in shared or semi-trusted environments, use the built-in defense-in-depth controls:

1. **Token Handling**: `cord-mcp` accepts official Discord Bot tokens, classic user tokens, and OAuth2 `Bearer` access tokens. User tokens are unofficial; the client mimics the web client and paces REST requests conservatively. A user token grants full account access, so use `CORD_MCP_READ_ONLY` and `CORD_MCP_ALLOWED_GUILDS` where possible. Tokens are held in memory only; store them in secret stores or environment variables (`DISCORD_TOKEN` / `CORD_MCP_TOKEN`) and never commit `.env` files. `get_bot_status` reports only whether the token was rotated. With `CORD_MCP_TOKEN_TYPE=auto`, a token Discord rejects as a bot token is sent as a user token with browser headers, and in REST mode again on each background re-check until Discord answers conclusively; set the type explicitly to avoid that.
2. **Read-Only Mode (`CORD_MCP_READ_ONLY=true` / `--read-only`)**: Enforces a hard guard inside `CordMCPEngine.require_write()` that blocks all message creation/editing/deletion, channel/role/guild administration, webhook execution, and moderation mutations.
3. **Guild Allowlisting (`CORD_MCP_ALLOWED_GUILDS`)**: Restricts discovery, channel resolution, message reads, SQLite FTS5 searches, stats, and write operations exclusively to the configured comma-separated Guild Snowflake IDs.
4. **Safe Mentions by Default**: Every outbound message, forum post, and webhook tool disables `@everyone`, `@here`, and `@role` pings unless explicitly enabled on that specific tool call (`allow_everyone=True` or `allow_role_mentions`).
5. **Local SQLite Message Index**: By default, indexed messages are persisted locally under `~/.local/share/cord-mcp/messages.db` (or `XDG_DATA_HOME`) and hard-deleted immediately upon `MESSAGE_DELETE` / `MESSAGE_DELETE_BULK` events. Use `CORD_MCP_DB_PATH=:memory:` if you do not want message history written to disk.
6. **Network Binding & Bearer Auth (`streamable-http` / `sse` / Docker)**: HTTP transports bind to `127.0.0.1` by default with DNS-rebinding protection enabled for localhost, and `docker-compose.yml` publishes `127.0.0.1:8000:8000` on a read-only non-root container (`cap_drop: ALL`, `no-new-privileges`). When exposing the HTTP/SSE server across a LAN, Tailscale network, or remote host, always set `CORD_MCP_HTTP_BEARER_TOKEN` (enforced in constant time via `secrets.compare_digest`) and terminate TLS via a reverse proxy.
