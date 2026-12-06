"""OCR scanned pages from Open WebUI PDF uploads."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

import fitz  # type: ignore[import-untyped]
from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.platform.mcp_host.workspace import get_uploads_dir, resolve_upload_path

logger = logging.getLogger(__name__)
mcp = MCPServer("ocr")
_TESSERACT = os.environ.get("TESSERACT_BIN", "tesseract")
_LANGS = os.environ.get("OCR_TESSERACT_LANGS", "eng")
_MAX_PAGES = 50
_MAX_OUTPUT_CHARS = 40000
_MAX_PAGE_CHARS = 8000
_MAX_RUN_SECONDS = 180
_TEXT_LAYER_THRESHOLD = 20
_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route


@_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    binary = shutil.which(_TESSERACT)
    return JSONResponse(
        {
            "status": "ok" if binary else "degraded",
            "service": "portal-ocr",
            "tesseract": binary,
            "languages": _LANGS,
        }
    )


def _resolve_pdf(file_id: str) -> Path | None:
    path = resolve_upload_path(file_id)
    if path is None:
        return None
    resolved = path.resolve()
    uploads = get_uploads_dir().resolve()
    if uploads not in resolved.parents or resolved.suffix.lower() != ".pdf":
        return None
    return resolved


def _ocr_page(page: fitz.Page, timeout: float) -> str:
    pixmap = page.get_pixmap(dpi=200, alpha=False)
    result = subprocess.run(
        [_TESSERACT, "stdin", "stdout", "-l", _LANGS, "--psm", "6"],
        input=pixmap.tobytes("png"),
        capture_output=True,
        timeout=timeout,
        check=True,
    )
    return cast(bytes, result.stdout).decode("utf-8", errors="replace").strip()


@mcp.tool()
def ocr_pdf(file_id: str, max_pages: int = 25) -> dict[str, Any]:
    """Extract text from an uploaded PDF, OCR'ing pages without a text layer."""
    try:
        path = _resolve_pdf(file_id)
    except OSError:
        path = None
    if path is None:
        return {"success": False, "error": "PDF upload not found for that file ID."}
    if not shutil.which(_TESSERACT):
        return {"success": False, "error": "Tesseract is unavailable in the OCR service."}

    try:
        with fitz.open(path) as document:
            page_count = len(document)
            limit = min(max(1, max_pages), _MAX_PAGES)
            deadline = time.monotonic() + _MAX_RUN_SECONDS
            pages: list[str] = []
            ocr_pages = 0
            for index in range(min(page_count, limit)):
                if time.monotonic() >= deadline:
                    break
                page = document.load_page(index)
                text = (page.get_text("text") or "").strip()
                if len(text) < _TEXT_LAYER_THRESHOLD:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    text = _ocr_page(page, min(30, remaining))
                    ocr_pages += 1
                    label = "OCR"
                else:
                    label = "text"
                pages.append(f"--- Page {index + 1} ({label}) ---\n{text[:_MAX_PAGE_CHARS]}")
            output = "\n\n".join(pages)
            processed = len(pages)
            truncated = processed < page_count or len(output) > _MAX_OUTPUT_CHARS
            if processed < min(page_count, limit):
                truncated = True
            return {
                "success": True,
                "file_name": path.name,
                "page_count": page_count,
                "pages_processed": processed,
                "ocr_pages": ocr_pages,
                "truncated": truncated,
                "text": output[:_MAX_OUTPUT_CHARS],
            }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "OCR exceeded a page or run time limit."}
    except Exception as exc:  # noqa: BLE001
        logger.exception("OCR failed for uploaded PDF %s", path.name)
        return {"success": False, "error": f"Could not read PDF: {exc}"}


if __name__ == "__main__":
    mcp.run(
        transport="streamable-http",
        host="0.0.0.0",
        port=int(os.environ.get("OCR_MCP_PORT", "8940")),
    )
