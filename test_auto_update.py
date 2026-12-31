"""Verify the scheduler without loading a real macOS LaunchAgent."""

from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import auto_update


class SchedulerTests(unittest.TestCase):
    """Verify the registered command and refusal to schedule a failed installation."""

    def test_registers_validated_installer(self) -> None:
        """Run the safety checks before installing a job pointing at the existing updater."""
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / ".agents").mkdir()
            installer = home / "agent standards" / "install.py"
            python = Path("/usr/bin/python3")
            plist, domain, service = auto_update.registration(home)
            results = [
                subprocess.CompletedProcess([], 1),
                subprocess.CompletedProcess([], 0),
                subprocess.CompletedProcess([], 0),
                subprocess.CompletedProcess([], 0),
            ]
            with patch.object(auto_update.subprocess, "run", side_effect=results) as run:
                auto_update.enable(home, installer, python)
            job = plistlib.loads(plist.read_bytes())
            self.assertEqual(job["ProgramArguments"], [str(python), str(installer), "--update"],
                             "Use the checkpoint-aware installer without shell interpolation")
            self.assertEqual(job["StartInterval"], auto_update.INTERVAL_SECONDS,
                             "Schedule the declared polling interval")
            self.assertTrue(job["RunAtLoad"], "Refresh rules on login")
            self.assertEqual(run.call_args_list[1].args[0], [str(python), str(installer), "--update"],
                             "Update before registration")
            self.assertEqual(run.call_args_list[2].args[0], [str(python), str(installer), "--check"],
                             "Require a valid checkpoint before registration")
            self.assertEqual(run.call_args_list[3].args[0], [auto_update.LAUNCHCTL, "bootstrap", domain, str(plist)],
                             "Load the validated plist into the current user's domain")
            with patch.object(auto_update.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as stop:
                auto_update.disable(home)
            self.assertFalse(plist.exists(), "Remove the job definition after unloading")
            self.assertEqual(stop.call_args_list[-1].args[0], [auto_update.LAUNCHCTL, "bootout", service],
                             "Unload the specific job without affecting other services")

    def test_rejects_untracked_installation_before_registering(self) -> None:
        """An updater that refuses to run must not register an automatic job."""
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            installer = home / "install.py"
            python = Path("/usr/bin/python3")
            plist, _, _ = auto_update.registration(home)
            results = [subprocess.CompletedProcess([], 1), subprocess.CalledProcessError(1, ["install.py"])]
            with patch.object(auto_update.subprocess, "run", side_effect=results):
                with self.assertRaises(subprocess.CalledProcessError):
                    auto_update.enable(home, installer, python)
            self.assertFalse(plist.exists(), "No job may be installed after an update failure")
