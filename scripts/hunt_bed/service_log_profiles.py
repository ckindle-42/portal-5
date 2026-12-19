"""Native service-log profiles for the purple capture: data only, applied by lab_purple_capture."""

from __future__ import annotations

from dataclasses import dataclass, replace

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
class ComposeRestart:
    """Startup logging options that need a restart, applied as a compose override at `up`."""

    command: tuple[str, ...] | None = None
    flags: tuple[str, ...] = ()
    environment: tuple[tuple[str, str], ...] = ()
    volumes: tuple[str, ...] = ()
    host_files: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ServiceLogProfile:
    """One family: which containers, how to switch telemetry on, what comes back."""

    kind: str
    images: tuple[str, ...]
    log_sourcetype: str | None
    enable: tuple[Exec | Http, ...]
    streams: tuple[Stream, ...] = ()
    reset: tuple[Exec | Http, ...] = ()
    env_keys: tuple[str, ...] = ()
    env_defaults: tuple[tuple[str, str], ...] = ()
    restart: ComposeRestart | None = None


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
_MYSQL_STARTUP_LOG = "/var/lib/mysql/general.log"
_MYSQL = ServiceLogProfile(
    kind="mysql",
    images=("mysql",),
    log_sourcetype=None,
    # vulhub/mysql 5.5.23 bakes the root password into its image build, not compose
    env_keys=("MYSQL_ROOT_PASSWORD",),
    env_defaults=(("MYSQL_ROOT_PASSWORD", "123456"),),
    enable=(
        Exec(("sh", "-c", f"mkdir -p -m 1777 {_WINDOW_DIR}")),
        Exec(
            (
                "mysql",
                "-uroot",
                "-p{MYSQL_ROOT_PASSWORD}",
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
        Stream(
            _MYSQL_STARTUP_LOG,
            "mysql:general",
            time_regex=r"^(\d{6} \d{2}:\d{2}:\d{2})",
            time_format="%y%m%d %H:%M:%S",
        ),
    ),
    reset=(
        Exec(
            (
                "mysql",
                "-uroot",
                "-p{MYSQL_ROOT_PASSWORD}",
                "-e",
                "SET GLOBAL general_log=OFF",
            )
        ),
    ),
    restart=ComposeRestart(
        flags=("--general-log", f"--general-log-file={_MYSQL_STARTUP_LOG}"),
    ),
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

# `_all` was removed in ES 7+ and, on a fresh cluster with no indices, `PUT /_all/_settings`
# raises IndexMissingException (404) and aborts the whole capture before the attack seeds an
# index. An index template installs cleanly on an empty cluster and is inherited by the index
# the attack seeds (`_es_seed_document` -> `website`), so the search slowlog is on when queried.
_ES_TEMPLATE = "/_template/portal5_slowlog"
_ES_SLOWLOG_ON = '{"template":"*","settings":{"index.search.slowlog.threshold.query.trace":"0ms"}}'
_ELASTICSEARCH = ServiceLogProfile(
    kind="elasticsearch",
    images=("elasticsearch",),
    log_sourcetype=None,
    enable=(Http("PUT", _ES_TEMPLATE, _ES_SLOWLOG_ON),),
    # ES 1.x (vulhub/elasticsearch:1.1.1) writes /usr/share/elasticsearch/logs. Target that path
    # directly: a depth-3 `/*/*/*/logs` wildcard also matches fragile /proc/<pid>/cwd symlinks
    # that fail to read. Keep a depth-2 wildcard as a fallback for other image layouts.
    streams=(
        Stream("/usr/share/elasticsearch/logs/*_index_search_slowlog.log", "elasticsearch:slowlog"),
        Stream("/*/*/logs/*_index_search_slowlog.log", "elasticsearch:slowlog"),
    ),
    reset=(Http("DELETE", _ES_TEMPLATE),),
)

# rsync --daemon is PID 1 via the upstream entrypoint, which only starts cron before exec'ing rsync.
_RSYNC = ServiceLogProfile(
    kind="rsync",
    images=("rsync",),
    log_sourcetype=None,
    enable=(),
    streams=(
        Stream(
            "/var/log/rsyncd.log",
            "rsyncd:log",
            time_regex=r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})",
            time_format="%Y/%m/%d %H:%M:%S",
        ),
    ),
    restart=ComposeRestart(
        command=(
            "rsync",
            "--no-detach",
            "--daemon",
            "--config",
            "/etc/rsyncd.conf",
            "--log-file=/var/log/rsyncd.log",
            "--log-file-format=[%t] %o %i %b %f from %a",
        ),
    ),
)

# salt-master writes its default log file; a master.d include raises its level at startup.
_SALT_LOG_CONF_BASENAME = "portal5-salt-master.d.conf"
_SALT = ServiceLogProfile(
    kind="saltstack",
    images=("saltstack",),
    log_sourcetype=None,
    enable=(),
    streams=(
        Stream(
            "/var/log/salt/master",
            "salt:log",
            time_regex=r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})",
            time_format="%Y-%m-%d %H:%M:%S",
        ),
    ),
    restart=ComposeRestart(
        host_files=((_SALT_LOG_CONF_BASENAME, "log_level: debug\nlog_level_logfile: debug\n"),),
        volumes=(f"./{_SALT_LOG_CONF_BASENAME}:/etc/salt/master.d/{_SALT_LOG_CONF_BASENAME}:ro",),
    ),
)

# sshd logs via syslog with no collector in the image; -E/LogLevel are startup-only options.
_OPENSsh = ServiceLogProfile(
    kind="openssh",
    images=("openssh", "sshd"),
    log_sourcetype=None,
    enable=(),
    streams=(
        Stream(
            "/var/log/sshd.log",
            "sshd:log",
            time_regex=r"^([A-Z][a-z]{2} +\d{1,2} \d{2}:\d{2}:\d{2})",
            time_format="%b %d %H:%M:%S",
        ),
    ),
    restart=ComposeRestart(flags=("-E", "/var/log/sshd.log", "-o", "LogLevel=VERBOSE")),
)

# JAVA_TOOL_OPTIONS reaches the JVM no matter how the image starts it; verbose output hits stderr.
_JAVA_RMI = ServiceLogProfile(
    kind="java_rmi",
    images=("j2ee", "rmi"),
    log_sourcetype=None,
    enable=(),
    restart=ComposeRestart(
        environment=(
            (
                "JAVA_TOOL_OPTIONS",
                "-Djava.rmi.server.logCalls=true -Dsun.rmi.server.logCalls=true "
                "-Dsun.rmi.transport.tcp.logLevel=VERBOSE",
            ),
        ),
    ),
)

# vulhub/bind:9.10.3 starts named -f; -g keeps it foreground with logging to stderr (docker logs).
_DNS = ServiceLogProfile(
    kind="dns",
    images=("bind", "dns", "named"),
    log_sourcetype=None,
    enable=(Exec(("sh", "-c", "command -v rndc >/dev/null 2>&1 && rndc querylog on || true")),),
    restart=ComposeRestart(
        command=("/bin/sh", "-c", "/usr/sbin/named -4 -c /etc/bind/named.conf -u bind -g"),
    ),
)

# Kinds with no daemon log option at all; the host-side flow window carries the interaction.
PROFILE_GAPS = {
    "inetutils": (
        "no daemon log option: telnetd logs only via syslog with no collector in the image, "
        "and xinetd -logfile applies only when xinetd is the container's main process"
    ),
}

# Sourcetypes of host-side packet-capture telemetry shipped alongside profiles.
FLOW_SOURCETYPE = "portal:flows"
BRO_SOURCETYPE = "bro:json"
PCAP_HTTP_SOURCETYPE = "portal:pcap_http"
PCAP_SOURCETYPES = frozenset({FLOW_SOURCETYPE, BRO_SOURCETYPE, PCAP_HTTP_SOURCETYPE})

_TOMCAT = ServiceLogProfile(
    kind="tomcat",
    images=("tomcat",),
    log_sourcetype=None,
    enable=(),
    streams=(
        Stream(
            "/usr/local/tomcat/logs/localhost_access_log.*.txt",
            "access_combined",
            time_regex=r"^\S+ \S+ \S+ \[([^\]]+)\]",
            time_format="%d/%b/%Y:%H:%M:%S %z",
        ),
        Stream(
            "/usr/local/tomcat/logs/catalina.*.log",
            "tomcat:catalina",
            time_regex=r"^(\d{2}-[A-Za-z]{3}-\d{4} \d{2}:\d{2}:\d{2}\.\d{3})",
            time_format="%d-%b-%Y %H:%M:%S.%f",
        ),
    ),
)

# Stock nginx symlinks these to stdout (skipped by -f); only real-file images get the stream.
_NGINX = ServiceLogProfile(
    kind="nginx",
    images=("nginx",),
    log_sourcetype=None,
    enable=(),
    streams=(
        Stream(
            "/var/log/nginx/access.log",
            "access_combined",
            time_regex=r"^\S+ \S+ \S+ \[([^\]]+)\]",
            time_format="%d/%b/%Y:%H:%M:%S %z",
        ),
        Stream(
            "/var/log/nginx/error.log",
            "nginx:error",
            time_regex=r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})",
            time_format="%Y/%m/%d %H:%M:%S",
        ),
    ),
)

_INGRESS_NGINX = replace(_NGINX, kind="ingress_nginx", images=("controller", "ingress-nginx"))

_SOLR = ServiceLogProfile(
    kind="solr",
    images=("solr",),
    log_sourcetype="solr:log",
    enable=(),
    streams=(
        Stream(
            "/var/solr/logs/solr.log",
            "solr:log",
            time_regex=r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})",
            time_format="%Y-%m-%d %H:%M:%S.%f",
        ),
        Stream(
            "/opt/solr/server/logs/solr.log",
            "solr:log",
            time_regex=r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})",
            time_format="%Y-%m-%d %H:%M:%S.%f",
        ),
    ),
)

PROFILES = {
    p.kind: p
    for p in (
        _REDIS,
        _POSTGRES,
        _MYSQL,
        _MONGO,
        _ELASTICSEARCH,
        _RSYNC,
        _SALT,
        _OPENSsh,
        _JAVA_RMI,
        _DNS,
        _TOMCAT,
        _NGINX,
        _INGRESS_NGINX,
        _SOLR,
    )
}


def sourcetypes() -> frozenset[str]:
    """Every sourcetype a profile or the packet-capture transport can emit."""
    streams = {stream.sourcetype for profile in PROFILES.values() for stream in profile.streams}
    logs = {profile.log_sourcetype for profile in PROFILES.values() if profile.log_sourcetype}
    return frozenset(streams | logs) | PCAP_SOURCETYPES
