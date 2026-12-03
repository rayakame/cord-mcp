"""Tests for the `cord-mcp` CLI (`--version`, `tools`, `tools --json`, `stats`, and config validation)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from cord_mcp import __version__
from cord_mcp.cli import _resolve_stats_db_path, _run_check_token, build_parser, main
from cord_mcp.discord import errors, urls
from cord_mcp.discord.applications import TokenType
from cord_mcp.discord.impl import client_properties
from cord_mcp.store import MessageStore, StoredMessage
from cord_mcp.token import TokenTypeSetting
from tests.mcp.conftest import make_bot_user


class _CheckClient:
    def __init__(
        self,
        token_type: TokenType,
        me: object,
        guilds: object,
        seen_data_dirs: list[Path | None] | None = None,
    ) -> None:
        self.token_type = token_type
        self.me = me
        self.guilds = guilds
        self.seen_data_dirs = seen_data_dirs
        self.started = False
        self.closed = False
        self.fetch_my_user = AsyncMock(side_effect=self._fetch_my_user)
        self.fetch_my_guilds = AsyncMock(side_effect=self._fetch_my_guilds)

    async def _fetch_my_user(self) -> object:
        if self.seen_data_dirs is not None:
            self.seen_data_dirs.append(client_properties._data_dir)
        if isinstance(self.me, BaseException):
            raise self.me
        return self.me

    async def _fetch_my_guilds(self) -> object:
        if isinstance(self.guilds, BaseException):
            raise self.guilds
        return self.guilds

    def start(self) -> None:
        self.started = True

    async def close(self) -> None:
        self.closed = True

    async def __aenter__(self) -> _CheckClient:
        self.start()
        return self

    async def __aexit__(self, *_args: object) -> None:
        await self.close()


class _CheckDiscord:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, **forms: tuple[object, object]) -> None:
        self.forms = forms
        self.acquired: list[tuple[str, TokenType]] = []
        self.clients: list[_CheckClient] = []
        self.seen_data_dirs: list[Path | None] = []
        discord = self

        class FakeRESTApp:
            def __init__(self, **_kwargs: object) -> None:
                pass

            async def start(self) -> None:
                return None

            async def close(self) -> None:
                return None

            def acquire(self, token: str, token_type: TokenType) -> _CheckClient:
                discord.acquired.append((token, token_type))
                me, guilds = discord.forms.get(str(token_type).lower(), (_unauthorized(), _unauthorized()))
                client = _CheckClient(token_type, me, guilds, discord.seen_data_dirs)
                discord.clients.append(client)
                return client

        monkeypatch.setattr("cord_mcp.cli.RESTApp", FakeRESTApp)
        monkeypatch.setattr("cord_mcp.token.RESTApp", FakeRESTApp)


@pytest.fixture(autouse=True)
def _unreachable_discord(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(urls, "REST_API_URL", "http://127.0.0.1:9/api/v10")


@pytest.fixture
async def detection_on(monkeypatch: pytest.MonkeyPatch) -> None:
    # Built while CORD_MCP_CLIENT_PROPERTIES_OFFLINE is still set, so nothing is scraped.
    props = await client_properties.get_client_properties()

    async def _fixed() -> client_properties.ClientProperties:
        return props

    monkeypatch.setattr(client_properties, "get_client_properties", _fixed)
    monkeypatch.delenv("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", raising=False)


def _unauthorized() -> errors.UnauthorizedError:
    return errors.UnauthorizedError("https://x", {}, b"", "401: Unauthorized")


def _forbidden() -> errors.ForbiddenError:
    return errors.ForbiddenError("https://x", {}, b"", "Missing Access")


def _server_error() -> errors.InternalServerError:
    return errors.InternalServerError("https://x", 500, {}, b"", "oops")


async def test_check_token_for_a_bot_token_sends_the_requests_of_a_plain_bot_check(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], detection_on: None
) -> None:
    discord = _CheckDiscord(monkeypatch, bot=(make_bot_user(), []))

    assert await _run_check_token("a.b.c", None) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["token_type"] == "bot"
    assert payload["guild_count"] == 0
    assert payload["bot_user"] == payload["user"]
    assert payload["guilds_error"] is None
    assert discord.acquired == [("a.b.c", TokenType.BOT)]
    (client,) = discord.clients
    client.fetch_my_user.assert_awaited_once_with()
    client.fetch_my_guilds.assert_awaited_once_with()
    assert client.closed


async def test_check_token_switches_to_the_user_form_after_a_bot_401(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], detection_on: None
) -> None:
    discord = _CheckDiscord(monkeypatch, user=(make_bot_user(), []))

    assert await _run_check_token("a.b.c", None) == 0

    assert json.loads(capsys.readouterr().out)["token_type"] == "user"
    assert discord.acquired == [("a.b.c", TokenType.BOT), ("a.b.c", TokenType.USER), ("a.b.c", TokenType.USER)]
    bot_client, user_check, user_client = discord.clients
    bot_client.fetch_my_guilds.assert_not_awaited()
    user_check.fetch_my_guilds.assert_not_awaited()
    user_client.fetch_my_guilds.assert_awaited_once_with()
    assert bot_client.closed
    assert user_check.closed
    assert user_client.closed


async def test_check_token_tries_a_dotless_token_as_bearer_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], detection_on: None
) -> None:
    discord = _CheckDiscord(monkeypatch, bearer=(make_bot_user(), []))

    assert await _run_check_token("opaque", None) == 0

    assert json.loads(capsys.readouterr().out)["token_type"] == "bearer"
    assert discord.acquired == [("opaque", TokenType.BEARER)]


async def test_check_token_fails_for_a_token_rejected_in_both_forms(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], detection_on: None
) -> None:
    discord = _CheckDiscord(monkeypatch)

    assert await _run_check_token("a.b.c", None) == 2

    err = capsys.readouterr().err
    assert "Token check failed: Discord rejected the token as a bot token" in err
    assert "as a user token" in err
    assert [token_type for _, token_type in discord.acquired] == [TokenType.BOT, TokenType.USER]


async def test_check_token_reports_an_inconclusive_bot_check_without_asking_twice(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], detection_on: None
) -> None:
    discord = _CheckDiscord(monkeypatch, bot=(_server_error(), []))

    assert await _run_check_token("a.b.c", None) == 2

    assert "HTTP 500" in capsys.readouterr().err
    (client,) = discord.clients
    client.fetch_my_user.assert_awaited_once_with()
    client.fetch_my_guilds.assert_not_awaited()


@pytest.mark.parametrize("token_type", ["bot", "user"])
@pytest.mark.parametrize("guilds_error", [_unauthorized(), _forbidden()], ids=["401", "403"])
async def test_check_token_guild_list_refusal_fails_for_bot_and_user_tokens(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    token_type: TokenTypeSetting,
    guilds_error: errors.HikariError,
) -> None:
    _CheckDiscord(monkeypatch, **{token_type: (make_bot_user(), guilds_error)})

    assert await _run_check_token("a.b.c", token_type) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Token check failed" in captured.err


@pytest.mark.parametrize("guilds_error", [_unauthorized(), _forbidden()], ids=["401", "403"])
async def test_check_token_bearer_without_guilds_scope_is_not_a_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], guilds_error: errors.HikariError
) -> None:
    _CheckDiscord(monkeypatch, bearer=(make_bot_user(), guilds_error))

    assert await _run_check_token("opaque", "bearer") == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["token_type"] == "bearer"
    assert payload["guilds"] is None
    assert payload["guilds_error"] == "token lacks the 'guilds' scope"


async def test_check_token_explains_a_rejected_explicit_bearer_token(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _CheckDiscord(monkeypatch)

    assert await _run_check_token("opaque", "bearer") == 2

    assert "identify scope" in capsys.readouterr().err


async def test_check_token_exits_two_on_api_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _CheckDiscord(monkeypatch, bot=(errors.HTTPError("bad"), []))

    assert await _run_check_token("a.b.c", "bot") == 2

    assert "Token check failed: bad" in capsys.readouterr().err


def test_check_token_honours_the_root_db_path(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(client_properties, "_data_dir", None)
    monkeypatch.setattr("cord_mcp.runtime.engine._client_data_dir", (None, None))
    monkeypatch.delenv("CORD_MCP_DB_PATH", raising=False)
    discord = _CheckDiscord(monkeypatch, user=(make_bot_user(), []))
    db_path = tmp_path / "state" / "messages.db"

    with pytest.raises(SystemExit) as exited:
        main(["--db-path", str(db_path), "--token", "a.b.c", "--token-type", "user", "check-token"])

    capsys.readouterr()
    assert exited.value.code == 0
    assert discord.seen_data_dirs == [tmp_path / "state"]


async def test_check_token_keeps_client_state_next_to_the_database(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(client_properties, "_data_dir", None)
    monkeypatch.setattr("cord_mcp.runtime.engine._client_data_dir", (None, None))
    monkeypatch.setenv("CORD_MCP_DB_PATH", str(tmp_path / "state" / "messages.db"))
    discord = _CheckDiscord(monkeypatch, user=(make_bot_user(), []))

    assert await _run_check_token("a.b.c", "user") == 0

    capsys.readouterr()
    assert discord.seen_data_dirs == [tmp_path / "state"]
    assert client_properties._data_dir is None
    assert not (tmp_path / "state" / "messages.db").exists()


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == f"cord-mcp {__version__}"
    assert captured.err == ""


def test_cli_tools_text(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["tools"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert f"Cord MCP v{__version__} — MCP Surface" in captured.out
    assert "Tools: 77 | Static Resources: 2 | Resource Templates: 4 | Prompts: 5" in captured.out
    assert "- get_bot_status [READ]:" in captured.out
    assert "- send_message [WRITE]:" in captured.out
    assert "- delete_message [DESTRUCTIVE]:" in captured.out
    assert "discord://status:" in captured.out
    assert "discord://guilds/{guild_id}/channels:" in captured.out
    assert "- summarize_channel_activity:" in captured.out
    assert captured.err == ""


def test_cli_tools_json(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["tools", "--json"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert captured.err == ""

    payload = json.loads(captured.out)
    assert payload["version"] == __version__
    assert payload["counts"] == {"tools": 77, "resources": 2, "resource_templates": 4, "prompts": 5}
    assert len(payload["tools"]) == 77
    assert set(payload["resources"]) == {"discord://status", "discord://guilds"}
    assert set(payload["resource_templates"]) == {
        "discord://guilds/{guild_id}/overview",
        "discord://guilds/{guild_id}/channels",
        "discord://channels/{channel_id}/recent",
        "discord://channels/{channel_id}/pins",
    }
    assert set(payload["prompts"]) == {
        "summarize_channel_activity",
        "investigate_moderation_incident",
        "audit_server_permissions",
        "search_server_knowledge",
        "draft_rich_announcement",
    }


async def _seed_stats_db(db_file: Path) -> None:
    async with MessageStore(db_file) as store:
        await store.upsert_messages(
            [
                StoredMessage(
                    message_id=1001,
                    channel_id=501,
                    guild_id=9001,
                    author_id=42,
                    author_name="odin",
                    content="First indexed message",
                    created_at_ms=1_700_000_001_000,
                ),
                StoredMessage(
                    message_id=1002,
                    channel_id=501,
                    guild_id=9001,
                    author_id=43,
                    author_name="thor",
                    content="Second indexed message",
                    created_at_ms=1_700_000_002_000,
                ),
                StoredMessage(
                    message_id=2001,
                    channel_id=601,
                    guild_id=9002,
                    author_id=44,
                    author_name="freya",
                    content="Other guild message",
                    created_at_ms=1_700_000_003_000,
                ),
            ]
        )
        await store.update_sync_state(
            501, guild_id=9001, oldest_message_id=1001, newest_message_id=1002, fully_backfilled=True
        )


def test_cli_stats_with_tmp_db_and_guild_filter(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import asyncio

    db_file = tmp_path / "cord_mcp_stats_test.db"
    asyncio.run(_seed_stats_db(db_file))

    with pytest.raises(SystemExit) as exc_info:
        main(["stats", "--db-path", str(db_file)])
    assert exc_info.value.code == 0
    captured_all = capsys.readouterr()
    data_all = json.loads(captured_all.out)

    assert data_all["db_path"] == str(db_file)
    assert data_all["stats"]["total_messages"] == 3
    assert data_all["stats"]["total_channels"] == 2
    assert data_all["stats"]["total_guilds"] == 2
    assert data_all["stats"]["channels_fully_backfilled"] == 1
    assert data_all["stats"]["db_size_bytes"] > 0
    assert len(data_all["channels"]) == 2

    # Scoped to guild 9001
    with pytest.raises(SystemExit) as exc_scoped:
        main(["stats", "--db-path", str(db_file), "--guild-id", "9001"])
    assert exc_scoped.value.code == 0
    captured_scoped = capsys.readouterr()
    data_scoped = json.loads(captured_scoped.out)

    assert data_scoped["stats"]["total_messages"] == 2
    assert data_scoped["stats"]["total_channels"] == 1
    assert len(data_scoped["channels"]) == 1
    assert data_scoped["channels"][0]["channel_id"] == "501"
    assert data_scoped["channels"][0]["fully_backfilled"] is True


def test_cli_serve_missing_token_exits_with_code_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("CORD_MCP_TOKEN", raising=False)
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)

    with pytest.raises(SystemExit) as exc_info:
        main(["serve"])
    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert "Configuration error:" in captured.err


def test_cli_root_flags_preserved_before_subcommands(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    parser = build_parser()

    args_ro = parser.parse_args(["--read-only", "serve"])
    assert args_ro.command == "serve"
    assert args_ro.read_only is True

    args_guilds = parser.parse_args(["--allowed-guilds", "111,222", "serve"])
    assert args_guilds.command == "serve"
    assert args_guilds.allowed_guilds == "111,222"
    assert args_guilds.read_only is None

    args_override = parser.parse_args(["--allowed-guilds", "111", "serve", "--allowed-guilds", "222"])
    assert args_override.allowed_guilds == "222"

    args_bearer = parser.parse_args(["serve", "--transport", "streamable-http", "--http-bearer-token", "tok-abc"])
    assert args_bearer.transport == "streamable-http"
    assert args_bearer.http_bearer_token == "tok-abc"

    args_stats = parser.parse_args(["--db-path", "/tmp/custom.db", "stats"])
    assert args_stats.command == "stats"
    assert args_stats.db_path == "/tmp/custom.db"

    args_check = parser.parse_args(["--token", "my-secret-token", "check-token"])
    assert args_check.command == "check-token"
    assert args_check.token == "my-secret-token"

    args_user = parser.parse_args(["--token-type", "user", "--rate-limit-mode", "safe"])
    assert args_user.token_type == "user"
    assert args_user.rate_limit_mode == "safe"

    assert parser.parse_args(["serve", "--token-type", "user"]).token_type == "user"
    assert parser.parse_args(["--token-type", "user", "serve"]).token_type == "user"
    assert parser.parse_args(["--token-type", "user", "check-token"]).token_type == "user"
    assert parser.parse_args(["check-token", "--token-type", "bearer"]).token_type == "bearer"
    assert parser.parse_args(["check-token", "--db-path", "/tmp/x.db"]).db_path == "/tmp/x.db"

    env_db = tmp_path / "from_env.db"
    monkeypatch.setenv("CORD_MCP_DB_PATH", str(env_db))
    assert _resolve_stats_db_path(None) == env_db


async def test_stdio_subprocess_end_to_end() -> None:
    """Spawn a real child Python process speaking MCP JSON-RPC over OS stdin/stdout pipes."""
    import sys

    from tests.mcp.conftest import open_stdio_mcp_client

    child_code = """\
import asyncio
from unittest.mock import AsyncMock, create_autospec
from cord_mcp.config import CordMCPConfig
from cord_mcp.discord.impl.rest import RESTClientImpl
from cord_mcp.mcp import create_mcp_server
from cord_mcp.runtime import CordMCPEngine
from cord_mcp.store import StoredMessage

async def run() -> None:
    rest = create_autospec(RESTClientImpl, instance=True)
    rest.fetch_my_user = AsyncMock(side_effect=RuntimeError("offline"))
    rest.fetch_my_guilds = AsyncMock(return_value=[])
    cfg = CordMCPConfig(token="stdio-test-token", mode="rest", db_path=":memory:")
    async with CordMCPEngine(cfg, rest_client=rest) as engine:
        await engine.store.upsert_message(
            StoredMessage(
                message_id=777001,
                channel_id=888001,
                guild_id=999001,
                author_id=42,
                author_name="munin",
                content="Subprocess stdio transport works with German umlauts äöüß!",
                created_at_ms=1_700_000_100_000,
            )
        )
        server = create_mcp_server(config=cfg, engine=engine, manage_lifecycle=False)
        await server.run_stdio_async()

asyncio.run(run())
"""
    async with open_stdio_mcp_client(sys.executable, ["-c", child_code]) as session:
        assert session.init_result is not None
        assert session.init_result.server_info.name == "cord-mcp"

        tools_res = await session.list_tools()
        assert len(tools_res.tools) == 77

        search_res = await session.call_tool("search_messages", {"query": "umlauts äöüß"})
        assert not search_res.is_error
        text_block = search_res.content[0]
        assert hasattr(text_block, "text")
        parsed = json.loads(text_block.text)
        assert parsed["total_matches"] == 1
        assert parsed["hits"][0]["message"]["id"] == "777001"

        status_res = await session.read_resource("discord://status")
        status_text = getattr(status_res.contents[0], "text", "")
        status_json = json.loads(status_text)
        assert status_json["mode"] == "rest"
        assert status_json["store"]["total_messages"] == 1
