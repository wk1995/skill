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

    def requirement_a(self):
        root = self.base / "requirements" / "A"
        root.mkdir(parents=True)
        repos = [self.repo(name) for name in ("Android", "iOS")]
        for repo in repos:
            linked = root / repo.name
            self.git(repo, "worktree", "add", "-qb", "feature-A", linked)
            self.git(linked, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                     "commit", "-qm", "only in A", "--allow-empty")
            (linked / "unfinished").touch()
        self.command("project_config.py", "capture", root, "--project", "A", "--primary", "iOS",
                     "--worktree", "Android", "--worktree", "iOS")
        return root, repos

    def test_start_b_from_inside_a_uses_all_mains_and_fresh_remote_commits(self):
        root, repos = self.requirement_a()
        config = root / ".agent-client-project.json"
        original = config.read_bytes()
        nested = root / "Android" / "src"
        nested.mkdir()
        (root / "empty").mkdir()
        tips = []
        for repo in repos:
            remote = self.repo("upstream " + repo.name)
            self.git(remote, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                     "commit", "-qm", "new " + repo.name, "--allow-empty")
            self.git(repo, "remote", "add", "origin", remote)
            tips.append(self.git(remote, "rev-parse", "main"))
        for cwd in (root, root / "empty", root / "iOS", nested):
            with self.subTest(cwd=cwd):
                result = self.registry_command("from-current", "--cwd", cwd)
                self.assertEqual(result["current_root"], str(root))
                self.assertEqual(result["primary_main_worktree"], str(repos[1]))
                sources = result["repositories"]
                self.assertEqual([s["main_worktree"] for s in sources], list(map(str, repos)))
                self.assertTrue(all(s["base_ref"] == "refs/remotes/origin/main"
                                    and s["start_commit"] is None for s in sources))
                plan = json.loads(self.root("select", "--cwd", cwd, "--folder", "B"))
                self.assertEqual(plan, {"root": str(root.parent / "B"), "source": "sibling"})
        destination = Path(plan["root"])
        self.assertFalse(destination.exists())
        self.assertFalse(self.registry.exists())
        starts = self.registry_command("fetch-main", *(s["main_worktree"] for s in sources))
        destination.mkdir()
        for repo, start, tip in zip(repos, starts, tips):
            target = destination / repo.name
            self.git(repo, "worktree", "add", "-qb", "B", "--", target, start["start_commit"])
            self.assertEqual(self.git(target, "rev-parse", "HEAD"), tip)
            self.assertNotEqual(tip, self.git(repo, "rev-parse", "feature-A"))
            self.assertNotEqual(tip, self.git(repo, "rev-parse", "main"))
            self.assertEqual(self.git(root / repo.name, "status", "--short", "--branch"),
                             "## feature-A\n?? unfinished")
        self.assertEqual(config.read_bytes(), original)

    def test_start_b_respects_defaults_and_rejects_conflicts(self):
        root, (android, ios) = self.requirement_a()
        reg = self.registry_command
        self.root("set", self.base / "new parent")
        selected = json.loads(self.root("select", "--cwd", root, "--folder", "B"))
        self.assertEqual(selected, {"source": "default", "root": str(self.base / "new parent/B")})
        for invalid in (root, root / "B", root.parent):
            self.root("select", "--cwd", root, "--root", invalid, expected=2)
        alias = self.base / "alias"
        alias.symlink_to(root, target_is_directory=True)
        self.root("select", "--cwd", root, "--root", alias / "B", expected=2)
        if (root.parent / "a").exists():
            self.root("select", "--cwd", root, "--root", root.parent / "a", expected=2)
        self.root("set", root / "inside")
        self.root("select", "--cwd", root / "Android", "--folder", "B", expected=2)
        self.assertFalse((root / "inside").exists())
        self.git(android, "branch", "develop")
        reg("register", "app", android, "--base-branch", "develop")
        android_base, ios_base = reg("from-current", "--cwd", root)["repositories"]
        self.assertEqual(android_base["base_ref"], "refs/heads/develop")
        self.assertEqual(android_base["start_commit"], self.git(android, "rev-parse", "develop"))
        self.assertIsNone(ios_base["start_commit"])
        reg("register", "second", android, "--base-branch", "main")
        reg("from-current", "--cwd", root, expected=2)
        reg("unregister", "second")
        reg("from-current", "--cwd", self.cwd, expected=2)
        self.git(ios, "worktree", "move", root / "iOS", self.base / "moved")
        reg("from-current", "--cwd", root / "Android", expected=2)
        self.assertFalse((root / "iOS").exists())

    def test_new_branches_use_fresh_main_for_alias_and_explicit_path(self):
        android, ios = self.repo("Android app"), self.repo("iOS")
        reg = self.registry_command
        reg("register", "眼镜 app Android", android)
        original = self.registry.read_bytes()
        tips = []
        for repo in (android, ios):
            upstream = self.repo("remote " + repo.name)
            self.git(repo, "remote", "add", "origin", upstream)
            self.git(repo, "fetch", "origin")
            self.git(repo, "branch", "existing")
            self.git(upstream, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                     "commit", "-qm", repo.name, "--allow-empty")
            self.git(upstream, "branch", "other")
            self.git(upstream, "tag", "new-tag")
            self.git(repo, "config", "remote.origin.fetch", "+refs/heads/*:refs/heads/mirror/*")
            tips.append(self.git(upstream, "rev-parse", "HEAD"))
            (repo / "local").touch()

        alias, = reg("resolve", "眼镜 App Android")
        self.assertIsNone(alias["start_commit"])
        self.assertNotEqual(self.git(android, "rev-parse", "origin/main"), tips[0])
        result = reg("fetch-main", alias["main_worktree"], ios)
        self.assertEqual([item["start_commit"] for item in result], tips)
        self.assertEqual(reg("fetch-main", android, ios), result)
        for repo, item in zip((android, ios), result):
            self.assertEqual(item["main_worktree"], str(repo))
            self.assertEqual(self.git(repo, "rev-parse", item["base_ref"]), item["start_commit"])
            self.assertEqual(self.git(repo, "rev-parse", "HEAD"), self.git(repo, "rev-parse", "existing"))
            self.assertEqual(self.git(repo, "status", "--short", "--branch"), "## main\n?? local")
            self.assertEqual(self.git(repo, "for-each-ref", "refs/heads/mirror", "refs/tags"), "")
            linked = self.base / ("feature " + repo.name)
            self.git(repo, "worktree", "add", "-qb", "feature", "--", linked, item["start_commit"])
            self.assertEqual(self.git(linked, "rev-parse", "HEAD"), item["start_commit"])
        self.assertEqual(self.registry.read_bytes(), original)

    def test_fetch_main_preflight_and_no_cached_fallback(self):
        repo, upstream, other = self.repo("app"), self.repo("remote"), self.repo("other")
        self.git(repo, "remote", "add", "origin", upstream)
        reg = self.registry_command
        for path in (other, self.cwd, "relative"):
            reg("fetch-main", repo, path, expected=2)
            self.assertEqual(self.git(repo, "for-each-ref", "refs/remotes"), "")
        ref = "refs/remotes/origin/main"
        self.git(repo, "symbolic-ref", ref, "refs/heads/main")
        reg("fetch-main", repo, expected=2)
        self.git(repo, "symbolic-ref", "--delete", ref)
        saved, = reg("fetch-main", repo)
        self.git(upstream, "branch", "-m", "other")
        reg("fetch-main", repo, expected=2)
        upstream.rename(self.base / "unavailable")
        reg("fetch-main", repo, expected=2)
        self.assertEqual(self.git(repo, "rev-parse", ref), saved["start_commit"])
        self.assertFalse(self.registry.exists())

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
