"""oMLX restart helpers target the live service (venv LaunchAgent or brew)."""

import os
import subprocess

import scripts.omlx_venv_install as venv_install
from scripts.omlx_venv_install import (
    OMLX_BREW_SERVICE,
    OMLX_VENV_LABEL,
    omlx_restart_command,
    venv_service_active,
)


def _fake_run(returncode: int, calls: list[list[str]]):
    def run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, returncode)

    return run


def test_venv_service_active_requires_a_venv_python(tmp_path, monkeypatch):
    calls: list[list[str]] = []
    monkeypatch.setattr(venv_install.subprocess, "run", _fake_run(0, calls))
    assert venv_service_active(tmp_path) is False
    assert calls == []


def test_venv_service_active_probes_the_venv_launchagent(tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "python").write_text("")
    calls: list[list[str]] = []
    monkeypatch.setattr(venv_install.subprocess, "run", _fake_run(0, calls))
    assert venv_service_active(tmp_path) is True
    assert calls == [["launchctl", "print", f"gui/{os.getuid()}/{OMLX_VENV_LABEL}"]]

    calls.clear()
    monkeypatch.setattr(venv_install.subprocess, "run", _fake_run(1, calls))
    assert venv_service_active(tmp_path) is False


def test_restart_command_kickstarts_the_venv_agent(monkeypatch):
    monkeypatch.setattr(venv_install, "venv_service_active", lambda venv=None: True)
    assert omlx_restart_command() == [
        "launchctl",
        "kickstart",
        "-k",
        f"gui/{os.getuid()}/{OMLX_VENV_LABEL}",
    ]


def test_restart_command_falls_back_to_brew(monkeypatch):
    monkeypatch.setattr(venv_install, "venv_service_active", lambda venv=None: False)
    assert omlx_restart_command() == ["brew", "services", "restart", OMLX_BREW_SERVICE]
