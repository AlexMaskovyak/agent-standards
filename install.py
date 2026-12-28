#!/usr/bin/env python3
"""Install committed agent rules and optional private instructions for the current user."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parent
RULES = Path.home() / ".agents" / "AGENTS.md"
PRIVATE = RULES.with_name("personal.md")


def main() -> None:
    """Install clean HEAD by default. Exit unsuccessfully on invalid input or Git or file errors."""
    # Validate local inputs before advancing the checkout.
    update_requested = parse_update_request()
    changes = git("status", "--porcelain", "--untracked-files=all")
    if changes:
        sys.exit("Preserve local changes and retry from a clean checkout.")
    if RULES.is_symlink():
        sys.exit(f"Refusing to replace a link at {RULES}.")
    preferences = private_rules()
    if update_requested:
        update_main()

    # Report the exact commit used for the installation.
    revision = commit_id("HEAD")
    standards = git("show", f"{revision}:AGENTS.md")
    if not standards.strip():
        sys.exit("The selected revision contains empty rules.")
    install_rules(standards, preferences)
    print(f"Installed {revision} at {RULES}")


def parse_update_request() -> bool:
    """Return True for one --update flag or False for no arguments. Reject extra arguments before Git runs."""
    # Repeating a flag is an error because the command accepts only one option.
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--update", action="count", default=0, help="First advance clean main to origin/main.")
    options = parser.parse_args()
    if options.update > 1:
        parser.error("Specify --update only once.")
    return bool(options.update)


def private_rules() -> bytes:
    """Return optional personal.md bytes. Reject empty files and invalid paths."""
    # A missing file selects the shared rules alone.
    missing = not PRIVATE.exists() and not PRIVATE.is_symlink()
    if missing:
        return b""
    if not PRIVATE.is_file():
        sys.exit(f"Expected a file at {PRIVATE}.")
    preferences = PRIVATE.read_bytes()
    if not preferences.strip():
        sys.exit(f"Expected nonempty rules in {PRIVATE}.")
    return preferences


def update_main() -> None:
    """Fetch origin/main and fast-forward local main. Reject other branches and unpublished local history."""
    # A fast-forward alone also succeeds when local main is ahead of origin.
    branch = git("branch", "--show-current").strip()
    if branch != b"main":
        sys.exit("Switch to main before updating.")
    git("fetch", "origin", "refs/heads/main")
    target = commit_id("FETCH_HEAD")
    local_commits = git("rev-list", "--max-count=1", f"{target}..HEAD")
    if local_commits:
        sys.exit("Local main has separate commits. Inspect git log before retrying.")
    git("merge", "--ff-only", target)


def commit_id(reference: str) -> str:
    """Return the full Git object ID or propagate a failed lookup.

    Args:
        reference: HEAD for the current checkout or FETCH_HEAD for the fetched revision.
    """
    identifier = git("rev-parse", "--verify", reference)
    return identifier.strip().decode("ascii")


def install_rules(standards: bytes, preferences: bytes) -> None:
    """Replace the shared file atomically. A write failure leaves the previous file in place.

    Args:
        standards: Nonempty AGENTS.md bytes from the selected commit.
        preferences: Private file bytes, empty for a public-only installation.
    """
    # Separate the two Markdown sources with a blank line.
    contents = standards
    if preferences:
        contents += b"\n" + preferences

    # Stage beside the destination for a single rename on the same filesystem.
    RULES.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=RULES.parent) as directory:
        pending = Path(directory) / RULES.name
        pending.touch(mode=0o600)
        pending.write_bytes(contents)
        pending.replace(RULES)


def git(*arguments: str) -> bytes:
    """Run Git in this checkout and return raw output. Propagate command failures.

    Args:
        arguments: Git subcommand followed by its options and operands.
    """
    return subprocess.check_output(["git", *arguments], cwd=CHECKOUT)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
