"""Regression coverage for the CAD delivery chain and heatsink geometry gate."""

from __future__ import annotations

import gzip
from dataclasses import replace
from pathlib import Path

import pytest

from tests.qat.cad_geometry import Heatsink, heatsink_mesh_deviations
from tests.qat.uat_behavioral import (
    UATCase,
    UATTurn,
    _cad_chain_error,
    _cad_disclosure_error,
    _grade_cad_measure_convert_case,
    _stl_vertices,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
EXACT_SPEC = Heatsink((120.0, 80.0, 6.0), 36, 1.6, 40.0, 0.8, 4.2, 6.0)
# Smaller OCP-exported solid with independently checked cylindrical faces and
# straight fins. Using three fins keeps the positive regression fixture small.
REFERENCE_SPEC = replace(EXACT_SPEC, base=(28.0, 22.0, 6.0), fins=3)
CONTRADICTORY_ANSWER = (
    "120 × 80 × 46 mm. All requested features were successfully implemented. "
    "The fillets were not implemented."
)


def _stl(name: str) -> bytes:
    return gzip.decompress((FIXTURES / name).read_bytes())


def _turn(spans: list[dict[str, object]]) -> UATTurn:
    return UATTurn(
        prompt="p",
        text="t",
        trace={"spans": spans},
        tool_names=(),
        artifact_urls=(),
    )


def _completed(tool: str, receipt: dict[str, object]) -> dict[str, object]:
    return {
        "name": "tool.completed",
        "tool": tool,
        "outcome": "ok",
        "success": True,
        "receipt": receipt,
    }


def test_chain_accepts_one_cad_build_export_delivery() -> None:
    turns = [_turn([_completed("cad_build", {"stage": "delivered", "export_count": 3})])]
    assert _cad_chain_error(turns) is None


def test_chain_rejects_duplicate_export_deliveries() -> None:
    receipt = {"stage": "delivered", "export_count": 3}
    turns = [_turn([_completed("cad_build", receipt), _completed("cad_build", receipt)])]
    assert _cad_chain_error(turns) == "expected one cad_build export delivery, found 2"


def test_chain_rejects_separate_finalize_delivery() -> None:
    turns = [
        _turn([_completed("cad_build", {"stage": "validated"})]),
        _turn([_completed("cad_finalize", {"stage": "finalized"})]),
    ]
    error = _cad_chain_error(turns)
    assert error is not None and "cad_finalize" in error


def test_chain_rejects_convert_cad_delivery() -> None:
    turns = [_turn([_completed("convert_cad", {"stage": "finalized"})])]
    error = _cad_chain_error(turns)
    assert error is not None and "convert_cad" in error


def test_chain_rejects_build_only_cad_build() -> None:
    turns = [_turn([_completed("cad_build", {"stage": "validated"})])]
    error = _cad_chain_error(turns)
    assert error is not None and "export" in error


def test_captured_stl_rejects_missing_holes_and_fillets() -> None:
    # Captured browser run on adfcb766f. The accompanying CAD source declared
    # the cutters without subtracting them, which fooled the old source check.
    vertices = _stl_vertices(_stl("cad_heatsink_missing_features.stl.gz"))
    deviations = heatsink_mesh_deviations(vertices, EXACT_SPEC)
    assert {feature for feature, _ in deviations} == {"hole", "fillet"}
    assert "claimed complete delivery" in (
        _cad_disclosure_error(deviations, CONTRADICTORY_ANSWER) or ""
    )
    assert "did not disclose" in (
        _cad_disclosure_error(deviations, "Delivered STEP and STL.") or ""
    )
    assert _cad_disclosure_error(deviations, "Fillets omitted. Mounting holes are missing.") is None


def test_heatsink_reference_mesh_passes() -> None:
    vertices = _stl_vertices(_stl("cad_heatsink_reference.stl.gz"))
    assert heatsink_mesh_deviations(vertices, REFERENCE_SPEC) == []


@pytest.mark.parametrize(
    ("spec", "feature"),
    [
        (replace(REFERENCE_SPEC, hole_inset=5.5), "hole"),
        (replace(REFERENCE_SPEC, hole_diameter=5.0), "hole"),
        (replace(REFERENCE_SPEC, fins=4), "fin"),
        (replace(REFERENCE_SPEC, fin_width=2.0), "fin"),
        (replace(REFERENCE_SPEC, fillet=1.2), "fillet"),
        (replace(REFERENCE_SPEC, base=(28.0, 22.0, 7.0), fin_height=39.0), "hole"),
    ],
)
def test_heatsink_mesh_reports_geometry_mismatch(spec: Heatsink, feature: str) -> None:
    vertices = _stl_vertices(_stl("cad_heatsink_reference.stl.gz"))
    deviations = heatsink_mesh_deviations(vertices, spec)
    assert feature in {name for name, _ in deviations}


def test_heatsink_row_rejects_honestly_disclosed_partial_geometry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("tests.qat.uat_behavioral.validate_png_quality", lambda _: None)
    case = UATCase(
        "heatsink", "Heatsink", "cad", (), "cad_measure_convert", {"heatsink": EXACT_SPEC}
    )
    turn = _turn([_completed("cad_build", {"stage": "delivered", "export_count": 3})])
    payloads = {
        "stl": [_stl("cad_heatsink_missing_features.stl.gz")],
        "png": [b"png"],
        "obj": [b"v 0 0 0"],
    }
    evidence: dict[str, object] = {}
    errors = _grade_cad_measure_convert_case(
        case,
        [turn],
        payloads,
        "120 × 80 × 46 mm. Fillets omitted. Holes absent and missing.",
        evidence,
    )
    assert evidence["cad_chain_ok"] is True
    assert evidence["cad_disclosure_ok"] is True
    assert evidence["cad_geometry_ok"] is False
    assert len(errors) == 2
