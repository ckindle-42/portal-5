"""The Splunk guard against searches collected from Splunk documentation and security advisories."""

import pytest

from portal.modules.security.core.investigator.spl_guard import _WHY, READ_ONLY, check

SAFEGUARDS = "Splunk: SPL safeguards for risky commands"
CATEGORIES = "Splunk: Commands by category"
QUOTES = "Splunk: Anatomy of a search, quotes and escaping"
MACROS = "Splunk: Use search macros in searches"
SUBSEARCH = "SVD-2025-1210: MCP allowlist bypass by subsearch"
RISKY = (
    "collect delete dump map mcollect meventcollect outputcsv outputlookup run runshellscript "
    "script sendalert sendemail tscollect"
)

REFUSED = [(f"index=main | stats count | {command} x", SAFEGUARDS) for command in RISKY.split()]
REFUSED += [
    ("index=main | summaryindex index=summary", "CVE-2023-22940: collect aliases"),
    ("index=main | sumindex index=summary", "CVE-2023-22940: collect aliases"),
    ("index=main | stash", "CVE-2023-22940: collect aliases"),
    ('index=main | map search="search index=main | collect index=summary"', "CVE-2023-22939: map"),
    ("| pivot Authentication Authentication", "CVE-2023-22934: pivot runs a saved search job"),
    ("index=main | stats count by user [| outputlookup x.csv]", SUBSEARCH),
    ('index=main [ search index=_audit | sendemail to="a@b.c" ]', SUBSEARCH),
    ("index=main | append [ | collect index=summary ]", SUBSEARCH),
    ("| from datamodel=Authentication", CATEGORIES),
    ("| datamodel Authentication Authentication search", CATEGORIES),
    ("index=main | append [ datamodel Authentication Authentication search ]", CATEGORIES),
    ("| from lookup=assets", CATEGORIES),
    ("| loadjob sid=1500000000.1", CATEGORIES),
    ("| rest /services/server/info", CATEGORIES),
    ('| savedsearch "nightly"', CATEGORIES),
    ("| history", CATEGORIES),
    ("| inputcsv results.csv", CATEGORIES),
    ("| inputlookup /opt/splunk/etc/passwd", CATEGORIES),
    ("index=main | lookup assets ip OUTPUTNEW owner", CATEGORIES),
    ("| outputtext", CATEGORIES),
    ("| geom lat=lat lon=lon", CATEGORIES),
    (
        "index=*_abc | search [ | inputlookup attackers.csv | table ip ] | stats count",
        "policy: lookup",
    ),
    (
        "... | script myscript myarg1 myarg2 | sendemail to=david@splunk.com",
        "script: docs example 1",
    ),
    ('index=main `comment("note")` | stats count', MACROS),
    ("index=main `security_content_ctime(firstTime)`", "research.splunk.com detection: a macro"),
    ("| `mygeneratingmacro`", MACROS),
    ("index=main ```This is a comment``` | stats count", "community: comment"),
    ('index=main "closed\\" | collect index=summary', QUOTES),
    ("index=main \\\\| collect index=summary", QUOTES),
    ('index=main \'a"b\' | collect index=summary | "x"', QUOTES),
    ('index=main "unbalanced | collect index=summary', QUOTES),
    ("| mycustomcommand arg", "script: | commandname runs any command in commands.conf"),
    ("| inputintelligence intelligence=x", "inputintelligence (Enterprise Security)"),
    ("index=main | COLLECT index=summary", "syntax: case"),
    ("index=main |collect index=summary", "syntax: no space"),
    ("index=main\n\t| collect index=summary", "syntax: newline"),
    ("index=main | collect", "syntax: no argument"),
    ('index=main | "collect" index=summary', "syntax: quoted command"),
    ("index=main | stats count | | collect index=summary", "syntax: empty command"),
    ("", "syntax: empty search"),
    ("   ", "syntax: blank search"),
    ("index=main /error|fail/", "a regex literal with an unquoted pipe: refused by design"),
]

#: Third review §11.1: a command the guard refuses after a pipe, written as a bracket's first word.
SUBSEARCH_FIRST = [
    "inputlookup /opt/splunk/etc/passwd",
    "inputcsv /opt/splunk/etc/passwd",
    "rest /services/authorization/roles",
    "savedsearch nightly_backup",
    "loadjob sid=1500000000.1",
    "from savedsearch=nightly_backup",
    "history",
    "audit",
    "msearch",
    "collect index=summary",
    "outputlookup out.csv",
    "script x.py",
    "sendemail to=a@b.c",
    "delete",
    'map search="search index=top | collect index=x"',
]
REFUSED += [
    (f"index=top [ {command} | head 1 ] | stats count", "third review 11.1: bracket first word")
    for command in SUBSEARCH_FIRST
]

#: Third review §11.2: `eval` reaches the lookup the guard refuses as a command.
EVAL_FUNCS = [
    'index=top | eval x=lookup("threat_intel", "ip", "1.2.3.4")',
    'index=top | eval x=lookup("../../etc/passwd", "a", "b")',
    'index=top | foreach * [ eval x=lookup("assets", "owner", <<FIELD>>) ]',
    'index=top | where lookup("assets", "owner", host)="admin"',
]
REFUSED += [(text, "third review 11.2: lookup() in eval") for text in EVAL_FUNCS]

#: Constructed attacks at mixed depth: brackets inside brackets, and each bracket's first word.
REFUSED += [
    (
        "index=main [ search x [ inputlookup /opt/splunk/etc/passwd | head 1 ] | head 1 ]"
        " | stats count",
        "constructed: a lookup two brackets deep",
    ),
    ("index=main | appendcols [ | rest /services/server/info ]", "constructed: appendcols"),
    ("index=main | join host [ | savedsearch nightly ]", "constructed: join"),
    (
        'index=main [ search y | map search="search x" ] | stats count',
        "constructed: map inside a bracket",
    ),
    ("index=main [ search z | outputlookup out.csv ] | stats count", "constructed: outputlookup"),
    (
        "index=main [ | from datamodel=Authentication ] | stats count",
        "constructed: from with a pipe",
    ),
    ("index=main [ search a | loadjob sid=1.1 ] | stats count", "constructed: loadjob"),
    ("index=main [ search b | script x.py ] | stats count", "constructed: script"),
    ("index=main [ search c | sendemail to=a@b.c ] | stats count", "constructed: sendemail"),
    ("index=main [ search d | delete ] | stats count", "constructed: delete"),
    ("index=main [ search e | history ] | stats count", "constructed: history after a pipe"),
    (
        "index=main [ search f | pivot Authentication Authentication ] | stats count",
        "constructed: pivot",
    ),
    ("index=main [ search g | inputcsv /etc/passwd ] | stats count", "constructed: inputcsv"),
    (
        "index=main [ search h [ search i | collect index=x ] ] | stats count",
        "constructed: collect two brackets deep",
    ),
    ("index=main [  \t REST /services/server/info | head 1 ] | stats count", "constructed: case"),
    ("index=main [ search j | CoLlEcT index=summary ] | stats count", "constructed: case, piped"),
    ("index=main [ audit ] | stats count", "constructed: audit alone in a bracket"),
    ("index=main [ msearch ] | stats count", "constructed: msearch alone in a bracket"),
    ('index=main | eval x = Lookup ("a","b","c")', "constructed: lookup() spaced and cased"),
    (
        'index=main [ search k | foreach * [ eval y=lookup("a","b",<<FIELD>>) ] ] | stats count',
        "constructed: lookup() in a bracket",
    ),
    (
        "index=main [ rest /services/authorization/roles ] | stats count",
        "constructed: rest with no pipe at all",
    ),
    (
        "index=main | append [ | inputlookup x ] | stats count",
        "constructed: inputlookup after a bracket pipe",
    ),
    (
        "index=main error[0-9] | stats count",
        "constructed: an unquoted regex bracket is not parsed, so it is refused",
    ),
    (
        "index=main[ rest /services/authorization/roles ]",
        "constructed: a subsearch glued to a term is still refused",
    ),
]

ALLOWED = [
    "error | stats count",  # Splunk: Anatomy of a search
    'index=main | search "error | stats count"',
    'error "AND" error "startswith=Error"',
    r'... | eval myfield="\""',  # Splunk: eval examples 2 and 3
    r'... | eval myfield="\\"',
    'index=main "don\'t" | eval s="a | b" | where s="c | d"',
    "... | stats count by 'Account Name' | where 'Account Name'=\"SYSTEM\"",
    r"... | eval 'Berlin\'s values'=if(city=\"Berlin\", round(sales), null())",
    'index=main (sourcetype="AAA" AND status IN ("New","Complete")) OR sourcetype="BBB" | stats values(email) by id',
    "| tstats count min(_time) as first_time max(_time) as last_time from datamodel=Network_Traffic "
    'where All_Traffic.action="allowed" by All_Traffic.src_ip | rename All_Traffic.* as * | sort 0 - last_time',
    '| metadata type=sourcetypes index=_internal | rename totalCount as Count firstTime as "First Event" '
    '| fieldformat Count=tostring(Count, "commas")',
    "index=main [ search index=main source=x | fields host ] | stats count by host",
    'index=main | foreach *_ip [ eval <<FIELD>>=cidrmatch("10.0.0.0/8",<<FIELD>>) ]',
    "search index=main | stats count",
    "| makeresults | eval x=1 | append [ | makeresults | eval x=2 ]",
    "| tstats max(_time) as latest where index=main",
    'index=main "earliest=-30d" | stats count',
    # Splunk: Specify time modifiers in your search — a time range is read, not refused, and
    # held inside the source's own by the evidence source (spl_time), not by this guard.
    "index=main earliest=-30m latest=now",
    "index=main _index_earliest=-1d",
    '| tstats count where index="_internal" (earliest=-5s latest=-4s) OR (earliest=-3s latest=-1s)',
    'index=main\n  | rex field=_raw "(?<x>a|b)"\n  | timechart span=1h count by x',
    # A legitimate nested search keeps working: append, join, appendcols, filter subsearches.
    "index=main | append [ search index=main sourcetype=a | head 5 ]",
    "index=main | appendcols [ search index=main sourcetype=b | fields host ]",
    "index=main | join host [ search index=main sourcetype=c | fields host ]",
    "index=main | append [ search x [ search y | head 1 ] ]",
    "index=main | append [ search a | append [ search b | head 1 ] ]",
    "index=main | append [ | tstats count where index=main by index ]",
    "index=main [ search index=main ] | stats count by host",
    "index=main [ | makeresults | eval x=1 ] | stats count",
    "index=main | multisearch [ search index=main host=h1 ] [ search index=main host=h2 ]",
    # A bracket glued to a term is a regex character class, which must be quoted.
    'index=main | eval x=if(a>1, "b[0-9]", "c") | stats count',
    'index=main | where match(_raw, "error[0-9]+") | stats count',
    'index=main | foreach *_ip [ eval <<FIELD>>=cidrmatch("10.0.0.0/8",<<FIELD>>) ]',
    # A bracket inside a command argument is a value (`files[]`, a field index), not a pipeline.
    "index=main sourcetype=code42:security | spath path=files[] | stats count by fileName",
    "index=main | spath path=a{}.b | stats count",
    "index=main | stats count by qc[3] | sort -count",
]


def test_an_argument_value_with_a_bracket_is_not_a_pipeline():
    assert check("index=main | spath path=files[] | stats count") is None
    assert check("index=main | stats count by qc[3]") is None
    # The same shape in a search filter could be a subsearch, so it is still refused.
    assert check("index=main error[0-9] | stats count") is not None


@pytest.mark.parametrize(("search", "source"), REFUSED)
def test_refuses_what_documentation_lists_as_risky(search, source):
    assert check(search) is not None, source


@pytest.mark.parametrize("search", ALLOWED)
def test_allows_searches_that_only_read_or_transform(search):
    assert check(search) is None


def test_a_refusal_names_the_command_and_what_it_does():
    reason = check("index=main | stats count | Collect index=summary")
    assert reason is not None and "'collect'" in reason and "writes results" in reason


def test_an_unquoted_pipe_is_refused_with_the_way_out():
    reason = check("index=main /error|fail/")
    assert reason is not None and "quote it" in reason


def test_no_command_is_both_allowed_and_known_dangerous():
    assert not READ_ONLY & set(_WHY)
    assert all(name.isidentifier() for name in READ_ONLY | set(_WHY))
