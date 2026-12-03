"""Regression tests for the machine-local requirement parent settings."""

from pathlib import Path
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/agent-client-projects/scripts/requirements_root.py"


def load_script():
    spec = importlib.util.spec_from_file_location("requirements_root", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_script()


class SettingsLocationTests(unittest.TestCase):
    def test_xdg_config_home_wins_on_every_platform(self):
        for platform in ("linux", "darwin", "win32"):
            with self.subTest(platform=platform):
                path = MODULE.settings_file({"XDG_CONFIG_HOME": "/tmp/xdg"}, platform)
                self.assertEqual(
                    path,
                    Path("/tmp/xdg").resolve() / "agent-client-projects/config.json",
                )

    def test_windows_uses_appdata_without_xdg(self):
        with tempfile.TemporaryDirectory(prefix="requirements-root-appdata-") as temp:
            path = MODULE.settings_file({"APPDATA": temp}, "win32")
            self.assertEqual(
                path,
                Path(temp).resolve() / "agent-client-projects/config.json",
            )

    def test_windows_requires_appdata(self):
        with self.assertRaisesRegex(ValueError, "APPDATA"):
            MODULE.settings_file({}, "win32")

    def test_posix_falls_back_to_home_config(self):
        with tempfile.TemporaryDirectory(prefix="requirements-root-home-") as temp:
            with mock.patch.object(pathlib.Path, "home", return_value=Path(temp)):
                path = MODULE.settings_file({}, "linux")
            self.assertEqual(
                path,
                (Path(temp) / ".config").resolve() / "agent-client-projects/config.json",
            )

    def test_relative_base_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "absolute path"):
            MODULE.settings_file({"XDG_CONFIG_HOME": "relative/config"}, "linux")


class RequirementsRootTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="requirements-root-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.config_home = self.root / "config"
        self.config_home.mkdir()
        self.config = self.config_home / "agent-client-projects" / "config.json"

    def run_script(self, *args, config_home=None, home=None):
        env = {
            "HOME": str(home if home is not None else self.home),
            "XDG_CONFIG_HOME": str(config_home if config_home is not None else self.config_home),
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            env=env,
            capture_output=True,
            text=True,
        )

    def test_saves_and_reads_default_idempotently(self):
        target = self.root / "requirements"
        result = self.run_script("set", str(target))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(target.resolve()))
        stored = self.config.read_text(encoding="utf-8")
        self.assertEqual(json.loads(stored), {"default_requirements_root": str(target.resolve())})

        again = self.run_script("set", str(target))
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(self.config.read_text(encoding="utf-8"), stored)

        read = self.run_script("get")
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertEqual(read.stdout.strip(), str(target.resolve()))

    def test_expands_home_relative_destination(self):
        result = self.run_script("set", "~/requirements")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(self.config.read_text(encoding="utf-8"))["default_requirements_root"],
            str((self.home / "requirements").resolve()),
        )

    def test_creates_missing_config_directory(self):
        nested = self.root / "nested/config"
        result = self.run_script("set", str(self.root / "requirements"), config_home=nested)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((nested / "agent-client-projects/config.json").is_file())

    def test_get_and_unset_report_unset_without_writing(self):
        read = self.run_script("get")
        self.assertEqual(read.returncode, 1)
        self.assertEqual(read.stdout, "")

        cleared = self.run_script("unset")
        self.assertEqual(cleared.returncode, 1)
        self.assertFalse(self.config.exists())

    def test_unset_removes_only_the_saved_default(self):
        self.run_script("set", str(self.root / "requirements"))
        sibling = self.config.with_name("other.json")
        sibling.write_text("keep\n", encoding="utf-8")

        result = self.run_script("unset")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.config.exists())
        self.assertTrue(sibling.is_file())
        self.assertEqual(self.run_script("get").returncode, 1)

    def test_rejects_invalid_destinations_before_writing(self):
        file_path = self.root / "not-a-directory"
        file_path.write_text("x\n", encoding="utf-8")
        for argument, message in (
            ("relative/requirements", "must be an absolute path"),
            ("/", "must not be a filesystem root"),
            (str(self.home), "must not be the home directory"),
            (str(file_path), "is not a directory"),
        ):
            with self.subTest(argument=argument):
                result = self.run_script("set", argument)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn(message, result.stderr)
                self.assertFalse(self.config.exists())

    def test_rejects_relative_xdg_config_home(self):
        result = self.run_script("set", str(self.root / "requirements"), config_home="relative/config")
        self.assertEqual(result.returncode, 2)
        self.assertIn("absolute path", result.stderr)
        self.assertFalse(self.config.exists())

    def test_rejects_settings_directory_inside_git_worktree(self):
        repository = self.root / "repository"
        (repository / ".git").mkdir(parents=True)
        result = self.run_script("set", str(self.root / "requirements"), config_home=repository)
        self.assertEqual(result.returncode, 2)
        self.assertIn("outside Git worktrees", result.stderr)
        self.assertFalse((repository / "agent-client-projects/config.json").exists())

    def test_rejects_symlinked_or_malformed_settings(self):
        self.config.parent.mkdir(parents=True)
        target = self.root / "actual.json"
        target.write_text(
            json.dumps({"default_requirements_root": str(self.root / "requirements")}),
            encoding="utf-8",
        )
        self.config.symlink_to(target)
        linked = self.run_script("get")
        self.assertEqual(linked.returncode, 2)
        self.assertIn("regular file", linked.stderr)

        self.config.unlink()
        for payload, message in (
            ("{not json", "Invalid JSON"),
            ("[]", "default_requirements_root"),
            ('{"default_requirements_root": 5}', "default_requirements_root"),
            ("{}", "default_requirements_root"),
        ):
            with self.subTest(payload=payload):
                self.config.write_text(payload, encoding="utf-8")
                result = self.run_script("get")
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertIn(str(self.config), result.stderr)

    def test_check_accepts_a_clean_requirement_root(self):
        target = self.root / "requirements/bluetooth-reconnect"
        result = self.run_script("check", str(target))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(target.resolve()))
        self.assertFalse(target.exists())

    def test_check_rejects_roots_inside_a_git_worktree(self):
        repository = self.root / "repository"
        (repository / ".git").mkdir(parents=True)
        for argument in (str(repository), str(repository / "requirements")):
            with self.subTest(argument=argument):
                result = self.run_script("check", argument)
                self.assertEqual(result.returncode, 2)
                self.assertIn("outside Git worktrees", result.stderr)

    def test_check_rejects_root_home_and_files(self):
        file_path = self.root / "not-a-directory"
        file_path.write_text("x\n", encoding="utf-8")
        for argument, message in (
            ("/", "filesystem root"),
            (str(self.home), "home directory"),
            (str(file_path), "is not a directory"),
        ):
            with self.subTest(argument=argument):
                result = self.run_script("check", argument)
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)

    def test_check_does_not_depend_on_settings_location(self):
        result = self.run_script(
            "check",
            str(self.root / "requirements"),
            config_home="relative/config",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_set_rejects_default_parent_inside_git_worktree(self):
        repository = self.root / "repository"
        (repository / ".git").mkdir(parents=True)
        result = self.run_script("set", str(repository / "requirements"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("outside Git worktrees", result.stderr)
        self.assertFalse(self.config.exists())

    def test_read_revalidates_a_stored_destination(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text('{"default_requirements_root": "/"}', encoding="utf-8")
        result = self.run_script("get")
        self.assertEqual(result.returncode, 2)
        self.assertIn("filesystem root", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
