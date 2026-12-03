from __future__ import annotations

from pathlib import Path

import pytest

from cord_mcp.config import CordMCPConfig, normalize_bot_token, normalize_token


class TestNormalizeBotToken:
    def test_strips_whitespace_and_bot_prefix(self) -> None:
        assert normalize_bot_token("  Bot MTIzNDU2.abcdef.xyz  ") == "MTIzNDU2.abcdef.xyz"
        assert normalize_bot_token("bot MTIzNDU2.abcdef.xyz") == "MTIzNDU2.abcdef.xyz"
        assert normalize_bot_token("MTIzNDU2.abcdef.xyz") == "MTIzNDU2.abcdef.xyz"

    def test_strips_bearer_prefix(self) -> None:
        assert normalize_bot_token("Bearer secret") == "secret"

    def test_resolves_token_type_from_prefix(self) -> None:
        assert normalize_token("Bot bot-token") == ("bot-token", "bot")
        assert normalize_token("Bearer access-token") == ("access-token", "bearer")
        assert normalize_token("user-token") == ("user-token", "auto")
        assert normalize_token("user-token", "user") == ("user-token", "user")

    def test_explicit_token_type_wins_over_prefix(self) -> None:
        assert normalize_token("Bearer token", "bot") == ("token", "bot")
        assert normalize_token("Bot token", "user") == ("token", "user")

    @pytest.mark.parametrize("raw", ["Bot Bearer secret", "bot bearer", "Bearer Bot secret", "bearer bot"])
    def test_rejects_mixed_prefixes(self, raw: str) -> None:
        with pytest.raises(ValueError, match="both"):
            normalize_token(raw)

    def test_rejects_empty_tokens(self) -> None:
        with pytest.raises(ValueError, match="empty"):
            normalize_bot_token("   ")
        with pytest.raises(ValueError, match="empty"):
            normalize_bot_token("Bot   ")


class TestCordMCPConfig:
    def test_from_env_defaults(self) -> None:
        cfg = CordMCPConfig.from_env({"DISCORD_TOKEN": "Bot test.token.value"})
        assert cfg.token == "test.token.value"
        assert cfg.token_type == "bot"
        assert cfg.mode == "gateway"
        assert cfg.intents == "auto"
        assert cfg.rate_limit_mode == "auto"
        assert cfg.uses_safe_rate_limits("user") is True
        assert cfg.uses_safe_rate_limits("bearer") is True
        assert cfg.uses_safe_rate_limits("bot") is False
        assert cfg.uses_safe_rate_limits("auto") is False
        assert isinstance(cfg.db_path, Path)
        assert cfg.read_only is False
        assert cfg.allowed_guild_ids is None
        assert cfg.transport == "stdio"
        assert cfg.http_bearer_token is None
        assert cfg.is_guild_allowed(123456) is True
        assert cfg.is_guild_allowed(None) is True

    def test_from_env_custom_settings(self) -> None:
        env = {
            "CORD_MCP_TOKEN": "tok123",
            "CORD_MCP_TOKEN_TYPE": "user",
            "CORD_MCP_MODE": "rest",
            "CORD_MCP_INTENTS": "GUILDS,GUILD_MESSAGES",
            "CORD_MCP_DB_PATH": ":memory:",
            "CORD_MCP_READ_ONLY": "true",
            "CORD_MCP_RATE_LIMIT_MODE": "safe",
            "CORD_MCP_ALLOWED_GUILDS": "111, 222 ,",
            "CORD_MCP_TRANSPORT": "streamable-http",
            "CORD_MCP_HOST": "0.0.0.0",
            "CORD_MCP_PORT": "9090",
            "CORD_MCP_HTTP_BEARER_TOKEN": "  super-secret-bearer  ",
            "CORD_MCP_LOG_LEVEL": "info",
            "CORD_MCP_MAX_BACKFILL_PER_CALL": "2500",
        }
        cfg = CordMCPConfig.from_env(env)
        assert cfg.token == "tok123"
        assert cfg.token_type == "user"
        assert cfg.mode == "rest"
        assert cfg.rate_limit_mode == "safe"
        assert cfg.uses_safe_rate_limits("bot") is True
        assert cfg.intents == "GUILDS,GUILD_MESSAGES"
        assert cfg.db_path == ":memory:"
        assert cfg.read_only is True
        assert cfg.allowed_guild_ids == frozenset({111, 222})
        assert cfg.is_guild_allowed(111) is True
        assert cfg.is_guild_allowed(333) is False
        assert cfg.is_guild_allowed(None) is False
        assert cfg.transport == "streamable-http"
        assert cfg.host == "0.0.0.0"
        assert cfg.port == 9090
        assert cfg.http_bearer_token == "super-secret-bearer"
        assert cfg.log_level == "INFO"
        assert cfg.max_backfill_per_call == 2500
        assert CordMCPConfig(token="tok123", http_bearer_token="   ").http_bearer_token is None

    def test_validation_errors(self) -> None:
        with pytest.raises(ValueError, match="CORD_MCP_MODE"):
            CordMCPConfig.from_env({"DISCORD_TOKEN": "tok", "CORD_MCP_MODE": "invalid"})
        with pytest.raises(ValueError, match="CORD_MCP_TRANSPORT"):
            CordMCPConfig.from_env({"DISCORD_TOKEN": "tok", "CORD_MCP_TRANSPORT": "ws"})
        with pytest.raises(ValueError, match="CORD_MCP_TOKEN_TYPE"):
            CordMCPConfig.from_env({"DISCORD_TOKEN": "tok", "CORD_MCP_TOKEN_TYPE": "oauth"})
        with pytest.raises(ValueError, match="CORD_MCP_RATE_LIMIT_MODE"):
            CordMCPConfig.from_env({"DISCORD_TOKEN": "tok", "CORD_MCP_RATE_LIMIT_MODE": "turbo"})
        bearer = CordMCPConfig.from_env({"DISCORD_TOKEN": "Bearer tok"})
        assert bearer.token_type == "bearer"
        assert bearer.mode == "gateway"
        with pytest.raises(ValueError, match="boolean"):
            CordMCPConfig.from_env({"DISCORD_TOKEN": "tok", "CORD_MCP_READ_ONLY": "maybe"})
        with pytest.raises(ValueError, match="positive"):
            CordMCPConfig.from_env({"DISCORD_TOKEN": "tok", "CORD_MCP_ALLOWED_GUILDS": "0"})
