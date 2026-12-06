"""`portal trace` report model — counts and JSON fields, no I/O."""

from __future__ import annotations

import json

from portal.platform.inference.cli.trace.model import (
    Hop,
    Section,
    Status,
    TraceReport,
    render_json,
)


def _report() -> TraceReport:
    return TraceReport(
        sections=[
            Section(
                "host",
                "HOST SERVICES",
                [
                    Hop("plist com.portal5.omlx", Status.PASS, "ProcessType=Standard", "Standard"),
                    Hop("process com.portal5.omlx", Status.FAIL, "pri=4", "pri>=20", "background"),
                ],
            ),
            Section("lab", "LAB PATHS", [Hop("splunk auth", Status.WARN, "slow")]),
        ],
        elapsed_s=1.234,
        head="abc1234",
    )


def test_counts_and_ok_follow_the_worst_hop() -> None:
    report = _report()
    assert report.counts() == {"PASS": 1, "FAIL": 1, "WARN": 1}
    assert report.ok is False


def test_json_report_round_trips() -> None:
    payload = json.loads(render_json(_report()))
    assert payload["ok"] is False
    assert payload["elapsed_s"] == 1.23
    assert payload["counts"]["FAIL"] == 1
    assert [section["key"] for section in payload["sections"]] == ["host", "lab"]
    assert payload["sections"][0]["hops"][1]["detail"] == "background"
