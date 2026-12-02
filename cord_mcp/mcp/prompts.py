"""Reusable MCP workflow prompts for Discord summarization, moderation, auditing, search, and announcements."""

from typing import Any

from cord_mcp.mcp.protocol import MCPServer, Message, UserMessage

__all__ = ["register_prompts"]


def register_prompts(server: MCPServer[Any]) -> None:
    """Register Cord MCP's 5 workflow prompts on `server`."""

    @server.prompt(
        name="summarize_channel_activity",
        title="Summarize Channel Activity",
        description="Read recent messages and threads in a Discord channel and produce a structured, cited summary.",
    )
    def summarize_channel_activity(channel_id: str, message_count: int = 100, focus_topic: str = "") -> list[Message]:
        clamped_count = max(1, min(1000, int(message_count)))
        focus_clause = (
            f"\nPay special attention to discussions related to: **{focus_topic.strip()}**."
            if focus_topic.strip()
            else ""
        )
        text = (
            f"Summarize recent activity in Discord channel `{channel_id}` over the last {clamped_count} messages."
            f"{focus_clause}\n\n"
            "Follow this workflow:\n"
            f"1. Inspect channel metadata and pinned context (`discord://channels/{channel_id}/pins` or channel info tools).\n"
            f"2. Read the latest {clamped_count} messages from channel `{channel_id}` (and check active threads if relevant).\n"
            "3. Organize your summary into:\n"
            "   - **Key Decisions & Outcomes**\n"
            "   - **Active Discussions & Open Questions**\n"
            "   - **Action Items & Owners**\n"
            "   - **Notable Links, Polls, or Attachments**\n"
            "4. Cite specific authors, ISO timestamps, and message IDs (`message_id`) for important claims."
        )
        return [UserMessage(text)]

    @server.prompt(
        name="investigate_moderation_incident",
        title="Investigate Moderation Incident",
        description="Gather member profile, message history, audit logs, bans, and AutoMod context for a moderation review.",
    )
    def investigate_moderation_incident(guild_id: str, user_id: str, channel_id: str = "") -> list[Message]:
        channel_scope = (
            f"Focus initially on channel `{channel_id.strip()}`, then check broader server activity."
            if channel_id.strip()
            else "Search across all indexed channels in the server for recent messages by or mentioning this user."
        )
        text = (
            f"Conduct a neutral, evidence-based moderation investigation in guild `{guild_id}` "
            f"concerning user `{user_id}`.\n"
            f"{channel_scope}\n\n"
            "Follow these steps before recommending any moderation action:\n"
            f"1. Inspect the user's member record in guild `{guild_id}` (join date, roles, nickname, active timeout status).\n"
            "2. Search local FTS5 message history (and backfill target channels if needed) for recent messages authored by "
            f"`{user_id}` as well as replies/mentions involving `{user_id}` to capture surrounding context.\n"
            f"3. Call `read_audit_logs` on guild `{guild_id}` and `list_automod_rules` to check prior warnings, timeouts, "
            "deleted messages, or AutoMod triggers.\n"
            "4. Present a chronological timeline with exact `message_id`, `channel_id`, timestamps, and verbatim quotes.\n"
            "5. Do **not** execute destructive actions (`kick_member`, `ban_member`, `timeout_member`) without explicit "
            "confirmation—propose proportional options first."
        )
        return [UserMessage(text)]

    @server.prompt(
        name="audit_server_permissions",
        title="Audit Server Permissions & Security",
        description="Review role hierarchy, dangerous permissions, channel overwrites, webhooks, invites, and AutoMod rules.",
    )
    def audit_server_permissions(guild_id: str) -> list[Message]:
        text = (
            f"Perform a comprehensive security and permissions audit of Discord guild `{guild_id}`.\n\n"
            "Execute the following checks:\n"
            f"1. Read `discord://guilds/{guild_id}/overview` and `discord://guilds/{guild_id}/channels` to inspect "
            "server verification settings, role hierarchy, and channel permission overwrites.\n"
            "2. Identify roles granted high-privilege flags (`ADMINISTRATOR`, `MANAGE_GUILD`, `MANAGE_ROLES`, "
            "`MANAGE_CHANNELS`, `MANAGE_WEBHOOKS`, `BAN_MEMBERS`, `KICK_MEMBERS`, `MENTION_EVERYONE`) and check whether "
            "`@everyone` has overly broad permissions.\n"
            "3. Inspect channel overwrites that expose staff/private channels or grant unexpected webhook/mention rights.\n"
            f"4. Call `list_webhooks(guild_id={guild_id!r})`, `list_invites(guild_id={guild_id!r})`, and "
            f"`list_automod_rules(guild_id={guild_id!r})` to spot stale permanent invites, unknown webhooks, or missing "
            "AutoMod protections.\n"
            "5. Deliver a prioritized report grouped into **Critical**, **Warning**, and **Hardening Recommendations**."
        )
        return [UserMessage(text)]

    @server.prompt(
        name="search_server_knowledge",
        title="Search Server Knowledge Base",
        description="Answer a question using SQLite FTS5 BM25 search, pinned messages, and incremental channel backfill.",
    )
    def search_server_knowledge(guild_id: str, question: str) -> list[Message]:
        text = (
            f"Answer the following question using discussions and documentation in Discord guild `{guild_id}`:\n"
            f"> {question.strip()}\n\n"
            "Recommended retrieval strategy:\n"
            f"1. Check `discord://guilds/{guild_id}/channels` to identify relevant documentation, FAQ, support, or "
            "engineering channels.\n"
            "2. Run FTS5 search queries across guild messages using concise keywords and synonyms (and check pinned "
            "messages in relevant channels).\n"
            "3. If relevant channels have low or zero indexed messages, run incremental backfill on those channels first "
            "and re-run search.\n"
            "4. Read surrounding message context around top search hits so thread replies and corrections are included.\n"
            "5. Synthesize a clear answer citing channel names, authors, dates, and `message_id` values."
        )
        return [UserMessage(text)]

    @server.prompt(
        name="draft_rich_announcement",
        title="Draft Rich Discord Announcement",
        description="Compose and preview a polished Discord announcement using Components V2 containers or classic embeds.",
    )
    def draft_rich_announcement(channel_id: str, topic: str, use_components_v2: bool = True) -> list[Message]:
        if use_components_v2:
            layout_guide = (
                "Format the payload using **Discord Components V2** (`components` list, no top-level `content`/`embeds`):\n"
                "- Wrap the announcement in a `container` component with a fitting hex `accent_color` (e.g. `'#5865F2'`).\n"
                "- Use `text_display` components with clean Markdown headings, bullet points, and timestamps.\n"
                "- Use `separator` components (`divider=True`, `spacing='small'`) between logical sections.\n"
                "- Optionally include `section` (with `thumbnail` or `link_button` accessory) and a bottom `action_row` "
                "for call-to-action link buttons."
            )
        else:
            layout_guide = (
                "Format the payload using classic Discord **Embeds** (`embeds` list + optional `content`):\n"
                "- Include a clear `title`, concise `description`, hex `color`, structured `fields`, and `footer`."
            )

        text = (
            f"Draft a rich Discord announcement for channel `{channel_id}` about:\n"
            f"**{topic.strip()}**\n\n"
            "Instructions:\n"
            f"1. Read `discord://channels/{channel_id}/recent` to match the server's tone and formatting conventions.\n"
            f"2. {layout_guide}\n"
            "3. Keep `allow_everyone=False` and `allow_role_mentions=False` unless explicitly instructed to ping roles.\n"
            "4. Present the exact tool payload preview to the user for approval before sending it to the channel."
        )
        return [UserMessage(text)]
