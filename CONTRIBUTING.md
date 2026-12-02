# Contributing to cord-mcp

`cord-mcp` is a high-performance Discord Model Context Protocol (MCP) server for official Discord Bots and user tokens, published to PyPI as `cord-mcp` with full `py.typed` strict typing.

## Architecture Overview

- `cord_mcp/discord/` — Streamlined, Discord API v10-complete `msgspec.Struct` engine (REST v10, Gateway shards, zero-copy `Cache`, `EventManager`, Soundboard, Components V2, Polls, Onboarding, AutoMod, and pure-Python effective permissions calculation).
- `cord_mcp/store/` — Decoupled async SQLite WAL + `unicode61` FTS5 message and metadata store (`MessageStore`) with `WITHOUT ROWID` mention indexes, BM25 ranking, safe natural-query parsing, and per-channel sync watermarks.
- `cord_mcp/runtime/` — `CordMCPEngine` coordinating Gateway live-sync, cache-first + REST-fallback reads, multi-page incremental/backward backfill, declarative Components V2 / Embed / Poll builders, and 64-bit string-ID serializers.
- `cord_mcp/mcp/` — Native `msgspec` + `aiohttp.web` MCP server (`cord_mcp.mcp.protocol` speaking `stdio`, `streamable-http`, and `sse` with zero `attrs`/`pydantic`/`starlette` runtime bloat), 77 tools across 6 domain modules (`discovery`, `messages_read`, `messages_write`, `channels_threads`, `guild_admin`, `moderation`), 6 resources, and 5 prompts.
- `cord_mcp/cli.py` — Console entrypoint (`cord-mcp serve`, `cord-mcp tools`, `cord-mcp stats`, `cord-mcp check-token`).
- `cord_mcp/token.py` — Token type normalization and bot/user/bearer auto-detection.

## Development Commands

Everything runs through [`uv`](https://docs.astral.sh/uv/) and [`nox`](https://nox.thea.codes/).

```sh
uv sync --group dev                     # set up local .venv
uv run --group nox nox                  # reformat, ruff, slotscheck, pyright, ty, codespell, pytest, audit, build
uv run --group nox nox -s ruff          # run a single session
uv run --group nox nox -s pyright       # strict Pyright check
uv run --group nox nox -s ty            # Astral ty check
uv run --group nox nox -s compat        # test lowest-direct and highest dependency resolutions on Python 3.15
uv run --group pytest pytest -q         # fast inner test loop
uv lock                                 # update uv.lock after dependency edits
```

## Testing Standards

- **Strict REST Signature Mocking**: In `tests/mcp/`, always mock `RESTClientImpl` with `unittest.mock.create_autospec(RESTClientImpl, instance=True)` rather than an untyped `AsyncMock()`. Hikari's REST layer uses positional-only (`/`) and keyword-only (`*`) parameters extensively, and `create_autospec` catches signature drift immediately.
- **End-to-End MCP Protocol Verification**: Test new MCP tools, resources, and prompts through real JSON-RPC sessions (`open_native_mcp_client(server)` in `tests/mcp/conftest.py`), verifying both happy paths and guardrail enforcement (`CORD_MCP_READ_ONLY`, `CORD_MCP_ALLOWED_GUILDS`, safe mentions, and `ToolError` translation).
- **64-bit Snowflakes**: Always accept and return Discord Snowflake IDs as `str` in MCP tool schemas and JSON payloads so JavaScript/JSON hosts never lose integer precision above `2^53 - 1`.

## Branches, Pull Requests & Changelog Fragments

- Work on feature/fix branches; `main` moves through pull requests.
- Pull requests that change user-visible behavior add a [towncrier](https://towncrier.readthedocs.io/) fragment in `changes/<pr_number>.<kind>.md`, where `<kind>` is one of:
  - `breaking`
  - `deprecation`
  - `feature`
  - `bugfix`
- Pull requests with only internal, CI, or test-only changes can use the `skip-changelog` label.
- Branch rulesets on `main` require `ci-done`, `fragment`, and `codecov/patch`. When adding a new job to `.github/workflows/ci.yml`, add it to `ci-done.needs`.

## Releasing

1. Trigger the **Release** workflow from the GitHub Actions tab with the target `X.Y.Z` version (e.g. `0.2.0`). It runs `nox -s release` to bump `pyproject.toml`, `cord_mcp/__init__.py`, `cord_mcp/discord/_about.py`, and `CHANGELOG.md`, then opens a `release/X.Y.Z` pull request.
2. Merge the release pull request. `release.yml` automatically tags and publishes the GitHub Release `vX.Y.Z` using the matching `CHANGELOG.md` notes, which triggers `publish.yml` to verify the built wheel/sdist and upload to PyPI via OIDC Trusted Publishing.
