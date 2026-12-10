"""Portal 5 — Diagram Tools MCP (:8951, host-native): Mermaid to SVG/PNG, offline."""

from __future__ import annotations

import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.platform.mcp_host import eval_scope
from portal.platform.mcp_host.build_info import build_info
from portal.platform.mcp_host.delivery import category_output_dir
from portal.platform.mcp_host.eval_scope import bind_native_context
from portal.platform.mcp_host.owui_files import publish_file_sync
from portal.platform.mcp_host.workspace import get_workspace_root

# PlantUML is withheld: plantuml.jar is GPL-3.0, not the MIT licence the trial catalog recorded.

logger = logging.getLogger(__name__)

_port = int(os.environ.get("DIAGRAM_MCP_PORT") or os.environ.get("MCP_PORT", "8951"))
mcp = MCPServer(
    "diagram",
    instructions="Render and syntax-check Mermaid diagrams to SVG/PNG, locally, "
    "into the workspace's generated/images directory.",
)

# custom_route() is untyped upstream; bind the concrete type so the handlers keep their annotations.
_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route

_PINNED_CLI = "@mermaid-js/mermaid-cli@12.2.0"
_FORMATS = frozenset({"png", "svg"})
_THEMES = frozenset(
    {
        "base",
        "dark",
        "default",
        "forest",
        "neutral",
        "neo",
        "neo-dark",
        "redux",
        "redux-dark",
        "redux-color",
        "redux-dark-color",
    }
)
_CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)
_HOST_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
_MAX_SOURCE_CHARS = int(os.getenv("DIAGRAM_MAX_SOURCE_CHARS", "200000"))  # effort budget
_TIMEOUT_S = float(os.getenv("DIAGRAM_RENDER_TIMEOUT_S", "120"))

_RENDER_DESC = (
    "Render a Mermaid diagram to a PNG or SVG file in generated/images and publish it. "
    "source: Mermaid definition, e.g. 'flowchart TD\\n  A[Start] --> B[End]'. "
    "output_format: png (default) or svg. theme: base, dark, default, forest, neutral, neo, "
    "neo-dark, redux, redux-dark, redux-color or redux-dark-color. background: a CSS colour, "
    "e.g. white or #0b1220. scale: PNG scale factor 0.1-4.0 (ignored for SVG). title: filename "
    "base, default 'diagram'. diagram_type: only 'mermaid'. Returns success, filename, "
    "download_url or publish_error, format and bytes."
)
_VALIDATE_DESC = (
    "Check Mermaid syntax by rendering it to a throwaway SVG; nothing is kept or published. "
    "source: the definition to check. diagram_type: only 'mermaid'. Returns success (the check "
    "ran), valid (the diagram parsed) and, when invalid, the renderer's parse error."
)


def _install_hint() -> str:
    return (
        "Mermaid renderer not installed. Run ./launch.sh install-diagram "
        f"(npm install --prefix ~/.portal5/diagram {_PINNED_CLI}; it uses the system Chrome)."
    )


def _cli() -> list[str] | None:
    """The renderer command, or None when nothing usable is installed."""
    configured = os.getenv("MERMAID_CLI", "").strip()
    if configured:
        return shlex.split(configured)
    home = Path(os.getenv("DIAGRAM_HOME", Path.home() / ".portal5" / "diagram"))
    installed = home / "node_modules" / ".bin" / "mmdc"
    if installed.is_file() and os.access(installed, os.X_OK):
        return [str(installed)]
    # never fall back to npx: a render must not depend on the npm registry at call time
    found = shutil.which("mmdc")
    return [found] if found else None


def _chrome() -> str | None:
    """The browser the renderer drives: env override, then the usual macOS locations."""
    configured = os.getenv("PUPPETEER_EXECUTABLE_PATH", "").strip()
    if configured:
        return configured
    for candidate in _CHROME_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    return None


def _env(chrome: str | None) -> dict[str, str]:
    env = dict(os.environ)
    env["PATH"] = f"{_HOST_PATH}:{env.get('PATH', '')}"
    if chrome:
        env["PUPPETEER_EXECUTABLE_PATH"] = chrome
    return env


def _puppeteer_config(directory: str, chrome: str) -> Path:
    """Puppeteer config: host Chrome, no sandbox, and DNS resolution disabled."""
    path = Path(directory) / "puppeteer.json"
    path.write_text(
        json.dumps(
            {
                "executablePath": chrome,
                "args": ["--no-sandbox", "--host-resolver-rules=MAP * ~NOTFOUND"],
            }
        ),
        encoding="utf-8",
    )
    return path


def _clean_source(source: str) -> str:
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source is empty; pass a Mermaid diagram definition")
    if len(source) > _MAX_SOURCE_CHARS:
        raise ValueError(f"source is {len(source)} chars; the limit is {_MAX_SOURCE_CHARS}")
    return source.replace("\x00", "")


def _tail(text: str, limit: int = 1200) -> str:
    text = (text or "").strip()
    return text[-limit:] if len(text) > limit else text


_STACK_FRAME = re.compile(r"^\s+at\s|^(?:Parser|Parse|Graph|Diagram)\.\w+\s*\(")


def _detail(text: str, limit: int = 900) -> str:
    """The renderer's own error message, without the JS stack frames under it."""
    lines = (text or "").splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.strip().lower().startswith("error")), None
    )
    if start is None:
        return _tail(text, limit)
    kept: list[str] = []
    for line in lines[start:]:
        if kept and _STACK_FRAME.match(line):
            break
        kept.append(line.rstrip())
        if sum(len(part) + 1 for part in kept) > limit:
            break
    return "\n".join(kept).strip()


def _render(
    source: str,
    output_path: Path,
    *,
    output_format: str,
    theme: str,
    background: str,
    scale: float,
) -> dict[str, Any]:
    """Run one render. Returns {} on success, a structured error otherwise."""
    cli = _cli()
    if cli is None:
        return {
            "success": False,
            "error": "Mermaid renderer not installed",
            "hint": _install_hint(),
        }
    chrome = _chrome()
    if chrome is None:
        return {
            "success": False,
            "error": "No Chrome/Chromium found for the headless renderer",
            "hint": "Install Google Chrome, or set PUPPETEER_EXECUTABLE_PATH to a browser binary.",
        }
    with tempfile.TemporaryDirectory(prefix="portal-diagram-") as tmp:
        source_path = Path(tmp) / "diagram.mmd"
        source_path.write_text(source if source.endswith("\n") else source + "\n", encoding="utf-8")
        cmd = [
            *cli,
            "-i",
            str(source_path),
            "-o",
            str(output_path),
            "-b",
            background,
            "-t",
            theme,
        ]
        if output_format == "png":
            cmd += ["-s", f"{scale:g}"]
        cmd += ["-p", str(_puppeteer_config(tmp, chrome))]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=_TIMEOUT_S, env=_env(chrome)
            )
        except FileNotFoundError as e:
            return {
                "success": False,
                "error": f"renderer not executable: {e}",
                "hint": _install_hint(),
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "error": f"renderer timed out after {_TIMEOUT_S:g}s"}
    if proc.returncode != 0:
        detail = _detail(proc.stderr) or _detail(proc.stdout) or "no renderer output"
        return {"success": False, "error": f"render failed: {detail}"}
    if not output_path.is_file() or output_path.stat().st_size == 0:
        return {"success": False, "error": "renderer reported success but wrote no output"}
    return {}


def _published(output_path: Path, noun: str) -> dict[str, Any]:
    """Publish through Open WebUI, or write a WFE receipt when the call is run-scoped."""
    scope = eval_scope.EVAL_SCOPE.get()
    if scope:
        rec = eval_scope.receipt(get_workspace_root(), scope, noun, output_path)
        return {
            "success": True,
            "filename": output_path.name,
            "receipt": rec,
            "message": f"{noun} created: {output_path.name}",
        }
    pub = publish_file_sync(output_path)
    if "error" in pub:
        # the file exists; a failing publish must not read as a failed render (N-22)
        return {
            "success": True,
            "published": False,
            "filename": output_path.name,
            "publish_error": pub["error"],
            "message": f"{noun} created at {output_path.name}, but publishing to Open WebUI failed: {pub['error']}",
        }
    return {
        "success": True,
        "filename": pub["filename"],
        "download_url": pub["url"],
        "message": f"{noun} created: {pub['filename']}. [Download]({pub['url']})",
    }


def _slug(title: str | None) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", title or "diagram").strip("-")
    return slug[:60] or "diagram"


def _out_dir() -> Path:
    scope = eval_scope.EVAL_SCOPE.get()
    if scope:
        out = eval_scope.run_root(get_workspace_root(), scope) / "out"
        out.mkdir(parents=True, exist_ok=True)
        return out
    return category_output_dir("images")


_VALID_BACKGROUND = re.compile(r"^[A-Za-z0-9#(),.% -]{1,32}$")


def _check_common(source: str, diagram_type: str) -> dict[str, Any]:
    if diagram_type.strip().lower() != "mermaid":
        return {
            "success": False,
            "error": (
                f"diagram_type {diagram_type!r} is not supported; this server renders Mermaid only. "
                "PlantUML is withheld: plantuml.jar is GPL-3.0, not the MIT licence the catalog "
                "recorded, so it needs an explicit licence decision."
            ),
        }
    try:
        _clean_source(source)
    except ValueError as e:
        return {"success": False, "error": str(e)}
    return {}


@mcp.tool(description=_RENDER_DESC)
def render_diagram(
    source: str,
    output_format: str = "png",
    theme: str = "default",
    background: str = "white",
    scale: float = 1.0,
    title: str | None = None,
    diagram_type: str = "mermaid",
) -> dict[str, Any]:
    """Render a Mermaid diagram to a PNG or SVG file and publish it."""
    if bad := _check_common(source, diagram_type):
        return bad
    output_format = output_format.strip().lower()
    if output_format not in _FORMATS:
        return {"success": False, "error": f"output_format must be one of {sorted(_FORMATS)}"}
    theme = theme.strip().lower()
    if theme not in _THEMES:
        return {"success": False, "error": f"theme must be one of {sorted(_THEMES)}"}
    if not _VALID_BACKGROUND.match(background):
        return {"success": False, "error": f"background {background!r} is not a plain CSS colour"}
    try:
        scale = float(scale)
    except (TypeError, ValueError):
        return {"success": False, "error": "scale must be a number between 0.1 and 4.0"}
    if not 0.1 <= scale <= 4.0:
        return {"success": False, "error": "scale must be between 0.1 and 4.0"}

    output_path = _out_dir() / (
        f"{_slug(title)}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.{output_format}"
    )
    started = time.perf_counter()
    failure = _render(
        source,
        output_path,
        output_format=output_format,
        theme=theme,
        background=background,
        scale=scale,
    )
    if failure:
        return failure
    result = _published(output_path, "diagram")
    result.update(
        {
            "format": output_format,
            "bytes": output_path.stat().st_size,
            "duration_ms": round((time.perf_counter() - started) * 1000),
        }
    )
    return result


@mcp.tool(description=_VALIDATE_DESC)
def validate_diagram(source: str, diagram_type: str = "mermaid") -> dict[str, Any]:
    """Check Mermaid syntax with a throwaway render; nothing is kept or published."""
    if bad := _check_common(source, diagram_type):
        return bad
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="portal-diagram-check-") as tmp:
        failure = _render(
            source,
            Path(tmp) / "check.svg",
            output_format="svg",
            theme="default",
            background="white",
            scale=1.0,
        )
    elapsed = round((time.perf_counter() - started) * 1000)
    if failure:
        if "render failed" in str(failure.get("error", "")):
            return {
                "success": True,
                "valid": False,
                "diagram_type": "mermaid",
                "error": failure["error"],
                "duration_ms": elapsed,
            }
        return failure
    return {
        "success": True,
        "valid": True,
        "diagram_type": "mermaid",
        "duration_ms": elapsed,
    }


@_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "diagram-mcp", **build_info()})


@_route("/ready", methods=["GET"])
async def ready(request: Request) -> JSONResponse:
    cli = _cli()
    chrome = _chrome()
    return JSONResponse(
        {
            "port": _port,
            "renderer": cli[-1] if cli else None,
            "renderer_installed": cli is not None,
            "chrome": chrome,
            "formats": sorted(_FORMATS),
            "timeout_s": _TIMEOUT_S,
        }
    )


bind_native_context(mcp)

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=_port)
