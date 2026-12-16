"""Native service-log profiles for the purple capture: data only, applied by lab_purple_capture."""

from __future__ import annotations

from dataclasses import dataclass

_WINDOW_DIR = "/run/portal-capture"


@dataclass(frozen=True)
class Exec:
    """`docker exec [-d] <container> argv...`; each argv element is quoted on its own."""

    argv: tuple[str, ...]
    detach: bool = False


@dataclass(frozen=True)
class Http:
    """Request to the service's own published port."""

    method: str
    path: str
    body: str | None = None


@dataclass(frozen=True)
class Stream:
    """In-container log file written only during the window."""

    glob: str
    sourcetype: str
    time_regex: str | None = None
    time_format: str = ""


@dataclass(frozen=True)
class ServiceLogProfile:
    """One family: which containers, how to switch telemetry on, what comes back."""

    kind: str
    images: tuple[str, ...]
    log_sourcetype: str | None
    enable: tuple[Exec | Http, ...]
    streams: tuple[Stream, ...] = ()
    reset: tuple[Exec | Http, ...] = ()


_REDIS_MONITOR_PID = f"{_WINDOW_DIR}/redis-monitor.pid"
_REDIS = ServiceLogProfile(
    kind="redis",
    images=("redis",),
    log_sourcetype=None,
    enable=(
        Exec(
            (
                "sh",
                "-c",
                f"mkdir -p {_WINDOW_DIR} && echo $$ > {_REDIS_MONITOR_PID} && exec redis-cli "
                f"-h 127.0.0.1 -p 6379 MONITOR >> {_WINDOW_DIR}/redis-monitor.log 2>&1",
            ),
            detach=True,
        ),
    ),
    streams=(Stream(f"{_WINDOW_DIR}/redis-monitor.log", "redis:monitor"),),
    reset=(Exec(("sh", "-c", f'kill "$(cat {_REDIS_MONITOR_PID})" 2>/dev/null; true')),),
)


def _psql(statements: tuple[str, ...]) -> Exec:
    return Exec(
        ("psql", "-U", "postgres", "-At", "-v", "ON_ERROR_STOP=1")
        + tuple(arg for statement in statements for arg in ("-c", statement))
    )


_PG_LOGGING = (
    "ALTER SYSTEM SET log_connections = 'on'",
    "ALTER SYSTEM SET log_disconnections = 'on'",
    "ALTER SYSTEM SET log_statement = 'all'",
    "ALTER SYSTEM SET log_line_prefix = '%m [%p] %r %a %u '",
    "SELECT pg_reload_conf()",
)
_PG_RESET = (
    "ALTER SYSTEM RESET log_connections",
    "ALTER SYSTEM RESET log_disconnections",
    "ALTER SYSTEM RESET log_statement",
    "ALTER SYSTEM RESET log_line_prefix",
    "SELECT pg_reload_conf()",
)
_POSTGRES = ServiceLogProfile(
    kind="postgres",
    images=("postgres",),
    log_sourcetype="postgres:log",
    enable=(_psql(_PG_LOGGING),),
    reset=(_psql(_PG_RESET),),
)

_MYSQL_LOG = f"{_WINDOW_DIR}/mysql-general.log"
_MYSQL = ServiceLogProfile(
    kind="mysql",
    images=("mysql",),
    log_sourcetype=None,
    enable=(
        Exec(("sh", "-c", f"mkdir -p -m 1777 {_WINDOW_DIR}")),
        Exec(
            (
                "mysql",
                "-uroot",
                "-e",
                "SET GLOBAL general_log=OFF; "
                f"SET GLOBAL general_log_file='{_MYSQL_LOG}'; "
                "SET GLOBAL log_output='FILE'; SET GLOBAL general_log=ON",
            )
        ),
    ),
    streams=(
        Stream(
            _MYSQL_LOG,
            "mysql:general",
            time_regex=r"^(\d{6} \d{2}:\d{2}:\d{2})",
            time_format="%y%m%d %H:%M:%S",
        ),
    ),
    reset=(Exec(("mysql", "-uroot", "-e", "SET GLOBAL general_log=OFF")),),
)

_MONGO = ServiceLogProfile(
    kind="mongo",
    images=("mongo",),
    log_sourcetype="mongo:log",
    enable=(Exec(("mongo", "--quiet", "--eval", "db.adminCommand({setParameter: 1, slowms: 0})")),),
    reset=(
        Exec(("mongo", "--quiet", "--eval", "db.adminCommand({setParameter: 1, slowms: 100})")),
    ),
)

_ES_SETTINGS = "/_all/_settings"
_ELASTICSEARCH = ServiceLogProfile(
    kind="elasticsearch",
    images=("elasticsearch",),
    log_sourcetype=None,
    enable=(
        Http(
            "PUT",
            _ES_SETTINGS,
            '{"index.search.slowlog.threshold.query.trace": "0ms"}',
        ),
    ),
    streams=(Stream("/*/*/logs/*_index_search_slowlog.log", "elasticsearch:slowlog"),),
    reset=(
        Http(
            "PUT",
            _ES_SETTINGS,
            '{"index.search.slowlog.threshold.query.trace": null}',
        ),
    ),
)

PROFILES = {p.kind: p for p in (_REDIS, _POSTGRES, _MYSQL, _MONGO, _ELASTICSEARCH)}


def sourcetypes() -> frozenset[str]:
    """Every sourcetype a profile can emit."""
    streams = {stream.sourcetype for profile in PROFILES.values() for stream in profile.streams}
    logs = {profile.log_sourcetype for profile in PROFILES.values() if profile.log_sourcetype}
    return frozenset(streams | logs)
