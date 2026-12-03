"""Inline earliest= and latest=: every documented form, and where in a search they are live."""

from __future__ import annotations

import pytest

from portal.modules.security.core.investigator import spl_time

NOW = 1_700_000_000.0  # 2023-11-14T22:13:20Z, a Tuesday


@pytest.mark.parametrize(
    ("value", "epoch"),
    [
        ("now", 1_700_000_000.0),
        ("rt", 1_700_000_000.0),
        ("rt-5m", 1_699_999_700.0),
        ("1500000000", 1_500_000_000.0),
        ("-24h", 1_699_913_600.0),
        ("-7d@d", 1_699_315_200.0),
        ("@d", 1_699_920_000.0),
        ("@w0", 1_699_747_200.0),
        ("@mon", 1_698_796_800.0),
        ("@q", 1_696_118_400.0),
        ("@y", 1_672_531_200.0),
        ("-1mon", 1_697_408_000.0),
        ("08/20/2018:10:00:00", 1_534_759_200.0),
        ("08/20/2018:10:00:00:123", 1_534_759_200.123),
        ("08/20/2018", 1_534_723_200.0),
        ("2018-08-20T10:00:00Z", 1_534_759_200.0),
        ("2018-08-20T10:00:00-07:00", 1_534_784_400.0),
        ('"08/20/2018:10:00:00"', 1_534_759_200.0),
    ],
)
def test_every_documented_time_form_is_read(value: str, epoch: float) -> None:
    assert spl_time.parse(value, NOW) == pytest.approx(epoch)


@pytest.mark.parametrize("value", ["", "soon", "q123", "-1", "1/2/3", "2018-13-01"])
def test_a_value_that_is_not_a_time_is_reported_as_unreadable(value: str) -> None:
    assert spl_time.parse(value, NOW) is None


def test_the_live_modifiers_are_removed_and_the_range_is_what_they_asked_for() -> None:
    search, asked = spl_time.split("search index=main earliest=-24h latest=now | stats count", NOW)
    assert "earliest" not in search and "index=main" in search and "| stats count" in search
    assert (asked.earliest, asked.latest) == (1_699_913_600.0, 1_700_000_000.0)
    assert (asked.unreadable, asked.problem) == ((), None)


def test_a_quoted_literal_and_a_field_named_latest_are_not_time_modifiers() -> None:
    literal = 'index=main "earliest=-30d" | stats count'
    assert spl_time.split(literal, NOW) == (literal, spl_time.Range())
    field = "index=main | eval latest=-1d | table latest"
    assert spl_time.split(field, NOW) == (field, spl_time.Range())


def test_a_modifier_is_live_in_tstats_where_and_inside_a_subsearch() -> None:
    tstats = "| tstats count where index=main earliest=1500000000 latest=1500086400 by host"
    search, asked = spl_time.split(tstats, NOW)
    assert (asked.earliest, asked.latest) == (1_500_000_000.0, 1_500_086_400.0)
    assert "earliest" not in search and "where index=main" in search
    subsearch = "index=main [search index=main earliest=1500000000 | head 1] | stats count"
    search, asked = spl_time.split(subsearch, NOW)
    assert asked.earliest == 1_500_000_000.0 and "earliest" not in search


def test_a_value_that_cannot_be_read_is_named_in_the_range() -> None:
    _search, asked = spl_time.split("index=main earliest=soon | stats count", NOW)
    assert asked.unreadable == ("earliest=soon",) and asked.earliest is None


def test_two_modifiers_of_one_name_hold_the_narrower_range() -> None:
    _search, asked = spl_time.split("index=main earliest=-7d earliest=-1d", NOW)
    assert asked.earliest == 1_699_913_600.0


def test_grouped_time_ranges_are_reported_rather_than_half_removed() -> None:
    _search, asked = spl_time.split(
        "| tstats count where index=x (earliest=-5s latest=-4s) OR (earliest=-3s latest=-1s)", NOW
    )
    assert asked.problem is not None and "grouped in parentheses" in asked.problem


def test_the_range_is_held_inside_the_searchable_one_and_the_narrowing_is_named() -> None:
    floor, ceiling = 1_500_000_000.0, 1_500_086_400.0
    inside = spl_time.Range(earliest=1_500_010_000.0, latest=1_500_020_000.0)
    assert inside.clamped(floor, ceiling) == (1_500_010_000.0, 1_500_020_000.0)
    assert inside.narrowing(floor, ceiling) is None
    wide = spl_time.Range(earliest=1_400_000_000.0, latest=NOW)
    assert wide.clamped(floor, ceiling) == (floor, ceiling)
    assert wide.narrowing(floor, ceiling) is not None
    assert "narrowed" in (wide.narrowing(floor, ceiling) or "")
    outside = spl_time.Range(earliest=NOW)
    assert outside.clamped(floor, ceiling) == (ceiling, ceiling)
    assert "outside this estate's events" in (outside.narrowing(floor, ceiling) or "")
