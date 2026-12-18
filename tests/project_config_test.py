#!/usr/bin/env python3
"""Exercise requirement-project snapshots and recovery against real Git repositories."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-client-projects/scripts/project_config.py"


class ProjectConfigTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.temp = Path(scratch.name).resolve()
        self.env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        self.root = self.temp / "requirements"
        self.root.mkdir()
        self.config = self.root / ".agent-client-project.json"
        self.main = self.repo("main")
        self.saved = self.git(self.main, "rev-parse", "HEAD")
        self.target = self.root / "sources" / "mobile"

    def git(self, path, *args):
        return subprocess.check_output(["git", "-C", str(path), *args], text=True, env=self.env).strip()

    def repo(self, name):
        path = self.temp / name
        path.mkdir()
        self.git(path, "init", "-q")
        self.git(path, "config", "user.name", "Project Config Test")
        self.git(path, "config", "user.email", "project-config@example.invalid")
        (path / "file.txt").write_text(name, encoding="utf-8")
        self.git(path, "add", "--", "file.txt")
        self.git(path, "commit", "-qm", "initial")
        return path

    def command(self, *args, expected=0):
        result = subprocess.run(
            ["python3", str(SCRIPT), *map(str, args)],
            text=True, capture_output=True, env=self.env,
        )
        self.assertEqual(result.returncode, expected, f"{result.stdout}\n{result.stderr}")
        return result

    def capture(self, *targets, expected=0, extra=()):
        relatives = [target.relative_to(self.root).as_posix() for target in targets]
        args = [arg for path in relatives for arg in ("--worktree", path)]
        return self.command(
            "capture", self.root, "--project", "Glasses Health", "--primary", relatives[0],
            *args, *extra, expected=expected,
        )

    def plan(self, expected=0):
        return json.loads(self.command("plan", self.root, expected=expected).stdout)["worktrees"]

    def add_branch(self, name="health"):
        self.git(self.main, "worktree", "add", "-qb", name, "--", str(self.target))
        return name

    def client_plan(self, client, expected=0):
        return json.loads(self.command("plan", self.root, "--client", client, expected=expected).stdout)

    def test_client_views_share_one_layout_and_preserve_explicit_primary(self):
        self.add_branch()
        other = self.repo("backend")
        service = self.root / "report service"
        self.git(other, "worktree", "add", "-qb", "health", "--", str(service))
        self.command("capture", self.root, "--project", "眼镜健康", "--primary", service.name,
                     "--worktree", "sources/mobile", "--worktree", service.name)
        before = self.config.read_bytes()
        self.assertNotIn("client_plan", json.loads(self.command("plan", self.root).stdout))
        folders = [str(self.target), str(service)]
        registered = [str(self.root), *folders]
        for client, target in (
            ("codex", {"project_name": "眼镜健康", "source_folders": registered,
                       "primary_folder": str(service)}),
            ("orca", {"workspace_name": "眼镜健康", "folder_root": str(self.root),
                      "attached_worktrees": folders, "layout_primary": str(service)}),
            ("workbuddy", {"group_name": "眼镜健康", "linked_folders": registered,
                           "primary_folder": str(service)}),
        ):
            with self.subTest(client=client):
                expected = {**target, "client": client, "requires_git_recovery": False}
                self.assertEqual(self.client_plan(client)["client_plan"], expected)
                self.assertEqual(self.client_plan(client)["client_plan"], expected)
        self.git(other, "worktree", "remove", "--", str(service))
        for client in ("codex", "orca", "workbuddy"):
            self.assertTrue(self.client_plan(client)["client_plan"]["requires_git_recovery"])
            self.assertFalse(service.exists())
        self.assertEqual(self.config.read_bytes(), before)

    def test_client_plans_do_not_trust_saved_registration_or_emit_after_conflict(self):
        self.add_branch()
        self.capture(self.target)
        config = json.loads(self.config.read_text())
        config["client_plan"] = {"client": "workbuddy", "linked_folders": [str(self.main)]}
        self.config.write_text(json.dumps(config))
        self.assertEqual(self.client_plan("workbuddy")["client_plan"]["linked_folders"],
                         [str(self.root), str(self.target)])
        shutil.rmtree(self.target)
        for client in ("codex", "orca", "workbuddy"):
            self.assertNotIn("client_plan", self.client_plan(client, expected=2))
        self.git(self.main, "worktree", "remove", "--", str(self.target))
        self.target.mkdir()
        for client in ("codex", "orca", "workbuddy"):
            self.assertNotIn("client_plan", self.client_plan(client, expected=2))

    def test_root_is_a_client_folder_only_and_worktrees_cannot_nest(self):
        self.add_branch()
        self.capture(self.target)
        config = json.loads(self.config.read_text())
        for client in ("codex", "orca", "workbuddy"):
            plan = self.client_plan(client)
            self.assertEqual(plan["worktrees"][0]["action"], "reuse")
            self.assertEqual(len(plan["worktrees"]), 1)
            self.assertEqual(plan["primary_worktree"], "sources/mobile")
            target = plan["client_plan"]
            if client == "orca":
                self.assertEqual(target["folder_root"], str(self.root))
                self.assertEqual(target["attached_worktrees"], [str(self.target)])
            else:
                key = "source_folders" if client == "codex" else "linked_folders"
                self.assertEqual(target[key], [str(self.root), str(self.target)])
                self.assertEqual(target["primary_folder"], str(self.target))
        for path in (".", "sources", "sources/mobile/nested", "SOURCES/Mobile"):
            bad_entry = {**config["worktrees"][0], "path": path, "branch": None}
            self.config.write_text(json.dumps({**config, "worktrees": [*config["worktrees"], bad_entry]}))
            for client in ("codex", "orca", "workbuddy"):
                with self.subTest(client=client, path=path):
                    result = self.command("plan", self.root, "--client", client, expected=2)
                    self.assertFalse(result.stdout)
                    self.assertRegex(result.stderr, "Invalid project-relative path|Overlapping project worktree")

    def test_workbuddy_alias_keeps_original_project_name(self):
        self.add_branch()
        self.command("capture", self.root, "--project", "Mobile/Health",
                     "--primary", "sources/mobile", "--worktree", "sources/mobile")
        original = self.config.read_bytes()
        args = ("plan", self.root, "--client", "workbuddy", "--group-name")
        for value in ("", "  ", "Mobile:Health"):
            self.command(*args, value, expected=2)
        for other in ((), ("--client", "orca"), ("--client", "codex")):
            self.command("plan", self.root, *other, "--group-name", "健康", expected=2)
        result = json.loads(self.command(*args, "健康").stdout)
        self.assertEqual(result["client_plan"]["group_name"], "健康")
        self.assertEqual(result["project_name"], "Mobile/Health")
        self.assertEqual(self.config.read_bytes(), original)

    def test_workbuddy_limits_are_target_specific(self):
        self.add_branch()
        self.capture(self.target)
        config = json.loads(self.config.read_text())
        for name in ("a" * 256, "a/b", "a\\b", "a:b", 'a"b', "a|b", "a?b", "a*b", "a<b", "a>b"):
            with self.subTest(name=name):
                config["project_name"] = name
                self.config.write_text(json.dumps(config))
                failure = self.command("plan", self.root, "--client", "workbuddy", expected=2)
                self.assertIn("Invalid WorkBuddy group name", failure.stderr)
        config["project_name"] = "a" * 255
        for i in range(1, 16):
            config["worktrees"].append({**config["worktrees"][0], "path": f"repo{i}", "branch": None})
        self.config.write_text(json.dumps(config))
        failure = self.command("plan", self.root, "--client", "workbuddy", expected=2)
        self.assertIn("16 folders", failure.stderr)
        self.assertEqual(len(self.client_plan("orca")["client_plan"]["attached_worktrees"]), 16)
        self.assertEqual(len(self.client_plan("codex")["client_plan"]["source_folders"]), 17)
        config["worktrees"].pop()
        self.config.write_text(json.dumps(config))
        folders = self.client_plan("workbuddy")["client_plan"]["linked_folders"]
        self.assertEqual(len(folders), 16)
        self.assertEqual(folders.count(str(self.root)), 1)

    def test_recovers_multi_repo_branches_and_detached_commit(self):
        branch = self.add_branch()
        second = self.repo("service main")
        second_target = self.root / "report service"
        second_commit = self.git(second, "rev-parse", "HEAD")
        self.git(second, "worktree", "add", "-qb", branch, "--", str(second_target))
        detached = self.root / "check detached"
        self.git(self.main, "worktree", "add", "-q", "--detach", "--", str(detached), self.saved)
        self.capture(self.target, second_target, detached)
        config = json.loads(self.config.read_text())
        self.assertEqual(config["primary_worktree"], "sources/mobile")
        self.assertEqual(
            [(row["main_worktree"], row["branch"], row["commit"]) for row in config["worktrees"]],
            [(str(self.main), branch, self.saved), (str(second), branch, second_commit),
             (str(self.main), None, self.saved)],
        )
        original = self.config.read_bytes()
        original_stat = self.config.stat()
        self.capture(self.target, second_target, detached)
        self.assertEqual(self.config.stat().st_mtime_ns, original_stat.st_mtime_ns)
        self.git(self.main, "worktree", "remove", "--", str(self.target))
        self.git(self.main, "branch", "-d", branch)
        self.git(second, "worktree", "remove", "--", str(second_target))
        self.git(self.main, "worktree", "remove", "--", str(detached))

        rows = self.plan()
        self.assertEqual([row["action"] for row in rows], ["create_branch", "checkout_branch", "detach"])
        self.assertEqual(self.config.read_bytes(), original)
        for row in rows:
            self.assertFalse((self.root / row["path"]).exists())
        self.git(self.main, "worktree", "add", "--no-track", "-b", branch, "--", str(self.target), rows[0]["recovery_commit"])
        self.git(second, "worktree", "add", "--", str(second_target), branch)
        self.git(self.main, "worktree", "add", "--detach", "--", str(detached), rows[2]["recovery_commit"])
        self.assertEqual([row["action"] for row in self.plan()], ["reuse"] * 3)
        self.assertEqual(self.config.read_bytes(), original)

    def test_stale_registration_and_advanced_branch(self):
        branch = self.add_branch()
        self.capture(self.target)
        self.git(self.target, "commit", "--allow-empty", "-qm", "advance")
        advanced = self.git(self.target, "rev-parse", "HEAD")
        shutil.rmtree(self.target)
        stale, = self.plan(expected=2)
        self.assertEqual(stale["action"], "stale_registration")
        self.assertEqual(stale["recovery_commit"], advanced)

        self.git(self.main, "worktree", "lock", "--", str(self.target))
        blocked, = self.plan(expected=2)
        self.assertIn("locked", blocked["reason"])
        self.git(self.main, "worktree", "unlock", "--", str(self.target))
        self.git(self.main, "worktree", "remove", "--", str(self.target))
        missing, = self.plan()
        self.assertEqual((missing["action"], missing["recovery_commit"]), ("checkout_branch", advanced))
        self.git(self.main, "worktree", "add", "--", str(self.target), branch)
        self.assertEqual(self.git(self.target, "rev-parse", "HEAD"), advanced)

    def test_preserves_layout_on_partial_capture_and_blocks_occupied_branch(self):
        branch = self.add_branch()
        detached = self.root / "detached"
        self.git(self.main, "worktree", "add", "-q", "--detach", "--", str(detached), self.saved)
        self.capture(self.target, detached)
        original = self.config.read_bytes()
        moved = self.temp / "moved"
        self.git(self.main, "worktree", "move", "--", str(self.target), str(moved))
        failure = self.capture(detached, expected=2)
        self.assertIn("layout differs", failure.stderr)
        self.assertEqual(self.config.read_bytes(), original)
        blocked, present = self.plan(expected=2)
        self.assertIn(str(moved), blocked["reason"])
        self.assertEqual(present["action"], "reuse")
        self.assertEqual(self.git(moved, "branch", "--show-current"), branch)
        self.capture(detached, extra=("--replace-layout",))
        self.assertEqual([row["path"] for row in self.plan()], ["detached"])

    def test_conflicting_paths_and_escaping_config(self):
        self.add_branch()
        self.capture(self.target)
        self.git(self.main, "worktree", "remove", "--", str(self.target))
        alias = self.target.with_name("Mobile")
        alias.mkdir()
        blocked, = self.plan(expected=2)
        self.assertIn("Path alias", blocked["reason"])
        alias.rmdir()
        self.target.symlink_to(self.temp, target_is_directory=True)
        blocked, = self.plan(expected=2)
        self.assertIn("Not an exact directory", blocked["reason"])
        self.target.unlink()

        # A target inside an unrelated repository would put one checkout inside another.
        self.git(self.target.parent, "init", "-q")
        blocked, = self.plan(expected=2)
        self.assertIn("inside another Git checkout", blocked["reason"])
        shutil.rmtree(self.target.parent / ".git")

        config = json.loads(self.config.read_text())
        config["worktrees"][0]["path"] = "../outside"
        self.config.write_text(json.dumps(config))
        result = self.command("plan", self.root, expected=2)
        self.assertIn("Invalid project-relative path", result.stderr)
        self.assertFalse((self.temp / "outside").exists())

    def test_records_nested_initialized_submodules_and_upstream(self):
        nested = self.repo("nested repository")
        child = self.repo("child repository")
        self.git(child, "-c", "protocol.file.allow=always", "submodule", "add", "--", str(nested), "nested child")
        self.git(child, "commit", "-qam", "nested submodule")
        self.git(self.main, "-c", "protocol.file.allow=always", "submodule", "add", "--", str(child), "module path")
        self.git(self.main, "commit", "-qam", "main submodule")
        self.git(self.main, "branch", "base-health")
        branch = self.add_branch()
        self.git(self.target, "branch", "--set-upstream-to=refs/heads/base-health", "--", branch)
        self.git(self.target, "-c", "protocol.file.allow=always", "submodule", "update", "--init", "--recursive")
        self.capture(self.target)
        row, = self.plan()
        self.assertEqual(row["upstream"], "refs/heads/base-health")
        self.assertEqual(row["initialized_submodules"], ["module path", "module path/nested child"])
        outer_head = self.git(self.target / "module path", "rev-parse", "HEAD")
        nested_head = self.git(self.target / "module path/nested child", "rev-parse", "HEAD")
        shutil.rmtree(self.target)
        self.git(self.main, "worktree", "remove", "--", str(self.target))
        self.git(self.main, "branch", "-d", branch)
        row, = self.plan()
        self.git(self.main, "worktree", "add", "--no-track", "-b", branch, "--", str(self.target), row["recovery_commit"])
        self.git(self.target, "branch", f"--set-upstream-to={row['upstream']}", "--", branch)
        for parent, name in [(self.target, "module path"), (self.target / "module path", "nested child")]:
            self.git(parent, "--literal-pathspecs", "-c", "protocol.file.allow=always",
                     "submodule", "update", "--init", "--checkout", "--", name)
        self.assertEqual(self.git(self.target / "module path", "rev-parse", "HEAD"), outer_head)
        self.assertEqual(self.git(self.target / "module path/nested child", "rev-parse", "HEAD"), nested_head)
        restored, = self.plan()
        self.assertEqual(restored["action"], "reuse")

    def test_rejects_config_symlink_without_replacing_its_target(self):
        self.add_branch()
        sentinel = self.temp / "existing.json"
        sentinel.write_text("keep me")
        self.config.symlink_to(sentinel)
        failure = self.capture(self.target, expected=2, extra=("--replace-layout",))
        self.assertIn("Invalid config file", failure.stderr)
        self.assertEqual(sentinel.read_text(), "keep me")
        self.assertTrue(self.config.is_symlink())

    def test_rejects_rewound_branch_and_missing_commit(self):
        branch = self.add_branch()
        self.git(self.target, "commit", "--allow-empty", "-qm", "snapshot tip")
        self.capture(self.target)
        self.git(self.main, "worktree", "remove", "--", str(self.target))
        self.git(self.main, "branch", "--force", branch, self.saved)
        blocked, = self.plan(expected=2)
        self.assertIn("no longer contains the saved commit", blocked["reason"])
        config = json.loads(self.config.read_text())
        config["worktrees"][0]["commit"] = "1" * len(self.saved)
        self.config.write_text(json.dumps(config))
        blocked, = self.plan(expected=2)
        self.assertIn("Saved commit is unavailable", blocked["reason"])
        self.assertFalse(self.target.exists())


if __name__ == "__main__":
    unittest.main()
