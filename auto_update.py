#!/usr/bin/env python3
"""Register or remove the logged-in macOS user's periodic agent rules updater."""

import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

LABEL = "com.alexmaskovyak.agent-standards-update"
INTERVAL_SECONDS = 900
LAUNCHCTL = "/bin/launchctl"


def job_definition(installer: Path, python: Path, log: Path) -> dict:
    """Return launchd configuration for the absolute installer, interpreter and private log paths."""
    return {
        "Label": LABEL,
        "ProgramArguments": [str(python), str(installer), "--update"],
        "RunAtLoad": True,
        "StartInterval": INTERVAL_SECONDS,
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
        "EnvironmentVariables": {"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
    }


def registration(home: Path) -> tuple[Path, str, str]:
    """Return the per-user plist path, launchd domain and service name."""
    domain = f"gui/{os.getuid()}"
    return home / "Library" / "LaunchAgents" / f"{LABEL}.plist", domain, f"{domain}/{LABEL}"


def enable(home: Path, installer: Path, python: Path) -> None:
    """Validate existing local rules first, then install and start a new background job.

    An existing registration is left untouched; disable it explicitly before replacing it.
    """
    plist, domain, service = registration(home)
    if plist.exists() or plist.is_symlink():
        sys.exit(f"Schedule already exists at {plist}. Use --status or --disable first.")
    if subprocess.run([LAUNCHCTL, "print", service], capture_output=True).returncode == 0:
        sys.exit("The updater is already registered. Use --status or --disable first.")

    # Do not schedule an installation that already needs manual recovery.
    subprocess.run([str(python), str(installer), "--update"], check=True)
    subprocess.run([str(python), str(installer), "--check"], check=True)

    # Make a private log and publish the plist without overwriting an existing file.
    log = home / ".agents" / "auto-update.log"
    if log.is_symlink() or (log.exists() and not log.is_file()):
        sys.exit(f"Expected a regular log file at {log}.")
    log.touch(mode=0o600, exist_ok=True)
    log.chmod(0o600)
    plist.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=plist.parent) as pending:
        pending.write(plistlib.dumps(job_definition(installer, python, log)))
        pending.flush()
        os.link(pending.name, plist)
    try:
        subprocess.run([LAUNCHCTL, "bootstrap", domain, str(plist)], check=True)
    except subprocess.CalledProcessError:
        # Keep the definition for troubleshooting a partially loaded service.
        sys.exit(f"Could not start the updater. Inspect {plist} and run --status or --disable.")
    print(f"Automatic updates enabled at login and every {INTERVAL_SECONDS // 60} minutes. Log: {log}")


def disable(home: Path) -> None:
    """Unload this user's updater before removing its plist; never change installed rules."""
    plist, _, service = registration(home)
    running = subprocess.run([LAUNCHCTL, "print", service], capture_output=True).returncode == 0
    if running:
        subprocess.run([LAUNCHCTL, "bootout", service], check=True)
    plist.unlink(missing_ok=True)
    print("Automatic updates disabled. Installed instructions are unchanged.")


def main() -> None:
    """Handle a single explicit scheduling operation on macOS."""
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
    if options.enable:
        enable(home, installer, Path(sys.executable).absolute())
    elif options.disable:
        disable(home)
    else:
        _, _, service = registration(home)
        sys.exit(subprocess.run([LAUNCHCTL, "print", service]).returncode)


if __name__ == "__main__":
    main()
