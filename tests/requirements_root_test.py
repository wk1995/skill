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

    def test_get_rejects_stored_destination_that_becomes_git_worktree(self):
        target = self.root / "requirements"
        target.mkdir()
        saved = self.run_script("set", str(target))
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertEqual(self.run_script("get").returncode, 0)

        (target / ".git").mkdir()
        after_repo = self.run_script("get")
        self.assertEqual(after_repo.returncode, 2, after_repo.stdout)
        self.assertIn("The default requirement parent must be outside Git worktrees", after_repo.stderr)

    def test_all_entry_points_reject_linked_worktree_and_git_symlink(self):
        linked_worktree = self.root / "linked-worktree"
        linked_worktree.mkdir()
        (linked_worktree / ".git").write_text("gitdir: /tmp/fake-gitdir\n", encoding="utf-8")

        git_repo = self.root / "git-repo"
        (git_repo / ".git").mkdir(parents=True)
        symlink_into_git = self.root / "link-into-git"
        symlink_into_git.symlink_to(git_repo)

        for candidate in (
            linked_worktree,
            linked_worktree / "requirements",
            symlink_into_git,
            symlink_into_git / "requirements",
        ):
            with self.subTest(candidate=candidate):
                checked = self.run_script("check", str(candidate))
                self.assertEqual(checked.returncode, 2, checked.stdout)
                self.assertIn("The requirement root must be outside Git worktrees", checked.stderr)

                saved = self.run_script("set", str(candidate))
                self.assertEqual(saved.returncode, 2, saved.stdout)
                self.assertIn("The default requirement parent must be outside Git worktrees", saved.stderr)
                self.assertFalse(self.config.exists())

                self.config.parent.mkdir(parents=True, exist_ok=True)
                self.config.write_text(
                    json.dumps({"default_requirements_root": str(candidate)}),
                    encoding="utf-8",
                )
                read = self.run_script("get")
                self.assertEqual(read.returncode, 2, read.stdout)
                self.assertIn("The default requirement parent must be outside Git worktrees", read.stderr)
                self.config.unlink()

    def test_all_entry_points_reject_non_directory_ancestors_and_dangling_symlinks(self):
        regular_file = self.root / "regular-file"
        regular_file.write_text("x\n", encoding="utf-8")
        symlink_to_file = self.root / "symlink-to-file"
        symlink_to_file.symlink_to(regular_file)
        dangling_symlink = self.root / "dangling-symlink"
        dangling_symlink.symlink_to(self.root / "missing-target")

        cases = (
            (regular_file / "child", "is not a directory"),
            (symlink_to_file, "is not a directory"),
            (symlink_to_file / "child", "is not a directory"),
            (dangling_symlink, "dangling symlink"),
            (dangling_symlink / "child", "dangling symlink"),
        )
        for candidate, message in cases:
            with self.subTest(candidate=candidate):
                checked = self.run_script("check", str(candidate))
                self.assertEqual(checked.returncode, 2, checked.stdout)
                self.assertIn("The requirement root", checked.stderr)
                self.assertIn(message, checked.stderr)

                saved = self.run_script("set", str(candidate))
                self.assertEqual(saved.returncode, 2, saved.stdout)
                self.assertIn("The default requirement parent", saved.stderr)
                self.assertIn(message, saved.stderr)
                self.assertFalse(self.config.exists())

                self.config.parent.mkdir(parents=True, exist_ok=True)
                self.config.write_text(
                    json.dumps({"default_requirements_root": str(candidate)}),
                    encoding="utf-8",
                )
                read = self.run_script("get")
                self.assertEqual(read.returncode, 2, read.stdout)
                self.assertIn("The default requirement parent", read.stderr)
                self.assertIn(message, read.stderr)
                self.config.unlink()

    def test_failed_set_preserves_existing_valid_config(self):
        valid = self.root / "valid-requirements"
        initial = self.run_script("set", str(valid))
        self.assertEqual(initial.returncode, 0, initial.stderr)
        before = self.config.read_text(encoding="utf-8")

        regular_file = self.root / "blocker"
        regular_file.write_text("x\n", encoding="utf-8")
        dangling = self.root / "dangling"
        dangling.symlink_to(self.root / "absent")

        for invalid in (str(regular_file / "child"), str(dangling), "/", str(self.home)):
            with self.subTest(invalid=invalid):
                result = self.run_script("set", invalid)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertEqual(self.config.read_text(encoding="utf-8"), before)

        self.assertEqual(self.run_script("get").stdout.strip(), str(valid.resolve()))

    def test_valid_symlink_to_clean_directory_is_accepted_and_resolved(self):
        real_dir = self.root / "real-requirements"
        real_dir.mkdir()
        link = self.root / "link-requirements"
        link.symlink_to(real_dir)

        checked = self.run_script("check", str(link))
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(checked.stdout.strip(), str(real_dir.resolve()))

        saved = self.run_script("set", str(link))
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertEqual(saved.stdout.strip(), str(real_dir.resolve()))
        self.assertEqual(self.run_script("get").stdout.strip(), str(real_dir.resolve()))

    def test_rejects_home_directory_case_alias_via_samefile(self):
        alias = self.root / "HOME-ALIAS"
        alias.mkdir()
        real_home = self.home.resolve()
        real_alias = alias.resolve()

        def fake_samefile(path_self, other):
            return (path_self == real_alias and other == real_home) or (
                path_self == real_home and other == real_alias
            )

        with (
            mock.patch.object(pathlib.Path, "home", return_value=self.home),
            mock.patch.object(pathlib.Path, "samefile", autospec=True, side_effect=fake_samefile),
        ):
            with self.assertRaisesRegex(ValueError, "must not be the home directory"):
                MODULE.directory_path(str(alias), label="The requirement root")

    def test_rejects_native_case_alias_of_home_on_case_insensitive_volume(self):
        upper_home = Path(str(self.home).upper())
        if str(upper_home) == str(self.home) or not upper_home.exists():
            self.skipTest("Filesystem is case-sensitive")
        if not upper_home.samefile(self.home):
            self.skipTest("Uppercase path does not alias HOME on this volume")

        checked = self.run_script("check", str(upper_home))
        self.assertEqual(checked.returncode, 2, checked.stdout)
        self.assertIn("The requirement root must not be the home directory", checked.stderr)

        saved = self.run_script("set", str(upper_home))
        self.assertEqual(saved.returncode, 2, saved.stdout)
        self.assertIn("The default requirement parent must not be the home directory", saved.stderr)
        self.assertFalse(self.config.exists())

        self.config.parent.mkdir(parents=True, exist_ok=True)
        self.config.write_text(
            json.dumps({"default_requirements_root": str(upper_home)}),
            encoding="utf-8",
        )
        read = self.run_script("get")
        self.assertEqual(read.returncode, 2, read.stdout)
        self.assertIn("The default requirement parent must not be the home directory", read.stderr)

    def test_rejects_dangling_or_non_directory_settings_directory(self):
        missing_target = self.root / "never-create-this"
        dangling_config_home = self.root / "dangling-config-home"
        dangling_config_home.symlink_to(missing_target)

        regular_config_home = self.root / "regular-config-home"
        regular_config_home.write_text("x\n", encoding="utf-8")

        dangling_subdir_home = self.root / "dangling-subdir-home"
        dangling_subdir_home.mkdir()
        (dangling_subdir_home / "agent-client-projects").symlink_to(missing_target)

        for config_home, message in (
            (dangling_config_home, "dangling symlink"),
            (regular_config_home, "is not a directory"),
            (dangling_subdir_home, "dangling symlink"),
        ):
            for command in (("set", str(self.root / "requirements")), ("get",), ("unset",)):
                with self.subTest(config_home=config_home.name, command=command[0]):
                    result = self.run_script(*command, config_home=config_home)
                    self.assertEqual(result.returncode, 2, result.stdout)
                    self.assertIn("The settings directory", result.stderr)
                    self.assertIn(message, result.stderr)
                    self.assertFalse(missing_target.exists())

    def test_rejects_settings_directory_resolving_to_home_or_root_and_preserves_files(self):
        home_config = self.home / "config.json"
        unrelated = json.dumps({"default_requirements_root": str(self.root / "requirements")}) + "\n"
        home_config.write_text(unrelated, encoding="utf-8")

        home_link_cfg = self.root / "cfg-to-home"
        home_link_cfg.mkdir()
        (home_link_cfg / "agent-client-projects").symlink_to(self.home)

        root_link_cfg = self.root / "cfg-to-root"
        root_link_cfg.mkdir()
        (root_link_cfg / "agent-client-projects").symlink_to(Path("/"))

        for config_home, message in (
            (home_link_cfg, "The settings directory must not be the home directory"),
            (root_link_cfg, "The settings directory must not be a filesystem root"),
        ):
            for command in (("set", str(self.root / "other-requirements")), ("get",), ("unset",)):
                with self.subTest(config_home=config_home.name, command=command[0]):
                    result = self.run_script(*command, config_home=config_home)
                    self.assertEqual(result.returncode, 2, result.stdout)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(message, result.stderr)
                    self.assertTrue(home_config.is_file())
                    self.assertEqual(home_config.read_text(encoding="utf-8"), unrelated)

            checked = self.run_script(
                "check",
                str(self.root / "clean-requirement"),
                config_home=config_home,
            )
            self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_rejects_settings_directory_case_alias_of_home_via_samefile(self):
        alias_home = self.root / "HOME-SETTINGS-ALIAS"
        alias_home.mkdir()
        cfg = self.root / "cfg-samefile-home"
        cfg.mkdir()
        (cfg / "agent-client-projects").symlink_to(alias_home)

        real_home = self.home.resolve()
        real_alias = alias_home.resolve()

        def fake_samefile(path_self, other):
            return (path_self == real_alias and other == real_home) or (
                path_self == real_home and other == real_alias
            )

        with (
            mock.patch.object(pathlib.Path, "home", return_value=self.home),
            mock.patch.object(pathlib.Path, "samefile", autospec=True, side_effect=fake_samefile),
        ):
            with self.assertRaisesRegex(
                ValueError, "The settings directory must not be the home directory"
            ):
                MODULE.settings_file({"XDG_CONFIG_HOME": str(cfg)}, "linux")

    def test_rejects_native_case_alias_of_home_as_settings_directory(self):
        upper_home = Path(str(self.home).upper())
        if str(upper_home) == str(self.home) or not upper_home.exists():
            self.skipTest("Filesystem is case-sensitive")
        if not upper_home.samefile(self.home):
            self.skipTest("Uppercase path does not alias HOME on this volume")

        home_config = self.home / "config.json"
        unrelated = '{"keep": true}\n'
        home_config.write_text(unrelated, encoding="utf-8")

        cfg = self.root / "cfg-upper-home"
        cfg.mkdir()
        (cfg / "agent-client-projects").symlink_to(upper_home)

        for command in (("set", str(self.root / "requirements")), ("get",), ("unset",)):
            with self.subTest(command=command[0]):
                result = self.run_script(*command, config_home=cfg)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("The settings directory must not be the home directory", result.stderr)
                self.assertEqual(home_config.read_text(encoding="utf-8"), unrelated)

        checked = self.run_script("check", str(self.root / "clean-requirement"), config_home=cfg)
        self.assertEqual(checked.returncode, 0, checked.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
