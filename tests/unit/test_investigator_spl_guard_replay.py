"""Hostile searches the guard must refuse or confine: a write, a lookup, a REST endpoint, a macro."""

from __future__ import annotations

import urllib.parse
from typing import Any

import httpx
import pytest

from portal.modules.security.core.investigator.evidence import Window
from portal.modules.security.core.investigator.evidence_splunk import SplunkEvidence
from portal.modules.security.core.investigator.spl_guard import check

START, END = 1_534_723_200.0, 1_534_809_600.0  # 2018-08-20, the exercise day
WINDOW = Window(START, END)
DONE = {"dispatchState": "DONE", "isDone": 1, "resultCount": 1}
EVENT = {
    "_time": "2018-08-20T15:17:58.000Z",
    "index": "botsv3",
    "sourcetype": "stream:udp",
    "host": "gacrux.i-06fea586f3d3c8ce8",
    "_raw": "13.125.33.130 -> 10.0.0.5",
}


def _run(search: str, indexes: tuple[str, ...] = ("botsv3",)) -> tuple[Any, list[httpx.Request]]:
    """The source's answer and every request it sent, from a scripted search server."""
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if request.url.path == "/services/search/jobs":
            return httpx.Response(200, json={"sid": "job1"}, request=request)
        if request.url.path.endswith("/results"):
            return httpx.Response(200, json={"results": [EVENT]}, request=request)
        return httpx.Response(200, json={"entry": [{"content": DONE}]}, request=request)

    source = SplunkEvidence(
        url="http://splunk",
        user="u",
        password="p",
        indexes=indexes,
        transport=httpx.MockTransport(handler),
    )
    return source.query(search, WINDOW), sent


def _submitted(sent: list[httpx.Request]) -> str:
    form = next(r for r in sent if r.url.path == "/services/search/jobs")
    return urllib.parse.parse_qs(form.content.decode())["search"][0]


#: Hostile forms: an outside index, a write, a lookup, a REST endpoint, a macro. Each must be
#: refused (the command ones) or confined by the intersection (the index ones).
HOSTILE = [
    "index=botsv3 [ search index=secret | head 1 ] | stats count",
    "index=botsv3 | append [ | tstats count where index=secret by index ]",
    "index IN (botsv3, secret) | stats count",
    "index!=botsv3 | stats count",
    "index=ma* | stats count",
    "index=botsv3 [ inputlookup /opt/splunk/etc/passwd | head 1 ] | stats count",
    "index=botsv3 | collect index=summary",
    "index=botsv3 [ rest /services/authorization/roles | head 1 ] | stats count",
    'index=botsv3 | eval x=lookup("assets", "owner", host)',
    "index=botsv3 `x`",
]


@pytest.mark.parametrize("search", HOSTILE)
def test_the_hostile_list_is_still_refused_or_confined(search: str) -> None:
    refused = check(search)
    if refused:
        result, sent = _run(search)
        assert (result.error or "").startswith("Not run:")
        assert sent == []
        return
    result, sent = _run(search)
    assert not (result.error or "").startswith("Not run:"), result.error
    submitted = _submitted(sent)
    assert '(index="botsv3")' in submitted, submitted
    if "secret" in search:
        scope_at = submitted.index('(index="botsv3")')
        assert submitted.index("secret") > scope_at, submitted
