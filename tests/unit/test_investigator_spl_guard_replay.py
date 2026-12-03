"""Searches the model really wrote in the BOTS v3 exercise, replayed through the guard and the scope.

The corpus is the public BOTS v3 hunt transcripts used by the investigator lane; the searches are
copied verbatim (hostnames and addresses as the exercise has them). No network: a scripted search
server records what was submitted.
"""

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

#: 69 varied searches the model wrote: base search, tstats with and without a pipe, `index=*`,
#: a top-level `OR`, `metadata`, `spath path=files[]`, a field index, and inline time ranges.
REAL = [
    'search index=botsv3 sourcetype=stream:udp host=gacrux.i-06fea586f3d3c8ce8 earliest="2018-08-20T15:10:00Z" latest="2018-08-20T15:30:00Z" | head 8',
    'search index=botsv3 sourcetype=cloud-init-output host=gacrux.i-06fea586f3d3c8ce8 "frothly_html_memcached" | head 3',
    'search index=botsv3 sourcetype=syslog host=splunkhwf.froth.ly earliest="08/20/2018:09:00:00" latest="08/20/2018:12:00:00" "45.77.53.176" | head 6',
    'search index=botsv3 sourcetype=xmlwineventlog host=ABUNGST-L earliest="08/20/2018:10:55:00" latest="08/20/2018:11:15:00" "EventID>1<" | head 4',
    'search index=botsv3 sourcetype=xmlwineventlog host=ABUNGST-L "powershell.exe" earliest="08/20/2018:10:55:00" latest="08/20/2018:11:15:00" | rex "<Data Name=\'CommandLine\'>(?<cmd>[^<]+)</Data>" | head 6',
    'search index=botsv3 sourcetype=stream:smtp host=matar "All your datas" | head 2',
    'search index=botsv3 sourcetype=ms:o365:management host=ip-172-31-36-235 "AnonymousLinkUsed" | eval ip=json_extract(_raw,"ClientIP") | table _time UserId ip | head 10',
    "search index=botsv3 sourcetype=aws:cloudwatch:guardduty | head 2",
    'search index=botsv3 "45.77.53.176" "8088" | head 5',
    '| tstats count min(_time) max(_time) by host, sourcetype earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | sort -count -1',
    'search index=* earliest="2018-08-20T00:00:00Z" latest="2018-08-21T00:00:00Z" | stats count by host, sourcetype | sort -count -1 | head 60',
    'search earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | stats count by host, sourcetype | sort -count -1 | head 80',
    "| metadata type=sources index=*",
    "| metadata type=sources",
    "index=* | head 5",
    "index=* host IN (gacrux.i-06fea586f3d3c8ce8, gacrux.i-09cbc261e84259b54, gacrux.i-0cc93bade2b3cba63, hoth, gacrux.i-0920036c8ca91e501, mars.i-08e52f8b5a034012d) | stats count by host, sourcetype | sort -count -1 | head 60",
    'index=* host=gacrux.i-06fea586f3d3c8ce8 sourcetype=stream:udp | search "6HOUL" | stats count by dest_ip, dest_port | sort -count -1',
    'index=* host=gacrux.i-06fea586f3d3c8ce8 (sourcetype=openPorts OR sourcetype=netstat OR sourcetype="Unix:ListeningPorts") | search 11211 | head 10',
    "| tstats count min(_time) as first max(_time) as last by index sourcetype | sort -count",
    'index=* host=bstoll-l OR host=abungst-l OR host=btun-l OR host=fyodor-l OR host=mkraeus-l OR host=jwortos-l OR host=pcerf-l earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | stats count by host | sort -count',
    'index=* (host=BSTOLL-L OR host=ABUNGST-L OR host=BTUN-L OR host=FYODOR-L OR host=MKRAEUS-L OR host=JWORTOS-L OR host=PCERF-L) earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | stats count by host sourcetype | sort host, sourcetype',
    'index=* sourcetype=WinHostMon host=BSTOLL-L earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | rex field=_raw "Type=(?<wtype>[^\\n]+)" | stats count by wtype | sort -count',
    'index=* host=FYODOR-L earliest="08/19/2018:00:00:00" latest="08/21/2018:00:00:00" | where match(_raw, "unziped|lsof|iexeplorer|showcase") | stats count by sourcetype | sort -count',
    'index=* (host=matar OR sourcetype=ms:o365:reporting:messagetrace) earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | sort -_time | head 30 | table _time host sourcetype _raw',
    'index=* sourcetype=wineventlog:microsoft-windows-powershell/operational earliest="08/19/2018:00:00:00" latest="08/21/2018:00:00:00" | table _time host _raw | head 30',
    '| tstats count where index=* earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" by index, sourcetype',
    '| tstats count where index=* host=serverless earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" by sourcetype',
    'search index=botsv3 host=splunk.froth.ly sourcetype=aws:cloudtrail earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | stats count by eventSource, eventName | sort - count',
    'search index=botsv3 host=splunk.froth.ly sourcetype=aws:elb:accesslogs earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | rex field=_raw "\\"GET (?<uri>[^\\"]+)\\"" | stats count by uri | sort - count | head 40',
    'search index=botsv3 host=serverless sourcetype=aws:rds:audit earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | rex field=_raw ",(?<user>[^,]+),(?<host>[^,]+),(?<port>[^,]+),(?<sid>[^,]+),(?<db>[^,]+),(?<action>[^,]+),(?<proto>[^,]+),\'(?<query>.+)\',(?<rows>[^,]+)" | stats count by user | sort - count | head 30',
    'search index=botsv3 host=splunk.froth.ly sourcetype=aws:s3:accesslogs earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | stats count by 4 | sort - count | head 20',
    'search index=botsv3 host=splunk.froth.ly sourcetype=aws:s3:accesslogs earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | search PUT | head 15',
    '| tstats count where index=* host="ip-172-16-0-109.ec2.internal" OR host="matar" OR host="sepm" earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" by host, sourcetype',
    '| tstats min(_time) as first, max(_time) as last where index=* host="sepm" earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00"',
    'search index=* host="sepm" earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | head 5',
    '| tstats count where index=* sourcetype="wineventlog:security" earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" by host, sourcetype',
    'search index=* host="matar" sourcetype="stream:smtp" earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | head 15',
    "sourcetype=cisco:asa | stats count by host, sourcetype | sort -count",
    "sourcetype=code42:user OR sourcetype=code42:api OR sourcetype=code42:computer OR sourcetype=code42:security OR sourcetype=code42:org | stats count by sourcetype, host",
    'earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | stats count by sourcetype',
    'index=* earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" (sourcetype=cisco:asa OR sourcetype=ms:o365:management OR sourcetype=code42:user OR sourcetype=code42:api OR sourcetype=code42:computer OR sourcetype=code42:security OR sourcetype=code42:org OR sourcetype=stream:dns OR sourcetype=stream:http) | stats count by sourcetype, host',
    'index=* sourcetype=code42:security earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | spath path=files[] | stats count by fileName, fileEventType, deviceGuid, processName',
    'index=* sourcetype=code42:security earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | spath path=files | stats count by fileName, fileEventType, deviceGuid, processName',
    'index=* sourcetype=code42:security earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | rex field=_raw "\\"eventType\\":\\s*\\"(?<eventType>[^\\"]+)\\"" | rex field=_raw "\\"fileName\\":\\s*\\"(?<fileName>[^\\"]+)\\"" | rex field=_raw "\\"fileEventType\\":\\s*\\"(?<fileEventType>[^\\"]+)\\"" | rex field=_raw "\\"deviceGuid\\":\\s*\\"(?<deviceGuid>[^\\"]+)\\"" | rex field=_raw "\\"processName\\":\\s*\\"(?<processName>[^\\"]+)\\"" | rex field=_raw "\\"processOwner\\":\\s*\\"(?<processOwner>[^\\"]+)\\"" | rex field=_raw "\\"deviceRemoteAddress\\":\\s*\\"(?<deviceRemoteAddress>[^\\"]+)\\"" | stats count by eventType, fileName, fileEventType, deviceGuid, processName, processOwner, deviceRemoteAddress | sort count',
    'index=* sourcetype=ms:o365:management host=ip-172-31-36-235 earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" (Operation="Set-Mailbox" OR Operation="New-TransportRule" OR Operation="SharingSet" OR Operation="SharingInheritanceBroken" OR Operation="AnonymousLinkCreated" OR Operation="AnonymousLinkUsed" OR Operation="Add-RecipientPermission" OR Operation="Add-MailboxPermission" OR Operation="SiteCollectionAdminAdded" OR Operation="SiteCollectionAdminRemoved" OR Operation="Update-RoleGroupMember" OR Operation="Add-DistributionGroupMember" OR Operation="AddedToGroup") | table _time, Operation, UserId, ClientIP, ActorIpAddress, ObjectId, ResultStatus',
    'host IN ("ip-172-16-0-127","ip-172-16-0-13","ip-172-16-0-145","ip-172-16-0-178","ip-172-31-12-76","splunkhwf.froth.ly","bgist-l") earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" | stats count by host, sourcetype',
    'index=* earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" (host="ip-172-16-0-127" OR host="ip-172-16-0-13" OR host="ip-172-16-0-145" OR host="ip-172-16-0-178" OR host="ip-172-31-12-76" OR host="splunkhwf.froth.ly" OR host="BGIST-L" OR host="bgist-l") | stats count by host, sourcetype',
    'index=* earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" host IN ("ip-172-16-0-127","ip-172-16-0-13","ip-172-16-0-145","ip-172-16-0-178","ip-172-31-12-76") | rex field=_raw "^\\w+\\s+\\d+\\s+(\\S+)\\s+(\\S+?):" | stats count by host, group(1,2) | sort -count',
    'index=* earliest="08/20/2018:00:00:00" latest="08/21/2018:00:00:00" host="ip-172-16-0-127" | sort _time | head 20',
    "| tstats count where index=botsv3 by host",
    "| tstats count where index=botsv3 by sourcetype host where host=serverless OR host=splunk.froth.ly",
    "| tstats count where index=botsv3 by sourcetype where host=serverless",
    "| tstats count where index=botsv3 sourcetype=winhostmon host=bstoll-l OR host=abungst-l OR host=btun-l OR host=fyodor-l OR host=mkraeus-l OR host=jwortos-l OR host=pcerf-l by host",
    '| tstats count where index=botsv3 by host sourcetype | where host IN ("ip-172-16-0-109.ec2.internal","matar","sepm") | sort -count',
    "search index=botsv3 earliest=2018-08-20T00:00:00Z latest=2018-08-21T00:00:00Z host=gacrux.i-06fea586f3d3c8ce8 OR host=gacrux.i-09cbc261e84259b54 OR host=gacrux.i-0cc93bade2b3cba63 OR host=hoth OR host=gacrux.i-0920036c8ca91e501 OR host=mars.i-08e52f8b5a034012d | stats count by sourcetype | sort -count desc | head 40",
    '| tstats count where index=botsv3 by host, sourcetype | where host="serverless" or host="splunk.froth.ly"',
    "index=botsv3 sourcetype=stream:http host=bstoll-l OR host=abungst-l OR host=btun-l OR host=fyodor-l OR host=mkraeus-l OR host=jwortos-l OR host=pcerf-l | head 5",
    "index=botsv3 sourcetype=stream:dns host=bstoll-l OR host=abungst-l OR host=btun-l OR host=fyodor-l OR host=mkraeus-l OR host=jwortos-l OR host=pcerf-l | stats count by dest_ip | sort -count",
    "| tstats count where index=botsv3 host=bstoll-l OR host=abungst-l OR host=btun-l OR host=fyodor-l OR host=mkraeus-l OR host=jwortos-l OR host=pcerf-l by sourcetype",
    "tstats count where index=botsv3 host=hoth by sourcetype | sort -count desc | head -30",
    'index=botsv3 host=sepm sourcetype=symantec:ep:packet:file | search "BGIST-L" | head 30',
    "index=botsv3 sourcetype=xmlwineventlog:microsoft-windows-sysmon/operational host=bstoll-l OR host=abungst-l OR host=btun-l OR host=fyodor-l OR host=mkraeus-l OR host=jwortos-l OR host=pcerf-l | head 2",
    'search index=botsv3 earliest=2018-08-20T00:00:00Z latest=2018-08-21T00:00:00Z host=hoth sourcetype=syslog | search -i "password|fail|auth|error" | head 30',
    'search index=botsv3 earliest=2018-08-20T00:00:00Z latest=2018-08-21T00:00:00Z host=hoth sourcetype=syslog | search -i "ssh" | head 30',
    "index=botsv3 host=sepm | tstats count where sourcetype=wineventlog:application by sourcetype",
    'search index=botsv3 earliest=2018-08-20T00:00:00Z latest=2018-08-21T00:00:00Z host=hoth sourcetype=syslog | rex "hoth (?<proc>\\S+)" | stats count by proc | sort -count desc | head 20',
    "index=botsv3 host=serverless sourcetype=aws:rds:audit | stats count by 2nd_field 2>&1 | head -20",
    'index=botsv3 host=serverless sourcetype=aws:rds:audit | eval qc=split(_raw,",") | stats count by qc[3] | sort -count',
    'search index=botsv3 earliest=2018-08-20T00:00:00Z latest=2018-08-21T00:00:00Z host=hoth sourcetype="linux_secure" | head 5',
]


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


@pytest.mark.parametrize("search", REAL)
def test_a_real_search_is_accepted_and_confined(search: str) -> None:
    assert check(search) is None, search
    result, sent = _run(search)
    assert not (result.error or "").startswith("Not run:"), result.error
    submitted = _submitted(sent)
    assert 'index="botsv3"' in submitted or "index=botsv3" in submitted, submitted


def test_a_tstats_with_no_pipe_is_not_given_a_search_keyword() -> None:
    _result, sent = _run("tstats count where index=botsv3 host=hoth by sourcetype")
    assert _submitted(sent).startswith("tstats ")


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
