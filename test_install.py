"""Exercise the installer in temporary homes without contacting GitHub."""

from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import shlex
import subprocess
import sys
import tempfile
import unittest


LOCK_REJECTION_TIMEOUT_SECONDS = 5


class InstallationTests(unittest.TestCase):
    """Verify the files an assistant reads and the checkout used for updates."""

    def setUp(self) -> None:
        """Create a disposable home and clone a local main branch for each test."""
        # Isolate both Git configuration and the installed files.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.environment = dict(os.environ, HOME=str(self.home),
                                XDG_CONFIG_HOME=str(self.home / ".config"),
                                XDG_DATA_HOME=str(self.home / ".local" / "share"),
                                XDG_CACHE_HOME=str(self.home / ".cache"),
                                XDG_STATE_HOME=str(self.home / ".local" / "state"),
                                SKILLSHARE_CONFIG=str(self.home / ".config" / "skillshare" / "config.yaml"),
                                SKILLSHARE_AUTO_UPDATE_CHECK="false")
        self.directory = self.home / ".agents"
        self.directory.mkdir()
        self.rules = self.directory / "AGENTS.md"
        self.private = self.directory / "personal.md"
        self.state = self.directory / "install-state.json"

        # Use the actual installer and short, recognizable public instructions.
        self.upstream = self.home / "origin"
        self.checkout = self.home / "checkout"
        self.git("init", "-q", "-b", "main", str(self.upstream))
        shutil.copyfile(Path(__file__).with_name("install.py"), self.upstream / "install.py")
        self.publish("Check regressions.\n")
        self.git("clone", "-q", str(self.upstream), str(self.checkout))

    def publish(self, instructions: str) -> None:
        """Commit changed public instructions to the local upstream or fail the test."""
        # A new upstream commit lets the test observe whether an update advanced main.
        (self.upstream / "AGENTS.md").write_text(instructions)
        self.git("-C", str(self.upstream), "add", "AGENTS.md", "install.py")
        self.git("-C", str(self.upstream), "-c", "user.name=Tester",
                 "-c", "user.email=test@example.org", "commit", "-qm", "Update rules")

    def git(self, *arguments: str) -> None:
        """Run the supplied Git arguments in the temporary home and fail on errors."""
        subprocess.run(["git", *arguments], cwd=self.home, env=self.environment, check=True)

    def install(self, *options: str, succeeds: bool = True, answer: str = "") -> str:
        """Run CLI options with stdin answer (default EOF), check expected success and return stdout."""
        # Include diagnostics on unexpected exits without relying on their wording.
        result = subprocess.run(
            [sys.executable, "-B", str(self.checkout / "install.py"), *options],
            cwd=self.home, env=self.environment, capture_output=True, text=True, input=answer,
        )
        self.assertEqual(result.returncode == 0, succeeds, f"{options}: {result.stdout}{result.stderr}")
        return result.stdout

    def publish_skill(self, name: str, contents: str) -> Path:
        """Commit a synthetic named skill with UTF-8 contents and return its checkout path."""
        source = self.upstream / "skills" / name / "SKILL.md"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(contents)
        self.git("-C", str(self.upstream), "add", "skills")
        self.publish("Check regressions.\n")
        return self.checkout / "skills" / name

    def skillshare(self, *arguments: str) -> str:
        """Run native global Skillshare arguments in the disposable checkout and return stdout."""
        result = subprocess.run(["skillshare", *arguments, "-g"], cwd=self.checkout,
                                env=self.environment, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, f"{arguments}: {result.stdout}{result.stderr}")
        return result.stdout

    def configure_skillshare(self, *targets: tuple[str, Path]) -> None:
        """Initialize canonical Skillshare and explicitly register named, existing or new target paths."""
        self.git("-C", str(self.checkout), "pull", "--ff-only", "origin", "main")
        self.skillshare("init", "--source", str(self.checkout / "skills"), "--no-copy", "--no-git",
                        "--no-skill", "--no-targets", "--mode", "merge")
        for name, path in targets:
            path.mkdir(parents=True, exist_ok=True)
            self.skillshare("target", "add", name, str(path))
        configured = json.loads(self.skillshare("target", "list", "--json"))["targets"]
        self.assertEqual({target["name"] for target in configured}, {name for name, path in targets},
                         "Native target registration must include every explicitly selected target")

    def test_skillshare_configuration_requires_explicit_native_setup(self) -> None:
        """An unattended installer must not initialize Skillshare or create provider targets."""
        self.publish_skill("frontend-testing", "Canonical behavior.\n")
        config = Path(self.environment["SKILLSHARE_CONFIG"])

        # Both operations must report the missing setup without creating it.
        self.install("--update", succeeds=False)
        self.install("--check", succeeds=False)
        self.assertFalse(config.exists(), "Initialize Skillshare explicitly, never through the installer")
        self.assertFalse((self.directory / "skills").exists(), "Do not create unconfigured targets")

    def test_skillshare_native_targets_update_and_check_without_managing_provider_lifecycle(self) -> None:
        """Only explicitly selected targets receive committed changes; checks never make repairs."""
        source = self.publish_skill("frontend-testing", "Original behavior.\n")
        shared = self.directory / "skills"
        custom = self.home / "custom-target" / "skills"
        self.environment["SKILLSHARE_CONFIG"] = str(self.home / "custom-config" / "config.yaml")
        self.configure_skillshare(("universal", shared), ("custom", custom))
        self.skillshare("target", "custom", "--mode", "copy")
        config = Path(self.environment["SKILLSHARE_CONFIG"])
        original_config = config.read_bytes()
        legacy_registry = config.with_name("registry.yaml")
        legacy_registry.write_text("skills:\n  - name: frontend-testing\n    source: local/synthetic-helper\n")
        original_registry = legacy_registry.read_bytes()
        unrelated = shared / "local-helper" / "SKILL.md"
        unrelated.parent.mkdir()
        unrelated.write_text("Local skill.\n")
        self.private.write_text("Private rules.\n")
        claude = self.home / ".claude" / "CLAUDE.md"
        claude.parent.mkdir()
        claude.write_text("@../.agents/AGENTS.md\n")

        # Native sync may distribute skills but must not invent targets, collect local skills or dirty Git.
        self.install("--update")
        self.install("--check")
        self.assertEqual(config.read_bytes(), original_config, "Preserve the native target selection")
        self.assertFalse((claude.parent / "skills").exists(), "Do not register the unconfigured provider")
        self.assertFalse((self.checkout / legacy_registry.name).exists(), "Do not migrate local metadata into Git")
        self.assertEqual(legacy_registry.read_bytes(), original_registry, "Preserve the local registry")
        self.assertEqual((shared / source.name).resolve(strict=True), source, "Link the canonical skill")
        self.assertEqual((custom / source.name / "SKILL.md").read_text(), "Original behavior.\n",
                         "Synchronize the selected copy target")

        # Native diff must detect drift without appending logs, changing config, or repairing the target.
        missing = custom / source.name
        shutil.rmtree(missing)
        operations = self.home / ".local" / "state" / "skillshare" / "logs" / "operations.log"
        original_log = operations.read_bytes()
        self.environment["SKILLSHARE_CONFIG"] = os.path.relpath(config, self.checkout)
        self.install("--check", succeeds=False)
        self.assertFalse(missing.exists(), "Checking cannot repair the missing link")
        self.assertEqual(operations.read_bytes(), original_log, "Checking cannot append operation history")
        self.assertEqual(config.read_bytes(), original_config, "Checking cannot change configuration")

        # The next update pulls main and lets native sync converge the configured targets.
        self.publish_skill(source.name, "Updated behavior.\n")
        survivor = self.publish_skill("another-helper", "Another canonical skill.\n")
        self.install("--update")
        self.install("--check")
        for root in (shared, custom):
            self.assertEqual((root / source.name / "SKILL.md").read_text(), "Updated behavior.\n",
                             f"Propagate committed updates at {root}")
            self.assertEqual((root / survivor.name / "SKILL.md").read_text(), "Another canonical skill.\n",
                             f"Publish the new skill at {root}")
        self.assertEqual(unrelated.read_text(), "Local skill.\n", "Preserve unrelated local skills")
        self.assertEqual(self.private.read_text(), "Private rules.\n", "Preserve private rules")
        self.assertEqual(config.read_bytes(), original_config, "Never rewrite the native target selection")
        status = subprocess.check_output(["git", "status", "--porcelain"], cwd=self.checkout, env=self.environment)
        self.assertEqual(status, b"", "Automatic synchronization must leave the checkout clean")

        # Ignored files cannot be published by native sync; Git index flags cannot hide source changes either.
        extra = source / "private.txt"
        with (self.checkout / ".git" / "info" / "exclude").open("a") as excludes:
            excludes.write(f"\n/{extra.relative_to(self.checkout)}\n")
        extra.write_text("Private generated file.\n")
        self.install("--check", succeeds=False)
        self.install("--update", succeeds=False)
        self.assertFalse((custom / source.name / extra.name).exists(), "Never copy an ignored source file")
        self.assertEqual(extra.read_text(), "Private generated file.\n", "Preserve the local ignored file")
        extra.unlink()
        tracked = str((source / "SKILL.md").relative_to(self.checkout))
        for flag in ("assume-unchanged", "skip-worktree"):
            with self.subTest(flag=flag):
                self.git("-C", str(self.checkout), "update-index", f"--{flag}", tracked)
                self.install("--check", succeeds=False)
                self.install("--update", succeeds=False)
                self.git("-C", str(self.checkout), "update-index", f"--no-{flag}", tracked)

    def test_skillshare_updates_continue_when_rules_have_untracked_edits(self) -> None:
        """Sync new skills with either update mode while preserving untracked local instructions."""
        self.publish_skill("existing-helper", "Original skill.\n")
        shared = self.directory / "skills"
        self.configure_skillshare(("universal", shared))
        self.rules.write_text("Untracked local instructions.\n")
        self.private.write_text("Private instructions.\n")

        # Explicit skill-only update does not require a rules checkpoint.
        first = self.publish_skill("first-helper", "First skill.\n")
        self.install("--update-skills")
        self.install("--check-skills")
        self.assertEqual((shared / first.name / "SKILL.md").read_text(), "First skill.\n",
                         "Install newly committed skills without replacing local rules")

        # Automatic update reports the blocked rules but still distributes another new skill.
        second = self.publish_skill("second-helper", "Second skill.\n")
        output = self.install("--update", succeeds=False)
        self.assertIn("Skillshare verified configured skill targets.", output,
                      "Report the independent successful skill update")
        self.assertEqual((shared / second.name / "SKILL.md").read_text(), "Second skill.\n",
                         "A blocked rules installation must not prevent automatic skill updates")
        self.assertEqual(self.rules.read_text(), "Untracked local instructions.\n",
                         "Preserve the untracked local instructions")
        self.assertEqual(self.private.read_text(), "Private instructions.\n",
                         "Preserve private preferences")
        self.assertFalse(self.state.exists(), "Never invent a rules checkpoint for a skills-only update")

    def test_skillshare_updates_continue_when_rules_connection_is_broken(self) -> None:
        """A failed assistant rules connection must not block native skill synchronization."""
        self.publish_skill("existing-helper", "Original skill.\n")
        shared = self.directory / "skills"
        self.configure_skillshare(("universal", shared))
        self.install()
        original = self.state.read_bytes()
        # The active rules file is intact, but Codex has an unrelated instruction file.
        codex = self.home / ".codex"
        codex.mkdir()
        (codex / "AGENTS.md").write_text("Local Codex instructions.\n")
        skill = self.publish_skill("new-helper", "New skill.\n")
        self.install("--update", succeeds=False)
        self.assertEqual((shared / skill.name / "SKILL.md").read_text(), "New skill.\n",
                         "Distribute skills despite a broken rules connection")
        self.assertEqual((codex / "AGENTS.md").read_text(), "Local Codex instructions.\n",
                         "Do not replace the assistant instructions")
        self.assertNotEqual(self.state.read_bytes(), original,
                            "Rules were safely updated to the new source revision")

    def test_skillshare_native_collection_and_edit_are_explicit_public_changes(self) -> None:
        """Native collect and symlink editing remain user actions, not automatic publication paths."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        target = self.directory / "skills"
        self.configure_skillshare(("universal", target))
        self.install("--update")
        linked = target / source.name / "SKILL.md"
        linked.write_text("Proposed correction.\n")
        self.assertEqual((source / "SKILL.md").read_text(), "Proposed correction.\n", "Edit the live canonical source")
        local = target / "new-helper" / "SKILL.md"
        local.parent.mkdir()
        local.write_text("Collected behavior.\n")

        # Collect through native Skillshare, then refuse to overwrite or publish pending review changes.
        self.skillshare("collect", "universal", "--json")
        collected = source.parent / local.parent.name / "SKILL.md"
        self.assertEqual(collected.read_text(), local.read_text(), "Collect the local skill into canonical source")
        self.install("--update", succeeds=False)
        self.assertEqual(local.read_text(), "Collected behavior.\n", "Preserve unreviewed local content")

        # Review and commit explicitly; move the local copy out of the way before native merge sync.
        self.git("-C", str(self.checkout), "add", "skills")
        self.git("-C", str(self.checkout), "-c", "user.name=Tester", "-c", "user.email=test@example.org",
                 "commit", "-qm", "Review collected skill and correction")
        backup = self.home / "local-helper-backup"
        local.parent.rename(backup)
        self.skillshare("sync", "--json")
        self.install()
        self.install("--check")
        self.assertEqual(local.parent.resolve(strict=True), collected.parent, "Native sync links the reviewed skill")
        self.assertEqual((backup / "SKILL.md").read_text(), "Collected behavior.\n", "Preserve the deliberate backup")
        self.assertEqual(linked.read_text(), "Proposed correction.\n", "Preserve the reviewed edit")

    def test_skillshare_checks_skill_drift_without_synchronizing_agent_definitions(self) -> None:
        """Native agent definition drift must not block an otherwise converged skills-only update or check."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        agent = self.upstream / "agents" / "example.md"
        agent.parent.mkdir()
        agent.write_text("---\nname: example\ndescription: Test agent definition\n---\nLocal agent.\n")
        self.git("-C", str(self.upstream), "add", "agents")
        self.publish("Check regressions.\n")
        claude = self.home / ".claude"
        self.configure_skillshare(("claude", claude / "skills"))
        (claude / "CLAUDE.md").write_text("@../.agents/AGENTS.md\n")

        # Synchronize skills while leaving native agent definitions untouched, even if their diff has drift.
        self.install("--update")
        self.install("--check")
        installed = claude / "skills" / source.name
        self.assertEqual(installed.resolve(strict=True), source, "Connect the canonical skill")
        self.assertFalse((claude / "agents" / agent.name).exists(), "Do not synchronize the unrelated agent definition")

        # A missing skill is still actionable drift, and checking must not repair it.
        installed.unlink()
        self.install("--check", succeeds=False)
        self.assertFalse(installed.exists(), "Leave the missing skill untouched during checking")

    def test_skillshare_missing_registered_target_requires_native_removal(self) -> None:
        """Reject missing target directories without recreating or unregistering them automatically."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        shared = self.directory / "skills"
        removed = self.home / "deleted-profile" / "skills"
        self.configure_skillshare(("universal", shared), ("custom", removed))
        self.install("--update")
        config = Path(self.environment["SKILLSHARE_CONFIG"])
        original_config = config.read_bytes()
        shutil.rmtree(removed.parent)

        # A registered but missing destination is a configuration error, not authority to repair it.
        for option in ("--check", "--update"):
            with self.subTest(option=option):
                self.install(option, succeeds=False)
                self.assertFalse(removed.parent.exists(), "Never recreate the deleted profile")
                self.assertEqual(config.read_bytes(), original_config, "Never unregister the user's target")
        self.skillshare("target", "remove", "custom")
        self.install("--update")
        self.install("--check")
        self.assertEqual((shared / source.name).resolve(strict=True), source, "The remaining configured target works")

    def test_skillshare_configured_target_inside_checkout_is_rejected(self) -> None:
        """A native target may not point to the public checkout even when it already exists."""
        self.publish_skill("frontend-testing", "Canonical behavior.\n")
        shared = self.directory / "skills"
        self.configure_skillshare(("universal", shared))
        self.install("--update")
        unsafe = self.checkout / "unsafe-target" / "skills"
        unsafe.mkdir(parents=True)
        self.skillshare("target", "add", "unsafe", str(unsafe))

        # Reject the configured destination before native sync can write into the source checkout.
        self.install("--check", succeeds=False)
        self.install("--update", succeeds=False)
        self.assertEqual(list(unsafe.iterdir()), [], "Never synchronize into the public checkout")

    def test_skillshare_foreign_source_and_registered_projects_are_preserved(self) -> None:
        """Do not synchronize an unrelated global source or a configured repository project."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        foreign = self.home / "foreign" / "skills"
        foreign_skill = foreign / "foreign-helper" / "SKILL.md"
        foreign_skill.parent.mkdir(parents=True)
        foreign_skill.write_text("Foreign behavior.\n")
        target = self.home / "external-target" / "skills"
        target.mkdir(parents=True)
        config = Path(self.environment["SKILLSHARE_CONFIG"])
        self.skillshare("init", "--source", str(foreign), "--no-copy", "--no-git", "--no-skill", "--no-targets")
        self.skillshare("target", "add", "custom", str(target))
        original_config = config.read_bytes()
        self.install("--update", succeeds=False)
        self.install("--check", succeeds=False)
        self.assertEqual(config.read_bytes(), original_config, "Preserve unrelated Skillshare settings")
        self.assertEqual(list(target.iterdir()), [], "Never synchronize the unrelated source")

        # Deliberately select the canonical source, but register a separate project outside global scope.
        config.unlink()
        self.configure_skillshare(("custom", target))
        project = self.home / "independent-project"
        self.git("init", "-q", "-b", "main", str(project))
        self.skillshare("project", "add", str(project), "--target", "claude")
        original_config = config.read_bytes()
        self.install("--update", succeeds=False)
        self.install("--check", succeeds=False)
        self.assertEqual(config.read_bytes(), original_config, "Preserve registered project configuration")
        self.assertFalse((project / ".claude").exists(), "Never modify registered projects from the global updater")
        self.assertFalse((target / source.name).exists(), "Reject the project before global synchronization")

    def test_update_refuses_to_overwrite_ignored_local_files(self) -> None:
        """Upstream additions must not destroy ignored local work, even outside the skill source."""
        self.install()
        private_file = self.checkout / "local-settings.txt"
        private_file.write_text("Private local settings.\n")
        with (self.checkout / ".git" / "info" / "exclude").open("a") as excludes:
            excludes.write("\n/local-settings.txt\n")
        original_state = self.state.read_bytes()
        remote_file = self.upstream / private_file.name
        remote_file.write_text("Different shared settings.\n")
        self.git("-C", str(self.upstream), "add", str(remote_file))
        self.publish("New shared rules.\n")

        # Refuse the fast-forward rather than overwrite the ignored file or publish a new checkpoint.
        self.install("--update", succeeds=False)
        self.assertEqual(private_file.read_text(), "Private local settings.\n", "Preserve ignored local work")
        self.assertEqual(self.state.read_bytes(), original_state, "Preserve the installed checkpoint")

    def test_check_reports_source_changes_without_rewriting_installed_files(self) -> None:
        """A private edit is pending until installed and remains separate from public rules."""
        self.install()
        self.assertTrue(self.state.is_file(), "First install must record a checkpoint")
        original = self.state.read_bytes()
        checkpoint = json.loads(original)
        self.assertEqual(checkpoint["personal_sha256"], sha256(b"").hexdigest(),
                         "An absent private source must be recorded as empty")

        # Check both a current installation and one with pending private edits.
        self.install("--check")
        self.private.write_text("Use local tools.\n")
        self.install("--check", succeeds=False)
        self.assertEqual(self.rules.read_text(), "Check regressions.\n", "Check must leave rules alone")
        self.assertEqual(self.state.read_bytes(), original, "Check must preserve the last checkpoint")

        # A normal installation may incorporate intentional changes to the source.
        self.install()
        self.install("--check")
        self.assertEqual(self.rules.read_text(), "Check regressions.\n\nUse local tools.\n",
                         "The installed rules must include the edited private source")

        # Verify the checkpoint identifies the actual inputs and installed bytes.
        saved = json.loads(self.state.read_bytes())
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=self.checkout, env=self.environment, text=True,
        ).strip()
        installed = datetime.fromisoformat(saved["installed_at"].replace("Z", "+00:00"))
        self.assertEqual(installed.tzinfo, timezone.utc, "Record the installation time in UTC")
        self.assertEqual(saved["revision"], revision, "Record the installed commit")
        self.assertEqual(saved["public_sha256"], sha256(b"Check regressions.\n").hexdigest(),
                         "Record the committed public instructions")
        self.assertEqual(saved["personal_sha256"], sha256(self.private.read_bytes()).hexdigest(),
                         "Record the current private source")
        self.assertEqual(saved["generated_sha256"], sha256(self.rules.read_bytes()).hexdigest(),
                         "Record the exact output that a later install must protect")

    def test_matching_legacy_file_can_be_adopted_but_unknown_edits_survive(self) -> None:
        """Protect existing instructions until the user reconciles their private source."""
        self.rules.write_text("Check regressions.\n\nUse local tools.\n")

        # An unrecognized installation must survive a normal install.
        self.install(succeeds=False)
        self.assertEqual(self.rules.read_text(), "Check regressions.\n\nUse local tools.\n",
                         "An unrecognized file must survive installation")

        # Once the sources match, only an actual install may record the checkpoint.
        self.private.write_text("Use local tools.\n")
        self.install("--check", succeeds=False)
        self.assertFalse(self.state.exists(), "Check must never adopt an installation")
        self.install()
        self.install("--check")

    def test_recover_untracked_legacy_installation_with_backup(self) -> None:
        """Reconcile unmatched active rules only on approval; retain the originals privately."""
        # Reproduce the reported missing-checkpoint installation with an unmatched local rule.
        original = b"Check regressions.\n\nUntracked local instruction.\n"
        self.rules.write_bytes(original)
        self.private.write_text("Use local tools.\n")
        expected = b"Check regressions.\n\nUse local tools.\n"

        # A read-only preview must show the complete proposed change without writing anything.
        preview = self.install("--recover", "--dry-run")
        self.assertIn("-Untracked local instruction.", preview, "Show what will leave active rules")
        self.assertIn("+Use local tools.", preview, "Show what will enter active rules")
        self.assertEqual(self.rules.read_bytes(), original, "Preview must preserve active rules")
        self.assertFalse(self.state.exists(), "Preview must not create a checkpoint")
        self.assertEqual(list(self.directory.glob("recovery-*")), [], "Preview must not write backups")

        # Refusing the proposed replacement leaves the original installation intact.
        self.install("--recover", succeeds=False, answer="cancel\n")
        self.assertEqual(self.rules.read_bytes(), original, "Cancellation must preserve rules")
        self.assertFalse(self.state.exists(), "Cancellation must not create a checkpoint")
        self.assertEqual(list(self.directory.glob("recovery-*")), [], "Cancellation must not write backups")

        # Approval installs only reviewed sources, while preserving the untracked version privately.
        self.install("--recover", answer="recover\n")
        self.install("--check")
        self.assertEqual(self.rules.read_bytes(), expected, "Install only reviewed source rules")
        backup, = self.directory.glob("recovery-*")
        self.assertEqual((backup / "AGENTS.md").read_bytes(), original, "Preserve untracked instructions exactly")
        self.assertEqual((backup / "personal.md").read_bytes(), self.private.read_bytes(),
                         "Preserve private preferences")
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700, "Keep recovery directory private")

        # A subsequent real Git update must now work without needing another recovery.
        self.publish("Check browser tests.\n")
        self.install("--update")
        self.install("--check")
        self.assertEqual(self.rules.read_bytes(), b"Check browser tests.\n\nUse local tools.\n",
                         "A recovered installation must accept subsequent updates")

    def test_recover_invalid_checkpoint_and_missing_rules(self) -> None:
        """Back up invalid checkpoint bytes even when output is missing and rebuild from sources."""
        # The recorded checkpoint is not interpretable and no generated rules remain.
        self.state.write_bytes(b"not valid JSON")

        # Explicit recovery uses the source rather than relying on invalid metadata.
        self.install("--recover", answer="recover\n")
        self.install("--check")

        # Preserve the invalid metadata verbatim and restore active rules.
        backup, = self.directory.glob("recovery-*")
        self.assertEqual((backup / "install-state.json").read_bytes(), b"not valid JSON",
                         "Preserve original malformed checkpoint")
        self.assertEqual(self.rules.read_text(), "Check regressions.\n", "Restore missing active rules")

    def test_recover_matching_crlf_preferences_rebuilds_checkpoint(self) -> None:
        """A matching legacy installation with CRLF preferences needs no unsafe diff."""
        # Normal installation permits private CRLF bytes; simulate a missing checkpoint.
        preferences = b"Use local tools.\r\n"
        expected = b"Check regressions.\n\n" + preferences
        self.private.write_bytes(preferences)
        self.rules.write_bytes(expected)

        # Rebuild the checkpoint without changing the accepted rule bytes.
        self.install("--recover", answer="recover\n")
        self.install("--check")

        # Preserve both current and backed up preferences verbatim.
        self.assertEqual(self.rules.read_bytes(), expected, "Do not normalize matching CRLF bytes")
        backup, = self.directory.glob("recovery-*")
        self.assertEqual((backup / "AGENTS.md").read_bytes(), expected, "Preserve original matching rules")

    def test_recover_escapes_invalid_and_control_bytes_in_preview(self) -> None:
        """Arbitrary legacy bytes must be recoverable without emitting unsafe terminal controls."""
        # Simulate untracked CRLF, invalid UTF-8 and escape sequences in the original.
        original = b"Old instructions\r\nInvalid: \xff\nControl: \x1b[2J\n"
        self.rules.write_bytes(original)

        # The preview must be safe and read-only even when normal promotion cannot display it.
        preview = self.install("--recover", "--dry-run")
        self.assertIn("escaped byte lines", preview, "Identify the escaped preview format")
        self.assertIn(r"\xff", preview, "Represent invalid UTF-8 without losing its byte value")
        self.assertIn(r"\r\n", preview, "Represent CRLF rather than normalizing it")
        self.assertNotIn("\x1b", preview, "Never print the raw terminal escape sequence")
        self.assertEqual(self.rules.read_bytes(), original, "A preview must not modify original bytes")

        # Explicit approval restores public rules but retains every original byte privately.
        self.install("--recover", answer="recover\n")
        self.install("--check")
        backup, = self.directory.glob("recovery-*")
        self.assertEqual((backup / "AGENTS.md").read_bytes(), original, "Preserve undecodable original bytes")
        self.assertEqual(self.rules.read_text(), "Check regressions.\n", "Install the reviewed source")

    def test_recover_rejects_source_change_during_confirmation(self) -> None:
        """Reject a change to private preferences after displaying the recovery diff."""
        # Simulate the user receiving a preview followed by an external source edit.
        self.rules.write_text("Untracked instruction.\n")
        self.private.write_text("Original preference.\n")
        script = '''
import install
import sys

class Approval:
    """Change private input while simulating the user's approval."""

    def readline(self) -> str:
        """Save a competing private edit and return the user's confirmation."""
        install.PRIVATE.write_text("Changed after preview.\\n")
        return "recover\\n"

sys.stdin = Approval()
sys.argv = ["install.py", "--recover"]
install.main()
'''
        # Exercise the real recovery workflow with the competing write timed at confirmation.
        result = subprocess.run([sys.executable, "-B", "-c", script], cwd=self.checkout,
                                env=self.environment, capture_output=True, text=True)

        # No approved installation may be published based on stale private preferences.
        self.assertNotEqual(result.returncode, 0, "Do not approve different private inputs")
        self.assertEqual(self.rules.read_text(), "Untracked instruction.\n", "Preserve the active file")
        self.assertFalse(self.state.exists(), "Do not write a checkpoint for an unapproved recovery")
        self.assertEqual(list(self.directory.glob("recovery-*")), [], "Do not publish a stale backup")

    def test_noninteractive_git_does_not_invoke_configured_askpass(self) -> None:
        """A noninteractive installer must not launch a credential prompt even with askpass configured."""
        # A fake GUI helper records invocations and returns synthetic credentials; no network is used.
        marker = self.home / "askpass-invoked"
        helper = self.home / "fake-askpass"
        helper.write_text("#!/bin/sh\n" +
                          'touch "$ASKPASS_MARKER"\n' + "printf 'fake-credential\\n'\n")
        helper.chmod(0o700)
        environment = dict(self.environment, GIT_ASKPASS=str(helper), SSH_ASKPASS=str(helper),
                           ASKPASS_MARKER=str(marker), GIT_TERMINAL_PROMPT="0",
                           GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        script = """
import install
import sys

install.git("-c", "credential.helper=", "-c", f"core.askPass={sys.argv[1]}", "credential", "fill")
"""
        credential_request = "protocol=https\nhost=example.invalid\n\n"

        # Prove the fixture would invoke a helper without the installer's protection.
        control = subprocess.run(
            ["git", "-c", "credential.helper=", "-c", f"core.askPass={helper}", "credential", "fill"],
            cwd=self.checkout, env=environment, input=credential_request, capture_output=True, text=True,
        )
        self.assertEqual(control.returncode, 0, "Configured askpass must work in the control case")
        self.assertTrue(marker.exists(), "Control command must invoke the fake helper")
        marker.unlink()

        # Exercise the real installer Git call under the environment used by older scheduled jobs.
        protected = subprocess.run([sys.executable, "-B", "-c", script, str(helper)], cwd=self.checkout,
                                   env=environment, input=credential_request, capture_output=True, text=True)

        # Missing credentials must fail without launching a configured helper.
        self.assertNotEqual(protected.returncode, 0, "Noninteractive missing credentials must fail")
        self.assertFalse(marker.exists(), "The noninteractive installer must not invoke askpass")

    def test_check_and_update_verify_documented_assistant_connections(self) -> None:
        """Each documented provider must resolve to current shared rules across an actual update."""
        # Create the four documented provider types, with two separate Antigravity profiles.
        self.install()
        codex = self.home / ".codex" / "AGENTS.md"
        claude = self.home / ".claude" / "CLAUDE.md"
        t3 = self.home / ".t3" / "codex-shared" / "AGENTS.md"
        profiles = self.home / ".t3" / "userdata" / "providers" / "antigravity"
        antigravity = [profiles / name / "config" / "GEMINI.md" for name in ("one", "two")]
        links = [codex, t3, *antigravity]
        for link in links:
            link.parent.mkdir(parents=True)
            link.symlink_to(self.rules)
        claude.parent.mkdir()
        claude.write_text("# Personal instructions\n@../.agents/AGENTS.md\n")

        # Verify the configured connections with the read-only command, then update the actual rules.
        output = self.install("--check")
        self.assertIn("Verified 5 of 5 detected assistant connections", output, "Verify every configured profile")
        self.assertIn("Runtime evidence is reported separately", output, "Do not claim runtime attestation")
        self.publish("Check browser tests.\n")
        updated = self.install("--update")

        # Verify links point at the new bytes, and a recurring no-op update verifies connections too.
        self.assertIn("Verified 5 of 5 detected assistant connections", updated, "Check links after publication")
        for link in links:
            self.assertEqual(link.read_bytes(), b"Check browser tests.\n", f"{link} must read the new shared bytes")
        self.assertEqual(claude.read_text(), "# Personal instructions\n@../.agents/AGENTS.md\n",
                         "Do not rewrite the Claude memory file")
        self.assertIn("Verified 5 of 5 detected assistant connections", self.install("--update"),
                      "An unchanged update must still verify assistant connections")

    def test_check_reports_undetected_assistants_without_claiming_runtime_verification(self) -> None:
        """A new installation without provider homes must report that no connections were checked."""
        # Installation is supported before any assistant is connected.
        self.install()

        # The check must explicitly distinguish no detected homes from verified connections.
        output = self.install("--check")
        for name in ("Codex", "Claude Code", "T3 Codex", "T3 Antigravity"):
            self.assertIn(f"not detected: {name}", output, f"Report {name} as undetected")
        self.assertIn("Verified 0 of 0 detected assistant connections", output, "Do not claim any connections")
        self.assertIn("Runtime evidence is reported separately", output, "Do not claim runtime loading")

    def test_check_rejects_broken_or_copied_assistant_connections(self) -> None:
        """A stale copy, missing profile file or commented import must not count as connected."""
        # Existing homes must not be mistaken for absence just because their entry points are broken.
        self.install()
        codex = self.home / ".codex" / "AGENTS.md"
        codex.parent.mkdir()
        codex.write_bytes(self.rules.read_bytes())
        claude = self.home / ".claude" / "CLAUDE.md"
        claude.parent.mkdir()
        claude.write_text("```text\n@../.agents/AGENTS.md\n```\n<!--\n@../.agents/AGENTS.md\n-->\n")
        t3 = self.home / ".t3" / "codex-shared" / "AGENTS.md"
        t3.parent.mkdir(parents=True)
        t3.symlink_to(self.home / "missing.md")
        profile = self.home / ".t3" / "userdata" / "providers" / "antigravity" / "profile"
        profile.mkdir(parents=True)

        # A check and no-op update must report every failure without overwriting any client files.
        for mode in ("--check", "--update"):
            output = self.install(mode, succeeds=False)
            self.assertIn("Verified 0 of 4 detected assistant connections", output, "Fail all invalid connections")
            for name in ("Codex", "Claude Code", "T3 Codex", "T3 Antigravity (profile)"):
                self.assertIn(f"Assistant connection needs attention: {name}:", output, f"Report {name} explicitly")
        # Publishing new rules must likewise expose invalid connections.
        self.publish("Check browser tests.\n")
        output = self.install("--update", succeeds=False)
        self.assertIn("Verified 0 of 4 detected assistant connections", output, "Check after advancing main")
        self.assertEqual(self.rules.read_text(), "Check browser tests.\n", "Install the updated canonical rules")
        self.assertFalse(codex.is_symlink(), "Do not silently replace a user's existing copy")
        self.assertTrue(t3.is_symlink(), "Do not replace an invalid provider link")
        self.assertFalse((profile / "config" / "GEMINI.md").exists(), "Do not create missing config files")

    def test_check_respects_codex_override_precedence(self) -> None:
        """A higher-priority override must not silently shadow the shared rules."""
        self.install()
        for provider in (self.home / ".codex", self.home / ".t3" / "codex-shared"):
            provider.mkdir(parents=True)
            (provider / "AGENTS.md").symlink_to(self.rules)
            override = provider / "AGENTS.override.md"

            # A nonempty override shadows the shared link; an empty override falls back.
            override.write_text("Unrelated instructions.\n")
            output = self.install("--check", succeeds=False)
            self.assertIn(str(override), output, "Identify the shadowing override")
            for empty_override in ("", " \n\t"):
                override.write_text(empty_override)
                self.install("--check")

            # A live link at the higher-priority path also consumes the shared rules.
            override.unlink()
            override.symlink_to(self.rules)
            self.install("--check")

    def test_check_ignores_imports_in_consecutive_html_comments(self) -> None:
        """Closing one comment must not make an import in a later comment active."""
        self.install()
        claude = self.home / ".claude" / "CLAUDE.md"
        claude.parent.mkdir()
        for prefix in ("<!-- closed --> <!--", "<!--\n--> <!--"):
            claude.write_text(prefix + "\n@../.agents/AGENTS.md\n-->\n")
            self.install("--check", succeeds=False)
        claude.write_text("~~~text <!-- -->\n@../.agents/AGENTS.md\n~~~\n")
        self.install("--check", succeeds=False)

    def test_check_rejects_invalid_antigravity_profile_root(self) -> None:
        """An existing malformed profile root cannot be reported as absent."""
        self.install()
        profiles = self.home / ".t3" / "userdata" / "providers" / "antigravity"
        profiles.parent.mkdir(parents=True)
        profiles.write_text("Not a profile directory")
        codex = self.home / ".codex" / "AGENTS.md"
        codex.parent.mkdir()
        codex.symlink_to(self.rules)
        output = self.install("--check", succeeds=False)
        self.assertIn("Assistant connection verified: Codex", output, "Check other providers despite invalid root")
        self.assertIn("Verified 1 of 2 detected assistant connections", output, "Count the discovery failure")

    def test_codex_runtime_uses_latest_structured_world_state(self) -> None:
        """Check both Codex homes without treating conversation text as instruction evidence."""
        self.install()
        for provider in (self.home / ".codex", self.home / ".t3" / "codex-shared"):
            provider.mkdir(parents=True)
            (provider / "AGENTS.md").symlink_to(self.rules)
            sessions = provider / "sessions" / "2026" / "12" / "31"
            sessions.mkdir(parents=True)
            rollout = sessions / "rollout-test.jsonl"
            current = self.rules.read_text().strip()
            records = [
                {"type": "response_item", "payload": {"role": "user", "text": current}},
                {"type": "world_state", "payload": {"full": True, "state": {"agents_md": {"text": "Old rules"}}}},
            ]
            rollout.write_text("".join(json.dumps(record) + "\n" for record in records))
        output = self.install("--check")
        self.assertIn("Assistant runtime: Codex: stale or incomplete", output, "Identify stale Codex state")
        self.assertIn("Assistant runtime: T3 Codex: stale or incomplete", output, "Check T3 separately")
        self.assertNotIn("Old rules", output, "Never print session contents")

        # A matching patch supersedes the old state; unrelated patches preserve it.
        for provider in (self.home / ".codex", self.home / ".t3" / "codex-shared"):
            rollout = provider / "sessions" / "2026" / "12" / "31" / "rollout-test.jsonl"
            with rollout.open("a") as stream:
                for state in ({"agents_md": {"text": current + "\n\n--- project-doc ---\n\nProject rules"}}, {"tools": {}}, {"agents_md": {"directory": "/other"}}):
                    stream.write(json.dumps({"type": "world_state", "payload": {"full": False, "state": state}}) + "\n")
        output = self.install("--check")
        self.assertIn("Assistant runtime: Codex: current", output, "Match complete global rules before project rules")
        self.assertIn("Assistant runtime: T3 Codex: current", output, "Match T3 runtime state")
        # An unlabeled suffix could be stale global guidance; do not attest it.
        with rollout.open("a") as stream:
            stream.write(json.dumps({"type": "world_state", "payload": {"full": False,
                "state": {"agents_md": {"text": current + "\n\nOld extra instructions"}}}}) + "\n")
        self.assertIn("Assistant runtime: T3 Codex: stale or incomplete", self.install("--check"),
                      "Do not accept a stale longer global rules file")
        self.publish("Updated rules.\n")
        output = self.install("--update")
        self.assertIn("Assistant runtime: Codex: stale or incomplete", output, "Prior state is stale after publication")

        # A full snapshot without instructions cannot inherit an earlier positive result.
        with rollout.open("a") as stream:
            stream.write(json.dumps({"type": "world_state", "payload": {"full": True, "state": {}}}) + "\n")
        output = self.install("--check")
        self.assertIn("Assistant runtime: T3 Codex: pending", output, "Reset prior state on full snapshots")

    def test_claude_runtime_hook_is_registered_once_and_records_only_shared_hash(self) -> None:
        """An update preserves existing settings and observes real hook input without model calls."""
        self.install()
        claude = self.home / ".claude"
        claude.mkdir()
        (claude / "CLAUDE.md").write_text("@../.agents/AGENTS.md\n")
        settings = claude / "settings.json"
        original = {"permissions": {"allow": ["Bash(git status)"]}, "hooks": {"Stop": []}}
        settings.write_text(json.dumps(original))
        output = self.install("--check")
        self.assertIn("hook not registered", output, "Read-only checks do not register hooks")
        self.assertEqual(json.loads(settings.read_text()), original, "Preserve settings on --check")

        # The scheduled update installs exactly one hook and preserves unrelated configuration.
        output = self.install("--update")
        self.assertIn("no shared instruction-load event", output, "Do not claim evidence before load")
        registered = settings.read_bytes()
        config = json.loads(registered)
        self.assertEqual(config["permissions"], original["permissions"], "Preserve user permissions")
        self.assertEqual(config["hooks"]["Stop"], [], "Preserve existing hooks")
        self.assertEqual(len(config["hooks"]["InstructionsLoaded"]), 1, "Register a single hook")
        self.install("--update")
        self.assertEqual(settings.read_bytes(), registered, "Repeated updates must not rewrite settings")

        # Run the configured command with the native hook payload, not a model response.
        command = config["hooks"]["InstructionsLoaded"][0]["hooks"][0]["command"]
        receipt = self.directory / "claude-instruction-load.json"
        unrelated = self.home / "unrelated.md"
        unrelated.write_text("Other instructions")
        subprocess.run(command, shell=True, env=self.environment, input="{invalid", text=True, check=True)
        self.assertFalse(receipt.exists(), "Ignore malformed hook input without creating evidence")
        for path in (unrelated, self.rules):
            event = {"hook_event_name": "InstructionsLoaded", "file_path": str(path), "session_id": "synthetic"}
            subprocess.run(command, shell=True, env=self.environment, input=json.dumps(event), text=True, check=True)
            if path == unrelated:
                self.assertFalse(receipt.exists(), "Ignore unrelated files")
        saved = json.loads(receipt.read_text())
        self.assertEqual(saved["sha256"], sha256(self.rules.read_bytes()).hexdigest(), "Record the current hash")
        self.assertEqual(set(saved), {"sha256", "observed_at"}, "Do not retain private instructions or session data")
        self.assertIn("current file observed at load callback", self.install("--check"), "Distinguish load evidence")
        self.publish("Updated rules.\n")
        self.assertIn("last load callback observed different file bytes", self.install("--update"), "Detect stale receipt")

    def test_claude_runtime_accepts_custom_python_executable_without_duplicate_hook(self) -> None:
        """A valid custom-named interpreter must not trigger repeated settings writes."""
        self.install()
        claude = self.home / ".claude"
        claude.mkdir()
        (claude / "CLAUDE.md").write_text("@../.agents/AGENTS.md\n")
        interpreter = self.home / "custom-interpreter"
        interpreter.symlink_to(sys.executable)
        command = shlex.join([str(interpreter), "-I", str(self.checkout / "install.py"), "--record-claude-load"])
        settings = claude / "settings.json"
        config = {"hooks": {"InstructionsLoaded": [{"hooks": [{"type": "command", "command": command}]}]}}
        settings.write_text(json.dumps(config))
        original = settings.read_bytes()

        # Neither manual checking nor scheduled updates may add another recorder.
        for mode in ("--check", "--update", "--update"):
            output = self.install(mode)
            self.assertIn("no shared instruction-load event", output, "Recognize the configured recorder")
            self.assertEqual(settings.read_bytes(), original, "Preserve the registered hook and settings")
        self.assertFalse(list(claude.glob("agent-standards-*")), "Do not create redundant settings backups")

    def test_claude_runtime_accepts_unconditional_wildcard_hook(self) -> None:
        """Claude match-all syntax already registers the recorder for every load reason."""
        self.install()
        claude = self.home / ".claude"
        claude.mkdir()
        (claude / "CLAUDE.md").write_text("@../.agents/AGENTS.md\n")
        command = shlex.join([sys.executable, "-I", str(self.checkout / "install.py"), "--record-claude-load"])
        settings = claude / "settings.json"

        # Wildcard forms match all load reasons, so no second hook is necessary.
        for matcher in ("*", ".*", "^.*$"):
            config = {"hooks": {"InstructionsLoaded": [
                {"matcher": matcher, "hooks": [{"type": "command", "command": command}]}
            ]}}
            settings.write_text(json.dumps(config))
            original = settings.read_bytes()
            output = self.install("--update")
            self.assertIn("no shared instruction-load event", output, "Recognize a match-all hook")
            self.assertEqual(settings.read_bytes(), original, "Do not duplicate the wildcard recorder")
        self.assertFalse(list(claude.glob("agent-standards-*")), "Do not create redundant settings backups")

    def test_runtime_hook_registration_contention_does_not_abort_connection_checks(self) -> None:
        """A busy installer lock must not prevent checking other connected providers."""
        self.install()
        claude = self.home / ".claude"
        claude.mkdir()
        (claude / "CLAUDE.md").write_text("@../.agents/AGENTS.md\n")
        t3 = self.home / ".t3" / "codex-shared"
        t3.mkdir(parents=True)
        (t3 / "AGENTS.md").symlink_to(self.rules)

        # Simulate a concurrent writer during an unchanged scheduled update.
        directory = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(directory, fcntl.LOCK_EX)
            output = self.install("--update")
        finally:
            os.close(directory)
        self.assertIn("Assistant runtime: Claude Code: unavailable", output, "Report contention separately")
        self.assertIn("Assistant connection verified: T3 Codex", output, "Continue other provider checks")
        self.assertIn("Verified 2 of 2 detected assistant connections", output, "Report complete link checks")
        self.assertFalse((claude / "settings.json").exists(), "Do not write settings while the lock is busy")
        self.assertIn("no shared instruction-load event", self.install("--update"), "Register on the next poll")

    def test_claude_runtime_respects_disabled_or_linked_settings(self) -> None:
        """Do not rewrite user settings when hooks are disabled or managed by a symlink."""
        self.install()
        claude = self.home / ".claude"
        claude.mkdir()
        (claude / "CLAUDE.md").write_text("@../.agents/AGENTS.md\n")
        settings = claude / "settings.json"
        disabled = b'{"disableAllHooks": true}\n'
        settings.write_bytes(disabled)
        self.assertIn("hook not registered", self.install("--update"), "Respect disabled hooks")
        self.assertEqual(settings.read_bytes(), disabled, "Do not enable hooks against user preferences")
        settings.unlink()
        original = self.home / "managed-settings.json"
        original.write_text("{}")
        settings.symlink_to(original)
        self.assertIn("hook not registered", self.install("--update"), "Report unsupported linked settings")
        self.assertTrue(settings.is_symlink(), "Preserve managed settings link")
        self.assertEqual(original.read_text(), "{}", "Do not modify the link target")

    def test_update_does_not_replace_current_rules_or_create_recovery_backups(self) -> None:
        """Polling an unchanged upstream must leave the installation and checkpoint untouched."""
        self.install()
        rules_inode = self.rules.stat().st_ino
        original = self.state.read_bytes()
        backups = set(self.directory.glob("install-*"))
        self.install("--update")
        self.assertEqual(self.rules.stat().st_ino, rules_inode, "Do not replace unchanged rules")
        self.assertEqual(self.state.read_bytes(), original, "Do not refresh the checkpoint unnecessarily")
        self.assertEqual(set(self.directory.glob("install-*")), backups, "Do not create recovery backups")
        self.install("--check")

    def test_direct_edit_blocks_rules_update_but_allows_source_refresh(self) -> None:
        """Preserve a direct edit and permit a later update after restoring the old rules."""
        self.install()
        self.publish("Check browser tests.\n")
        self.rules.write_text("Keep my edits.\n")

        # A check never fetches; a scheduled update can fetch independent skill changes.
        original_state = self.state.read_bytes()
        self.install("--check", succeeds=False)
        self.assertFalse((self.checkout / ".git/FETCH_HEAD").exists(), "Checks must never fetch")
        self.install("--update", succeeds=False)
        self.assertEqual((self.checkout / "AGENTS.md").read_text(), "Check browser tests.\n",
                         "Refresh the public source without replacing edited installed rules")
        self.assertEqual(self.rules.read_text(), "Keep my edits.\n", "Update must preserve edits")
        self.assertEqual(self.state.read_bytes(), original_state, "Do not advance the rules checkpoint")

        # Restore the previous output and verify a legitimate upstream change.
        self.rules.write_text("Check regressions.\n")
        self.install("--update")
        self.install("--check")
        self.assertEqual(self.rules.read_text(), "Check browser tests.\n", "Install the new main")

    def test_malformed_checkpoint_cannot_be_silently_replaced(self) -> None:
        """Reject unreadable checkpoint content even when the generated file matches."""
        self.install()
        self.state.write_text("{")

        self.install(succeeds=False)
        self.assertEqual(self.state.read_text(), "{", "Preserve malformed state for inspection")

    def test_late_edit_survives_final_replacement_without_advancing_checkpoint(self) -> None:
        """Keep edits made after the final read available for manual recovery."""
        self.install()
        original = self.state.read_bytes()
        self.private.write_text("Use local tools.")
        # Inject an editor write at the last read without depending on process timing.
        script = """
import install

read_files = install.local_files
reads = 0

def edit_after_final_read() -> dict[install.Path, bytes]:
    '''Return the snapshot after simulating a late edit on the second read.'''
    global reads
    snapshot = read_files()
    reads += 1
    if reads == 2:
        install.RULES.write_bytes(b"Late edit")
    return snapshot

install.local_files = edit_after_final_read
install.main()
"""
        result = subprocess.run(
            [sys.executable, "-B", "-c", script], cwd=self.checkout,
            env=self.environment, capture_output=True, text=True,
        )

        # The previous checkpoint and the actual edit must both survive.
        self.assertNotEqual(result.returncode, 0, "A late edit must interrupt installation")
        self.assertEqual(self.state.read_bytes(), original, "Keep the previous checkpoint")
        recovery_files = (path for path in self.directory.rglob("*") if path.is_file())
        contents = (path.read_bytes() for path in recovery_files)
        self.assertIn(b"Late edit", contents, "The user must be able to recover the late edit")

    def test_busy_install_directory_rejects_second_writer_without_changes(self) -> None:
        """Reject concurrent installation promptly even when new private rules are pending."""
        self.install()
        original_rules = self.rules.read_bytes()
        original_state = self.state.read_bytes()
        self.private.write_text("Use local tools.")

        # Hold the same lock as another installer and bound the wait for a rejection.
        directory = os.open(self.directory, os.O_RDONLY)
        self.addCleanup(os.close, directory)
        fcntl.flock(directory, fcntl.LOCK_EX)
        result = subprocess.run(
            [sys.executable, "-B", str(self.checkout / "install.py")], cwd=self.home,
            env=self.environment, capture_output=True, text=True,
            timeout=LOCK_REJECTION_TIMEOUT_SECONDS,
        )

        self.assertNotEqual(result.returncode, 0, "A second installer must fail promptly")
        self.assertEqual(self.rules.read_bytes(), original_rules, "Keep the active rules")
        self.assertEqual(self.state.read_bytes(), original_state, "Keep the checkpoint")

    def test_open_editor_save_after_install_survives_in_reported_backup(self) -> None:
        """Preserve changes written through an old handle without altering the new rules."""
        self.install()
        self.private.write_text("Use local tools.")

        # Simulate an editor that opened the old file and saved after the install finished.
        with self.rules.open("ab") as editor:
            result = subprocess.run(
                [sys.executable, "-B", str(self.checkout / "install.py")], cwd=self.home,
                env=self.environment, capture_output=True, text=True, check=True,
            )
            editor.write(b"Late edit")

        # Follow the recovery instructions a user would see and verify the live installation.
        prefix = "Previous rules saved at "
        paths = [Path(line.removeprefix(prefix)) for line in result.stdout.splitlines()
                 if line.startswith(prefix)]
        self.assertEqual(len(paths), 1, "Report one recovery path for the previous rules")
        backup = paths[0]
        self.assertIn(self.directory, backup.parents, "Keep the recovery file in the private directory")
        self.assertEqual(backup.read_bytes(), b"Check regressions.\nLate edit",
                         "The recovery file must retain the late save")
        self.assertEqual(self.rules.read_bytes(), b"Check regressions.\n\nUse local tools.",
                         "The old handle must not change the new rules")
        self.install("--check")

    def test_mixed_promotion_accepts_git_converted_line_endings(self) -> None:
        """Promote and commit public changes when Git checks out CRLF working files."""
        self.checkout_crlf_rules()
        self.verify_mixed_promotion()

    def checkout_crlf_rules(self) -> None:
        """Ask Git to produce a clean CRLF working copy of the committed LF rules."""
        # Force a fresh checkout so Git cannot reuse the original file.
        self.git("-C", str(self.checkout), "config", "core.autocrlf", "true")
        public = self.checkout / "AGENTS.md"
        public.unlink()
        self.git("-C", str(self.checkout), "checkout-index", "--force", "--index", "AGENTS.md")
        self.assertEqual(public.read_bytes(), b"Check regressions.\r\n", "Git must supply CRLF rules")

    def test_mixed_promotion_previews_both_sources_and_requires_explicit_approval(self) -> None:
        """Exercise both approval paths and commit the public changes with LF rules."""
        self.verify_mixed_promotion()

    def verify_mixed_promotion(self) -> None:
        """Only approved public edits enter the working tree, unstaged and without private data."""
        self.private.write_text("# Private\nUse local tools.\n")
        self.install()
        public = self.checkout / "AGENTS.md"
        edited = "Check browser regressions.\n\n# Private\nUse offline tools.\n"
        self.rules.write_text(edited)
        files = (public, self.private, self.rules, self.state)
        original = {path: path.read_bytes() for path in files}

        # Neither preview nor a generic confirmation authorizes a source change.
        preview = self.install("--promote", "--dry-run")
        self.assertIn("+Check browser regressions.", preview, "Show the proposed shared addition")
        self.assertIn("+Use offline tools.", preview, "Show the proposed private addition")
        self.assertEqual({path: path.read_bytes() for path in files}, original, "Preview must be read-only")
        self.install("--promote", answer="yes\n", succeeds=False)
        self.assertEqual({path: path.read_bytes() for path in files}, original, "Reject generic approval")

        # Inspect the actual Git state as well as each resulting file.
        self.install("--promote", answer="promote\n")
        status = subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=self.checkout, env=self.environment, text=True,
        )
        self.assertEqual(status, " M AGENTS.md\n", "Only unstaged public instructions belong in Git")
        self.assertEqual(public.read_text(), "Check browser regressions.\n", "Keep private edits outside Git")
        self.assertEqual(self.private.read_text(), "# Private\nUse offline tools.\n", "Save private changes")
        self.assertEqual(self.rules.read_text(), edited, "Preserve the active file exactly")

        # Record the new revision only after the user commits the public source.
        self.git("-C", str(self.checkout), "-c", "user.name=Tester",
                 "-c", "user.email=test@example.org", "commit", "-qm", "Check browsers", "--", "AGENTS.md")
        self.install("--promote", answer="promote\n")
        self.install("--check")

    def test_private_promotion_leaves_public_rules_unchanged_and_checkpoint_current(self) -> None:
        """Update preferences without changing the public LF source."""
        self.verify_private_promotion()

    def test_private_promotion_preserves_git_converted_line_endings(self) -> None:
        """Keep the public CRLF working file byte-for-byte intact when editing preferences."""
        self.checkout_crlf_rules()
        self.verify_private_promotion()

    def verify_private_promotion(self) -> None:
        """A private-only change can be checked immediately without a Git commit."""
        public = self.checkout / "AGENTS.md"
        original = public.read_bytes()
        self.private.write_text("# Private\nUse local tools.\n")
        self.install()
        self.rules.write_text("Check regressions.\n\n# Private\nUse offline tools.\n")

        self.install("--promote", answer="promote\n")

        self.assertEqual(public.read_bytes(), original, "A private edit must leave public bytes untouched")
        self.assertEqual(self.private.read_text(), "# Private\nUse offline tools.\n", "Save the preference")
        self.install("--check")

    def test_promotion_preserves_sources_when_ownership_or_baseline_is_uncertain(self) -> None:
        """Reject lost boundaries, concurrent preference changes and missing installation evidence."""
        self.private.write_text("# Private\nUse local tools.\n")
        self.install()
        public = self.checkout / "AGENTS.md"
        edited = "Check browser regressions.\n\n# Private\nUse offline tools.\n"

        # Restore each scenario from the same known sources and installation.
        checkpoint = self.state.read_bytes()
        scenarios = {
            "missing heading": edited.replace("# Private\n", ""),
            "changed heading": edited.replace("# Private", "# Personal"),
            "duplicate heading": edited + "\n# Private\n",
            "private line in public rules": edited.replace("\n\n", "\nUse local tools.\n\n"),
            "changed source": edited,
            "missing checkpoint": edited,
        }
        for scenario, active in scenarios.items():
            with self.subTest(scenario=scenario):
                self.rules.write_text(active)
                self.private.write_text("# Private\nUse local tools.\n")
                self.state.write_bytes(checkpoint)
                if scenario == "changed source":
                    self.private.write_text("# Private\nKeep this edit.\n")
                elif scenario == "missing checkpoint":
                    self.state.unlink()

                # Explicit approval cannot authorize changes with uncertain ownership.
                files = (public, self.private, self.rules, self.state)
                before = {path: path.read_bytes() for path in files if path.exists()}
                self.install("--promote", answer="promote\n", succeeds=False)

                after = {path: path.read_bytes() for path in files if path.exists()}
                self.assertEqual(after, before, "A refused promotion must preserve all files")

    def test_check_rejects_damaged_private_snapshot_with_unchanged_sources(self) -> None:
        """A matching installed file cannot hide a corrupted recovery snapshot."""
        self.private.write_text("# Private\nUse local tools.\n")
        self.install()

        # Damage only the snapshot. Every stored file hash still matches.
        state = json.loads(self.state.read_bytes())
        state["private_snapshot"] = "!invalid base64!"
        damaged = json.dumps(state).encode()
        self.state.write_bytes(damaged)

        self.install("--check", succeeds=False)
        self.assertEqual(self.state.read_bytes(), damaged, "Check must preserve evidence of damage")

    def test_promotion_rejects_terminal_controls_before_displaying_public_edits(self) -> None:
        """Refuse text that can erase or overwrite the approval preview even with approval supplied."""
        self.install()
        public = self.checkout / "AGENTS.md"
        original = public.read_bytes()

        # Capture raw bytes because text-mode output normalizes carriage returns.
        for control in (b"\x1b[2J", b"\r"):
            with self.subTest(control=control):
                public.write_bytes(original)
                self.rules.write_bytes(original + b"New rule" + control + b"masked text\n")
                result = subprocess.run(
                    [sys.executable, "-B", str(self.checkout / "install.py"), "--promote"],
                    cwd=self.home, env=self.environment, capture_output=True, input=b"promote\n",
                )

                self.assertNotEqual(result.returncode, 0, "Refuse an obscured public diff")
                self.assertNotIn(control, result.stdout + result.stderr, "Never render the control bytes")
                self.assertEqual(public.read_bytes(), original, "Leave public instructions unchanged")
