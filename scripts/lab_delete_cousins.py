#!/usr/bin/env python3
"""Dry-run or remove the injected corpus cousins and unplanned labelled_corpus items."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import uuid
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

import httpx

INDEX = "portal5_lab"
LABELLED_CORPUS_INDEX = "labelled_corpus"
P5_ITEM_ID = re.compile(r"[0-9a-f]{16}\Z")
SOURCE = "portal5:corpus:cousin:*"
COUNTS_SEARCH = f'| tstats count where index={INDEX} source="{SOURCE}" by source sourcetype host'
RAW_COUNT_SEARCH = f'search index={INDEX} source="{SOURCE}" | stats count'
DELETE_SEARCH = f'search index={INDEX} source="{SOURCE}" | delete'


def _connection() -> tuple[str, str, str]:
    url = os.environ.get("LAB_SPLUNK_URL", "https://10.0.1.30:8089").rstrip("/")
    user = os.environ.get("LAB_SPLUNK_USER", "admin")
    password = os.environ.get("LAB_SPLUNK_PASSWORD", "")
    if not password:
        raise RuntimeError("LAB_SPLUNK_PASSWORD is required")
    return url, user, password


def rest_request(
    method: str, path: str, *, data: Mapping[str, str | list[str]] | None = None
) -> dict[str, Any]:
    url, user, password = _connection()
    response = httpx.request(
        method,
        f"{url}/services/{path.lstrip('/')}",
        auth=(user, password),
        data=data,
        params={"output_mode": "json"},
        verify=False,
        timeout=90.0,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError(f"Splunk returned an unexpected response for {path}")
    return payload


def export_rows(search: str) -> list[dict[str, Any]]:
    url, user, password = _connection()
    response = httpx.post(
        f"{url}/services/search/jobs/export",
        auth=(user, password),
        data={"search": search, "exec_mode": "oneshot", "output_mode": "json"},
        verify=False,
        timeout=180.0,
    )
    response.raise_for_status()
    rows: list[dict[str, Any]] = []
    for line in response.text.splitlines():
        try:
            result = json.loads(line).get("result")
        except (ValueError, AttributeError):
            continue
        if isinstance(result, dict):
            rows.append(result)
    return rows


def _count(search: str) -> int:
    rows = export_rows(search)
    return int(rows[-1].get("count", 0)) if rows else 0


def cousin_inventory() -> dict[str, Any]:
    rows = export_rows(COUNTS_SEARCH)
    counts: list[dict[str, Any]] = [
        {
            "source": str(row.get("source", "")),
            "sourcetype": str(row.get("sourcetype", "")),
            "host": str(row.get("host", "")),
            "count": int(row.get("count", 0)),
        }
        for row in rows
    ]
    raw_count = _count(RAW_COUNT_SEARCH)
    tstats_count = sum(row["count"] for row in counts)
    return {
        "index": INDEX,
        "source_pattern": SOURCE,
        "raw_count": raw_count,
        "tstats_count": tstats_count,
        "reconciled": raw_count == tstats_count,
        "by_source_sourcetype_host": counts,
    }


def _entry_content(payload: Mapping[str, Any]) -> dict[str, Any]:
    entries = payload.get("entry", [])
    if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict):
        raise RuntimeError("Splunk returned no account or role entry")
    content = entries[0].get("content", {})
    return content if isinstance(content, dict) else {}


def _role_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return sorted({part.strip() for part in value.split(",") if part.strip()})
    if isinstance(value, list):
        return sorted({str(part).strip() for part in value if str(part).strip()})
    return []


def account_roles(username: str = "admin") -> dict[str, list[str]]:
    content = _entry_content(rest_request("GET", f"authentication/users/{quote(username)}"))
    return {
        "roles": _role_list(content.get("roles")),
        "imported_roles": _role_list(content.get("imported_roles")),
    }


# Splunk ships a `can_delete` role. An admin who lacks the capability cannot put it on a new
# role ("doesn't have permissions to assign capability=can_delete", lab 2026-10-29), so the BOTS
# procedure grants the built-in role temporarily; a temp role is the fallback when it is absent.
BUILTIN_DELETE_ROLE = "can_delete"


def role_exists(role: str) -> bool:
    try:
        rest_request("GET", f"authorization/roles/{quote(role)}")
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return False
        raise
    return True


def create_delete_role() -> str:
    name = f"p5_temp_delete_{uuid.uuid4().hex[:12]}"
    rest_request(
        "POST",
        "authorization/roles",
        data={"name": name, "capabilities": "can_delete"},
    )
    return name


def add_imported_role(username: str, role: str) -> None:
    # Splunk's user endpoint takes the role list as repeated `roles` values; it 400s on
    # `imported_roles` (lab 2026-10-29). Send the account's current roles plus the grant.
    current = account_roles(username)
    rest_request(
        "POST",
        f"authentication/users/{quote(username)}",
        data={"roles": sorted(set(current["roles"]) | {role})},
    )


def remove_imported_role(username: str, role: str) -> None:
    current = account_roles(username)
    rest_request(
        "POST",
        f"authentication/users/{quote(username)}",
        data={"roles": [value for value in current["roles"] if value != role]},
    )


def delete_role(role: str) -> None:
    rest_request("DELETE", f"authorization/roles/{quote(role)}")


def _assert_admin_only(initial_roles: dict[str, list[str]]) -> None:
    if initial_roles["roles"] != ["admin"] or initial_roles["imported_roles"]:
        raise RuntimeError(
            "refusing deletion because the admin account does not have admin-only roles"
        )


def _delete_search(
    search: str, username: str, initial_roles: dict[str, list[str]]
) -> dict[str, list[str]]:
    role: str | None = None
    created = False
    try:
        if role_exists(BUILTIN_DELETE_ROLE):
            role = BUILTIN_DELETE_ROLE
        else:
            role = create_delete_role()
            created = True
        add_imported_role(username, role)
        export_rows(search)
    finally:
        if role is not None:
            try:
                remove_imported_role(username, role)
            finally:
                if created:
                    delete_role(role)
    final_roles = account_roles(username)
    if final_roles != initial_roles:
        raise RuntimeError("admin account roles were not restored after deletion")
    return final_roles


def delete_cousins(username: str = "admin") -> dict[str, Any]:
    before = cousin_inventory()
    if not before["reconciled"]:
        raise RuntimeError("tstats and raw cousin counts do not reconcile")
    initial_roles = account_roles(username)
    _assert_admin_only(initial_roles)
    if before["raw_count"] == 0:
        return {
            "before": before,
            "after": before,
            "roles_before": initial_roles,
            "roles_after": initial_roles,
        }

    final_roles = _delete_search(DELETE_SEARCH, username, initial_roles)
    after = cousin_inventory()
    if after["raw_count"] != 0 or after["tstats_count"] != 0:
        raise RuntimeError("cousin events remain after deletion")
    return {
        "before": before,
        "after": after,
        "roles_before": initial_roles,
        "roles_after": final_roles,
    }


def _p5_item_counts() -> dict[str, int]:
    rows = export_rows(f"| tstats count where index={LABELLED_CORPUS_INDEX} by p5_item")
    counts: dict[str, int] = {}
    for row in rows:
        item_id = str(row.get("p5_item", ""))
        if not item_id:
            continue
        if not P5_ITEM_ID.fullmatch(item_id):
            raise RuntimeError(f"labelled_corpus item id is not a p5_item id: {item_id!r}")
        counts[item_id] = int(row.get("count", 0))
    return counts


def delete_unplanned_p5_items(
    expected_item_ids: set[str], username: str = "admin"
) -> dict[str, Any]:
    if not expected_item_ids:
        raise ValueError("plan contains no p5_item ids")
    invalid = [item_id for item_id in expected_item_ids if not P5_ITEM_ID.fullmatch(item_id)]
    if invalid:
        raise ValueError("plan contains invalid p5_item ids")
    actual = _p5_item_counts()
    extras = sorted(set(actual) - expected_item_ids)
    if not extras:
        return {
            "index": LABELLED_CORPUS_INDEX,
            "deleted_item_ids": [],
            "deleted_events": 0,
            "remaining_unplanned_item_ids": [],
        }
    roles_before = account_roles(username)
    _assert_admin_only(roles_before)
    predicates = " OR ".join(f'p5_item="{item_id}"' for item_id in extras)
    _delete_search(
        f"search index={LABELLED_CORPUS_INDEX} ({predicates}) | delete", username, roles_before
    )
    remaining = sorted(set(_p5_item_counts()) - expected_item_ids)
    if remaining:
        raise RuntimeError("unplanned p5 items remain after deletion")
    return {
        "index": LABELLED_CORPUS_INDEX,
        "deleted_item_ids": extras,
        "deleted_events": sum(actual[item_id] for item_id in extras),
        "remaining_unplanned_item_ids": remaining,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--delete", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        result = {"mode": "DRY-RUN", "inventory": cousin_inventory(), "roles": account_roles()}
    else:
        result = {"mode": "DELETED", **delete_cousins()}
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
