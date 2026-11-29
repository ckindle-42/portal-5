"""The chained cad_build delivery (one call: build → validate → measure →
finalize/export → convert) and the build-only behaviour it must preserve.

Engine responses are faked at ``b123d_bridge.engine_call`` — the seam the
bridge itself owns; conversion uses the real trimesh library.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import pytest

from portal.modules.cad.tools import b123d_bridge

CODE = "from build123d import *\npart = Box(60, 40, 5, align=(Align.MIN, Align.MIN, Align.MIN))\nshow(part, 'part')"
SUPPORTED = ["step", "stl", "png", "obj", "3mf", "ply"]


def _res(text: str = "ok", images: list[bytes] | None = None) -> dict[str, Any]:
    return {"is_error": False, "texts": [text], "images": images or []}


def _engine(out_dir: Path, calls: list[str], *, finalize_validate_fails: bool = False):
    """Fake build123d-mcp: build steps pass; the finalize export writes real files."""

    async def fake_engine_call(name: str, arguments: dict[str, Any], session: str, client=None):
        calls.append(name)
        if name == "reset":
            return _res()
        if name == "execute":
            return _res("built")
        if name == "measure":
            return _res('PASS\n{"volume": 12000, "bbox": [60, 40, 5]}')
        if name == "validate":
            if finalize_validate_fails and "object_name" in arguments:
                return _res("FAIL\n{}")
            return _res("PASS\n{}")
        if name == "export":
            stem = Path(str(arguments["filename"]))
            stem.with_suffix(".step").write_text("ISO-10303-21;\n")
            _write_stl(Path(str(stem) + ".stl"))
            return _res("exported")
        if name == "analyze_printability":
            return _res("printable")
        if name == "script":
            Path(arguments["save_to"]).write_text(CODE)
            return _res("saved")
        if name == "render_view":
            return _res("rendered", images=[bytes(struct.pack("<3I", 8, 0x0A, 0))])
        if name in ("last_error", "repair_hints"):
            return _res("fix the script")
        return _res()

    return fake_engine_call


def _write_stl(path: Path) -> None:
    """One-triangle binary STL so the real trimesh conversion step has input."""
    tri = (0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    path.write_bytes(struct.pack("<80sI12fH", b"", 1, *tri, 0))


async def _publish(published: list[str], p: Path) -> str:
    published.append(p.name)
    return f"/api/v1/files/f/content/{p.name}"


def _dispatch(out_dir: Path, published: list[str], calls: list[str], args: dict[str, Any]):
    return b123d_bridge.dispatch(
        "cad_build", args, "req-1", out_dir, lambda p: _publish(published, p)
    )


@pytest.mark.anyio
async def test_build_only_request_stays_build_validate_measure(monkeypatch, tmp_path) -> None:
    calls: list[str] = []
    monkeypatch.setattr(b123d_bridge, "engine_call", _engine(tmp_path, calls))
    published: list[str] = []
    res = await _dispatch(tmp_path, published, calls, {"code": CODE})
    assert res["ok"] is True and res["delivered"] is False
    assert calls == ["reset", "execute", "measure", "validate"]
    assert published == []
    assert "cad_finalize" in res["next"] and "build-only" in res["next"]


@pytest.mark.anyio
async def test_empty_export_list_is_build_only(monkeypatch, tmp_path) -> None:
    calls: list[str] = []
    monkeypatch.setattr(b123d_bridge, "engine_call", _engine(tmp_path, calls))
    res = await _dispatch(tmp_path, [], calls, {"code": CODE, "export": []})
    assert res["ok"] is True and res["delivered"] is False
    assert calls == ["reset", "execute", "measure", "validate"]


@pytest.mark.anyio
async def test_export_chains_finalize_and_converts(monkeypatch, tmp_path) -> None:
    pytest.importorskip("trimesh")  # CAD extra: present in the cad image, not in CI
    calls: list[str] = []
    monkeypatch.setattr(b123d_bridge, "engine_call", _engine(tmp_path, calls))
    published: list[str] = []
    res = await _dispatch(
        tmp_path, published, calls, {"code": CODE, "export": ["step", "stl", "png", "obj"]}
    )
    assert res["ok"] is True and res["delivered"] is True and res["stage"] == "delivered"
    assert res["measure"] and "12000" in json.dumps(res["measure"])
    for key in ("step_url", "stl_url", "png_url", "script_url"):
        assert key in res
    assert res["converted"]["obj"].startswith("/api/v1/files/")
    assert Path(res["converted"]["obj"]).name in published
    assert res["export"] == ["step", "stl", "png", "obj"]
    assert "do not call cad_build again" in res["next"].lower()
    assert calls.count("export") == 1 and "analyze_printability" in calls
    obj_name = Path(res["converted"]["obj"]).name
    assert (tmp_path / obj_name).exists()


@pytest.mark.anyio
async def test_string_export_is_normalized(monkeypatch, tmp_path) -> None:
    pytest.importorskip("trimesh")  # CAD extra: present in the cad image, not in CI
    calls: list[str] = []
    monkeypatch.setattr(b123d_bridge, "engine_call", _engine(tmp_path, calls))
    published: list[str] = []
    res = await _dispatch(tmp_path, published, calls, {"code": CODE, "export": "obj"})
    assert res["ok"] is True and res["delivered"] is True
    assert "obj" in res["converted"]


@pytest.mark.anyio
async def test_unknown_format_fails_before_any_engine_call(monkeypatch, tmp_path) -> None:
    calls: list[str] = []
    monkeypatch.setattr(b123d_bridge, "engine_call", _engine(tmp_path, calls))
    res = await _dispatch(tmp_path, [], calls, {"code": CODE, "export": ["xlsx"]})
    assert res["ok"] is False and res["stage"] == "export"
    assert "xlsx" in res["error"] and "ply" in res["error"]
    assert calls == []


@pytest.mark.anyio
async def test_build_failure_stops_before_finalize(monkeypatch, tmp_path) -> None:
    calls: list[str] = []

    async def execute_fails(name, arguments, session, client=None):
        calls.append(name)
        if name == "execute":
            return {
                "is_error": False,
                "texts": ["Error: ValueError: No depth provided"],
                "images": [],
            }
        if name in ("last_error", "repair_hints"):
            return _res("Hole requires depth=")
        return _res()

    monkeypatch.setattr(b123d_bridge, "engine_call", execute_fails)
    res = await _dispatch(tmp_path, [], calls, {"code": CODE, "export": ["stl", "png"]})
    assert res["ok"] is False and res["stage"] == "execute"
    assert "depth=" in res["repair_hints"]
    assert "export" not in calls


@pytest.mark.anyio
async def test_finalize_failure_keeps_build_measure(monkeypatch, tmp_path) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        b123d_bridge, "engine_call", _engine(tmp_path, calls, finalize_validate_fails=True)
    )
    res = await _dispatch(tmp_path, [], calls, {"code": CODE, "export": ["stl", "png"]})
    assert res["ok"] is False
    assert res["stage"] == "validate"
    assert "12000" in json.dumps(res.get("measure"))
    assert res.get("repair_hints")


@pytest.mark.anyio
async def test_conversion_failure_reports_step_with_delivered_urls(monkeypatch, tmp_path) -> None:
    pytest.importorskip("trimesh")  # CAD extra: present in the cad image, not in CI
    calls: list[str] = []
    monkeypatch.setattr(b123d_bridge, "engine_call", _engine(tmp_path, calls))

    def broken_load(*_a: Any, **_k: Any):
        raise RuntimeError("tessellation exploded")

    import trimesh

    monkeypatch.setattr(trimesh, "load", broken_load)
    res = await _dispatch(tmp_path, [], calls, {"code": CODE, "export": ["stl", "obj"]})
    assert res["ok"] is False and res["stage"] == "convert"
    assert "obj" in res["error"]
    assert res["stl_url"] and res["step_url"]


def test_manifest_offers_export_and_the_chain_timeout_budget() -> None:
    """The offered schema must carry export/basename, and the MCP budget must cover
    the chain: build (reset+execute ≤ CAD_B3D_EXEC_TIMEOUT_S=120s + measure/validate)
    + finalize (validate+export+printability+measure+script+render) + conversions —
    900s is the 3× headroom over that worst case, capped by portal.yaml's 1800s max."""
    manifest = json.loads(
        (
            Path(__file__).parents[2] / "config/inference/tools_manifest_cad_render_mcp.json"
        ).read_text()
    )
    build = next(t for t in manifest if t["name"] == "cad_build")
    props = build["parameters"]["properties"]
    assert props["export"]["type"] == "array"
    assert set(props["export"]["items"]["enum"]) == set(SUPPORTED)
    assert "basename" in props
    assert build["timeout_s"] == 900
