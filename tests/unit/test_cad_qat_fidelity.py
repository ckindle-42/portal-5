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
    _cad_inline_link_error,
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

# Captured from results/qat/focused_cad_features_921ef2179/results.jsonl: the
# cad_build receipt URLs and the answer prose with one duplicated-host STL link.
CAPTURED_STEP = (
    "https://chat.intoodeep.systems/api/v1/files/"
    "bbdb69a7-aa35-4351-8e95-18a03c3e27b3/content/part_6d72db.step"
)
CAPTURED_STL = (
    "https://chat.intoodeep.systems/api/v1/files/"
    "20757e93-bc82-4283-8d15-d3c2cc5984dd/content/part_6d72db.stl"
)
CAPTURED_PNG = (
    "https://chat.intoodeep.systems/api/v1/files/"
    "e1dbb469-1b15-4246-8b3d-0b69d3303df5/content/part_6d72db.png"
)
CAPTURED_OBJ = (
    "https://chat.intoodeep.systems/api/v1/files/"
    "0850cb98-998c-47ae-8055-00ec34ce4a6f/content/part_6d72db.obj"
)
CAPTURED_STL_MALFORMED = CAPTURED_STL.replace("chat.intoodeep", "chat.chat.intoodeep")
CAPTURED_OBJ_MALFORMED = CAPTURED_OBJ.replace("chat.intoodeep", "chat.chat.intoodeep")
CAPTURED_RECEIPT = {
    "stage": "delivered",
    "export_count": 3,
    "step_url": CAPTURED_STEP,
    "stl_url": CAPTURED_STL,
    "png_url": CAPTURED_PNG,
}
#: The prose the browser saw; the DOM-appended attachment URL is the correct STL.
CAPTURED_ANSWER = (
    "120 × 80 × 46 mm overall, 36 full-depth fins, 0.8 mm root fillets, four 4.2 mm bores.\n"
    f"STEP File: {CAPTURED_STEP}\n"
    f"STL File: {CAPTURED_STL_MALFORMED}\n"
    f"PNG Render: {CAPTURED_PNG}\n"
    f"OBJ File: {CAPTURED_OBJ}\n"
    "Fillets omitted. Holes absent and missing."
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


def _captured_turn(answer: str) -> UATTurn:
    return UATTurn(
        prompt="p",
        text=answer,
        trace={"spans": [_completed("cad_build", dict(CAPTURED_RECEIPT))]},
        tool_names=(),
        artifact_urls=(CAPTURED_STL,),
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


def test_heatsink_row_fails_on_malformed_inline_stl_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Captured live run 921ef2179: the attachment carried the correct STL URL, so
    # every download worked; the prose still had the duplicated-host inline link.
    # The browser appends DOM link targets to the answer text — include it, as
    # the captured run did, to prove the attachment cannot mask the bad link.
    monkeypatch.setattr("tests.qat.uat_behavioral.validate_png_quality", lambda _: None)
    case = UATCase(
        "heatsink", "Heatsink", "cad", (), "cad_measure_convert", {"heatsink": EXACT_SPEC}
    )
    payloads = {
        "stl": [_stl("cad_heatsink_missing_features.stl.gz")],
        "png": [b"png"],
        "obj": [b"v 0 0 0"],
    }
    text = f"{CAPTURED_ANSWER}\n{CAPTURED_STL}"
    evidence: dict[str, object] = {}
    errors = _grade_cad_measure_convert_case(
        case, [_captured_turn(CAPTURED_ANSWER)], payloads, text, evidence
    )
    assert evidence["cad_inline_links_ok"] is False
    assert any(CAPTURED_STL_MALFORMED in str(error) for error in errors)


def test_heatsink_row_passes_inline_links_when_they_match_published_urls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("tests.qat.uat_behavioral.validate_png_quality", lambda _: None)
    case = UATCase(
        "heatsink", "Heatsink", "cad", (), "cad_measure_convert", {"heatsink": EXACT_SPEC}
    )
    payloads = {
        "stl": [_stl("cad_heatsink_missing_features.stl.gz")],
        "png": [b"png"],
        "obj": [b"v 0 0 0"],
    }
    answer = CAPTURED_ANSWER.replace(CAPTURED_STL_MALFORMED, f"{CAPTURED_STL}.")
    evidence: dict[str, object] = {}
    errors = _grade_cad_measure_convert_case(
        case, [_captured_turn(answer)], payloads, answer, evidence
    )
    assert evidence["cad_inline_links_ok"] is True
    assert not any("inline artifact link" in str(error) for error in errors)


def test_inline_link_check_catches_unknown_id_with_wrong_host() -> None:
    # The trace receipt drops the converted OBJ url, but a garbled host is still
    # detectable against the published host.
    turn = _captured_turn(f"OBJ File: {CAPTURED_OBJ_MALFORMED}\n")
    error = _cad_inline_link_error([turn], f"OBJ File: {CAPTURED_OBJ_MALFORMED}\n")
    assert error is not None and "published host" in error


def test_inline_link_check_ignores_the_tool_result_carry_block() -> None:
    turn = _captured_turn("Answer.\n")
    text = (
        "Answer.\n\n<details><summary>Tool results</summary>\n<ul>\n"
        f"<li><code>cad_build</code> — {{'stl_url': '{CAPTURED_STL_MALFORMED}'}}</li>\n"
        "</ul>\n</details>"
    )
    assert _cad_inline_link_error([turn], text) is None
