"""Verify the scheduler without loading a real macOS LaunchAgent."""

from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import auto_update


def result(code: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess:
    """Return a simulated launchctl result with explicit exit code and output."""
    return subprocess.CompletedProcess([], code, stdout=stdout, stderr=stderr)


def missing() -> subprocess.CompletedProcess:
    """Represent launchctl's missing-service response, not a generic failure."""
    return result(1, stderr="Could not find service")


def idle(exit_code: int = 0) -> subprocess.CompletedProcess:
    """Represent a completed idle service with one run and a recorded exit code."""
    return result(stdout=f"state = not running\nruns = 1\nlast exit code = {exit_code}\n")


class SchedulerTests(unittest.TestCase):
    """Verify safe scheduling operations and launchd failure handling."""

    def test_registers_validated_installer(self) -> None:
        """Check the existing installation, lint the plist, load it and confirm a completed run."""
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / ".agents").mkdir()
            installer = home / "agent standards" / "install.py"
            python = Path("/usr/bin/python3")
            plist, domain, service = auto_update.registration(home)
            results = [missing(), result(), result(), result(), result(), result(), idle()]
            with patch.object(auto_update.subprocess, "run", side_effect=results) as run:
                auto_update.enable(home, installer, python)
            job = plistlib.loads(plist.read_bytes())
            self.assertEqual(job["ProgramArguments"], [str(python), "-I", str(installer), "--update"],
                             "Use isolated Python and the existing installer without shell interpolation")
            self.assertEqual(job["StartInterval"], auto_update.INTERVAL_SECONDS,
                             "Schedule the declared polling interval")
            self.assertTrue(job["RunAtLoad"], "Refresh rules on login")
            self.assertEqual(job["EnvironmentVariables"]["GIT_TERMINAL_PROMPT"], "0",
                             "Prevent Git from waiting for interactive credentials")
            self.assertEqual(job["EnvironmentVariables"]["GIT_ASKPASS"], "/usr/bin/false",
                             "Override configured GUI Git askpass helpers")
            self.assertEqual(job["EnvironmentVariables"]["SSH_ASKPASS"], "/usr/bin/false",
                             "Override configured GUI SSH askpass helpers")
            self.assertIn("BatchMode=yes", job["EnvironmentVariables"]["GIT_SSH_COMMAND"],
                          "Prevent SSH from waiting on a prompt")
            commands = [call.args[0] for call in run.call_args_list]
            self.assertEqual(commands[1], [str(python), "-I", str(installer), "--update"],
                             "Update before registration")
            self.assertEqual(commands[2], [str(python), "-I", str(installer), "--check"],
                             "Require a valid checkpoint before registration")
            self.assertEqual(commands[3][:2], [auto_update.PLUTIL, "-lint"],
                             "Lint staged configuration before enabling it")
            self.assertEqual(commands[4], [auto_update.LAUNCHCTL, "enable", service],
                             "Allow the previously disabled service to load")
            self.assertEqual(commands[5], [auto_update.LAUNCHCTL, "bootstrap", domain, str(plist)],
                             "Load the validated plist")
            self.assertEqual(commands[6], [auto_update.LAUNCHCTL, "print", service],
                             "Check that the scheduled run actually finished")

            with patch.object(auto_update.subprocess, "run", side_effect=[idle(), result(), result()]) as stop:
                auto_update.disable(home)
            self.assertFalse(plist.exists(), "Remove the job definition after disabling")
            self.assertEqual(stop.call_args_list[1].args[0], [auto_update.LAUNCHCTL, "bootout", service],
                             "Unload only the specific job")
            self.assertEqual(stop.call_args_list[2].args[0], [auto_update.LAUNCHCTL, "disable", service],
                             "Prevent automatic reloading")

    def test_rejects_untracked_installation_before_registering(self) -> None:
        """A failed installer must not register a job."""
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            installer = home / "install.py"
            python = Path("/usr/bin/python3")
            plist, _, _ = auto_update.registration(home)
            results = [missing(), subprocess.CalledProcessError(1, ["install.py"])]
            with patch.object(auto_update.subprocess, "run", side_effect=results):
                with self.assertRaises(subprocess.CalledProcessError):
                    auto_update.enable(home, installer, python)
            self.assertFalse(plist.exists(), "No job may be installed after an update failure")

    def test_inspection_error_and_busy_job_do_not_disable(self) -> None:
        """Never equate a permission error with an unloaded service or stop a running update."""
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            plist, _, _ = auto_update.registration(home)
            plist.parent.mkdir(parents=True)
            plist.write_text("existing")
            for response in (result(1, stderr="Permission denied"), result(stdout="state = running")):
                with self.subTest(response=response):
                    with patch.object(auto_update.subprocess, "run", return_value=response) as run:
                        with self.assertRaises(RuntimeError):
                            auto_update.disable(home)
                    self.assertEqual(run.call_count, 1, "Do not unload or disable after an unsafe status")
                    self.assertEqual(plist.read_text(), "existing", "Preserve the registered plist")

    def test_failed_validation_leaves_no_plist(self) -> None:
        """Do not publish or register a malformed launchd configuration."""
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / ".agents").mkdir()
            plist, _, _ = auto_update.registration(home)
            results = [missing(), result(), result(), subprocess.CalledProcessError(1, ["plutil"])]
            with patch.object(auto_update.subprocess, "run", side_effect=results):
                with self.assertRaises(subprocess.CalledProcessError):
                    auto_update.enable(home, home / "install.py", Path("/usr/bin/python3"))
            self.assertFalse(plist.exists(), "Lint failure must prevent publication")

    def test_rejects_symlink_parent_before_inspecting_service(self) -> None:
        """Do not follow a linked LaunchAgents directory into another location."""
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            target = home / "other"
            target.mkdir()
            (home / "Library").symlink_to(target, target_is_directory=True)
            with patch.object(auto_update.subprocess, "run") as run:
                with self.assertRaisesRegex(RuntimeError, "symbolic link"):
                    auto_update.disable(home)
            run.assert_not_called()

    def test_failed_first_run_is_not_reported_as_verified(self) -> None:
        """Require the new run to exit successfully before claiming automatic updates work."""
        with patch.object(auto_update.subprocess, "run", return_value=idle(1)):
            with self.assertRaisesRegex(RuntimeError, "Automatic update failed"):
                auto_update.wait_for_result("service", Path("/tmp/example.log"))

    def test_status_uses_top_level_state(self) -> None:
        """Ignore nested resource-group state and exit-code fields."""
        response = result(stdout="state = not running\nruns = 2\nlast exit code = 0\nstate = running\n")
        with patch.object(auto_update.subprocess, "run", return_value=response):
            self.assertEqual(auto_update.schedule_status("service"), auto_update.JobStatus("not running", 2, 0),
                             "Use top-level service state and most recent run")
