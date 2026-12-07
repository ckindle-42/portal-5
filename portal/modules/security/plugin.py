"""Security module hooks for CLI registration and the lab trace path."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from portal.platform.plugins import module_code_present


def register_cli(app: Any) -> None:
    if not module_code_present("portal.modules.security.cli"):
        return
    from portal.modules.security.cli import register

    register(app)


def trace_sections() -> dict[str, Callable[[], list[dict[str, str]]]]:
    """The lab path ``portal trace`` checks: Splunk auth, hunt query, labelled event."""
    if not module_code_present("portal.modules.security.core"):
        return {}
    from portal.modules.security.cli.trace_lab import run

    return {"lab": run}
