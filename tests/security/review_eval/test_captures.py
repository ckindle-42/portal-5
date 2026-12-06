"""Recorded capture certification uses source-shaped event times.

The known-answer self-test tests were removed with the scenario catalog
(dictionary-driven hunt retired 2026-12-03): the validator fails closed with
no declared ground truth, so no fixture can produce a passing certification.
"""

from __future__ import annotations

from datetime import UTC, datetime

from portal.modules.security.core.review_eval.captures import (
    event_time,
)


def test_event_time_reads_record_prefixes_but_not_dates_inside_payloads() -> None:
    expected = datetime(2026, 10, 9, 12, 30, 0, tzinfo=UTC).timestamp()
    assert event_time("2026-10-09T12:30:00Z client request") == expected
    assert event_time("request body includes 2026-10-09T12:30:00Z") is None


def test_linux_syslog_prefix_uses_the_recorded_interval_to_resolve_the_year() -> None:
    start = datetime(2026, 1, 2, 2, 59, 0, tzinfo=UTC).timestamp()
    end = datetime(2026, 1, 2, 3, 1, 0, tzinfo=UTC).timestamp()
    expected = datetime(2026, 1, 2, 3, 0, 0, tzinfo=UTC).timestamp()
    assert (
        event_time(
            "Jan  2 03:00:00 host daemon: event", source="linux:syslog", interval=(start, end)
        )
        == expected
    )
    assert (
        event_time("Jan  2 03:00:00 host daemon: event", source="web:access", interval=(start, end))
        is None
    )
