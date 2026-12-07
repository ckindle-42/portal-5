"""Research module hooks for retrieval."""

from __future__ import annotations

from typing import Any

from portal.platform.plugins import module_code_present


def document_reader() -> Any | None:
    if not module_code_present("portal.modules.research.tools.rag_mcp"):
        return None
    from portal.modules.research.tools import rag_mcp

    return rag_mcp
