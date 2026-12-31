#!/usr/bin/env python3
"""Install committed agent rules, optional private instructions and managed skills for the current user."""

import argparse
from base64 import b64decode, b64encode
from contextlib import contextmanager
from dataclasses import dataclass
from difflib import unified_diff
from typing import Iterator
import ctypes
import fcntl
import os
import stat
from typing import Optional
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parent
RULES = Path.home() / ".agents" / "AGENTS.md"
STATE = RULES.with_name("install-state.json")
PRIVATE = RULES.with_name("personal.md")
CLAUDE_RECEIPT = RULES.with_name("claude-instruction-load.json")
MAX_ROLLOUT_BYTES = 32 * 1024 * 1024


def main() -> None:
    """Check local rules or install a clean revision. Stop before updating if edits could be lost."""
    # Compare the installed file with the previous output before changing the checkout.
    options = parse_options()
    if options.record_claude_load:
        record_claude_load()
        return
    clean_checkout()
    # Promotion can prepare a public commit on a feature branch; read-only previews do not publish.
    installs_or_checks = not options.promote and not options.dry_run
    if installs_or_checks:
        require_main_branch()
    preferences = private_rules()
    revision = commit_id("HEAD")
    standards = public_rules(revision)
    contents = combined_rules(standards, preferences)
    previous = local_files()
    if options.promote:
        promote(revision, Sources(standards, preferences), previous, options.dry_run)
        return
    if options.recover:
        recover(revision, Sources(standards, preferences), previous, options.dry_run)
        if not options.dry_run:
            require_managed_skills(sync_managed_skills(revision, apply=True))
        return
    checkpoint = verified_checkpoint(previous, contents)

    # A check always uses local inputs and never initializes a missing checkpoint.
    if options.check:
        expected = fingerprints(revision, standards, preferences, contents)
        if not checkpoint:
            sys.exit("No checkpoint. Run install.py to initialize it.")
        if checkpoint != expected:
            sys.exit("Local sources changed. Run install.py to install them.")
        print(f"Current at {revision}: {RULES}")
        verify_installation(revision, contents, apply=False)
        return

    # Refresh the public source only after validating the old installation.
    if options.update:
        committed_skill_names(revision, CHECKOUT / "skills")
        update_main()
        revision = commit_id("HEAD")
        standards = public_rules(revision)
        contents = combined_rules(standards, preferences)

    # Periodic updates must not replace an already-current installation.
    if options.update and checkpoint == fingerprints(revision, standards, preferences, contents):
        print(f"Current at {revision}: {RULES}")
        verify_installation(revision, contents, apply=True)
        return

    # Bind the checkpoint to exactly the bytes being installed.
    state = installation_state(revision, Sources(standards, preferences), contents)
    install_rules(contents, state, previous)
    print(f"Installed {revision} at {RULES}")
    if options.update:
        verify_installation(revision, contents, apply=True)
    else:
        require_managed_skills(sync_managed_skills(revision, apply=True))


def verify_installation(revision: str, contents: bytes, apply: bool) -> None:
    """Reconcile or check skills and report shared rules connections for the revision.

    contents is the expected installed rules. apply permits updating skills and
    runtime registration. Report both kinds of connection failures where possible.
    """
    skills_valid = sync_managed_skills(revision, apply)
    verify_agent_connections(Path.home(), RULES, contents, configure_runtime=apply)
    require_managed_skills(skills_valid)


def require_managed_skills(valid: bool) -> None:
    """Exit unsuccessfully when the skill connection check returned False."""
    if not valid:
        sys.exit("One or more managed skill connections need attention. See README.md.")


def sync_managed_skills(revision: str, apply: bool) -> bool:
    """Use Skillshare to reconcile or verify committed global skills.

    revision identifies the installed Git commit; apply permits configuring
    detected targets and running normal sync, never force or collection.
    """
    # Keep Git and instruction governance in the existing installer.
    require_main_branch()
    source = CHECKOUT / "skills"
    names = committed_skill_names(revision, source)
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    # Match the CLI's override precedence and working directory, including relative paths.
    config = CHECKOUT / Path(os.environ.get("SKILLSHARE_CONFIG") or config_home / "skillshare" / "config.yaml")
    config_exists = config.exists() or config.is_symlink()
    if not names and not config_exists:
        return True

    # Never install an executable or replace somebody else's configuration unattended.
    binary = shutil.which("skillshare")
    if not binary:
        print("Managed skills need attention: install Skillshare (brew install skillshare).")
        return False
    home = Path.home().resolve()
    discovery = skill_discovery_roots(home)
    roots = safe_skill_roots(home, discovery.roots)
    all_roots_safe = len(roots) == len(discovery.roots)
    discovery_complete = all_roots_safe and not discovery.failed

    # Serialize configuration and sync; check never initializes missing configuration.
    try:
        if apply:
            with installation_lock(runtime_observation=True):
                clean_checkout()
                require_main_branch()
                if commit_id("HEAD") != revision:
                    sys.exit("Skill source revision changed during installation. Retry.")
                valid = reconcile_skillshare(binary, config, source, names, roots, apply=True,
                                             discovery_complete=discovery_complete)
        else:
            valid = reconcile_skillshare(binary, config, source, names, roots, apply=False,
                                         discovery_complete=discovery_complete)
    except RuntimeError:
        print("Skillshare writes deferred: another installer is active. Checking existing configuration.")
        valid = reconcile_skillshare(binary, config, source, names, roots, apply=False,
                                         discovery_complete=discovery_complete)
    return valid and discovery_complete


def protected_skillshare_command(binary: str, read_only: bool) -> list[str]:
    """Return a write-protected command prefix for the resolved Skillshare binary.

    read_only blocks all filesystem writes during inspection; otherwise allow
    native configuration and target mutations while protecting the checkout.
    Keep real paths visible. Raise OSError if protection is unavailable.
    """
    # Even native status/diff can migrate configuration and write operation logs.
    if sys.platform == "darwin":
        sandbox = shutil.which("sandbox-exec")
        if sandbox:
            if read_only:
                profile = '(version 1)(allow default)(deny file-write*)(allow file-write* (literal "/dev/null"))'
                return [sandbox, "-p", profile, binary]
            profile = '(version 1)(allow default)(deny file-write* (subpath (param "CHECKOUT")))'
            return [sandbox, "-D", f"CHECKOUT={CHECKOUT}", "-p", profile, binary]
        raise OSError("Skillshare write protection requires macOS sandbox-exec.")
    if sys.platform.startswith("linux"):
        sandbox = shutil.which("bwrap")
        if sandbox:
            if read_only:
                mounts = ["--ro-bind", "/", "/"]
            else:
                mounts = ["--bind", "/", "/", "--ro-bind", str(CHECKOUT), str(CHECKOUT)]
            return [sandbox, *mounts, "--dev", "/dev", "--unshare-pid", "--proc", "/proc", "--", binary]
        raise OSError("Skillshare write protection requires Bubblewrap (bwrap) on Linux.")
    raise OSError("Skillshare requires macOS or Linux write protection.")


def skillshare(command: list[str], *arguments: str) -> bytes:
    """Run the installed CLI in global, noninteractive mode and return stdout.

    command is the executable prefix, optionally write-protected; arguments
    are native subcommand flags.
    Disable background version checks. Propagate a failed command with diagnostics.
    """
    # The launchd job must not prompt, fetch releases or interpret shell syntax.
    environment = dict(os.environ, SKILLSHARE_AUTO_UPDATE_CHECK="false", NO_COLOR="1")
    result = subprocess.run([*command, *arguments, "-g"], stdin=subprocess.DEVNULL,
                            capture_output=True, env=environment, cwd=CHECKOUT)
    if result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        if not message:
            message = result.stdout.decode("utf-8", errors="replace").strip()
        raise OSError(f"Skillshare {' '.join(arguments)} failed: {message}")
    # The CLI writes startup migration notices before its JSON; keep the notice visible.
    output = result.stdout
    if "--json" in arguments:
        lines = output.splitlines(keepends=True)
        migration_notice = (b"! Moving legacy data ", b"! Legacy migration failed: ",
                            "✓ Moved legacy data ".encode())
        while lines and lines[0].startswith(migration_notice):
            print("Skillshare startup notice:", lines.pop(0).decode("utf-8", errors="replace").strip())
        output = b"".join(lines)
    return output


def reconcile_skillshare(
    binary: str, config: Path, source: Path, names: set[str], roots: list[Path], apply: bool,
    discovery_complete: bool
) -> bool:
    """Configure the canonical source and missing targets, then use native sync/diff.

    config names the global Skillshare configuration; source and names have
    been validated against Git. roots contains safe discovery directories.
    apply is False for a check with no configuration or skill writes.
    discovery_complete permits retiring targets only after complete discovery.
    """
    # Initialize only an absent config; do not import provider-local files or create a nested repo.
    try:
        query_command = protected_skillshare_command(binary, read_only=True)
        # Even authorized native operations cannot migrate local metadata into the public Git source.
        write_command = protected_skillshare_command(binary, read_only=False)
        config_exists = config.exists() or config.is_symlink()
        if not config_exists:
            if not apply:
                print("Managed skills need attention: Skillshare is not configured; run --update.")
                return False
            skillshare(write_command, "init", "--source", str(source), "--no-copy", "--no-git",
                       "--no-skill", "--no-targets", "--mode", "merge")

        # Accept existing configuration only if it already uses this canonical source.
        status = json.loads(skillshare(query_command, "status", "--json"))
        configured_source = (CHECKOUT / Path(status["source"]["path"]).expanduser()).resolve()
        if configured_source != source:
            print(f"Managed skills need attention: Skillshare source is {configured_source}; expected {source}.")
            return False
        if status["skill_count"] != len(names):
            print("Managed skills need attention: Skillshare's discovered skill count differs from Git.")
            return False

        # Global sync also reaches registered repositories, which this global installer does not own.
        projects = json.loads(skillshare(query_command, "project", "list", "--json"))["projects"]
        if projects:
            print("Managed skills need attention: Skillshare has registered projects; "
                  "global automatic sync would modify their files. Review configuration first.")
            return False

        # Only register missing roots; Skillshare owns the actual links, checksums and manifests.
        targets = json.loads(skillshare(query_command, "target", "list", "--json"))["targets"]
        configured_names = configure_skill_targets(write_command, roots, targets, apply, discovery_complete)
        if configured_names is None:
            return False
        if apply:
            skillshare(write_command, "sync", "--json")
        return verify_skillshare_diff(query_command, roots, names, configured_names)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Managed skills need attention: {error}")
        return False


def safe_skill_roots(home: Path, roots: list[Path]) -> list[Path]:
    """Resolve provider directories under home, omitting unsafe roots with diagnostics.

    home is the resolved user directory. Return one resolved entry per safe
    input; preserve aliases so callers can detect discovery failures.
    """
    # Never allow provider configuration to redirect writes into the checkout or outside home.
    safe = []
    for root in roots:
        try:
            resolved = root.resolve()
            outside_home = resolved == home or not resolved.is_relative_to(home)
            overlaps_checkout = resolved.is_relative_to(CHECKOUT) or CHECKOUT.is_relative_to(resolved)
            if outside_home or overlaps_checkout:
                raise OSError("unsafe skill discovery root")
            safe.append(resolved)
        except (OSError, RuntimeError) as error:
            print(f"Managed skills need attention: {root}: {error}")
    return safe


def configure_skill_targets(
    command: list[str], roots: list[Path], targets: list[dict], apply: bool, discovery_complete: bool
) -> Optional[set[str]]:
    """Check configured targets and optionally register absent supported directories.

    command is the Skillshare executable prefix. Existing names, filters and
    modes remain untouched. Refuse unsafe or incompatible enabled targets
    rather than invoking a potentially destructive sync.
    discovery_complete permits retirement of absent installer-registered provider roots.
    Return enabled target names or None when configuration cannot be verified.
    """
    # Sync operates on all enabled global targets, including ones configured by the user.
    home = Path.home().resolve()
    enabled = [target for target in targets if target["skillsEnabled"]]
    # The native CLI interprets relative configured paths from CHECKOUT, not the installer's caller.
    paths = [CHECKOUT / Path(target["path"]) for target in enabled]
    safe_paths = safe_skill_roots(home, paths)
    if len(safe_paths) != len(paths):
        return None
    configured = set()
    used_names = {target["name"] for target in targets}
    enabled_names = {target["name"] for target in enabled}
    for path, target in zip(safe_paths, enabled):
        # Native sync otherwise recreates a deleted provider directory.
        undiscovered = path not in roots
        missing = not path.exists() and not path.is_symlink()
        installer_named = target["name"] == skill_target_name(home, path)
        if undiscovered and (missing or installer_named):
            may_retire = apply and discovery_complete and missing and installer_named
            if not may_retire:
                print(f"Managed skills need attention: no detected provider for {path}; "
                      f"review Skillshare target {target['name']}.")
                return None
            skillshare(command, "target", "remove", target["name"])
            enabled_names.remove(target["name"])
            used_names.remove(target["name"])
            continue
        configured.add(path)
        if target["mode"] not in ("merge", "copy"):
            print(f"Managed skills need attention: {path} requires merge or copy mode.")
            return None
        filtered = bool(target["include"] or target["exclude"])
        invalid_required_target = path in roots and (filtered or target["targetNaming"] != "flat")
        if invalid_required_target:
            print(f"Managed skills need attention: {path} excludes or renames canonical skills.")
            return None

    # One physical directory needs one target, even when T3 aliases another provider's root.
    valid = True
    for root in sorted(set(roots)):
        if root in configured:
            continue
        if not apply:
            print(f"Managed skills need attention: Skillshare target missing for {root}")
            valid = False
            continue
        name = skill_target_name(home, root)
        if name in used_names:
            print(f"Managed skills need attention: Skillshare target name already in use: {name}")
            valid = False
            continue
        try:
            root.mkdir(parents=True, exist_ok=True)
            skillshare(command, "target", "add", name, str(root))
            # An existing global configuration might otherwise default to whole-directory links.
            skillshare(command, "target", name, "--mode", "merge")
            used_names.add(name)
            enabled_names.add(name)
        except OSError as error:
            print(f"Managed skills need attention: {root}: {error}")
            valid = False
    return enabled_names if valid else None


def skill_target_name(home: Path, root: Path) -> str:
    """Return a native target name, or a stable name for an isolated T3 directory."""
    native = {
        home / ".agents" / "skills": "universal",
        home / ".claude" / "skills": "claude",
        home / ".gemini" / "config" / "skills": "antigravity",
    }
    if root in native:
        return native[root]
    return "t3-antigravity-" + sha256(os.fsencode(root)).hexdigest()[:12]


def verify_skillshare_diff(
    command: list[str], roots: list[Path], names: set[str], expected_targets: set[str]
) -> bool:
    """Verify native sync status without rewriting targets, ignoring unrelated local skills.

    command is the Skillshare executable prefix. Skillshare reports local-only
    resources separately from actionable drift;
    an empty-source preservation warning is not convergence. expected_targets
    contains every enabled target that must be represented in native results.
    """
    # Native diff distinguishes local overrides, missing and stale managed resources.
    results = json.loads(skillshare(command, "diff", "--json"))["targets"]
    reported = {target["name"] for target in results}
    valid = expected_targets.issubset(reported)
    if not valid:
        print("Managed skills need attention: Skillshare diff omitted configured targets.")
    for target in results:
        retained_empty = any(item["name"] == "(empty source folder)" for item in target["items"])
        if not target["synced"] or retained_empty:
            print(f"Managed skills need attention: {target['name']}; see README.md for native troubleshooting.")
            valid = False
    # Native diff can report convergence even if per-skill routing excludes a global target.
    # Require an actual managed count for each required directory, not just a matching local copy.
    status = json.loads(skillshare(command, "status", "--json"))
    counts = {(CHECKOUT / Path(target["path"])).resolve(): target["synced_count"]
              for target in status["targets"] if target["skills_enabled"]}
    for root in roots:
        if counts.get(root) != len(names):
            print(f"Managed skills need attention: {root} does not expose all {len(names)} canonical skills.")
            valid = False
    if valid:
        for root in roots:
            print(f"Managed skills verified: {root} ({len(names)} skills)")
    return valid


def committed_skill_names(revision: str, source: Path) -> set[str]:
    """Return valid skill names from revision's skills tree, rejecting local drift.

    source is the live checkout's skills root. Accept only regular tracked
    files, named skill directories containing SKILL.md and no extra files.
    """
    # Git's NUL-delimited tree avoids ambiguity in filenames.
    records = git("ls-tree", "-r", "-z", revision, "--", "skills").split(b"\0")
    committed_files = {}
    names = set()
    for record in records:
        if not record:
            continue
        metadata, filename = record.split(b"\t", 1)
        mode, kind, object_id = metadata.split()
        relative = Path(os.fsdecode(filename)).relative_to("skills")
        valid_name = len(relative.parts) >= 2 and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", relative.parts[0])
        regular_blob = mode in (b"100644", b"100755") and kind == b"blob"
        if not valid_name or not regular_blob:
            sys.exit(f"Invalid committed skill path: {filename!r}")
        committed_files[relative] = object_id.decode("ascii")
        names.add(relative.parts[0])

    # Refuse ignored extras and symlinks, not just changes visible to git status.
    if source.is_symlink():
        sys.exit(f"Invalid skill source: {source}")
    actual_files = set()
    for path in source.rglob("*"):
        if path.is_symlink():
            sys.exit(f"Invalid symbolic link in skill source: {path}")
        if path.is_file():
            actual_files.add(path.relative_to(source))
        elif not path.is_dir():
            sys.exit(f"Invalid skill source entry: {path}")
    if actual_files != committed_files.keys():
        sys.exit("Skill source differs from the committed file inventory.")

    # Verify exact bytes as well: Git status can be suppressed with assume-unchanged.
    for relative, object_id in committed_files.items():
        if (source / relative).read_bytes() != git("cat-file", "blob", object_id):
            sys.exit(f"Skill source differs from committed bytes: {relative}")
    for name in names:
        if Path(name, "SKILL.md") not in committed_files:
            sys.exit(f"Missing committed SKILL.md for {name}.")
    return names


@dataclass(frozen=True)
class SkillDiscovery:
    """Hold known discovery roots and whether profile enumeration failed."""

    roots: list[Path]
    failed: bool = False


def skill_discovery_roots(home: Path) -> SkillDiscovery:
    """Return supported global skill discovery directories under home.

    Codex and T3 Codex use the same provider-independent root; Claude uses
    its native root. Discover native Gemini and isolated T3 profiles as needed.
    """
    # Shared Codex root is supported independently of whether the CLI has run.
    roots = [home / ".agents" / "skills"]
    claude = home / ".claude"
    if claude.exists() or claude.is_symlink():
        roots.append(claude / "skills")
    profiles = home / ".t3" / "userdata" / "providers" / "antigravity"
    detected = []
    failed = False
    if profiles.exists() or profiles.is_symlink():
        try:
            detected = sorted(path for path in profiles.iterdir() if path.is_dir())
        except OSError as error:
            print(f"Managed skills need attention: cannot enumerate {profiles}: {error}")
            failed = True
    gemini = home / ".gemini"
    if detected or gemini.exists() or gemini.is_symlink():
        roots.append(gemini / "config" / "skills")
    roots.extend(profile / "config" / "skills" for profile in detected)
    return SkillDiscovery(roots, failed)


@dataclass(frozen=True)
class AgentConnection:
    """Describe the documented global instructions entry point for one detected assistant."""

    name: str
    path: Path
    uses_import: bool = False
    discovery_error: bool = False


def verify_agent_connections(
    home: Path, rules: Path, expected_contents: bytes, configure_runtime: bool = False
) -> None:
    """Report documented assistant entry points under home and fail on broken detected connections.

    rules is the shared AGENTS.md and expected_contents is the verified source content.
    Confirm the active file still matches before inspecting local settings, without
    invoking a model or changing any configuration. Missing provider homes are reported
    as not detected. Inspect runtime evidence for connected assistants; configure_runtime
    permits an idempotent Claude audit hook registration during updates only.
    """
    # Do not attest a connection to rules that changed after the install or check.
    active_rules_match = not rules.is_symlink() and rules.is_file() and rules.read_bytes() == expected_contents
    if not active_rules_match:
        sys.exit("Shared rules changed during connection verification. Run --check again.")
    target = rules.resolve(strict=True)

    # Discover known provider homes, then verify each detected entry point.
    connections = discover_agent_connections(home)
    verified = []
    problems = []
    for connection in connections:
        if connection.discovery_error:
            matches = False
        elif connection.uses_import:
            matches = imports_shared_rules(connection.path, target)
        else:
            matches = links_to_shared_rules(connection.path, target)
        if matches:
            verified.append(connection.name)
            print(f"Assistant connection verified: {connection.name} ({connection.path})")
            report_runtime(connection, expected_contents, configure_runtime)
        else:
            problems.append(connection.name)
            if connection.discovery_error:
                print(f"Assistant connection needs attention: {connection.name}: cannot enumerate {connection.path}")
            else:
                requirement = "must contain a standalone import of" if connection.uses_import else "must be a symbolic link to"
                print(f"Assistant connection needs attention: {connection.name}: {connection.path} {requirement} {target}")

    # A missing provider home is not proof that the agent is absent or configured elsewhere.
    if not connections:
        print("No documented assistant homes detected. Connect assistants as described in README.md.")
    print(f"Verified {len(verified)} of {len(connections)} detected assistant connections. "
          "Runtime evidence is reported separately; model obedience is not verified.")
    if problems:
        sys.exit("One or more detected assistant connections need attention. See README.md.")


def report_runtime(connection: AgentConnection, expected_contents: bytes, configure_runtime: bool) -> None:
    """Report available runtime evidence for a connected provider without exposing instruction text.

    expected_contents is the installed file; configure_runtime permits registering the Claude
    observation hook. Missing, stale or unsupported evidence is diagnostic, not a link failure.
    """
    # Codex persists its assembled instruction state; Claude emits a load notification.
    try:
        if connection.name in ("Codex", "T3 Codex"):
            result = codex_runtime_status(connection.path.parent, expected_contents)
        elif connection.uses_import:
            result = claude_runtime_status(connection.path.parent, expected_contents, configure_runtime)
        else:
            result = "unsupported (no documented instruction-load evidence)"
    except (OSError, UnicodeError, ValueError, RuntimeError):
        result = "unavailable (could not inspect or configure local runtime evidence)"
    print(f"Assistant runtime: {connection.name}: {result}")


def codex_runtime_status(provider_home: Path, expected_contents: bytes) -> str:
    """Compare the newest local Codex rollout's persisted AGENTS.md state with installed rules.

    provider_home is the documented Codex home. Inspect only the latest modified regular
    rollout under sessions/YYYY/MM/DD; never start Codex or print transcript content.
    Large, unreadable or unsupported rollouts provide no attestation.
    """
    # Inspect one session per poll, not the entire historical conversation archive.
    sessions = provider_home / "sessions"
    candidates = sessions.glob("*/*/*/rollout-*.jsonl")
    regular_rollouts = (path for path in candidates if not path.is_symlink() and path.is_file())
    latest = max(regular_rollouts, key=lambda path: path.stat().st_mtime_ns, default=None)
    if latest is None:
        return "pending (no local session record)"
    if latest.stat().st_size > MAX_ROLLOUT_BYTES:
        return "unavailable (latest session exceeds inspection limit)"
    instructions = latest_codex_instructions(latest)
    if instructions is None:
        return "pending (no supported instruction state in latest session)"

    # Codex places global instructions before thread/project instructions.
    expected = expected_contents.decode("utf-8").strip()
    project_separator = "\n\n--- project-doc ---\n\n"
    valid_prefix = instructions == expected or instructions.startswith(expected + project_separator)
    if valid_prefix:
        return "current (latest recorded session instruction state)"
    return "stale or incomplete (latest recorded session; start a new session or check its context)"


def latest_codex_instructions(rollout: Path) -> Optional[str]:
    """Read Codex 0.180 world-state JSONL records and return the latest AGENTS.md text.

    A full snapshot resets earlier state; a JSON merge patch updates only supplied fields.
    Missing or malformed records cannot establish current evidence. A partially
    written final record also leaves verification pending until the next poll.
    """
    instructions = None
    # Parse only structured harness state, not prompts, assistant text or tool output.
    with rollout.open("rb") as stream:
        remaining = MAX_ROLLOUT_BYTES
        while remaining:
            line = stream.readline(remaining + 1)
            if not line:
                return instructions
            remaining -= len(line)
            if remaining < 0 or not line.endswith(b"\n"):
                return None
            record = json.loads(line)
            if not isinstance(record, dict) or record.get("type") != "world_state":
                continue
            payload = record.get("payload")
            if not isinstance(payload, dict):
                return None
            state = payload.get("state")
            full = payload.get("full")
            if not isinstance(state, dict) or not isinstance(full, bool):
                return None
            if full:
                instructions = None
            if "agents_md" in state:
                section = state["agents_md"]
                # JSON merge patches preserve text when only the directory changes.
                if not isinstance(section, dict):
                    instructions = None
                elif "text" in section:
                    text = section["text"]
                    instructions = text if isinstance(text, str) else None
    return None


def claude_runtime_status(provider_home: Path, expected_contents: bytes, configure_runtime: bool) -> str:
    """Report the last Claude instruction-load receipt and optionally register its audit hook.

    The hook hashes the file at callback time, not the exact model input. A missing
    receipt or one for different bytes is pending or stale, never a successful check.
    """
    # Register only on an update; --check never modifies client settings.
    if not claude_hook_registered(provider_home, configure_runtime):
        return "pending (instruction-load hook not registered; run --update)"
    if not CLAUDE_RECEIPT.is_file() or CLAUDE_RECEIPT.is_symlink():
        return "pending (no shared instruction-load event; start a new session)"
    receipt = json.loads(CLAUDE_RECEIPT.read_bytes())
    if not isinstance(receipt, dict):
        return "unavailable (invalid instruction-load receipt)"
    expected_hash = sha256(expected_contents).hexdigest()
    if receipt.get("sha256") == expected_hash:
        return "current file observed at load callback (not exact model input)"
    return "stale (last load callback observed different file bytes)"


def claude_hook_registered(provider_home: Path, configure_runtime: bool) -> bool:
    """Check or append the managed Claude InstructionsLoaded hook in regular user settings.

    Preserve other settings and hooks. Refuse symlinks, invalid JSON, disabled hooks
    and concurrent edits. Only configure_runtime permits writing a private backup
    and replacing settings. Return whether the exact command is registered.
    """
    settings = provider_home / "settings.json"
    if provider_home.is_symlink() or settings.is_symlink():
        return False
    if settings.exists() and not settings.is_file():
        return False
    previous = settings.read_bytes() if settings.exists() else None
    config = json.loads(previous) if previous is not None else {}
    if not isinstance(config, dict) or config.get("disableAllHooks"):
        return False
    hooks = config.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        return False
    entries = hooks.setdefault("InstructionsLoaded", [])
    if not isinstance(entries, list):
        return False

    # The command runs the existing trusted installer checkout in isolated Python mode.
    command = shlex.join([sys.executable, "-I", str(CHECKOUT / "install.py"), "--record-claude-load"])
    hook = {"type": "command", "command": command}
    entry = {"hooks": [hook]}
    if any(claude_managed_hook(item) for item in entries):
        return True
    if not configure_runtime:
        return False
    entries.append(entry)
    contents = (json.dumps(config, indent=2) + "\n").encode("utf-8")
    save_claude_settings(settings, previous, contents)
    return True


def claude_managed_hook(entry: object) -> bool:
    """Return whether an unconditional hook entry runs this checkout's recorder.

    Accept custom executable names so manual and scheduled checks do not duplicate
    the same recorder command. This checks configuration, not whether the executable
    will successfully run the hook. Ignore malformed or conditional entries.
    """
    if not isinstance(entry, dict):
        return False
    # Claude treats an omitted, empty or wildcard matcher as unconditional.
    if entry.get("matcher") not in (None, "", "*", ".*", "^.*$"):
        return False
    hooks = entry.get("hooks")
    if not isinstance(hooks, list):
        return False
    for hook in hooks:
        if not isinstance(hook, dict) or hook.get("type") != "command":
            continue
        command = hook.get("command")
        if not isinstance(command, str):
            continue
        try:
            arguments = shlex.split(command)
        except ValueError:
            continue
        if len(arguments) != 4:
            continue
        executable = Path(arguments[0])
        matches_recorder = arguments[1:] == ["-I", str(CHECKOUT / "install.py"), "--record-claude-load"]
        # Interpreter names vary (free-threaded Python, wrappers and custom installs).
        is_executable = executable.is_absolute() and executable.is_file() and os.access(executable, os.X_OK)
        if is_executable and matches_recorder:
            return True
    return False


def save_claude_settings(settings: Path, previous: Optional[bytes], contents: bytes) -> None:
    """Create or update Claude settings with a private backup of any displaced file.

    previous is the reviewed content or None for a new file. Preserve permissions
    on existing settings and refuse concurrent changes before replacement.
    """
    # Stage in the settings directory so publication is atomic on its filesystem.
    with installation_lock(runtime_observation=True):
        if settings.is_symlink() or (settings.read_bytes() if settings.exists() else None) != previous:
            raise RuntimeError("Claude settings changed during hook registration.")
        directory = Path(tempfile.mkdtemp(prefix="agent-standards-", dir=settings.parent))
        pending = directory / settings.name
        pending.touch(mode=0o600)
        pending.write_bytes(contents)
        if previous is None:
            os.link(pending, settings)
            pending.unlink()
            directory.rmdir()
            return
        pending.chmod(stat.S_IMODE(settings.stat().st_mode))
        exchange_rules(pending, settings)
        if pending.is_symlink() or pending.read_bytes() != previous:
            # Retain the displaced edit and report its private location for recovery.
            print(f"Claude settings edit retained at {pending}; inspect both files.")
            raise RuntimeError("Concurrent Claude settings edit retained in private backup.")
        print(f"Previous Claude settings saved at {pending}")


def record_claude_load() -> None:
    """Record a local Claude InstructionsLoaded event for the installed rules, without logging text.

    Claude supplies JSON on stdin. Ignore unrelated files and malformed events.
    The receipt contains only a content hash and UTC callback time; publish it
    atomically with owner-only permissions. No Git or model command is run.
    """
    try:
        event = json.load(sys.stdin)
    except (ValueError, UnicodeError):
        return
    if not isinstance(event, dict) or event.get("hook_event_name") != "InstructionsLoaded":
        return
    file_path = event.get("file_path")
    if not isinstance(file_path, str) or not Path(file_path).is_absolute():
        return
    try:
        matches = Path(file_path).resolve(strict=True) == RULES.resolve(strict=True)
    except (OSError, RuntimeError):
        return
    if not matches:
        return

    # Hash the shared file as observed by the callback, rather than saving its content.
    try:
        with installation_lock(runtime_observation=True):
            receipt = {"sha256": sha256(RULES.read_bytes()).hexdigest(),
                       "observed_at": datetime.now(timezone.utc).isoformat()}
            with tempfile.NamedTemporaryFile(mode="w", dir=RULES.parent, delete=False) as pending:
                json.dump(receipt, pending)
                pending_path = Path(pending.name)
            try:
                pending_path.replace(CLAUDE_RECEIPT)
            finally:
                pending_path.unlink(missing_ok=True)
    except RuntimeError:
        # A concurrent rules publication makes this observation inconclusive.
        return


def discover_agent_connections(home: Path) -> list[AgentConnection]:
    """Return documented connection paths for existing provider homes under home.

    Inspect Codex, Claude Code, the T3 shared Codex home and each T3 Antigravity profile.
    Report missing documented homes without assuming whether those providers are installed elsewhere.
    """
    # Detect each supported default or shared provider home independently.
    candidates = [
        AgentConnection("Codex", home / ".codex" / "AGENTS.md"),
        AgentConnection("Claude Code", home / ".claude" / "CLAUDE.md", uses_import=True),
        AgentConnection("T3 Codex", home / ".t3" / "codex-shared" / "AGENTS.md"),
    ]
    detected = []
    for connection in candidates:
        provider_home = connection.path.parent
        home_detected = provider_home.exists() or provider_home.is_symlink()
        if home_detected:
            detected.append(effective_codex_connection(connection))
        else:
            print(f"Assistant home not detected: {connection.name} ({provider_home})")

    # Each Antigravity profile has its own configuration, so missing config files must be reported.
    profiles = home / ".t3" / "userdata" / "providers" / "antigravity"
    profiles_missing = not profiles.exists() and not profiles.is_symlink()
    try:
        profile_candidates = [] if profiles_missing else list(profiles.iterdir())
    except OSError:
        detected.append(AgentConnection("T3 Antigravity", profiles, discovery_error=True))
        return detected
    profile_homes = sorted(path for path in profile_candidates if path.is_dir())
    if not profile_homes:
        print(f"Assistant profiles not detected: T3 Antigravity ({profiles})")
    for profile in profile_homes:
        detected.append(AgentConnection(f"T3 Antigravity ({profile.name})", profile / "config" / "GEMINI.md"))
    return detected


def effective_codex_connection(connection: AgentConnection) -> AgentConnection:
    """Return the higher-priority Codex override when it is present and nonempty."""
    if connection.path.name != "AGENTS.md":
        return connection
    override = connection.path.with_name("AGENTS.override.md")
    # An invalid override is not grounds for claiming the lower-priority file is loaded.
    override_present = override.exists() or override.is_symlink()
    if override_present:
        if not override.is_file():
            return AgentConnection(connection.name, override)
        try:
            has_override = bool(override.read_text(encoding="utf-8", errors="replace").strip())
        except OSError:
            has_override = True
        if has_override:
            return AgentConnection(connection.name, override)
    return connection


def links_to_shared_rules(path: Path, target: Path) -> bool:
    """Return whether path is a live symbolic link resolving to target, not a copy or hard link."""
    # Atomic replacement of the target must remain visible through the assistant's entry point.
    if not path.is_symlink():
        return False
    try:
        return path.resolve(strict=True) == target
    except (OSError, RuntimeError):
        return False


def imports_shared_rules(path: Path, target: Path) -> bool:
    """Return whether a regular Claude memory file contains a standalone import resolving to target.

    Recognize the documented relative import or an absolute path. Ignore imports in fenced
    code examples and HTML comments. Also accept a direct symbolic link to the shared rules.
    """
    if links_to_shared_rules(path, target):
        return True
    # Relative imports via a different symlink may resolve differently in the assistant.
    if path.is_symlink() or not path.is_file():
        return False
    # A missing or unreadable file cannot establish a configured import.
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return False

    # Do not count the literal import text in Markdown examples or comments.
    for line in standalone_imports(lines):
        try:
            import_path = Path(line[1:]).expanduser()
            if (path.parent / import_path).resolve(strict=True) == target:
                return True
        except (OSError, RuntimeError):
            continue
    return False


def standalone_imports(lines: list[str]) -> Iterator[str]:
    """Yield unindented standalone @imports outside fenced code blocks and HTML comments.

    This recognizes the documented memory import form, not arbitrary Markdown.
    Treat ambiguous or incomplete markup conservatively rather than claiming a live import.
    """
    fence = ""
    in_comment = False
    for line in lines:
        # Track fenced code examples before considering an import.
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            closes_fence = marker is not None and marker.group(1).startswith(fence) and not marker.group(2).strip()
            if closes_fence:
                fence = ""
            continue
        # An opening fence outside comments may contain literal comment markers.
        if marker and not in_comment:
            fence = marker.group(1)
            continue
        # Ignore HTML comments, including multiline comments containing import examples.
        contains_comment = in_comment or "<!--" in line
        if contains_comment:
            for delimiter in re.findall(r"<!--|-->", line):
                if in_comment and delimiter == "-->":
                    in_comment = False
                elif not in_comment and delimiter == "<!--":
                    in_comment = True
            continue
        is_import_line = line.startswith("@") and len(line) > 1
        if is_import_line:
            yield line.rstrip()


def parse_options() -> argparse.Namespace:
    """Return local install defaults or one explicit mode. Reject repeated or conflicting flags."""
    # Checking must never fetch or advance the checkout.
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--update", action="count", default=0, help="Advance clean main and install.")
    modes.add_argument("--check", action="count", default=0, help="Check installed rules, managed skills and detected assistant connections without writing or fetching.")
    modes.add_argument("--promote", action="store_true", help="Review active edits and approve source changes.")
    modes.add_argument("--recover", action="store_true", help="Review and rebuild installed rules with a private backup.")
    modes.add_argument("--record-claude-load", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--dry-run", action="store_true", help="Preview promotion or recovery without writing or prompting.")
    options = parser.parse_args()
    supports_preview = options.promote or options.recover
    if options.dry_run and not supports_preview:
        parser.error("--dry-run requires --promote or --recover")
    if max(options.update, options.check) > 1:
        parser.error("Specify each option only once.")
    return options


def clean_checkout() -> None:
    """Stop on local Git changes without refreshing the index on disk."""
    if git("--no-optional-locks", "status", "--porcelain", "--untracked-files=all"):
        sys.exit("Preserve local changes and retry from a clean checkout.")


@dataclass(frozen=True)
class Sources:
    """Keep public standards and local preferences separate throughout review."""

    public: bytes
    private: bytes


def promote(revision: str, sources: Sources, files: dict[Path, bytes], dry_run: bool) -> None:
    """Preview active edits against the installed sources. Write only after explicit approval.

    Use the clean checkout revision, current sources and local file snapshot.
    A dry run never prompts or writes. Public changes require a later commit.
    """
    # Refuse to guess the origin of untracked content.
    if RULES.parent.resolve().is_relative_to(CHECKOUT):
        sys.exit("Keep the private rules directory outside the public checkout.")
    if STATE not in files or RULES not in files:
        sys.exit("Promotion requires installed rules and a checkpoint. See README.md for recovery.")
    saved = checkpoint_fields(files[STATE])
    active = files[RULES]
    original = installed_sources(files[STATE], saved, sources)
    proposed = split_edits(active, original)

    # A committed public promotion can now be recorded without rewriting either source.
    if sources not in (original, proposed):
        sys.exit("Sources changed independently. Reconcile them manually before promotion.")
    if sources == original == proposed:
        print("No edits to promote.")
        return
    # Keep the exact checkout bytes for detecting edits during approval.
    checkout_public = (CHECKOUT / "AGENTS.md").read_bytes()
    if not original.private:
        print("No private source was installed. All edits below would enter Git.")
    if sources == proposed:
        print("Sources already match. Approval will refresh only the local checkpoint.")
    show_changes("Public AGENTS.md", original.public, proposed.public)
    show_changes("Private personal.md", original.private, proposed.private)
    if dry_run:
        return

    # Require approval of this preview, including any content destined for Git.
    print("Review the public diff for private information. Type promote to approve:", flush=True)
    if sys.stdin.readline().rstrip("\r\n") != "promote":
        sys.exit("Promotion cancelled.")
    apply_promotion(revision, sources, proposed, files, checkout_public)


def recover(revision: str, sources: Sources, files: dict[Path, bytes], dry_run: bool) -> None:
    """Preview and rebuild from committed rules and current private preferences.

    revision identifies the reviewed commit; sources contains its public rules and current
    private bytes; files contains any existing rules and checkpoint bytes. dry_run only
    displays the preview. Otherwise, require explicit approval before writing.
    """
    # Recovery backups must never be written inside the public checkout.
    if RULES.parent.resolve().is_relative_to(CHECKOUT):
        sys.exit("Keep the private rules directory outside the public checkout.")

    # Show the exact replacement, including any existing instructions that will be omitted.
    contents = combined_rules(sources.public, sources.private)
    active = files.get(RULES, b"")
    print(f"Recovering from committed rules at {revision} and {PRIVATE} (if present).")
    print("Review locally. Existing instructions omitted below will be retained in a private backup, not installed.")
    if active == contents:
        print("The installed rules already match; recovery will rebuild the checkpoint.")
    else:
        show_recovery_changes(active, contents)
    if dry_run:
        return

    # Recovery never guesses which unmatched lines should become private or public instructions.
    print("To retain unmatched instructions in active rules, cancel and reconcile their source first.")
    print("Type recover to back up the originals and install the previewed rules:", flush=True)
    if sys.stdin.readline().rstrip("\r\n") != "recover":
        sys.exit("Recovery cancelled. No files changed.")
    apply_recovery(revision, sources, files, contents)


def apply_recovery(revision: str, sources: Sources, files: dict[Path, bytes], contents: bytes) -> None:
    """Install the approved contents and verify the recovered checkpoint under the writer lock.

    revision and sources identify the reviewed inputs; files records original rules and
    checkpoint bytes, including invalid metadata. Stop on concurrent changes, preserve
    originals and publish through the existing atomic installation mechanism.
    """
    # Hold the same lock used by normal installs through backup, replacement and verification.
    RULES.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with installation_lock():
        require_recovery_inputs(revision, sources, files)
        backup = save_recovery_backup(files, sources.private)
        require_recovery_inputs(revision, sources, files)

        # Reuse normal publication, which also preserves the displaced file's inode.
        state = installation_state(revision, sources, contents)
        publish_rules(contents, state, files.get(RULES))
        verify_recovery(revision, sources, contents, backup)


def require_recovery_inputs(revision: str, sources: Sources, files: dict[Path, bytes]) -> None:
    """Require the original reviewed revision, private source and active files to remain unchanged.

    Stop without publishing if the checkout becomes dirty or any reviewed input changes.
    """
    # A clean main worktree and matching inputs are required before and after creating a backup.
    clean_checkout()
    require_main_branch()
    files_changed = local_files() != files
    revision_changed = commit_id("HEAD") != revision
    private_source_changed = private_rules() != sources.private
    if files_changed or revision_changed or private_source_changed:
        sys.exit("Installation or sources changed during recovery review. Preview again.")


def save_recovery_backup(files: dict[Path, bytes], preferences: bytes) -> Path:
    """Save exact original rules and checkpoint bytes plus existing private preferences.

    files may omit missing originals; preferences is empty if no private file exists.
    Return the owner-only backup directory. Fail without changing the installation if
    any backup write fails.
    """
    # Keep even malformed checkpoint bytes for later inspection and preserve private preferences.
    backup = Path(tempfile.mkdtemp(prefix="recovery-", dir=RULES.parent))
    print(f"Private recovery backup: {backup}", flush=True)
    originals = dict(files)
    if preferences:
        originals[PRIVATE] = preferences
    for path, original in originals.items():
        saved = backup / path.name
        saved.touch(mode=0o600, exist_ok=False)
        saved.write_bytes(original)
    return backup


def verify_recovery(revision: str, sources: Sources, contents: bytes, backup: Path) -> None:
    """Verify installed rules, checkpoint and current sources against the approved replacement.

    revision, sources and contents describe the expected installation. Report the backup
    directory on verification failure, and print Current only after all checks pass.
    """
    # Check persisted bytes and checkpoint, then ensure the sources still match the approval.
    installed = local_files()
    expected = fingerprints(revision, sources.public, sources.private, contents)
    rules_match = installed.get(RULES) == contents
    checkpoint_matches = verified_checkpoint(installed, contents) == expected
    revision_matches = commit_id("HEAD") == revision
    private_source_matches = private_rules() == sources.private
    recovery_matches = rules_match and checkpoint_matches and revision_matches and private_source_matches
    if not recovery_matches:
        sys.exit(f"Recovery verification failed. Preserve {backup} and inspect the current sources.")
    print(f"Current at {revision}: {RULES}")


def installed_sources(raw: bytes, saved: dict[str, str], current: Sources) -> Sources:
    """Recover the installed public revision and private snapshot from validated checkpoint bytes.

    Older checkpoints can use current private bytes only if every saved hash matches.
    """
    # Never infer the previous private text from a modified generated file.
    encoded = json.loads(raw).get("private_snapshot")
    private = current.private if encoded is None else b64decode(encoded, validate=True)
    revision = saved["revision"]
    public = public_rules(revision)
    expected = fingerprints(revision, public, private, combined_rules(public, private))
    if expected != saved:
        sys.exit("Cannot reconstruct installed sources. See README.md for recovery.")
    return Sources(public, private)


def split_edits(active: bytes, original: Sources) -> Sources:
    """Separate active bytes using the original private first line. Reject ambiguous boundaries."""
    # With no private source, every proposed change requires public review.
    if not active.strip():
        sys.exit("Cannot promote empty rules.")
    if not original.private:
        return Sources(active, b"")

    # The separator belongs to the installer. Never include it in either source.
    header = original.private.split(b"\n", 1)[0]
    marker = b"\n" + header + b"\n"
    baseline = combined_rules(original.public, original.private)
    header_counts = (text.split(b"\n").count(header) for text in (baseline, active))
    unique = all(count == 1 for count in header_counts)
    if not header.strip() or not unique:
        sys.exit("Ambiguous private boundary. Restore the unique first line of personal.md.")
    boundary = (active + b"\n").find(marker)
    if boundary < 0:
        sys.exit("Missing public rules before the private section.")
    proposed = Sources(active[:boundary], active[boundary + 1:])
    has_separator = proposed.public.endswith(b"\n") or not original.public.endswith(b"\n")
    if not proposed.public.strip() or not has_separator:
        sys.exit("Keep the blank line before the private section.")
    # A moved heading must not silently reclassify existing private lines.
    private_lines = set(original.private.splitlines()) - set(original.public.splitlines())
    exposed = private_lines.intersection(proposed.public.splitlines())
    if any(line.strip() for line in exposed):
        sys.exit("Private lines crossed into public rules. Reconcile the boundary manually.")
    return proposed


def show_changes(label: str, before: bytes, after: bytes) -> None:
    """Print a local unified diff of two printable UTF-8 sources under the given label.

    before and after must use LF line endings, with no terminal controls except tabs.
    Reject other input before displaying a promotion preview.
    """
    # Preserve line endings so a final newline edit is visible.
    old = preview_lines(before)
    new = preview_lines(after)
    print_changes(label, old, new)


def show_recovery_changes(before: bytes, after: bytes) -> None:
    """Show active and replacement rules; escape byte lines if either cannot safely be displayed.

    Unlike promotion, recovery must be able to back up arbitrary untracked bytes.
    The escaped form distinguishes literal backslashes from byte escapes and includes line endings.
    """
    # Surrogate escapes let us identify invalid UTF-8 without losing the original bytes.
    old_text = before.decode("utf-8", errors="surrogateescape")
    new_text = after.decode("utf-8", errors="surrogateescape")
    old_text_is_printable = is_printable_preview_text(old_text)
    new_text_is_printable = is_printable_preview_text(new_text)
    label = "Installed AGENTS.md -> recovered AGENTS.md"
    if old_text_is_printable and new_text_is_printable:
        show_changes(label, before, after)
        return

    # Byte representations never emit terminal controls or silently normalize CRLF.
    print("Recovery preview uses escaped byte lines because some input is not printable UTF-8 with LF endings.")
    old_lines = escaped_preview_lines(before)
    new_lines = escaped_preview_lines(after)
    print_changes(label, old_lines, new_lines)


def escaped_preview_lines(content: bytes) -> list[str]:
    """Return terminal-safe representations of original byte lines, including their endings."""
    # Each displayed line ends in a real LF; repr preserves the original bytes as escapes.
    return [repr(line) + "\n" for line in content.splitlines(keepends=True)]


def print_changes(label: str, before: list[str], after: list[str]) -> None:
    """Print the unified diff for prepared line lists with a shared display label."""
    # Distinguish a missing final line ending from a normal diff line.
    for line in unified_diff(before, after, fromfile=label, tofile=label):
        print(line, end="" if line.endswith("\n") else "\n\\ No newline at end of file\n")


def preview_lines(content: bytes) -> list[str]:
    """Return printable UTF-8 lines with endings intact. Reject undecodable or unsafe content."""
    # Promotion must not accept control characters that could conceal proposed public edits.
    text = content.decode()
    if not is_printable_preview_text(text):
        sys.exit("Preview requires printable UTF-8 with LF line endings. Review the files manually.")
    return text.splitlines(keepends=True)


def is_printable_preview_text(content: str) -> bool:
    """Return whether text consists of printable characters, LF line endings and tabs."""
    # Treat other whitespace, controls and undecodable surrogate escapes as unsafe.
    unsafe_characters = (char for char in content if char not in "\n\t" and not char.isprintable())
    return not any(unsafe_characters)


def apply_promotion(
    revision: str, sources: Sources, proposed: Sources, files: dict[Path, bytes], checkout_public: bytes
) -> None:
    """Recheck the approved revision, sources and local files under lock before saving proposed bytes.

    Compare checkout_public exactly as read before approval, including Git line endings.
    Preserve the active file. Leave public changes unstaged and defer checkpointing until committed.
    """
    # Reject changed inputs, including an editor save while the preview was open.
    public = CHECKOUT / "AGENTS.md"
    with installation_lock():
        clean_checkout()
        if local_files() != files or commit_id("HEAD") != revision:
            sys.exit("Installation changed during review. Preview again.")
        if public.is_symlink() or PRIVATE.is_symlink():
            sys.exit("Promotion requires regular source files.")
        expected_checkout = checkout_bytes(checkout_public, sources.public, proposed.public)
        if public.read_bytes() != checkout_public or private_rules() != sources.private:
            sys.exit("Sources changed during review. Preview again.")

        # Keep displaced originals in a private recovery directory, even after success.
        backup = Path(tempfile.mkdtemp(prefix="promotion-", dir=RULES.parent))
        print(f"Recovery directory: {backup}")
        # Older hash-only checkpoints need the old private bytes for post-commit review.
        prior = json.loads(files[STATE])
        if proposed.public != sources.public and "private_snapshot" not in prior:
            prior["private_snapshot"] = b64encode(sources.private).decode("ascii")
            staged = backup / STATE.name
            write_checkpoint(staged, prior)
            staged.replace(STATE)
            files = {**files, STATE: STATE.read_bytes()}

        if proposed.public != sources.public:
            save_source(public, checkout_public, expected_checkout, backup)
        if proposed.private != sources.private:
            save_source(PRIVATE, sources.private, proposed.private, backup)

        # Verify checkout bytes separately. Installation always uses Git blob bytes.
        if public.read_bytes() != expected_checkout:
            sys.exit("Public rules changed during promotion. Inspect the recovery directory.")
        rebuilt = combined_rules(proposed.public, private_rules())
        if rebuilt != files[RULES] or local_files() != files:
            sys.exit("Verification failed. Preserve the recovery directory and inspect the sources.")
        if proposed.public != sources.public:
            print("Review and commit AGENTS.md, then run --promote again to record the commit.")
            return
        state = installation_state(revision, proposed, rebuilt)
        write_checkpoint(backup / STATE.name, state)
        (backup / STATE.name).replace(STATE)
        print("Promotion verified and checkpoint updated.")


def checkout_bytes(current: bytes, committed: bytes, approved: bytes) -> bytes:
    """Render approved public rules using the checkout's original line endings.

    Accept current bytes matching the committed Git blob or its CRLF checkout.
    Reject other differences before writing either source.
    """
    # Git can expand LF on checkout even though the installed rules come from HEAD.
    if current == committed:
        return approved
    if current == committed.replace(b"\n", b"\r\n"):
        return approved.replace(b"\n", b"\r\n")
    sys.exit("Public checkout differs from the committed rules. Inspect it before promotion.")


def save_source(path: Path, before: bytes, after: bytes, backup: Path) -> None:
    """Swap approved bytes into a source path and keep its previous bytes in the private backup.

    Stop if the displaced file differs from the preview. Never copy private text into the checkout.
    """
    # Stage outside Git and retain the original inode for late editor saves.
    pending = backup / path.name
    # Preserve the public file's permissions while keeping preferences owner-only.
    pending.touch(mode=0o600, exist_ok=False)
    pending.write_bytes(after)
    if path != PRIVATE:
        pending.chmod(stat.S_IMODE(path.stat().st_mode))
    exchange_rules(pending, path)
    if pending.read_bytes() != before:
        sys.exit(f"Concurrent edit retained at {pending}. Inspect sources before continuing.")


def installation_state(revision: str, sources: Sources, contents: bytes) -> dict[str, str]:
    """Record a UTC checkpoint for the committed revision, source bytes and generated contents."""
    # Git retains the public source. Store private bytes only in local metadata.
    state = fingerprints(revision, sources.public, sources.private, contents)
    state["private_snapshot"] = b64encode(sources.private).decode("ascii")
    state["installed_at"] = datetime.now(timezone.utc).isoformat()
    return state


def write_checkpoint(path: Path, state: dict[str, str]) -> None:
    """Stage checkpoint metadata at a new private path. Fail if it already exists."""
    path.touch(mode=0o600, exist_ok=False)
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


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


def public_rules(revision: str) -> bytes:
    """Return the committed standards at a full Git revision. Reject empty rules."""
    # Never install working tree edits.
    standards = git("show", f"{revision}:AGENTS.md")
    if not standards.strip():
        sys.exit("The selected revision contains empty rules.")
    return standards


def combined_rules(standards: bytes, preferences: bytes) -> bytes:
    """Append nonempty private preferences to public standards with a blank line between them."""
    return standards + b"\n" + preferences if preferences else standards


def local_files() -> dict[Path, bytes]:
    """Read existing output and checkpoint bytes by path. Refuse links and special files."""
    # Missing paths are distinct from empty files.
    files = {}
    for path in (RULES, STATE):
        if path.is_symlink():
            sys.exit(f"Refusing to replace a link at {path}.")
        if path.exists():
            if not path.is_file():
                sys.exit(f"Expected a regular file at {path}.")
            files[path] = path.read_bytes()
    return files


def verified_checkpoint(files: dict[Path, bytes], expected: bytes) -> dict[str, str]:
    """Return saved fingerprints or an empty mapping for a new or matching legacy install.

    Compare local files by path with the previous output. Use expected local source
    bytes only when no checkpoint exists. Refuse unexplained differences.
    """
    # A legacy installation must match before an update can advance main.
    if STATE not in files:
        if files.get(RULES, expected) != expected:
            sys.exit(f"Untracked edits in {RULES}. Preview with --recover --dry-run; run --recover to reconcile with a backup.")
        return {}

    # Compare with the last install even when the current sources differ.
    state = checkpoint_fields(files[STATE])
    if RULES not in files:
        sys.exit(f"{RULES} is missing. Preview with --recover --dry-run; run --recover to restore.")
    actual_hash = sha256(files[RULES]).hexdigest()
    if actual_hash != state["generated_sha256"]:
        sys.exit(f"{RULES} changed since installation. Preview with --promote --dry-run or see README.md for recovery.")
    return state


def checkpoint_fields(raw: bytes) -> dict[str, str]:
    """Validate private JSON bytes and return revision and hashes. Exit on invalid metadata."""
    # Treat damaged metadata as a recovery case, never as a first install.
    try:
        state = json.loads(raw.decode("utf-8"))
        if not isinstance(state, dict):
            raise ValueError
        # Validate new snapshots while retaining older hash-only checkpoints.
        if "private_snapshot" in state:
            snapshot = b64decode(state.pop("private_snapshot"), validate=True)
            if sha256(snapshot).hexdigest() != state["personal_sha256"]:
                raise ValueError
        installed = datetime.fromisoformat(state.pop("installed_at"))
        if installed.tzinfo != timezone.utc:
            raise ValueError
        # Git repositories can use SHA-1 or SHA-256 object IDs.
        revision = re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", state["revision"])
        if not revision:
            raise ValueError
        hashes = ("public_sha256", "personal_sha256", "generated_sha256")
        valid_hashes = (re.fullmatch(r"[0-9a-f]{64}", state[key]) for key in hashes)
        if not all(valid_hashes):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        sys.exit(f"Invalid checkpoint at {STATE}. Preview with --recover --dry-run; run --recover to rebuild.")

    return state


def fingerprints(revision: str, standards: bytes, preferences: bytes, contents: bytes) -> dict[str, str]:
    """Identify the Git revision, public bytes, private bytes (empty if absent) and combined output."""
    return {
        "revision": revision,
        "public_sha256": sha256(standards).hexdigest(),
        "personal_sha256": sha256(preferences).hexdigest(),
        "generated_sha256": sha256(contents).hexdigest(),
    }


def require_main_branch() -> None:
    """Reject feature branches and detached HEAD before managing the live installation."""
    branch = git("branch", "--show-current").strip()
    if branch != b"main":
        sys.exit("Switch to main before installing, updating, recovering or checking managed skills and rules.")


def update_main() -> None:
    """Fetch origin/main and fast-forward local main. Reject other branches and unpublished local history."""
    require_main_branch()
    # A fast-forward alone also succeeds when local main is ahead of origin.
    git("fetch", "origin", "refs/heads/main")
    target = commit_id("FETCH_HEAD")
    local_commits = git("rev-list", "--max-count=1", f"{target}..HEAD")
    if local_commits:
        sys.exit("Local main has separate commits. Inspect git log before retrying.")
    git("merge", "--ff-only", "--no-overwrite-ignore", target)


def commit_id(reference: str) -> str:
    """Return the full Git object ID or propagate a failed lookup.

    Args:
        reference: HEAD for the current checkout or FETCH_HEAD for the fetched revision.
    """
    identifier = git("rev-parse", "--verify", reference)
    return identifier.strip().decode("ascii")


def install_rules(contents: bytes, state: dict[str, str], previous: dict[Path, bytes]) -> None:
    """Install combined bytes and timestamped fingerprints if local files still match previous bytes.

    Stage both files before replacement. An interrupted second rename requires recovery.
    """
    # Serialize the final comparison and both writes across all local checkouts.
    RULES.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with installation_lock():
        if local_files() != previous:
            sys.exit("Installation files changed during setup. Inspect them and retry.")
        publish_rules(contents, state, previous.get(RULES))


@contextmanager
def installation_lock(runtime_observation: bool = False) -> Iterator[None]:
    """Hold the per-user writer lock until exit; reject overlapping writers without waiting.

    A runtime_observation caller can report contention as unavailable instead of
    terminating the installer. Other callers retain the existing fatal refusal.
    """
    directory = os.open(RULES.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if runtime_observation:
                raise RuntimeError("Another installer is writing rules. Retry after it finishes.")
            sys.exit("Another installer is writing rules. Retry after it finishes.")
        yield
    finally:
        os.close(directory)


def publish_rules(contents: bytes, state: dict[str, str], previous: Optional[bytes]) -> None:
    """Publish combined bytes and checkpoint under lock. None means no prior rules.

    Keep and report displaced rules so writes through existing handles remain recoverable.
    """
    # Stage on the destination filesystem. Keep the displaced file through checkpoint publication.
    directory = Path(tempfile.mkdtemp(prefix="install-", dir=RULES.parent))
    pending = directory / RULES.name
    checkpoint = directory / STATE.name
    pending.touch(mode=0o600)
    pending.write_bytes(contents)
    write_checkpoint(checkpoint, state)

    # A new file must never replace one created after the final comparison.
    if previous is None:
        os.link(pending, RULES)
    else:
        exchange_rules(pending, RULES)
        displaced_regular_file = not pending.is_symlink() and pending.is_file()
        unchanged = displaced_regular_file and pending.read_bytes() == previous
        if not unchanged:
            sys.exit(f"Concurrent edit saved at {pending}. Checkpoint unchanged. See README.md for recovery.")

    # Publish only after inspecting the file actually displaced by the exchange.
    try:
        checkpoint.replace(STATE)
    except OSError as error:
        sys.exit(f"Rules installed but checkpoint failed: {error}. See README.md for recovery.")

    # Only a first install has a disposable extra link to the new rules.
    if previous is None:
        pending.unlink()
        directory.rmdir()
    else:
        print(f"Previous rules saved at {pending}")


def exchange_rules(pending: Path, target: Path) -> None:
    """Atomically swap pending and target files, leaving the displaced file at pending.

    Raise OSError without replacing the rules if the platform or filesystem cannot swap.
    """
    # Python's replace discards the old directory entry. Use the native swap operation.
    libc = ctypes.CDLL(None, use_errno=True)
    source = os.fsencode(pending)
    destination = os.fsencode(target)
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        # macOS sys/stdio.h defines the swap flag for renamex_np.
        RENAME_SWAP = 0x00000002
        result = libc.renamex_np(source, destination, RENAME_SWAP)
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        # Linux fcntl.h defines the directory descriptor and exchange flag.
        AT_FDCWD = -100
        RENAME_EXCHANGE = 2
        result = libc.renameat2(AT_FDCWD, source, AT_FDCWD, destination, RENAME_EXCHANGE)
    else:
        raise OSError("Atomic file exchange is unavailable. Installed rules were preserved.")

    # Surface the filesystem's actual error instead of falling back to a destructive rename.
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), target)


def git(*arguments: str) -> bytes:
    """Run Git in this checkout and return raw output. Propagate command failures.

    Args:
        arguments: Git subcommand followed by its options and operands.
    """
    # Existing background jobs set GIT_TERMINAL_PROMPT=0 even before the plist was fixed.
    environment = dict(os.environ)
    is_noninteractive = environment.get("GIT_TERMINAL_PROMPT") == "0"
    if is_noninteractive:
        environment["GIT_ASKPASS"] = "/usr/bin/false"
        environment["SSH_ASKPASS"] = "/usr/bin/false"
    return subprocess.check_output(["git", *arguments], cwd=CHECKOUT, env=environment)


if __name__ == "__main__":
    try:
        main()
    except (OSError, UnicodeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
