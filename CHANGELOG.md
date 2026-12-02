# Changelog

All notable changes to `cord-mcp` are documented in this file.

<!-- towncrier release notes start -->

## 0.1.0 (2026-12-02)

### Features

- Initial release of `cord-mcp` with a streamlined Discord API v10 core (`cord_mcp.discord`), live Gateway state cache, embedded SQLite WAL + `unicode61` FTS5 BM25 message index (`cord_mcp.store`), incremental/backward multi-page backfill (`cord_mcp.runtime`), and an MCP server exposing **77 tools**, **6 resources**, and **5 prompts** over `stdio`, `streamable-http`, and `sse`.
