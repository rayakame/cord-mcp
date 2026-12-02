from __future__ import annotations

import os

# Keep token auto-detection and client fingerprint scraping off the network in tests.
os.environ["CORD_MCP_CLIENT_PROPERTIES_OFFLINE"] = "1"
