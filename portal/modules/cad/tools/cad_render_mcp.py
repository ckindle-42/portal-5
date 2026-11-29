"""
CAD Render MCP Server
Headless rendering + format conversion for the code-CAD lane (TASK_CAD_RENDER_MCP_V1).

Exposes: render_mesh, render_openscad, convert_cad

Backend design (see task file §0): mesh-level rendering via trimesh + an offscreen
rasterizer (pyrender/OSMesa/EGL) with a pure-CPU matplotlib fallback, so a PNG is
always produced even when no GL context initializes in the container. OpenSCAD source
is rendered via the openscad binary in headless --render mode (Manifold backend when
CAD_OPENSCAD_BACKEND=manifold). STEP read is best-effort (build123d/OCP if importable).
The mesh render path (render_mesh) avoids OCP+VTK offscreen; the build123d BREP path
(cad_build/cad_execute/cad_measure/cad_find_holes/cad_render/cad_finalize) runs through
an in-container build123d-mcp engine managed by b123d_bridge.

Artifacts are written to the shared workspace generated/models3d directory.
Start with: python -m portal.modules.cad.tools.cad_render_mcp
"""

import base64
import copy
import logging
import os
import re
import subprocess  # noqa: S404 — openscad invocation is argument-controlled, no shell
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from portal.modules.cad.tools import b123d_bridge
from portal.modules.cad.tools.b123d_emitter import emit_build123d
from portal.modules.cad.tools.capabilities import cad_capabilities, cad_status
from portal.modules.cad.tools.finned_plate import FinnedPlate
from portal.modules.cad.tools.mesh_validator import validate_mesh
from portal.modules.cad.tools.scad_emitter import FN_DEFAULT, EmitError, emit_scad
from portal.platform.data_loader import load_data
from portal.platform.mcp_host.eval_scope import REQUEST_ID, bind_native_context
from portal.platform.mcp_host.owui_files import publish_file
from portal.platform.mcp_host.tool_support import align_native_tools
from portal.platform.mcp_host.workspace import get_generated_dir

logger = logging.getLogger(__name__)

port = int(os.getenv("CAD_RENDER_MCP_PORT", "8926"))
mcp = MCPServer("cad-render")

# mcp.custom_route() has no return annotation upstream — bind the concrete
# decorator type once so routed handlers keep their annotations.
_route: Callable[
    ...,
    Callable[[Callable[..., Awaitable[Response]]], Callable[..., Awaitable[Response]]],
] = mcp.custom_route


async def _publish_url(p: Path) -> str:
    """Publish a rendered artifact through Open WebUI; return its URL (or the error)."""
    pub = await publish_file(p)
    return pub.get("url") or pub.get("error", "publish failed")


# Master switch for the vision review loop. Default OFF (see B6). Per-call `review`
# must ALSO be true for the loop to fire.
REVIEW_LOOP_ENABLED = os.getenv("CAD_RENDER_REVIEW_LOOP", "0") == "1"
REVIEW_MODEL = os.getenv("CAD_RENDER_REVIEW_MODEL", "qwen3-vl:32b")
PIPELINE_URL = os.getenv("PORTAL_PIPELINE_URL", "http://localhost:9099")

MESH_EXTS = {".stl", ".3mf", ".obj", ".ply", ".off", ".glb"}


def _out_dir() -> Path:
    return get_generated_dir("models3d")


def _resolve_input(path_str: str) -> Path:
    """Resolve a caller-supplied filename to an absolute path confined to the workspace.

    Only bare filenames are accepted — no absolute paths, no directory components.
    The resolved path must live under the workspace root (realpath check).
    """
    from portal.platform.mcp_host.workspace import (
        get_uploads_dir,
        get_workspace_root,
        resolve_upload_path,
    )

    # Strip any directory component the caller may have supplied and reject traversal.
    name = Path(path_str).name
    if not name or name != path_str.replace("\\", "/").split("/")[-1]:
        raise ValueError(f"Only bare filenames are accepted, got: {path_str!r}")

    workspace = get_workspace_root().resolve()
    for base in (_out_dir(), get_uploads_dir()):
        cand = (base / name).resolve()
        try:
            cand.relative_to(workspace)
        except ValueError:
            continue
        if cand.is_file():
            return cand
    # OWUI stores uploads as <id>_<name>: the shared resolver matches that form
    # and id-only /api/v1/files/<id>/content URLs the exact-name lookup misses.
    found = resolve_upload_path(path_str)
    if found is not None:
        return found
    # cad_finalize appends a 6-char hex suffix (<stem>_<hex>.<ext>); when a caller
    # asks for <stem>.<ext>, resolve to the most recently generated matching file.
    stem, suffix = Path(name).stem, Path(name).suffix
    if stem and suffix:
        matches = sorted(
            (p for p in _out_dir().glob(f"{stem}_*{suffix}") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for match in matches:
            resolved = match.resolve()
            try:
                resolved.relative_to(workspace)
            except ValueError:
                continue
            return resolved
    raise FileNotFoundError(f"Input not found: {name}")


# ── rendering primitives ────────────────────────────────────────────────────
def _render_mesh_to_png(mesh_path: Path, png_path: Path, resolution: int = 1024) -> str:
    """Render a mesh to PNG. Tries trimesh offscreen (GL) first, falls back to a
    pure-CPU matplotlib triangle render. Returns a short note on which path was used."""
    import trimesh

    scene = cast("trimesh.Scene", trimesh.load(str(mesh_path), force="scene"))
    # Attempt GL offscreen via trimesh.Scene.save_image (uses pyglet/pyrender +
    # whatever PYOPENGL_PLATFORM points at; osmesa/egl in headless containers).
    try:
        png_bytes = scene.save_image(resolution=(resolution, resolution), visible=False)
        if png_bytes:
            png_path.write_bytes(png_bytes)
            return "rendered via trimesh offscreen GL"
    except Exception as e:  # noqa: BLE001 — any GL init failure -> CPU fallback
        logger.warning("trimesh GL render failed (%s); using matplotlib CPU fallback", e)

    # Pure-CPU fallback: matplotlib 3D trisurf. No GL context required.
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import (  # type: ignore[import-untyped]  # mpl_toolkits ships no py.typed
        Poly3DCollection,
    )

    geom = cast("trimesh.Trimesh", trimesh.load(str(mesh_path), force="mesh"))
    fig = plt.figure(figsize=(resolution / 100, resolution / 100), dpi=100)
    ax = fig.add_subplot(111, projection="3d")
    tris = geom.vertices[geom.faces]
    coll = Poly3DCollection(tris, alpha=1.0, edgecolor="none")
    coll.set_facecolor((0.55, 0.65, 0.85))
    ax.add_collection3d(coll)
    b = geom.bounds
    ax.set_xlim(b[0][0], b[1][0])
    ax.set_ylim(b[0][1], b[1][1])
    ax.set_zlim(b[0][2], b[1][2])
    try:
        ax.set_box_aspect(b[1] - b[0])
    except Exception:  # noqa: BLE001 — older mpl lacks set_box_aspect
        pass
    ax.set_axis_off()
    ax.view_init(elev=25, azim=-60)
    fig.savefig(str(png_path), bbox_inches="tight", pad_inches=0)
    plt.close(fig)
    return "rendered via matplotlib CPU fallback (no GL context)"


def _maybe_review(png_path: Path, prompt: str) -> str | None:
    """If the review loop is enabled, send the PNG to the vision model for a short
    geometry critique. Returns the critique text or None. Never raises into the tool."""
    if not REVIEW_LOOP_ENABLED:
        return None
    try:
        import httpx

        b64 = base64.b64encode(png_path.read_bytes()).decode()
        payload = {
            "model": REVIEW_MODEL,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "This is a headless render of a 3D-printed part the user is "
                                "designing: " + prompt + ". In 3-4 sentences, critique the "
                                "geometry for obvious modelling errors, non-manifold hints, "
                                "missing features, or printability red flags. Be concrete."
                            ),
                        },
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                }
            ],
            "stream": False,
        }
        with httpx.Client(timeout=120) as client:
            r = client.post(f"{PIPELINE_URL}/v1/chat/completions", json=payload)
            r.raise_for_status()
            data = r.json()
            content = data["choices"][0]["message"]["content"]
            return cast("str", content)
    except Exception as e:  # noqa: BLE001 — review is best-effort, never fails the render
        logger.warning("Review loop failed (%s); returning render without critique", e)
        return None


# ── HTTP routes (mirror music_mcp conventions) ──────────────────────────────
@_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "cad-render-mcp"})


@_route("/capabilities", methods=["GET"])
async def capabilities_route(request: Request) -> JSONResponse:
    return JSONResponse(cad_status())


TOOLS_MANIFEST = load_data("config/inference", "tools_manifest_cad_render_mcp")


def _b3d_route(tool_name: str) -> None:
    """Register POST /tools/<tool_name> for one build123d bridge tool.

    Always 200: tool-level failure is carried in the result's ok/error fields so a
    model mistake never trips the pipeline's circuit breaker.
    """

    async def endpoint(request: Request) -> JSONResponse:
        body = await request.json()
        result = await b123d_bridge.dispatch(
            tool_name,
            body.get("arguments", {}) or {},
            body.get("request_id"),
            _out_dir(),
            _publish_url,
        )
        return JSONResponse(result)

    _route(f"/tools/{tool_name}", methods=["POST"])(endpoint)


for _name in b123d_bridge.TOOL_NAMES:
    _b3d_route(_name)


@_route("/tools", methods=["GET"])
async def list_tools(request: Request) -> JSONResponse:
    return JSONResponse({"tools": TOOLS_MANIFEST})


# ── POST /tools/<name> — pipeline dispatch endpoints ─────────────────────────


@_route("/tools/render_mesh", methods=["POST"])
async def render_mesh_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    args = body.get("arguments", {})
    result = await render_mesh(
        mesh_path=args.get("mesh_path", ""),
        resolution=int(args.get("resolution", 1024)),
        review=bool(args.get("review", False)),
        prompt=args.get("prompt", ""),
    )
    return JSONResponse(result)


@_route("/tools/render_openscad", methods=["POST"])
async def render_openscad_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    args = body.get("arguments", {})
    result = await render_openscad(
        code=args.get("code", ""),
        resolution=int(args.get("resolution", 1024)),
    )
    return JSONResponse(result)


@_route("/tools/convert_cad", methods=["POST"])
async def convert_cad_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    args = body.get("arguments", {})
    result = await convert_cad(
        input_path=args.get("input_path", ""),
        to_format=args.get("to_format", ""),
    )
    return JSONResponse(result)


# ── tools ───────────────────────────────────────────────────────────────────
@mcp.tool()
async def render_mesh(
    mesh_path: str, resolution: int = 1024, review: bool = False, prompt: str = ""
) -> dict[str, Any]:
    """Render a mesh to PNG (headless) and report bounding-box dimensions."""
    import trimesh

    src = _resolve_input(mesh_path)
    if src.suffix.lower() not in MESH_EXTS:
        return {
            "error": f"Unsupported mesh extension {src.suffix!r}. Supported: {sorted(MESH_EXTS)}"
        }
    out_name = f"render_{uuid.uuid4().hex[:8]}.png"
    out_png = _out_dir() / out_name
    note = _render_mesh_to_png(src, out_png, resolution=resolution)

    geom = cast("trimesh.Trimesh", trimesh.load(str(src), force="mesh"))
    extents = geom.extents
    dims = (
        {"x": float(extents[0]), "y": float(extents[1]), "z": float(extents[2])}
        if extents is not None
        else None
    )
    validation = validate_mesh(src)

    result: dict[str, Any] = {
        "png_path": str(out_png),
        "png_url": await _publish_url(out_png),
        "bounding_box": dims,
        "render_note": note,
        "watertight": bool(getattr(geom, "is_watertight", False)),
        "validation": validation,
        "problems": validation["problems"],
    }
    critique = _maybe_review(out_png, prompt or f"mesh {src.name}") if review else None
    if critique:
        result["review"] = critique
    elif review and not REVIEW_LOOP_ENABLED:
        result["review_note"] = (
            "review requested but CAD_RENDER_REVIEW_LOOP is off (default); artifact emitted without critique"
        )
    return result


def _compile_scad(
    code: str, scad_path: Path, stl_path: Path, timeout: int = 120
) -> tuple[bool, str, bool]:
    """Run openscad --render. Returns (ok, stderr, timed_out)."""
    scad_path.write_text(code)
    openscad = os.getenv("OPENSCAD_BIN", "openscad")
    backend = ["--backend=manifold"] if os.getenv("CAD_OPENSCAD_BACKEND") == "manifold" else []
    cmd = [openscad, *backend, "--render", "-o", str(stl_path), str(scad_path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603
    except FileNotFoundError:
        return False, f"openscad binary not found (set OPENSCAD_BIN). Tried: {openscad}", False
    except subprocess.TimeoutExpired:
        return False, f"openscad render timed out ({timeout}s)", True
    if proc.returncode != 0 or not stl_path.exists():
        return False, proc.stderr, False
    return True, proc.stderr, False


@mcp.tool()
async def render_openscad(code: str, resolution: int = 1024) -> dict[str, Any]:
    """Render OpenSCAD source to PNG.

    Strategy: openscad headless can produce STL without a display; PNG requires GL.
    We export STL first (always works), then feed it through _render_mesh_to_png
    which has a matplotlib CPU fallback — so a PNG is always produced.
    """
    uid = uuid.uuid4().hex[:8]
    scad_path = _out_dir() / f"model_{uid}.scad"
    stl_path = _out_dir() / f"model_{uid}.stl"
    png_name = f"model_{uid}.png"
    png_path = _out_dir() / png_name

    ok, stderr, timed_out = _compile_scad(code, scad_path, stl_path)
    if not ok:
        err = classify_openscad_error(stderr, timed_out=timed_out)
        return {"error": f"openscad failed: {err['raw']}", "error_detail": err}

    note = _render_mesh_to_png(stl_path, png_path, resolution=resolution)
    validation = validate_mesh(stl_path)
    return {
        "png_path": str(png_path),
        "png_url": await _publish_url(png_path),
        "stl_url": await _publish_url(stl_path),
        "scad_path": str(scad_path),
        "stl_path": str(stl_path),
        "render_note": note,
        "validation": validation,
        "problems": validation["problems"],
    }


@mcp.tool()
async def convert_cad(input_path: str, to_format: str) -> dict[str, Any]:
    """Convert a model between mesh formats. STEP read is best-effort."""
    to_format = to_format.lower().lstrip(".")
    if to_format not in {"stl", "3mf", "obj", "ply"}:
        return {"error": f"Unsupported target {to_format!r}. Supported: stl, 3mf, obj, ply"}
    try:
        src = _resolve_input(input_path)
    except (ValueError, FileNotFoundError) as e:
        return {"error": str(e)}

    import trimesh

    if src.suffix.lower() in {".step", ".stp"}:
        if not cad_capabilities()["step_read"]:
            return {
                "error": "STEP read requires build123d/OCP, neither is importable in this "
                "process (cad_capabilities()['step_read'] is False). Export STL from the "
                "sandbox instead, or install the conda-forge OCP layer (see PLATFORM.md)."
            }
        try:
            from build123d import import_step

            shape = import_step(str(src))
            mesh = shape.tessellate(0.1)
            geom = trimesh.Trimesh(vertices=[v.to_tuple() for v in mesh[0]], faces=mesh[1])
        except Exception as e:  # noqa: BLE001
            return {
                "error": f"STEP read requires build123d/OCP and failed: {e}. Export STL from the sandbox instead."
            }
    else:
        geom = cast("trimesh.Trimesh", trimesh.load(str(src), force="mesh"))

    out_name = f"{src.stem}_{uuid.uuid4().hex[:6]}.{to_format}"
    out_path = _out_dir() / out_name
    geom.export(str(out_path))
    return {"output_path": str(out_path), "output_url": await _publish_url(out_path)}


# ── self-correcting feedback loop (TASK_CAD_MODULE_OVERHAUL_V1 Phase 4) ─────


def classify_openscad_error(stderr: str, timed_out: bool = False) -> dict[str, Any]:
    """Categorize openscad stderr into actionable buckets with a fix hint."""
    cats: dict[str, bool] = {
        "syntax_error": bool(re.search(r"syntax error|parse error|expected", stderr, re.I)),
        "undefined_variable": bool(re.search(r"undefined|unknown variable", stderr, re.I)),
        "empty_geometry": bool(
            re.search(r"empty geometry|no geometry|WARNING:.*empty", stderr, re.I)
        ),
        "non_manifold": bool(re.search(r"non.?manifold|self.?intersect", stderr, re.I)),
        "timeout": timed_out,
    }
    active: dict[str, bool] = {k: v for k, v in cats.items() if v}
    return {"raw": (stderr or "")[:800], "categories": active, "suggestion": _suggest_fix(active)}


def _suggest_fix(active: dict[str, bool]) -> str:
    if "timeout" in active:
        return "Render timed out — the CSG tree may be too deep/expensive; simplify or reduce $fn."
    if "undefined_variable" in active:
        return "A dimension references a name not in parameters{}; add it or fix the spelling."
    if "syntax_error" in active:
        return (
            "OpenSCAD syntax error in the emitted/escape-hatch source; check for unbalanced braces."
        )
    if "non_manifold" in active:
        return "Non-manifold geometry — likely a coincident face; nudge overlapping features apart."
    if "empty_geometry" in active:
        return "The CSG tree produced no geometry — check that a difference() didn't remove everything."
    return "Unclassified openscad failure; inspect 'raw' for detail."


def _auto_repair(geometry: dict[str, Any], err: dict[str, Any]) -> dict[str, Any] | None:
    """Deterministic, safe repairs only — never mutates design intent.
    Returns a repaired geometry dict, or None if this error needs the model's judgment."""
    cats = err.get("categories", {})
    if "timeout" in cats:
        repaired = dict(geometry)
        repaired["_fn_override"] = 24  # coarser tessellation, cheaper render
        return repaired
    return None  # syntax/undefined_variable/non_manifold/empty_geometry need model judgment


def _auto_repair_geometry(geometry: dict[str, Any]) -> dict[str, Any] | None:
    repaired = copy.deepcopy(geometry)
    changed = False
    aliases = {
        "hole": "holes",
        "pocket": "pockets",
        "standoff": "standoffs",
        "stand_off": "standoffs",
        "stand_offs": "standoffs",
        "standofs": "standoffs",
        "rib": "ribs",
        "fillet": "fillets",
        "chamfer": "chamfers",
        "hole_pattern": "pattern",
    }
    for alias, canonical in aliases.items():
        if alias in repaired and canonical not in repaired:
            value = repaired.pop(alias)
            repaired[canonical] = (
                value if canonical == "pattern" or isinstance(value, list) else [value]
            )
            changed = True

    features = repaired.get("features")
    if isinstance(features, list):
        normalized: dict[str, list[dict[str, Any]]] = {}
        for feature in features:
            if (
                not isinstance(feature, dict)
                or feature.get("type") not in aliases
                or aliases[feature["type"]] == "pattern"
            ):
                return None
            item = dict(feature)
            kind = aliases[item.pop("type")]
            normalized.setdefault(kind, []).append(item)
        repaired.pop("features")
        for kind, items in normalized.items():
            repaired.setdefault(kind, []).extend(items)
        changed = True
    return repaired if changed else None


def _auto_repair_mesh(geometry: dict[str, Any], mv: dict[str, Any]) -> dict[str, Any] | None:
    """Deterministic repairs for a validated-but-flawed mesh. None => surface to the model."""
    problems = mv.get("problems", [])
    if problems == ["degenerate_faces"] and not geometry.get("_fn_override"):
        # A common degenerate-face cause is too-coarse tessellation on curved
        # features; bumping $fn is a safe, intent-preserving fix.
        repaired = dict(geometry)
        repaired["_fn_override"] = 96
        return repaired
    return None


def _metadata_warnings(
    geometry: dict[str, Any], validation: dict[str, Any]
) -> list[dict[str, Any]]:
    metadata = geometry.get("metadata") or {}
    label = " ".join(str(metadata.get(key, "")) for key in ("part_name", "description")).lower()
    bbox = validation.get("bounding_box") or {}
    dims = [bbox.get(axis) for axis in ("x", "y", "z")]
    if "plate" in label:
        values: list[float] = []
        for value in dims:
            if isinstance(value, (int, float)) and value > 0:
                values.append(float(value))
        if len(values) == 3 and max(values) / min(values) <= 2:
            return [
                {
                    "code": "plate_aspect_ratio",
                    "measured_ratio": max(values) / min(values),
                    "limit_ratio": 2.0,
                    "detail": "metadata calls this a plate, but all three extents are within 2×; verify height is the intended Z thickness",
                }
            ]
    return []


async def _generated_result(
    uid: str,
    attempt: int,
    scad: str,
    scad_path: Path,
    stl_path: Path,
    validation: dict[str, Any],
    retry_log: list[dict[str, Any]],
    resolution: int,
) -> dict[str, Any]:
    png_name = f"gen_{uid}_{attempt}.png"
    png_path = _out_dir() / png_name
    note = _render_mesh_to_png(stl_path, png_path, resolution=resolution)
    return {
        "scad_source": scad,
        "scad_path": str(scad_path),
        "stl_path": str(stl_path),
        "png_path": str(png_path),
        "png_url": await _publish_url(png_path),
        "stl_url": await _publish_url(stl_path),
        "render_note": note,
        "validation": validation,
        "bounding_box": validation["bounding_box"],
        "watertight": validation["watertight"],
        "attempts": attempt + 1,
        "retry_log": retry_log,
    }


@mcp.tool()
async def generate_scad(
    geometry: dict[str, Any], resolution: int = 1024, max_retries: int = 2
) -> dict[str, Any]:
    """Generate a parametric part from a constrained Tier-A/B JSON geometry description.

    One call: validate JSON -> emit SCAD (scad_emitter.py owns all coordinate-frame
    math) -> compile -> validate mesh -> render PNG -> on failure, auto-retry with
    the classified error fed back (Layer 1). If still not printable after
    max_retries, the model should read `validation`/`problems`/`retry_log` and
    issue a corrected call (Layer 2) — see auto-cad's system_prompt_append.
    """
    retry_log: list[dict[str, Any]] = []
    attempt = 0
    fn_override = FN_DEFAULT
    uid = uuid.uuid4().hex[:8]

    while attempt <= max_retries:
        try:
            scad = emit_scad(geometry, fn=fn_override)
        except EmitError as e:
            detail = {
                "category": e.category,
                "message": str(e),
                "suggestion": str(e),
            }
            retry_log.append({"attempt": attempt, "stage": "validation", "error": detail})
            repaired = _auto_repair_geometry(geometry) if e.category == "validation" else None
            if repaired is None or attempt == max_retries:
                return {
                    "error": f"geometry validation failed: {e}",
                    "error_category": e.category,
                    "error_detail": detail,
                    "attempts": attempt + 1,
                    "retry_log": retry_log,
                }
            geometry = repaired
            attempt += 1
            continue

        scad_path = _out_dir() / f"gen_{uid}_{attempt}.scad"
        stl_path = _out_dir() / f"gen_{uid}_{attempt}.stl"
        ok, stderr, timed_out = _compile_scad(scad, scad_path, stl_path)

        if not ok:
            err = classify_openscad_error(stderr, timed_out=timed_out)
            retry_log.append({"attempt": attempt, "stage": "compile", "error": err})
            repaired = _auto_repair(geometry, err)
            if repaired is None or attempt == max_retries:
                return {
                    "error": f"openscad compile failed: {err['raw']}",
                    "error_detail": err,
                    "scad_source": scad,
                    "attempts": attempt + 1,
                    "retry_log": retry_log,
                }
            geometry = repaired
            fn_override = int(repaired.pop("_fn_override", fn_override))
            attempt += 1
            continue

        validation = validate_mesh(stl_path)
        validation["printability"].extend(_metadata_warnings(geometry, validation))
        validation["printable"] = validation["manifold_ok"] and not validation["printability"]
        if validation["problems"]:
            retry_log.append(
                {"attempt": attempt, "stage": "validate", "problems": validation["problems"]}
            )
            repaired = _auto_repair_mesh(geometry, validation)
            if repaired is None or attempt == max_retries:
                return await _generated_result(
                    uid, attempt, scad, scad_path, stl_path, validation, retry_log, resolution
                )
            geometry = repaired
            fn_override = int(repaired.pop("_fn_override", fn_override))
            attempt += 1
            continue

        return await _generated_result(
            uid, attempt, scad, scad_path, stl_path, validation, retry_log, resolution
        )

    # unreachable (loop always returns), but keeps type-checkers happy
    return {
        "error": "retry loop exhausted without a terminal result",
        "attempts": attempt,
        "retry_log": retry_log,
    }


@_route("/tools/generate_scad", methods=["POST"])
async def generate_scad_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    args = body.get("arguments", {})
    result = await generate_scad(
        geometry=args.get("geometry", {}),
        resolution=int(args.get("resolution", 1024)),
        max_retries=int(args.get("max_retries", 2)),
    )
    return JSONResponse(result)


@mcp.tool()
async def generate_part(geometry: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
    """Same JSON IR as generate_scad, built as an exact build123d BREP solid.

    validate -> plan -> emit a build123d script -> cad_build -> cad_finalize
    (STEP + STL + PNG + printability). One CAD session per request (`request_id`).
    Design errors come back in generate_scad's structured error shape so the
    model's correction loop is unchanged; `kernel_gap` means "use cad_build".
    """
    try:
        script = emit_build123d(geometry)
    except EmitError as e:
        detail = {"category": e.category, "message": str(e), "suggestion": str(e)}
        return {
            "error": f"geometry validation failed: {e}",
            "error_category": e.category,
            "error_detail": detail,
        }
    session = b123d_bridge.session_handle(request_id)
    built = await b123d_bridge.cad_build(script, session, _out_dir())
    if not built.get("ok"):
        return {
            **built,
            "error": built.get("error") or f"build did not validate: {built.get('validate')}",
            "script": script,
        }
    final = await b123d_bridge.cad_finalize("part", "part", session, _out_dir(), _publish_url)
    return {
        **final,
        "script": script,
        "validate": built.get("validate"),
        "measure": final.get("measure") or built.get("measure"),
    }


@_route("/tools/generate_part", methods=["POST"])
async def generate_part_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    args = body.get("arguments", {})
    result = await generate_part(args.get("geometry", {}), body.get("request_id"))
    return JSONResponse(result)


async def _native_bridge_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return await b123d_bridge.dispatch(name, arguments, REQUEST_ID.get(), _out_dir(), _publish_url)


@mcp.tool()
async def cad_build(
    code: str = "",
    export: list[str] | None = None,
    basename: str = "part",
    finned_plate: FinnedPlate | None = None,
) -> dict[str, Any]:
    return await _native_bridge_tool(
        "cad_build",
        {
            "code": code,
            "export": export or [],
            "basename": basename,
            "finned_plate": finned_plate.model_dump() if finned_plate is not None else None,
        },
    )


@mcp.tool()
async def cad_execute(code: str) -> dict[str, Any]:
    return await _native_bridge_tool("cad_execute", {"code": code})


@mcp.tool()
async def cad_measure(object_name: str = "") -> dict[str, Any]:
    return await _native_bridge_tool("cad_measure", {"object_name": object_name})


@mcp.tool()
async def cad_find_holes(object_name: str = "") -> dict[str, Any]:
    return await _native_bridge_tool("cad_find_holes", {"object_name": object_name})


@mcp.tool()
async def cad_render(direction: str = "iso", object_name: str = "") -> dict[str, Any]:
    return await _native_bridge_tool(
        "cad_render", {"direction": direction, "object_name": object_name}
    )


@mcp.tool()
async def cad_finalize(basename: str, object_name: str = "") -> dict[str, Any]:
    return await _native_bridge_tool(
        "cad_finalize", {"basename": basename, "object_name": object_name}
    )


bind_native_context(mcp)
align_native_tools(mcp, TOOLS_MANIFEST)

if __name__ == "__main__":
    if not b123d_bridge.start_engine(_out_dir()):
        logger.error(
            "build123d engine failed to start; cad_* tools will return 'engine unreachable'"
        )
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
