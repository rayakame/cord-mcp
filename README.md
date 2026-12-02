<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/rayakame/cord-mcp/main/.github/assets/banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/rayakame/cord-mcp/main/.github/assets/banner-light.svg">
    <img alt="cord-mcp" src="https://raw.githubusercontent.com/rayakame/cord-mcp/main/.github/assets/banner-dark.svg" width="100%">
  </picture>

  <br>

  <p>
    <a href="https://pypi.org/project/cord-mcp/"><img src="https://img.shields.io/pypi/v/cord-mcp?style=flat-square&color=5865F2&label=PyPI" alt="PyPI"></a>
    <a href="https://pypi.org/project/cord-mcp/"><img src="https://img.shields.io/pypi/pyversions/cord-mcp?style=flat-square&color=3776AB&label=Python" alt="Python 3.15"></a>
    <a href="https://github.com/users/rayakame/packages/container/package/cord-mcp"><img src="https://img.shields.io/badge/GHCR-latest-0d9488?style=flat-square&logo=docker&logoColor=white" alt="GHCR"></a>
    <a href="https://github.com/rayakame/cord-mcp/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/rayakame/cord-mcp/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a>
    <a href="https://github.com/microsoft/pyright"><img src="https://img.shields.io/badge/pyright-strict-5865F2?style=flat-square" alt="pyright strict"></a>
    <a href="https://github.com/astral-sh/ty"><img src="https://img.shields.io/badge/ty-checked-2dd4bf?style=flat-square" alt="ty checked"></a>
    <a href="https://github.com/rayakame/cord-mcp/blob/main/LICENSE"><img src="https://img.shields.io/pypi/l/cord-mcp?style=flat-square&color=475569&label=License" alt="License: MIT"></a>
  </p>

  <p>
    <a href="#quick-start"><strong>Quick Start</strong></a> ·
    <a href="#docker-daemon"><strong>Docker Daemon</strong></a> ·
    <a href="#discord-bot-setup"><strong>Bot Setup</strong></a> ·
    <a href="#capabilities"><strong>Capabilities</strong></a> ·
    <a href="#configuration"><strong>Configuration</strong></a> ·
    <a href="#architecture"><strong>Architecture</strong></a>
  </p>
</div>

<br>

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Full Discord API v10 Surface</strong><br>
      <sub><b>77 tools</b>, <b>6 resources</b>, and <b>5 prompts</b> covering channels, threads, forums, Components V2, polls, roles, webhooks, events, audit logs, and AutoMod.</sub>
    </td>
    <td width="50%" valign="top">
      <strong>Millisecond SQLite FTS5 Search</strong><br>
      <sub>Discord's Bot API has no guild search endpoint. <code>cord-mcp</code> indexes live Gateway traffic and historical backfills locally with BM25 ranking.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Zero-Bloat <code>msgspec</code> + <code>aiohttp</code> Core</strong><br>
      <sub>Native <code>stdio</code>, <code>streamable-http</code>, and <code>sse</code> transports built on just 5 runtime packages — no <code>pydantic</code>, <code>attrs</code>, or <code>uvicorn</code>.</sub>
    </td>
    <td width="50%" valign="top">
      <strong>Safe by Default</strong><br>
      <sub>Blocks <code>@everyone</code>, <code>@here</code>, and <code>@role</code> pings unless opted in, supports <code>--read-only</code> &amp; guild allowlists, and keeps 64-bit IDs as strings.</sub>
    </td>
  </tr>
</table>

---

## Quick Start

### Option 1 — Local `stdio` via `uvx` *(Python 3.15+)*

Fastest setup for a single desktop client (Claude Desktop, Cursor, VS Code):

```json
{
  "mcpServers": {
    "cord-mcp": {
      "command": "uvx",
      "args": ["cord-mcp", "serve"],
      "env": {
        "DISCORD_TOKEN": "YOUR_DISCORD_BOT_TOKEN"
      }
    }
  }
}
```

> [!TIP]
> For a read-only, server-restricted profile, add `"--read-only"` to `args` and `"CORD_MCP_ALLOWED_GUILDS": "123456789012345678"` to `env`.

<a id="docker-daemon"></a>

### Option 2 — Always-On Docker Daemon *(recommended)*

Keeps **one** persistent Gateway session and a warm SQLite FTS5 index running 24/7 so multiple MCP clients can connect concurrently without cold starts:

```sh
docker run -d --name cord-mcp --restart unless-stopped \
  -p 127.0.0.1:8000:8000 \
  -v cord-mcp-data:/data \
  -e DISCORD_TOKEN="YOUR_DISCORD_BOT_TOKEN" \
  -e CORD_MCP_HTTP_BEARER_TOKEN="YOUR_OPTIONAL_SECRET" \
  ghcr.io/rayakame/cord-mcp:latest
```

*(Or copy [`.env.example`](.env.example) to `.env` and run `docker compose up -d`.)*

Connect any MCP client over Streamable HTTP:

```json
{
  "mcpServers": {
    "cord-mcp": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_OPTIONAL_SECRET"
      }
    }
  }
}
```

---

## Discord Bot Setup

Enable these settings for your bot in the [Discord Developer Portal](https://discord.com/developers/applications):

| Setting | Requirement | Purpose |
| :--- | :--- | :--- |
| **Message Content Intent** | **Required** | Read and index message text, embeds, and Components V2 |
| **Server Members Intent** | Recommended | Full member cache, role resolution, and thread member details |
| **Presence Intent** | Optional | Live `list_presences` (`CORD_MCP_INTENTS=auto` degrades cleanly if off) |
| **Bot Permissions** | Per workflow | `VIEW_CHANNEL` + `READ_MESSAGE_HISTORY` for search/reading; write/admin scopes as needed |

---

## Capabilities

| Domain | Tools | What You Can Do |
| :--- | :---: | :--- |
| **Discovery & Context** | `15` | Server overview, category/channel/thread tree, effective permissions, members, roles, presences, voice, expressions, soundboard |
| **Reading & FTS5 Search** | `10` | Multi-page history, reply-chain context, pins, reactions, poll tallies, BM25 `search_messages`, full channel & guild backfill |
| **Messaging & Components V2** | `13` | Send/edit/reply/forward, declarative **Components V2**, embeds, files, polls, single & bulk delete, pins, reactions |
| **Channels, Forums & Threads** | `12` | Channel CRUD & reorder, permission overwrites, active/archived threads, forum posts with tag resolution |
| **Guild Admin, Roles & Events** | `16` | Server settings, role hierarchy, emojis/stickers/soundboard, webhooks, invites, scheduled events, stage & onboarding |
| **Moderation & AutoMod** | `11` | Kick, ban, bulk ban, unban, timeouts, voice moderation, dry-run member prune, audit logs, AutoMod rules |

<details>
<summary><strong>View all 77 tools, 6 resources & 5 prompts</strong></summary>

<br>

- **Discovery (15):** `get_bot_status`, `list_guilds`, `get_guild_overview`, `get_channel_tree`, `get_channel_details`, `get_effective_permissions`, `list_roles`, `list_members`, `get_member_info`, `get_user_info`, `list_presences`, `list_voice_states`, `list_emojis_and_stickers`, `list_soundboard_sounds`, `get_guild_widget`
- **Reading & Search (10):** `get_message`, `read_channel_messages`, `get_message_context`, `list_pinned_messages`, `list_reaction_users`, `get_poll_results`, `search_messages`, `backfill_channel_messages`, `backfill_guild_messages`, `get_message_store_stats`
- **Messaging (13):** `send_message`, `forward_message`, `edit_message`, `delete_message`, `bulk_delete_messages`, `pin_message`, `unpin_message`, `add_reaction`, `remove_reaction`, `clear_reactions`, `end_poll`, `trigger_typing`, `crosspost_message`
- **Channels & Threads (12):** `create_channel`, `edit_channel`, `delete_channel`, `reorder_channels`, `set_channel_permission_overwrite`, `delete_channel_permission_overwrite`, `list_threads`, `create_thread`, `edit_thread`, `create_forum_post`, `list_thread_members`, `manage_thread_membership`
- **Guild Admin (16):** `edit_guild`, `create_role`, `edit_role`, `delete_role`, `update_member_roles`, `manage_custom_emoji`, `manage_guild_sticker`, `manage_soundboard`, `list_webhooks`, `manage_webhook`, `execute_webhook`, `list_invites`, `manage_invite`, `list_scheduled_events`, `manage_scheduled_event`, `manage_stage_and_onboarding`
- **Moderation (11):** `kick_member`, `ban_member`, `bulk_ban_members`, `unban_user`, `list_bans`, `timeout_member`, `edit_member_moderation`, `prune_inactive_members`, `read_audit_logs`, `list_automod_rules`, `manage_automod_rule`
- **Resources (6):** `discord://status`, `discord://guilds`, `discord://guilds/{guild_id}/overview`, `discord://guilds/{guild_id}/channels`, `discord://channels/{channel_id}/recent`, `discord://channels/{channel_id}/pins`
- **Prompts (5):** `summarize_channel_activity`, `investigate_moderation_incident`, `audit_server_permissions`, `search_server_knowledge`, `draft_rich_announcement`

</details>

<details>
<summary><strong>Declarative Components V2 example</strong></summary>

<br>

`send_message`, `edit_message`, `create_forum_post`, and `execute_webhook` accept Components V2 layouts directly and set `IS_COMPONENTS_V2` automatically:

```json
{
  "channel_id": "123456789012345678",
  "components": [
    {
      "type": "container",
      "accent_color": "#5865F2",
      "components": [
        {
          "type": "section",
          "components": [
            { "type": "text_display", "content": "## v0.1.0 Released\nAll systems operational." }
          ],
          "accessory": {
            "type": "link_button",
            "label": "Changelog",
            "url": "https://github.com/rayakame/cord-mcp/blob/main/CHANGELOG.md"
          }
        },
        { "type": "separator", "divider": true, "spacing": "small" },
        { "type": "text_display", "content": "Gateway latency: **18ms** · FTS5 index: **ready**" }
      ]
    }
  ]
}
```

</details>

---

## Configuration

| Environment Variable | CLI Flag | Default | Description |
| :--- | :--- | :--- | :--- |
| `DISCORD_TOKEN` / `CORD_MCP_TOKEN` | `--token` | *(required)* | Official Discord Bot token |
| `CORD_MCP_MODE` | `--mode` | `gateway` | `gateway` (live cache + FTS5 sync) or `rest` |
| `CORD_MCP_INTENTS` | `--intents` | `auto` | `auto`, `all`, `unprivileged`, or comma-separated names |
| `CORD_MCP_DB_PATH` | `--db-path` | `~/.local/share/cord-mcp/messages.db` | SQLite file path or `:memory:` |
| `CORD_MCP_READ_ONLY` | `--read-only` | `false` | Block all write, admin, and moderation tools |
| `CORD_MCP_ALLOWED_GUILDS` | `--allowed-guilds` | *(all)* | Comma-separated allowlist of Guild IDs |
| `CORD_MCP_TRANSPORT` | `--transport` | `stdio` | `stdio`, `streamable-http`, or `sse` |
| `CORD_MCP_HOST` / `CORD_MCP_PORT` | `--host` / `--port` | `127.0.0.1` / `8000` | HTTP/SSE bind address (`GET /health` enabled) |
| `CORD_MCP_HTTP_BEARER_TOKEN` | `--http-bearer-token` | *(unset)* | Optional `Authorization: Bearer <token>` secret |
| `CORD_MCP_LOG_LEVEL` | `--log-level` | `WARNING` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |

<details>
<summary><strong>Advanced tuning &amp; CLI subcommands</strong></summary>

<br>

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `CORD_MCP_STARTUP_TIMEOUT` | `10.0` | Seconds to wait for initial Gateway handshake (`0` = unlimited) |
| `CORD_MCP_MAX_BACKFILL_PER_CALL` | `5000` | Max messages fetched per backfill call (`1..100000`) |
| `CORD_MCP_AUTO_INDEX_GATEWAY` | `true` | Index live Gateway messages, edits, reactions, and deletes |
| `CORD_MCP_AUTO_INDEX_REST` | `true` | Index messages fetched or sent via REST |
| `CORD_MCP_ALLOW_USER_MENTIONS` | `true` | Default `allow_user_mentions` behavior on outbound messages |
| `CORD_MCP_ALLOW_REPLIED_USER_MENTION` | `true` | Default `mention_replied_user` behavior on replies |

```sh
cord-mcp serve [options]          # Start the MCP server (default)
cord-mcp tools [--json]           # Print all 77 tools, 6 resources, and 5 prompts
cord-mcp stats [--db-path ...]    # Inspect SQLite FTS5 index & channel watermarks
cord-mcp check-token [--token ..] # Validate bot token and list accessible guilds
```

</details>

---

## Architecture

```mermaid
flowchart LR
    Client["MCP Client<br/>(stdio · HTTP · SSE)"] <--> MCP["cord_mcp.mcp<br/>(77 Tools · 6 Resources · 5 Prompts)"]
    MCP --> Engine["CordMCPEngine"]
    Engine <--> Cache["Gateway Cache"]
    Engine <--> REST["Discord REST v10"]
    Engine <--> Store[("SQLite WAL + FTS5")]
    Cache -- "Live Sync" --> Store
    REST -- "Watermark Backfill" --> Store
```

---

<div align="center">
  <sub>
    <a href="CONTRIBUTING.md">Contributing</a> ·
    <a href="SECURITY.md">Security Policy</a> ·
    <a href="CHANGELOG.md">Changelog</a> ·
    Licensed under <a href="LICENSE">MIT</a> (incorporating derived components from <a href="https://github.com/hikari-py/hikari">hikari</a>)
  </sub>
</div>
