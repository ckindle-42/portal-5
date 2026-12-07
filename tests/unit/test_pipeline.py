"""Alias-expiry contract for the shipped portal.yaml."""

from __future__ import annotations

from datetime import date

from portal.platform.inference.config import load_portal_config


def test_workspace_aliases_have_not_passed_their_removal_date() -> None:
    expired = {
        alias_id: alias.remove_after.isoformat()
        for alias_id, alias in load_portal_config().aliases.items()
        if alias.remove_after < date.today()
    }
    assert not expired, f"Expired workspace aliases: {expired}"
