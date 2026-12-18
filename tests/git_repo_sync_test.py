#!/usr/bin/env python3
"""Behavioral contract for git-repo-sync through the public CLI and real Git."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "skills/git-repo-sync/scripts/repo_sync.py"
GIT = shutil.which("git")
assert GIT, "git must be available on PATH"

spec = importlib.util.spec_from_file_location("repo_sync", TOOL)
module = importlib.util.module_from_spec(spec)
assert spec is not None and spec.loader is not None
sys.modules["repo_sync"] = module
spec.loader.exec_module(module)


class Fixture:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.origin = root / "origin.git"
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.env.update(
            {
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_AUTHOR_NAME": "Repo Sync Test",
                "GIT_AUTHOR_EMAIL": "repo-sync@example.invalid",
                "GIT_COMMITTER_NAME": "Repo Sync Test",
                "GIT_COMMITTER_EMAIL": "repo-sync@example.invalid",
                "PYTHONDONTWRITEBYTECODE": "1",
            }
        )
        self.git_run(root, "init", "--quiet", "--bare", "--initial-branch=main", str(self.origin))
        self.a = self.clone("device-a")
        self.write(self.a, "f.txt", "base\n")
        self.git_run(self.a, "add", "f.txt")
        self.commit(self.a, "base")
        self.push(self.a, "main")
        self.b = self.clone("device-b")

    def git_run(
        self,
        cwd: Path,
        *args: str,
        check: bool = True,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            [GIT, "-C", str(cwd), *args],
            env=self.env if env is None else env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if check and result.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
        return result

    def clone(self, name: str) -> Path:
        target = self.root / name
        subprocess.run(
            [GIT, "clone", "--quiet", str(self.origin), str(target)],
            env=self.env,
            check=True,
            capture_output=True,
        )
        self.git_run(target, "config", "user.name", "Repo Sync Test")
        self.git_run(target, "config", "user.email", "repo-sync@example.invalid")
        self.git_run(target, "config", "core.autocrlf", "false")
        self.git_run(target, "config", "commit.gpgsign", "false")
        return target

    def write(self, repo: Path, name: str, content: str) -> None:
        path = repo / name
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)

    def commit(self, repo: Path, message: str, *, date: str | None = None) -> str:
        env = self.env if date is None else {**self.env, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
        self.git_run(repo, "commit", "--quiet", "-m", message, env=env)
        return self.git_run(repo, "rev-parse", "HEAD").stdout.strip()

    def push(self, repo: Path, branch: str, *, force: bool = False) -> None:
        args = ["push", "--quiet"]
        if force:
            args.append("--force")
        self.git_run(repo, *args, "origin", branch)

    def switch(self, repo: Path, branch: str, *, create: bool = False, start: str = "main") -> None:
        args = ["switch", "--quiet"]
        if create:
            args += ["-c", branch, start]
        else:
            args.append(branch)
        self.git_run(repo, *args)

    def branch(self, repo: Path, name: str, start: str) -> None:
        self.git_run(repo, "branch", name, start)

    def sha(self, repo: Path, ref: str) -> str:
        return self.git_run(repo, "rev-parse", ref).stdout.strip()

    def remote_heads(self) -> dict[str, str]:
        result = self.git_run(self.b, "ls-remote", "--heads", "origin")
        heads: dict[str, str] = {}
        for line in result.stdout.splitlines():
            sha, _, ref = line.partition("\t")
            if ref.startswith("refs/heads/"):
                heads[ref[len("refs/heads/"):]] = sha
        return heads

    def tool(
        self,
        repo: Path,
        command: str,
        *args: str,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(TOOL), command, "--repo", str(repo), *args],
            env=self.env if env is None else env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

    def tool_json(self, repo: Path, command: str, *args: str) -> dict:
        result = self.tool(repo, command, *args, "--json")
        self.assert_exit(result, 0)
        return json.loads(result.stdout)

    @staticmethod
    def assert_exit(result: subprocess.CompletedProcess[str], expected: int) -> None:
        if result.returncode != expected:
            raise AssertionError(
                f"expected exit {expected}, got {result.returncode}\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )

    def create_remote_branch(self, name: str, *, file: str | None = None, content: str = "") -> str:
        self.switch(self.a, name, create=True, start="main")
        if file:
            self.write(self.a, file, content)
            self.git_run(self.a, "add", file)
            self.commit(self.a, f"{name} commit")
        self.push(self.a, name)
        self.switch(self.a, "main")
        return self.sha(self.a, name)

    def fetch(self, repo: Path) -> None:
        self.git_run(repo, "fetch", "--quiet", "origin")

    def orphan_branch(self, repo: Path, name: str, *, file: str = "index.html") -> str:
        """Create a branch with no history in common with the default branch."""
        self.git_run(repo, "switch", "--quiet", "--orphan", name)
        for entry in repo.iterdir():
            if entry.name == ".git":
                continue
            if entry.is_dir():
                shutil.rmtree(entry)
            else:
                entry.unlink()
        self.write(repo, file, "site\n")
        self.git_run(repo, "add", file)
        self.commit(repo, f"{name} root")
        return self.sha(repo, name)


class RepoSyncCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="repo-sync-", ignore_cleanup_errors=True)
        self.addCleanup(self.temporary.cleanup)
        self.fx = Fixture(Path(self.temporary.name))

    def test_remote_delete_rejects_side_effecting_refspecs(self):
        fx = self.fx
        tip = fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        fx.branch(fx.b, "local-only", tip)
        fx.branch(fx.b, "topic", tip)
        fx.git_run(fx.b, "config", "--replace-all", "remote.origin.fetch",
                   "+refs/heads/topic:refs/heads/local-only")
        with self.assertRaises(module.Refusal):
            module.delete_remote_branch(module.Git(fx.b), "origin", "topic", tip)
        for target in ("remote", "all"):
            result = fx.tool(fx.b, "prune", "--target", target, "--branch", "topic", "--apply")
            fx.assert_exit(result, 2)
            self.assertIn("refspec", result.stderr)
            self.assertEqual(fx.sha(fx.b, "local-only"), tip)
            self.assertEqual(fx.sha(fx.b, "topic"), tip)
            self.assertEqual(fx.remote_heads()["topic"], tip)
            self.assertEqual(fx.git_run(fx.b, "for-each-ref", module.ARCHIVE_PREFIX).stdout, "")
        fx.git_run(fx.b, "config", "--replace-all", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
        for expected in (1, 0):
            result = fx.tool_json(fx.b, "prune", "--target", "remote", "--apply")
            self.assertEqual(len(result["deleted"]), expected)
            self.assertEqual(fx.sha(fx.b, "local-only"), tip)

    def test_local_history_overrides_do_not_change_merge_proof(self):
        fx = self.fx
        tip = fx.create_remote_branch("topic", file="new.txt", content="unmerged\n")
        fx.fetch(fx.b)
        fx.branch(fx.b, "topic", tip)
        default = fx.sha(fx.b, "HEAD")
        for mode in ("replace", "graft", "env"):
            env = fx.env
            graft = fx.b / ".git/info/grafts"
            if mode == "replace":
                fx.git_run(fx.b, "replace", "--graft", default, tip)
            else:
                if mode == "env":
                    graft = fx.root / "custom"
                    env = {**env, "GIT_GRAFT_FILE": str(graft)}
                graft.write_text(f"{default} {tip}\n")
            snapshot = json.loads(fx.tool(fx.b, "audit", "--json", env=env).stdout)
            for target in ("local", "remote"):
                record = next(r for r in snapshot[target+"_branches"] if r["name"] == "topic")
                self.assertFalse(record["merged"], mode)
            result = fx.tool(fx.b, "prune", "--target", "all", "--branch", "topic", "--apply", env=env)
            fx.assert_exit(result, 2)
            self.assertEqual(fx.remote_heads()["topic"], tip)
            self.assertEqual(fx.sha(fx.b, "topic"), tip)
            if mode == "replace":
                fx.git_run(fx.b, "replace", "-d", default)
            else:
                graft.unlink()

    def test_apply_requires_verified_live_default(self):
        fx = self.fx
        tip = fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        fx.branch(fx.b, "topic", tip)
        fx.git_run(fx.origin, "symbolic-ref", "HEAD", "refs/heads/missing")
        for flags in ([], ["--default-branch", "main"], ["--offline"]):
            refused = fx.tool(fx.b, "prune", "--apply", "--branch", "topic", *flags)
            fx.assert_exit(refused, 2)
            self.assertEqual(fx.sha(fx.b, "topic"), tip)
        fx.git_run(fx.origin, "symbolic-ref", "HEAD", "refs/heads/main")
        fx.assert_exit(fx.tool(fx.b, "prune", "--apply"), 0)
        self.assertEqual(fx.tool_json(fx.b, "prune", "--apply")["deleted"], [])

    def test_fetch_cannot_update_branches_or_prune_tags(self) -> None:
        fx = self.fx
        old = fx.sha(fx.b, "HEAD")
        fx.branch(fx.b, "local-only", old)
        fx.git_run(fx.b, "tag", "local-tag")
        new = fx.create_remote_branch("topic", file="topic.txt", content="remote\n")
        fx.git_run(fx.b, "config", "--add", "remote.origin.fetch",
                   "+refs/heads/topic:refs/heads/local-only")
        fx.git_run(fx.b, "config", "fetch.prune", "true")
        fx.git_run(fx.b, "config", "fetch.pruneTags", "true")
        for command, flags in (("audit", []), ("sync", []), ("prune", ["--target", "all"])):
            with self.subTest(command=command):
                fx.git_run(fx.b, "update-ref", "refs/heads/local-only", old)
                fx.git_run(fx.b, "tag", "-f", "local-tag", old)
                fx.tool_json(fx.b, command, *flags)
                self.assertEqual(fx.sha(fx.b, "refs/heads/local-only"), old)
                self.assertEqual(fx.sha(fx.b, "refs/tags/local-tag"), old)
                self.assertEqual(fx.sha(fx.b, "refs/remotes/origin/topic"), new)

    def test_prune_protects_current_branch_when_tag_has_same_name(self) -> None:
        fx = self.fx
        tip = fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        fx.git_run(fx.b, "switch", "--track", "origin/topic")
        fx.git_run(fx.b, "tag", "topic")
        result = fx.tool(fx.b, "prune", "--target", "all", "--branch", "topic", "--apply", "--json")
        fx.assert_exit(result, 2)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["deleted"], [])
        self.assertEqual(len(payload["skipped"]), 2)
        self.assertEqual(fx.sha(fx.b, "HEAD"), tip)
        self.assertEqual(fx.remote_heads()["topic"], tip)

    def test_remote_prune_refuses_a_different_or_multiple_push_urls(self) -> None:
        fx = self.fx
        tip = fx.create_remote_branch("topic")
        other = fx.root / "other.git"
        fx.git_run(fx.root, "clone", "--quiet", "--bare", str(fx.origin), str(other))
        for urls in ([other], [fx.origin, other]):
            with self.subTest(urls=urls):
                fx.git_run(fx.b, "config", "--unset-all", "remote.origin.pushurl", check=False)
                for url in urls:
                    fx.git_run(fx.b, "config", "--add", "remote.origin.pushurl", str(url))
                result = fx.tool(fx.b, "prune", "--target", "all", "--branch", "topic", "--apply")
                fx.assert_exit(result, 2)
                self.assertIn("push URL", result.stderr)
                self.assertEqual(fx.remote_heads()["topic"], tip)
                self.assertEqual(fx.sha(other, "refs/heads/topic"), tip)
                self.assertEqual(fx.git_run(fx.b, "for-each-ref", module.ARCHIVE_PREFIX).stdout, "")

    def test_remove_worktree_preserves_ignored_files_and_both_branch_refs(self) -> None:
        fx = self.fx
        tip = fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        path = fx.root / "topic-wt"
        fx.git_run(fx.b, "worktree", "add", "--track", "-b", "topic", str(path), "origin/topic")
        (fx.b / ".git/info/exclude").write_text("scratch.txt\n", encoding="utf-8")
        fx.write(path, "scratch.txt", "ignored user data\n")
        for _ in range(2):
            result = fx.tool(fx.b, "prune", "--target", "all", "--delete-worktree", "topic",
                             "--remove-worktree-dir", "--apply", "--json")
            fx.assert_exit(result, 2)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["deleted"], [])
            self.assertEqual(len(payload["skipped"]), 2)
            local = next(item for item in payload["skipped"] if item["target"] == "local")
            self.assertEqual(local["worktree_blocking_paths"], {"ignored": ["scratch.txt"]})
            self.assertEqual((path / "scratch.txt").read_text(), "ignored user data\n")
            self.assertEqual(fx.sha(path, "HEAD"), tip)
            self.assertEqual(fx.remote_heads()["topic"], tip)

    def test_multiple_checkouts_of_same_branch_are_protected(self) -> None:
        fx = self.fx
        tip = fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        first, second = fx.root / "first-wt", fx.root / "second-wt"
        fx.git_run(fx.b, "worktree", "add", "--track", "-b", "topic", str(first), "origin/topic")
        fx.git_run(fx.b, "worktree", "add", "--force", str(second), "topic")
        for args in (["--branch", "topic"], ["--delete-worktree", str(second), "--branch", "topic"]):
            with self.subTest(args=args):
                result = fx.tool(fx.b, "prune", "--target", "all", "--apply", "--json", *args)
                fx.assert_exit(result, 2)
                self.assertEqual(json.loads(result.stdout)["deleted"], [])
                for path in (first, second):
                    self.assertEqual(fx.git_run(path, "symbolic-ref", "HEAD").stdout.strip(), "refs/heads/topic")
                    self.assertEqual(fx.sha(path, "HEAD"), tip)
                self.assertEqual(fx.remote_heads()["topic"], tip)

    def test_reset_rewritten_refuses_unrepresented_merge_commits(self) -> None:
        fx = self.fx
        fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        fx.git_run(fx.b, "switch", "--track", "origin/topic")
        fx.git_run(fx.b, "switch", "-c", "side")
        fx.write(fx.b, "side.txt", "common patch\n")
        fx.git_run(fx.b, "add", "side.txt")
        fx.commit(fx.b, "common patch")
        fx.switch(fx.b, "topic")
        fx.git_run(fx.b, "merge", "--no-ff", "--no-commit", "side")
        fx.write(fx.b, "merge-only.txt", "unique merge content\n")
        fx.git_run(fx.b, "add", "merge-only.txt")
        local = fx.commit(fx.b, "merge with unique content")
        fx.switch(fx.b, "main")
        fx.switch(fx.a, "topic")
        fx.write(fx.a, "side.txt", "common patch\n")
        fx.git_run(fx.a, "add", "side.txt")
        fx.commit(fx.a, "equivalent patch from another device")
        fx.write(fx.a, "upstream.txt", "upstream only\n")
        fx.git_run(fx.a, "add", "upstream.txt")
        fx.commit(fx.a, "upstream work")
        fx.push(fx.a, "topic")
        for option in ("--reset-rewritten", "--rebase-current"):
            if option == "--rebase-current":
                fx.switch(fx.b, "topic")
            result = fx.tool(fx.b, "sync", "--apply", option, "--json")
            fx.assert_exit(result, 2)
            self.assertEqual(fx.sha(fx.b, "refs/heads/topic"), local)
            self.assertEqual(fx.git_run(fx.b, "for-each-ref", module.ARCHIVE_PREFIX).stdout, "")

    def test_sync_does_not_overwrite_ignored_files(self) -> None:
        fx = self.fx
        fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        fx.git_run(fx.b, "switch", "--track", "origin/topic")
        (fx.b / ".git/info/exclude").write_text("collision.txt\n", encoding="utf-8")
        fx.write(fx.b, "collision.txt", "ignored work\n")
        fx.switch(fx.a, "topic")
        fx.write(fx.a, "collision.txt", "upstream\n")
        fx.git_run(fx.a, "add", "collision.txt")
        fx.commit(fx.a, "upstream")
        fx.push(fx.a, "topic")
        for flags in ([], ["--rebase-current"]):
            with self.subTest(flags=flags):
                if flags:
                    fx.write(fx.b, "local.txt", "local\n")
                    fx.git_run(fx.b, "add", "local.txt")
                    fx.commit(fx.b, "local")
                before = fx.sha(fx.b, "HEAD")
                result = fx.tool(fx.b, "sync", "--apply", *flags)
                fx.assert_exit(result, 2)
                self.assertEqual(fx.sha(fx.b, "HEAD"), before)
                self.assertEqual((fx.b / "collision.txt").read_text(), "ignored work\n")

        (fx.b / "collision.txt").rename(fx.b / "saved.txt")
        result = fx.tool(fx.b, "sync", "--apply", "--rebase-current")
        fx.assert_exit(result, 0)
        self.assertEqual((fx.b / "saved.txt").read_text(), "ignored work\n")
        self.assertEqual(json.loads(fx.tool(fx.b, "sync", "--apply", "--json").stdout)["actions"], [])

    def test_sync_does_not_treat_whitespace_sensitive_patches_as_equivalent(self) -> None:
        fx = self.fx
        fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        fx.git_run(fx.b, "switch", "--track", "origin/topic")
        fx.write(fx.b, "f.txt", "print('a b')\n")
        fx.git_run(fx.b, "add", "f.txt")
        local = fx.commit(fx.b, "local")
        fx.switch(fx.b, "main")
        fx.switch(fx.a, "topic")
        fx.write(fx.a, "f.txt", "print('ab')\n")
        fx.git_run(fx.a, "add", "f.txt")
        fx.commit(fx.a, "upstream")
        fx.push(fx.a, "topic")

        blocked = fx.tool(fx.b, "sync", "--apply", "--reset-rewritten")
        fx.assert_exit(blocked, 2)
        self.assertEqual(fx.sha(fx.b, "refs/heads/topic"), local)
        self.assertEqual(fx.git_run(fx.b, "for-each-ref", module.ARCHIVE_PREFIX).stdout, "")
        fx.switch(fx.b, "topic")
        rebased = fx.tool(fx.b, "sync", "--apply", "--rebase-current")
        fx.assert_exit(rebased, 2)
        self.assertIn("conflicted and was aborted", rebased.stdout)
        self.assertEqual(fx.sha(fx.b, "HEAD"), local)
        self.assertEqual((fx.b / "f.txt").read_text(), "print('a b')\n")

    def test_restore_rejects_archive_with_inconsistent_tip(self) -> None:
        fx = self.fx
        old = fx.sha(fx.b, "HEAD")
        new = fx.create_remote_branch("topic", file="topic.txt", content="new\n")
        fx.fetch(fx.b)
        ref = f"{module.ARCHIVE_PREFIX}/topic/{old}"
        fx.git_run(fx.b, "update-ref", ref, new)
        result = fx.tool(fx.b, "restore", ref, "--branch", "recovered")
        fx.assert_exit(result, 1)
        self.assertNotEqual(fx.git_run(fx.b, "show-ref", "--verify", "--quiet",
                                     "refs/heads/recovered", check=False).returncode, 0)

    def test_clean_clone_has_no_findings(self) -> None:
        result = self.fx.tool(self.fx.b, "audit", "--json")
        self.fx.assert_exit(result, 0)
        snapshot = json.loads(result.stdout)
        self.assertEqual(snapshot["schema"], 1)
        self.assertEqual(snapshot["repo"]["default_branch"], "main")
        self.assertEqual(snapshot["summary"]["local_branches"], 1)
        self.assertEqual(snapshot["summary"]["remote_branches"], 1)
        self.assertEqual(snapshot["findings"], [])
        self.fx.assert_exit(self.fx.tool(self.fx.b, "audit", "--strict"), 0)

    def test_behind_branch_is_fast_forwarded_and_idempotent(self) -> None:
        self.fx.write(self.fx.a, "next.txt", "next\n")
        self.fx.git_run(self.fx.a, "add", "next.txt")
        self.fx.commit(self.fx.a, "next")
        self.fx.push(self.fx.a, "main")

        before = self.fx.tool_json(self.fx.b, "audit")
        main = next(item for item in before["local_branches"] if item["name"] == "main")
        self.assertEqual(main["status"], "behind")
        self.assertEqual(main["behind"], 1)

        first = self.fx.tool(self.fx.b, "sync", "--apply")
        self.fx.assert_exit(first, 0)
        self.assertEqual(self.fx.sha(self.fx.b, "main"), self.fx.remote_heads()["main"])

        second = self.fx.tool(self.fx.b, "sync", "--apply", "--json")
        self.fx.assert_exit(second, 0)
        self.assertEqual(json.loads(second.stdout)["actions"], [])

    def test_non_current_branch_fast_forwards_without_checkout(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        self.fx.switch(self.fx.a, "topic")
        self.fx.write(self.fx.a, "next.txt", "next\n")
        self.fx.git_run(self.fx.a, "add", "next.txt")
        self.fx.commit(self.fx.a, "next")
        self.fx.push(self.fx.a, "topic")
        self.fx.switch(self.fx.a, "main")
        head_before = self.fx.sha(self.fx.b, "HEAD")

        result = self.fx.tool(self.fx.b, "sync", "--apply", "--json")
        self.fx.assert_exit(result, 0)
        payload = json.loads(result.stdout)
        self.assertEqual([item["branch"] for item in payload["actions"]], ["topic"])
        self.assertEqual(payload["actions"][0]["method"], "update-ref")
        self.assertEqual(self.fx.sha(self.fx.b, "topic"), self.fx.remote_heads()["topic"])
        self.assertEqual(self.fx.sha(self.fx.b, "HEAD"), head_before)

    def test_sync_skips_branch_checked_out_in_another_worktree(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        worktree_path = self.fx.root / "wt-sync"
        self.fx.git_run(
            self.fx.b, "worktree", "add", "--quiet", str(worktree_path), "topic"
        )
        self.addCleanup(
            lambda: self.fx.git_run(
                self.fx.b, "worktree", "remove", "--force", str(worktree_path), check=False
            )
        )
        before = self.fx.sha(self.fx.b, "topic")

        self.fx.switch(self.fx.a, "topic")
        self.fx.write(self.fx.a, "remote.txt", "remote\n")
        self.fx.git_run(self.fx.a, "add", "remote.txt")
        self.fx.commit(self.fx.a, "remote")
        self.fx.push(self.fx.a, "topic")
        self.fx.switch(self.fx.a, "main")

        result = self.fx.tool(self.fx.b, "sync", "--apply", "--json")
        self.fx.assert_exit(result, 0)
        actions = json.loads(result.stdout)["actions"]
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]["status"], "skipped")
        self.assertIn("checked out in", actions[0]["reason"])
        self.assertEqual(self.fx.sha(self.fx.b, "topic"), before)

    def test_diverged_branch_is_not_rewritten_without_flag(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        self.fx.switch(self.fx.b, "topic")
        self.fx.write(self.fx.b, "local.txt", "local\n")
        self.fx.git_run(self.fx.b, "add", "local.txt")
        local_sha = self.fx.commit(self.fx.b, "local work")

        self.fx.switch(self.fx.a, "topic")
        self.fx.write(self.fx.a, "remote.txt", "remote\n")
        self.fx.git_run(self.fx.a, "add", "remote.txt")
        self.fx.commit(self.fx.a, "remote work")
        self.fx.push(self.fx.a, "topic")

        snapshot = self.fx.tool_json(self.fx.b, "audit")
        topic = next(item for item in snapshot["local_branches"] if item["name"] == "topic")
        self.assertEqual(topic["status"], "diverged")
        self.assertEqual((topic["ahead"], topic["behind"]), (1, 1))

        result = self.fx.tool(self.fx.b, "sync", "--apply")
        self.fx.assert_exit(result, 2)
        self.assertEqual(self.fx.sha(self.fx.b, "topic"), local_sha)
        self.assertEqual(self.fx.remote_heads()["topic"], self.fx.sha(self.fx.a, "topic"))

    def test_rebase_current_replays_and_archives(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        self.fx.switch(self.fx.b, "topic")
        self.fx.write(self.fx.b, "local.txt", "local\n")
        self.fx.git_run(self.fx.b, "add", "local.txt")
        old_sha = self.fx.commit(self.fx.b, "local work")
        self.fx.branch(self.fx.b, "local-copy", old_sha)
        self.fx.git_run(self.fx.b, "config", "rebase.updateRefs", "true")
        self.fx.switch(self.fx.a, "topic")
        self.fx.write(self.fx.a, "remote.txt", "remote\n")
        self.fx.git_run(self.fx.a, "add", "remote.txt")
        self.fx.commit(self.fx.a, "remote work")
        self.fx.push(self.fx.a, "topic")

        result = self.fx.tool(self.fx.b, "sync", "--apply", "--rebase-current")
        self.fx.assert_exit(result, 0)
        self.assertEqual(self.fx.sha(self.fx.b, "origin/topic"), self.fx.remote_heads()["topic"])
        self.assertEqual(self.fx.sha(self.fx.b, "topic^"), self.fx.sha(self.fx.b, "origin/topic"))
        archive = f"refs/repo-sync/archive/topic/{old_sha}"
        self.assertEqual(self.fx.sha(self.fx.b, archive), old_sha)
        self.assertEqual(self.fx.sha(self.fx.b, "refs/heads/local-copy"), old_sha)

    def test_rebase_conflict_aborts_and_restores(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        self.fx.switch(self.fx.b, "topic")
        self.fx.write(self.fx.b, "f.txt", "local change\n")
        self.fx.git_run(self.fx.b, "add", "f.txt")
        old_sha = self.fx.commit(self.fx.b, "local change")

        self.fx.switch(self.fx.a, "topic")
        self.fx.write(self.fx.a, "f.txt", "remote change\n")
        self.fx.git_run(self.fx.a, "add", "f.txt")
        self.fx.commit(self.fx.a, "remote change")
        self.fx.push(self.fx.a, "topic")

        result = self.fx.tool(self.fx.b, "sync", "--apply", "--rebase-current")
        self.fx.assert_exit(result, 2)
        self.assertEqual(self.fx.sha(self.fx.b, "topic"), old_sha)
        self.assertEqual(self.fx.git_run(self.fx.b, "status", "--porcelain").stdout, "")
        self.assertFalse((self.fx.b / ".git/rebase-merge").exists())
        self.assertFalse((self.fx.b / ".git/rebase-apply").exists())
        self.assertIn("conflicted and was aborted", result.stderr + result.stdout)
        self.assertEqual(
            self.fx.sha(self.fx.b, f"refs/repo-sync/archive/topic/{old_sha}"), old_sha
        )

    def test_tracked_changes_block_fast_forward(self) -> None:
        self.fx.write(self.fx.a, "next.txt", "next\n")
        self.fx.git_run(self.fx.a, "add", "next.txt")
        self.fx.commit(self.fx.a, "next")
        self.fx.push(self.fx.a, "main")
        self.fx.write(self.fx.b, "f.txt", "local edit\n")
        head = self.fx.sha(self.fx.b, "HEAD")

        result = self.fx.tool(self.fx.b, "sync", "--apply")
        self.fx.assert_exit(result, 2)
        self.assertEqual(self.fx.sha(self.fx.b, "HEAD"), head)
        self.assertEqual((self.fx.b / "f.txt").read_text(encoding="utf-8"), "local edit\n")

    def test_untracked_only_allows_fast_forward(self) -> None:
        self.fx.write(self.fx.a, "next.txt", "next\n")
        self.fx.git_run(self.fx.a, "add", "next.txt")
        self.fx.commit(self.fx.a, "next")
        self.fx.push(self.fx.a, "main")
        self.fx.write(self.fx.b, "scratch.txt", "keep\n")

        result = self.fx.tool(self.fx.b, "sync", "--apply")
        self.fx.assert_exit(result, 0)
        self.assertEqual(self.fx.sha(self.fx.b, "main"), self.fx.remote_heads()["main"])
        self.assertEqual((self.fx.b / "scratch.txt").read_text(encoding="utf-8"), "keep\n")

    def test_untracked_file_that_blocks_fast_forward_is_preserved(self) -> None:
        """An untracked file on the fast-forward path cannot be preserved silently.

        Git refuses the merge when the upstream commit adds the same path, so the
        documented rule is that the run fails with the file and the tip intact,
        not that the fast-forward succeeds.
        """
        old_sha = self.fx.sha(self.fx.b, "main")
        self.fx.write(self.fx.a, "clash.txt", "upstream\n")
        self.fx.git_run(self.fx.a, "add", "clash.txt")
        self.fx.commit(self.fx.a, "upstream adds clash.txt")
        self.fx.push(self.fx.a, "main")
        self.fx.write(self.fx.b, "clash.txt", "mine\n")

        result = self.fx.tool(self.fx.b, "sync", "--apply")
        self.fx.assert_exit(result, 2)
        self.assertEqual(self.fx.sha(self.fx.b, "main"), old_sha)
        self.assertEqual((self.fx.b / "clash.txt").read_text(encoding="utf-8"), "mine\n")
        self.assertIn("FAILED", result.stdout)

    def test_unrelated_history_branch_keeps_audit_usable(self) -> None:
        """An orphan branch such as gh-pages must not abort every command.

        ``git merge-tree`` exits 128 for unrelated histories, and that status
        cannot be told apart from a real failure. The branch is unmerged by
        definition, so it is reported as such while the rest of the audit keeps
        working for both the local and the remote record.
        """
        self.fx.orphan_branch(self.fx.a, "gh-pages")
        self.fx.push(self.fx.a, "gh-pages")
        self.fx.git_run(self.fx.a, "switch", "--quiet", "main")
        self.fx.orphan_branch(self.fx.b, "notes")
        self.fx.git_run(self.fx.b, "switch", "--quiet", "main")
        self.fx.fetch(self.fx.b)

        result = self.fx.tool(self.fx.b, "audit", "--json")
        self.fx.assert_exit(result, 0)
        snapshot = json.loads(result.stdout)
        local = {item["name"]: item for item in snapshot["local_branches"]}
        remote = {item["name"]: item for item in snapshot["remote_branches"]}
        for record in (local["notes"], remote["gh-pages"]):
            self.assertEqual(record["merge_state"], "unrelated")
            self.assertFalse(record["merged"])
        self.assertIn("no common ancestor", " ".join(remote["gh-pages"]["blockers"]))
        self.assertEqual(module.merge_label({"merge_state": "unrelated"}), "unrelated history")
        self.assertEqual(snapshot["repo"]["default_branch"], "main")

    def test_unrelated_history_branch_is_never_bulk_deleted(self) -> None:
        self.fx.orphan_branch(self.fx.a, "site")
        self.fx.push(self.fx.a, "site")
        self.fx.git_run(self.fx.a, "switch", "--quiet", "main")
        self.fx.fetch(self.fx.b)

        result = self.fx.tool(self.fx.b, "prune", "--target", "remote", "--apply")
        self.fx.assert_exit(result, 0)
        self.assertIn("site", self.fx.remote_heads())
        self.assertNotIn("repo-sync/archive/site/", result.stdout)

        # A selector that does not require merge containment must still skip it.
        stale = self.fx.tool(
            self.fx.b, "prune", "--target", "remote", "--stale-days", "0", "--apply"
        )
        self.fx.assert_exit(stale, 0)
        self.assertIn("site", self.fx.remote_heads())
        self.assertIn("no common ancestor", stale.stdout)
        self.assertNotIn("repo-sync/archive/site/", stale.stdout)

    def test_unrelated_history_branch_requires_name_and_allow_unmerged(self) -> None:
        self.fx.orphan_branch(self.fx.a, "site")
        self.fx.push(self.fx.a, "site")
        self.fx.git_run(self.fx.a, "switch", "--quiet", "main")
        self.fx.fetch(self.fx.b)

        named = self.fx.tool(
            self.fx.b, "prune", "--target", "remote", "--branch", "site", "--apply"
        )
        self.fx.assert_exit(named, 2)
        self.assertIn("site", self.fx.remote_heads())

        forced = self.fx.tool(
            self.fx.b,
            "prune",
            "--target",
            "remote",
            "--branch",
            "site",
            "--allow-unmerged",
            "--apply",
        )
        self.fx.assert_exit(forced, 0)
        self.assertNotIn("site", self.fx.remote_heads())
        self.assertIn("repo-sync/archive/site/", forced.stdout)

    def test_shallow_clone_cleanup_survives_unrelated_histories(self) -> None:
        """--allow-shallow must reach a decision, not crash on grafted histories.

        A depth-1 clone of two branches looks like two unrelated histories, so
        the documented override used to fail with exit 1 before classifying any
        branch. It now reports the branch as unmerged and leaves it alone.
        """
        self.fx.create_remote_branch("topic", file="topic.txt", content="topic\n")
        target = self.fx.root / "shallow"
        subprocess.run(
            [
                GIT,
                "clone",
                "--quiet",
                "--depth",
                "1",
                "--no-single-branch",
                self.fx.origin.as_uri(),
                str(target),
            ],
            env=self.fx.env,
            check=True,
            capture_output=True,
        )
        self.fx.git_run(target, "config", "user.name", "Repo Sync Test")
        self.fx.git_run(target, "config", "user.email", "repo-sync@example.invalid")
        self.assertEqual(self.fx.git_run(target, "rev-parse", "--is-shallow-repository").stdout.strip(), "true")

        refused = self.fx.tool(target, "prune", "--target", "remote", "--apply")
        self.fx.assert_exit(refused, 2)
        self.assertIn("shallow", refused.stderr)

        allowed = self.fx.tool(target, "prune", "--target", "remote", "--apply", "--allow-shallow")
        self.fx.assert_exit(allowed, 0)
        self.assertIn("topic", self.fx.remote_heads())

    def test_rewritten_upstream_is_detected_and_reset(self) -> None:
        self.fx.create_remote_branch("topic", file="topic.txt", content="topic\n")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        old_sha = self.fx.sha(self.fx.b, "topic")

        self.fx.switch(self.fx.a, "topic")
        self.fx.git_run(self.fx.a, "commit", "--quiet", "--amend", "-m", "topic reworded")
        self.fx.push(self.fx.a, "topic", force=True)

        snapshot = self.fx.tool_json(self.fx.b, "audit")
        topic = next(item for item in snapshot["local_branches"] if item["name"] == "topic")
        self.assertEqual(topic["status"], "rewritten-upstream")
        self.assertEqual(topic["unique_patches"], 0)

        blocked = self.fx.tool(self.fx.b, "sync", "--apply")
        self.fx.assert_exit(blocked, 2)
        self.assertEqual(self.fx.sha(self.fx.b, "topic"), old_sha)

        reset = self.fx.tool(self.fx.b, "sync", "--apply", "--reset-rewritten")
        self.fx.assert_exit(reset, 0)
        self.assertEqual(self.fx.sha(self.fx.b, "topic"), self.fx.remote_heads()["topic"])
        self.assertEqual(
            self.fx.sha(self.fx.b, f"refs/repo-sync/archive/topic/{old_sha}"), old_sha
        )

    def test_rebase_blocked_before_start_leaves_branch_intact(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        self.fx.switch(self.fx.b, "topic")
        self.fx.write(self.fx.b, "local.txt", "local\n")
        self.fx.git_run(self.fx.b, "add", "local.txt")
        old_sha = self.fx.commit(self.fx.b, "local work")

        self.fx.switch(self.fx.a, "topic")
        self.fx.write(self.fx.a, "extra.txt", "remote adds this file\n")
        self.fx.git_run(self.fx.a, "add", "extra.txt")
        self.fx.commit(self.fx.a, "remote adds extra")
        self.fx.push(self.fx.a, "topic")

        # An untracked file at the same path makes git refuse before rebasing.
        self.fx.write(self.fx.b, "extra.txt", "untracked local copy\n")

        result = self.fx.tool(self.fx.b, "sync", "--apply", "--rebase-current")
        self.fx.assert_exit(result, 2)
        self.assertEqual(self.fx.sha(self.fx.b, "topic"), old_sha)
        self.assertFalse((self.fx.b / ".git/rebase-merge").exists())
        self.assertFalse((self.fx.b / ".git/rebase-apply").exists())
        combined = result.stdout + result.stderr
        self.assertNotIn("resolve the rebase", combined)
        self.assertIn("nothing to abort", combined)
        self.assertEqual(
            (self.fx.b / "extra.txt").read_text(encoding="utf-8"), "untracked local copy\n"
        )

    def test_squash_merged_remote_branch_is_deleted_with_archive(self) -> None:
        self.fx.create_remote_branch("squashed", file="squashed.txt", content="squashed\n")
        topic_sha = self.fx.sha(self.fx.a, "squashed")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--squash", "squashed")
        self.fx.commit(self.fx.a, "squash merge")
        self.fx.push(self.fx.a, "main")

        snapshot = self.fx.tool_json(self.fx.b, "audit")
        remote = next(item for item in snapshot["remote_branches"] if item["name"] == "squashed")
        self.assertTrue(remote["merged"])
        self.assertEqual(remote["merge_state"], "noop")

        result = self.fx.tool(self.fx.b, "prune", "--target", "remote", "--apply")
        self.fx.assert_exit(result, 0)
        self.assertNotIn("squashed", self.fx.remote_heads())
        self.assertEqual(
            self.fx.sha(self.fx.b, f"refs/repo-sync/archive/squashed/{topic_sha}"), topic_sha
        )
        tracking = self.fx.git_run(
            self.fx.b, "show-ref", "--verify", "--quiet", "refs/remotes/origin/squashed", check=False
        )
        self.assertNotEqual(tracking.returncode, 0)
        again = self.fx.tool(self.fx.b, "prune", "--target", "remote", "--apply", "--json")
        self.fx.assert_exit(again, 0)
        self.assertEqual(json.loads(again.stdout)["deleted"], [])

    def test_reverted_squash_branch_is_not_deleted(self) -> None:
        self.fx.create_remote_branch("reverted", file="reverted.txt", content="reverted\n")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--squash", "reverted")
        squash = self.fx.commit(self.fx.a, "squash merge")
        self.fx.git_run(self.fx.a, "revert", "--no-edit", squash)
        self.fx.push(self.fx.a, "main")

        snapshot = self.fx.tool_json(self.fx.b, "audit")
        remote = next(item for item in snapshot["remote_branches"] if item["name"] == "reverted")
        self.assertFalse(remote["merged"])
        self.assertEqual(remote["merge_state"], "changes")

        result = self.fx.tool(self.fx.b, "prune", "--target", "remote", "--apply", "--json")
        self.fx.assert_exit(result, 0)
        self.assertEqual(json.loads(result.stdout)["deleted"], [])
        self.assertIn("reverted", self.fx.remote_heads())

    def test_local_prune_archives_and_restore_recreates(self) -> None:
        self.fx.create_remote_branch("merged-a", file="a.txt", content="a\n")
        a_sha = self.fx.sha(self.fx.a, "merged-a")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "merged-a", "-m", "merge a")
        self.fx.push(self.fx.a, "main")

        self.fx.create_remote_branch("squashed-b", file="b.txt", content="b\n")
        b_sha = self.fx.sha(self.fx.a, "squashed-b")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--squash", "squashed-b")
        self.fx.commit(self.fx.a, "squash b")
        self.fx.push(self.fx.a, "main")

        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "merged-a", "origin/merged-a")
        self.fx.branch(self.fx.b, "squashed-b", "origin/squashed-b")

        result = self.fx.tool(self.fx.b, "prune", "--target", "local", "--apply")
        self.fx.assert_exit(result, 0)
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertNotIn("merged-a", branches)
        self.assertNotIn("squashed-b", branches)
        self.assertEqual(
            self.fx.sha(self.fx.b, f"refs/repo-sync/archive/merged-a/{a_sha}"), a_sha
        )

        archive = self.fx.tool_json(self.fx.b, "archive")
        self.assertGreaterEqual(len(archive["archives"]), 2)
        restored = self.fx.tool(self.fx.b, "restore", "squashed-b", "--json")
        self.fx.assert_exit(restored, 0)
        payload = json.loads(restored.stdout)
        self.assertEqual(payload["branch"], "squashed-b")
        self.assertEqual(self.fx.sha(self.fx.b, "squashed-b"), b_sha)

        duplicate = self.fx.tool(self.fx.b, "restore", "squashed-b")
        self.fx.assert_exit(duplicate, 1)
        self.assertIn("already exists", duplicate.stderr)

    def test_prune_protects_protected_and_current_but_releases_clean_worktree(self) -> None:
        self.fx.create_remote_branch("develop")
        self.fx.create_remote_branch("worktree-topic", file="w.txt", content="w\n")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "worktree-topic", "-m", "merge w")
        self.fx.push(self.fx.a, "main")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "develop", "origin/develop")
        self.fx.branch(self.fx.b, "worktree-topic", "origin/worktree-topic")

        worktree_path = self.fx.root / "wt"
        self.fx.git_run(
            self.fx.b, "worktree", "add", "--quiet", str(worktree_path), "worktree-topic"
        )
        self.addCleanup(
            lambda: self.fx.git_run(
                self.fx.b, "worktree", "remove", "--force", str(worktree_path), check=False
            )
        )
        tip = self.fx.sha(self.fx.b, "worktree-topic")

        result = self.fx.tool(self.fx.b, "prune", "--target", "local", "--apply", "--json")
        self.fx.assert_exit(result, 0)
        payload = json.loads(result.stdout)
        deleted = {item["name"]: item for item in payload["deleted"]}
        self.assertEqual(sorted(deleted), ["worktree-topic"])
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertIn("main", branches)
        self.assertIn("develop", branches)
        self.assertNotIn("worktree-topic", branches)
        # The clean checkout is detached at the archived tip, not left unborn.
        self.assertEqual(
            self.fx.git_run(worktree_path, "symbolic-ref", "-q", "HEAD", check=False).returncode, 1
        )
        self.assertEqual(self.fx.sha(worktree_path, "HEAD"), tip)
        self.assertEqual((worktree_path / "w.txt").read_text(encoding="utf-8"), "w\n")

    def test_worktree_with_uncommitted_changes_blocks_prune(self) -> None:
        self.fx.create_remote_branch("held", file="h.txt", content="h\n")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "held", "-m", "merge held")
        self.fx.push(self.fx.a, "main")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "held", "origin/held")

        worktree_path = self.fx.root / "dirty-wt"
        self.fx.git_run(self.fx.b, "worktree", "add", "--quiet", str(worktree_path), "held")
        self.addCleanup(
            lambda: self.fx.git_run(
                self.fx.b, "worktree", "remove", "--force", str(worktree_path), check=False
            )
        )
        self.fx.write(worktree_path, "h.txt", "uncommitted\n")

        result = self.fx.tool(self.fx.b, "prune", "--target", "all", "--apply", "--json")
        self.fx.assert_exit(result, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["deleted"], [])
        skipped = {item["target"]: item for item in payload["skipped"]}
        for target in ("local", "remote"):
            self.assertIn("uncommitted change", " ".join(skipped[target]["blockers"]))
        self.assertIn("held", self.fx.remote_heads())
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertIn("held", branches)
        self.assertEqual((worktree_path / "h.txt").read_text(encoding="utf-8"), "uncommitted\n")

    def test_repository_stash_blocks_prune_of_worktree_branch(self) -> None:
        self.fx.create_remote_branch("held", file="h.txt", content="h\n")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "held", "-m", "merge held")
        self.fx.push(self.fx.a, "main")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "held", "origin/held")

        worktree_path = self.fx.root / "stash-wt"
        self.fx.git_run(self.fx.b, "worktree", "add", "--quiet", str(worktree_path), "held")
        self.addCleanup(
            lambda: self.fx.git_run(
                self.fx.b, "worktree", "remove", "--force", str(worktree_path), check=False
            )
        )
        self.fx.write(self.fx.b, "f.txt", "stashed\n")
        self.fx.git_run(self.fx.b, "stash", "push", "--quiet")

        result = self.fx.tool(self.fx.b, "prune", "--target", "local", "--apply", "--json")
        self.fx.assert_exit(result, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["deleted"], [])
        blockers = payload["skipped"][0]["blockers"]
        self.assertTrue(any("stash" in blocker for blocker in blockers))
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertIn("held", branches)

    def test_untracked_files_do_not_hold_a_worktree_branch(self) -> None:
        self.fx.create_remote_branch("held", file="h.txt", content="h\n")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "held", "-m", "merge held")
        self.fx.push(self.fx.a, "main")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "held", "origin/held")

        worktree_path = self.fx.root / "scratch-wt"
        self.fx.git_run(self.fx.b, "worktree", "add", "--quiet", str(worktree_path), "held")
        self.addCleanup(
            lambda: self.fx.git_run(
                self.fx.b, "worktree", "remove", "--force", str(worktree_path), check=False
            )
        )
        self.fx.write(worktree_path, "scratch.txt", "notes\n")

        result = self.fx.tool(self.fx.b, "prune", "--target", "local", "--apply")
        self.fx.assert_exit(result, 0)
        self.assertIn("DELETED", result.stdout)
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertNotIn("held", branches)
        # Untracked files survive detachment.
        self.assertEqual((worktree_path / "scratch.txt").read_text(encoding="utf-8"), "notes\n")

    def test_removed_worktree_directory_still_allows_prune(self) -> None:
        self.fx.create_remote_branch("held", file="h.txt", content="h\n")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "held", "-m", "merge held")
        self.fx.push(self.fx.a, "main")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "held", "origin/held")

        worktree_path = self.fx.root / "gone-wt"
        self.fx.git_run(self.fx.b, "worktree", "add", "--quiet", str(worktree_path), "held")
        # A checkout whose directory vanished is only a stale record: there is
        # nothing to detach, and refusing to delete the branch would leave it
        # prunable forever.
        shutil.rmtree(worktree_path)
        self.addCleanup(
            lambda: self.fx.git_run(self.fx.b, "worktree", "prune", check=False)
        )

        result = self.fx.tool(self.fx.b, "prune", "--target", "local", "--apply")
        self.fx.assert_exit(result, 0)
        self.assertIn("DELETED", result.stdout)
        self.assertNotIn("worktree detached", result.stdout)
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertNotIn("held", branches)

    def test_locked_worktree_is_held_even_when_its_directory_is_unavailable(self) -> None:
        fx = self.fx
        local = fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        path = fx.root / "portable"
        unavailable = fx.root / "unmounted"
        fx.git_run(fx.b, "worktree", "add", "--lock", "--track", "-b", "topic", str(path), "origin/topic")
        path.rename(unavailable)
        fx.write(fx.a, "ahead.txt", "advance\n")
        fx.git_run(fx.a, "add", "ahead.txt")
        tip = fx.commit(fx.a, "advance")
        fx.git_run(fx.a, "push", "origin", "main", "main:refs/heads/topic")
        synced = fx.tool_json(fx.b, "sync", "--apply")
        action = next(item for item in synced["actions"] if item["branch"] == "topic")
        self.assertEqual(action["status"], "skipped")
        self.assertEqual(fx.sha(fx.b, "refs/heads/topic"), local)
        prune_args = ("--target", "all", "--branch", "topic", "--apply")
        refused = fx.tool(fx.b, "prune", *prune_args, "--json")
        fx.assert_exit(refused, 2)
        payload = json.loads(refused.stdout)
        self.assertEqual(payload["deleted"], [])
        self.assertEqual(len(payload["skipped"]), 2)
        self.assertIn("locked worktree", str(payload["skipped"]))
        self.assertEqual(fx.remote_heads()["topic"], tip)
        self.assertEqual(fx.git_run(fx.b, "for-each-ref", module.ARCHIVE_PREFIX).stdout, "")

        unavailable.rename(path)
        fx.git_run(fx.b, "worktree", "unlock", str(path))
        deleted = fx.tool_json(fx.b, "prune", *prune_args)
        self.assertEqual([item["target"] for item in deleted["deleted"]], ["local", "remote"])
        self.assertEqual(fx.sha(path, "HEAD"), local)
        self.assertEqual(fx.tool_json(fx.b, "prune", "--target", "all", "--apply")["deleted"], [])

    def prepare_worktrees(self, names: list[str]) -> dict[str, Path]:
        """One merged branch per name, each checked out in its own worktree."""
        for name in names:
            self.fx.create_remote_branch(name, file=f"{name}.txt", content=f"{name}\n")
            self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", name, "-m", f"merge {name}")
        self.fx.push(self.fx.a, "main")
        self.fx.fetch(self.fx.b)
        paths: dict[str, Path] = {}
        for name in names:
            self.fx.branch(self.fx.b, name, f"origin/{name}")
            path = self.fx.root / f"wt-{name}"
            self.fx.git_run(self.fx.b, "worktree", "add", "--quiet", str(path), name)
            self.addCleanup(
                lambda target=path: self.fx.git_run(
                    self.fx.b, "worktree", "remove", "--force", str(target), check=False
                )
            )
            paths[name] = path
        return paths

    def test_delete_worktree_selector_releases_only_named_checkouts(self) -> None:
        paths = self.prepare_worktrees(["alpha", "beta", "gamma"])

        result = self.fx.tool(
            self.fx.b,
            "prune",
            "--target",
            "local",
            "--apply",
            "--delete-worktree",
            str(paths["beta"]),
            "--json",
        )
        self.fx.assert_exit(result, 0)
        payload = json.loads(result.stdout)
        self.assertEqual([item["name"] for item in payload["deleted"]], ["beta"])
        skipped = {item["name"]: " ".join(item["blockers"]) for item in payload["skipped"]}
        for name in ("alpha", "gamma"):
            self.assertIn("not selected by --delete-worktree", skipped[name])
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertIn("alpha", branches)
        self.assertIn("gamma", branches)
        self.assertNotIn("beta", branches)
        # The checkouts nobody named keep following their own branches.
        for name in ("alpha", "gamma"):
            self.assertEqual(
                self.fx.git_run(paths[name], "symbolic-ref", "--short", "HEAD").stdout.strip(), name
            )
        # The released one is detached at the archived tip, not left unborn.
        self.assertEqual(
            self.fx.git_run(paths["beta"], "symbolic-ref", "-q", "HEAD", check=False).returncode, 1
        )
        self.assertEqual((paths["beta"] / "beta.txt").read_text(encoding="utf-8"), "beta\n")

    def test_delete_worktree_selector_holds_remote_branches_too(self) -> None:
        self.prepare_worktrees(["alpha", "beta"])

        result = self.fx.tool(
            self.fx.b, "prune", "--target", "all", "--apply", "--delete-worktree", "alpha", "--json"
        )
        self.fx.assert_exit(result, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(
            sorted((item["target"], item["name"]) for item in payload["deleted"]),
            [("local", "alpha"), ("remote", "alpha")],
        )
        skipped = {(item["target"], item["name"]): item for item in payload["skipped"]}
        for target in ("local", "remote"):
            self.assertIn(
                "not selected by --delete-worktree",
                " ".join(skipped[(target, "beta")]["blockers"]),
            )
        self.assertIn("beta", self.fx.remote_heads())

    def test_keep_worktree_selector_holds_a_clean_checkout(self) -> None:
        paths = self.prepare_worktrees(["alpha", "beta"])

        audit = self.fx.tool(self.fx.b, "audit", "--keep-worktree", "alpha", "--json")
        self.fx.assert_exit(audit, 0)
        kept = {
            item["name"]: " ".join(item["blockers"])
            for item in json.loads(audit.stdout)["local_branches"]
        }
        self.assertIn("kept by --keep-worktree", kept["alpha"])
        self.assertEqual(kept["beta"], "")

        result = self.fx.tool(
            self.fx.b, "prune", "--target", "local", "--apply", "--keep-worktree", "alpha", "--json"
        )
        self.fx.assert_exit(result, 0)
        payload = json.loads(result.stdout)
        self.assertEqual([item["name"] for item in payload["deleted"]], ["beta"])
        blocked = {item["name"]: " ".join(item["blockers"]) for item in payload["skipped"]}
        self.assertIn("kept by --keep-worktree", blocked["alpha"])
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertIn("alpha", branches)
        self.assertNotIn("beta", branches)
        self.assertEqual(
            self.fx.git_run(paths["alpha"], "symbolic-ref", "--short", "HEAD").stdout.strip(), "alpha"
        )

    def test_remove_worktree_dir_removes_only_the_named_checkout(self) -> None:
        paths = self.prepare_worktrees(["alpha", "beta"])
        alpha = paths["alpha"].resolve()

        result = self.fx.tool(
            self.fx.b,
            "prune",
            "--target",
            "local",
            "--apply",
            "--delete-worktree",
            "alpha",
            "--remove-worktree-dir",
        )
        self.fx.assert_exit(result, 0)
        # Git reports the checkout path with forward slashes even on Windows.
        self.assertIn(f"worktree removed at {alpha.as_posix()}", result.stdout)
        self.assertFalse(paths["alpha"].exists())
        self.assertTrue(paths["beta"].exists())
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertNotIn("alpha", branches)
        self.assertIn("beta", branches)

    def test_remove_worktree_dir_refuses_untracked_files(self) -> None:
        paths = self.prepare_worktrees(["alpha"])
        self.fx.write(paths["alpha"], "notes.txt", "keep me\n")

        result = self.fx.tool(
            self.fx.b,
            "prune",
            "--target",
            "local",
            "--apply",
            "--delete-worktree",
            "alpha",
            "--remove-worktree-dir",
        )
        self.fx.assert_exit(result, 2)
        # Refused while planning, before anything is archived or deleted.
        self.assertIn("SKIP", result.stdout)
        self.assertIn("untracked file", result.stdout)
        self.assertNotIn("DELETED", result.stdout)
        # Neither the checkout nor the branch is removed when the directory refuses.
        self.assertEqual((paths["alpha"] / "notes.txt").read_text(encoding="utf-8"), "keep me\n")
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertIn("alpha", branches)

    def test_worktree_removal_plan_reports_all_file_categories(self) -> None:
        path = self.prepare_worktrees(["alpha"])["alpha"]
        self.fx.git_run(path, "mv", "f.txt", "renamed file.txt")
        self.fx.write(path, "local notes.txt", "untracked\n")
        (self.fx.b / ".git/info/exclude").write_text("/build output/\n", encoding="utf-8")
        (path / "build output").mkdir()
        self.fx.write(path, "build output/index.js", "ignored\n")

        args = ("--target", "local", "--branch", "alpha", "--delete-worktree", "alpha",
                "--remove-worktree-dir")
        payload = self.fx.tool_json(self.fx.b, "prune", *args)
        item, = payload["plan"]
        self.assertEqual(item["action"], "skip")
        expected = {
            "tracked": ["renamed file.txt"],
            "untracked": ["local notes.txt"],
            "ignored": ["build output/"],
        }
        self.assertEqual(item["worktree_blocking_paths"], expected)

        preview = self.fx.tool(self.fx.b, "prune", *args)
        self.fx.assert_exit(preview, 0)
        for category, paths in expected.items():
            self.assertIn(f"{category}: {json.dumps(paths[0])}", preview.stdout)
        self.assertTrue(path.is_dir())
        self.assertEqual(self.fx.git_run(path, "symbolic-ref", "--short", "HEAD").stdout.strip(), "alpha")
        self.assertEqual(self.fx.git_run(self.fx.b, "for-each-ref", module.ARCHIVE_PREFIX).stdout, "")

    def test_unmatched_worktree_selector_is_refused(self) -> None:
        self.prepare_worktrees(["alpha"])

        for option in ("--delete-worktree", "--keep-worktree"):
            result = self.fx.tool(
                self.fx.b, "prune", "--target", "local", "--apply", option, "ghost"
            )
            self.fx.assert_exit(result, 2)
            self.assertIn("matched no worktree", result.stderr)
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertIn("alpha", branches)

    def test_worktree_selector_flags_are_validated(self) -> None:
        paths = self.prepare_worktrees(["alpha"])

        conflict = self.fx.tool(
            self.fx.b,
            "prune",
            "--keep-worktree",
            "alpha",
            "--delete-worktree",
            str(paths["alpha"]),
            "--apply",
        )
        self.fx.assert_exit(conflict, 2)
        self.assertIn("same worktree", conflict.stderr)

        missing = self.fx.tool(self.fx.b, "prune", "--remove-worktree-dir", "--apply")
        self.fx.assert_exit(missing, 2)
        self.assertIn("--delete-worktree", missing.stderr)

        remote = self.fx.tool(
            self.fx.b,
            "prune",
            "--target",
            "remote",
            "--delete-worktree",
            "alpha",
            "--remove-worktree-dir",
        )
        self.fx.assert_exit(remote, 2)
        self.assertIn("local branches", remote.stderr)

    def test_worktree_selector_accepts_same_inode_aliases(self) -> None:
        paths = self.prepare_worktrees(["alpha"])
        path = paths["alpha"]
        candidates = []
        alias = self.fx.root / "alias"
        try:
            alias.symlink_to(path, target_is_directory=True)
        except OSError:
            pass
        else:
            candidates.append(alias)
        case_alias = path.with_name(path.name.upper())
        if case_alias.exists() and case_alias.samefile(path):
            candidates.append(case_alias)
        if not candidates:
            self.skipTest("filesystem has neither a case-insensitive alias nor usable symlinks")
        for candidate in candidates:
            audit = self.fx.tool_json(self.fx.b, "audit", "--keep-worktree", str(candidate))
            record = next(item for item in audit["local_branches"] if item["name"] == "alpha")
            self.assertIn("kept by --keep-worktree", " ".join(record["blockers"]))
            conflict = self.fx.tool(self.fx.b, "prune", "--apply",
                                    "--keep-worktree", str(candidate), "--delete-worktree", "alpha")
            self.fx.assert_exit(conflict, 2)
            self.assertIn("same worktree", conflict.stderr)
            self.assertTrue(path.is_dir())

    def test_custom_default_branch_is_protected_from_prune(self) -> None:
        self.fx.create_remote_branch("production")
        self.fx.git_run(self.fx.origin, "symbolic-ref", "HEAD", "refs/heads/production")
        self.fx.create_remote_branch("feature", file="feature.txt", content="feature\n")
        self.fx.switch(self.fx.a, "production")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "feature", "-m", "merge feature")
        self.fx.push(self.fx.a, "production")
        self.fx.switch(self.fx.a, "main")

        snapshot = self.fx.tool_json(self.fx.b, "audit")
        self.assertEqual(snapshot["repo"]["default_branch"], "production")
        production = next(
            item for item in snapshot["remote_branches"] if item["name"] == "production"
        )
        self.assertTrue(production["protected"])
        feature = next(item for item in snapshot["remote_branches"] if item["name"] == "feature")
        self.assertTrue(feature["cleanup_candidate"])

        result = self.fx.tool(self.fx.b, "prune", "--target", "remote", "--apply", "--json")
        self.fx.assert_exit(result, 0)
        self.assertEqual([item["name"] for item in json.loads(result.stdout)["deleted"]], ["feature"])
        self.assertIn("production", self.fx.remote_heads())

        explicit = self.fx.tool(
            self.fx.b,
            "prune",
            "--target",
            "remote",
            "--branch",
            "production",
            "--allow-unmerged",
            "--apply",
        )
        self.fx.assert_exit(explicit, 2)
        self.assertIn("production", self.fx.remote_heads())

    def test_default_branch_override_keeps_detected_default_protected(self) -> None:
        self.fx.create_remote_branch("production")
        self.fx.git_run(self.fx.origin, "symbolic-ref", "HEAD", "refs/heads/production")
        self.fx.create_remote_branch("feature", file="feature.txt", content="feature\n")
        self.fx.switch(self.fx.a, "production")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "feature", "-m", "merge feature")
        self.fx.push(self.fx.a, "production")
        self.fx.git_run(self.fx.a, "push", "--quiet", "origin", "production:main")
        self.fx.switch(self.fx.a, "main")

        snapshot = self.fx.tool_json(self.fx.b, "audit", "--default-branch", "main")
        self.assertEqual(snapshot["repo"]["default_branch"], "main")
        self.assertEqual(snapshot["repo"]["detected_default_branch"], "production")
        production = next(
            item for item in snapshot["remote_branches"] if item["name"] == "production"
        )
        self.assertTrue(production["protected"])

        result = self.fx.tool(
            self.fx.b, "prune", "--target", "remote", "--default-branch", "main", "--apply", "--json"
        )
        self.fx.assert_exit(result, 0)
        deleted = [item["name"] for item in json.loads(result.stdout)["deleted"]]
        self.assertEqual(deleted, ["feature"])
        self.assertIn("production", self.fx.remote_heads())

    def test_remote_prune_protects_current_and_releases_clean_worktree(self) -> None:
        self.fx.create_remote_branch("topic", file="t.txt", content="t\n")
        self.fx.create_remote_branch("held", file="h.txt", content="h\n")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "topic", "-m", "merge topic")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "held", "-m", "merge held")
        self.fx.push(self.fx.a, "main")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        self.fx.branch(self.fx.b, "held", "origin/held")
        self.fx.switch(self.fx.b, "topic")

        worktree_path = self.fx.root / "remote-wt"
        self.fx.git_run(self.fx.b, "worktree", "add", "--quiet", str(worktree_path), "held")
        self.addCleanup(
            lambda: self.fx.git_run(
                self.fx.b, "worktree", "remove", "--force", str(worktree_path), check=False
            )
        )

        result = self.fx.tool(self.fx.b, "prune", "--target", "remote", "--apply", "--json")
        self.fx.assert_exit(result, 0)
        deleted = [item["name"] for item in json.loads(result.stdout)["deleted"]]
        self.assertEqual(deleted, ["held"])
        heads = self.fx.remote_heads()
        self.assertIn("topic", heads)
        self.assertNotIn("held", heads)
        # Remote deletion is not a local one: the checkout keeps its branch.
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertIn("held", branches)
        self.assertEqual(
            self.fx.git_run(worktree_path, "symbolic-ref", "-q", "HEAD").stdout.strip(),
            "refs/heads/held",
        )

    def test_unmerged_branch_requires_explicit_selection_and_flag(self) -> None:
        self.fx.create_remote_branch("unmerged", file="u.txt", content="u\n")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "unmerged", "origin/unmerged")

        bulk = self.fx.tool(self.fx.b, "prune", "--target", "local", "--merged", "--apply")
        self.fx.assert_exit(bulk, 0)
        self.assertIn(
            "unmerged", self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout
        )

        named = self.fx.tool(self.fx.b, "prune", "--target", "local", "--branch", "unmerged", "--apply")
        self.fx.assert_exit(named, 2)
        self.assertIn(
            "unmerged", self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout
        )

        missing_flag = self.fx.tool(
            self.fx.b, "prune", "--target", "local", "--allow-unmerged", "--apply"
        )
        self.fx.assert_exit(missing_flag, 2)
        self.assertIn("requires one or more --branch", missing_flag.stderr)

        deleted = self.fx.tool(
            self.fx.b,
            "prune",
            "--target",
            "local",
            "--branch",
            "unmerged",
            "--allow-unmerged",
            "--apply",
        )
        self.fx.assert_exit(deleted, 0)
        self.assertNotIn(
            "unmerged", self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout
        )

    def test_remote_prune_refetches_before_deleting(self) -> None:
        self.fx.create_remote_branch("squashed", file="squashed.txt", content="squashed\n")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--squash", "squashed")
        self.fx.commit(self.fx.a, "squash merge")
        self.fx.push(self.fx.a, "main")

        audit = self.fx.tool_json(self.fx.b, "audit")
        remote = next(item for item in audit["remote_branches"] if item["name"] == "squashed")
        self.assertTrue(remote["cleanup_candidate"])

        self.fx.switch(self.fx.a, "squashed")
        self.fx.write(self.fx.a, "new.txt", "new\n")
        self.fx.git_run(self.fx.a, "add", "new.txt")
        self.fx.commit(self.fx.a, "new work")
        self.fx.push(self.fx.a, "squashed")

        result = self.fx.tool(self.fx.b, "prune", "--target", "remote", "--apply", "--json")
        self.fx.assert_exit(result, 0)
        self.assertEqual(json.loads(result.stdout)["deleted"], [])
        self.assertIn("squashed", self.fx.remote_heads())

    def test_shallow_clone_refuses_cleanup(self) -> None:
        self.fx.create_remote_branch("merged", file="m.txt", content="m\n")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "merged", "-m", "merge")
        self.fx.push(self.fx.a, "main")
        shallow = self.fx.root / "shallow"
        subprocess.run(
            [GIT, "clone", "--quiet", "--depth", "1", self.fx.origin.as_uri(), str(shallow)],
            env=self.fx.env,
            check=True,
            capture_output=True,
        )
        self.assertEqual(
            self.fx.git_run(shallow, "rev-parse", "--is-shallow-repository").stdout.strip(), "true"
        )
        result = self.fx.tool(shallow, "prune", "--target", "remote", "--apply")
        self.fx.assert_exit(result, 2)
        self.assertIn("shallow clone", result.stderr)
        self.assertIn("merged", self.fx.remote_heads())

    def test_repository_operation_in_progress_blocks_mutation(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        self.fx.switch(self.fx.b, "topic")
        self.fx.write(self.fx.b, "f.txt", "b\n")
        self.fx.git_run(self.fx.b, "add", "f.txt")
        self.fx.commit(self.fx.b, "b change")
        self.fx.switch(self.fx.a, "topic")
        self.fx.write(self.fx.a, "f.txt", "a\n")
        self.fx.git_run(self.fx.a, "add", "f.txt")
        self.fx.commit(self.fx.a, "a change")
        self.fx.push(self.fx.a, "topic")
        self.fx.git_run(self.fx.b, "fetch", "--quiet", "origin")
        rebase = self.fx.git_run(self.fx.b, "rebase", "origin/topic", check=False)
        self.assertNotEqual(rebase.returncode, 0)
        self.addCleanup(
            lambda: self.fx.git_run(self.fx.b, "rebase", "--abort", check=False)
        )

        sync = self.fx.tool(self.fx.b, "sync", "--apply")
        self.fx.assert_exit(sync, 2)
        self.assertIn("rebase operation", sync.stderr)
        prune = self.fx.tool(self.fx.b, "prune", "--target", "local", "--apply")
        self.fx.assert_exit(prune, 2)
        self.assertIn("rebase operation", prune.stderr)
        audit = self.fx.tool(self.fx.b, "audit", "--json")
        self.fx.assert_exit(audit, 0)
        self.assertEqual(json.loads(audit.stdout)["repo"]["in_progress"], "rebase")

    def test_linked_worktree_rebase_blocks_writes_when_detached(self) -> None:
        fx = self.fx
        fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        path = fx.root / "rebase-wt"
        fx.git_run(fx.b, "worktree", "add", "--track", "-b", "topic", str(path), "origin/topic")
        fx.write(path, "f.txt", "local\n")
        fx.git_run(path, "add", "f.txt")
        local = fx.commit(path, "local")
        fx.switch(fx.a, "topic")
        fx.write(fx.a, "f.txt", "remote\n")
        fx.git_run(fx.a, "add", "f.txt")
        fx.commit(fx.a, "remote")
        fx.push(fx.a, "topic")
        fx.fetch(fx.b)
        self.assertNotEqual(fx.git_run(path, "rebase", "origin/topic", check=False).returncode, 0)
        self.assertEqual(fx.git_run(path, "symbolic-ref", "-q", "HEAD", check=False).returncode, 1)
        archive = f"{module.ARCHIVE_PREFIX}/topic/{local}"
        fx.git_run(fx.b, "update-ref", archive, local)
        for command, flags in (
            ("sync", ["--apply"]),
            ("prune", ["--apply", "--branch", "topic", "--allow-unmerged", "--target", "all"]),
            ("restore", [archive, "--branch", "restored"]),
        ):
            result = fx.tool(fx.b, command, *flags)
            fx.assert_exit(result, 2)
            self.assertIn("rebase operation", result.stderr)
        self.assertEqual(fx.sha(fx.b, "refs/heads/topic"), local)
        self.assertEqual(fx.remote_heads()["topic"], fx.sha(fx.a, "HEAD"))
        self.assertEqual(fx.git_run(path, "diff", "--name-only", "--diff-filter=U").stdout.strip(), "f.txt")

    def test_gone_upstream_prunes_only_merged_local_branches(self) -> None:
        self.fx.create_remote_branch("gone-merged", file="gm.txt", content="gm\n")
        merged_sha = self.fx.sha(self.fx.a, "gone-merged")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "gone-merged", "-m", "merge gm")
        self.fx.push(self.fx.a, "main")
        self.fx.create_remote_branch("gone-unmerged", file="gu.txt", content="gu\n")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "gone-merged", "origin/gone-merged")
        self.fx.branch(self.fx.b, "gone-unmerged", "origin/gone-unmerged")

        self.fx.git_run(self.fx.a, "push", "--quiet", "origin", "--delete", "gone-merged", "gone-unmerged")
        snapshot = self.fx.tool_json(self.fx.b, "audit")
        merged = next(item for item in snapshot["local_branches"] if item["name"] == "gone-merged")
        unmerged = next(item for item in snapshot["local_branches"] if item["name"] == "gone-unmerged")
        self.assertEqual(merged["status"], "upstream-gone")
        self.assertTrue(merged["merged"])
        self.assertFalse(unmerged["merged"])

        result = self.fx.tool(self.fx.b, "prune", "--target", "local", "--gone", "--apply", "--json")
        self.fx.assert_exit(result, 0)
        payload = json.loads(result.stdout)
        self.assertEqual([item["name"] for item in payload["deleted"]], ["gone-merged"])
        self.assertEqual([item["name"] for item in payload["skipped"]], ["gone-unmerged"])
        branches = self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout.split()
        self.assertNotIn("gone-merged", branches)
        self.assertIn("gone-unmerged", branches)
        self.assertEqual(
            self.fx.sha(self.fx.b, f"refs/repo-sync/archive/gone-merged/{merged_sha}"), merged_sha
        )

    def test_stale_unmerged_branch_is_reported_but_not_deleted(self) -> None:
        self.fx.switch(self.fx.a, "topic", create=True, start="main")
        self.fx.write(self.fx.a, "old.txt", "old\n")
        self.fx.git_run(self.fx.a, "add", "old.txt")
        self.fx.commit(self.fx.a, "old work", date="2024-01-01T00:00:00Z")
        self.fx.push(self.fx.a, "topic")
        self.fx.switch(self.fx.a, "main")

        snapshot = self.fx.tool_json(self.fx.b, "audit", "--stale-days", "90")
        topic = next(item for item in snapshot["remote_branches"] if item["name"] == "topic")
        self.assertTrue(topic["stale"])
        self.assertTrue(topic["review_candidate"])
        self.assertFalse(topic["cleanup_candidate"])

        result = self.fx.tool(
            self.fx.b, "prune", "--target", "remote", "--stale-days", "90", "--apply", "--json"
        )
        self.fx.assert_exit(result, 0)
        self.assertEqual(json.loads(result.stdout)["deleted"], [])
        self.assertIn("topic", self.fx.remote_heads())

    def test_stale_tracking_ref_is_reported_and_pruned(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.assertEqual(self.fx.sha(self.fx.b, "refs/remotes/origin/topic"), self.fx.sha(self.fx.a, "topic"))
        self.fx.git_run(self.fx.a, "push", "--quiet", "origin", "--delete", "topic")

        snapshot = self.fx.tool_json(self.fx.b, "audit")
        self.assertIn("topic", snapshot["stale_tracking"])
        self.assertTrue(any("stale remote-tracking" in finding for finding in snapshot["findings"]))
        self.fx.assert_exit(self.fx.tool(self.fx.b, "audit", "--strict"), 2)

        synced = self.fx.tool(self.fx.b, "sync", "--apply", "--json")
        self.fx.assert_exit(synced, 0)
        missing = self.fx.git_run(
            self.fx.b, "show-ref", "--verify", "--quiet", "refs/remotes/origin/topic", check=False
        )
        self.assertNotEqual(missing.returncode, 0)

    def test_default_branch_fallback_and_override(self) -> None:
        self.fx.git_run(self.fx.b, "remote", "set-head", "origin", "-d")
        snapshot = self.fx.tool_json(self.fx.b, "audit")
        self.assertEqual(snapshot["repo"]["default_branch"], "main")

        self.fx.create_remote_branch("base-topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "base-topic", "origin/base-topic")
        self.fx.create_remote_branch("feature", file="feature.txt", content="feature\n")
        self.fx.switch(self.fx.a, "base-topic")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--no-ff", "feature", "-m", "merge feature")
        self.fx.push(self.fx.a, "base-topic")

        with_main = self.fx.tool_json(self.fx.b, "audit")
        feature = next(item for item in with_main["remote_branches"] if item["name"] == "feature")
        self.assertFalse(feature["merged"])

        with_topic = self.fx.tool_json(self.fx.b, "audit", "--default-branch", "base-topic")
        self.assertEqual(with_topic["repo"]["default_branch"], "base-topic")
        feature = next(item for item in with_topic["remote_branches"] if item["name"] == "feature")
        self.assertTrue(feature["merged"])

        self.fx.create_remote_branch("develop")
        self.fx.git_run(self.fx.origin, "symbolic-ref", "HEAD", "refs/heads/develop")
        changed = self.fx.tool_json(self.fx.b, "audit")
        self.assertEqual(changed["repo"]["default_branch"], "develop")

    def test_missing_remote_and_bare_repository_fail(self) -> None:
        bare = self.fx.root / "bare.git"
        self.fx.git_run(self.fx.root, "init", "--quiet", "--bare", str(bare))
        bare_result = self.fx.tool(bare, "audit")
        self.fx.assert_exit(bare_result, 1)
        self.assertIn("not a Git worktree", bare_result.stderr)

        solo = self.fx.root / "solo"
        self.fx.git_run(self.fx.root, "init", "--quiet", "-b", "main", str(solo))
        self.fx.git_run(solo, "config", "user.name", "Solo")
        self.fx.git_run(solo, "config", "user.email", "solo@example.invalid")
        self.fx.write(solo, "s.txt", "s\n")
        self.fx.git_run(solo, "add", "s.txt")
        self.fx.git_run(solo, "commit", "--quiet", "-m", "solo")
        solo_result = self.fx.tool(solo, "audit")
        self.fx.assert_exit(solo_result, 1)
        self.assertIn("cannot choose a remote", solo_result.stderr)


class RepoSyncUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="repo-sync-unit-", ignore_cleanup_errors=True)
        self.addCleanup(self.temporary.cleanup)
        self.fx = Fixture(Path(self.temporary.name))
        self.repo = module.Repository(path=self.fx.b, git=module.Git(self.fx.b), remote="origin")

    def snapshot(self, *, check_prs: bool = False) -> dict:
        return module.build_snapshot(
            self.repo,
            offline=False,
            prune_remote_refs=True,
            stale_days=90,
            check_prs=check_prs,
            protected_extra=[],
        )

    def test_protected_patterns(self) -> None:
        self.assertTrue(module.is_protected("release/1.0", "main", []))
        self.assertTrue(module.is_protected("hotfix/urgent", "main", []))
        self.assertTrue(module.is_protected("develop", "main", []))
        self.assertTrue(module.is_protected("gh-pages", "main", []))
        self.assertTrue(module.is_protected("production", "production", []))
        self.assertFalse(module.is_protected("production", "main", []))
        self.assertTrue(module.is_protected("feature/x", "main", ["feature/*"]))
        self.assertFalse(module.is_protected("feature/x", "main", []))

    def test_merged_pr_history_disambiguates_replayed_and_advanced_branches(self) -> None:
        fx = self.fx
        base = fx.create_remote_branch("old-train", file="base.txt", content="old baseline\n")
        fx.switch(fx.a, "topic", create=True, start="old-train")
        fx.write(fx.a, "topic.txt", "submitted to review\n")
        fx.git_run(fx.a, "add", "topic.txt")
        head = fx.commit(fx.a, "topic patch")
        fx.push(fx.a, "topic")
        fx.switch(fx.a, "old-train")
        fx.git_run(fx.a, "merge", "--no-ff", "--no-edit", "topic")
        historical_merge = fx.sha(fx.a, "HEAD")
        fx.push(fx.a, "old-train")
        fx.switch(fx.a, "main")
        fx.git_run(fx.a, "cherry-pick", head)
        fx.git_run(fx.a, "revert", "--no-edit", "HEAD")
        fx.push(fx.a, "main")
        fx.fetch(fx.b)
        fx.switch(fx.b, "topic", create=True, start="origin/topic")
        fx.write(fx.b, "local.txt", "added after review\n")
        fx.git_run(fx.b, "add", "local.txt")
        fx.commit(fx.b, "post-PR change")
        fx.switch(fx.b, "main")
        fx.branch(fx.b, "reused", "origin/old-train~1")
        snapshot = self.snapshot()
        cleanup_before = dict(snapshot["summary"])
        pull = {"number": 27, "branch": "topic", "head": head, "base": base,
                "base_branch": "old-train", "merge": historical_merge}
        reused = {**pull, "number": 28, "branch": "reused"}
        with mock.patch.object(module, "merged_pull_requests", return_value=([pull, reused], False)):
            module.add_merged_pr_history(self.repo, snapshot)

        history = snapshot["merged_pr_history"]
        self.assertEqual(history["status"], "complete")
        topic = {item["target"]: item for item in history["matches"] if item["pr"] == 27}
        self.assertEqual(topic["local"]["head_relation"], "additional-commits")
        self.assertEqual(topic["remote"]["head_relation"], "same-head")
        self.assertEqual(topic["remote"]["default_history"], "matching-patches")
        reused_match, = [item for item in history["matches"] if item["branch"] == "reused"]
        self.assertEqual(reused_match["head_relation"], "different-head")
        self.assertNotIn("topic", snapshot["summary"]["cleanup_remote"])
        self.assertNotIn("topic", snapshot["summary"]["cleanup_local"])
        self.assertEqual(snapshot["summary"], cleanup_before)
        self.assertIn("PR #27 (additional commits; matching patches)", module.render_audit(snapshot))

    def test_merged_pr_lookup_scopes_head_repository_and_reports_failure(self) -> None:
        pull = {
            "number": 8,
            "headRepository": {"nameWithOwner": "owner/repo"},
            "headRefName": "topic",
            "headRefOid": "a" * 40,
            "baseRefName": "old-train",
            "baseRefOid": "b" * 40,
            "mergeCommit": {"oid": "c" * 40},
        }
        fork = {**pull, "number": 9, "headRepository": {"nameWithOwner": "fork/repo"}}
        result = subprocess.CompletedProcess([], 0, json.dumps([pull, fork]), "")
        with (
            mock.patch.object(module, "github_remote", return_value=("github.example", "owner", "repo")),
            mock.patch.object(module.shutil, "which", return_value="gh-fixture"),
            mock.patch.object(module.subprocess, "run", return_value=result) as invoke,
        ):
            pulls, limited = module.merged_pull_requests(self.repo)
            self.assertEqual([item["number"] for item in pulls], [8])
            self.assertFalse(limited)
            self.assertIn("github.example/owner/repo", invoke.call_args.args[0])

            invoke.return_value = subprocess.CompletedProcess([], 1, "", "lookup failed")
            snapshot: dict = {}
            module.add_merged_pr_history(self.repo, snapshot)
            self.assertEqual(snapshot["merged_pr_history"], {"status": "unavailable", "reason": "lookup failed"})

    def test_open_pull_request_blocks_deletion(self) -> None:
        self.fx.create_remote_branch("squashed", file="squashed.txt", content="squashed\n")
        self.fx.switch(self.fx.a, "main")
        self.fx.git_run(self.fx.a, "merge", "--quiet", "--squash", "squashed")
        self.fx.commit(self.fx.a, "squash merge")
        self.fx.push(self.fx.a, "main")

        with mock.patch.object(module, "open_pull_requests", return_value={"main": [], "squashed": [17]}):
            snapshot = self.snapshot(check_prs=True)
        record = next(item for item in snapshot["remote_branches"] if item["name"] == "squashed")
        self.assertEqual(record["open_prs"], [17])
        self.assertFalse(record["cleanup_candidate"])
        self.assertTrue(any("open pull request #17" in blocker for blocker in record["blockers"]))

        args = mock.Mock(
            branch=[],
            merged=True,
            gone=False,
            stale_days=None,
            allow_unmerged=False,
            target="remote",
        )
        plan = module.build_prune_plan(snapshot, args, self.repo.git)
        item = next(item for item in plan if item["name"] == "squashed")
        self.assertEqual(item["action"], "skip")

    def test_check_prs_without_gh_fails_closed(self) -> None:
        with mock.patch.object(module.shutil, "which", return_value=None):
            with self.assertRaises(module.Refusal):
                module.open_pull_requests(module.Git(self.fx.b), "origin")
        fx = self.fx
        fx.create_remote_branch("topic")
        bin_dir = fx.root / "git-only"
        bin_dir.mkdir()
        try:
            (bin_dir / ("git.exe" if os.name == "nt" else "git")).symlink_to(GIT)
        except OSError:
            self.skipTest("cannot construct an isolated Git-only PATH")
        env = {**fx.env, "PATH": str(bin_dir)}
        for command, flags in (("audit", []), ("prune", ["--target", "all", "--apply"])):
            result = fx.tool(fx.b, command, "--check-prs", *flags, env=env)
            fx.assert_exit(result, 2)
            self.assertIn("requires the GitHub CLI", result.stderr)
            self.assertFalse(module.ref_exists(self.repo.git, "refs/remotes/origin/topic"))
            self.assertIn("topic", fx.remote_heads())

    def test_check_prs_uses_the_selected_head_repository_and_requires_complete_data(self) -> None:
        self.fx.git_run(self.fx.b, "remote", "add", "review", "git@github.com:chosen/fork.git")
        self.fx.git_run(self.fx.b, "config", "remote.origin.gh-resolved", "unrelated/repo")
        payload = {
            "data": {"repository": {"refs": {
                "nodes": [{"name": "topic", "associatedPullRequests": {
                    "nodes": [{"number": 23}], "pageInfo": {"hasNextPage": False},
                }}],
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }}},
        }
        results = [
            (payload, {"topic": [23]}),
            ({"errors": [{"message": "partial response"}], **payload}, None),
            ({"data": {"repository": None}}, None),
        ]
        run = subprocess.run
        for response, expected in results:
            with self.subTest(response=response):
                def fake_gh(args, **kwargs):
                    if args[0] != "gh-fixture":
                        return run(args, **kwargs)
                    self.assertIn("--hostname", args)
                    self.assertIn("github.com", args)
                    self.assertIn("owner=chosen", args)
                    self.assertIn("name=fork", args)
                    self.assertIn("associatedPullRequests", " ".join(args))
                    return subprocess.CompletedProcess(args, 0, json.dumps(response), "")

                with mock.patch.object(module.shutil, "which", return_value="gh-fixture"), \
                     mock.patch.object(module.subprocess, "run", side_effect=fake_gh):
                    if expected is None:
                        with self.assertRaises(module.Refusal):
                            module.open_pull_requests(self.repo.git, "review")
                    else:
                        self.assertEqual(module.open_pull_requests(self.repo.git, "review"), expected)

    def test_remote_lease_rejects_moved_branch(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        stale_sha = self.fx.remote_heads()["topic"]
        self.fx.switch(self.fx.a, "topic")
        self.fx.write(self.fx.a, "after.txt", "after\n")
        self.fx.git_run(self.fx.a, "add", "after.txt")
        self.fx.commit(self.fx.a, "after")
        self.fx.push(self.fx.a, "topic")
        moved_sha = self.fx.remote_heads()["topic"]
        self.assertNotEqual(stale_sha, moved_sha)

        with self.assertRaises(module.GitError):
            module.delete_remote_branch(module.Git(self.fx.b), "origin", "topic", stale_sha)
        self.assertEqual(self.fx.remote_heads()["topic"], moved_sha)

    def test_archive_failure_aborts_deletion(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        sha = self.fx.sha(self.fx.b, "topic")
        snapshot = self.snapshot()
        plan = [
            {
                "target": "local",
                "name": "topic",
                "sha": sha,
                "merged": True,
                "merge_state": "ancestor",
                "age_days": 0,
                "blockers": [],
                "action": "delete",
                "archive_ref": f"refs/repo-sync/archive/topic/{sha}",
            }
        ]

        with mock.patch.object(module, "archive_tip", side_effect=module.GitError("archive failed")):
            result = module.apply_prune_plan(
                self.repo, snapshot, plan, apply=True, target="local"
            )
        self.assertEqual(len(result["failed"]), 1)
        self.assertIn(
            "topic", self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout
        )

    def test_moved_branch_after_plan_keeps_archive_and_branch(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        old_sha = self.fx.sha(self.fx.b, "topic")
        snapshot = self.snapshot()
        plan = [
            {
                "target": "local",
                "name": "topic",
                "sha": old_sha,
                "merged": True,
                "merge_state": "ancestor",
                "age_days": 0,
                "blockers": [],
                "action": "delete",
                "archive_ref": f"refs/repo-sync/archive/topic/{old_sha}",
            }
        ]

        self.fx.switch(self.fx.b, "topic")
        self.fx.write(self.fx.b, "move.txt", "move\n")
        self.fx.git_run(self.fx.b, "add", "move.txt")
        self.fx.commit(self.fx.b, "move")
        moved_sha = self.fx.sha(self.fx.b, "topic")
        self.fx.switch(self.fx.b, "main")

        result = module.apply_prune_plan(self.repo, snapshot, plan, apply=True, target="local")
        self.assertEqual(len(result["failed"]), 1)
        self.assertEqual(self.fx.sha(self.fx.b, "topic"), moved_sha)
        self.assertEqual(self.fx.sha(self.fx.b, f"refs/repo-sync/archive/topic/{old_sha}"), old_sha)

    def test_worktree_remove_failure_keeps_remote_and_archive(self) -> None:
        fx = self.fx
        tip = fx.create_remote_branch("topic")
        fx.fetch(fx.b)
        path = fx.root / "checkout"
        fx.git_run(fx.b, "worktree", "add", "--track", "-b", "topic", str(path), "origin/topic")
        snapshot = module.build_snapshot(
            self.repo, offline=False, prune_remote_refs=False, stale_days=90,
            check_prs=False, protected_extra=[], worktree_delete=["topic"],
        )
        args = mock.Mock(branch=[], merged=True, gone=False, stale_days=None,
                         allow_unmerged=False, target="all", remove_worktree_dir=True)
        plan = module.build_prune_plan(snapshot, args, self.repo.git)
        with mock.patch.object(module, "remove_worktree", side_effect=module.GitError("fixture error")):
            failed = module.apply_prune_plan(self.repo, snapshot, plan, apply=True, target="all")
        self.assertEqual(failed["deleted"], [])
        self.assertIn("tip archived", failed["failed"][0]["error"])
        self.assertEqual(failed["skipped"][0]["target"], "remote")
        self.assertEqual(fx.sha(path, "HEAD"), tip)
        self.assertEqual(fx.remote_heads()["topic"], tip)
        self.assertEqual(fx.sha(fx.b, f"{module.ARCHIVE_PREFIX}/topic/{tip}"), tip)

        retry = fx.tool_json(fx.b, "prune", "--target", "all", "--delete-worktree", "topic",
                             "--remove-worktree-dir", "--apply")
        self.assertEqual([item["target"] for item in retry["deleted"]], ["local", "remote"])
        self.assertFalse(path.exists())
        self.assertNotIn("topic", fx.remote_heads())
        again = fx.tool_json(fx.b, "prune", "--target", "all", "--apply")
        self.assertEqual(again["deleted"], [])

    def test_delete_local_branch_requires_current_tip(self) -> None:
        self.fx.create_remote_branch("topic")
        self.fx.fetch(self.fx.b)
        self.fx.branch(self.fx.b, "topic", "origin/topic")
        stale = self.fx.sha(self.fx.b, "topic")
        self.fx.switch(self.fx.b, "topic")
        self.fx.write(self.fx.b, "move.txt", "move\n")
        self.fx.git_run(self.fx.b, "add", "move.txt")
        self.fx.commit(self.fx.b, "move")
        self.fx.switch(self.fx.b, "main")
        self.fx.git_run(self.fx.b, "fetch", "--quiet", "origin")

        with self.assertRaises(module.GitError):
            module.delete_local_branch(module.Git(self.fx.b), "topic", stale)
        self.assertIn(
            "topic", self.fx.git_run(self.fx.b, "branch", "--format=%(refname:short)").stdout
        )

    def test_restore_does_not_overwrite_branch_created_after_validation(self) -> None:
        fx = self.fx
        old = fx.sha(fx.b, "HEAD")
        new = fx.create_remote_branch("topic", file="topic.txt", content="keep\n")
        fx.fetch(fx.b)
        archive = f"{module.ARCHIVE_PREFIX}/topic/{old}"
        fx.git_run(fx.b, "update-ref", archive, old)
        original_run = module.Git.run

        def create_target_before_restore(git, *args, **kwargs):
            if args[0] == "update-ref" and "refs/heads/recovered" in args:
                fx.git_run(fx.b, "update-ref", "refs/heads/recovered", new)
            return original_run(git, *args, **kwargs)

        with mock.patch.object(module.Git, "run", create_target_before_restore):
            status = module.main(["restore", "--repo", str(fx.b), archive, "--branch", "recovered"])
        self.assertEqual(status, 1)
        self.assertEqual(fx.sha(fx.b, "refs/heads/recovered"), new)
        self.assertEqual(fx.sha(fx.b, archive), old)


if __name__ == "__main__":
    unittest.main(verbosity=2)
