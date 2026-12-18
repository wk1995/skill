"""Exercise repository aliases and root selection in isolated local checkouts."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "skills/agent-client-projects/scripts"


class ProjectSourcesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        self.cwd = self.base / "空白 需求"
        self.cwd.mkdir()
        self.parent = self.base / "requirements"
        self.env = {**os.environ, "HOME": str(self.home), "XDG_CONFIG_HOME": str(self.base / "prefs"),
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        self.registry = self.base / "prefs/agent-client-projects/repositories.json"

    def command(self, script, *args, expected=0, cwd=None):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *map(str, args)],
                                cwd=cwd or self.cwd, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, expected, f"{result.stdout}\n{result.stderr}")
        if expected:
            self.assertEqual(result.stdout, "")
            return result.stderr
        return result.stdout.strip()

    def root(self, *args, **kwargs):
        return self.command("requirements_root.py", *args, **kwargs)

    def registry_command(self, *args, **kwargs):
        result = self.command("repositories.py", *args, **kwargs)
        return result if kwargs.get("expected") else json.loads(result)

    def git(self, path, *args):
        return subprocess.check_output(["git", "-C", str(path), *map(str, args)],
                                       env=self.env, text=True, stderr=subprocess.PIPE).strip()

    def repo(self, name):
        path = self.base / name
        path.mkdir()
        self.git(path, "init", "-q", "-b", "main")
        self.git(path, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "initial", "--allow-empty")
        return path

    def test_empty_directory_selection_and_explicit_precedence(self):
        current = {"root": str(self.cwd), "source": "current"}
        self.assertEqual(json.loads(self.root("select")), current)
        self.assertFalse(self.registry.parent.exists())
        self.root("set", self.parent)
        self.assertEqual(json.loads(self.root("select", "--cwd", self.cwd, "--folder", "alias", cwd=self.base)), current)
        other = self.base / "other"
        self.assertEqual(json.loads(self.root("select", "--root", other)), {"root": str(other), "source": "explicit"})
        self.root("select", "--root", self.home, expected=2)
        self.assertFalse(other.exists())
        self.assertFalse(self.parent.exists())
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_nonempty_and_excluded_directories(self):
        (self.cwd / ".hidden").touch()
        self.root("select", "--folder", "feature", expected=1)
        self.root("set", self.parent)
        self.parent.mkdir()
        git_child = self.repo("repo") / "child"
        git_child.mkdir()
        existing = self.base / "existing"
        child = existing / "child"
        child.mkdir(parents=True)
        (existing / ".agent-client-project.json").touch()
        for cwd in (self.cwd, self.home, self.parent, git_child, child):
            with self.subTest(cwd=cwd):
                self.root("select", "--cwd", cwd, "--current", expected=2)
                result = self.root("select", "--cwd", cwd, "--folder", "feature")
                self.assertEqual(json.loads(result), {"root": str(self.parent / "feature"), "source": "default"})
        self.assertEqual(list(self.parent.iterdir()), [])
        self.assertEqual(list(git_child.iterdir()), [])

    def test_recheck_rejects_changed_directory_and_unsafe_fallback(self):
        self.root("set", self.parent)
        self.assertEqual(json.loads(self.root("select", "--current"))["source"], "current")
        (self.cwd / "new").touch()
        self.root("select", "--current", "--folder", "other", expected=2)
        self.parent.mkdir()
        (self.parent / "alias").symlink_to(self.cwd)
        (self.parent / "used").mkdir()
        (self.parent / "used/file").touch()
        for name in ("", "..", "/outside", "a/b", "alias", "used", ".git"):
            self.root("select", "--folder", name, expected=2)
        self.root("select", "--cwd", "relative", expected=2)
        self.root("select", "--cwd", self.base / "missing", expected=2)
        self.assertFalse((self.parent / "other").exists())

    def test_registration_from_linked_worktree_and_resolution_in_empty_directory(self):
        android, ios = self.repo("Android app"), self.repo("iOS")
        linked = self.base / "linked"
        self.git(android, "worktree", "add", "-qb", "develop", linked)
        self.git(linked, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "development", "--allow-empty")
        (android / "untracked").touch()
        reg = self.registry_command
        self.root("set", self.parent)
        saved = reg("register", "Android", linked, "--base-branch", "develop")
        self.assertEqual(saved["main_worktree"], str(android))
        self.assertEqual(saved["start_commit"], self.git(linked, "rev-parse", "HEAD"))
        reg("register", "iOS", ios, "--base-branch", "main")
        before = self.registry.stat().st_mtime_ns
        self.assertEqual(reg("register", "ANDROID", android, "--base-branch", "develop"), saved)
        self.assertEqual(before, self.registry.stat().st_mtime_ns)
        self.assertEqual(self.root("get"), str(self.parent))
        self.root("unset")
        self.assertEqual(json.loads(self.root("select"))["root"], str(self.cwd))
        items = reg("resolve", "iOS", "Android")
        self.assertEqual([item["alias"] for item in items], ["ios", "android"])
        self.assertEqual(items[1], saved)
        override, = reg("resolve", "android", "--base-branch", "main")
        self.assertEqual(override["start_commit"], self.git(android, "rev-parse", "HEAD"))
        self.assertEqual(reg("resolve", "Android"), [saved])
        reg("resolve", "Android", "unknown", expected=1)
        self.assertEqual(list(self.cwd.iterdir()), [])
        self.assertTrue((android / "untracked").exists())

    def test_conflicts_and_stale_registrations(self):
        first, second = self.repo("one"), self.repo("two")
        self.git(first, "branch", "feature")
        reg = self.registry_command
        reg("register", "app", first, "--base-branch", "feature")
        raw = self.registry.read_bytes()
        self.git(first, "branch", "-D", "feature")
        reg("resolve", "app", expected=2)
        reg("register", "APP", second, expected=2)
        reg("register", "APP", second, "--replace", "--base-branch", "missing", expected=2)
        self.assertEqual(self.registry.read_bytes(), raw)
        reg("register", "app", second, "--replace")
        self.assertIsNone(reg("resolve", "app")[0]["start_commit"])
        second.rename(self.base / "moved")
        reg("resolve", "app", expected=2)
        self.assertEqual(reg("list")["app"]["main_worktree"], str(second))
        reg("unregister", "App")
        reg("unregister", "App", expected=1)
        self.assertEqual(reg("list"), {})
        self.assertTrue((self.base / "moved/.git").exists())

    def test_bad_paths_aliases_settings_and_missing_git(self):
        repo = self.repo("main")
        child = repo / "sub"
        child.mkdir()
        bare = self.base / "bare"
        self.git(self.base, "init", "-q", "--bare", bare)
        reg = self.registry_command
        for alias, path in (("app", child), ("app", bare), ("app", self.cwd), ("app", "."),
                            ("../app", repo), (" ", repo)):
            reg("register", alias, path, expected=2)
        self.env["XDG_CONFIG_HOME"] = str(repo)
        reg("register", "app", repo, expected=2)
        self.assertFalse((repo / "agent-client-projects").exists())
        self.env["XDG_CONFIG_HOME"] = str(self.base / "prefs")
        self.env["PATH"] = str(self.cwd)
        reg("register", "app", repo, expected=2)
        self.assertFalse(self.registry.exists())

    def test_bad_registry_blocks_every_operation(self):
        self.registry.parent.mkdir(parents=True)
        target = self.base / "sentinel"
        target.write_text("{}")
        self.registry.symlink_to(target)
        for payload in (None, "[]", "{", '{"a":{}, "a":{}}', '{"APP":{}}'):
            if payload is not None:
                self.registry.write_text(payload)
            for args in (("register", "app", self.cwd), ("unregister", "app"), ("list",), ("resolve", "app")):
                self.registry_command(*args, expected=2)
            self.assertEqual(target.read_text(), "{}")
            if payload is None:
                self.registry.unlink()
            else:
                self.assertEqual(self.registry.read_text(), payload)


if __name__ == "__main__":
    unittest.main(verbosity=2)
