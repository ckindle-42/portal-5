"""Regression coverage for the R2 product hunt's index listing view."""

from __future__ import annotations

from portal.modules.security.core.hunt import product_jobs


def test_indexes_view_accepts_generator_rows() -> None:
    rows = (
        {"index": f"index-{letter}", "count": count}
        for letter, count in zip("ab", (10, 20), strict=True)
    )

    page = product_jobs.indexes_view(rows, n=1)

    assert page["indexes"] == [{"index": "index-a", "events": 10}]
    assert page["total_indexes"] == 2
    assert page["indexes_omitted"] == 1
    assert page["next_offset"] == 1
