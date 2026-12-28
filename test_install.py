"""Exercise the installer in temporary homes without contacting GitHub."""

from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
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
        self.home = Path(folder.name)
        self.environment = dict(os.environ, HOME=str(self.home))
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

    def install(self, *options: str, succeeds: bool = True) -> None:
        """Run the CLI with optional flags and expect success unless succeeds is false."""
        # Include diagnostics on unexpected exits without relying on their wording.
        result = subprocess.run(
            [sys.executable, "-B", str(self.checkout / "install.py"), *options],
            cwd=self.home, env=self.environment, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode == 0, succeeds, f"{options}: {result.stdout}{result.stderr}")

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
