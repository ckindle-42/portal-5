"""Portal 5 — Docs MCP Tool Server.

Agent-native retrieval over the repository docs. The knowledge-unit store is
retired; search runs over `docs/` and the generated reference. All answers
RETURN the doc paths they came from (grounded, not hallucinated).

Port: 8931 (configurable via WIKI_MCP_PORT env var)
"""

from __future__ import annotations

import logging
import os
from typing import Any

from mcp.server import MCPServer
from starlette.responses import JSONResponse

from portal.platform.mcp_host.eval_scope import bind_native_context

logger = logging.getLogger(__name__)

# ── MCP Server Setup ─────────────────────────────────────────────────────────
_port = int(os.environ.get("WIKI_MCP_PORT") or os.environ.get("MCP_PORT", "8931"))

mcp = MCPServer(
    "Portal Wiki Tools",
    instructions="Repository docs — search, get_unit, explain. "
    "Every answer cites the doc path. Use for architecture questions, "
    "operator how-tos and design rationale lookup.",
)

# ── Tool Manifest ────────────────────────────────────────────────────────────

# ── HTTP Routes ──────────────────────────────────────────────────────────────


@mcp.custom_route("/health", methods=["GET"])
async def health_check(request):
    return JSONResponse({"status": "ok", "service": "wiki-mcp", "port": _port})


# ── Tool Implementations ─────────────────────────────────────────────────────


@mcp.tool()
def wiki_search(query: str, top_k: int = 10) -> dict[str, Any]:
    """Search the repository docs by keyword.

    Args:
        query: search query (keyword or phrase)
        top_k: max results (default 10)

    Returns:
        dict with matching doc paths and a matching line from each.
    """
    from portal_wiki.mcp import wiki_search as _search

    return _search(query, top_k)


@mcp.tool()
def wiki_get_unit(path: str) -> dict[str, Any]:
    """Read one doc by its repo-relative path.

    Args:
        path: repo-relative doc path (e.g. "docs/HOWTO.md")

    Returns:
        dict with the doc path, title, body and its citation.
    """
    from portal_wiki.mcp import wiki_get_unit as _get

    return _get(path)


@mcp.tool()
def wiki_explain(query: str) -> dict[str, Any]:
    """Explain something by searching the docs and citing what was read.

    Args:
        query: what to explain (e.g. "workspace routing")

    Returns:
        dict with answer text and the doc paths it cites.
    """
    from portal_wiki.mcp import wiki_explain as _explain

    return _explain(query)


# ── Serve ────────────────────────────────────────────────────────────────────

bind_native_context(mcp)

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=_port)
