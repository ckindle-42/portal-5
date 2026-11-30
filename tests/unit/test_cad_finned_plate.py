"""A finned-plate build must apply both the root fillets and all four hole cutters."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import jsonschema
import pytest
from pydantic import ValidationError

from portal.modules.cad.tools import b123d_bridge, cad_render_mcp
from portal.modules.cad.tools.finned_plate import FinnedPlate

PART = FinnedPlate(
    width=120,
    depth=80,
    base_thickness=6,
    fin_count=36,
    fin_thickness=1.6,
    fin_height=40,
    root_radius=0.8,
    corner_holes={"diameter": 4.2, "inset": 6},
)
# Explicit "no feature" decisions: sharp roots and no corner bores.
ABSENCE = FinnedPlate.model_validate(
    {
        **PART.model_dump(),
        "root_radius": 0,
        "corner_holes": None,
    }
)


def _manifest_build_parameters() -> dict[str, Any]:
    manifest = Path(__file__).parents[2] / "config/inference/tools_manifest_cad_render_mcp.json"
    return next(t for t in json.loads(manifest.read_text()) if t["name"] == "cad_build")[
        "parameters"
    ]


def test_parametric_input_matches_pipeline_schema() -> None:
    args = {"finned_plate": PART.model_dump(), "export": ["stl", "obj", "png"]}
    jsonschema.validate(args, _manifest_build_parameters())
    assert b123d_bridge.align_contract_error(PART.script()) is None


def test_manifest_requires_an_export_decision_only_for_finned_plate() -> None:
    schema = _manifest_build_parameters()
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"finned_plate": PART.model_dump()}, schema)
    jsonschema.validate({"finned_plate": PART.model_dump(), "export": []}, schema)
    jsonschema.validate({"finned_plate": PART.model_dump(), "export": ["stl", "obj"]}, schema)
    # Legacy code-only callers keep the optional-export contract.
    jsonschema.validate({"code": "part = 1"}, schema)
    jsonschema.validate({"code": "part = 1", "export": []}, schema)


def test_manifest_requires_explicit_root_radius_and_corner_holes() -> None:
    schema = _manifest_build_parameters()
    plate = PART.model_dump()
    for dropped in ("root_radius", "corner_holes"):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(
                {"finned_plate": {k: v for k, v in plate.items() if k != dropped}},
                schema,
            )
    jsonschema.validate({"finned_plate": ABSENCE.model_dump(), "export": []}, schema)


def test_model_rejects_an_omitted_feature_decision() -> None:
    plate = PART.model_dump()
    for dropped in ("root_radius", "corner_holes"):
        with pytest.raises(ValidationError) as exc_info:
            FinnedPlate.model_validate({k: v for k, v in plate.items() if k != dropped})
        assert exc_info.value.errors()[0]["type"] == "missing"
    decided = FinnedPlate.model_validate({**plate, "root_radius": 0, "corner_holes": None})
    assert decided.model_dump()["root_radius"] == 0
    assert decided.model_dump()["corner_holes"] is None


def test_model_geometry_contains_36_fins_72_roots_and_four_bores() -> None:
    kernel = pytest.importorskip("build123d")
    shown = []
    exec(PART.script(), {"show": lambda part, _: shown.append(part)})  # noqa: S102
    (part,) = shown
    assert part.is_valid and len(part.solids()) == 1
    assert tuple(part.bounding_box().size) == pytest.approx((120, 80, 46))

    cylinders = part.faces().filter_by(kernel.GeomType.CYLINDER)
    assert Counter(round(face.radius, 6) for face in cylinders) == {0.8: 72, 2.1: 4}
    top_faces = (
        part.faces().filter_by(kernel.Axis.Z).filter_by_position(kernel.Axis.Z, 45.999, 46.001)
    )
    assert len(top_faces) == 36
    assert all(face.area == pytest.approx(1.6 * 80) for face in top_faces)
    for x in (6, 114):
        for y in (6, 74):
            for z in (0.1, 3, 5.9):
                assert not part.is_inside((x, y, z))
            assert part.is_inside((x, y + 2.2, 3))


def test_explicit_absence_builds_a_sharp_plate_without_bores() -> None:
    kernel = pytest.importorskip("build123d")
    shown = []
    exec(ABSENCE.script(), {"show": lambda part, _: shown.append(part)})  # noqa: S102
    (part,) = shown
    assert part.is_valid and len(part.solids()) == 1
    assert tuple(part.bounding_box().size) == pytest.approx((120, 80, 46))
    assert not part.faces().filter_by(kernel.GeomType.CYLINDER)
    assert part.is_inside((6, 6, 3))  # solid corner: no bores were requested


@pytest.mark.asyncio
async def test_dispatch_passes_profile_to_same_delivery_chain(monkeypatch, tmp_path) -> None:
    deliver = AsyncMock(return_value={"ok": True, "stage": "delivered"})
    monkeypatch.setattr(b123d_bridge, "cad_build_deliver", deliver)
    result = await b123d_bridge.dispatch(
        "cad_build",
        {"finned_plate": PART.model_dump(), "export": ["stl", "obj", "png"]},
        "req-1",
        tmp_path,
        AsyncMock(),
    )
    assert result["stage"] == "delivered"
    assert result["finned_plate"] == PART.model_dump()
    assert result["applied_features"] == {
        "fin_count": 36,
        "root_radius": 0.8,
        "root_fillet_edge_count": 72,
        "corner_holes": {"diameter": 4.2, "inset": 6},
        "corner_hole_count": 4,
    }
    assert result["hole_depth"] == 6
    assert deliver.await_args.args[:2] == (PART.script(), ["stl", "obj", "png"])


@pytest.mark.asyncio
async def test_missing_feature_decision_is_an_actionable_repair(monkeypatch, tmp_path) -> None:
    build = AsyncMock()
    deliver = AsyncMock()
    monkeypatch.setattr(b123d_bridge, "cad_build", build)
    monkeypatch.setattr(b123d_bridge, "cad_build_deliver", deliver)
    omitted = {k: v for k, v in PART.model_dump().items() if k != "corner_holes"}
    result = await b123d_bridge.dispatch(
        "cad_build",
        {"finned_plate": omitted, "export": ["stl", "png"]},
        "req-1",
        tmp_path,
        AsyncMock(),
    )
    assert result["ok"] is False and result["stage"] == "input"
    assert "corner_holes" in result["repair_hints"] and "null" in result["repair_hints"]
    build.assert_not_awaited()
    deliver.assert_not_awaited()


@pytest.mark.asyncio
async def test_applied_features_report_explicit_absence(monkeypatch, tmp_path) -> None:
    build = AsyncMock(return_value={"ok": True, "stage": "validated", "delivered": False})
    monkeypatch.setattr(b123d_bridge, "cad_build", build)
    result = await b123d_bridge.dispatch(
        "cad_build",
        {"finned_plate": ABSENCE.model_dump(), "export": []},
        "req-1",
        tmp_path,
        AsyncMock(),
    )
    assert result["ok"] is True
    assert result["applied_features"] == {
        "fin_count": 36,
        "root_radius": 0,
        "root_fillet_edge_count": 0,
        "corner_holes": None,
        "corner_hole_count": 0,
    }
    assert "hole_depth" not in result
    build.assert_awaited_once()


@pytest.mark.asyncio
async def test_dispatch_blocks_incompatible_dimensions_before_engine(monkeypatch, tmp_path) -> None:
    deliver = AsyncMock()
    monkeypatch.setattr(b123d_bridge, "cad_build_deliver", deliver)
    invalid = {**PART.model_dump(), "root_radius": 1}
    result = await b123d_bridge.dispatch(
        "cad_build", {"finned_plate": invalid, "export": ["stl"]}, "req-1", tmp_path, AsyncMock()
    )
    assert result["stage"] == "input"
    assert "adjacent fin centers" in result["error"]
    deliver.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_export_decision_is_an_actionable_repair(monkeypatch, tmp_path) -> None:
    build = AsyncMock()
    deliver = AsyncMock()
    monkeypatch.setattr(b123d_bridge, "cad_build", build)
    monkeypatch.setattr(b123d_bridge, "cad_build_deliver", deliver)
    result = await b123d_bridge.dispatch(
        "cad_build", {"finned_plate": PART.model_dump()}, "req-1", tmp_path, AsyncMock()
    )
    assert result["ok"] is False and result["stage"] == "input"
    assert "export" in result["error"] and "build-only" in result["error"]
    assert result["repair_hints"] == result["error"]
    build.assert_not_awaited()
    deliver.assert_not_awaited()


@pytest.mark.asyncio
async def test_empty_export_is_an_explicit_build_only_decision(monkeypatch, tmp_path) -> None:
    build = AsyncMock(return_value={"ok": True, "stage": "validated", "delivered": False})
    deliver = AsyncMock()
    monkeypatch.setattr(b123d_bridge, "cad_build", build)
    monkeypatch.setattr(b123d_bridge, "cad_build_deliver", deliver)
    result = await b123d_bridge.dispatch(
        "cad_build",
        {"finned_plate": PART.model_dump(), "export": []},
        "req-1",
        tmp_path,
        AsyncMock(),
    )
    assert result["ok"] is True and result["delivered"] is False
    assert result["finned_plate"] == PART.model_dump()
    assert result["hole_depth"] == 6
    build.assert_awaited_once()
    deliver.assert_not_awaited()


@pytest.mark.asyncio
async def test_mcp_tool_forwards_the_export_decision_unchanged(monkeypatch, tmp_path) -> None:
    forwarded: list[Any] = []

    async def fake_dispatch(name, args, request_id, out_dir, publish):
        forwarded.append(args["export"])
        return {"ok": True}

    monkeypatch.setattr(b123d_bridge, "dispatch", fake_dispatch)
    monkeypatch.setattr(cad_render_mcp, "_out_dir", lambda: tmp_path)
    await cad_render_mcp.cad_build(finned_plate=PART)
    await cad_render_mcp.cad_build(finned_plate=PART, export=[])
    await cad_render_mcp.cad_build(finned_plate=PART, export=["stl", "obj"])
    assert forwarded == [None, [], ["stl", "obj"]]
