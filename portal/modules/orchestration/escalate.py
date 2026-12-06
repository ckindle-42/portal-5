"""Cloud-lane escalation for a blocked Jarvis Local job.

The queue calls this only when ``queue.escalation.enabled`` is true. Attempts 1 and 2
use ``dispatch.py run --tier auto``; attempt 3 uses ``--tier escalate``. With
``queue.escalation.target`` set to ``portal`` or ``portal_then_cloud`` the routed attempts
go to local Portal seats instead (``portal_escalate.py``). Nothing here starts the live
stack or pushes git.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from portal.modules.orchestration.jobs import JobSpec, job_json, parse_job_spec
from portal.modules.orchestration.queue import QueueLedger, QueueRun

_CANARY_SETUP = re.compile(r"^CANARY\s+\S+:\s+SETUP\b", re.MULTILINE)
_SECURITY_KIND = re.compile(r"\b(security|compliance|detection)\b", re.IGNORECASE)
_PATH_RE = re.compile(r"(?:[\w.+-]+/)+[\w.+-]+\.[\w.+-]+")
_AUTO_PREFIXES = ("tests/wfe/", "tests/wfe/plans/", "config/arm_jobs/", "coding_task/")
_VERDICT_TAGS = frozenset(
    {
        "merged",
        "test-weakened",
        "canary-failed",
        "oracle-rejected",
        "gates-failed",
        "uncommitted",
        "empty",
        "held-path",
        "contract-miss",
        "infra",
    }
)
# Run with the main checkout's .venv (all extras), never `uv run` in the throwaway worktree:
# that builds a bare venv there, so test_venv_matches_lock failed every attempt (10-30
# rest-8 escalation). pytest's rootdir puts the worktree's code first on sys.path.
_GATE_COMMANDS = (
    [
        "{venv}/bin/python",
        "-m",
        "pytest",
        "tests/unit",
        "tests/wfe/tests",
        "-q",
        "-p",
        "no:cacheprovider",
    ],
    ["{venv}/bin/ruff", "check", "."],
    ["{venv}/bin/ruff", "format", "--check", "."],
)
_GIT_ENV_KEYS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_PREFIX",
)
ROUTED_ATTEMPTS = 2
MAX_ATTEMPTS = 3
#: Escalation rounds per job (a round ends merged or parked). A job that blocks again after
#: two landed or exhausted rounds is an orchestrator problem, not another lane's (10-30).
MAX_ROUNDS = 2
TAIL_LINES = 60
GATE_TIMEOUT_S = 7200
DEFAULT_DISPATCH = Path.home() / ".claude" / "orchestrate" / "bin" / "dispatch.py"

GateRunner = Callable[[Sequence[str], Path], "int | tuple[int, str]"]
CanaryRunner = Callable[[Sequence[str], Path, float], tuple[int, str]]


class LaneDispatcher(Protocol):
    def run(
        self,
        *,
        role: str,
        tier: str,
        kind: str,
        brief: Path,
        repo: Path,
        new: bool = True,
        cancel_check: Callable[[], bool] | None = None,
        attempt: int = 1,
    ) -> LaneResult: ...


class OracleReviewer(Protocol):
    def review(
        self, *, job_id: str, attempt: int, lane: LaneResult, base: str, kind: str
    ) -> OracleResult: ...


@dataclass(frozen=True)
class LaneChanges:
    committed: tuple[str, ...]
    unstaged: tuple[str, ...]
    untracked: tuple[str, ...]

    def paths(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys([*self.committed, *self.unstaged, *self.untracked]))


@dataclass(frozen=True)
class LaneResult:
    lane_id: str
    tier: str
    exit_code: int
    result_text: str
    branch: str
    worktree: Path | None
    changes: LaneChanges
    status: str | None = None
    retry_until: str | None = None
    model: str | None = None


@dataclass(frozen=True)
class LaneStart:
    """A launched lane that has not been waited on: poll it with ``outcome``."""

    role: str
    pid: int
    runs_before: int
    log_path: Path | None = None


@dataclass(frozen=True)
class _Decision:
    status: str
    detail: str
    tag: str = ""


@dataclass(frozen=True)
class _GateResult:
    passed: bool
    tag: str
    detail: str


@dataclass(frozen=True)
class OracleResult:
    verdict: str
    detail: str
    tag: str


def escalation_enabled(policy: object) -> bool:
    """True only for the explicit boolean the operator sets under queue.escalation."""
    if not isinstance(policy, dict):
        return False
    block = policy.get("escalation")
    if not isinstance(block, dict):
        return False
    return block.get("enabled") is True


def classify_block(receipt: dict[str, Any], queue_reason: str | None = None) -> str | None:
    """Why a finished job should ask a cloud lane, or None when it should not."""
    status = str(receipt.get("status") or "")
    reason = str(receipt.get("reason") or receipt.get("error") or queue_reason or "")
    if _cancelled(status, reason):
        return None
    if _memory_trip(receipt, reason):
        return "memory_trip"
    text = _output_text(receipt)
    if _CANARY_SETUP.search(text):
        return "canary_setup"
    if "HARNESS_ERROR" in text or "HARNESS_ERROR" in reason:
        return "harness_error"
    if _failed_step(receipt):
        return "step_failure"
    if receipt.get("error") and not receipt.get("steps"):
        return "harness_error"
    lower = reason.lower()
    if "step exited" in lower or "step timed out" in lower or "timed out after" in lower:
        return "step_failure"
    return None


def dispatch_kind(raw: dict[str, Any]) -> str:
    """Security, compliance and detection jobs stay off cloud free gateways."""
    parts = [str(raw.get("id") or ""), str(raw.get("purpose") or "")]
    for step in raw.get("steps") or []:
        if isinstance(step, dict):
            parts.extend(
                [
                    str(step.get("id") or ""),
                    " ".join(str(part) for part in step.get("argv") or []),
                ]
            )
    if _SECURITY_KIND.search(" ".join(parts)):
        return "security"
    return "code"


_REVIEW_TEXT = re.compile(
    r"\b(review|audit|critique|code review|findings|every code path|line numbers)\b", re.I
)
_QUESTION_TEXT = re.compile(
    r"\b(what|which|who|when|where|why|is|are|status|list|show|explain|summari[sz]e|"
    r"report|how many|how much|how long|tell me|check)\b",
    re.I,
)


def personal_dispatch_kind(text: str) -> str:
    """What the lane is asked to do: a question, a review, or work (dispatcher vocabulary)."""
    if _SECURITY_KIND.search(text):
        return "security"
    if _REVIEW_TEXT.search(text):
        return "review"
    if _QUESTION_TEXT.search(text):
        return "research"
    return "code"


def _brief_contract_kind(raw: dict[str, Any], kind: str) -> str:
    if kind == "security":
        return "security"
    explicit = str(raw.get("kind") or "")
    if explicit in {"tests", "debug"}:
        return explicit
    text = " ".join(
        [str(raw.get("id") or ""), str(raw.get("purpose") or "")]
        + [
            " ".join(str(part) for part in step.get("argv") or [])
            for step in raw.get("steps") or []
            if isinstance(step, dict)
        ]
    ).lower()
    return "tests" if re.search(r"\btest(?:s|ing)?\b|(?:^|/)tests?(/|\b)", text) else "debug"


def _contract_addendum(repo: Path, kind: str) -> tuple[str, str]:
    path = repo / "docs" / "escalation_contracts" / f"{kind}.md"
    content = path.read_text(encoding="utf-8")
    return content.rstrip(), hashlib.sha256(content.encode("utf-8")).hexdigest()


def lane_role(job_id: str, attempt: int, round_: int = 1) -> str:
    """Round 1 keeps the historic name; later rounds get fresh names, so dispatch.py never
    reuses a stale lane worktree from an earlier round (10-30)."""
    if round_ <= 1:
        return f"esc-{_safe(job_id)}-{attempt}"
    return f"esc-{_safe(job_id)}-r{round_}-{attempt}"


def build_escalator(
    tasks_dir: Path,
    repo_root: Path,
    notices: object,
    policy: object,
) -> Callable[[dict[str, Any], QueueRun], str] | None:
    """The queue hook, or None while the operator has left the flag off."""
    if not escalation_enabled(policy):
        return None
    block = policy.get("escalation") if isinstance(policy, dict) else None
    config = block.get("oracle") if isinstance(block, dict) else None
    oracle = None
    if isinstance(config, dict) and config.get("enabled") is True:
        oracle = ProcessOracle(
            tasks_dir,
            repo_root=repo_root,
            tiers=[str(t) for t in (config.get("tiers") or ["sol"])],
            timeout_seconds=float(config.get("timeout_seconds") or 1800),
            security_tier=str(config.get("security_tier") or "daybreak"),
        )
    # Lazy import: portal_escalate imports this module at load time.
    from portal.modules.orchestration.portal_escalate import (
        PortalSeatDispatcher,
        cloud_fallback_allowed,
        escalation_target,
        portal_seats_map,
    )

    target = escalation_target(policy)
    portal = PortalSeatDispatcher(portal_seats_map(policy)) if target != "cloud" else None
    return _EscalationHook(
        Escalator(
            tasks_dir,
            repo_root=repo_root,
            notices=notices,
            oracle=oracle,
            portal_dispatcher=portal,
            escalation_target=target,
            cloud_fallback=cloud_fallback_allowed(policy),
        )
    )


class _EscalationHook:
    def __init__(self, escalator: Escalator) -> None:
        self.escalator = escalator

    def __call__(self, item: dict[str, Any], result: QueueRun) -> str:
        return self.escalator.handle(item, result)

    def resume_pending(self, item: dict[str, Any], result: QueueRun) -> str:
        return self.escalator.resume_pending(item, result)


class EscalationLedger:
    """One sqlite row per escalation step, beside the queue ledger."""

    def __init__(self, tasks_dir: Path) -> None:
        tasks_dir.mkdir(parents=True, exist_ok=True)
        self.path = tasks_dir / "escalation.sqlite3"

    def add(
        self,
        job_id: str,
        attempt: int,
        lane_id: str,
        event: str,
        detail: dict[str, Any],
    ) -> None:
        import sqlite3

        with sqlite3.connect(self.path, timeout=30) as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS escalation (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    attempt INTEGER NOT NULL,
                    lane_id TEXT NOT NULL,
                    event TEXT NOT NULL,
                    detail_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                "INSERT INTO escalation "
                "(job_id, attempt, lane_id, event, detail_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (job_id, attempt, lane_id, event, json.dumps(detail, sort_keys=True), _utc()),
            )

    def events(self, job_id: str) -> list[dict[str, Any]]:
        import sqlite3

        if not self.path.is_file():
            return []
        with sqlite3.connect(self.path, timeout=30) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT attempt, lane_id, event, detail_json, created_at "
                "FROM escalation WHERE job_id = ? ORDER BY id",
                (job_id,),
            ).fetchall()
        return [dict(row) for row in rows]


def held_escalations(tasks_dir: Path) -> list[dict[str, Any]]:
    """Jobs whose latest held/merged/kept/parked decision is still held."""
    import sqlite3

    ledger = EscalationLedger(tasks_dir)
    if not ledger.path.is_file():
        return []
    with sqlite3.connect(ledger.path, timeout=30) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT job_id, attempt, lane_id, event, detail_json, created_at "
            "FROM escalation ORDER BY id"
        ).fetchall()
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        event = str(row["event"])
        if event in {"held", "merged", "kept", "parked"}:
            latest[str(row["job_id"])] = {
                "state": event,
                "attempt": int(row["attempt"]),
                "lane_id": str(row["lane_id"]),
                "detail": str(row["detail_json"]),
                "created_at": str(row["created_at"]),
            }
    return [
        {"job_id": job_id, **entry} for job_id, entry in latest.items() if entry["state"] == "held"
    ]


class ProcessDispatcher:
    """Run dispatch.py and poll its process until it exits or the bound hits."""

    def __init__(
        self,
        binary: Path | None = None,
        timeout_s: float = 3600,
        poll_s: float = 2.0,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.binary = binary or DEFAULT_DISPATCH
        self.timeout_s = timeout_s
        self.poll_s = poll_s
        self.sleeper = sleeper

    def start(
        self,
        *,
        role: str,
        tier: str,
        kind: str,
        brief: Path,
        repo: Path,
        new: bool = True,
        log_path: Path | None = None,
    ) -> LaneStart:
        """Launch dispatch.py and return at once; :meth:`outcome` collects the run."""
        if not self.binary.is_file():
            raise FileNotFoundError(f"dispatch binary missing: {self.binary}")
        argv = _dispatch_argv(self.binary, repo, role, tier, kind, brief, self.timeout_s, new)
        runs_before = len(_registry_runs(self.binary, repo, role))
        handle = None
        if log_path is not None:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            handle = log_path.open("ab")
        try:
            proc = subprocess.Popen(
                argv,
                cwd=str(repo),
                stdin=subprocess.DEVNULL,
                stdout=handle or subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        finally:
            if handle is not None:
                handle.close()
        return LaneStart(role, proc.pid, runs_before, log_path)

    def outcome(self, *, role: str, repo: Path, runs_before: int = 0) -> dict[str, Any] | None:
        """The finished run record, or None while the lane has not appended one."""
        runs = _registry_runs(self.binary, repo, role)
        if len(runs) <= runs_before:
            return None
        return dict(runs[runs_before])

    def alive(self, *, role: str) -> bool:
        """Whether the dispatcher's own status lists the role as a running lane."""
        try:
            done = subprocess.run(
                [sys.executable, str(self.binary), "status"],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return True  # an unreadable status is not proof the lane stopped
        return any(
            line.startswith("running ") and f"role={role} " in line
            for line in done.stdout.splitlines()
        )

    def result(self, *, role: str, repo: Path) -> str:
        """The lane's final ``## RESULT`` block, through dispatch.py's own reader."""
        lane_repo = _lane_worktree(repo.resolve(), role)
        try:
            done = subprocess.run(
                [sys.executable, str(self.binary), "--repo", str(lane_repo), "result", role],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return ""
        return done.stdout.strip() if done.returncode == 0 else ""

    def run(
        self,
        *,
        role: str,
        tier: str,
        kind: str,
        brief: Path,
        repo: Path,
        new: bool = True,
        cancel_check: Callable[[], bool] | None = None,
        attempt: int = 1,
    ) -> LaneResult:
        if not self.binary.is_file():
            return _empty_lane(role, tier, 127, f"dispatch binary missing: {self.binary}")
        argv = _dispatch_argv(self.binary, repo, role, tier, kind, brief, self.timeout_s, new)
        output, code = _run_bounded(
            argv, self.timeout_s, self.poll_s, self.sleeper, cancel_check=cancel_check
        )
        text = output if "## RESULT" in output else _latest_log(role) or output
        worktree = _lane_worktree(repo, role)
        changes = inspect_changes(worktree, repo) if (worktree / ".git").exists() else _no_changes()
        status, retry_until, model = _dispatch_run_metadata(self.binary, repo, role)
        return LaneResult(
            role,
            tier,
            code,
            text,
            f"lane/{_safe(role)}",
            worktree,
            changes,
            status,
            retry_until,
            model,
        )


def _dispatch_argv(
    binary: Path,
    repo: Path,
    role: str,
    tier: str,
    kind: str,
    brief: Path,
    timeout_s: float,
    new: bool,
) -> list[str]:
    argv = [
        sys.executable,
        str(binary),
        "--repo",
        str(repo),
        "run",
        "--role",
        role,
        "--tier",
        tier,
        "--kind",
        kind,
        "--brief",
        str(brief.relative_to(repo) if brief.is_relative_to(repo) else brief),
    ]
    if new:
        argv.append("--new")
    return [*argv, "--timeout", str(int(timeout_s))]


def _dispatch_run_metadata(
    binary: Path, repo: Path, role: str
) -> tuple[str | None, str | None, str | None]:
    path = binary.parent.parent / "registry.json"
    try:
        roles = json.loads(path.read_text(encoding="utf-8")).get("roles", {})
        key = f"{_lane_worktree(repo.resolve(), role)}::{role}"
        runs = roles.get(key, {}).get("runs", [])
        latest = runs[-1] if runs else {}
    except (OSError, json.JSONDecodeError, AttributeError, IndexError):
        return None, None, None
    return latest.get("status"), latest.get("retry_until"), latest.get("model")


def _registry_runs(binary: Path, repo: Path, role: str) -> list[dict[str, Any]]:
    """The run records the dispatcher has appended for ``role``, oldest first."""
    path = binary.parent.parent / "registry.json"
    try:
        roles = json.loads(path.read_text(encoding="utf-8")).get("roles", {})
    except (OSError, json.JSONDecodeError, AttributeError):
        return []
    key = f"{_lane_worktree(repo.resolve(), role)}::{role}"
    entry = roles.get(key)
    if entry is None:
        found = [item for item in roles.values() if item.get("role") == role]
        entry = found[0] if len(found) == 1 else None
    runs = (entry or {}).get("runs") or []
    return [run for run in runs if isinstance(run, dict)]


def _resume_command(
    dispatcher: object, repo: Path, role: str, tier: str, kind: str, brief: Path
) -> str:
    binary = Path(getattr(dispatcher, "binary", DEFAULT_DISPATCH))
    timeout = float(getattr(dispatcher, "timeout_s", 3600))
    argv = _dispatch_argv(binary, repo, role, tier, kind, brief, timeout, False)
    return shlex.join(argv)


class ProcessOracle:
    """Pre-merge reviewer. Walks an ordered tier list (prepaid first, metered last — operator
    10-30) and takes the first seat of another family than the lane that wrote the fix; a seat
    out of quota passes to the next. Security jobs use only the security tier."""

    def __init__(
        self,
        tasks_dir: Path,
        *,
        repo_root: Path,
        tiers: Sequence[str] | str,
        timeout_seconds: float,
        security_tier: str = "daybreak",
        dispatcher: LaneDispatcher | None = None,
        policy_resolver: Callable[[Path, str], tuple[str, bool, set[str], set[str]]] | None = None,
    ) -> None:
        self.tasks_dir = tasks_dir
        self.main = main_checkout(repo_root)
        self.tiers = [tiers] if isinstance(tiers, str) else [t for t in tiers if t]
        self.security_tier = security_tier
        self.binary = DEFAULT_DISPATCH
        self.dispatcher = dispatcher or ProcessDispatcher(self.binary, timeout_s=timeout_seconds)
        self.policy_resolver = policy_resolver or _dispatcher_policy

    def review(
        self, *, job_id: str, attempt: int, lane: LaneResult, base: str, kind: str
    ) -> OracleResult:
        if lane.worktree is None:
            return OracleResult("hold", "lane worktree is missing for oracle review", "infra")
        lane_family = _model_family(lane.model or "")
        if not lane_family:
            return OracleResult("hold", "lane model family is unknown", "infra")
        try:
            security_kinds = self.policy_resolver(self.binary, self.tiers[0])[3]
        except Exception as exc:  # noqa: BLE001 — configuration faults fail closed
            return OracleResult("hold", f"oracle policy unavailable: {exc}", "infra")
        security = kind in security_kinds
        candidates = [self.security_tier] if security else self.tiers
        skipped: list[str] = []
        for tier in candidates:
            try:
                model, free_gateway, task_kinds, _sec = self.policy_resolver(self.binary, tier)
            except Exception as exc:  # noqa: BLE001 — configuration faults fail closed
                return OracleResult("hold", f"oracle policy unavailable: {exc}", "infra")
            review_kind = "security" if security else "review"
            if _model_family(model) in {"", lane_family}:
                skipped.append(f"{tier}: same family")
                continue
            if review_kind not in task_kinds:
                return OracleResult("hold", "dispatcher does not support the review kind", "infra")
            if security and free_gateway:
                return OracleResult("hold", "security review tier is a cloud free gateway", "infra")
            try:
                brief = _oracle_brief(lane, base)
                path = self.tasks_dir / _safe(job_id) / f"oracle-{attempt}.md"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(brief, encoding="utf-8")
                result = self.dispatcher.run(
                    role=f"esc-oracle-{_safe(job_id)}-{attempt}",
                    tier=tier,
                    kind=review_kind,
                    brief=path,
                    repo=self.main,
                )
            except Exception as exc:  # noqa: BLE001 — reviewer faults fail closed
                return OracleResult("hold", f"oracle review failed: {exc}", "infra")
            if result.status == "quota":
                skipped.append(f"{tier}: quota")
                continue
            if result.exit_code != 0:
                return OracleResult("hold", "oracle dispatch did not complete", "infra")
            return _parse_oracle(result.result_text, set(lane.changes.paths()))
        return OracleResult(
            "hold",
            "no oracle tier available: " + ("; ".join(skipped) or "none configured"),
            "infra",
        )


def _dispatcher_policy(binary: Path, tier: str) -> tuple[str, bool, set[str], set[str]]:
    spec = importlib.util.spec_from_file_location("portal5_escalation_dispatch", binary)
    if spec is None or spec.loader is None:
        raise ValueError("dispatcher module could not be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if tier not in module.TIERS:
        raise ValueError(f"unknown oracle tier: {tier}")
    return (
        str(module.TIERS[tier]["model"]),
        bool(module._cloud_free_gateway(tier)),
        set(module.TASK_KINDS),
        set(module.SECURITY_KINDS),
    )


def _model_family(model: str) -> str:
    normalized = model.lower()
    known = (
        "deepseek",
        "glm",
        "mimo",
        "kimi",
        "grok",
        "claude",
        "gpt",
        "gemini",
        "gemma",
        "qwen",
        "minimax",
        "nemotron",
        "llama",
        "mistral",
    )
    if family := next((value for value in known if value in normalized), None):
        return family
    return normalized.split("/", maxsplit=1)[0] if "/" in normalized else ""


def _oracle_brief(lane: LaneResult, base: str) -> str:
    if lane.worktree is None:
        raise ValueError("lane worktree is missing")
    diff = git_run(lane.worktree, ["diff", "--binary", f"{base}...HEAD"])
    if diff.returncode != 0:
        raise ValueError("lane diff could not be read")
    sections = [diff.stdout]
    for path in lane.changes.untracked:
        target = lane.worktree / path
        if target.is_file():
            body = target.read_text(encoding="utf-8", errors="replace")
            sections.append(f"\n### Untracked file: {path}\n\n```\n{body}\n```")
    result = _section(lane.result_text, "RESULT") or "(missing)"
    risk = _section(lane.result_text, "OPEN / RISK") or _section(lane.result_text, "OPEN-RISK")
    checklist = (
        "- blunt caps or timeouts hiding a cause\n"
        "- wrong mount or path\n"
        "- tests touching real stores\n"
        "- swallowed errors\n"
        "- weakened tests\n"
        "- sourcing the whole .env"
    )
    return (
        "You are the pre-merge reviewer, not an implementer. Review the committed lane diff. "
        "Do not edit files. This brief overrides the RESULT values in WORKER_CONTRACT.md: "
        "under ## RESULT write exactly one word, APPROVE or REJECT (never done, blocked or "
        "partial). A REJECT must include changed-file findings as path:line: reason under "
        "## FINDINGS.\n\n## Diff\n\n"
        + "\n".join(section for section in sections if section)
        + f"\n\n## Lane RESULT\n\n{result}\n\n## Lane OPEN-RISK\n\n{risk or '(none)'}"
        + f"\n\n## Defect checklist\n\n{checklist}\n"
    )


_ORACLE_FINDING = re.compile(r"^\s*(?:[-*]\s*)?`?([^`:\s]+)`?:(\d+)\s*[:\-]\s*(.+)$")


def _oracle_verdict(text: str) -> str:
    """First word under the last ## RESULT heading (also '## RESULT: APPROVE')."""
    word = ""
    for match in re.finditer(r"^## RESULT\b[:\s]*(.*)$", text, re.MULTILINE):
        rest = match.group(1).strip() or _section(text[match.start() :], "RESULT")
        tokens = re.findall(r"[A-Za-z]+", rest)
        word = tokens[0].upper() if tokens else ""
    return word


def _parse_oracle(text: str, changed_paths: set[str]) -> OracleResult:
    verdict = _oracle_verdict(text)
    if verdict not in {"APPROVE", "REJECT"}:
        return OracleResult("hold", "oracle response has no valid verdict", "contract-miss")
    findings: list[str] = []
    for line in _section(text, "FINDINGS").splitlines():
        if not line.strip() or line.strip().lower() in {"none", "no findings"}:
            continue
        match = _ORACLE_FINDING.match(line)
        if match is None or match.group(1).lstrip("./") not in changed_paths:
            return OracleResult("hold", "oracle response has malformed findings", "contract-miss")
        findings.append(f"{match.group(1)}:{match.group(2)}: {match.group(3).strip()}")
    if verdict == "REJECT" and not findings:
        return OracleResult("hold", "oracle rejection has no file:line finding", "contract-miss")
    return OracleResult(
        verdict.lower(), "; ".join(findings) if findings else "oracle approved", "oracle-rejected"
    )


class Escalator:
    """One blocked job: up to two routed attempts, then one escalated attempt."""

    def __init__(
        self,
        tasks_dir: Path,
        *,
        repo_root: Path,
        notices: object = None,
        dispatcher: LaneDispatcher | None = None,
        gate_runner: GateRunner | None = None,
        canary_runner: CanaryRunner | None = None,
        oracle: OracleReviewer | None = None,
        verdict_runner: Callable[[Sequence[str]], int] | None = None,
        main_root: Path | None = None,
        environment_check: Callable[[Path, Path], str | None] | None = None,
        portal_dispatcher: LaneDispatcher | None = None,
        escalation_target: str = "cloud",
        cloud_fallback: bool = False,
    ) -> None:
        self.tasks_dir = tasks_dir
        self.repo_root = repo_root
        self.notices = notices
        self.dispatcher = dispatcher or ProcessDispatcher()
        self.portal_dispatcher = portal_dispatcher
        self.escalation_target = escalation_target
        self.cloud_fallback = cloud_fallback
        self.gate_runner = gate_runner or _subprocess_gate
        self.canary_runner = canary_runner or _subprocess_canary
        self.oracle = oracle
        self.verdict_runner = verdict_runner or _subprocess_verdict
        self.main = main_root or main_checkout(repo_root)
        self.ledger = EscalationLedger(tasks_dir)
        self.environment_check = environment_check or environment_fault
        self.log_reader: Callable[[], str] = _pipeline_log_excerpt

    def handle(self, item: dict[str, Any], result: QueueRun) -> str:
        receipt = _load_receipt(result.receipt_path)
        if not receipt:
            receipt = {"status": "BLOCKED", "reason": result.reason or ""}
        trigger = classify_block(receipt, result.reason)
        if trigger is None or item.get("kind", "job") != "job":
            return "skipped"
        raw = json.loads(str(item["plan_json"]))
        if not isinstance(raw, dict):
            return "skipped"
        job_id = str(item["task_id"])
        source = Path(str(item.get("source_dir") or self.repo_root))
        # A fault no lane can repair goes to the operator before any lane is spent (10-30:
        # five rest-8 rejections were environment, never the lane's fix).
        fault = _environment_text(_output_text(receipt) + "\n" + str(result.reason or ""))
        fault = fault or self.environment_check(self.main, source)
        if fault:
            self._record(job_id, 0, "", "environment", result.receipt_path, {"detail": fault})
            return "environment"
        # Serving faults (the pipeline served another model, a 507, the load guard) are the
        # product's: a lane limited to the harness could only hide them (10-30 rest-8).
        product = _product_text(_output_text(receipt) + "\n" + str(result.reason or ""))
        if product:
            self._record(
                job_id,
                0,
                "",
                "product",
                result.receipt_path,
                {"detail": product, "summary": self.log_reader()},
            )
            return "product"
        rounds = self._rounds_done(job_id)
        if rounds >= MAX_ROUNDS:
            self._record(
                job_id,
                0,
                "",
                "parked",
                result.receipt_path,
                {"reason": f"{rounds} escalation rounds already ran for this job", "lanes": []},
            )
            return "parked"
        return self._attempts(job_id, raw, source, receipt, result, trigger)

    def _rounds_done(self, job_id: str) -> int:
        return sum(1 for e in self.ledger.events(job_id) if e["event"] in {"merged", "parked"})

    def _attempts(
        self,
        job_id: str,
        raw: dict[str, Any],
        source: Path,
        receipt: dict[str, Any],
        result: QueueRun,
        trigger: str,
    ) -> str:
        prior = ""
        lanes: list[str] = []
        kind = dispatch_kind(raw)
        pending = self._pending_quota(job_id)
        first = 1
        if pending is not None:
            detail = pending["detail"]
            if not _retry_due(str(detail.get("retry_until") or "")):
                return "quota"
            lanes = list(
                dict.fromkeys(
                    event["lane_id"]
                    for event in self.ledger.events(job_id)
                    if event["event"] == "verdict" and event["lane_id"]
                )
            )
            first = int(pending["attempt"]) + 1
            outcome, prior, role = self._one(
                int(pending["attempt"]),
                job_id,
                raw,
                source,
                receipt,
                result,
                trigger,
                kind,
                str(detail.get("prior") or ""),
                tier_override=str(detail.get("tier") or "auto"),
                new=False,
            )
            if outcome == "quota":
                return outcome
            if outcome in {"merged", "held"}:
                return outcome
            prior = prior or str(detail.get("prior") or "")
        for attempt in range(first, MAX_ATTEMPTS + 1):
            outcome, prior, role = self._one(
                attempt, job_id, raw, source, receipt, result, trigger, kind, prior
            )
            if role not in lanes:
                lanes.append(role)
            if outcome == "quota":
                return outcome
            if outcome in {"merged", "held"}:
                return outcome
        self._park(job_id, lanes, result.receipt_path)
        return "parked"

    def resume_pending(self, item: dict[str, Any], result: QueueRun) -> str:
        if self._pending_quota(str(item["task_id"])) is None:
            return "skipped"
        pending = self._pending_quota(str(item["task_id"]))
        if pending is None or not _retry_due(str(pending["detail"].get("retry_until") or "")):
            return "waiting"
        return self.handle(item, result)

    def _pending_quota(self, job_id: str) -> dict[str, Any] | None:
        events = self.ledger.events(job_id)
        if not events or events[-1]["event"] != "quota":
            return None
        try:
            detail = json.loads(str(events[-1]["detail_json"]))
        except json.JSONDecodeError:
            return None
        return {
            "attempt": events[-1]["attempt"],
            "lane_id": events[-1]["lane_id"],
            "detail": detail,
        }

    def _one(
        self,
        attempt: int,
        job_id: str,
        raw: dict[str, Any],
        source: Path,
        receipt: dict[str, Any],
        result: QueueRun,
        trigger: str,
        kind: str,
        prior: str,
        *,
        tier_override: str | None = None,
        new: bool = True,
    ) -> tuple[str, str, str]:
        dispatcher, tier = self._lane_for(attempt, tier_override)
        role = lane_role(job_id, attempt, self._rounds_done(job_id) + 1)
        contract_kind = _brief_contract_kind(raw, kind)
        addendum_text, addendum_sha = _contract_addendum(self.repo_root, contract_kind)
        brief = write_brief(
            self.main,
            source,
            job_id,
            attempt,
            trigger,
            raw,
            receipt,
            prior,
            contract_kind=contract_kind,
            addendum_text=addendum_text,
            addendum_sha=addendum_sha,
            role=role,
            pipeline_log=self.log_reader(),
        )
        self._record(
            job_id,
            attempt,
            role,
            "dispatched",
            result.receipt_path,
            {
                "tier": tier,
                "kind": kind,
                "brief": str(brief),
                "trigger": trigger,
                "addendum_kind": contract_kind,
                "addendum_sha256": addendum_sha,
            },
        )
        try:
            lane = dispatcher.run(
                role=role,
                tier=tier,
                kind=kind,
                brief=brief,
                repo=self.main,
                new=new,
                attempt=attempt,
            )
        except Exception as exc:  # noqa: BLE001 — a lane fault is a failed attempt
            self._record(job_id, attempt, role, "result", result.receipt_path, {"error": str(exc)})
            self._record_verdict(
                job_id, attempt, role, result.receipt_path, "infra", str(exc), False
            )
            return "retry", prior, role
        notes = prior_notes(lane.result_text) or prior
        self._record(
            job_id,
            attempt,
            role,
            "result",
            result.receipt_path,
            {
                "exit_code": lane.exit_code,
                "status": lane.status,
                "summary": _one_line(notes or lane.result_text),
            },
        )
        early = self._seat_or_quota(
            job_id, attempt, role, result, lane, tier, kind, brief, trigger, prior, notes
        )
        if early is not None:
            return early
        if lane.worktree is None:
            self._record_verdict(
                job_id, attempt, role, result.receipt_path, "infra", lane.result_text, False
            )
            return "retry", prior, role
        base = git_run(self.main, ["rev-parse", "HEAD"]).stdout.strip()
        decision = decide(lane.changes, worktree=lane.worktree, base=base)
        if decision.status == "hold":
            self._record_verdict(
                job_id,
                attempt,
                role,
                result.receipt_path,
                decision.tag or "held-path",
                decision.detail,
                False,
            )
            self._close(job_id, attempt, role, "held", result.receipt_path, lane, decision.detail)
            return "held", notes, role
        if decision.status != "merge":
            self._record_verdict(
                job_id,
                attempt,
                role,
                result.receipt_path,
                decision.tag or "contract-miss",
                decision.detail,
                False,
            )
            if decision.status == "weakened":
                notes = (
                    f"{notes}\n\n## Previous test-weakening rejection\n\n{decision.detail}".strip()
                )
            return "retry", notes, role
        spec = parse_job_spec(raw, repo_root=source if source.is_dir() else self.repo_root)
        merged = self._merge_lane(job_id, attempt, lane, spec, source, kind)
        self._record_verdict(
            job_id,
            attempt,
            role,
            result.receipt_path,
            merged.tag or ("merged" if merged.status == "merged" else "contract-miss"),
            merged.detail,
            merged.status == "merged",
        )
        if merged.status == "hold":
            self._close(job_id, attempt, role, "held", result.receipt_path, lane, merged.detail)
            return "held", notes, role
        if merged.status != "merged":
            if merged.detail.startswith("canary failed"):
                notes = f"{notes}\n\n## Previous canary failure\n\n{merged.detail}".strip()
            elif merged.detail.startswith("oracle rejected:"):
                notes = f"{notes}\n\n## Previous Oracle findings\n\n{merged.detail}".strip()
            return "retry", notes, role
        if not self._restore(job_id, raw, source, lane):
            return "retry", notes, role
        if not self._requeue(job_id, raw, source):
            return "retry", notes, role
        self._close(job_id, attempt, role, "merged", result.receipt_path, lane, merged.detail)
        return "merged", notes, role

    def _seat_or_quota(
        self,
        job_id: str,
        attempt: int,
        role: str,
        result: QueueRun,
        lane: LaneResult,
        tier: str,
        kind: str,
        brief: Path,
        trigger: str,
        prior: str,
        notes: str,
    ) -> tuple[str, str, str] | None:
        """Portal seats and cloud quota leave the attempt loop before any merge decision."""
        if tier == "portal":
            return self._portal_outcome(job_id, attempt, role, result, lane, notes)
        if lane.status != "quota":
            return None
        resume = _resume_command(self.dispatcher, self.main, role, tier, kind, brief)
        self._record_verdict(
            job_id,
            attempt,
            role,
            result.receipt_path,
            "infra",
            "dispatcher status quota",
            False,
        )
        self._record(
            job_id,
            attempt,
            role,
            "quota",
            result.receipt_path,
            {
                "tier": tier,
                "kind": kind,
                "retry_until": lane.retry_until,
                "resume_command": resume,
                "prior": prior,
                "trigger": trigger,
            },
        )
        return "quota", prior, role

    def _lane_for(self, attempt: int, tier_override: str | None) -> tuple[LaneDispatcher, str]:
        """Portal seats take the routed attempts; cloud only as the configured fallback."""
        if self.portal_dispatcher is not None:
            if self.escalation_target == "portal":
                return self.portal_dispatcher, "portal"
            if tier_override is None and (attempt <= ROUTED_ATTEMPTS or not self.cloud_fallback):
                return self.portal_dispatcher, "portal"
        if tier_override is not None:
            return self.dispatcher, tier_override
        return self.dispatcher, "auto" if attempt <= ROUTED_ATTEMPTS else "escalate"

    def _portal_outcome(
        self,
        job_id: str,
        attempt: int,
        role: str,
        result: QueueRun,
        lane: LaneResult,
        notes: str,
    ) -> tuple[str, str, str]:
        """A portal answer is held for the operator; a seat fault retries. Never dispatch.py."""
        seat = lane.model or "unknown"
        answer = self.tasks_dir / _safe(job_id) / f"portal-{attempt}.md"
        answer.parent.mkdir(parents=True, exist_ok=True)
        answer.write_text(lane.result_text, encoding="utf-8")
        self._record(
            job_id,
            attempt,
            role,
            "portal_seat",
            result.receipt_path,
            {"seat": seat, "exit_code": lane.exit_code, "answer": str(answer)},
        )
        if lane.exit_code == 0:
            self._close(
                job_id,
                attempt,
                role,
                "held",
                result.receipt_path,
                lane,
                f"portal seat {seat} answered; operator review: {answer}",
            )
            return "held", notes, role
        self._record(
            job_id,
            attempt,
            role,
            "verdict",
            result.receipt_path,
            {"tag": "infra", "verdict": "reject", "detail": _one_line(lane.result_text)},
            notify=False,
        )
        return "retry", notes, role

    def _merge_lane(
        self,
        job_id: str,
        attempt: int,
        lane: LaneResult,
        spec: JobSpec,
        source: Path,
        kind: str,
        *,
        land: bool = True,
    ) -> _Decision:
        if lane.worktree is None or not lane.worktree.exists():
            return _Decision("failed", "lane worktree is missing", "infra")
        base = git_run(
            source if source.is_dir() else self.main, ["rev-parse", "HEAD"]
        ).stdout.strip()
        main_head = git_run(self.main, ["rev-parse", "HEAD"]).stdout.strip()
        checked = _gates(
            lane.worktree,
            self.main,
            lane.changes,
            self.gate_runner,
            spec=spec,
            canary_runner=self.canary_runner,
            base=base,
        )
        if not checked.passed:
            return _Decision("failed", checked.detail, checked.tag)
        dirty = git_run(self.main, ["status", "--porcelain", "--untracked-files=no"]).stdout
        if dirty.strip():
            return _Decision("hold", "main checkout has uncommitted work", "infra")
        branch = git_run(self.main, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
        if branch != "main":
            return _Decision("hold", f"main checkout is on {branch}, not main", "infra")
        if git_run(self.main, ["rev-parse", "HEAD"]).stdout.strip() != main_head:
            return _Decision("hold", "main HEAD changed after gates", "infra")
        if self.oracle is not None:
            refused = self._oracle_gate(job_id, attempt, lane, base, kind, main_head)
            if refused is not None:
                return refused
        if not land:
            return _Decision("merged", "rehearsal: gates, canaries and oracle passed", "merged")
        detail = _land(self.main, lane, f"escalation: {job_id} attempt {attempt}")
        if detail is None:
            return _Decision("failed", "merge to main failed", "infra")
        return _Decision("merged", detail, "merged")

    def _oracle_gate(
        self, job_id: str, attempt: int, lane: LaneResult, base: str, kind: str, main_head: str
    ) -> _Decision | None:
        """None when the oracle approves; otherwise the hold or failure decision."""
        assert self.oracle is not None and lane.worktree is not None
        lane_head = git_run(lane.worktree, ["rev-parse", "HEAD"]).stdout.strip()
        lane_status = git_run(lane.worktree, ["status", "--porcelain"]).stdout
        try:
            oracle = self.oracle.review(
                job_id=job_id, attempt=attempt, lane=lane, base=base, kind=kind
            )
        except Exception as exc:  # noqa: BLE001 — review faults fail closed
            return _Decision("hold", f"oracle review failed: {exc}", "infra")
        if (
            git_run(lane.worktree, ["rev-parse", "HEAD"]).stdout.strip() != lane_head
            or git_run(lane.worktree, ["status", "--porcelain"]).stdout != lane_status
            or git_run(self.main, ["rev-parse", "HEAD"]).stdout.strip() != main_head
        ):
            return _Decision("hold", "lane or main changed during oracle review", "infra")
        if oracle.verdict == "hold":
            return _Decision("hold", oracle.detail, oracle.tag)
        if oracle.verdict == "reject":
            return _Decision("failed", f"oracle rejected: {oracle.detail}", "oracle-rejected")
        if oracle.verdict != "approve":
            return _Decision("hold", "oracle returned a malformed verdict", "contract-miss")
        return None

    def _restore(self, job_id: str, raw: dict[str, Any], source: Path, lane: LaneResult) -> bool:
        try:
            return self._restore_checked(job_id, raw, source, lane)
        except (OSError, ValueError) as exc:
            self._note(job_id, "result", {"reason": str(exc)})
            return False

    def _restore_checked(
        self, job_id: str, raw: dict[str, Any], source: Path, lane: LaneResult
    ) -> bool:
        if not _repin(self.main, source):
            self._note(job_id, "result", {"reason": "snapshot worktree did not re-pin"})
            return False
        if lane.worktree is not None:
            _copy_paths(lane.worktree, source, lane.changes.untracked)
        return True

    def _requeue(self, job_id: str, raw: dict[str, Any], source: Path) -> bool:
        root = source if source.is_dir() else self.repo_root
        try:
            spec = parse_job_spec(raw, repo_root=root)
            with QueueLedger(self.tasks_dir) as ledger:
                if ledger.task(job_id) is not None:
                    ledger.requeue_job(job_id, job_json(spec))
        except (OSError, ValueError) as exc:
            self._note(job_id, "result", {"reason": str(exc)})
            return False
        return True

    def held_lane(self, job_id: str) -> tuple[LaneResult, int] | None:
        """A held escalation's lane and attempt, reconstructed from ledger and worktree."""
        held = [e for e in self.ledger.events(job_id) if e["event"] == "held"]
        if not held:
            return None
        last = held[-1]
        role = str(last["lane_id"])
        worktree = _lane_worktree(self.main, role)
        if not (worktree / ".git").exists():
            return None
        lane = LaneResult(
            role,
            "held",
            0,
            str(last.get("detail_json", "")),
            f"lane/{_safe(role)}",
            worktree,
            inspect_changes(worktree, self.main),
        )
        return lane, int(last["attempt"])

    def merge_held(self, job_id: str) -> str:
        """Operator merge of a held lane through the same gates and rules as auto-merge."""
        found = self.held_lane(job_id)
        if found is None:
            return f"refused: no held lane worktree for {job_id}"
        lane, attempt = found
        if lane.worktree is None:
            return f"refused: no held lane worktree for {job_id}"
        base = git_run(self.main, ["rev-parse", "HEAD"]).stdout.strip()
        # Same checks as auto-merge: allowlist, test weakening, then (in _merge_lane) gates,
        # canary in the throwaway worktree, and the oracle when it is enabled.
        decision = decide(lane.changes, worktree=lane.worktree, base=base)
        if decision.status != "merge":
            return f"refused: {decision.detail}"
        item = self._queue_item(job_id)
        if item is None:
            return f"refused: no queue task {job_id}; cannot requeue after a merge"
        source = Path(str(item.get("source_dir") or self.repo_root))
        raw = json.loads(str(item["plan_json"]))
        if not isinstance(raw, dict):
            return f"refused: queue task {job_id} has no usable spec"
        spec = parse_job_spec(raw, repo_root=source if source.is_dir() else self.repo_root)
        merged = self._merge_lane(job_id, attempt, lane, spec, source, dispatch_kind(raw))
        if merged.status != "merged":
            detail = (
                f"refused: {merged.detail}"
                if merged.status == "hold"
                else f"failed: {merged.detail}"
            )
            return detail
        if not self._restore(job_id, raw, source, lane):
            return "failed: post-merge restore failed"
        if not self._requeue(job_id, raw, source):
            return "failed: post-merge requeue failed"
        receipt = self.tasks_dir / job_id / "receipt.json"
        self._close(
            job_id,
            attempt,
            lane.lane_id,
            "merged",
            receipt if receipt.is_file() else None,
            lane,
            merged.detail,
        )
        return f"merged {lane.branch} into main ({merged.detail}); job requeued"

    def rehearse(self, job_id: str, role: str) -> str:
        """Production merge path for an existing lane — environment check, decide, real
        gates and canaries in a throwaway merge, real oracle — without landing. Required
        after any change to this path (10-30)."""
        item = self._queue_item(job_id)
        if item is None:
            return f"refused: no queue task {job_id}"
        raw = json.loads(str(item["plan_json"]))
        source = Path(str(item.get("source_dir") or self.repo_root))
        fault = self.environment_check(self.main, source)
        if fault:
            return f"environment: {fault}"
        worktree = _lane_worktree(self.main, role)
        if not (worktree / ".git").exists():
            return f"refused: no lane worktree for {role}"
        binary = Path(getattr(self.dispatcher, "binary", DEFAULT_DISPATCH))
        status, _retry, model = _dispatch_run_metadata(binary, self.main, role)
        lane = LaneResult(
            role,
            "rehearsal",
            0,
            _latest_log(role),
            f"lane/{_safe(role)}",
            worktree,
            inspect_changes(worktree, self.main),
            status,
            None,
            model,
        )
        base = git_run(self.main, ["rev-parse", "HEAD"]).stdout.strip()
        decision = decide(lane.changes, worktree=worktree, base=base)
        if decision.status != "merge":
            return f"{decision.status}: {decision.detail}"
        spec = parse_job_spec(raw, repo_root=source if source.is_dir() else self.repo_root)
        merged = self._merge_lane(job_id, 0, lane, spec, source, dispatch_kind(raw), land=False)
        return f"{merged.status} [{merged.tag}]: {merged.detail}"

    def keep_held(self, job_id: str) -> str:
        """Record an operator decision to leave a held escalation unmerged."""
        held = [e for e in self.ledger.events(job_id) if e["event"] == "held"]
        if not held:
            return f"refused: no held escalation for {job_id}"
        last = held[-1]
        self.ledger.add(
            job_id, int(last["attempt"]), str(last["lane_id"]), "kept", {"source": "telegram"}
        )
        return f"kept {job_id} held (lane {last['lane_id']})"

    def held_diffstat(self, job_id: str, cap: int = 15) -> str:
        """Diffstat-only view of a held lane's committed diff, line-capped."""
        found = self.held_lane(job_id)
        if found is None:
            return f"no held lane worktree for {job_id}"
        lane, _attempt = found
        if lane.worktree is None:
            return f"no held lane worktree for {job_id}"
        base = git_run(self.main, ["rev-parse", "HEAD"]).stdout.strip()
        stat = _diff_names(lane.worktree, ["diff", "--stat", f"{base}...HEAD"])
        names = lane.changes.paths()
        lines = [line for line in stat if line.strip()][:cap]
        if len(stat) > cap:
            lines.append(f"... {len(stat) - cap} more stat lines")
        if not lines:
            lines.append("(no committed diff against main)")
        lines.append("Files: " + (", ".join(names[:20]) or "(none)"))
        return "\n".join(lines)

    def _queue_item(self, job_id: str) -> dict[str, Any] | None:
        with QueueLedger(self.tasks_dir) as ledger:
            return ledger.task(job_id)

    def _park(self, job_id: str, lanes: list[str], receipt: Path | None) -> None:
        reason = "escalation exhausted: " + ", ".join(lanes)
        with QueueLedger(self.tasks_dir) as ledger:
            if ledger.task(job_id) is not None:
                ledger.finish(job_id, "blocked", "BLOCKED", reason)
        self._record(
            job_id,
            MAX_ATTEMPTS,
            lanes[-1] if lanes else "",
            "parked",
            receipt,
            {
                "reason": reason,
                "lanes": lanes,
            },
        )

    def _close(
        self,
        job_id: str,
        attempt: int,
        role: str,
        event: str,
        receipt: Path | None,
        lane: LaneResult,
        detail: str,
    ) -> None:
        self._record(
            job_id,
            attempt,
            role,
            event,
            receipt,
            {
                "branch": lane.branch,
                "detail": detail,
                "summary": _one_line(prior_notes(lane.result_text)),
            },
        )

    def _record(
        self,
        job_id: str,
        attempt: int,
        lane_id: str,
        event: str,
        receipt: Path | None,
        detail: dict[str, Any],
        *,
        notify: bool = True,
    ) -> None:
        self.ledger.add(job_id, attempt, lane_id, event, detail)
        _append_receipt(
            receipt,
            {
                "at": _utc(),
                "attempt": attempt,
                "lane_id": lane_id,
                "event": event,
                "detail": detail,
            },
        )
        if notify:
            _emit(self.notices, job_id, event, {"lane": lane_id, "attempt": attempt, **detail})

    def _record_verdict(
        self,
        job_id: str,
        attempt: int,
        role: str,
        receipt: Path | None,
        tag: str,
        detail: str,
        accepted: bool,
    ) -> None:
        tag = tag if tag in _VERDICT_TAGS else "contract-miss"
        note = f"{tag}: {_one_line(detail)}"
        self._record(
            job_id,
            attempt,
            role,
            "verdict",
            receipt,
            {"tag": tag, "verdict": "accept" if accepted else "reject", "detail": detail},
            notify=False,
        )
        argv = [
            sys.executable,
            str(DEFAULT_DISPATCH),
            "--repo",
            str(self.main),
            "verdict",
            "--role",
            role,
            "--accept" if accepted else "--reject",
            "--note",
            note,
        ]
        try:
            self.verdict_runner(argv)
        except Exception:  # noqa: BLE001 — dispatcher verdict writes never stop the queue
            return

    def _note(self, job_id: str, event: str, detail: dict[str, Any]) -> None:
        _emit(self.notices, job_id, event, detail)


def write_brief(
    main: Path,
    source: Path,
    job_id: str,
    attempt: int,
    trigger: str,
    raw: dict[str, Any],
    receipt: dict[str, Any],
    prior: str,
    *,
    contract_kind: str = "",
    addendum_text: str = "",
    addendum_sha: str = "",
    role: str = "",
    pipeline_log: str = "",
) -> Path:
    """coding_task/TASK_*.md style brief for one escalation attempt."""
    step = _failing_step(receipt)
    stdout = _last_lines(str(step.get("stdout_tail") or ""))
    stderr = _last_lines(str(step.get("stderr_tail") or ""))
    setup = _setup_lines(stdout + "\n" + stderr)
    files = _likely_files(raw, step, stdout, stderr)
    body = _brief_body(job_id, attempt, trigger, raw, receipt, step, stdout, stderr, setup, files)
    if role:
        body = body.replace(f"# Lane {lane_role(job_id, attempt)} ", f"# Lane {role} ", 1)
    if pipeline_log:
        body += (
            f"\n\n## Pipeline log (warnings and errors, last 30 min)\n\n```\n{pipeline_log}\n```\n"
        )
    if addendum_text:
        body += (
            f"\n\n## Worker contract addendum: {contract_kind}"
            f" (sha256 {addendum_sha})\n\n{addendum_text}\n"
        )
    if attempt > 1 and prior.strip():
        body += "\n\n" + prior.strip() + "\n"
    path = _brief_path(main, job_id, attempt)
    path.write_text(body, encoding="utf-8")
    if source.resolve() != main.resolve():
        copy = _brief_path(source, job_id, attempt)
        copy.write_text(body, encoding="utf-8")
    return path


def decide(changes: LaneChanges, *, worktree: Path | None = None, base: str = "") -> _Decision:
    """Auto-merge only an allowlisted committed diff. Anything else is held or retried."""
    paths = changes.paths()
    if not paths:
        return _Decision("empty", "lane produced no diff", "empty")
    if changes.unstaged:
        return _Decision("uncommitted", "lane left tracked changes uncommitted", "uncommitted")
    held = [_hold_why(path) for path in paths if not _allowlisted(path)]
    if held:
        return _Decision("hold", "; ".join(held), "held-path")
    if worktree is not None and base:
        reason = _test_weakening(worktree, base)
        if reason:
            return _Decision("weakened", reason, "test-weakened")
    return _Decision("merge", "allowlisted", "merged")


def _test_weakening(worktree: Path, base: str) -> str | None:
    names = git_run(
        worktree, ["diff", "--name-status", "--find-renames", f"{base}...HEAD", "--", "tests/"]
    )
    if names.returncode != 0:
        return "could not inspect tests diff"
    changed: list[str] = []
    for line in names.stdout.splitlines():
        parts = line.split("\t")
        status, paths = parts[0], parts[1:]
        changed.extend(paths)
        if status.startswith("D") and any(path.endswith(".py") for path in paths):
            return f"deleted test file: {paths[0]}"
    diff = git_run(worktree, ["diff", "--unified=0", f"{base}...HEAD", "--", "tests/"])
    if diff.returncode != 0:
        return "could not inspect tests diff"
    for line in diff.stdout.splitlines():
        if re.match(r"^-\s*(?:async\s+)?def\s+test_", line):
            return f"removed test: {line[1:].strip()}"
        if line.startswith("+") and _SKIP_MARKER.search(line[1:]):
            return f"added skip or xfail marker: {line[1:].strip()}"
    for path in changed:
        if path.endswith(".py") and (reason := _weakened_assertion(worktree, base, path)):
            return reason
    return None


_SKIP_MARKER = re.compile(
    r"(?:pytest\.mark\.(?:skip|skipif|xfail)\b|pytest\.xfail\s*\(|"
    r"unittest\.skip(?:If|Unless)?\s*\()"
)


def _weakened_assertion(worktree: Path, base: str, path: str) -> str | None:
    old = git_run(worktree, ["show", f"{base}:{path}"])
    new_path = worktree / path
    if old.returncode != 0 or not new_path.is_file():
        return None
    try:
        old_asserts = _test_assertions(old.stdout)
        new_asserts = _test_assertions(new_path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeError):
        return f"could not compare test assertions: {path}"
    for name, assertions in old_asserts.items():
        replacements = new_asserts.get(name, [])
        for assertion in assertions:
            for required in _flatten_and(assertion):
                if not any(_assert_implies(candidate, required) for candidate in replacements):
                    return f"weakened or removed assertion in {path}:{name}"
    return None


def _test_assertions(source: str) -> dict[str, list[ast.expr]]:
    tree = ast.parse(source)
    return {
        node.name: [child.test for child in ast.walk(node) if isinstance(child, ast.Assert)]
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
    }


def _flatten_and(expression: ast.expr) -> list[ast.expr]:
    if isinstance(expression, ast.BoolOp) and isinstance(expression.op, ast.And):
        return [part for value in expression.values for part in _flatten_and(value)]
    return [expression]


def _assert_implies(candidate: ast.expr, required: ast.expr) -> bool:
    if ast.dump(candidate, include_attributes=False) == ast.dump(
        required, include_attributes=False
    ):
        return True
    if isinstance(candidate, ast.BoolOp):
        checks = [_assert_implies(value, required) for value in candidate.values]
        return any(checks) if isinstance(candidate.op, ast.And) else all(checks)
    if isinstance(required, ast.BoolOp) and isinstance(required.op, ast.Or):
        return any(_assert_implies(candidate, value) for value in required.values)
    if not isinstance(candidate, ast.Compare) or not isinstance(required, ast.Compare):
        return False
    if len(candidate.ops) != 1 or len(required.ops) != 1 or len(candidate.comparators) != 1:
        return False
    if ast.dump(candidate.left, include_attributes=False) != ast.dump(
        required.left, include_attributes=False
    ):
        return False
    left_value, right_value = candidate.comparators[0], required.comparators[0]
    if not isinstance(left_value, ast.Constant) or not isinstance(right_value, ast.Constant):
        return False
    if not isinstance(left_value.value, (int, float)) or not isinstance(
        right_value.value, (int, float)
    ):
        return False
    return _bound_implies(candidate.ops[0], left_value.value, required.ops[0], right_value.value)


def _bound_implies(
    new_op: ast.cmpop, new_value: float, old_op: ast.cmpop, old_value: float
) -> bool:
    if isinstance(old_op, (ast.Lt, ast.LtE)) and isinstance(new_op, (ast.Lt, ast.LtE)):
        return new_value < old_value or (
            new_value == old_value and (isinstance(old_op, ast.LtE) or isinstance(new_op, ast.Lt))
        )
    if isinstance(old_op, (ast.Gt, ast.GtE)) and isinstance(new_op, (ast.Gt, ast.GtE)):
        return new_value > old_value or (
            new_value == old_value and (isinstance(old_op, ast.GtE) or isinstance(new_op, ast.Gt))
        )
    return False


def inspect_changes(worktree: Path, main: Path) -> LaneChanges:
    base = git_run(main, ["rev-parse", "HEAD"]).stdout.strip()
    committed = _diff_names(worktree, ["diff", "--name-only", f"{base}...HEAD"])
    unstaged = _diff_names(worktree, ["diff", "--name-only", "HEAD"])
    untracked = _diff_names(worktree, ["ls-files", "--others", "--exclude-standard"])
    return LaneChanges(committed, unstaged, untracked)


def main_checkout(repo: Path) -> Path:
    proc = git_run(repo, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    if proc.returncode != 0 or not proc.stdout.strip():
        return repo
    common = Path(proc.stdout.strip())
    return common.parent if common.name == ".git" else common.parent


def git_run(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    for key in _GIT_ENV_KEYS:
        env.pop(key, None)
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def prior_notes(text: str) -> str:
    """The previous lane's RESULT and OPEN-RISK sections, for the next brief."""
    result = _section(text, "RESULT")
    risk = _section(text, "OPEN / RISK") or _section(text, "OPEN-RISK")
    parts = []
    if result:
        parts.append("## Previous RESULT\n\n" + result)
    if risk:
        parts.append("## Previous OPEN-RISK\n\n" + risk)
    return "\n\n".join(parts)


def _cancelled(status: str, reason: str) -> bool:
    return status == "CANCELLED" or "cancelled by operator" in reason.lower()


def _memory_trip(receipt: dict[str, Any], reason: str) -> bool:
    if "memory safety trip" in reason.lower():
        return True
    memory = receipt.get("memory")
    if isinstance(memory, dict) and memory.get("trips"):
        return True
    return any(isinstance(step, dict) and step.get("memory_trip") for step in _steps(receipt))


def _failed_step(receipt: dict[str, Any]) -> bool:
    return any(isinstance(step, dict) and step.get("state") == "failed" for step in _steps(receipt))


def _steps(receipt: dict[str, Any]) -> list[Any]:
    steps = receipt.get("steps")
    return steps if isinstance(steps, list) else []


def _output_text(receipt: dict[str, Any]) -> str:
    chunks = []
    for step in _steps(receipt):
        if isinstance(step, dict):
            chunks.append(str(step.get("stdout_tail") or ""))
            chunks.append(str(step.get("stderr_tail") or ""))
    return "\n".join(chunks)


def _failing_step(receipt: dict[str, Any]) -> dict[str, Any]:
    steps = [step for step in _steps(receipt) if isinstance(step, dict)]
    for step in steps:
        if step.get("memory_trip") or step.get("state") in {"failed", "stopped"}:
            return step
    return steps[-1] if steps else {}


def _allowlisted(path: str) -> bool:
    normal = path.replace("\\", "/").lstrip("./")
    return any(
        normal.startswith(prefix) or normal == prefix.rstrip("/") for prefix in _AUTO_PREFIXES
    )


def _hold_why(path: str) -> str:
    name = Path(path).name
    normal = path.replace("\\", "/").lstrip("./")
    if name == "Dockerfile" or name.startswith("Dockerfile"):
        return f"{path} is a Dockerfile"
    if normal.startswith("portal/"):
        return f"{path} is under portal/"
    if normal.startswith("scripts/"):
        return f"{path} is under scripts/"
    if normal.startswith("config/") and not normal.startswith("config/arm_jobs/"):
        return f"{path} is under config/ outside config/arm_jobs/"
    return f"{path} is outside the auto-merge allowlist"


def _brief_body(
    job_id: str,
    attempt: int,
    trigger: str,
    raw: dict[str, Any],
    receipt: dict[str, Any],
    step: dict[str, Any],
    stdout: str,
    stderr: str,
    setup: str,
    files: list[str],
) -> str:
    purpose = str(raw.get("purpose") or receipt.get("purpose") or "")
    argv = " ".join(str(part) for part in step.get("argv") or [])
    file_lines = "\n".join(f"- `{path}`" for path in files) or "- (none named by the receipt)"
    spec = json.dumps(raw, indent=2, sort_keys=True)
    return (
        f"# Lane {lane_role(job_id, attempt)} — repair blocked job {job_id}\n\n"
        f"Job `{job_id}` finished {receipt.get('status')} ({trigger}). "
        f"Purpose: {purpose}\n\n"
        "Jarvis Local asked for this repair. The orchestrator is not in the loop. "
        "Fix the failure below. Commit your repair on this branch "
        "(this brief overrides WORKER_CONTRACT §5). Do not push. "
        "Do not rebuild or restart the live stack.\n\n"
        f"## Failure\n\n- Trigger: {trigger}\n- Step: `{step.get('id', '')}`\n"
        f"- Argv: `{argv}`\n- Reason: {step.get('reason') or receipt.get('reason') or ''}\n\n"
        f"## Last stdout\n\n```\n{stdout}\n```\n\n## Last stderr\n\n```\n{stderr}\n```\n\n"
        f"## Canary SETUP rows\n\n```\n{setup or '(none)'}\n```\n\n"
        f"## Files most likely involved\n\n{file_lines}\n\n"
        f"## Job spec\n\n```json\n{spec}\n```\n"
    )


def _brief_path(repo: Path, job_id: str, attempt: int) -> Path:
    path = repo / "coding_task" / "escalations" / f"{_safe(job_id)}-{attempt}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _last_lines(text: str, limit: int = TAIL_LINES) -> str:
    lines = text.splitlines()
    return "\n".join(lines[-limit:])


def _setup_lines(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if "SETUP" in line)


def _likely_files(raw: dict[str, Any], step: dict[str, Any], stdout: str, stderr: str) -> list[str]:
    blob = "\n".join(
        [
            str(raw.get("purpose") or ""),
            " ".join(str(part) for part in step.get("argv") or []),
            stdout,
            stderr,
        ]
    )
    found = list(_PATH_RE.findall(blob))
    for part in step.get("argv") or []:
        text = str(part)
        if "/" in text or text.startswith("tests") or text.startswith("config"):
            found.append(text)
    return list(dict.fromkeys(found))


def _section(text: str, heading: str) -> str:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == f"## {heading}":
            start = index + 1
            break
    if start is None:
        return ""
    out: list[str] = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        out.append(line)
    return "\n".join(out).strip()


def _safe(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "-", name).strip("-")
    return cleaned or "job"


def _utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _one_line(value: object) -> str:
    return " ".join(str(value).split())[:300]


def _load_receipt(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _append_receipt(path: Path | None, event: dict[str, Any]) -> None:
    payload = _load_receipt(path)
    if not payload or path is None:
        return
    events = payload.get("escalations")
    if not isinstance(events, list):
        events = []
    events.append(event)
    payload["escalations"] = events
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    temporary.replace(path)


def _emit(notices: object, job_id: str, event: str, detail: dict[str, Any]) -> None:
    method = getattr(notices, "escalation", None)
    if method is None:
        return
    try:
        method(job_id, event, detail)
    except Exception:  # noqa: BLE001 — a notice must not stop the queue
        return


def _no_changes() -> LaneChanges:
    return LaneChanges((), (), ())


def _empty_lane(role: str, tier: str, code: int, text: str) -> LaneResult:
    return LaneResult(role, tier, code, text, f"lane/{_safe(role)}", None, _no_changes())


def _lane_worktree(repo: Path, role: str) -> Path:
    return repo.parent / f"{repo.name}-{_safe(role)}"


def _latest_log(role: str) -> str:
    directory = (
        Path.home() / ".claude" / "orchestrate" / "logs" / re.sub(r"[^A-Za-z0-9]", "_", role)
    )
    if not directory.is_dir():
        return ""
    logs = sorted(directory.glob("*.jsonl"), key=lambda path: path.stat().st_mtime)
    if not logs:
        return ""
    try:
        return logs[-1].read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _run_bounded(
    argv: list[str],
    timeout_s: float,
    poll_s: float,
    sleeper: Callable[[float], None],
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[str, int]:
    fd, name = tempfile.mkstemp(prefix="portal-esc-", suffix=".log")
    os.close(fd)
    path = Path(name)
    sink = path.open("w", encoding="utf-8")
    proc = subprocess.Popen(argv, stdout=sink, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        code = _wait_process(proc, timeout_s, poll_s, sleeper, cancel_check)
    finally:
        sink.close()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    path.unlink(missing_ok=True)
    return text, code


def _wait_process(
    proc: subprocess.Popen[Any],
    timeout_s: float,
    poll_s: float,
    sleeper: Callable[[float], None],
    cancel_check: Callable[[], bool] | None = None,
) -> int:
    deadline = time.monotonic() + timeout_s
    while proc.poll() is None:
        if cancel_check is not None and cancel_check():
            _stop_process(proc)
            break
        if time.monotonic() >= deadline:
            _stop_process(proc)
            break
        sleeper(poll_s)
    return proc.returncode if proc.returncode is not None else 124


def _stop_process(proc: subprocess.Popen[Any]) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (OSError, ProcessLookupError):
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            proc.kill()
        proc.wait(timeout=5)


def _diff_names(repo: Path, args: list[str]) -> tuple[str, ...]:
    proc = git_run(repo, args)
    if proc.returncode != 0:
        return ()
    return tuple(line.strip() for line in proc.stdout.splitlines() if line.strip())


def _gates(
    worktree: Path,
    main: Path,
    changes: LaneChanges,
    runner: GateRunner,
    *,
    spec: JobSpec,
    canary_runner: CanaryRunner,
    base: str,
) -> _GateResult:
    parent = Path(tempfile.mkdtemp(prefix="portal-esc-"))
    dest = parent / "merge"
    if not base:
        shutil.rmtree(parent, ignore_errors=True)
        return _GateResult(False, "gates-failed", "job source HEAD could not be read")
    added = git_run(main, ["worktree", "add", "--detach", str(dest), base])
    if added.returncode != 0:
        shutil.rmtree(parent, ignore_errors=True)
        return _GateResult(False, "gates-failed", "could not create throwaway merge worktree")
    try:
        _link_live_state(dest, main)
        if not _merge_into(dest, worktree, changes):
            return _GateResult(
                False, "gates-failed", "lane could not merge into throwaway worktree"
            )
        gated, why = _run_gates(dest, runner, main)
        if not gated:
            return _GateResult(
                False, "gates-failed", f"pytest or ruff failed in the throwaway merge\n{why}"
            )
        passed, output = _canaries_pass(spec, dest, canary_runner, tag=parent.name)
        if not passed:
            setup = _setup_lines(output)
            detail = "canary failed in the throwaway merge worktree"
            detail += f"\nCanary SETUP rows:\n{setup or _last_lines(output) or '(no output)'}"
            return _GateResult(False, "canary-failed", detail)
        return _GateResult(True, "", "gates and canaries passed")
    finally:
        git_run(main, ["worktree", "remove", "--force", str(dest)])
        shutil.rmtree(parent, ignore_errors=True)


#: Gitignored state a job tree reads from the live checkout (the Jarvis snapshot links the
#: same file). Without .env the canary's oMLX inventory read 401 → "not installed" (10-30).
#: Never .venv: `uv run` in the worktree would re-point main's editable install at it.
_LIVE_LINKS = (".env",)


def _link_live_state(dest: Path, main: Path) -> None:
    for name in _LIVE_LINKS:
        target, link = main / name, dest / name
        if target.exists() and not link.exists() and not link.is_symlink():
            link.symlink_to(target)


def _merge_into(dest: Path, worktree: Path, changes: LaneChanges) -> bool:
    head = git_run(worktree, ["rev-parse", "HEAD"]).stdout.strip()
    base = git_run(dest, ["rev-parse", "HEAD"]).stdout.strip()
    if head and head != base:
        merged = git_run(dest, ["merge", "--no-edit", head])
        if merged.returncode != 0:
            return False
    _copy_paths(worktree, dest, changes.untracked)
    return True


def _run_gates(dest: Path, runner: GateRunner, main: Path) -> tuple[bool, str]:
    venv = str(main / ".venv")
    for argv in _GATE_COMMANDS:
        cmd = [arg.replace("{venv}", venv) for arg in argv]
        result = runner(cmd, dest)
        code, output = result if isinstance(result, tuple) else (result, "")
        if code != 0:
            return False, f"{' '.join(cmd[1:4])} exited {code}\n{_last_lines(output, 30)}"
    return True, ""


#: Canary/preflight text that only the operator can fix (rebuild, re-pin, new campaign id).
_ENVIRONMENT_FAULTS = re.compile(
    r"instrument drift|is not HEAD's portal/|build 'unknown'|build unknown|"
    r"chat engine unreachable|pipeline build '?unreachable",
    re.IGNORECASE,
)


_PRODUCT_FAULTS = re.compile(
    r"pipeline served '[^']+', seat is|HTTP 507|would exceed host headroom|"
    r"Cannot load \S+: projected memory|Memory gate: no measurable source",
    re.IGNORECASE,
)


def _product_text(text: str) -> str | None:
    match = _PRODUCT_FAULTS.search(text)
    if match is None:
        return None
    line = text[text.rfind("\n", 0, match.start()) + 1 :].split("\n", 1)[0]
    return f"serving fault (pipeline, not harness): {line.strip()[:300]}"


def _pipeline_log_excerpt(minutes: int = 30, limit: int = 40) -> str:
    """Pipeline WARNING/ERROR and load-guard lines from the failure window."""
    name = os.environ.get("PORTAL_PIPELINE_CONTAINER", "portal5-pipeline")
    try:
        proc = subprocess.run(
            ["docker", "logs", "--since", f"{minutes}m", name],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    lines = [
        line
        for line in (proc.stdout + proc.stderr).splitlines()
        if line.startswith(("WARNING", "ERROR")) or "load_guard" in line
    ]
    return "\n".join(line[:300] for line in lines[-limit:])


def _environment_text(text: str) -> str | None:
    match = _ENVIRONMENT_FAULTS.search(text)
    if match is None:
        return None
    line = text[text.rfind("\n", 0, match.start()) + 1 :].split("\n", 1)[0]
    return f"environment fault (operator: rebuild/re-pin/new campaign id): {line.strip()[:300]}"


def deployed_build() -> str:
    url = os.environ.get("PORTAL_ARM_PIPELINE_URL", "http://127.0.0.1:9099").rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=5) as response:
            return str(json.loads(response.read()).get("build_sha") or "unknown")
    except (OSError, ValueError):
        return "unreachable"


def environment_fault(
    main: Path, source: Path, deployed: Callable[[], str] = deployed_build
) -> str | None:
    """What must hold before a lane is spent: what the gates test is what lands, and what
    lands is what the stack runs (10-30 rest-8: five setup rejections)."""
    if git_run(main, ["status", "--porcelain", "--untracked-files=no"]).stdout.strip():
        return "main checkout has uncommitted tracked changes"
    if git_run(main, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() != "main":
        return "main checkout is not on main"
    head = git_run(main, ["rev-parse", "HEAD"]).stdout.strip()
    if source.is_dir() and source.resolve() != main.resolve() and (source / ".git").exists():
        if git_run(source, ["status", "--porcelain", "--untracked-files=no"]).stdout.strip():
            return f"job source {source} has uncommitted tracked changes"
        pinned = git_run(source, ["rev-parse", "HEAD"]).stdout.strip()
        if pinned != head:
            return (
                f"job source {source} is pinned at {pinned[:12]}, main is {head[:12]}: "
                "re-pin (./launch.sh rebuild) before escalating"
            )
    build = deployed()
    if not re.fullmatch(r"[0-9a-f]{7,40}", build):
        return f"deployed pipeline build is {build!r}"
    for path in ("portal", "Dockerfile.pipeline"):
        live = git_run(main, ["rev-parse", f"{build}:{path}"]).stdout.strip()
        if not live or live != git_run(main, ["rev-parse", f"HEAD:{path}"]).stdout.strip():
            return f"deployed build {build[:12]} {path} differs from main: ./launch.sh rebuild"
    return None


def wfe_campaigns_root() -> Path:
    """The WFE campaign directory: PORTAL_DATA_ROOT, else ~/AI_Output/portal-data."""
    data = Path(os.environ.get("PORTAL_DATA_ROOT", str(Path.home() / "AI_Output" / "portal-data")))
    return data / "tests" / "wfe" / "results" / "campaigns"


def archive_canary_campaigns(
    tasks_dir: Path,
    campaigns_root: Path | None = None,
    *,
    now: datetime | None = None,
) -> list[str]:
    """Rename `*_canary` dirs to `<name>.stale_<UTC>`. Refuses while a job runs; never deletes."""
    root = campaigns_root if campaigns_root is not None else wfe_campaigns_root()
    with QueueLedger(tasks_dir) as ledger:
        if any(item["state"] == "running" for item in ledger.items()):
            return ["refused: a job is running"]
    if not root.is_dir():
        return []
    stamped = now or datetime.now(UTC)
    lines: list[str] = []
    for path in sorted(p for p in root.iterdir() if p.is_dir() and p.name.endswith("_canary")):
        dest = archive_stale(path, stamped)
        lines.append(f"archived {path.name} -> {dest.name}")
    return lines


def archive_stale(path: Path, now: datetime | None = None) -> Path:
    """Rename `path` aside as `<name>.stale_<UTC>` — collision-safe, never deletes."""
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%MZ")
    dest = path.with_name(f"{path.name}.stale_{stamp}")
    n = 1
    while dest.exists():  # a second archive in the same minute keeps both, never skips
        n += 1
        dest = path.with_name(f"{path.name}.stale_{stamp}_{n}")
    path.rename(dest)
    return dest


def pin_job_sources(tasks_dir: Path, repo: Path) -> list[str]:
    """Re-pin every queued or blocked job's source worktree to main HEAD (run by
    `./launch.sh rebuild`, so a rebuild and the snapshot pin are one step — 10-30)."""
    from portal.modules.orchestration.queue import QueueLedger

    main = main_checkout(repo)
    with QueueLedger(tasks_dir) as ledger:
        items = ledger.items()
    if any(item["state"] == "running" for item in items):
        return ["refused: a job is running; re-pin after it finishes"]
    head = git_run(main, ["rev-parse", "HEAD"]).stdout.strip()
    sources = {
        Path(str(item["source_dir"]))
        for item in items
        if item["state"] in {"queued", "blocked"} and item.get("source_dir")
    }
    out: list[str] = []
    for source in sorted(sources):
        if not (source / ".git").is_file() or main_checkout(source) != main:
            continue
        if git_run(source, ["status", "--porcelain", "--untracked-files=no"]).stdout.strip():
            out.append(f"refused: {source} has uncommitted tracked changes")
        elif _repin(main, source):
            out.append(f"pinned {source} at {head[:12]}")
        else:
            out.append(f"refused: {source} did not re-pin")
    return out


def _land(main: Path, lane: LaneResult, message: str) -> str | None:
    if lane.worktree is None:
        return None
    if not _merge_head(main, lane.worktree, message):
        return None
    if not _commit_untracked(main, lane.changes.untracked, message):
        return None
    return git_run(main, ["rev-parse", "--short", "HEAD"]).stdout.strip()


def _merge_head(main: Path, worktree: Path, message: str) -> bool:
    head = git_run(worktree, ["rev-parse", "HEAD"]).stdout.strip()
    base = git_run(main, ["rev-parse", "HEAD"]).stdout.strip()
    if not head or head == base:
        return True
    merged = git_run(main, ["merge", "--no-ff", "--no-edit", "-m", message, head])
    if merged.returncode != 0:
        # Never leave conflict markers in the live checkout (launchd scripts and mounted
        # config read from it): back the merge out and report failure.
        git_run(main, ["merge", "--abort"])
        return False
    return True


def _commit_untracked(main: Path, paths: Sequence[str], message: str) -> bool:
    if not paths:
        return True
    if git_run(main, ["add", "-f", "--", *paths]).returncode != 0:
        return False
    if git_run(main, ["diff", "--cached", "--quiet"]).returncode == 0:
        return True
    return git_run(main, ["commit", "-m", message]).returncode == 0


def _repin(main: Path, source: Path) -> bool:
    if source.resolve() == main.resolve() or not (source / ".git").exists():
        return True
    # Untracked files (job-written reports) do not block a detached checkout; only
    # tracked edits would be lost.
    if git_run(source, ["status", "--porcelain", "--untracked-files=no"]).stdout.strip():
        return False
    sha = git_run(main, ["rev-parse", "HEAD"]).stdout.strip()
    return git_run(source, ["checkout", "--detach", sha]).returncode == 0


def _copy_paths(src: Path, dest: Path, paths: Sequence[str]) -> None:
    if src.resolve() == dest.resolve():
        return
    for rel in paths:
        origin = src / rel
        if not origin.is_file():
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origin, target)


#: Clean canary passes a lane fix needs: one pass proves nothing against an intermittent
#: fault (10-30: the same canary passed 7/7, then failed 1/7).
CANARY_PASSES = 2


def _canaries_pass(
    spec: JobSpec, cwd: Path, runner: CanaryRunner, *, tag: str = ""
) -> tuple[bool, str]:
    canaries = [step for step in spec.steps if step.canary_of]
    for n in range(1, CANARY_PASSES + 1):
        for step in canaries:
            argv = _throwaway_campaign(step.argv, f"{tag}p{n}" if tag else "")
            code, output = runner(argv, cwd, step.timeout_seconds)
            if code != 0:
                return False, f"{step.step_id} pass {n} exited {code}\n{output}"
    return True, ""


def _throwaway_campaign(argv: Sequence[str], tag: str) -> list[str]:
    """The job's canary campaign holds the deployed build's baseline; a lane changing the
    harness or portal/ always trips its drift guard (10-30). Each attempt canaries into its
    own fresh campaign id instead."""
    out = list(argv)
    if tag and len(out) > 1 and Path(out[0]).name == "wfe_campaign.sh":
        out[1] = f"{out[1]}_{re.sub(r'[^0-9a-z]', '', tag.lower())}"
    return out


def _subprocess_gate(argv: Sequence[str], cwd: Path) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            list(argv), cwd=cwd, check=False, capture_output=True, text=True, timeout=GATE_TIMEOUT_S
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return proc.returncode, "\n".join(part for part in (proc.stdout, proc.stderr) if part)


def _subprocess_canary(argv: Sequence[str], cwd: Path, timeout_s: float) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            list(argv), cwd=cwd, check=False, capture_output=True, text=True, timeout=timeout_s
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return proc.returncode, "\n".join(part for part in (proc.stdout, proc.stderr) if part)


def _subprocess_verdict(argv: Sequence[str]) -> int:
    proc = subprocess.run(list(argv), capture_output=True, text=True, check=False, timeout=120)
    return proc.returncode


def _retry_due(stamp: str) -> bool:
    try:
        due = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except ValueError:
        return False
    return due <= datetime.now(UTC)
