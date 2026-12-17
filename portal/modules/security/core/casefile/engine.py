"""Bounded two-pass multi-axis security investigation with deterministic effect checks."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import os
import re
import time
from typing import Any

from .decoder import decode_row
from .evidence import (
    PLAN_SUMMARY_NAME,
    WITHIN_BURST_FACTOR,
    WITHIN_BURST_MIN_EVENTS,
    BudgetReachedError,
    EvidenceCollector,
    EvidencePack,
    QueryBudget,
    _cell_epoch,
    _cell_items,
    _iso_utc,
    _resolve_requested_window,
    require_investigation_entity,
    rows_from,
)
from .pivots import (
    _CENSUS_CAP,
    PIVOT_ROW_CAP,
    QUERY_RESERVE,
    PivotCeiling,
    PivotRequest,
    counterpart_census_spl,
    counterpart_read_spl,
    execute_pivots,
    parse_requests,
)
from .reader import (
    citation_failures,
    plan_pivots,
    read_pack,
    reader_diagnostics,
    verify_indicators,
)

_ACTIVITIES = {
    "malicious_activity",
    "suspicious_activity",
    "benign_activity",
    "insufficient_evidence",
}
_COMPROMISE = {
    "confirmed",
    "likely",
    "attempted_or_unconfirmed",
    "none",
    "insufficient",
}
_GENERIC_FORMAT_SOURCETYPES = frozenset({"_json", "json", "syslog", "container:stdout"})
_PRODUCER_KEYS = (
    "Channel",
    "channel",
    "eventSource",
    "Workload",
    "log_name",
    "ProviderName",
    "source",
)
_PROCESS_FIELDS = re.compile(
    r"(?i)(?:process|image|command|cmdline|executable|^exe$|proctitle|scriptblock)"
)
_EXECUTION = re.compile(
    r"(?i)(?:process[_ ]?(?:create|start)|processcreate|execve|"
    r"event(?:id|code)[=: ]+(?:1|4104|4688)(?!\d))"
)
_CREDENTIAL_READ = re.compile(
    r"(?i)\b(?:cat|type|more|less|head|tail|Get-Content|gc|copy|cp)\b.{0,120}"
    r"(?:/etc/(?:shadow|passwd)|\\(?:Windows\\System32\\config\\)?(?:SAM|SECURITY)|"
    r"NTDS\.dit|id_rsa|credentials?)"
)
_FILE_WRITE = re.compile(
    r"(?i)(?:>>?\s*\S|\b(?:Set-Content|Out-File|Add-Content|tee|copy|cp|mv)\b)"
)
_PERSISTENCE = re.compile(
    r"(?i)(?:\\CurrentVersion\\Run(?:Once)?|root\\subscription|"
    r"scheduled.?task|taskname|service.{0,30}(?:install|create)|servicename|"
    r"wmi.{0,30}(?:consumer|binding)|consumer(?:name)?|binding(?:name)?)"
)
_AUDIT_EXEC = re.compile(r"(?i)\btype=(?:USER_CMD|EXECVE)\b")
_AUDIT_SUCCESS = {"success", "successful", "succeeded"}
_AUDIT_FAILURE = {"failed", "fail", "failure", "denied", "deny"}
_COMMAND_LEAVES = {"cmd", "exe", "comm", "proctitle", "a0", "command", "cmdline", "process", "_raw"}
_SENSITIVE_PATH = re.compile(
    r"(?i)(?:"
    r"(?:^|[^\w])/etc/(?:shadow|gshadow|passwd|sudoers|security(?:/|$)|master\.passwd)|"
    r"(?:^|[^\w])/root/|"
    r"(?:^|[^\w])/(?:home|users)/[^/\s\"']+/\.(?:ssh|aws|kube|gnupg)/|"
    r"\b(?:id_rsa|id_dsa|id_ecdsa|id_ed25519|authorized_keys|ntds\.dit|\.netrc)\b|"
    r"\\(?:config\\)?(?:sam|security|system|ntds)\b|"
    r"\.(?:pem|pfx|p12|kdbx)\b|keytab"
    r")"
)
_PRIV_ESC = re.compile(
    r"(?i)(?:\b(?:sudo|pkexec|doas|visudo|useradd|usermod|groupadd|adduser|passwd)\b|"
    r"\bsetuid\b|\bchmod\b[^|\n]{0,30}(?:\+s|\b[246][0-7]{3}\b))"
)
_WMI_CODES = frozenset({19, 20, 21})
_WMI_MARKER = re.compile(r"(?i)consumer|binding|eventnamespace")
_ACCOUNT_CODES = frozenset({4720, 4722, 4732, 4781})
_NOTABLE_CLOUD_APIS = frozenset(
    {
        "runinstances",
        "createaccesskey",
        "createuser",
        "createrole",
        "createpolicy",
        "attachuserpolicy",
        "attachrolepolicy",
        "putuserpolicy",
        "putrolepolicy",
        "putbucketpolicy",
        "createbucket",
        "createsecuritygroup",
        "authorizesecuritygroupingress",
        "modifyinstanceattribute",
        "getsecretvalue",
        "getpassworddata",
    }
)
_INTERPRETER = re.compile(
    r"(?i)(?:powershell|pwsh|wscript|cscript|mshta|rundll32|regsvr32|cmd\.exe"
    r"|/bin/(?:ba|z|da)?sh|python\d?|perl|ruby|osascript|curl|wget)"
)
_METADATA_HOST = "169.254.169.254"
_DEST_FIELD = re.compile(r"(?i)destinationip|dest_ip|destip|destinationhostname|dest_host")
_SUDO_MARK = re.compile(r"(?i)\b(?:sudo|su)(?:\[\d+\])?\b")
_ROOT_TARGET = re.compile(
    r"(?i)(?:USER=root|session opened for user\s+(?:root|\d+)\b|for user root\b)"
)
_PAM_SESSION_OPEN = re.compile(
    r"session opened for user (?P<target>[\w.$@-]+)(?:\(uid=(?P<tuid>\d+)\))?"
    r" by (?P<by_name>[\w.$@-]+ )?\(uid=(?P<by>\d+)\)"
)
_AUDIT_AUTH_TYPE = re.compile(r"(?i)\btype=(?:USER_AUTH|USER_ACCT|USER_START)\b")
_AUDIT_ACCT = re.compile(r"(?i)\bacct=\"?([\w.$@-]+)\"?")
_INITIATOR_UID = re.compile(r"(?i)(?:^|[^\w])(?:uid|euid)=(\d+)")
_WIN_SERVICE_SIDS = frozenset({"s-1-5-19", "s-1-5-20"})
_WIN_SERVICE_TARGET_SIDS = _WIN_SERVICE_SIDS | {"s-1-5-18"}
_WIN_INTERACTIVE_LOGON = frozenset({2, 7, 9, 10, 11})
_APPPOOL_SUBJECT = re.compile(r"^iis apppool\\")
_SERVICE_ACCOUNT_NAMES = frozenset({"apache", "daemon", "nginx", "nobody", "www-data"})
_PLACEHOLDER_ACCOUNTS = frozenset(
    {"", "?", "-", "null", "none", "unknown", "unset", "n/a", "(none)", "na"}
)
_SYSTEM_SESSION_NAMES = frozenset({"atd", "cron", "crond", "systemd", "systemd-user"})
_SYSTEM_SESSION_MARK = re.compile(
    r"(?i)(?:\bexe=\"?/usr/sbin/(?:cron|atd)\b|\bcomm=\"?(?:cron|crond|atd)\"?\b|"
    r"pam_unix\((?:cron|atd|systemd(?:-user)?):)"
)
_BIND_NAME_UID = re.compile(r"(?i)\b(?P<name>[A-Za-z_][\w.@$+-]{0,31})\(uid=(?P<uid>\d+)\)")
_BIND_PASSWD = re.compile(
    r"(?m)(?:^|\n)(?:[^\n=]*=)?(?P<name>[A-Za-z_][\w.@$+-]{0,31}):[^:\r\n]*:(?P<uid>\d+):\d+:"
)
_BIND_AUDIT_ID = re.compile(
    r"(?i)\b(?P<kind>auid|euid|uid)=(?:\"(?P<name>[A-Za-z_][\w.@$+-]{0,31})\"|(?P<num>\d+))"
)
_SERVICE_TRANSITION = "service_account_privilege_transition"
_ID_FIELD_PAIRS = (
    ("src_user", "src_user_id"),
    ("user", "user_id"),
    ("username", "userid"),
)
_OBSERVATION_VOLATILE = frozenset(
    {
        "_time",
        "_bkt",
        "_cd",
        "_indextime",
        "_serial",
        "_si",
        "_kv",
        "linecount",
        "index",
        "_sourcetype",
        "utctime",
        "timecreated",
        "timestamp",
        "@timestamp",
        "processguid",
        "parentprocessguid",
        "logonguid",
        "eventrecordid",
        "recordnumber",
    }
)
_GROUP_ACTOR_LEAVES = frozenset(
    {
        "user",
        "username",
        "account",
        "accountname",
        "authenticationusername",
        "targetusername",
        "subjectusername",
        "src_user",
        "srcuser",
        "sourceusername",
        "principal",
        "principalid",
        "userid",
        "uid",
        "auid",
        "euid",
        "actor",
    }
)
_GROUP_OBJECT_LEAVES = frozenset(
    {
        "image",
        "processname",
        "newprocessname",
        "commandline",
        "destinationip",
        "dest_ip",
        "destip",
        "dest",
        "destinationhostname",
        "dest_host",
        "query",
        "uri",
        "url",
        "cs_uri_stem",
        "uri_path",
        "uri_query",
        "c_uri",
        "path",
        "targetfilename",
        "objectname",
        "objectdn",
        "servicename",
        "taskname",
        "consumername",
        "consumer",
        "bindingname",
        "binding",
        "eventname",
        "bucket",
        "bucketname",
        "resourcename",
    }
)
_GUID_TOKEN = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_TIMESTAMP_TOKEN = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b"
)
_ORIGIN_ACTOR_LEAVES = _GROUP_ACTOR_LEAVES | {"arn", "accesskeyid"}
_ORIGIN_SOURCE_LEAVES = frozenset(
    {
        "sourceipaddress",
        "sourceip",
        "source_ip",
        "sourceaddress",
        "source_address",
        "sourcenetworkaddress",
        "clientip",
        "client_ip",
        "ipaddress",
        "callerip",
        "src",
        "srcip",
        "src_ip",
    }
)
_ORIGIN_STATUS_LEAVES = frozenset({"action", "status", "outcome", "response", "res", "result"})
_ORIGIN_CODE_LEAVES = frozenset({"errorcode", "statuscode", "returncode", "errormessage"})
_ORIGIN_OK_CODES = frozenset({"", "0", "0x0", "none", "null", "ok"})


logger = logging.getLogger(__name__)
_INDICATOR_NUMBER = re.compile(r"^indicator (\d+) ")


def _redact_credentials(text: str) -> str:
    for key in ("LAB_SPLUNK_USER", "LAB_SPLUNK_PASSWORD", "SPLUNK_USER", "SPLUNK_PASSWORD"):
        secret = os.environ.get(key)
        if secret:
            text = text.replace(secret, "[redacted]")
    return re.sub(r"(https?://)[^/@\s]+@", r"\1[redacted]@", text)


def _nearest_cells(value: str, row: dict[str, Any]) -> dict[str, str]:
    """Only the cells sharing a token with the rejected value, truncated and redacted."""
    tokens = {token.casefold() for token in re.findall(r"[A-Za-z0-9]{4,}", value)}
    nearest: dict[str, str] = {}
    for key, cell in row.items():
        text = str(cell)
        if tokens and any(token in text.casefold() for token in tokens):
            nearest[str(key)] = _redact_credentials(text[:200])
    return nearest


def _log_rejected_indicators(
    answer: dict[str, Any], references: dict[str, dict[str, Any]], failures: list[str]
) -> None:
    """Log each rejected indicator beside the row it cited, for diagnosis only.

    Kept out of the receipt: the receipt is model-facing downstream, and an
    unsupported value must not reappear there as if it were a finding.
    """
    raw = answer.get("indicators_and_techniques")
    if not isinstance(raw, list):
        return
    for failure in failures:
        match = _INDICATOR_NUMBER.match(failure)
        if not match or not 0 < int(match.group(1)) <= len(raw):
            continue
        item = raw[int(match.group(1)) - 1]
        if not isinstance(item, dict):
            continue
        cited = references.get(str(item.get("source_row_id")), {}).get("row")
        value = str(item.get("value"))
        logger.info(
            "casefile rejected indicator: %s | kind=%s derived=%s value=%r | cited %s fields=%s"
            " nearest=%s",
            failure,
            item.get("kind"),
            item.get("derived"),
            _redact_credentials(value[:200]),
            item.get("source_row_id"),
            sorted(cited) if isinstance(cited, dict) else None,
            _nearest_cells(value, cited) if isinstance(cited, dict) else None,
        )


_SUMMARY_SECTION = PLAN_SUMMARY_NAME
_CONTROL_SPL = re.compile(
    r"(?P<head>state=\S+(?: control=\d+)?) control_spl=\S[^\n]*?\.(?=\s|$|[\"'\\])"
)
_ROW_LINE = re.compile(r"^(\| \[([^\]]+)\] )(\{.*\})$")


def _strip_control_spl(text: str) -> str:
    return _CONTROL_SPL.sub(r"\g<head>.", text)


def _redact_summary_line(line: str, summary_ids: set[str]) -> str:
    match = _ROW_LINE.match(line)
    if not match or match.group(2) not in summary_ids:
        return line
    try:
        row = json.loads(match.group(3))
    except json.JSONDecodeError:
        return line
    if not isinstance(row, dict) or not row.get("_casefile_summary"):
        return line
    row.pop("index", None)
    if isinstance(row.get("query_error"), str):
        row["query_error"] = _strip_control_spl(row["query_error"])
    return match.group(1) + json.dumps(row, ensure_ascii=False, separators=(",", ":"))


def _redact_model_line(line: str, summary_ids: set[str]) -> str:
    if line.startswith(("| Query note:", "| {")):
        return _strip_control_spl(line)
    return _redact_summary_line(line, summary_ids)


def _redact_pack_lines(text: str, summary_ids: set[str]) -> str:
    return "\n".join(_redact_model_line(line, summary_ids) for line in text.split("\n"))


def _pack_text(packs: list[EvidencePack]) -> str:
    texts = []
    for pack in packs:
        text = pack.prompt_text()
        prefix = f"index={pack.index}; "
        if text.startswith(prefix):
            text = text[len(prefix) :]
        summary_ids = {
            row_id
            for section in pack.sections
            if section.name == _SUMMARY_SECTION
            for row_id in section.row_ids
        }
        texts.append(_redact_pack_lines(text, summary_ids))
    return "\n\n".join(texts)


def _phase_usage(budget: QueryBudget) -> tuple[int, int, int]:
    return budget.model_calls, budget.prompt_tokens, budget.completion_tokens


def _log_phase(phase: str, began: float, budget: QueryBudget, before: tuple[int, int, int]) -> None:
    """Log per-phase elapsed and token usage without prompt or response contents."""
    logger.info(
        "casefile phase=%s elapsed=%.3f model_calls=%d prompt_tokens=%d completion_tokens=%d",
        phase,
        time.monotonic() - began,
        budget.model_calls - before[0],
        budget.prompt_tokens - before[1],
        budget.completion_tokens - before[2],
    )


def _references(packs: list[EvidencePack]) -> dict[str, dict[str, Any]]:
    return {row_id: ref for pack in packs for row_id, ref in pack.references.items()}


def _cited_row_ids(answer: dict[str, Any]) -> set[str]:
    raw_indicators = answer.get("indicators_and_techniques", [])
    raw_pivots = answer.get("scope_and_pivots", [])
    row_ids = {
        str(item["source_row_id"])
        for item in (raw_indicators if isinstance(raw_indicators, list) else [])
        if isinstance(item, dict) and item.get("source_row_id")
    }
    for item in raw_pivots if isinstance(raw_pivots, list) else []:
        if isinstance(item, dict) and isinstance(item.get("row_ids"), list):
            row_ids.update(str(row_id) for row_id in item["row_ids"])
    return row_ids


def _rows_text(row: dict[str, Any], decoded: str = "") -> tuple[str, dict[str, str]]:
    fields = {str(key): str(value) for key, value in row.items() if value is not None}
    text = "\n".join(f"{key}={value}" for key, value in fields.items())
    if decoded:
        text += "\n" + decoded
    return text, fields


def _row_has_successful_principal(fields: dict[str, str]) -> bool:
    status_ok = False
    principal = False
    for key, value in fields.items():
        field = re.sub(r"[^a-z]", "", key.casefold())
        clean = value.strip().casefold()
        if field.endswith(("result", "status", "outcome", "success", "action", "response")):
            status_ok |= clean in {
                "success",
                "succeeded",
                "successful",
                "true",
                "allowed",
                "200",
                "201",
            }
        if field.endswith(("errorcode", "returncode", "statuscode")):
            status_ok |= clean in {"0", "0x0", "none", "null"}
        if field.endswith(
            ("principal", "principalid", "user", "username", "account", "accountname", "identity")
        ):
            principal |= bool(value.strip())
    return status_ok and principal


def _leaf_name(key: str) -> str:
    return key.casefold().rsplit(".", 1)[-1]


def _audit_result(text: str, fields: dict[str, str]) -> str:
    values = [
        value.strip().casefold()
        for key, value in fields.items()
        if _leaf_name(key) in {"res", "result"}
    ]
    if any(value in _AUDIT_FAILURE for value in values):
        return "failed"
    if any(value in _AUDIT_SUCCESS for value in values):
        return "success"
    if re.search(r"(?i)\bres=(?:failed|fail|denied)\b", text):
        return "failed"
    if re.search(r"(?i)\bres=success\b", text):
        return "success"
    return ""


def _executed_command(fields: dict[str, str], decoded: str) -> str:
    parts = [decoded]
    for key, value in fields.items():
        if re.search(r"(?i)parent", key):
            continue
        if _leaf_name(key) in _COMMAND_LEAVES:
            parts.append(value)
    return "\n".join(part for part in parts if part)


def _audit_command_effect(text: str, fields: dict[str, str], decoded: str) -> str | None:
    """Return an audit impact, '' when the row is audit exec without one, else None."""
    kind = " ".join(value for key, value in fields.items() if _leaf_name(key) == "type")
    if kind.casefold() not in {"user_cmd", "execve"} and not _AUDIT_EXEC.search(text):
        return None
    if _audit_result(text, fields) != "success":
        return ""
    command = _executed_command(fields, decoded)
    if command.strip() and (_SENSITIVE_PATH.search(command) or _PRIV_ESC.search(command)):
        return "audit_command_execution"
    return ""


def _event_code(fields: dict[str, str]) -> int | None:
    for key, value in fields.items():
        if _leaf_name(key) in {"eventcode", "eventid", "eventrecordid"}:
            try:
                return int(float(value))
            except ValueError:
                continue
    return None


def _origin_uid(text: str) -> int | None:
    for match in re.finditer(r"(?i)\b(?:auid|euid|uid)=(\d+)", text):
        uid = int(match.group(1))
        if uid:
            return uid
    return None


def _auth_escalation(text: str) -> str | None:
    """Recognize su/sudo-to-root from a non-root origin, or with a sensitive target."""
    if not (_SUDO_MARK.search(text) and _ROOT_TARGET.search(text)):
        return None
    origin = _origin_uid(text)
    if origin is not None and origin < 1000:
        return "auth_privilege_escalation"
    if _SENSITIVE_PATH.search(text):
        return "auth_privilege_escalation"
    return None


def _cell_tokens(value: str) -> list[str]:
    text = value.strip()
    if text.startswith("[") and text.endswith("]"):
        try:
            loaded = json.loads(text)
        except json.JSONDecodeError:
            loaded = None
        if isinstance(loaded, list):
            return [str(item).strip() for item in loaded if str(item).strip()]
    return [part.strip() for part in text.splitlines() if part.strip()]


def _record_bind(binds: dict[str, int], name: str, uid: int) -> None:
    key = name.strip().casefold()
    if not key or key in {"root", "unset", "unknown"} or key in _PLACEHOLDER_ACCOUNTS:
        return
    prior = binds.get(key)
    if prior is None:
        binds[key] = uid
    elif prior != uid:
        binds[key] = -1


def _binds_from_text(text: str, binds: dict[str, int]) -> None:
    for match in _BIND_NAME_UID.finditer(text):
        _record_bind(binds, match.group("name"), int(match.group("uid")))
    for match in _BIND_PASSWD.finditer(text):
        _record_bind(binds, match.group("name"), int(match.group("uid")))
    found: dict[str, tuple[set[str], set[int]]] = {}
    for match in _BIND_AUDIT_ID.finditer(text):
        names, nums = found.setdefault(match.group("kind").casefold(), (set(), set()))
        if match.group("name"):
            names.add(match.group("name"))
        elif match.group("num"):
            nums.add(int(match.group("num")))
    for names, nums in found.values():
        if len(names) == 1 and len(nums) == 1:
            _record_bind(binds, next(iter(names)), next(iter(nums)))


def _binds_from_fields(fields: dict[str, str], binds: dict[str, int]) -> None:
    by_leaf: dict[str, str] = {}
    for key, value in fields.items():
        leaf = _leaf_name(key)
        token = value.strip()
        if leaf not in by_leaf and token:
            by_leaf[leaf] = token
    for name_leaf, id_leaf in _ID_FIELD_PAIRS:
        name = by_leaf.get(name_leaf, "")
        uid_text = by_leaf.get(id_leaf, "")
        if name and not name.isdigit() and uid_text.isdigit():
            _record_bind(binds, name, int(uid_text))


def _estate_name_uids(references: dict[str, dict[str, Any]]) -> dict[str, int]:
    """Names paired with a uid by this row set (passwd, pam, audit id, or id fields)."""
    binds: dict[str, int] = {}
    for reference in references.values():
        if not isinstance(reference, dict):
            continue
        row = reference.get("raw_row")
        if not isinstance(row, dict):
            row = reference.get("row")
        if not isinstance(row, dict) or row.get("_casefile_summary") or row.get("derived"):
            continue
        text, fields = _rows_text(row)
        _binds_from_text(text, binds)
        _binds_from_fields(fields, binds)
    return {name: uid for name, uid in binds.items() if uid >= 0}


def _account_uid(value: str, binds: dict[str, int]) -> int | None:
    text = value.strip()
    if text.isdigit():
        return int(text)
    return binds.get(text.casefold())


def _service_identity(value: str, binds: dict[str, int]) -> bool:
    """Service/system initiator: uid 1..999, an estate mapping to one, or a well-known name."""
    name = value.strip()
    folded = name.casefold()
    if not name or folded in _PLACEHOLDER_ACCOUNTS or folded in {"root", "0"}:
        return False
    uid = _account_uid(name, binds)
    if uid == 0:
        return False
    if uid is not None and 0 < uid < 1000:
        return True
    return folded in _SERVICE_ACCOUNT_NAMES and uid is None


def _system_session(text: str, fields: dict[str, str]) -> bool:
    """Cron and other system-daemon sessions are not a privilege transition."""
    if _SYSTEM_SESSION_MARK.search(text):
        return True
    for key, value in fields.items():
        if _leaf_name(key) not in {"app", "exe", "comm", "process", "process_name", "processname"}:
            continue
        token = value.strip().strip('"').casefold().rsplit("/", 1)[-1]
        if token in _SYSTEM_SESSION_NAMES:
            return True
    return False


def _labeled_values(fields: dict[str, str], leaf: str) -> list[str]:
    prefixed = f"authentication.{leaf}"
    chosen = [value for key, value in fields.items() if key.casefold() == prefixed]
    if not chosen:
        chosen = [value for key, value in fields.items() if _leaf_name(key) == leaf]
    tokens: list[str] = []
    for value in chosen:
        tokens.extend(_cell_tokens(value))
    return tokens


def _auth_action_success(fields: dict[str, str]) -> bool:
    saw = False
    for key, value in fields.items():
        if _leaf_name(key) not in _ORIGIN_STATUS_LEAVES:
            continue
        for token in _cell_tokens(value):
            clean = token.casefold()
            if clean in _AUDIT_FAILURE:
                return False
            if clean in _AUDIT_SUCCESS:
                saw = True
    return saw


def _cim_service_transition(text: str, fields: dict[str, str], binds: dict[str, int]) -> str | None:
    """Cited CIM Authentication success from a service src_user into a different user."""
    if not any(key.casefold().startswith("authentication.") for key in fields):
        return None
    if _system_session(text, fields) or not _auth_action_success(fields):
        return None
    sources = _labeled_values(fields, "src_user")
    targets = _labeled_values(fields, "user")
    for src in sources:
        if not _service_identity(src, binds):
            continue
        src_uid = _account_uid(src, binds)
        for user in targets:
            if user.casefold() in _PLACEHOLDER_ACCOUNTS or _service_identity(user, binds):
                continue
            user_uid = _account_uid(user, binds)
            same = src.casefold() == user.casefold() or (
                src_uid is not None and user_uid is not None and src_uid == user_uid
            )
            if not same:
                return _SERVICE_TRANSITION
    return None


def _service_transition_target(
    target: str, target_uid: int | None, initiator: str, initiator_uid: int
) -> bool:
    """Target interactive or privileged, and a different account from the initiator."""
    if initiator and target.casefold() == initiator.casefold():
        return False
    if target_uid is None:
        return True
    return target_uid != initiator_uid and (target_uid == 0 or target_uid >= 1000)


def _audit_service_transition(text: str) -> str | None:
    """Successful su/sudo auth or session audit row whose process ran as a service uid."""
    for match in _INITIATOR_UID.finditer(text):
        uid = int(match.group(1))
        if 0 < uid < 1000:
            return "service_account_privilege_transition"
    return None


def _windows_service_transition(fields: dict[str, str]) -> str | None:
    """Service identity opening an interactive logon for a different account."""
    if _event_code(fields) != 4624:
        return None
    cells = {_leaf_name(key): fields[key].strip().casefold() for key in fields}
    subject = cells.get("subjectusername", "")
    if cells.get("subjectusersid") not in _WIN_SERVICE_SIDS and not _APPPOOL_SUBJECT.match(subject):
        return None
    target = cells.get("targetusername", "")
    if not target or target == subject or target.endswith("$"):
        return None
    if cells.get("targetusersid") in _WIN_SERVICE_TARGET_SIDS:
        return None
    try:
        logon_type = int(cells.get("logontype", ""))
    except ValueError:
        return None
    return "service_account_privilege_transition" if logon_type in _WIN_INTERACTIVE_LOGON else None


def _service_transition_effect(
    text: str, fields: dict[str, str], name_uids: dict[str, int] | None = None
) -> str | None:
    """Service/system account completing a session into another non-system account."""
    if _system_session(text, fields):
        return None
    if (
        _AUDIT_AUTH_TYPE.search(text)
        and _AUDIT_ACCT.search(text)
        and _SUDO_MARK.search(text)
        and _audit_result(text, fields) == "success"
    ):
        return _audit_service_transition(text)
    match = _PAM_SESSION_OPEN.search(text)
    if match and 0 < int(match.group("by")) < 1000:
        tuid = match.group("tuid")
        target_uid = int(tuid) if tuid else None
        initiator_name = str(match.group("by_name") or "").strip()
        if _service_transition_target(
            match.group("target"), target_uid, initiator_name, int(match.group("by"))
        ):
            return "service_account_privilege_transition"
    windows = _windows_service_transition(fields)
    if windows:
        return windows
    return _cim_service_transition(text, fields, name_uids or {})


def _network_effect(row: dict[str, Any], text: str, fields: dict[str, str]) -> str | None:
    if _METADATA_HOST in text:
        return "cloud_metadata_access"
    if not any(_DEST_FIELD.search(key) for key in fields):
        return None
    code = _event_code(fields)
    sourcetype = str(row.get("sourcetype", "")).casefold()
    sensor = sourcetype.startswith(("stream:", "suricata", "zeek")) or "eve.json" in sourcetype
    if code != 3 and not sensor:
        return None
    process_values = " ".join(value for key, value in fields.items() if _PROCESS_FIELDS.search(key))
    if _INTERPRETER.search(process_values):
        return "suspicious_process_network_connection"
    return None


def _osquery_command(row: dict[str, Any], fields: dict[str, str]) -> str | None:
    if "osquery" not in str(row.get("sourcetype", "")).casefold():
        return None
    if any(
        value.strip() and _leaf_name(key) in {"cmd", "command", "cmdline"}
        for key, value in fields.items()
    ):
        return "command_execution"
    return None


def _telemetry_class_effect(
    row: dict[str, Any],
    text: str,
    fields: dict[str, str],
    decoded: str,
    name_uids: dict[str, int] | None = None,
) -> str | None:
    """Recognize effect rows across Windows, Linux, cloud, network and osquery telemetry."""
    code = _event_code(fields)
    if code in _WMI_CODES and _WMI_MARKER.search(" ".join(fields) + " " + decoded):
        return "wmi_persistence_object"
    if code in _ACCOUNT_CODES:
        return "account_manipulation"
    for key, value in fields.items():
        if _leaf_name(key) == "eventname" and value.strip().casefold() in _NOTABLE_CLOUD_APIS:
            return "notable_cloud_api_call"
    network = _network_effect(row, text, fields)
    if network:
        return network
    escalation = _auth_escalation(text)
    if escalation:
        return escalation
    service = _service_transition_effect(text, fields, name_uids)
    if service:
        return service
    return _osquery_command(row, fields)


def _row_shows_effect(
    row: dict[str, Any],
    decoded: str = "",
    process_create: bool = False,
    name_uids: dict[str, int] | None = None,
) -> str | None:
    text, fields = _rows_text(row, decoded)
    audit_effect = _audit_command_effect(text, fields, decoded)
    if audit_effect is not None:
        return audit_effect if audit_effect else None
    lower = text.casefold()
    field_names = " ".join(fields)
    if _row_has_successful_principal(fields):
        return (
            _auth_escalation(text)
            or _service_transition_effect(text, fields, name_uids)
            or "successful_auth_or_api_with_principal"
        )
    if (process_create or _EXECUTION.search(lower)) and _PROCESS_FIELDS.search(field_names):
        command = (
            " ".join(
                value
                for key, value in fields.items()
                if _PROCESS_FIELDS.search(key) and not re.search(r"(?i)parent", key)
            )
            + " "
            + decoded
        )
        if _CREDENTIAL_READ.search(command):
            return "credential_file_read"
        if _FILE_WRITE.search(command):
            return "file_write"
        if command.strip():
            return "process_create_execution"
    event = " ".join(
        f"{key}={value}"
        for key, value in fields.items()
        if re.search(r"(?i)(?:eventid|eventcode|action|operation|recordtype|eventtype)", key)
    )
    object_fields = " ".join(
        f"{key}={value}"
        for key, value in fields.items()
        if re.search(r"(?i)(?:task|service|consumer|binding|registry|object|target|path|key)", key)
    )
    created = bool(
        re.search(
            r"(?i)(?:create|created|install|installed|new|4698|7045|eventid=12|eventcode[=: ]+12(?!\d))",
            event,
        )
    )
    if created and _PERSISTENCE.search(object_fields):
        return "persistence_object_created"
    operation = " ".join(
        value
        for key, value in fields.items()
        if re.search(r"(?i)(?:action|operation|eventtype|eventid|eventcode|accesses?)", key)
    )
    target = " ".join(
        value for key, value in fields.items() if re.search(r"(?i)(?:file|path|target)", key)
    )
    if re.search(r"(?i)(?:write|create|created|modified|\b11\b)", operation) and target:
        return "file_write"
    class_effect = _telemetry_class_effect(row, text, fields, decoded, name_uids)
    if class_effect:
        return class_effect
    return None


def effect_predicate(
    answer: dict[str, Any],
    references: dict[str, dict[str, Any]],
    entity_type: str | None = None,
    entity: str | None = None,
) -> dict[str, Any]:
    """Require a cited lead row to show a concrete effect in event cells."""
    checked: list[str] = []
    derived_parents = (
        {
            str(item.get("source_row_id"))
            for item in answer.get("indicators_and_techniques", [])
            if isinstance(item, dict) and item.get("derived") and item.get("source_row_id")
        }
        if isinstance(answer.get("indicators_and_techniques", []), list)
        else set()
    )
    deferred: tuple[str, list[str]] | None = None
    for row_id in sorted(_cited_row_ids(answer)):
        reference = references.get(row_id)
        if not isinstance(reference, dict):
            continue
        if entity_type and reference.get("entity_type") != entity_type:
            continue
        if entity and str(reference.get("entity", "")).casefold() != entity.casefold():
            continue
        effect = _cited_row_effect(row_id, reference, references, derived_parents, checked)
        if not effect:
            continue
        if effect == "successful_auth_or_api_with_principal":
            if deferred is None:
                deferred = (effect, sorted(set(checked)))
            continue
        if deferred is not None and effect not in {
            "auth_privilege_escalation",
            "service_account_privilege_transition",
        }:
            return {"passed": True, "effect": deferred[0], "row_ids": deferred[1]}
        return {"passed": True, "effect": effect, "row_ids": sorted(set(checked))}
    if deferred is not None:
        return {"passed": True, "effect": deferred[0], "row_ids": deferred[1]}
    unexpected = _unexpected_origin_effect(answer, references, entity_type, entity)
    if unexpected:
        return {"passed": True, "effect": unexpected[0], "row_ids": unexpected[1]}
    return {"passed": False, "effect": None, "row_ids": sorted(set(checked))}


def _cited_row_effect(
    row_id: str,
    reference: dict[str, Any],
    references: dict[str, dict[str, Any]],
    derived_parents: set[str],
    checked: list[str],
) -> str | None:
    """Evaluate one cited row for a concrete effect using ``raw_row`` (fallback ``row``) plus any decoded payload."""
    row = reference.get("raw_row")
    if not isinstance(row, dict):
        row = reference.get("row")
    if not isinstance(row, dict) or row.get("_casefile_summary"):
        return None
    if row_id in derived_parents and not row.get("derived"):
        child = references.get(f"{row_id}.dec")
        if isinstance(child, dict) and isinstance(child.get("row"), dict):
            reference = child
            row = child["row"]
            checked.append(f"{row_id}.dec")
    checked.append(row_id)
    decoded = ""
    source = reference
    if row.get("derived"):
        parent_id = str(row.get("parent_row_id", ""))
        parent = references.get(parent_id)
        if not parent or not isinstance(parent.get("row"), dict):
            return None
        decoded = str(row.get("decoded_text", ""))
        row = parent["row"]
        source = parent
        checked.append(parent_id)
    else:
        decoded_row = decode_row(row)
        if decoded_row:
            decoded = decoded_row[1].get("decoded_text", "")
    process_create = str(source.get("section", "")) == "Endpoint.Processes evidence"
    return _row_shows_effect(row, decoded, process_create, _estate_name_uids(references))


def _origin_actors(fields: dict[str, str]) -> set[str]:
    """Principal identities in a row, splitting provider ARNs into role and session segments."""
    actors: set[str] = set()
    for key in sorted(fields):
        if _leaf_name(key) not in _ORIGIN_ACTOR_LEAVES:
            continue
        clean = fields[key].strip().casefold()
        if not clean:
            continue
        actors.add(clean)
        if "arn:" not in clean or "/" not in clean:
            continue
        actors.add(clean.rsplit("/", 1)[-1])
        _, _, session = clean.partition("assumed-role/")
        if session:
            role, _, name = session.partition("/")
            actors.add(f"assumed-role/{role}")
            actors.add(role)
            if name:
                actors.add(name)
    return actors


def _origin_value(fields: dict[str, str]) -> str:
    for key in sorted(fields):
        if _leaf_name(key) in _ORIGIN_SOURCE_LEAVES:
            value = fields[key].strip()
            if value:
                return value
    return ""


def _origin_class(value: str, fields: dict[str, str]) -> str:
    """Generic origin class: provider service (named or attributed), private network, external IP."""
    for key in sorted(fields):
        if _leaf_name(key) == "invokedby" and fields[key].strip():
            return "provider_service"
    host = value.strip().casefold()
    if host.count(":") == 1:
        host = host.rsplit(":", 1)[0]
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "provider_service"
    if ip.is_private:
        return "private_network"
    return "external_ip"


_WORKLOAD_SESSION = re.compile(r"/(?:i-[0-9a-f]{8,17}|aws:ec2-instance)(?:/|$)")


def _binds_role_session(fields: dict[str, str]) -> bool:
    for key in sorted(fields):
        leaf = _leaf_name(key)
        clean = fields[key].strip().casefold()
        if not clean:
            continue
        # Workload sessions only: a person assuming a role from a laptop is ordinary;
        # an instance's own role session acting from outside the provider is not.
        if (
            leaf in _ORIGIN_ACTOR_LEAVES
            and "assumed-role" in clean
            and _WORKLOAD_SESSION.search(clean)
        ):
            return True
    return False


def _row_outcome_success(text: str, fields: dict[str, str]) -> bool:
    """True when the row's own outcome cells show success and no failure marker."""
    audit = _audit_result(text, fields)
    code = ""
    outcome = ""
    for key in sorted(fields):
        leaf = _leaf_name(key)
        clean = fields[key].strip().casefold()
        if leaf in _ORIGIN_CODE_LEAVES:
            if clean in {"success", "succeeded", "successful"}:
                code = code or "success"
            elif clean not in _ORIGIN_OK_CODES:
                code = "failed"
        if leaf in _ORIGIN_STATUS_LEAVES and clean in _AUDIT_FAILURE:
            outcome = "failed"
        elif leaf in _ORIGIN_STATUS_LEAVES and clean in _AUDIT_SUCCESS:
            outcome = outcome or "success"
    return "failed" not in (audit, code, outcome) and "success" in (audit, code, outcome)


def _origin_sessions(
    answer: dict[str, Any],
    references: dict[str, dict[str, Any]],
    entity_type: str | None,
    entity: str | None,
) -> tuple[set[str], dict[str, dict[str, Any]]]:
    """Cited rows' principal-origin sessions, plus actor values seen on role-binding rows."""
    role_actors: set[str] = set()
    sessions: dict[str, dict[str, Any]] = {}
    for row_id in sorted(_cited_row_ids(answer)):
        reference = references.get(row_id)
        if not isinstance(reference, dict):
            continue
        if entity_type and reference.get("entity_type") != entity_type:
            continue
        if entity and str(reference.get("entity", "")).casefold() != entity.casefold():
            continue
        row = reference.get("raw_row")
        if not isinstance(row, dict):
            row = reference.get("row")
        if not isinstance(row, dict) or row.get("derived") or row.get("_casefile_summary"):
            continue
        text, fields = _rows_text(row)
        actors = _origin_actors(fields)
        if not actors:
            continue
        bound = _binds_role_session(fields)
        if bound:
            role_actors |= actors
        origin = _origin_value(fields)
        if not origin:
            continue
        sessions[str(row_id)] = {
            "row_id": str(row_id),
            "actors": actors,
            "origin": origin.casefold(),
            "origin_class": _origin_class(origin, fields),
            "success": _row_outcome_success(text, fields),
            "role_bound": bound,
        }
    return role_actors, sessions


def _unexpected_origin_effect(
    answer: dict[str, Any],
    references: dict[str, dict[str, Any]],
    entity_type: str | None,
    entity: str | None,
) -> tuple[str, list[str]] | None:
    """Detect role use from an external IP or successful principal use from a new origin."""
    role_actors, sessions = _origin_sessions(answer, references, entity_type, entity)
    for item in sessions.values():
        related = [
            other
            for other in sessions.values()
            if other is not item and other["actors"] & item["actors"]
        ]
        if (item["role_bound"] or item["actors"] & role_actors) and item[
            "origin_class"
        ] == "external_ip":
            return "credential_used_from_unexpected_origin", sorted(
                {item["row_id"], *(other["row_id"] for other in related)}
            )
        if not item["success"]:
            continue
        successes = [other for other in related if other["success"]]
        if item["origin"] in {other["origin"] for other in successes}:
            continue
        if (
            len(successes) >= 2
            and len({other["origin_class"] for other in successes}) == 1
            and successes[0]["origin_class"] != item["origin_class"]
        ):
            return "credential_used_from_unexpected_origin", sorted(
                {item["row_id"], *(other["row_id"] for other in successes)}
            )
    return None


def _observation_signature(effect: str, row: dict[str, Any], decoded: str) -> str:
    """Canonical text of one effect, ignoring per-event time and GUID noise."""
    parts: list[str] = []
    for key, value in row.items():
        leaf = _leaf_name(str(key))
        if leaf in _OBSERVATION_VOLATILE:
            continue
        text = str(value)
        if leaf == "_raw":
            text = _TIMESTAMP_TOKEN.sub("<time>", _GUID_TOKEN.sub("<guid>", text))
        parts.append(f"{leaf}={text}")
    parts.append(f"decoded={decoded}")
    return effect + "\n" + "\n".join(sorted(parts))


def _ledger_row_ids(entry: dict[str, Any]) -> list[str]:
    row_id = str(entry.get("row_id", ""))
    duplicates = entry.get("duplicate_row_ids")
    extra = [str(item) for item in duplicates] if isinstance(duplicates, list) else []
    return [row_id, *extra] if row_id else extra


def _observation_group_key(effect: str, row: dict[str, Any]) -> tuple[str, str, str]:
    """Group key (effect class on the same actor and object) plus its actor and object."""
    actor = object_ = ""
    for key in sorted(row):
        leaf = _leaf_name(key)
        value = str(row.get(key, "")).strip()
        if not value or leaf in _OBSERVATION_VOLATILE:
            continue
        if not actor and leaf in _GROUP_ACTOR_LEAVES:
            actor = value.casefold()[:120]
        elif not object_ and leaf in _GROUP_OBJECT_LEAVES:
            object_ = value.casefold()[:120]
        if actor and object_:
            break
    if not actor and not object_:
        return "", "", ""
    return f"{effect}|actor={actor}|object={object_}", actor, object_


def _ledger_group_ids(ledger: list[dict[str, Any]]) -> dict[str, str]:
    ids: dict[str, str] = {}
    for entry in ledger:
        key = str(entry.get("_group_key") or f"\0{entry.get('row_id')}")
        ids.setdefault(key, str(entry.get("group") or f"G{len(ids) + 1}"))
    return ids


def _group_entries(ledger: list[dict[str, Any]], entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Ledger entries sharing the entry's observation group."""
    key = str(entry.get("_group_key") or "")
    if not key:
        return [entry]
    return [item for item in ledger if item.get("_group_key") == key]


def _observation_buckets(ledger: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for entry in ledger:
        key = str(entry.get("_group_key") or f"\0{entry.get('row_id')}")
        buckets.setdefault(key, []).append(entry)
    return list(buckets.items())


def _open_observation_groups(
    ledger: list[dict[str, Any]],
    hypotheses: list[str] | None = None,
    new_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Open observation groups, rarest first; resolved groups are not re-presented."""
    context_text = "\n".join(hypotheses or []).casefold()
    fresh = new_ids or set()
    buckets = _observation_buckets(ledger)
    shares: dict[str, int] = {}
    for key, entries in buckets:
        actor = str(entries[0].get("actor") or "")
        object_ = str(entries[0].get("object") or "")
        shares[key] = sum(
            1
            for other_key, other in buckets
            if other_key != key
            and (
                (bool(actor) and str(other[0].get("actor") or "") == actor)
                or (bool(object_) and str(other[0].get("object") or "") == object_)
            )
        )
    ranked: list[tuple[tuple[int, int, int, int], dict[str, Any], bool, bool]] = []
    for index, (key, entries) in enumerate(buckets):
        first = entries[0]
        seen: set[str] = set()
        row_ids: list[str] = []
        for entry in entries:
            for row_id in _ledger_row_ids(entry):
                if row_id not in seen:
                    seen.add(row_id)
                    row_ids.append(row_id)
        linked = first.get("evidence_row_ids")
        if isinstance(linked, list):
            for row_id in linked:
                if str(row_id) not in seen:
                    seen.add(str(row_id))
                    row_ids.append(str(row_id))
        effect_class = str(first.get("effect_class") or "")
        actor = str(first.get("actor") or "")
        object_ = str(first.get("object") or "")
        item = {
            "group": str(first.get("group") or f"G{index + 1}"),
            "effect_class": effect_class,
            "actor": actor,
            "object": object_,
            "row_ids": row_ids,
        }
        if first.get("question"):
            item["question"] = str(first.get("question"))
        item.update(_counterpart_group_context(first))
        named_hit = bool(
            (bool(effect_class) and effect_class in context_text)
            or (bool(actor) and actor in context_text)
            or (bool(object_) and object_ in context_text)
        )
        open_group = any(entry.get("disposition") == "unaddressed" for entry in entries)
        ranked.append(
            (
                (len(row_ids), 0 if named_hit else 1, -shares[key], index),
                item,
                open_group,
                bool(fresh & set(row_ids)),
            )
        )
    order = sorted(ranked, key=lambda item: item[0])
    open_groups = [item for _key, item, open_group, _new in order if open_group]
    new_groups = [item for _key, item, open_group, new in order if open_group and new]
    return open_groups, new_groups


def _discover_observations(
    pack: EvidencePack, ledger: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Add code-classified consequential rows to the ledger; return new distinct entries."""
    known = {str(entry.get("_signature")): entry for entry in ledger}
    known_ids = {row_id for entry in ledger for row_id in _ledger_row_ids(entry)}
    group_ids = _ledger_group_ids(ledger)
    added: list[dict[str, Any]] = []
    references = pack.references
    for row_id, reference in references.items():
        if str(row_id) in known_ids or not isinstance(reference, dict):
            continue
        row = reference.get("row")
        if not isinstance(row, dict) or row.get("derived") or row.get("_casefile_summary"):
            continue
        effect = _cited_row_effect(str(row_id), reference, references, set(), [])
        if not effect:
            continue
        source = reference.get("raw_row")
        source = source if isinstance(source, dict) else row
        decoded_row = decode_row(source)
        decoded = str(decoded_row[1].get("decoded_text", "")) if decoded_row else ""
        signature = hashlib.sha256(
            _observation_signature(effect, source, decoded).encode("utf-8", "replace")
        ).hexdigest()
        existing = known.get(signature)
        if existing is not None:
            existing.setdefault("duplicate_row_ids", []).append(str(row_id))
            known_ids.add(str(row_id))
            continue
        group_key, actor, object_ = _observation_group_key(effect, source)
        entry: dict[str, Any] = {
            "row_id": str(row_id),
            "effect_class": effect,
            "duplicate_row_ids": [],
            "disposition": "unaddressed",
            "_signature": signature,
            "_group_key": group_key,
            "group": group_ids.setdefault(group_key or f"\0{row_id}", f"G{len(group_ids) + 1}"),
            "actor": actor,
            "object": object_,
        }
        ledger.append(entry)
        known[signature] = entry
        known_ids.add(str(row_id))
        added.append(entry)
    return added


_PEER_SOURCE_LEAVES = _ORIGIN_SOURCE_LEAVES | {"c_ip", "cip", "sourcehostname"}
_ELSEWHERE_LEAVES = frozenset(
    {
        "dest",
        "dest_ip",
        "destip",
        "destinationip",
        "destinationhostname",
        "dhost",
        "dest_host",
        "host",
        "hostname",
        "servicename",
    }
)
_FAMILY_RANK = {"web": 0, "auth": 1, "ids": 2, "flow": 3, "dns": 4}
_PAIR_SECTION_NAME = "Network destination first-seen comparison"
_OPEN_QUESTION_CAP = 8
_PAIR_CONTRAST_CAP = 3
_PAIR_ROW_CAP = 2
_COUNTERPART_CAP = 3
_COUNTERPART_MIN_ROWS = 2
_COUNTERPART_ROW_CAP = 3
_SHARED_SOURCE_FLOOR = 3
_SHARED_SOURCE_SHARE = 0.5
_PEAK_SHARE = 0.1
_CENSUS_SUMMARY_CAP = 8
_UNTIMED_GAP = 1 << 53


def _new_seed_entry(
    counter: list[int],
    effect_class: str,
    question: str,
    group_key: str,
    actor: str = "",
    object_: str = "",
) -> dict[str, Any]:
    number = counter[0]
    counter[0] += 1
    text = question[:400]
    return {
        "row_id": f"Q{number}",
        "effect_class": effect_class,
        "question": text,
        "reason": text,
        "duplicate_row_ids": [],
        "disposition": "unaddressed",
        "group": f"Q{number}",
        "actor": actor[:120],
        "object": object_[:120],
        "_group_key": group_key,
    }


def _seed_lead_questions(
    lead: dict[str, Any] | None, ledger: list[dict[str, Any]], counter: list[int]
) -> None:
    """Carry a hunt lead's hypotheses and contrasts into the ledger as open questions."""
    for hypothesis in (lead or {}).get("hypotheses", [])[:_OPEN_QUESTION_CAP]:
        if not isinstance(hypothesis, dict):
            continue
        statement = str(hypothesis.get("statement") or "").strip()
        if not statement:
            continue
        contrast = str(hypothesis.get("contrast") or "").strip()
        entry = _new_seed_entry(
            counter,
            "lead_open_question",
            statement,
            f"lead_question|{statement[:120]}",
        )
        if contrast:
            entry["contrast"] = contrast
        ledger.append(entry)


def _pair_contrast_text(row: dict[str, Any]) -> str | None:
    """Pair-level contrast for an estate-common destination row, or None when ordinary."""
    window_events = int(row.get("window_events") or 0)
    prior = int(row.get("prior_7d_events") or 0)
    if row.get("first_seen_in_window"):
        return f"first seen in this window with {window_events} events"
    if (
        prior >= 1
        and window_events >= WITHIN_BURST_MIN_EVENTS
        and window_events >= WITHIN_BURST_FACTOR * prior
    ):
        return f"{window_events} events in-window vs {prior} in the prior 7 days"
    if not row.get("history_complete") and window_events >= WITHIN_BURST_MIN_EVENTS:
        return f"{window_events} events in-window with no completed prior-window pair comparison"
    return None


def _seed_pair_contrasts(
    pack: EvidencePack, ledger: list[dict[str, Any]], counter: list[int]
) -> None:
    """Observation for estate-common destinations whose (entity, destination) pair is bursty or new."""
    section = next((s for s in pack.sections if s.name == _PAIR_SECTION_NAME), None)
    if section is None:
        return
    picked: list[tuple[int, dict[str, Any], str]] = []
    for row in section.rows:
        if not isinstance(row, dict):
            continue
        try:
            hosts = int(row.get("estate_hosts") or 0)
        except (TypeError, ValueError):
            continue
        if hosts <= 2:
            continue
        text = _pair_contrast_text(row)
        if text:
            picked.append((int(row.get("window_events") or 0), row, text))
    picked.sort(key=lambda item: -item[0])
    for _events, row, text in picked[:_PAIR_CONTRAST_CAP]:
        destination = str(row.get("destination", ""))
        current_rows = row.get("current_rows")
        entry = _new_seed_entry(
            counter,
            "pair_level_contrast",
            (
                f"{destination!r} is estate-common (seen from {row.get('estate_hosts')} estate "
                f"hosts), and the {pack.entity!r} pair shows {text} - pair-level contrast, the "
                "destination-level baseline does not cover this pair"
            ),
            f"pair_contrast|{destination.casefold()[:120]}",
            actor=pack.entity,
            object_=destination,
        )
        if isinstance(current_rows, list):
            entry["duplicate_row_ids"] = [str(row_id) for row_id in current_rows[:_PAIR_ROW_CAP]]
        ledger.append(entry)


def _peer_values(cell: Any) -> list[str]:
    values: list[str] = []
    for item in _cell_items(cell):
        for piece in item.split(","):
            piece = piece.strip().strip("'\"")
            if piece:
                values.append(piece)
    return values


def _same_host_name(a: str, b: str) -> bool:
    """Short-name versus FQDN equality; IPs must match exactly."""
    if a.casefold() == b.casefold():
        return True
    for value in (a, b):
        try:
            ipaddress.ip_address(value)
            return False
        except ValueError:
            continue
    return a.split(".", 1)[0].casefold() == b.split(".", 1)[0].casefold()


def _is_seed_identity(value: str, pack: EvidencePack) -> bool:
    if _same_host_name(value, pack.entity):
        return True
    return any(value.casefold() == item.casefold() for item in pack.identity_values)


def _seed_counterparts(
    pack: EvidencePack, ledger: list[dict[str, Any]], counter: list[int]
) -> None:
    """Ledger the source-side entities that initiate activity toward the seed, strongest first."""
    counts: dict[str, dict[str, Any]] = {}
    for row_id, reference in pack.references.items():
        row = reference.get("raw_row")
        row = row if isinstance(row, dict) else reference.get("row")
        if not isinstance(row, dict) or row.get("derived") or row.get("_casefile_summary"):
            continue
        for key, cell in row.items():
            if _leaf_name(str(key)) not in _PEER_SOURCE_LEAVES:
                continue
            for value in _peer_values(cell):
                folded = value.casefold()
                if folded in _PLACEHOLDER_ACCOUNTS or _is_seed_identity(value, pack):
                    continue
                entry = counts.setdefault(folded, {"value": value, "rows": []})
                if row_id not in entry["rows"]:
                    entry["rows"].append(row_id)
    picked = sorted(
        (item for item in counts.values() if len(item["rows"]) >= _COUNTERPART_MIN_ROWS),
        key=lambda item: -len(item["rows"]),
    )[:_COUNTERPART_CAP]
    for item in picked:
        entry = _new_seed_entry(
            counter,
            "counterpart_activity_unread",
            (
                f"counterpart {item['value']!r} initiated activity seen in {len(item['rows'])} "
                f"pack rows about {pack.entity!r}; its own in-window activity is unread - pivot "
                "to it at the hosts and services it touched"
            ),
            f"counterpart|{item['value'].casefold()[:120]}",
            actor=item["value"],
            object_=pack.entity,
        )
        entry["evidence_row_ids"] = [str(row_id) for row_id in item["rows"][:_COUNTERPART_ROW_CAP]]
        entry["pack_rows"] = len(item["rows"])
        ledger.append(entry)


def _counterpart_group_context(entry: dict[str, Any]) -> dict[str, Any]:
    """Pursuit notes the planner needs for one counterpart group."""
    if entry.get("effect_class") != "counterpart_activity_unread":
        return {}
    extra: dict[str, Any] = {
        "second_degree": entry.get("second_degree") or "not_expanded",
        "second_degree_reason": entry.get("second_degree_reason")
        or "no unresolved question required a further counterpart",
    }
    tried = entry.get("pivots_tried")
    if isinstance(tried, list) and tried:
        extra["pivots_tried"] = tried
    census = entry.get("census")
    if isinstance(census, list) and census:
        extra["census"] = census
    return extra


def _values_casefold(cell: Any) -> list[str]:
    return [item.casefold() for item in _peer_values(cell)]


def _row_own_activity(row: dict[str, Any], actor: str, pack: EvidencePack) -> bool:
    """True when the row shows the actor as the source at a host other than the seed."""
    source = False
    elsewhere = False
    for key, cell in row.items():
        leaf = _leaf_name(str(key))
        if leaf in _PEER_SOURCE_LEAVES and actor in _values_casefold(cell):
            source = True
        if leaf not in _ELSEWHERE_LEAVES:
            continue
        for item in _peer_values(cell):
            if item and item.casefold() != actor and not _is_seed_identity(item, pack):
                elsewhere = True
    return source and elsewhere


def _own_activity_ids(pack: EvidencePack, actor: str, prefix: str = "") -> list[str]:
    """Pack row ids (optionally only pivot-read P ids) showing the actor as source away from the seed."""
    folded = actor.casefold()
    found: list[str] = []
    for row_id, reference in pack.references.items():
        if prefix and not str(row_id).startswith(prefix):
            continue
        row = reference.get("raw_row") if isinstance(reference, dict) else None
        row = (
            row
            if isinstance(row, dict)
            else reference.get("row")
            if isinstance(reference, dict)
            else None
        )
        if not isinstance(row, dict) or row.get("derived") or row.get("_casefile_summary"):
            continue
        if _row_own_activity(row, folded, pack):
            found.append(str(row_id))
    return found


def _record_attempt(entry: dict[str, Any], attempt: dict[str, Any]) -> None:
    tried = entry.setdefault("pivots_tried", [])
    if isinstance(tried, list):
        tried.append(attempt)


def _unread_reason(entry: dict[str, Any]) -> str:
    tried = entry.get("pivots_tried")
    parts: list[str] = []
    for item in tried if isinstance(tried, list) else []:
        if not isinstance(item, dict):
            continue
        tool = str(item.get("tool") or "pivot")
        zero = item.get("zero_reason")
        detail = str(item.get("detail") or "")
        if zero:
            parts.append(f"{tool} {zero}" + (f" ({detail})" if detail else ""))
        else:
            parts.append(f"{tool} rows={item.get('rows_returned')}")
    if parts:
        return "; ".join(parts)[:400]
    reason = str(entry.get("reason") or "")
    return (reason or "planning ended before this counterpart's activity was read")[:400]


def _counterpart_receipt(ledger: list[dict[str, Any]] | None) -> dict[str, list[dict[str, Any]]]:
    """Pursued only when the counterpart's own rows were read; otherwise unread."""
    rows = []
    for entry in ledger or []:
        if (
            not isinstance(entry, dict)
            or entry.get("effect_class") != "counterpart_activity_unread"
        ):
            continue
        own = entry.get("own_row_ids")
        own_ids = [str(item) for item in own] if isinstance(own, list) else []
        pursued = entry.get("disposition") == "pivoted" and bool(own_ids)
        tried = entry.get("pivots_tried")
        census = entry.get("census")
        rows.append(
            {
                "entity": entry.get("actor"),
                "pack_rows": entry.get("pack_rows"),
                "status": "pursued" if pursued else "unread",
                "reason": (
                    f"read {len(own_ids)} "
                    f"{'row' if len(own_ids) == 1 else 'rows'} where this counterpart is the source "
                    "at a host or service other than the seed"
                    if pursued
                    else _unread_reason(entry)
                ),
                "pivots": list(tried) if isinstance(tried, list) else [],
                "own_row_ids": own_ids,
                **(
                    {"census": [item for item in census if isinstance(item, dict)]}
                    if isinstance(census, list) and census
                    else {}
                ),
                "second_degree": entry.get("second_degree") or "not_expanded",
                "second_degree_reason": entry.get("second_degree_reason")
                or "no unresolved question required a further counterpart",
            }
        )
    return {"counterparts": rows} if rows else {}


def _census_int(value: Any) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return 0


def _census_center(row: dict[str, str]) -> float | None:
    first = _cell_epoch(row.get("first_seen"))
    last = _cell_epoch(row.get("last_seen"))
    if first is None or last is None or first <= 0 or last <= 0:
        return None
    return (first + last) / 2


def _census_places(result: Any, pack: EvidencePack, actor: str) -> list[dict[str, Any]]:
    places: list[dict[str, Any]] = []
    for row in rows_from(result):
        family = str(row.get("casefile_family") or "").strip().casefold()
        dest = str(row.get("casefile_dest") or "").strip()
        events = _census_int(row.get("events"))
        if family not in _FAMILY_RANK or not dest or events <= 0:
            continue
        places.append(
            {
                "family": family,
                "dest": dest,
                "events": events,
                "dest_events": _census_int(row.get("dest_events")),
                "dest_sources": _census_int(row.get("dest_sources")),
                "first": _cell_epoch(row.get("first_seen")),
                "last": _cell_epoch(row.get("last_seen")),
                "center": _census_center(row),
                "at_seed": _is_seed_identity(dest, pack) or dest.casefold() == actor.casefold(),
                "plumbing": False,
            }
        )
    return places


def _flag_places(places: list[dict[str, Any]]) -> None:
    """Mark DNS and shared-infrastructure flow places: plumbing every host produces."""
    widest = max((place["dest_sources"] for place in places), default=0)
    for place in places:
        place["plumbing"] = place["family"] == "dns" or (
            place["family"] == "flow"
            and place["dest_sources"] >= _SHARED_SOURCE_FLOOR
            and place["dest_sources"] >= _SHARED_SOURCE_SHARE * widest
        )


def _seed_evidence_time(pack: EvidencePack) -> float:
    """Median kept-row time: the seed evidence the counterpart's peak should sit near."""
    epochs: list[float] = []
    for reference in pack.references.values():
        if not isinstance(reference, dict):
            continue
        row = reference.get("raw_row")
        row = row if isinstance(row, dict) else reference.get("row")
        if not isinstance(row, dict) or row.get("derived") or row.get("_casefile_summary"):
            continue
        epoch = _cell_epoch(row.get("_time"))
        if epoch is not None:
            epochs.append(epoch)
    if not epochs:
        return (pack.start + pack.end) / 2
    return sorted(epochs)[len(epochs) // 2]


def _rank_places(places: list[dict[str, Any]], anchor: float) -> list[dict[str, Any]]:
    """Readable places away from the seed: activity peaks first, then closest to the seed."""
    candidates = [place for place in places if not place["plumbing"] and not place["at_seed"]]
    total = sum(place["events"] for place in candidates)
    ranked: list[tuple[tuple[int, float, int, int, int, int], int, dict[str, Any]]] = []
    for order, place in enumerate(candidates):
        place["peak"] = place["events"] >= _PEAK_SHARE * total
        center = place["center"]
        gap = abs(float(center) - anchor) if center is not None else float(_UNTIMED_GAP)
        place["gap_seconds"] = int(gap) if center is not None else None
        key = (
            0 if place["peak"] else 1,
            gap,
            int(place["dest_sources"]),
            -int(place["events"]),
            _FAMILY_RANK.get(str(place["family"]), 9),
            order,
        )
        ranked.append((key, order, place))
    ranked.sort(key=lambda item: (item[0], item[1]))
    return [place for _key, _order, place in ranked]


def _census_summary(
    places: list[dict[str, Any]], chosen: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """Where the counterpart went, busiest first; kept even for places the read skipped."""
    summary: list[dict[str, Any]] = []
    for place in places[:_CENSUS_SUMMARY_CAP]:
        row: dict[str, Any] = {
            "family": place["family"],
            "dest": place["dest"],
            "events": place["events"],
            "dest_events": place["dest_events"],
            "dest_sources": place["dest_sources"],
            "at_seed": place["at_seed"],
            "plumbing": place["plumbing"],
            "peak": bool(place.get("peak")),
            "read": bool(
                chosen is not None
                and place["family"] == chosen["family"]
                and place["dest"] == chosen["dest"]
            ),
        }
        if place["first"] is not None and place["last"] is not None:
            row["first_seen"] = _iso_utc(place["first"])
            row["last_seen"] = _iso_utc(place["last"])
        if place.get("gap_seconds") is not None:
            row["gap_seconds"] = place["gap_seconds"]
        summary.append(row)
    return summary


def _no_place_reason(places: list[dict[str, Any]]) -> str:
    if not places:
        return "census returned no actor rows"
    plumbing = sum(1 for place in places if place["plumbing"])
    at_seed = sum(1 for place in places if place["at_seed"] and not place["plumbing"])
    parts: list[str] = []
    if plumbing:
        parts.append(f"{plumbing} DNS or shared-infrastructure places")
    if at_seed:
        parts.append(f"{at_seed} places at the seed")
    return "no readable place of its own: " + ", ".join(parts)


def _section_attempt(tool: str, section: Any, **extra: Any) -> dict[str, Any]:
    rows = len(section.rows)
    if rows:
        zero = None
    elif section.status == "budget_stopped":
        zero = "TRUNCATED"
    elif section.query_error or section.status == "error":
        zero = "QUERY_ERROR"
    else:
        zero = "NO_ROWS"
    attempt = {
        "tool": tool,
        "rows_returned": rows,
        "zero_reason": zero,
        "detail": str(section.query_error or section.error or "")[:160],
    }
    attempt.update(extra)
    return attempt


def _read_own_ids(pack: EvidencePack, section: Any, actor: str) -> list[str]:
    """Ids of rows the read kept that show the actor as the source away from the seed."""
    folded = actor.casefold()
    found: list[str] = []
    for row_id in getattr(section, "row_ids", None) or []:
        reference = pack.references.get(str(row_id))
        row = reference.get("raw_row") if isinstance(reference, dict) else None
        if isinstance(row, dict) and _row_own_activity(row, folded, pack):
            found.append(str(row_id))
    return found


def _read_counterpart_place(
    collector: EvidenceCollector,
    pack: EvidencePack,
    entry: dict[str, Any],
    actor: str,
    place: dict[str, Any],
) -> None:
    if not _pivot_budget_left(collector.budget):
        _record_attempt(
            entry,
            {
                "tool": "counterpart_activity",
                "family": place["family"],
                "dest": place["dest"],
                "rows_returned": 0,
                "zero_reason": "TRUNCATED",
                "detail": "pivot budget exhausted after the census",
            },
        )
        return
    section = collector._section(
        pack,
        f"Counterpart activity: {actor} {place['family']} {place['dest']}",
        counterpart_read_spl(
            pack.index, pack.start, pack.end, actor, str(place["family"]), str(place["dest"])
        ),
        row_cap=PIVOT_ROW_CAP,
        row_limit=PIVOT_ROW_CAP,
    )
    attempt = _section_attempt(
        "counterpart_activity",
        section,
        family=place["family"],
        dest=place["dest"],
        peak=bool(place.get("peak")),
    )
    own = _read_own_ids(pack, section, actor)
    if section.rows and not own:
        attempt["zero_reason"] = "NO_OWN_ACTIVITY"
        attempt["detail"] = "returned rows do not show this counterpart as the source elsewhere"
    _record_attempt(entry, attempt)
    if own:
        entry["disposition"] = "pivoted"
        entry["round"] = 0
        entry["own_row_ids"] = own[:PIVOT_ROW_CAP]


def _pursue_one(collector: EvidenceCollector, pack: EvidencePack, entry: dict[str, Any]) -> None:
    """Census one counterpart, then read the most representative place of its own activity."""
    actor = str(entry.get("actor") or "")
    entry["second_degree"] = "not_expanded"
    entry["second_degree_reason"] = "no unresolved question required a further counterpart"
    if not actor or not _pivot_budget_left(collector.budget):
        _record_attempt(
            entry,
            {
                "tool": "counterpart_census",
                "rows_returned": 0,
                "zero_reason": "TRUNCATED",
                "detail": "pivot budget exhausted before the census",
            },
        )
        return
    try:
        result = collector.query(
            counterpart_census_spl(pack.index, pack.start, pack.end, actor),
            row_limit=_CENSUS_CAP,
        )
    except BudgetReachedError:
        _record_attempt(
            entry,
            {
                "tool": "counterpart_census",
                "rows_returned": 0,
                "zero_reason": "TRUNCATED",
                "detail": "the query budget was reached",
            },
        )
        return
    places = _census_places(result, pack, actor)
    _flag_places(places)
    chosen = _rank_places(places, _seed_evidence_time(pack))[0] if places else None
    entry["census"] = _census_summary(places, chosen)
    if result.error and not places:
        _record_attempt(
            entry,
            {
                "tool": "counterpart_census",
                "rows_returned": 0,
                "zero_reason": "QUERY_ERROR",
                "detail": str(result.error)[:160],
            },
        )
        return
    if chosen is None:
        _record_attempt(
            entry,
            {
                "tool": "counterpart_census",
                "rows_returned": len(places),
                "zero_reason": "NO_ROWS",
                "detail": _no_place_reason(places),
            },
        )
        return
    _record_attempt(
        entry,
        {
            "tool": "counterpart_census",
            "family": chosen["family"],
            "dest": chosen["dest"],
            "events": chosen["events"],
            "dest_sources": chosen["dest_sources"],
            "peak": bool(chosen.get("peak")),
            "rows_returned": len(places),
            "zero_reason": None,
        },
    )
    _read_counterpart_place(collector, pack, entry, actor, chosen)


def _pursue_counterparts(
    collector: EvidenceCollector,
    pack: EvidencePack,
    ledger: list[dict[str, Any]],
) -> None:
    """One census and at most one activity read per counterpart, inside the pivot budget."""
    entries = [
        entry
        for entry in ledger
        if entry.get("effect_class") == "counterpart_activity_unread"
        and entry.get("disposition") == "unaddressed"
    ]
    for entry in entries:
        _pursue_one(collector, pack, entry)
    if entries:
        collector.refresh_result_summaries(pack)


def _mark_counterparts(
    ledger: list[dict[str, Any]],
    receipts: list[dict[str, Any]],
    round_number: int,
    pack: EvidencePack,
) -> None:
    """Close a counterpart only when a kept row is its own activity away from the seed."""
    for entry in ledger:
        if entry.get("effect_class") != "counterpart_activity_unread":
            continue
        if entry.get("disposition") != "unaddressed":
            continue
        actor = str(entry.get("actor") or "")
        folded = actor.casefold()
        for receipt in receipts:
            if _receipt_skipped(receipt):
                continue
            args = receipt.get("args")
            value = str(args.get("value", "")).casefold() if isinstance(args, dict) else ""
            if value != folded:
                continue
            attempt = {
                "tool": receipt.get("tool"),
                "rows_returned": receipt.get("rows_returned") or 0,
                "zero_reason": receipt.get("zero_reason"),
                "key": args.get("key") if isinstance(args, dict) else "",
            }
            _record_attempt(entry, attempt)
        own = _own_activity_ids(pack, actor, prefix="P")
        if not own:
            tried = entry.get("pivots_tried")
            if isinstance(tried, list):
                for attempt in tried:
                    if (
                        isinstance(attempt, dict)
                        and attempt.get("rows_returned")
                        and not attempt.get("zero_reason")
                        and attempt.get("tool") != "counterpart_census"
                    ):
                        attempt["zero_reason"] = "NO_OWN_ACTIVITY"
                        attempt["detail"] = (
                            "returned rows do not show this counterpart as the source elsewhere"
                        )
            continue
        entry["disposition"] = "pivoted"
        entry["round"] = round_number
        entry["own_row_ids"] = own[:PIVOT_ROW_CAP]


def _explains_row(row_id: str, references: dict[str, dict[str, Any]], own_ids: set[str]) -> bool:
    if not row_id or row_id in own_ids:
        return False
    reference = references.get(row_id)
    if not isinstance(reference, dict):
        return False
    row = reference.get("row")
    return isinstance(row, dict) and not row.get("_casefile_summary")


def _receipt_skipped(receipt: dict[str, Any]) -> bool:
    args = receipt.get("args")
    return isinstance(args, dict) and bool(args.get("skipped"))


def _mark_pivoted(
    ledger: list[dict[str, Any]],
    requests: list[PivotRequest],
    receipts: list[dict[str, Any]],
    round_number: int,
) -> None:
    pivoted = {
        request.row_id
        for request, receipt in zip(requests, receipts, strict=False)
        if not _receipt_skipped(receipt)
    }
    for entry in ledger:
        if entry.get("disposition") != "unaddressed":
            continue
        if entry.get("effect_class") == "counterpart_activity_unread":
            continue
        if not (set(_ledger_row_ids(entry)) & pivoted):
            continue
        for member in _group_entries(ledger, entry):
            if member.get("disposition") == "unaddressed":
                member["disposition"] = "pivoted"
                member["round"] = round_number


def _apply_observation_response(
    entry: dict[str, Any],
    item: dict[str, Any],
    references: dict[str, dict[str, Any]],
    round_number: int,
) -> None:
    disposition = str(item.get("disposition", "")).casefold()
    if disposition == "explained":
        explained_by = str(item.get("explained_by_row_id") or "").strip()
        if _explains_row(explained_by, references, set(_ledger_row_ids(entry))):
            entry["disposition"] = "explained"
            entry["explained_by_row_id"] = explained_by
            entry["round"] = round_number
    elif disposition == "unresolved":
        reason = str(item.get("reason") or "").strip()[:400]
        if reason:
            entry["disposition"] = "unresolved"
            entry["reason"] = reason
            entry["round"] = round_number


def _apply_observation_responses(
    ledger: list[dict[str, Any]],
    plan: dict[str, Any],
    references: dict[str, dict[str, Any]],
    requests: list[PivotRequest],
    receipts: list[dict[str, Any]],
    round_number: int,
    pack: EvidencePack,
) -> None:
    """Record how the planner addressed ledger observations this round."""
    _mark_pivoted(ledger, requests, receipts, round_number)
    _mark_counterparts(ledger, receipts, round_number, pack)
    by_row = {row_id: entry for entry in ledger for row_id in _ledger_row_ids(entry)}
    raw = plan.get("observation_responses")
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        entry = by_row.get(str(item.get("row_id", "")))
        if entry is None or entry.get("disposition") != "unaddressed":
            continue
        for member in _group_entries(ledger, entry):
            if member.get("disposition") == "unaddressed":
                _apply_observation_response(member, item, references, round_number)


def _public_ledger(ledger: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [
        {key: value for key, value in entry.items() if not str(key).startswith("_")}
        for entry in ledger or []
        if isinstance(entry, dict)
    ]


def _section_telemetry_class(section_name: Any) -> str | None:
    """Infer a telemetry class from a dense/aggregate section name that carries no sourcetype cell."""
    name = str(section_name or "")
    if name.startswith("Dense triage: "):
        rest = name[len("Dense triage: ") :].strip()
        return rest.split(None, 1)[0] if rest else None
    if name.startswith("Network destination") or name.startswith("Network_Traffic"):
        return "Network_Traffic"
    if name.startswith("Endpoint.Processes"):
        return "Endpoint.Processes"
    if name.startswith("Authentication"):
        return "Authentication"
    if name.startswith("Web"):
        return "Web"
    return None


def _row_telemetry_class(row_id: str, references: dict[str, dict[str, Any]]) -> str | None:
    """Telemetry class for one cited row: its sourcetype, disambiguated by producer metadata for generic formats."""
    reference = references.get(row_id, {})
    if not isinstance(reference, dict):
        return None
    row = reference.get("row", {})
    if isinstance(row, dict) and row.get("derived"):
        parent = references.get(str(row.get("parent_row_id", "")), {})
        if isinstance(parent, dict):
            reference = parent
            row = parent.get("row", {})
    if not isinstance(row, dict):
        return None
    sourcetype = str(row.get("sourcetype") or "")
    if not sourcetype:
        sourcetype = _section_telemetry_class(reference.get("section")) or ""
    if not sourcetype:
        return None
    if sourcetype.casefold() in _GENERIC_FORMAT_SOURCETYPES:
        for key in _PRODUCER_KEYS:
            val = row.get(key)
            if val and str(val).strip():
                return f"{sourcetype}:{str(val).strip().casefold()}"
    return sourcetype


def _confirmed_note(
    activity: str, citation_passed: bool, effect_passed: bool, corroborated: bool
) -> str | None:
    """Why `confirmed` is refused, or None when grounding accepts it."""
    if activity == "malicious_activity" and citation_passed and (effect_passed or corroborated):
        return None
    if not citation_passed:
        return "confirmed was downgraded because the citation gate did not pass"
    if activity != "malicious_activity":
        return "confirmed was downgraded because activity was not malicious_activity"
    return (
        "confirmed was downgraded because cited evidence showed neither a concrete effect "
        "nor cross-telemetry corroboration"
    )


def _likely_note(
    activity: str, citation_passed: bool, corroborated: bool, effect_passed: bool
) -> str | None:
    """Why `likely` is refused, or None when grounding accepts it."""
    if (
        activity in {"malicious_activity", "suspicious_activity"}
        and citation_passed
        and (corroborated or effect_passed)
    ):
        return None
    if not citation_passed:
        return "likely was downgraded because the citation gate did not pass"
    return "likely was downgraded because two lead sourcetypes did not cite the same action"


def _likely_supported(answer: dict[str, Any], references: dict[str, dict[str, Any]]) -> bool:
    by_value: dict[str, set[str]] = {}
    # Collect sourcetypes from indicators AND pivot rows cited in scope_and_pivots.
    # Pivot rows (P1..Pn) discovered via typed pivots are independent evidence
    # and must count toward the two-lead-sourcetypes check.
    items: list[dict[str, Any]] = list(answer.get("indicators_and_techniques") or [])
    items.extend(item for item in (answer.get("scope_and_pivots") or []) if isinstance(item, dict))
    for item in items:
        if not isinstance(item, dict):
            continue
        # Indicators cite a single source_row_id; pivots cite a list of row_ids.
        if "source_row_id" in item:
            row_ids = [str(item["source_row_id"])]
        elif "row_ids" in item and isinstance(item["row_ids"], list):
            row_ids = [str(rid) for rid in item["row_ids"]]
        else:
            continue
        value = str(item.get("value", "") or "").casefold()
        if not value:
            continue
        for row_id in row_ids:
            sourcetype = _row_telemetry_class(row_id, references)
            if sourcetype:
                by_value.setdefault(value, set()).add(sourcetype)
    return any(len(types) >= 2 for types in by_value.values())


def _assess(
    answer: dict[str, Any],
    references: dict[str, dict[str, Any]],
    entity_type: str,
    entity: str,
    citation_passed: bool,
) -> tuple[str, str, dict[str, Any], list[str]]:
    activity = str(answer.get("activity_assessment", "insufficient_evidence"))
    if activity not in _ACTIVITIES:
        activity = "insufficient_evidence"
    compromise = str(answer.get("compromise_assessment", "insufficient"))
    if compromise not in _COMPROMISE:
        compromise = "insufficient"
    effect = effect_predicate(answer, references, entity_type, entity)
    corroborated = _likely_supported(answer, references)
    failures: list[str] = []
    if activity == "insufficient_evidence":
        compromise = "insufficient"
    elif activity == "benign_activity":
        compromise = "none"
    elif compromise == "none":
        compromise = "attempted_or_unconfirmed"
    elif compromise == "confirmed":
        note = _confirmed_note(activity, citation_passed, bool(effect["passed"]), corroborated)
        if note:
            compromise = "attempted_or_unconfirmed"
            failures.append(note)
    elif compromise == "likely":
        note = _likely_note(activity, citation_passed, corroborated, bool(effect["passed"]))
        if note:
            compromise = "attempted_or_unconfirmed"
            failures.append(note)
    return activity, compromise, effect, failures


def _error_result(
    status: str,
    index: str,
    entity_type: str,
    entity: str,
    error: Exception,
    packs: list[EvidencePack],
    budget: QueryBudget,
    pivots_executed: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "index": index,
        "entity": {"type": entity_type, "value": entity},
        "error": str(error),
        "evidence_packs": [pack.public() for pack in packs],
        "cost": budget.cost(),
        "pivots_executed": list(pivots_executed or ()),
        **reader_diagnostics(budget),
    }


def _apply_census_gaps(answer: dict[str, Any], packs: list[EvidencePack]) -> None:
    skips = [item for pack in packs for item in pack.census_skips]
    if not skips:
        return
    missing = answer.get("missing_evidence")
    missing_items = list(missing) if isinstance(missing, list) else []
    pivots = answer.get("scope_and_pivots")
    pivot_items = list(pivots) if isinstance(pivots, list) else []
    for item in skips:
        gap = (
            f"{item['sourcetype']} tier {item['tier']} events {item['events']} "
            f"not sampled ({item['reason']})"
        )
        missing_items.append(gap)
        pivot_items.append(
            {
                "entity": str(item["sourcetype"]),
                "relation": "unsampled_sourcetype",
                "status": "unread",
                "row_ids": [],
                "gap": gap,
            }
        )
    answer["missing_evidence"] = missing_items
    answer["scope_and_pivots"] = pivot_items


def _conclusion_citation_grounded(
    indicators: list[dict[str, Any]],
    scope_failures: list[str],
    indicator_failures: list[str],
) -> bool:
    """Decide whether the conclusion is citation-grounded despite dropped indicators."""
    if scope_failures:
        return False
    if not indicator_failures:
        return True
    # Majority-hallucinated or zero-verified still rejected.
    return bool(indicators) and len(indicators) >= len(indicator_failures)


def _report(
    answer: dict[str, Any],
    packs: list[EvidencePack],
    index: str,
    entity_type: str,
    entity: str,
    start: float,
    end: float,
    budget: QueryBudget,
    pivots_executed: list[dict[str, Any]] | None = None,
    hypotheses: list[str] | None = None,
    discriminating_question: str = "",
    pivot_plan: dict[str, Any] | None = None,
    pivot_rounds: list[dict[str, Any]] | None = None,
    observation_ledger: list[dict[str, Any]] | None = None,
    planning_stop: str = "",
    planner_view: dict[str, Any] | None = None,
) -> dict[str, Any]:
    references = _references(packs)
    indicators, indicator_failures = verify_indicators(answer, references)
    _log_rejected_indicators(answer, references, indicator_failures)
    grounded_answer = dict(answer)
    grounded_answer["indicators_and_techniques"] = indicators
    _apply_census_gaps(grounded_answer, packs)
    scope_failures = citation_failures(grounded_answer, references)
    failures = [*scope_failures, *indicator_failures]
    grounded = _conclusion_citation_grounded(indicators, scope_failures, indicator_failures)
    activity, compromise, effect, decision_notes = _assess(
        grounded_answer, references, entity_type, entity, grounded
    )
    text = _pack_text(packs)
    pack_size = {"characters": len(text), "tokens_estimate": max(1, (len(text) + 3) // 4)}
    return {
        "status": "complete" if grounded else "citation_gate_failed",
        "index": index,
        "window": {"start": start, "end": end},
        "entity": {"type": entity_type, "value": entity},
        "activity_assessment": activity,
        "proposed_activity_assessment": answer.get("activity_assessment"),
        "compromise_assessment": compromise,
        "proposed_compromise_assessment": answer.get("compromise_assessment"),
        "indicators_and_techniques": indicators,
        "scope_and_pivots": grounded_answer.get("scope_and_pivots", []),
        "citation_gate": {
            "passed": not failures,
            "conclusion_grounded": grounded,
            "verified_indicators": len(indicators),
            "dropped_indicators": len(indicator_failures),
            "failures": failures,
        },
        "effect_predicate": effect,
        "decision_gate": {"passed": not decision_notes, "failures": decision_notes},
        "pivots_executed": list(pivots_executed or ()),
        "hypotheses": list(hypotheses or ()),
        "discriminating_question": discriminating_question,
        "pivot_plan": pivot_plan or {"action": "", "requested": 0, "executed": 0},
        "pivot_rounds": list(pivot_rounds or ()),
        "observation_ledger": _public_ledger(observation_ledger),
        "planning_stop": planning_stop,
        "planner_view": planner_view or {},
        **_counterpart_receipt(observation_ledger),
        "missing_evidence": grounded_answer.get("missing_evidence", []),
        "evidence_packs": [pack.public() for pack in packs],
        "pack_size": pack_size,
        "cost": budget.cost(),
        **reader_diagnostics(budget),
        "within_soft_targets": budget.queries <= 20 and budget.elapsed <= 600,
        "scope_command": {
            "available": activity in {"malicious_activity", "suspicious_activity"} and grounded,
            "command": "casefile scope --case <investigation.json>",
        },
    }


def _has_valid_axes(answer: dict[str, Any]) -> bool:
    """True only when Pass 1 returned the full four-axis assessment shape."""
    return (
        answer.get("activity_assessment") in _ACTIVITIES
        and answer.get("compromise_assessment") in _COMPROMISE
        and isinstance(answer.get("indicators_and_techniques"), list)
        and isinstance(answer.get("scope_and_pivots"), list)
    )


def _requests_pivots(answer: dict[str, Any]) -> bool:
    flag = answer.get("needs_pivot")
    if isinstance(flag, bool):
        return flag
    if str(flag).casefold() == "true":
        return True
    raw = answer.get("pivot_requests")
    return isinstance(raw, list) and bool(raw)


def _hypotheses(answer: dict[str, Any]) -> list[str]:
    raw = answer.get("hypotheses")
    collected: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, str) and item.strip():
            collected.append(item.strip()[:400])
        elif isinstance(item, dict) and str(item.get("statement", "")).strip():
            kind = str(item.get("kind", "")).strip()
            statement = str(item["statement"]).strip()[:400]
            collected.append(f"{kind}: {statement}" if kind else statement)
        if len(collected) >= 8:
            break
    return collected


def _pivot_budget_left(budget: QueryBudget) -> bool:
    return budget.query_limit - budget.queries > QUERY_RESERVE


def _empty_round_stop(action: str, raw_requests: list[PivotRequest]) -> str:
    if raw_requests:
        return "repeated_pivot"
    return "concluded" if action != "pivot" else "no_valid_pivot"


def _planner_view(prefix: str, blocks: list[str], pack: EvidencePack) -> dict[str, Any]:
    """Hashes and row coverage of the append-only planner input, for receipts."""
    return {
        "prefix_sha256": hashlib.sha256(prefix.encode()).hexdigest(),
        "blocks": [
            {"sha256": hashlib.sha256(block.encode()).hexdigest(), "rows": len(rows)}
            for block, rows in zip(blocks, pack.plan_block_rows, strict=False)
        ],
        "coverage": pack.plan_coverage(),
    }


def _plan_round_input(
    prefix: str,
    blocks: list[str],
    seed: dict[str, Any] | None,
    budget: QueryBudget,
    ledger: list[dict[str, Any]],
    round_new: list[dict[str, Any]],
    hypotheses: list[str],
    discriminating_question: str,
    pivots_executed: list[dict[str, Any]],
    number: int,
) -> dict[str, Any]:
    """Render one round's append-only planner input and ask for the pivot plan."""
    new_ids = {str(entry.get("row_id")) for entry in round_new}
    groups, new_groups = _open_observation_groups(ledger, hypotheses, new_ids)
    return plan_pivots(
        prefix,
        seed,
        budget,
        plan_blocks=blocks,
        round_number=number,
        hypotheses=hypotheses,
        discriminating_question=discriminating_question,
        pivots_executed=pivots_executed,
        observation_groups=groups,
        new_observation_groups=new_groups,
    )


def _execute_fresh_pivots(
    collector: EvidenceCollector,
    pack: EvidencePack,
    seed: dict[str, Any] | None,
    budget: QueryBudget,
    fresh: list[PivotRequest],
    number: int,
    ceiling: PivotCeiling,
    executed: set[tuple[str, str, str]],
    pivots_executed: list[dict[str, Any]],
    blocks: list[str],
) -> tuple[list[dict[str, Any]], int, int]:
    before = _phase_usage(budget)
    began = time.monotonic()
    receipts = execute_pivots(collector, pack, seed, fresh, ceiling)
    _log_phase("pivots" if number == 1 else f"pivots_round_{number}", began, budget, before)
    executed.update((item.tool, item.row_id, item.key) for item in fresh)
    pivots_executed.extend(receipts)
    blocks.extend(_redact_pack_lines(block, set()) for block in pack.extend_plan_view())
    return receipts, len(pack.references), budget.queries


def _round_stop(
    budget: QueryBudget,
    ledger: list[dict[str, Any]],
    round_new: list[dict[str, Any]],
    pack: EvidencePack,
    rows_before: int,
    queries_before: int,
) -> str:
    """Stop condition after a round executed pivots and discovery."""
    if not _pivot_budget_left(budget):
        return "query_budget"
    if not any(entry.get("disposition") == "unaddressed" for entry in ledger) and not round_new:
        return "resolved"
    # Repeated unsuccessful actions: no query spent and no row kept, so planning cannot progress.
    if len(pack.references) == rows_before and budget.queries == queries_before:
        return "no_progress"
    return ""


def _round_receipt(
    number: int,
    action: str,
    requested: int,
    receipts: list[dict[str, Any]],
    budget: QueryBudget,
    pack: EvidencePack,
) -> dict[str, Any]:
    """One pivot_rounds receipt entry with the round's planner input coverage."""
    return {
        "round": number,
        "action": action,
        "requested": requested,
        "executed": len(receipts),
        "input_sha256": budget.prompt_sha256,
        "planner_coverage": pack.plan_coverage(),
    }


def _plan_rounds(
    collector: EvidenceCollector,
    pack: EvidencePack,
    seed: dict[str, Any] | None,
    budget: QueryBudget,
    ledger: list[dict[str, Any]],
) -> tuple[
    list[dict[str, Any]], list[dict[str, Any]], list[str], str, dict[str, Any], str, dict[str, Any]
]:
    """Plan pivots over an append-only view, feeding outcomes and open groups back."""
    pivots_executed: list[dict[str, Any]] = []
    rounds: list[dict[str, Any]] = []
    executed: set[tuple[str, str, str]] = set()
    hypotheses: list[str] = []
    discriminating_question = ""
    pivot_plan: dict[str, Any] = {}
    stop = ""
    round_new: list[dict[str, Any]] = []
    number = 0
    ceiling = PivotCeiling.capture(pack)
    prefix = _pack_text([pack])
    blocks: list[str] = []
    pack.freeze_plan_view()
    while True:
        number += 1
        before = _phase_usage(budget)
        began = time.monotonic()
        plan = _plan_round_input(
            prefix,
            blocks,
            seed,
            budget,
            ledger,
            round_new,
            hypotheses,
            discriminating_question,
            pivots_executed,
            number,
        )
        _log_phase("plan" if number == 1 else f"plan_round_{number}", began, budget, before)
        hypotheses = _hypotheses(plan) or hypotheses
        discriminating_question = (
            str(plan.get("discriminating_question") or "").strip()[:400] or discriminating_question
        )
        action = str(plan.get("action", "")).casefold()
        raw_requests = (
            parse_requests(plan, pack.references)
            if action == "pivot" or _requests_pivots(plan)
            else []
        )
        fresh = [r for r in raw_requests if (r.tool, r.row_id, r.key) not in executed]
        receipts: list[dict[str, Any]] = []
        rows_before = len(pack.references)
        queries_before = budget.queries
        if fresh:
            receipts, _, _ = _execute_fresh_pivots(
                collector,
                pack,
                seed,
                budget,
                fresh,
                number,
                ceiling,
                executed,
                pivots_executed,
                blocks,
            )
        _apply_observation_responses(ledger, plan, pack.references, fresh, receipts, number, pack)
        rounds.append(_round_receipt(number, action, len(raw_requests), receipts, budget, pack))
        if not pivot_plan:
            pivot_plan = {
                "action": action,
                "requested": len(raw_requests),
                "executed": len(receipts),
            }
        if not fresh:
            stop = _empty_round_stop(action, raw_requests)
            break
        round_new = _discover_observations(pack, ledger)
        stop = _round_stop(budget, ledger, round_new, pack, rows_before, queries_before)
        if stop:
            break
    view = _planner_view(prefix, blocks, pack)
    return pivots_executed, rounds, hypotheses, discriminating_question, pivot_plan, stop, view


def _read_final(
    packs: list[EvidencePack],
    seed: dict[str, Any] | None,
    budget: QueryBudget,
    hypotheses: list[str],
    discriminating_question: str,
    pivots_executed: list[dict[str, Any]],
    observation_ledger: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run the final reader read, retrying once when the four-axis shape is invalid."""
    before = _phase_usage(budget)
    began = time.monotonic()
    answer = read_pack(
        _pack_text(packs),
        seed,
        budget,
        hypotheses=hypotheses,
        discriminating_question=discriminating_question,
        pivots_executed=pivots_executed,
        observation_ledger=observation_ledger,
    )
    _log_phase("read", began, budget, before)
    if _has_valid_axes(answer):
        return answer
    before = _phase_usage(budget)
    began = time.monotonic()
    answer = read_pack(
        _pack_text(packs),
        seed,
        budget,
        hypotheses=hypotheses,
        discriminating_question=discriminating_question,
        pivots_executed=pivots_executed,
        observation_ledger=observation_ledger,
    )
    _log_phase("read_retry", began, budget, before)
    return answer


def _seed_open_items(
    pack: EvidencePack, lead: dict[str, Any] | None, ledger: list[dict[str, Any]]
) -> int:
    """Seed a hunt lead's questions, pair contrasts and counterparts; returns the count."""
    counter = [1]
    _seed_lead_questions(lead, ledger, counter)
    _seed_pair_contrasts(pack, ledger, counter)
    _seed_counterparts(pack, ledger, counter)
    return counter[0] - 1


def _lead_provenance(lead: dict[str, Any] | None, questions: int) -> dict[str, Any]:
    """Receipt provenance for a hunt-lead reference, empty without one."""
    if not lead:
        return {}
    return {key: lead.get(key) for key in ("hunt_run_id", "rank", "entity_type", "entity")} | {
        "open_questions_seeded": questions
    }


def investigate(
    index: str,
    entity_type: str,
    entity: str,
    start: float,
    end: float,
    seed: dict[str, Any] | None = None,
    lead: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Triage pass, observation-addressed iterative pivot rounds, then a final judgement."""
    require_investigation_entity(entity)
    budget = QueryBudget()
    collector = EvidenceCollector(index, start, end, budget)
    start, end, window_selection = _resolve_requested_window(collector, start, end)
    collector.start, collector.end = start, end
    packs: list[EvidencePack] = []
    pivots_executed: list[dict[str, Any]] = []
    hypotheses: list[str] = []
    observation_ledger: list[dict[str, Any]] = []
    pivot_rounds: list[dict[str, Any]] = []
    pivot_plan: dict[str, Any] = {}
    planning_stop = ""
    discriminating_question = ""
    planner_view: dict[str, Any] = {}
    questions_seeded = 0
    try:
        pack = collector.build_pack(entity_type, entity, seed)
        packs.append(pack)
        _discover_observations(pack, observation_ledger)
        questions_seeded = _seed_open_items(pack, lead, observation_ledger)
        _pursue_counterparts(collector, pack, observation_ledger)
        (
            pivots_executed,
            pivot_rounds,
            hypotheses,
            discriminating_question,
            pivot_plan,
            planning_stop,
            planner_view,
        ) = _plan_rounds(collector, pack, seed, budget, observation_ledger)
        answer = _read_final(
            packs,
            seed,
            budget,
            hypotheses,
            discriminating_question,
            pivots_executed,
            _public_ledger(observation_ledger),
        )
        result = _report(
            answer,
            packs,
            index,
            entity_type,
            entity,
            start,
            end,
            budget,
            pivots_executed,
            hypotheses,
            discriminating_question,
            pivot_plan,
            pivot_rounds,
            _public_ledger(observation_ledger),
            planning_stop,
            planner_view,
        )
    except BudgetReachedError as exc:
        result = _error_result(
            "partial", index, entity_type, entity, exc, packs, budget, pivots_executed
        )
    except Exception as exc:
        result = _error_result(
            "blocked", index, entity_type, entity, exc, packs, budget, pivots_executed
        )
    result["window"] = {"start": start, "end": end}
    result["window_selection"] = window_selection
    result.update(_lead_provenance(lead, questions_seeded))
    return result
