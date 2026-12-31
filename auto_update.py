#!/usr/bin/env python3
"""Register or remove the logged-in macOS user's periodic agent rules updater."""

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
import time
from typing import Optional

LABEL = "com.alexmaskovyak.agent-standards-update"
INTERVAL_SECONDS = 900
WAIT_SECONDS = 60
POLL_SECONDS = 1
IDLE_STATES = ("not running", "waiting")
LAUNCHCTL = "/bin/launchctl"
PLUTIL = "/usr/bin/plutil"
EXECUTABLE_SEARCH_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"


@dataclass(frozen=True)
class JobStatus:
    """Record macOS service state, run count and last exit code, if available."""

    state: str
    runs: int
    exit_code: Optional[int]


def job_definition(installer: Path, python: Path, log: Path) -> dict:
    """Return launchd configuration for the absolute installer, interpreter and private log paths."""
    return {
        "Label": LABEL,
        "ProgramArguments": [str(python), "-I", str(installer), "--update"],
        "RunAtLoad": True,
        "StartInterval": INTERVAL_SECONDS,
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
        "EnvironmentVariables": {
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ASKPASS": "/usr/bin/false",
            "SSH_ASKPASS": "/usr/bin/false",
            "GIT_SSH_COMMAND": "/usr/bin/ssh -o BatchMode=yes -o ConnectTimeout=15",
            "PATH": EXECUTABLE_SEARCH_PATH,
        },
    }


def registration(home: Path) -> tuple[Path, str, str]:
    """Return the per-user plist path, launchd domain and service name."""
    domain = f"gui/{os.getuid()}"
    return home / "Library" / "LaunchAgents" / f"{LABEL}.plist", domain, f"{domain}/{LABEL}"


def schedule_status(service: str) -> JobStatus:
    """Read the service state and last result; distinguish missing jobs from inspection errors."""
    # Match dotfiles: only an explicit missing-service response denotes an unloaded job.
    result = subprocess.run([LAUNCHCTL, "print", service], check=False, capture_output=True, text=True)
    if result.returncode:
        if "Could not find service" not in result.stderr:
            raise RuntimeError(result.stderr.strip() or "Could not inspect the macOS update service.")
        return JobStatus("unloaded", 0, None)

    # Keep the first occurrence of each field before nested resource group states.
    fields = {}
    for match in re.finditer(r"^\s*(state|runs|last exit code) = (.+)$", result.stdout, re.MULTILINE):
        name, value = match.groups()
        fields.setdefault(name, value)
    exit_code = fields.get("last exit code", "")
    return JobStatus(fields.get("state", "unknown"), int(fields.get("runs", 0)),
                     int(exit_code) if exit_code.lstrip("-").isdecimal() else None)


def idle_schedule(service: str) -> bool:
    """Return whether the service is loaded; refuse to interrupt an active or unknown state."""
    state = schedule_status(service).state
    if state not in (*IDLE_STATES, "unloaded"):
        raise RuntimeError("Update busy or state unknown. Wait for --status to show an idle job.")
    return state != "unloaded"


def check_managed_paths(home: Path, *paths: Path) -> None:
    """Reject symlinks below home in each managed path, including parents."""
    # Stop at the first link rather than following it into an unmanaged directory.
    for path in paths:
        current = home
        for component in path.relative_to(home).parts:
            current /= component
            if current.is_symlink():
                raise RuntimeError(f"Found a symbolic link at {current}. Restore a regular path first.")


def wait_for_result(service: str, log: Path, previous_runs: int = 0) -> None:
    """Wait up to 60 seconds for a new completed run without stopping the service."""
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        status = schedule_status(service)
        if status.state in IDLE_STATES and status.runs > previous_runs and status.exit_code is not None:
            if status.exit_code:
                raise RuntimeError(f"Automatic update failed. Read the latest error in {log}.")
            print("Automatic update check passed.")
            return
        time.sleep(POLL_SECONDS)
    raise RuntimeError("Automatic update still unconfirmed. Run --status.")


def enable(home: Path, installer: Path, python: Path) -> None:
    """Verify local rules, validate the new plist, enable the job and confirm its first run.

    Existing registrations are not replaced; disable the idle job before replacing it.
    """
    plist, domain, service = registration(home)
    log = home / ".agents" / "auto-update.log"
    check_managed_paths(home, plist, log)
    if plist.exists() or idle_schedule(service):
        raise RuntimeError("Schedule already exists. Use --status or --disable first.")

    # Do not schedule an installation that already needs manual recovery.
    subprocess.run([str(python), "-I", str(installer), "--update"], check=True, stdin=subprocess.DEVNULL)
    subprocess.run([str(python), "-I", str(installer), "--check"], check=True, stdin=subprocess.DEVNULL)

    # Recheck managed paths after the installer runs, and validate the staged plist.
    check_managed_paths(home, plist, log)
    if log.exists() and not log.is_file():
        raise RuntimeError(f"Expected a regular log file at {log}.")
    log.touch(mode=0o600, exist_ok=True)
    log.chmod(0o600)
    plist.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=plist.parent) as pending:
        pending.write(plistlib.dumps(job_definition(installer, python, log)))
        pending.flush()
        subprocess.run([PLUTIL, "-lint", pending.name], check=True)
        os.link(pending.name, plist)

    # Enable explicitly so a previously disabled job can be loaded again.
    # Keep the validated plist on registration failure for inspection and recovery.
    subprocess.run([LAUNCHCTL, "enable", service], check=True)
    subprocess.run([LAUNCHCTL, "bootstrap", domain, str(plist)], check=True)
    print(f"Automatic updates enabled at login and every {INTERVAL_SECONDS // 60} minutes. Log: {log}", flush=True)
    wait_for_result(service, log)


def disable(home: Path) -> None:
    """Unload an idle job and disable login loading; leave installed rules untouched."""
    plist, _, service = registration(home)
    check_managed_paths(home, plist)
    if idle_schedule(service):
        subprocess.run([LAUNCHCTL, "bootout", service], check=True)
    subprocess.run([LAUNCHCTL, "disable", service], check=True)
    plist.unlink(missing_ok=True)
    print("Automatic updates disabled. Installed instructions are unchanged.")


def main() -> None:
    """Handle one explicit scheduling operation on macOS and report actionable failures."""
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--enable", action="store_true", help="Update rules and register a recurring job.")
    modes.add_argument("--disable", action="store_true", help="Remove the recurring job.")
    modes.add_argument("--status", action="store_true", help="Show launchd's current service status.")
    options = parser.parse_args()
    if sys.platform != "darwin":
        sys.exit("This command requires macOS and a logged-in desktop user.")
    home = Path.home()
    installer = Path(__file__).resolve().with_name("install.py")
    try:
        if options.enable:
            enable(home, installer, Path(sys.executable).absolute())
        elif options.disable:
            disable(home)
        else:
            _, _, service = registration(home)
            status = schedule_status(service)
            print(f"State: {status.state}; runs: {status.runs}; last exit code: {status.exit_code}")
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
