# Changelog

All notable changes to `cord-mcp` are documented in this file.

<!-- towncrier release notes start -->

## 0.2.0 (2026-12-03)

### Breaking changes

- With `--token-type auto` (the default), `serve` now stops with exit code 2 when Discord rejects the token, instead of starting with every tool failing. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Rate-limited requests now fail after `max_retries` retries instead of retrying forever, and a Cloudflare rate limit pauses all requests until its `Retry-After`. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- `check-token` reports a failure as a one-line message with exit code 2 instead of a traceback. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Library API: `RESTClient` gains `set_token()` and an `omit_allowed_mentions` keyword on `edit_message`, `ShardReadyEvent.application_id` is optional, and DM channel events are no longer dispatched as guild channel events. ([#1](https://github.com/rayakame/cord-mcp/pull/1))

### Features

- `check-token` detects the token type, works with user and bearer tokens, accepts `--db-path`, and reports `token_type` and `user`. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Add `--rate-limit-mode` / `CORD_MCP_RATE_LIMIT_MODE`; by default, user and bearer tokens get conservative request pacing. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Support Discord user tokens and OAuth2 bearer tokens next to bot tokens. Choose the type with `--token-type` / `CORD_MCP_TOKEN_TYPE`; the default `auto` detects it and starts bot tokens exactly as before. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- `get_bot_status` and the `discord://status` resource report the token type and the authenticated account. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Add `CORD_MCP_CLIENT_BUILD_NUMBER`, `CORD_MCP_CLIENT_BROWSER_VERSION`, and `CORD_MCP_CLIENT_PROPERTIES_OFFLINE` to control the browser fingerprint used for user tokens. ([#1](https://github.com/rayakame/cord-mcp/pull/1))

### Bug fixes

- A guild sent with an empty channel, thread, or voice-state list now clears those cached entries instead of keeping stale ones. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- `get_effective_permissions` now reports `is_bot_self: true` when the bot's own ID is passed. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Fix rate-limit handling when a second process uses the same token, for `X-RateLimit-Reset-After: 0`, and for malformed rate-limit headers. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Fix REST requests stalling after another request was cancelled during a rate limit, and the event loop freezing while waiting on one. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Fix leaked connections and background tasks when the Gateway fails, times out, or is cancelled during startup or shutdown. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Requests waiting out a global or Cloudflare rate limit now fail with `RateLimitTooLongError` when the pause is extended past `max_rate_limit`, instead of waiting it out. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Fix spurious "exception in shielded future" errors in the log when Discord drops the Gateway connection. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Fix hangs and errors when the bot is closed during startup, from an event listener, or again after a cancelled close. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Fix TRACE logging resending a request whose response could not be read. ([#1](https://github.com/rayakame/cord-mcp/pull/1))
- Rate-limit errors from tools now say how long Discord asked to wait instead of showing a raw HTTP error. ([#1](https://github.com/rayakame/cord-mcp/pull/1))


## 0.1.0 (2026-12-02)

### Features

- Initial release of `cord-mcp` with a streamlined Discord API v10 core (`cord_mcp.discord`), live Gateway state cache, embedded SQLite WAL + `unicode61` FTS5 BM25 message index (`cord_mcp.store`), incremental/backward multi-page backfill (`cord_mcp.runtime`), and an MCP server exposing **77 tools**, **6 resources**, and **5 prompts** over `stdio`, `streamable-http`, and `sse`.
