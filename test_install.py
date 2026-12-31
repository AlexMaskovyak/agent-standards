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
        """Commit a synthetic named skill with the supplied UTF-8 instructions and return its checkout path."""
        # Keep the fixture in the public source rather than installing a separate provider copy.
        source = self.upstream / "skills" / name / "SKILL.md"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(contents)
        self.git("-C", str(self.upstream), "add", "skills")
        self.publish("Check regressions.\n")
        return self.checkout / "skills" / name

    def skillshare(self, *arguments: str) -> str:
        """Run a noninteractive global Skillshare command in the disposable home and return stdout."""
        # Exercise the installed dependency, not a test double or the machine's global configuration.
        result = subprocess.run(
            ["skillshare", *arguments, "-g"],
            cwd=self.home, env=self.environment, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, f"{arguments}: {result.stdout}{result.stderr}")
        return result.stdout

    def connect_skill_providers(self) -> list[Path]:
        """Connect all supported provider rules and return their distinct expected skill roots."""
        # Use live shared rules so failures are attributable to skill distribution.
        codex = self.home / ".codex" / "AGENTS.md"
        claude = self.home / ".claude" / "CLAUDE.md"
        t3_codex = self.home / ".t3" / "codex-shared" / "AGENTS.md"
        profiles = self.home / ".t3" / "userdata" / "providers" / "antigravity"
        configurations = [profiles / name / "config" for name in ("one", "two")]
        links = [codex, t3_codex, *(config / "GEMINI.md" for config in configurations)]
        for link in links:
            link.parent.mkdir(parents=True)
            link.symlink_to(self.rules)
        claude.parent.mkdir()
        claude.write_text("@../.agents/AGENTS.md\n")

        # Model T3's alias of native Antigravity's folder before that target exists.
        native = self.home / ".gemini" / "config" / "skills"
        (configurations[0] / "skills").symlink_to(native, target_is_directory=True)
        return [self.directory / "skills", claude.parent / "skills", native,
                *(config / "skills" for config in configurations)]

    def test_skill_install_connects_supported_roots_and_preserves_other_skills(self) -> None:
        """First installation must expose one canonical skill through each supported provider path."""
        source = self.publish_skill("frontend-testing", "Test visible regressions.\n")
        self.git("-C", str(self.checkout), "pull", "--ff-only", "origin", "main")
        roots = self.connect_skill_providers()
        unrelated = roots[0] / "local-helper" / "SKILL.md"
        unrelated.parent.mkdir(parents=True)
        unrelated.write_text("My local helper.\n")

        # Install and check before reading through each provider's discovery path.
        self.install()
        self.install("--check")

        # The shared configuration must also expose the canonical source to direct Skillshare users.
        status = json.loads(self.skillshare("status", "--json"))
        self.assertEqual(Path(status["source"]["path"]).resolve(), source.parent,
                         "Use the repository's skills directory as the native Skillshare source")
        target_paths = {Path(target["path"]).resolve() for target in status["targets"]}
        self.assertEqual(target_paths, {root.resolve() for root in roots},
                         "Register each distinct provider discovery directory with Skillshare")

        # Every provider must read the same live source, while unrelated skills stay unmanaged.
        for root in roots:
            installed = root / source.name
            self.assertTrue(installed.is_symlink(), f"Publish a skill directory link under {root}")
            self.assertEqual(os.readlink(installed), str(source), f"{root} must link to canonical source")
            self.assertEqual((installed / "SKILL.md").read_bytes(), b"Test visible regressions.\n",
                             f"{root} must discover the canonical skill instructions")
        self.assertEqual(unrelated.read_text(), "My local helper.\n", "Preserve unrelated skill content")
        self.assertFalse(unrelated.parent.is_symlink(), "Do not replace unrelated skill directories")

    def test_skill_check_is_read_only_and_update_repairs_missing_links_and_new_profiles(self) -> None:
        """An unchanged revision must still converge missing and newly discovered provider links."""
        source = self.publish_skill("frontend-testing", "Test visible regressions.\n")
        self.connect_skill_providers()
        self.install("--update")
        checkpoint = self.state.read_bytes()
        config = self.home / ".config" / "skillshare" / "config.yaml"
        original_config = config.read_bytes()
        missing = self.directory / "skills" / source.name
        self.assertTrue(missing.is_symlink(), "Initial update must create the skill connection")
        missing.unlink()
        profile = self.home / ".t3" / "userdata" / "providers" / "antigravity" / "new" / "config"
        profile.mkdir(parents=True)
        (profile / "GEMINI.md").symlink_to(self.rules)
        new_root = profile / "skills"

        # Report missing connections without mutating new or existing provider configuration.
        self.install("--check", succeeds=False)
        self.assertFalse(missing.is_symlink(), "Read-only check must leave missing link absent")
        self.assertFalse(new_root.exists(), "Read-only check must not create a new provider root")
        self.assertEqual(self.state.read_bytes(), checkpoint, "Check must preserve the AGENTS checkpoint")
        self.assertEqual(config.read_bytes(), original_config, "Check must not update Skillshare targets")

        # The scheduled no-op update must repair links without republishing unchanged rules.
        self.install("--update")
        operations = self.home / ".local" / "state" / "skillshare" / "logs" / "operations.log"
        original_log = operations.read_bytes()

        # A healthy check must also leave the CLI's operation history in place.
        self.install("--check")
        self.assertEqual(operations.read_bytes(), original_log, "Do not append or change operation history")

        # A legacy log location must not be migrated even if the normal state directory is absent.
        legacy_logs = config.parent / "logs"
        operations.parent.rename(legacy_logs)
        legacy_log = legacy_logs / operations.name
        self.install("--check")
        self.assertFalse(operations.parent.exists(), "Do not create or migrate the state logs directory")
        self.assertTrue(legacy_log.is_file(), "Do not relocate legacy logs during a read-only check")
        self.assertEqual(legacy_log.read_bytes(), original_log, "Preserve legacy operation history")
        for link in (missing, new_root / source.name):
            self.assertTrue(link.is_symlink(), f"Update must create missing connection {link}")
            self.assertEqual(link.resolve(strict=True), source.resolve(strict=True),
                             f"Connect {link} to the live committed skill")
        self.assertEqual(self.state.read_bytes(), checkpoint, "Skill repair must not republish current rules")

    def test_skillshare_configuration_override_is_used_for_check_and_update(self) -> None:
        """An existing configuration at either CLI override path must remain the active configuration."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        default_config = self.home / ".config" / "skillshare" / "config.yaml"
        custom_config = self.home / "custom-config" / "config.yaml"
        custom_config.parent.mkdir()
        default_config.rename(custom_config)
        original_config = custom_config.read_bytes()
        installed = self.directory / "skills" / source.name
        relative_override = os.path.relpath(custom_config, self.checkout)

        # Both forms must identify the existing configuration, not reinitialize the default location.
        for override in (str(custom_config), relative_override):
            with self.subTest(override=override):
                self.environment["SKILLSHARE_CONFIG"] = override
                self.install("--check")
                installed.unlink()
                self.install("--check", succeeds=False)
                self.install("--update")
                self.install("--check")

                # Scheduled repair must preserve native settings and use the same canonical source.
                self.assertEqual(installed.resolve(strict=True), source, "Repair through the override configuration")
                self.assertEqual(custom_config.read_bytes(), original_config, "Preserve existing configured targets")
                self.assertFalse(default_config.exists(), "Never initialize an unused default configuration")

    def test_skill_relative_target_cannot_bypass_checkout_write_protection(self) -> None:
        """Skillshare resolves configured target paths from the checkout, not the caller's directory."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        config = self.home / ".config" / "skillshare" / "config.yaml"
        existing_home_directory = self.home / "some-custom"
        existing_home_directory.mkdir()
        private_file = existing_home_directory / "local.txt"
        private_file.write_text("Local content.\n")
        unsafe_checkout_target = self.checkout / existing_home_directory.name
        shared_root = self.directory / "skills"

        # The relative target appears safe from the caller's home, but native sync runs in the checkout.
        config.write_text(f"sources:\n  skills: {source.parent}\nmode: merge\ntargets:\n"
                          f"  universal:\n    skills:\n      path: {shared_root}\n      mode: merge\n"
                          f"  custom:\n    skills:\n      path: {existing_home_directory.name}\n      mode: merge\n")
        original_config = config.read_bytes()
        self.assertFalse(unsafe_checkout_target.exists(), "The checkout must start without the unsafe target")

        # Reject the unsafe path before either operation can create files in either directory.
        for option in ("--check", "--update"):
            with self.subTest(option=option):
                self.install(option, succeeds=False)
                self.assertFalse(unsafe_checkout_target.exists(), "Do not create a target inside the checkout")
                self.assertEqual(config.read_bytes(), original_config, "Preserve the rejected configuration")
                self.assertEqual(list(existing_home_directory.iterdir()), [private_file],
                                 "Never synchronize into the caller-relative directory")
                self.assertEqual(private_file.read_text(), "Local content.\n", "Preserve local content")
                self.assertEqual((shared_root / source.name).resolve(strict=True), source,
                                 "Preserve the existing canonical skill connection")

    def test_skill_relative_source_and_safe_targets_use_checkout_working_directory(self) -> None:
        """Checkout-relative configuration paths must work when their resolved targets are safe."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        config = self.home / ".config" / "skillshare" / "config.yaml"
        shared_root = self.directory / "skills"
        custom_root = self.home / "custom-target"
        custom_root.mkdir()
        relative_source = os.path.relpath(source.parent, self.checkout)
        relative_shared = os.path.relpath(shared_root, self.checkout)
        relative_custom = os.path.relpath(custom_root, self.checkout)

        # Use native Skillshare's checkout-relative source and target configuration paths.
        config.write_text(f"sources:\n  skills: {relative_source}\nmode: merge\ntargets:\n"
                          f"  universal:\n    skills:\n      path: {relative_shared}\n      mode: merge\n"
                          f"  custom:\n    skills:\n      path: {relative_custom}\n      mode: copy\n")
        original_config = config.read_bytes()

        # An existing safe user target should receive the canonical skill without path rewrites.
        self.install("--check", succeeds=False)
        self.install("--update")
        self.install("--check")
        self.assertEqual(config.read_bytes(), original_config, "Preserve relative configured paths")
        self.assertEqual((shared_root / source.name).resolve(strict=True), source,
                         "Continue using the canonical shared provider's link")
        self.assertEqual((custom_root / source.name / "SKILL.md").read_text(), "Canonical behavior.\n",
                         "The native copy target must receive the skill at the checkout-relative path")

    def test_skill_operations_preserve_legacy_foreign_configuration_and_registry(self) -> None:
        """Reject a foreign source without migrating its legacy configuration or registry in place."""
        self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        config = self.home / ".config" / "skillshare" / "config.yaml"
        foreign_source = self.home / "foreign" / "skills"
        foreign_skill = foreign_source / "foreign-helper" / "SKILL.md"
        foreign_skill.parent.mkdir(parents=True)
        foreign_skill.write_text("Foreign behavior.\n")
        target = self.home / "other-target"
        target.mkdir()

        # Simulate an older configuration with flat target fields and a separate legacy registry.
        config.write_text(f"source: {foreign_source}\nmode: merge\ntargets:\n"
                          f"  foreign-target:\n    path: {target}\n    mode: merge\n")
        registry = config.with_name("registry.yaml")
        registry.write_text("skills:\n  - name: foreign-helper\n    source: foreign/example\n")
        original_config = config.read_bytes()
        original_registry = registry.read_bytes()

        # Reject a mismatched source before either operation can migrate or synchronize its configuration.
        for option in ("--check", "--update"):
            with self.subTest(option=option):
                self.install(option, succeeds=False)
                self.assertEqual(config.read_bytes(), original_config, "Never migrate foreign target settings")
                self.assertTrue(registry.is_file(), "Never relocate a foreign legacy registry")
                self.assertEqual(registry.read_bytes(), original_registry, "Preserve foreign registry bytes")
                self.assertFalse((foreign_source / registry.name).exists(), "Never write into the foreign source")
                self.assertFalse((target / foreign_skill.parent.name).exists(), "Never synchronize foreign targets")

    def test_skill_update_preserves_legacy_registry_outside_canonical_checkout(self) -> None:
        """Adding a new provider must not move Skillshare's local registry into the public repository."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        config = self.home / ".config" / "skillshare" / "config.yaml"
        registry = config.with_name("registry.yaml")
        registry.write_text("skills:\n  - name: frontend-testing\n    source: local/synthetic-helper\n")
        original_registry = registry.read_bytes()
        claude = self.home / ".claude" / "CLAUDE.md"
        claude.parent.mkdir()
        claude.write_text("@../.agents/AGENTS.md\n")
        installed = claude.parent / "skills" / source.name

        # Reconcile a missing target through native configuration and sync operations.
        self.install("--update")
        self.assertFalse((self.checkout / registry.name).exists(), "Never migrate a registry into the checkout")
        self.assertTrue(registry.is_file(), "Keep the local registry outside the public repository")
        self.assertEqual(registry.read_bytes(), original_registry, "Preserve locally recorded registry metadata")
        self.assertEqual(installed.resolve(strict=True), source, "Publish the skill to the newly detected provider")

        # A second verification must see a clean canonical checkout and the newly connected provider.
        self.install("--check")
        status = subprocess.check_output(["git", "status", "--porcelain"], cwd=self.checkout,
                                         env=self.environment)
        self.assertEqual(status, b"", "Native synchronization must leave the public checkout clean")
        self.assertEqual(registry.read_bytes(), original_registry, "Checking must preserve local metadata")

    def test_skill_update_migrates_embedded_registry_metadata_only_to_local_configuration(self) -> None:
        """Legacy metadata embedded in configuration must remain local during native synchronization."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        config = self.home / ".config" / "skillshare" / "config.yaml"
        metadata_source = "local/synthetic-helper"
        with config.open("a") as settings:
            settings.write(f"\nskills:\n  - name: {source.name}\n    source: {metadata_source}\n")
        registry = config.with_name("registry.yaml")

        # Native migration may reorganize the local configuration but must not publish old metadata.
        self.install("--update")
        self.assertFalse((self.checkout / registry.name).exists(), "Never write migrated metadata to the checkout")
        self.assertTrue(registry.is_file(), "Preserve embedded metadata in the local registry")
        migrated = registry.read_text()
        self.assertIn(f"name: {source.name}", migrated, "Preserve the legacy skill name")
        self.assertIn(f"source: {metadata_source}", migrated, "Preserve the legacy recorded skill source")
        self.assertNotIn(f"source: {metadata_source}", config.read_text(), "Native migration should remove embedded metadata")
        self.install("--check")
        self.assertEqual(registry.read_text(), migrated, "Read-only checking must preserve migrated metadata")

    def test_skill_removed_profile_is_not_recreated_by_scheduled_updates(self) -> None:
        """Retire the installer-registered native target when a T3 profile is removed."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        roots = self.connect_skill_providers()
        self.install("--update")
        removed_root = roots[-1]
        profile = removed_root.parents[1]
        self.assertEqual((removed_root / source.name).resolve(strict=True), source,
                         "The profile must start with an independently registered skill destination")
        config = self.home / ".config" / "skillshare" / "config.yaml"
        original_config = config.read_bytes()
        original_targets = json.loads(self.skillshare("target", "list", "--json"))["targets"]
        original_paths = {Path(target["path"]).resolve() for target in original_targets}
        self.assertIn(removed_root, original_paths, "The native target for this profile must exist")

        # Removing the profile must be reported without repair or configuration writes during a check.
        shutil.rmtree(profile)
        self.install("--check", succeeds=False)
        self.assertFalse(profile.exists(), "The read-only check must not recreate a removed profile")
        self.assertEqual(config.read_bytes(), original_config, "Checking must not remove native targets")

        # A scheduled update should retire only the absent profile and leave it absent.
        self.install("--update")
        self.install("--check")
        targets = json.loads(self.skillshare("target", "list", "--json"))["targets"]
        remaining_paths = {Path(target["path"]).resolve() for target in targets}
        self.assertEqual(remaining_paths, original_paths - {removed_root},
                         "Remove only the retired native target from Skillshare")
        self.assertFalse(profile.exists(), "Never recreate a removed profile during synchronization")
        for root in roots[:-1]:
            self.assertEqual((root / source.name).resolve(strict=True), source,
                             f"Preserve the other active provider skill at {root}")

    def test_skill_missing_user_named_profile_target_is_preserved_without_recreation(self) -> None:
        """Require explicit reconciliation of a user-named target after its T3 profile is removed."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.git("-C", str(self.checkout), "pull", "--ff-only", "origin", "main")
        roots = self.connect_skill_providers()
        removed_root = roots[-1]
        removed_root.mkdir()
        profile = removed_root.parents[1]
        target_name = "my-custom-profile"

        # Register an active provider using a user-selected Skillshare target name.
        self.skillshare("init", "--source", str(source.parent), "--no-copy", "--no-git",
                        "--no-skill", "--no-targets", "--mode", "merge")
        self.skillshare("target", "add", target_name, str(removed_root))
        self.install("--update")
        self.install("--check")
        self.assertEqual((removed_root / source.name).resolve(strict=True), source,
                         "An active custom-named provider must receive the canonical skill")
        config = self.home / ".config" / "skillshare" / "config.yaml"
        original_config = config.read_bytes()

        # The user owns this configured target; a deleted profile must not be recreated or deregistered.
        shutil.rmtree(profile)
        for option in ("--check", "--update"):
            with self.subTest(option=option):
                self.install(option, succeeds=False)
                self.assertFalse(profile.exists(), "Never recreate a deleted user-named profile")
                self.assertEqual(config.read_bytes(), original_config, "Preserve user-owned target settings")
                for root in roots[:-1]:
                    self.assertEqual((root / source.name).resolve(strict=True), source,
                                     f"Preserve the other active provider skill at {root}")

        # The unresolved user registration must remain available for explicit reconciliation.
        targets = json.loads(self.skillshare("target", "list", "--json"))["targets"]
        configured_paths = {target["name"]: Path(target["path"]).resolve() for target in targets}
        self.assertEqual(configured_paths.get(target_name), removed_root,
                         "Keep the custom registration for the user to review")

    def test_skill_dangling_profile_symlink_is_retired_without_recreating_destination(self) -> None:
        """A deleted destination behind an existing T3 profile alias is no longer an active provider."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        profiles = self.home / ".t3" / "userdata" / "providers" / "antigravity"
        profile_alias = profiles / "aliased-provider"
        profiles.mkdir(parents=True)
        destination = self.home / "isolated-provider"
        config = destination / "config"
        config.mkdir(parents=True)
        (config / "GEMINI.md").symlink_to(self.rules)
        profile_alias.symlink_to(destination, target_is_directory=True)
        removed_root = config / "skills"
        self.install("--update")
        self.assertEqual((removed_root / source.name).resolve(strict=True), source,
                         "A live profile symlink must expose the canonical skill")

        # Keep the alias but simulate removal of its physical provider directory.
        shutil.rmtree(destination)
        self.install("--check", succeeds=False)
        self.assertFalse(destination.exists(), "Read-only checking must leave the deleted destination absent")

        # The next scheduled update must retire the target rather than recreate the missing profile.
        self.install("--update")
        self.install("--check")
        targets = json.loads(self.skillshare("target", "list", "--json"))["targets"]
        remaining_paths = {Path(target["path"]).resolve() for target in targets}
        self.assertNotIn(removed_root, remaining_paths, "Retire the deleted provider's native target")
        self.assertFalse(destination.exists(), "Never recreate the deleted profile's physical directory")
        self.assertTrue(profile_alias.is_symlink(), "Preserve the user's existing alias")
        self.assertEqual((self.directory / "skills" / source.name).resolve(strict=True), source,
                         "Preserve the shared provider's canonical skill")

    def test_skill_updates_propagate_and_removed_owned_links_are_pruned(self) -> None:
        """Upstream content and removal must reach providers without touching unrelated links."""
        source = self.publish_skill("frontend-testing", "Original behavior.\n")
        roots = self.connect_skill_providers()
        self.install("--update")
        unrelated = roots[0] / "external-helper"
        self.assertTrue(unrelated.parent.is_dir(), "Initial update must create the shared discovery root")
        unrelated.symlink_to(self.home / "missing-external-helper", target_is_directory=True)

        # Change the committed content and observe each live symlink after a real fast-forward.
        self.publish_skill(source.name, "Updated behavior.\n")
        self.install("--update")
        for root in roots:
            self.assertEqual((root / source.name / "SKILL.md").read_text(), "Updated behavior.\n",
                             f"Updated canonical bytes must reach {root}")

        # Keep the source nonempty so Skillshare can distinguish removal from a disconnected source.
        survivor = self.publish_skill("surviving-helper", "Keep this canonical skill.\n")
        self.git("-C", str(self.upstream), "rm", "-r", f"skills/{source.name}")
        self.publish("Check regressions.\n")
        self.install("--update")
        self.install("--check")
        for root in roots:
            self.assertFalse((root / source.name).is_symlink(), f"Prune stale owned link in {root}")
            self.assertEqual((root / survivor.name).resolve(strict=True), survivor,
                             f"Publish the surviving skill to {root}")
        self.assertTrue(unrelated.is_symlink(), "Preserve unrelated broken links")

    def test_skill_last_removal_does_not_force_pruning(self) -> None:
        """An empty source must not trigger destructive synchronization of the last published link."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        installed = self.directory / "skills" / source.name
        unrelated = self.directory / "skills" / "local-helper" / "SKILL.md"
        unrelated.parent.mkdir()
        unrelated.write_text("Unmanaged local instructions.\n")

        # Skillshare deliberately holds managed links when the source is empty.
        self.git("-C", str(self.upstream), "rm", "-r", f"skills/{source.name}")
        self.publish("Check regressions.\n")
        self.install("--update", succeeds=False)
        self.install("--check", succeeds=False)

        # Require explicit reconciliation instead of forcing the native safety guard off.
        self.assertTrue(installed.is_symlink(), "Preserve the last managed link for explicit reconciliation")
        self.assertEqual(unrelated.read_text(), "Unmanaged local instructions.\n", "Preserve other skills")

    def test_skill_same_name_conflicts_survive_failed_install_and_update(self) -> None:
        """Existing unrelated content must not be silently replaced by managed skill links."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.git("-C", str(self.checkout), "pull", "--ff-only", "origin", "main")
        roots = self.connect_skill_providers()
        local_skill = roots[0] / source.name / "SKILL.md"
        local_skill.parent.mkdir(parents=True)
        local_skill.write_text("Private existing behavior.\n")
        other = self.home / "other-skill"
        other.mkdir()
        wrong_link = roots[1] / source.name
        wrong_link.parent.mkdir()
        wrong_link.symlink_to(other, target_is_directory=True)

        # Reject the conflict through both installation modes and the read-only verification.
        for options in ((), ("--update",), ("--check",)):
            self.install(*options, succeeds=False)
            self.assertEqual(local_skill.read_text(), "Private existing behavior.\n",
                             "Never overwrite existing skill content")
            self.assertFalse(local_skill.parent.is_symlink(), "Do not replace the existing directory")
            self.assertTrue(wrong_link.is_symlink(), "Preserve wrong-target user link")
            self.assertEqual(os.readlink(wrong_link), str(other), "Do not retarget an unrelated link")

    def test_skill_dirty_and_ignored_source_files_block_installation(self) -> None:
        """A generated or private file in the public skill source must not pass verification."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        installed = self.directory / "skills" / source.name
        checkpoint = self.state.read_bytes()
        extra = source / "generated-private.txt"
        extra.write_text("Do not distribute.\n")

        # Both visible and ignored local files can change a linked skill's effective content.
        self.install("--check", succeeds=False)
        with (self.checkout / ".git" / "info" / "exclude").open("a") as excludes:
            excludes.write("\n/skills/frontend-testing/generated-private.txt\n")
        self.install("--check", succeeds=False)
        self.install("--update", succeeds=False)

        # Refusing the dirty source must preserve the file and previous published state.
        self.assertEqual(extra.read_text(), "Do not distribute.\n", "Never discard local work")
        self.assertTrue(installed.is_symlink(), "Do not remove a published connection on validation failure")
        self.assertEqual(self.state.read_bytes(), checkpoint, "Do not rewrite current rules on source failure")

    def test_skill_update_refuses_to_overwrite_an_ignored_local_file(self) -> None:
        """Upstream tracked additions must not overwrite ignored local files during a fast-forward."""
        # Install a canonical skill before creating a local file hidden from ordinary Git status.
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        extra = source / "generated-private.txt"
        extra.write_text("Private local instructions.\n")
        with (self.checkout / ".git" / "info" / "exclude").open("a") as excludes:
            excludes.write("\n/skills/frontend-testing/generated-private.txt\n")
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.checkout,
                                           env=self.environment)
        original_state = self.state.read_bytes()
        original_rules = self.rules.read_bytes()

        # The upstream addition collides with the ignored file during the next scheduled update.
        remote_extra = self.upstream / extra.relative_to(self.checkout)
        remote_extra.write_text("Different shared content.\n")
        self.git("-C", str(self.upstream), "add", str(remote_extra))
        self.publish("New shared rules.\n")
        self.install("--update", succeeds=False)

        # Fail the update before changing the ignored file, checkout revision or installed rules.
        current = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.checkout,
                                          env=self.environment)
        self.assertEqual(extra.read_text(), "Private local instructions.\n", "Preserve the ignored local file")
        self.assertEqual(current, revision, "Do not advance HEAD past an ignored-file collision")
        self.assertEqual(self.state.read_bytes(), original_state, "Do not publish a new checkpoint")
        self.assertEqual(self.rules.read_bytes(), original_rules, "Do not overwrite the installed instructions")

    def test_update_refuses_to_overwrite_an_ignored_file_outside_skills(self) -> None:
        """The Git update itself must protect ignored files outside the checked skill inventory."""
        self.install()
        private_file = self.checkout / "local-settings.txt"
        private_file.write_text("Private local settings.\n")
        with (self.checkout / ".git" / "info" / "exclude").open("a") as excludes:
            excludes.write("\n/local-settings.txt\n")
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.checkout,
                                           env=self.environment)
        original_state = self.state.read_bytes()
        original_rules = self.rules.read_bytes()

        # Cause a collision outside the skills tree so only Git's overwrite protection can reject it.
        remote_file = self.upstream / private_file.name
        remote_file.write_text("Different shared settings.\n")
        self.git("-C", str(self.upstream), "add", str(remote_file))
        self.publish("New shared rules.\n")
        self.install("--update", succeeds=False)

        # The failed fast-forward may fetch but cannot replace private settings or installed rules.
        current = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.checkout,
                                          env=self.environment)
        self.assertEqual(private_file.read_text(), "Private local settings.\n", "Preserve the ignored local file")
        self.assertEqual(current, revision, "Do not advance HEAD past an ignored-file collision")
        self.assertEqual(self.state.read_bytes(), original_state, "Do not publish a new checkpoint")
        self.assertEqual(self.rules.read_bytes(), original_rules, "Do not overwrite the installed instructions")

    def test_skill_provider_routing_cannot_hide_a_missing_global_skill(self) -> None:
        """A canonical skill must reach every supported provider, even when native routing says it is synced."""
        # Skillshare supports provider-specific metadata, but this repository publishes global skills.
        content = (
            "---\nname: frontend-testing\ndescription: Test visible regressions.\n"
            "metadata:\n  targets:\n    - claude\n---\nCanonical behavior.\n"
        )
        source = self.publish_skill("frontend-testing", content)
        claude = self.home / ".claude" / "CLAUDE.md"
        claude.parent.mkdir()
        claude.write_text("@../.agents/AGENTS.md\n")

        # A same-name local copy can fool a presence check but does not establish native delivery.
        local = self.directory / "skills" / source.name / "SKILL.md"
        local.parent.mkdir(parents=True)
        local.write_text(content)

        # Native sync honors the restriction; both installer modes must identify the missing global skill.
        self.install("--update", succeeds=False)
        self.install("--check", succeeds=False)

        # Verify the successful native delivery and the missing connection that must not be attested.
        claude_skill = claude.parent / "skills" / source.name
        self.assertEqual(claude_skill.resolve(strict=True), source, "Native routing delivers the Claude skill")
        self.assertFalse(local.parent.is_symlink(), "Preserve the same-name unmanaged universal skill")
        self.assertEqual(local.read_text(), content, "Do not overwrite the universal skill with a routed skill")

    def test_skill_registered_project_prevents_unattended_synchronization(self) -> None:
        """Global sync must not write registered project directories outside this installer's scope."""
        # Register a separate checkout using the canonical source; a normal global sync would write to it.
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.git("-C", str(self.checkout), "pull", "--ff-only", "origin", "main")
        self.skillshare("init", "--source", str(source.parent), "--no-copy", "--no-git",
                        "--no-skill", "--no-targets")
        project = self.home / "independent-project"
        self.git("init", "-q", "-b", "main", str(project))
        self.skillshare("project", "add", str(project), "--target", "claude")
        config = self.home / ".config" / "skillshare" / "config.yaml"
        original_config = config.read_bytes()
        original_projects = json.loads(self.skillshare("project", "list", "--json"))
        original_targets = json.loads(self.skillshare("target", "list", "--json"))
        original_excludes = (project / ".git" / "info" / "exclude").read_bytes()

        # Refuse both reconciliation and verification without registering provider targets.
        self.install("--update", succeeds=False)
        self.install("--check", succeeds=False)

        # Neither project configuration nor native target ownership may be changed by the failed commands.
        self.assertEqual(config.read_bytes(), original_config, "Preserve existing Skillshare configuration")
        self.assertEqual(json.loads(self.skillshare("project", "list", "--json")), original_projects,
                         "Do not alter registered projects")
        self.assertEqual(json.loads(self.skillshare("target", "list", "--json")), original_targets,
                         "Do not register global provider targets before rejecting project synchronization")
        self.assertFalse((project / ".claude").exists(), "Never write skills into the registered project")
        self.assertEqual((project / ".git" / "info" / "exclude").read_bytes(), original_excludes,
                         "Never alter the independent project's Git excludes")
        self.assertFalse((self.directory / "skills" / source.name).is_symlink(),
                         "Do not distribute anything through an incompatible configuration")

    def test_skill_existing_foreign_configuration_is_preserved(self) -> None:
        """Do not replace or synchronize an existing Skillshare configuration with another source."""
        # Initialize an independently managed Skillshare setup outside the canonical checkout.
        foreign = self.home / "other" / "skills"
        foreign_skill = foreign / "foreign-helper" / "SKILL.md"
        foreign_skill.parent.mkdir(parents=True)
        foreign_skill.write_text("Foreign instructions.\n")
        foreign_target = self.home / "foreign-target"
        foreign_target.mkdir()
        self.skillshare("init", "--source", str(foreign), "--no-copy", "--no-git",
                        "--no-skill", "--no-targets")
        self.skillshare("target", "add", "foreign-target", str(foreign_target))
        config = self.home / ".config" / "skillshare" / "config.yaml"
        original_config = config.read_bytes()

        # A different existing source needs explicit adoption, not automatic replacement.
        canonical = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update", succeeds=False)
        self.install("--check", succeeds=False)

        # Leave the foreign setup untouched, and do not claim distribution from the canonical source.
        self.assertEqual(config.read_bytes(), original_config, "Preserve the existing Skillshare configuration")
        self.assertEqual(foreign_skill.read_text(), "Foreign instructions.\n", "Preserve the foreign skill")
        self.assertFalse((foreign_target / foreign_skill.parent.name).exists(),
                         "Do not synchronize unrelated Skillshare targets")
        self.assertFalse((self.directory / "skills" / canonical.name).is_symlink(),
                         "Do not bypass the incompatible source configuration")

    def test_skill_missing_dependency_reports_failure_without_distributing(self) -> None:
        """Report the missing manager without implicitly installing an executable or publishing links."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.git("-C", str(self.checkout), "pull", "--ff-only", "origin", "main")

        # Give the installer its Git dependency but keep Skillshare off this command's PATH.
        git_binary = shutil.which("git")
        self.assertIsNotNone(git_binary, "Git is required to exercise the installer")
        binaries = self.home / "git-only-bin"
        binaries.mkdir()
        (binaries / "git").symlink_to(git_binary)
        self.environment["PATH"] = str(binaries)
        output = self.install(succeeds=False)

        # Fail with a dependency diagnostic, not an untracked or silently distributed skill.
        self.assertIn("install Skillshare", output, "Explain how to install the missing dependency")
        self.assertFalse((self.home / ".config" / "skillshare" / "config.yaml").exists(),
                         "Do not fabricate Skillshare configuration without its executable")
        self.assertFalse((self.directory / "skills" / source.name).is_symlink(),
                         "Do not bypass the missing dependency with custom link creation")

    def test_skill_recovery_preview_is_read_only_and_approved_recovery_installs_links(self) -> None:
        """Recovery must not publish skills during preview but must repair links after approval."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.git("-C", str(self.checkout), "pull", "--ff-only", "origin", "main")
        roots = self.connect_skill_providers()
        self.rules.write_text("Legacy untracked rules.\n")

        # Recovery preview must not write a checkpoint, rules, or skill connections.
        self.install("--recover", "--dry-run")
        self.assertEqual(self.rules.read_text(), "Legacy untracked rules.\n", "Preview must preserve legacy rules")
        self.assertFalse(self.state.exists(), "Preview must not create a checkpoint")
        for root in roots:
            self.assertFalse((root / source.name).is_symlink(), f"Preview must not create a skill link in {root}")

        # Explicit approval rebuilds the canonical rules and publishes each missing managed skill.
        self.install("--recover", answer="recover\n")
        self.install("--check")
        self.assertEqual(self.rules.read_text(), "Check regressions.\n", "Recovery must publish canonical rules")
        self.assertTrue(self.state.is_file(), "Recovery must create the install checkpoint")
        for root in roots:
            installed = root / source.name
            self.assertTrue(installed.is_symlink(), f"Approved recovery must connect {root}")
            self.assertEqual(os.readlink(installed), str(source), f"Recovery must connect {root} to canonical source")

    def test_skill_operations_require_main_before_publishing_or_verifying(self) -> None:
        """Clean feature branches and detached HEAD must not publish or attest managed skills."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        installed = self.directory / "skills" / source.name
        original_rules = self.rules.read_bytes()
        original_state = self.state.read_bytes()

        # Use the same revision on non-main branches so checkpoint checks cannot mask the branch guard.
        for switch_args in (("-c", "feature"), ("--detach", "main")):
            with self.subTest(switch_args=switch_args):
                self.git("-C", str(self.checkout), "switch", *switch_args)
                try:
                    # Read-only previews must remain available before returning to main.
                    self.install("--recover", "--dry-run")
                    self.install("--promote", "--dry-run")
                    self.assertEqual(self.state.read_bytes(), original_state, "Previews must preserve the checkpoint")

                    self.install("--check", succeeds=False)
                    self.assertTrue(installed.is_symlink(), "Checking must leave the existing connection intact")
                    installed.unlink()
                    for options in ((), ("--update",), ("--recover",)):
                        self.install(*options, succeeds=False, answer="recover\n")
                        self.assertFalse(installed.is_symlink(), "A non-main checkout must not publish links")
                        self.assertEqual(self.rules.read_bytes(), original_rules, "Preserve installed rules")
                        self.assertEqual(self.state.read_bytes(), original_state, "Preserve the checkpoint")
                finally:
                    self.git("-C", str(self.checkout), "switch", "main")

                # The normal updater must recover once the installation checkout is back on main.
                self.install("--update")
                self.install("--check")
                self.assertEqual(installed.resolve(strict=True), source, "Reconnect the canonical skill on main")

    def test_skill_check_rejects_assume_unchanged_source_edits(self) -> None:
        """Verify the actual linked skill bytes even when Git status conceals tracked edits."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.install("--update")
        checkpoint = self.state.read_bytes()
        instructions = source / "SKILL.md"
        relative = instructions.relative_to(self.checkout)
        self.git("-C", str(self.checkout), "update-index", "--assume-unchanged", str(relative))
        instructions.write_text("Uncommitted behavior.\n")
        status = subprocess.check_output(["git", "status", "--porcelain"], cwd=self.checkout,
                                         env=self.environment)

        # Prove Git's ordinary cleanliness check cannot identify this fixture's modification.
        self.assertEqual(status, b"", "Assume-unchanged must hide the tracked modification from Git status")
        self.install("--check", succeeds=False)

        # Verification must protect the edited source and leave the installation unchanged.
        self.assertEqual(instructions.read_text(), "Uncommitted behavior.\n", "Preserve local edits")
        self.assertEqual(self.state.read_bytes(), checkpoint, "Read-only verification must preserve checkpoint")
        installed = self.directory / "skills" / source.name
        self.assertTrue(installed.is_symlink(), "Do not remove the existing discovery link")
        self.assertEqual(os.readlink(installed), str(source), "Do not alter the existing link target")

    def test_skill_invalid_t3_profile_root_does_not_block_other_providers(self) -> None:
        """Report T3 enumeration failure while still installing and checking independent providers."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        codex = self.home / ".codex" / "AGENTS.md"
        codex.parent.mkdir()
        codex.symlink_to(self.rules)
        claude = self.home / ".claude" / "CLAUDE.md"
        claude.parent.mkdir()
        claude.write_text("@../.agents/AGENTS.md\n")
        profiles = self.home / ".t3" / "userdata" / "providers" / "antigravity"
        profiles.parent.mkdir(parents=True)
        profiles.write_text("Not a profile directory.")

        # Fail the aggregate status but still reconcile healthy provider connections.
        output = self.install("--update", succeeds=False)
        self.assertIn(f"Managed skills need attention: cannot enumerate {profiles}", output,
                      "Identify the malformed T3 root in skill diagnostics")
        self.assertIn("Assistant connection verified: Codex", output, "Keep AGENTS diagnostics for other providers")
        self.assertIn("Verified 2 of 3 detected assistant connections", output,
                      "Preserve the AGENTS connection count and report the discovery failure")
        for root in (self.directory / "skills", claude.parent / "skills"):
            installed = root / source.name
            self.assertTrue(installed.is_symlink(), f"Install {root} despite unrelated T3 failure")
            self.assertEqual(os.readlink(installed), str(source), f"Connect {root} to canonical skill source")

        # A later read-only check must still report the enumeration failure and preserve the malformed file.
        output = self.install("--check", succeeds=False)
        self.assertIn(f"Managed skills need attention: cannot enumerate {profiles}", output,
                      "Read-only check must report the unresolved T3 discovery failure")
        self.assertIn("Verified 2 of 3 detected assistant connections", output,
                      "Read-only check must retain the independent AGENTS diagnostics")
        self.assertEqual(profiles.read_text(), "Not a profile directory.", "Do not replace the invalid root")

    def test_skill_committed_source_symlink_is_rejected(self) -> None:
        """A committed skill must not expose a file outside its tracked regular-file source."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        target = self.upstream / "skills" / source.name / "external"
        target.symlink_to(self.home / "outside")
        self.git("-C", str(self.upstream), "add", "skills")
        self.publish("Check regressions.\n")

        # Reject the invalid canonical source without publishing a provider connection.
        self.install("--update", succeeds=False)
        installed = self.directory / "skills" / source.name
        self.assertFalse(installed.is_symlink(), "Do not publish a skill containing a source symlink")

    def test_skill_roots_outside_home_or_inside_checkout_are_not_written(self) -> None:
        """A provider's root alias must not redirect installer writes outside the safe discovery area."""
        source = self.publish_skill("frontend-testing", "Canonical behavior.\n")
        self.git("-C", str(self.checkout), "pull", "--ff-only", "origin", "main")
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        root = self.directory / "skills"

        # Refuse both an external root and a path within the canonical checkout.
        for target in (Path(outside.name), self.checkout / "skills"):
            with self.subTest(target=target):
                root.symlink_to(target, target_is_directory=True)
                self.install(succeeds=False)
                self.assertTrue(root.is_symlink(), "Preserve the user's existing root alias")
                self.assertEqual(os.readlink(root), str(target), "Do not retarget the root alias")
                redirected = target / source.name
                self.assertFalse(redirected.is_symlink(), "Never write a skill link to a prohibited root")
            root.unlink()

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

    def test_direct_edit_blocks_update_before_fetch_and_allows_recovery(self) -> None:
        """Preserve a direct edit and permit a later update after restoring the old rules."""
        self.install()
        self.publish("Check browser tests.\n")
        self.rules.write_text("Keep my edits.\n")

        # A fresh clone has no FETCH_HEAD until its first fetch.
        self.install("--check", succeeds=False)
        self.install("--update", succeeds=False)
        self.assertFalse((self.checkout / ".git/FETCH_HEAD").exists(), "Refuse before fetching")
        self.assertEqual(self.rules.read_text(), "Keep my edits.\n", "Update must preserve edits")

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
