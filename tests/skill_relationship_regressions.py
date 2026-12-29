"""Stateful regressions for PR #14 review comments; all mutations use temporary data."""
import contextlib
import copy
import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sync = load("sync_regressions", ROOT / "skills/sync-skills/scripts/skill_sync.py")
rel = sys.modules["skill_relationships"]
builder = load("build_regressions", ROOT / "scripts/agent_build.py")


class ReviewRegressions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pr14-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.project = self.root / "project with spaces"
        self.local = self.root / "home/skills"
        self.local.mkdir(parents=True)
        self.state = self.root / "state"
        self.env = patch.dict(os.environ, {"HOME": str(self.root / "home"), "PR14_SKILLS": str(self.local)})
        self.env.start()
        self.addCleanup(self.env.stop)
        for name in ("alpha", "gamma"):
            path = self.project / "skills" / name
            (path / "agent-builds").mkdir(parents=True)
            (path / "SKILL.md").write_text(
                f'---\nname: {name}\ndescription: Fixture.\nmetadata:\n  sync_id: "{name}"\n  version: "1.0.0"\n---\n\n# {name}\n')
        adapter = self.project / "platforms/codex"
        adapter.mkdir(parents=True)
        (adapter / "adapter.json").write_text(json.dumps({
            "id": "codex", "schema_version": 1, "version": "1.0.0", "artifact_version": "1.0.0",
            "skills_path": "skills", "local_skill_roots": [{"type": "env", "name": "PR14_SKILLS", "required": True}]}))
        (adapter / "CHANGELOG.md").write_text("## [1.0.0] - 2026-09-08\n")
        for field, value in {"ROOT": self.project, "SKILLS_DIR": self.project / "skills",
                             "PLATFORMS_DIR": self.project / "platforms", "DEFAULT_OUTPUT_DIR": self.project / "dist"}.items():
            p = patch.object(builder, field, value)
            p.start()
            self.addCleanup(p.stop)
        builder.build("codex", [], None, False)
        self.target = self.local / "alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", self.target)
        self.registry = {"groups": {name: {"sync_id": name, "roles": {"repo": str(self.project / "skills" / name)},
                                          "snapshots": []} for name in ("alpha", "gamma")}}
        self.registry["groups"]["alpha"]["roles"]["local"] = str(self.target)
        self.save()
        self.manifest_path = self.project / "dist/codex/.agent-build.json"

    def save(self):
        sync.save_registry(self.state, self.registry)

    def run_cli(self, *argv, allow_development=True):
        if argv and argv[0] == "repair-agent-install" and allow_development:
            argv = (*argv, "--allow-development")  # Isolated non-Git test fixtures.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sync.main(["--project-root", str(self.project), "--state-dir", str(self.state), *argv])
        return code, json.loads(out.getvalue())

    def repair(self):
        return self.run_cli("repair-agent-install", "alpha", "--agent", "codex", "--discard-local-changes")

    def snapshot_names(self):
        return sorted(p.name for p in (self.state / "snapshots/alpha").glob("*"))

    def report(self):
        return rel.build_report(self.project, self.state, sync.load_registry(self.state))

    def git_project(self):
        def git(*args):
            return subprocess.check_output(["git", "-C", str(self.project), *args], stderr=subprocess.PIPE).decode().strip()
        git("init", "-b", "main")
        (self.project / ".gitignore").write_text("dist/\n")
        git("add", "skills", "platforms", ".gitignore")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "fixture")
        git("remote", "add", "origin", "https://example.invalid/skills.git")
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        builder.build("codex", [], None, True)
        return git

    def test_mainline_install_records_source_without_changing_portable_files(self):
        git = self.git_project()
        original = (self.project / "skills/alpha/SKILL.md").read_bytes()
        code, result = self.run_cli("repair-agent-install", "alpha", "--agent", "codex", allow_development=False)
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "already-current")
        provenance = result["provenance"]
        self.assertEqual(provenance["verified_source"]["commit"], git("rev-parse", "HEAD"))
        self.assertEqual(provenance["verified_source"]["branch"], "main")
        self.assertFalse(provenance["test_install"])
        group = sync.load_registry(self.state)["groups"]["alpha"]
        self.assertEqual(group["locations"]["local:codex"]["provenance"], provenance)
        self.assertEqual((self.project / "skills/alpha/SKILL.md").read_bytes(), original)
        self.assertFalse(self.snapshot_names())
        # Re-registering an identical location must retain origin evidence.
        self.run_cli("link-location", "alpha", "--location-id", "local:codex", "--kind", "local",
                     "--agent-id", "codex", "--path", str(self.target))
        self.assertEqual(sync.load_registry(self.state)["groups"]["alpha"]["locations"]["local:codex"]["provenance"], provenance)
        self.run_cli("link-location", "alpha", "--location-id", "local:alias", "--kind", "local",
                     "--agent-id", "codex", "--path", str(self.target), "--replace")
        self.assertEqual(sync.load_registry(self.state)["groups"]["alpha"]["locations"]["local:alias"]["provenance"], provenance)
        self.assertEqual(self.run_cli("status", "alpha")[1]["registered_agent_installs"]["local:alias"]["provenance"], provenance)

    def test_development_install_rejection_success_and_idempotency(self):
        git = self.git_project()
        git("switch", "-c", "feature/test")
        source = self.project / "skills/alpha/SKILL.md"
        source.write_text(source.read_text().replace('version: "1.0.0"', 'version: "1.0.1"'))
        builder.build("codex", [], None, True)
        before = (self.state / "registry.json").read_bytes()
        for _ in range(2):
            with self.assertRaisesRegex(SystemExit, "--allow-development"):
                self.run_cli("repair-agent-install", "alpha", "--agent", "codex", "--discard-local-changes", allow_development=False)
            self.assertEqual((self.state / "registry.json").read_bytes(), before)
            self.assertFalse(self.snapshot_names())
        result = self.repair()[1]
        self.assertTrue(result["provenance"]["test_install"])
        self.assertEqual(result["provenance"]["build_source"]["branch"], "feature/test")
        snapshots = self.snapshot_names()
        self.assertEqual(self.repair()[1]["status"], "already-current")
        self.assertEqual(self.snapshot_names(), snapshots)
        self.run_cli("rollback", "alpha", "--snapshot", result["snapshot"], "--roles", "local")
        self.assertNotIn("provenance", sync.load_registry(self.state)["groups"]["alpha"]["locations"]["local:codex"])

    def test_stale_builds_rejected_before_even_already_current_then_rebuilt(self):
        skill = self.project / "skills/alpha"
        script = skill / "run.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(0o644)
        override = skill / "agent-builds/codex"
        override.mkdir()
        extra = override / "AGENT.txt"
        extra.write_text("first")
        adapter = self.project / "platforms/codex/adapter.json"
        config = json.loads(adapter.read_text())
        config["skill_append"] = "SKILL.append.md"
        adapter.write_text(json.dumps(config))
        (adapter.parent / "SKILL.append.md").write_text("initial adaptation")
        builder.build("codex", [], None, True)
        self.repair()
        for path, content in [(skill / "SKILL.md", (skill / "SKILL.md").read_text().replace('1.0.0', '1.0.1')),
                              (skill / "README.md", "new portable content"), (extra, "new overlay"),
                              (self.project / "platforms/codex/SKILL.append.md", "new adaptation")]:
            with self.subTest(path=path):
                path.write_text(content)
                before = (self.state / "registry.json").read_bytes()
                snapshots = self.snapshot_names()
                installed = rel.digest_tree(self.target)
                with self.assertRaisesRegex(SystemExit, "stale or legacy"):
                    self.repair()
                self.assertEqual((self.state / "registry.json").read_bytes(), before)
                self.assertEqual(self.snapshot_names(), snapshots)
                self.assertEqual(rel.digest_tree(self.target), installed)
                builder.build("codex", [], None, True)
                self.assertEqual(self.repair()[1]["status"], "reinstalled")
                self.assertEqual(self.repair()[1]["status"], "already-current")
        script.chmod(0o755)
        with self.assertRaisesRegex(SystemExit, "stale or legacy"):
            self.repair()
        builder.build("codex", [], None, True)
        self.repair()
        self.assertEqual((self.target / "run.sh").stat().st_mode & 0o111, 0o111)
        manifest = json.loads(self.manifest_path.read_text())
        manifest["skills"][0].pop("input_digest")
        self.manifest_path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(SystemExit, "stale or legacy"):
            self.repair()

    def test_default_lower_version_replaces_development_copy_only_after_explicit_choice(self):
        git = self.git_project()
        git("switch", "-c", "feature/version")
        source = self.project / "skills/alpha/SKILL.md"
        original = source.read_text()
        source.write_text(original.replace('1.0.0', '1.0.1'))
        builder.build("codex", [], None, True)
        self.repair()
        source.write_text(original)
        git("switch", "main")
        # A development build cannot be reused after switching back to main.
        with self.assertRaisesRegex(SystemExit, "stale or legacy"):
            self.run_cli("repair-agent-install", "alpha", "--agent", "codex", allow_development=False)
        builder.build("codex", [], None, True)
        with self.assertRaisesRegex(SystemExit, "existing copy was preserved"):
            self.run_cli("repair-agent-install", "alpha", "--agent", "codex", allow_development=False)
        result = self.run_cli("repair-agent-install", "alpha", "--agent", "codex", "--discard-local-changes", allow_development=False)[1]
        self.assertEqual(sync.read_skill_metadata(self.target)["version"], "1.0.0")
        self.assertFalse(result["provenance"]["test_install"])
        self.assertEqual(self.run_cli("repair-agent-install", "alpha", "--agent", "codex", allow_development=False)[1]["status"], "already-current")
        # Rollback restores the development copy's provenance as well as its files.
        self.run_cli("rollback", "alpha", "--snapshot", result["snapshot"], "--roles", "local")
        location = sync.load_registry(self.state)["groups"]["alpha"]["locations"]["local:codex"]
        self.assertTrue(location["provenance"]["test_install"])
        self.assertEqual(sync.read_skill_metadata(self.target)["version"], "1.0.1")

    def test_builder_change_requires_rebuild_even_when_installed_output_is_equal(self):
        producer = self.project / "scripts/agent_build.py"
        producer.parent.mkdir()
        producer.write_text("# changed generator\n")
        before = (self.state / "registry.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "stale or legacy"):
            self.repair()
        self.assertEqual((self.state / "registry.json").read_bytes(), before)
        self.assertFalse(self.snapshot_names())
        builder.build("codex", [], None, True)
        self.assertEqual(self.repair()[1]["status"], "already-current")
        self.assertFalse(self.snapshot_names())

    def test_builder_preflights_producer_and_preserves_output_if_inputs_change(self):
        manifest = self.manifest_path.read_bytes()
        with patch.object(builder, "input_digest", side_effect=["a" * 64, "b" * 64]):
            with self.assertRaisesRegex(builder.BuildError, "inputs changed while building"):
                builder.build("codex", ["alpha"], None, True)
        self.assertEqual(self.manifest_path.read_bytes(), manifest)
        self.assertFalse(list((self.project / "dist").glob(".codex-build-*")))
        producer = self.project / "scripts/agent_build.py"
        producer.parent.mkdir()
        real = self.root / "producer.py"
        real.write_text("# do not follow this link")
        producer.symlink_to(real)
        output = self.root / "new-output/codex"
        with self.assertRaisesRegex(builder.BuildError, "producer must not be a symbolic link"):
            builder.build("codex", ["alpha"], str(output), False)
        self.assertFalse(output.parent.exists())

    def test_selected_build_does_not_include_following_siblings(self):
        builder.build("codex", ["alpha"], None, True)
        manifest = json.loads(self.manifest_path.read_text())
        self.assertEqual([item["sync_id"] for item in manifest["skills"]], ["alpha"])
        before = self.manifest_path.read_bytes()
        with self.assertRaisesRegex(builder.BuildError, "unknown Skill"):
            builder.build("codex", ["missing"], None, True)
        self.assertEqual(self.manifest_path.read_bytes(), before)

    def test_builder_publication_failure_retains_previous_artifact(self):
        before = self.manifest_path.read_bytes()
        replace = os.replace
        output = self.project / "dist/codex"
        def fail_publish(source, destination):
            if Path(source).name.startswith(".codex-build-") and Path(destination) == output:
                raise OSError("publication fault")
            return replace(source, destination)
        with patch.object(os, "replace", side_effect=fail_publish):
            with self.assertRaisesRegex(OSError, "publication fault"):
                builder.build("codex", [], None, True)
        self.assertTrue(self.manifest_path.exists(), "previous artifact was deleted before failed publication")
        self.assertEqual(self.manifest_path.read_bytes(), before)
        self.assertFalse(list(output.parent.glob(".codex-build-*")))
        self.assertFalse(list(output.parent.glob(".codex-previous-*")))
        builder.build("codex", [], None, True)
        self.assertEqual([r["sync_id"] for r in json.loads(self.manifest_path.read_text())["skills"]], ["alpha", "gamma"])

    def test_builder_failed_recovery_preserves_both_artifacts(self):
        before = self.manifest_path.read_bytes()
        replace = os.replace
        output = self.project / "dist/codex"
        def fail_publish_and_restore(source, destination):
            if Path(destination) == output:
                raise OSError("publication/recovery fault")
            return replace(source, destination)
        with patch.object(os, "replace", side_effect=fail_publish_and_restore):
            with self.assertRaisesRegex(builder.BuildError, "previous artifact preserved"):
                builder.build("codex", [], None, True)
        backups = list(output.parent.glob(".codex-previous-*/artifact/.agent-build.json"))
        staged = list(output.parent.glob(".codex-build-*/.agent-build.json"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), before)
        self.assertEqual(len(staged), 1)
        self.assertEqual(json.loads(staged[0].read_text())["platform"], "codex")

    def test_unknown_detached_and_dirty_sources_require_test_intent_before_writes(self):
        git = self.git_project()
        before = (self.state / "registry.json").read_bytes()
        argv = ("repair-agent-install", "alpha", "--agent", "codex")
        with patch.dict(os.environ, {"PATH": ""}):
            with self.assertRaisesRegex(SystemExit, "--allow-development"):
                self.run_cli(*argv, allow_development=False)
        git("switch", "--detach")
        with self.assertRaisesRegex(SystemExit, "--allow-development"):
            self.run_cli(*argv, allow_development=False)
        git("switch", "main")
        (self.project / "notes.txt").write_text("uncommitted")
        with self.assertRaisesRegex(SystemExit, "--allow-development"):
            self.run_cli(*argv, allow_development=False)
        self.assertEqual((self.state / "registry.json").read_bytes(), before)
        self.assertFalse(self.snapshot_names())

    def test_rollback_repairs_provenance_even_when_content_is_already_current(self):
        self.git_project()
        original = self.run_cli("repair-agent-install", "alpha", "--agent", "codex", allow_development=False)[1]["provenance"]
        (self.target / "LOCAL.txt").write_text("save local state")
        repaired = self.repair()[1]
        registry = sync.load_registry(self.state)
        registry["groups"]["alpha"]["locations"]["local:codex"]["provenance"] = {"test_install": True}
        sync.save_registry(self.state, registry)
        # Put snapshot content back without restoring its metadata.
        (self.target / "LOCAL.txt").write_text("save local state")
        snapshots = self.snapshot_names()
        argv = ("rollback", "alpha", "--snapshot", repaired["snapshot"], "--roles", "local")
        self.assertEqual(self.run_cli(*argv)[1]["status"], "already-current")
        restored = sync.load_registry(self.state)["groups"]["alpha"]["locations"]["local:codex"]["provenance"]
        self.assertEqual(restored, original)
        self.assertEqual(self.run_cli(*argv)[1]["status"], "already-current")
        self.assertEqual(self.snapshot_names(), snapshots)

    def test_portable_version_conflict_requires_explicit_source_before_snapshots(self):
        self.git_project()
        portable = self.project / "skills/alpha"
        external = self.root / "external-alpha"
        shutil.copytree(portable, external)
        entry = external / "SKILL.md"
        entry.write_text(entry.read_text().replace('1.0.0', '1.0.1'))
        self.registry["groups"]["alpha"]["roles"] = {"repo": str(portable), "external": str(external)}
        self.save()
        before = (self.state / "registry.json").read_bytes()
        original = entry.read_bytes()
        with self.assertRaisesRegex(SystemExit, "version order does not establish"):
            self.run_cli("sync", "alpha")
        self.assertEqual(entry.read_bytes(), original)
        self.assertEqual((self.state / "registry.json").read_bytes(), before)
        self.assertFalse(self.snapshot_names())
        self.assertEqual(self.run_cli("sync", "alpha", "--source", "repo")[0], 0)
        self.assertEqual(entry.read_bytes(), (portable / "SKILL.md").read_bytes())
        self.run_cli("sync", "alpha", "--source", "repo")
        self.assertEqual(entry.read_bytes(), (portable / "SKILL.md").read_bytes())

    def test_invalid_manifest_fields_report_without_aborting(self):
        original = self.manifest_path.read_text()
        invalid = {"portable_digest": ["not-a-digest", None, [], "A" * 64],
                   "input_digest": ["not-a-digest", None, [], "A" * 64],
                   "output_digest": [False, ""], "core_version": ["bad", 1],
                   "path": ["../alpha", "", ".", "/tmp/alpha", "skills//alpha", "skills\\alpha", 1],
                   "sync_id": ["Bad ID", []], "name": [None]}
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    manifest = json.loads(original)
                    manifest["skills"][0][field] = value
                    self.manifest_path.write_text(json.dumps(manifest))
                    report = self.report()
                    self.assertTrue(any(i["code"] == "agent-build-invalid" for i in report["issues"]))
                    self.assertTrue(all(not s["agent_builds"]["codex"]["present"] for s in report["skills"]))
        self.manifest_path.write_text(original)
        self.assertFalse(self.report()["issues"])

    def test_report_and_repair_agree_on_input_freshness(self):
        skill = self.project / "skills/alpha"
        for path in [skill / "agent-builds/codex/override.txt",
                     self.project / "platforms/codex/CHANGELOG.md",
                     self.project / "scripts/agent_build.py"]:
            with self.subTest(path=path):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text((path.read_text() if path.exists() else "") + "changed\n")
                report = self.report()
                alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
                self.assertIn("agent-build-stale", alpha["statuses"])
                self.assertEqual(self.run_cli("relationships", "--strict")[0], 2)
                self.assertNotEqual(alpha["agent_builds"]["codex"]["input_digest"],
                                    alpha["agent_builds"]["codex"]["current_input_digest"])
                with self.assertRaisesRegex(SystemExit, "stale or legacy"):
                    self.repair()
                builder.build("codex", [], None, True)
                self.repair()
                self.assertNotIn("agent-build-stale", self.report()["skills"][0]["statuses"])
                self.assertEqual(self.repair()[1]["status"], "already-current")
                self.assertEqual(self.run_cli("relationships", "--strict")[0], 0)

        script = skill / "run.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(0o644)
        builder.build("codex", [], None, True)
        self.repair()
        script.chmod(0o755)
        report = self.report()
        self.assertIn("agent-build-stale", report["skills"][0]["statuses"])
        invalid = copy.deepcopy(report)
        invalid["skills"][0]["statuses"] = ["synced"]
        with self.assertRaisesRegex(rel.RelationshipError, "must contain agent-build-stale"):
            rel.validate_contract(invalid)
        invalid = copy.deepcopy(report)
        invalid["skills"][0]["agent_builds"]["codex"].pop("input_digest")
        with self.assertRaisesRegex(rel.RelationshipError, "current_input_digest requires input_digest"):
            rel.validate_contract(invalid)
        builder.build("codex", [], None, True)
        self.repair()
        self.assertEqual(self.run_cli("relationships", "--strict")[0], 0)

    def test_later_invalid_input_evidence_preserves_all_repair_state(self):
        original = self.manifest_path.read_text()
        before_state = sync.state_tree_manifest(self.state)
        before_install = sync.state_tree_manifest(self.target)
        before_source = sync.state_tree_manifest(self.project / "skills")
        for value in (None, [], "A" * 64):
            manifest = json.loads(original)
            manifest["skills"][1]["input_digest"] = value
            self.manifest_path.write_text(json.dumps(manifest))
            with self.subTest(value=value), self.assertRaisesRegex(SystemExit, "no trusted"):
                self.repair()
            self.assertEqual(sync.state_tree_manifest(self.state), before_state)
            self.assertEqual(sync.state_tree_manifest(self.target), before_install)
            self.assertEqual(sync.state_tree_manifest(self.project / "skills"), before_source)
        self.manifest_path.write_text(original)
        self.assertEqual(self.repair()[1]["status"], "already-current")
        self.assertEqual(self.repair()[1]["status"], "already-current")
        self.assertFalse(self.snapshot_names())

    def test_added_execute_bits_and_invalid_snapshot_modes_are_rejected(self):
        source = self.project / "skills/alpha/README.md"
        source.write_text("non-executable content")
        source.chmod(0o644)
        builder.build("codex", [], None, True)
        self.repair()
        artifact = self.project / "dist/codex/skills/alpha/README.md"
        artifact.chmod(0o755)
        before = sync.state_tree_manifest(self.state)
        installed = sync.state_tree_manifest(self.target)
        with self.assertRaisesRegex(SystemExit, "no trusted"):
            self.repair()
        self.assertEqual(sync.state_tree_manifest(self.state), before)
        self.assertEqual(sync.state_tree_manifest(self.target), installed)
        builder.build("codex", [], None, True)
        self.assertEqual(self.repair()[1]["status"], "already-current")

        (self.target / "LOCAL.txt").write_text("restore")
        repaired = self.repair()[1]
        snapshot = self.state / "snapshots/alpha" / repaired["snapshot"] / "manifest.json"
        original = snapshot.read_text()
        invalid_boolean = dict(json.loads(original)["original_modes"], **{"README.md": False})
        argv = ("rollback", "alpha", "--snapshot", repaired["snapshot"], "--roles", "local")
        for value in (None, [], invalid_boolean):
            manifest = json.loads(original)
            manifest["original_modes"] = value
            snapshot.write_text(json.dumps(manifest))
            before = sync.state_tree_manifest(self.state)
            installed = sync.state_tree_manifest(self.target)
            with self.subTest(value=value), self.assertRaisesRegex(SystemExit, "snapshot failed executable"):
                self.run_cli(*argv)
            self.assertEqual(sync.state_tree_manifest(self.state), before)
            self.assertEqual(sync.state_tree_manifest(self.target), installed)
        snapshot.write_text(original)
        self.run_cli(*argv)
        self.assertEqual((self.target / "LOCAL.txt").read_text(), "restore")
        snapshots = self.snapshot_names()
        self.assertEqual(self.run_cli(*argv)[1]["status"], "already-current")
        self.assertEqual(self.snapshot_names(), snapshots)

    def test_recursive_exclusions_in_portable_convert_sync_and_rollback(self):
        source = self.project / "skills/alpha"
        secret = source / "nested/.DS_Store/ignored.txt"
        secret.parent.mkdir(parents=True)
        secret.write_text("source-only transient")
        (source / "nested/.git").write_text("ignored Git metadata")
        kept = source / "nested/kept.txt"
        kept.write_text("old")
        external = self.root / "external-alpha"
        self.registry["groups"]["alpha"]["roles"].pop("local")
        self.save()
        self.run_cli("convert", "alpha", "--source-path", str(source), "--source-role", "repo",
                     "--target-path", str(external), "--target-role", "external")
        self.assertFalse((external / "nested/.DS_Store").exists())
        self.assertFalse((external / "nested/.git").exists())
        kept.write_text("new")
        synced = self.run_cli("sync", "alpha", "--source", "repo")[1]
        payload = self.state / "snapshots/alpha" / synced["snapshot"] / "external"
        self.assertFalse((payload / "nested/.DS_Store").exists())
        self.assertEqual((external / "nested/kept.txt").read_text(), "new")
        self.run_cli("rollback", "alpha", "--snapshot", synced["snapshot"], "--roles", "external")
        self.assertEqual((external / "nested/kept.txt").read_text(), "old")
        self.assertEqual(kept.read_text(), "new")
        self.assertEqual(secret.read_text(), "source-only transient")
        self.run_cli("sync", "alpha", "--source", "repo")
        self.assertEqual((external / "nested/kept.txt").read_text(), "new")

    def test_builder_backup_move_failure_and_first_publication_failure(self):
        output = self.project / "dist/codex"
        previous = sync.state_tree_manifest(output)
        sources = sync.state_tree_manifest(self.project / "skills")
        replace = os.replace
        def fail_backup(source, destination):
            if Path(source) == output and Path(destination).name == "artifact":
                raise OSError("backup move fault")
            return replace(source, destination)
        with patch.object(os, "replace", side_effect=fail_backup):
            with self.assertRaisesRegex(OSError, "backup move fault"):
                builder.build("codex", [], None, True)
        self.assertEqual(sync.state_tree_manifest(output), previous)
        self.assertEqual(sync.state_tree_manifest(self.project / "skills"), sources)
        self.assertFalse(list(output.parent.glob(".codex-*-*")))
        fresh = self.root / "first-build/codex"
        def fail_first_publication(source, destination):
            if Path(destination) == fresh:
                raise OSError("first publication fault")
            return replace(source, destination)
        with patch.object(os, "replace", side_effect=fail_first_publication):
            with self.assertRaisesRegex(OSError, "first publication fault"):
                builder.build("codex", [], str(fresh), False)
        self.assertFalse(fresh.exists())
        self.assertFalse(list(fresh.parent.iterdir()))
        self.assertEqual(sync.state_tree_manifest(output), previous)
        builder.build("codex", [], None, True)
        self.assertEqual(sync.state_tree_manifest(output), previous)

    def test_artifact_execute_bit_corruption_rejected_before_repair_mutation(self):
        skill = self.project / "skills/alpha"
        for relative in ["run.sh", "scripts/nested/run.sh", "agent-builds/codex/override.sh"]:
            src = skill / relative
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text("#!/bin/sh\nexit 0\n")
            src.chmod(0o755)
        builder.build("codex", [], None, True)
        self.repair()
        for relative in ["run.sh", "scripts/nested/run.sh", "override.sh"]:
            artifact = self.project / "dist/codex/skills/alpha" / relative
            artifact.chmod(0o644)
            before = (self.state / "registry.json").read_bytes()
            snapshots = self.snapshot_names()
            with self.subTest(relative=relative), self.assertRaisesRegex(SystemExit, "no trusted"):
                self.repair()
            self.assertEqual((self.state / "registry.json").read_bytes(), before)
            self.assertEqual(self.snapshot_names(), snapshots)
            self.assertEqual((self.target / relative).stat().st_mode & 0o111, 0o111)
            self.assertTrue(any(i["code"] == "agent-build-invalid" for i in self.report()["issues"]))
            builder.build("codex", [], None, True)
            self.assertEqual(self.repair()[1]["status"], "already-current")

    def test_recursive_transients_are_excluded_across_build_report_repair_and_rollback(self):
        override = self.project / "skills/alpha/agent-builds/codex"
        excluded = [".git", "nested/.git", "other/.git/run.sh", ".DS_Store/run.sh", "nested/.DS_Store/run.sh"]
        included = [".git-hooks/run.sh", ".DS_Store-data/run.sh", "nested/run.sh"]
        for relative in excluded + included:
            path = override / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("old")
        builder.build("codex", [], None, True)
        self.repair()
        for relative in excluded:
            self.assertFalse((self.target / relative).exists())
            (override / relative).write_text("new")
        self.assertEqual(self.repair()[1]["status"], "already-current")
        self.assertNotIn("agent-build-stale", self.report()["skills"][0]["statuses"])
        for relative in included:
            path = override / relative
            self.assertEqual((self.target / relative).read_text(), "old")
            path.write_text("new")
            before = (self.state / "registry.json").read_bytes()
            snapshots = self.snapshot_names()
            with self.subTest(relative=relative), self.assertRaisesRegex(SystemExit, "stale or legacy"):
                self.repair()
            self.assertEqual((self.state / "registry.json").read_bytes(), before)
            self.assertEqual(self.snapshot_names(), snapshots)
            builder.build("codex", [], None, True)
            repaired = self.repair()[1]
            self.assertEqual((self.target / relative).read_text(), "new")
            self.assertEqual(self.repair()[1]["status"], "already-current")
            self.run_cli("rollback", "alpha", "--snapshot", repaired["snapshot"], "--roles", "local")
            self.assertEqual((self.target / relative).read_text(), "old")
            self.repair()

    def test_later_invalid_mode_record_cannot_supply_partial_builds(self):
        original = self.manifest_path.read_text()
        before = (self.state / "registry.json").read_bytes()
        for value in (None, [], {"SKILL.md": False}, {"SKILL.md": 0o777}):
            manifest = json.loads(original)
            manifest["skills"][1]["output_modes"] = value
            self.manifest_path.write_text(json.dumps(manifest))
            with self.subTest(value=value), self.assertRaisesRegex(SystemExit, "no trusted"):
                self.repair()
            self.assertEqual((self.state / "registry.json").read_bytes(), before)
            self.assertFalse(self.snapshot_names())
            self.assertTrue(all(not s["agent_builds"]["codex"]["present"] for s in self.report()["skills"]))
        self.manifest_path.write_text(original)
        self.assertEqual(self.repair()[1]["status"], "already-current")

    def test_legacy_build_evidence_requires_rebuild_in_report_and_repair(self):
        before = (self.state / "registry.json").read_bytes()
        for field in ("input_digest", "output_modes"):
            manifest = json.loads(self.manifest_path.read_text())
            manifest["skills"][0].pop(field)
            self.manifest_path.write_text(json.dumps(manifest))
            alpha = self.report()["skills"][0]
            self.assertTrue(alpha["agent_builds"]["codex"]["rebuild_required"])
            self.assertIn("agent-build-stale", alpha["statuses"])
            self.assertEqual(self.run_cli("relationships", "--strict")[0], 2)
            with self.assertRaisesRegex(SystemExit, "stale or legacy"):
                self.repair()
            self.assertEqual((self.state / "registry.json").read_bytes(), before)
            self.assertFalse(self.snapshot_names())
            builder.build("codex", [], None, True)
            self.assertEqual(self.run_cli("relationships", "--strict")[0], 0)
            self.assertEqual(self.repair()[1]["status"], "already-current")
            before = (self.state / "registry.json").read_bytes()

    def test_snapshot_mode_corruption_rejected_before_rollback_mutation(self):
        src = self.project / "skills/alpha/scripts/run.sh"
        src.parent.mkdir()
        src.write_text("#!/bin/sh\nexit 0\n")
        src.chmod(0o755)
        builder.build("codex", [], None, True)
        self.repair()
        installed = self.target / "scripts/run.sh"
        installed.chmod(0o644)
        repaired = self.repair()[1]
        payload = self.state / "snapshots/alpha" / repaired["snapshot"] / "local-codex/scripts/run.sh"
        payload.chmod(0o755)
        before = (self.state / "registry.json").read_bytes()
        snapshots = self.snapshot_names()
        argv = ("rollback", "alpha", "--snapshot", repaired["snapshot"], "--roles", "local")
        with self.assertRaisesRegex(SystemExit, "snapshot failed executable permission verification"):
            self.run_cli(*argv)
        self.assertEqual((self.state / "registry.json").read_bytes(), before)
        self.assertEqual(self.snapshot_names(), snapshots)
        self.assertEqual(installed.stat().st_mode & 0o111, 0o111)
        payload.chmod(0o644)
        self.run_cli(*argv)
        self.assertEqual(installed.stat().st_mode & 0o111, 0)
        snapshots = self.snapshot_names()
        self.assertEqual(self.run_cli(*argv)[1]["status"], "already-current")
        self.assertEqual(self.snapshot_names(), snapshots)

    def test_new_commands_run_from_every_distributed_adapter_without_git(self):
        for adapter in sorted((ROOT / "platforms").glob("*/adapter.json")):
            agent = adapter.parent.name
            output = self.root / "artifacts" / agent
            subprocess.run([sys.executable, str(ROOT / "scripts/agent_build.py"), agent,
                            "--skill", "sync-skills", "--output", str(output)],
                           check=True, capture_output=True)
            manifest = json.loads((output / ".agent-build.json").read_text())
            built = output / manifest["skills"][0]["path"]
            script = built / "scripts/skill_sync.py"
            environment = dict(os.environ, PATH="", PYTHONPATH="", PYTHONDONTWRITEBYTECODE="1")
            (self.target / "LOCAL.txt").write_text(agent)
            argv = [sys.executable, "-S", str(script), "--project-root", str(self.project),
                    "--state-dir", str(self.state), "repair-agent-install", "alpha", "--agent", "codex",
                    "--allow-development", "--discard-local-changes"]
            first = subprocess.run(argv, cwd=self.root, env=environment, capture_output=True, text=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(json.loads(first.stdout)["status"], "reinstalled")
            snapshots = self.snapshot_names()
            second = subprocess.run(argv, cwd=self.root, env=environment, capture_output=True, text=True)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(json.loads(second.stdout)["status"], "already-current")
            self.assertEqual(self.snapshot_names(), snapshots)

    def test_corrupt_manifest_cannot_supply_repair(self):
        (self.target / "LOCAL.txt").write_text("preserve")
        before = (self.state / "registry.json").read_bytes()
        manifest = json.loads(self.manifest_path.read_text())
        manifest["skills"][1]["output_digest"] = "0" * 64
        self.manifest_path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(SystemExit, "no trusted"):
            self.repair()
        self.assertEqual((self.target / "LOCAL.txt").read_text(), "preserve")
        self.assertEqual((self.state / "registry.json").read_bytes(), before)
        self.assertFalse(self.snapshot_names())

    def test_registry_metadata_identity_conflict(self):
        for metadata_id in ("alpha", "unknown"):
            with self.subTest(metadata_id=metadata_id):
                text = (self.target / "SKILL.md").read_text().replace('sync_id: "alpha"', f'sync_id: "{metadata_id}"')
                (self.target / "SKILL.md").write_text(text)
                self.registry["groups"]["alpha"]["roles"].pop("local", None)
                self.registry["groups"]["gamma"]["roles"]["local"] = str(self.target)
                self.save()
                report = self.report()
                self.assertTrue(all(not s["local_installs"] for s in report["skills"]))
                self.assertTrue(any(i["code"] == "identity-conflict" for i in report["issues"]))
                self.assertIn("identity-conflict", report["unlinked_local_skills"][0]["statuses"])
                gamma = next(s for s in report["skills"] if s["sync_id"] == "gamma")
                self.assertIn("identity-conflict", gamma["statuses"])

    def test_unknown_cross_agent_and_outside_location_rejected_before_persist(self):
        before = (self.state / "registry.json").read_bytes()
        for agent, derived, path in (("bogus", "build:bogus", self.target),
                                     ("codex", "build:workbuddy", self.target),
                                     ("codex", "build:codex", self.root / "outside"),
                                     ("codex", "build:codex", self.local)):
            with self.subTest(agent=agent, derived=derived, path=path), self.assertRaises(SystemExit):
                self.run_cli("link-location", "alpha", "--location-id", "local:codex", "--kind", "local",
                             "--agent-id", agent, "--derived-from", derived, "--path", str(path))
            self.assertEqual((self.state / "registry.json").read_bytes(), before)
        argv = ("link-location", "alpha", "--location-id", "local:codex", "--kind", "local",
                "--agent-id", "codex", "--path", str(self.target))
        self.assertEqual(self.run_cli(*argv)[0], 0)
        self.assertEqual(self.run_cli(*argv)[0], 0)
        self.assertEqual(len(sync.load_registry(self.state)["groups"]["alpha"]["locations"]), 1)

    def test_precise_build_provenance_cannot_cross_agent_on_same_path(self):
        legacy = self.root / "home/.agents/skills/alpha"
        legacy.parent.mkdir(parents=True)
        shutil.copytree(self.project / "dist/codex/skills/alpha", legacy)
        codex_adapter = self.project / "platforms/codex/adapter.json"
        adapter_data = json.loads(codex_adapter.read_text())
        adapter_data["local_skill_roots"].append(
            {"type": "home-relative", "path": ".agents/skills"}
        )
        codex_adapter.write_text(json.dumps(adapter_data))
        self._write_workbuddy_edition_adapters()
        self.registry["groups"]["alpha"]["locations"] = {
            "local:workbuddy": {
                "kind": "local",
                "agent_id": "workbuddy",
                "derived_from": "build:workbuddy",
                "path": str(legacy),
            }
        }
        self.save()
        before = (self.state / "registry.json").read_bytes()
        for extra in ((), ("--derived-from", "build:codex")):
            with self.subTest(extra=extra):
                with self.assertRaisesRegex(SystemExit, "cannot change agent_id"):
                    self.run_cli(
                        "link-location", "alpha", "--location-id", "local:workbuddy",
                        "--kind", "local", "--agent-id", "codex", "--path", str(legacy),
                        "--replace", *extra,
                    )
                self.assertEqual((self.state / "registry.json").read_bytes(), before)
                recorded = sync.load_registry(self.state)["groups"]["alpha"]["locations"]["local:workbuddy"]
                self.assertEqual(recorded["agent_id"], "workbuddy")
                self.assertEqual(recorded["derived_from"], "build:workbuddy")

    def test_malformed_location_record_is_rejected_before_overwrite(self):
        self.registry["groups"]["alpha"]["locations"] = {"local:codex": "CORRUPT"}
        self.save()
        before = (self.state / "registry.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "malformed location record"):
            self.run_cli(
                "link-location", "alpha", "--location-id", "local:codex",
                "--kind", "local", "--agent-id", "codex", "--path", str(self.target),
            )
        self.assertEqual((self.state / "registry.json").read_bytes(), before)

    def test_identical_symlink_install_rejected_without_state(self):
        store = self.local / ".alpha-store"
        self.target.rename(store)
        self.target.symlink_to(store, target_is_directory=True)
        before = (self.state / "registry.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "symbolic-link"):
            self.repair()
        self.assertTrue(self.target.is_symlink())
        self.assertEqual((self.state / "registry.json").read_bytes(), before)
        self.assertFalse(self.snapshot_names())

    def test_install_recovery_fault_matrix(self):
        original_replace = os.replace
        original_digest = sync.relationship_digest_tree
        for post_install in (False, True):
            for recovery_fails in (False, True):
                with self.subTest(post_install=post_install, recovery_fails=recovery_fails):
                    if self.target.exists():
                        shutil.rmtree(self.target)
                    shutil.copytree(self.project / "dist/codex/skills/alpha", self.target)
                    (self.target / "LOCAL.txt").write_text("preserve")
                    before = (self.state / "registry.json").read_bytes()
                    installed = False
                    def replace(source, target):
                        nonlocal installed
                        if Path(source).name == "new":
                            if not post_install:
                                raise OSError("install fault")
                            installed = True
                        if Path(source).name == "previous" and recovery_fails:
                            raise OSError("recovery fault")
                        return original_replace(source, target)
                    def digest(path, **kwargs):
                        if post_install and installed and Path(path) == self.target:
                            return "0" * 64
                        return original_digest(path, **kwargs)
                    with patch.object(os, "replace", side_effect=replace), patch.object(sync, "relationship_digest_tree", side_effect=digest):
                        with self.assertRaises(SystemExit) as failure:
                            self.repair()
                    self.assertIn("snapshot:", str(failure.exception))
                    self.assertEqual((self.state / "registry.json").read_bytes(), before)
                    if recovery_fails:
                        self.assertIn("Recovery files preserved", str(failure.exception))
                        backups = list(self.local.glob(".alpha-install-*/previous/LOCAL.txt"))
                        self.assertTrue(backups)
                        self.assertTrue(all(p.read_text() == "preserve" for p in backups))
                        for directory in self.local.glob(".alpha-install-*"):
                            shutil.rmtree(directory)
                    else:
                        self.assertEqual((self.target / "LOCAL.txt").read_text(), "preserve")
                        self.assertFalse(list(self.local.glob(".alpha-install-*")))
                    snapshot = self.state / "snapshots/alpha" / self.snapshot_names()[-1] / "local-codex/LOCAL.txt"
                    self.assertEqual(snapshot.read_text(), "preserve")

    def test_repair_snapshot_can_be_rolled_back(self):
        for legacy_role in (True, False):
            with self.subTest(legacy_role=legacy_role):
                if not legacy_role:
                    registry = sync.load_registry(self.state)
                    registry["groups"]["alpha"]["roles"].pop("local")
                    sync.save_registry(self.state, registry)
                (self.target / "LOCAL.txt").write_text("restore this")
                with self.assertRaisesRegex(SystemExit, "existing copy was preserved"):
                    self.run_cli("repair-agent-install", "alpha", "--agent", "codex")
                code, repaired = self.repair()
                self.assertEqual(code, 0)
                snapshots = self.snapshot_names()
                self.assertEqual(self.repair()[1]["status"], "already-current")
                self.assertEqual(self.snapshot_names(), snapshots)
                argv = ("rollback", "alpha", "--snapshot", repaired["snapshot"], "--roles", "local")
                self.assertEqual(self.run_cli(*argv)[0], 0)
                self.assertEqual((self.target / "LOCAL.txt").read_text(), "restore this")
                snapshots = self.snapshot_names()
                self.assertEqual(self.run_cli(*argv)[1]["status"], "already-current")
                self.assertEqual(self.snapshot_names(), snapshots)

    def test_rollback_rejects_corrupt_snapshot_before_mutation(self):
        (self.target / "LOCAL.txt").write_text("original")
        _, repaired = self.repair()
        directory = self.state / "snapshots/alpha" / repaired["snapshot"]
        (directory / "local-codex/LOCAL.txt").write_text("corrupt")
        before = (self.state / "registry.json").read_bytes()
        snapshots = self.snapshot_names()
        with self.assertRaisesRegex(SystemExit, "digest verification"):
            self.run_cli("rollback", "alpha", "--snapshot", repaired["snapshot"])
        self.assertFalse((self.target / "LOCAL.txt").exists())
        self.assertEqual(self.snapshot_names(), snapshots)
        self.assertEqual((self.state / "registry.json").read_bytes(), before)

    def test_report_missing_source_with_existing_builds(self):
        self.assertEqual(self.run_cli("relationships")[0], 0)
        shutil.rmtree(self.project / "skills/alpha")
        self.assertEqual(self.run_cli("relationships")[0], 0)
        report = self.report()
        self.assertEqual(report["summary"]["build_complete_count"], 1)
        self.assertIn("missing-copy", report["skills"][0]["statuses"])

    def test_healthy_project_only_passes_strict(self):
        shutil.rmtree(self.target)
        self.registry["groups"]["alpha"]["roles"].pop("local")
        self.save()
        self.assertEqual(self.run_cli("relationships", "--strict")[0], 0)
        self.manifest_path.unlink()
        self.assertEqual(self.run_cli("relationships", "--strict")[0], 2)

    def test_output_path_identity_and_containment_matrix(self):
        related = self.root / "related/skills"
        shutil.copytree(self.project / "skills/alpha", related / "alpha")
        self.registry["projects"] = {"related": {"skill_roots": [str(related)]}}
        self.save()
        alias = self.root / "alias"
        alias.symlink_to(self.local, target_is_directory=True)
        before = rel.digest_tree(self.target)
        registry_before = (self.state / "registry.json").read_bytes()
        for output in (self.target, self.target / "reports", self.local, self.root / "home",
                       alias / "alpha/reports", related / "alpha/reports", related.parent,
                       self.project, self.project / "reports", self.state, self.state / "snapshots"):
            with self.subTest(output=output), self.assertRaisesRegex(SystemExit, "protected path"):
                self.run_cli("relationships", "--output-dir", str(output))
            self.assertEqual(rel.digest_tree(self.target), before)
            self.assertEqual((self.state / "registry.json").read_bytes(), registry_before)
        file = self.root / "file"
        file.write_text("keep")
        with self.assertRaisesRegex(SystemExit, "regular directory"):
            self.run_cli("relationships", "--output-dir", str(file))
        self.assertEqual(file.read_text(), "keep")
        peer = self.root / "allowed"
        peer.mkdir()
        (peer / "keep").write_text("keep")
        self.assertEqual(self.run_cli("relationships", "--output-dir", str(peer))[0], 0)
        self.assertEqual(self.run_cli("relationships", "--output-dir", str(peer))[0], 0)
        self.assertEqual((peer / "keep").read_text(), "keep")

    def test_case_alias_output_protection(self):
        upper = self.local.with_name("SKILLS")
        if upper.exists():
            self.assertTrue(os.path.samefile(upper, self.local))
            with self.assertRaisesRegex(SystemExit, "protected path"):
                self.run_cli("relationships", "--output-dir", str(upper / "alpha/reports"))
        else:
            upper.mkdir()
            original = os.path.samefile
            def samefile(a, b):
                if {str(a), str(b)} == {str(upper), str(self.local)}:
                    return True
                return original(a, b)
            with patch.object(os.path, "samefile", side_effect=samefile):
                with self.assertRaises(rel.RelationshipError):
                    rel.validate_output_directory(upper / "alpha/reports", self.state, self.project, [self.local])

    def test_stale_exit_code_and_retry_are_documented_and_executable(self):
        with patch.object(sync, "generate_and_write", side_effect=rel.RelationshipError("injected")):
            code, result = self.run_cli("rename", "alpha", "--to", "alpha", "--name", "renamed")
        self.assertEqual(code, 2)
        self.assertEqual(result["report_status"], "stale")
        self.assertEqual(sync.load_registry(self.state)["groups"]["alpha"]["name"], "renamed")
        retry = subprocess.run(shlex.split(result["report_retry_command"]), capture_output=True, text=True)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        for name in ("SKILL.md", "README.md", "README.zh-CN.md"):
            text = (ROOT / "skills/sync-skills" / name).read_text()
            for token in ("2", "report_retry_command", "project-only", "--strict"):
                self.assertIn(token, text)

    def test_optional_git_missing_and_malformed_registry(self):
        with patch.dict(os.environ, {"PATH": str(self.root / "no-tools")}):
            self.assertEqual(self.run_cli("relationships")[0], 0)
        path = self.state / "registry.json"
        path.write_text("{malformed")
        before_reports = (self.state / "reports/skill-relationships.json").read_bytes()
        with self.assertRaises((ValueError, SystemExit)):
            self.run_cli("relationships")
        self.assertEqual(path.read_text(), "{malformed")
        self.assertEqual((self.state / "reports/skill-relationships.json").read_bytes(), before_reports)

    def test_installed_skill_can_generate_report(self):
        # Real adapters and real portable Skill, then execute outside the checkout
        # using only the standard library (-S) and no optional executables.
        for agent, relative in (("antigravity", "sync-skills"), ("codex", "skills/sync-skills"),
                                ("dsh", "sync-skills"), ("opencode", "sync-skills"),
                                ("workbuddy", "sync-skills")):
            output = self.root / f"distribution-{agent}"
            built = subprocess.run([sys.executable, str(ROOT / "scripts/agent_build.py"), agent,
                                    "--skill", "sync-skills", "--output", str(output)], capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            installed = self.root / f"installed-{agent}"
            shutil.copytree(output / relative, installed)
            shutil.rmtree(output)
            env = dict(os.environ, PATH=str(self.root / "no-tools"))
            command = [sys.executable, "-S", str(installed / "scripts/skill_sync.py"),
                       "--project-root", str(self.project), "--state-dir", str(self.state), "relationships"]
            result = subprocess.run(command, cwd=self.root, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["report_status"], "fresh")

    def test_report_double_failure_preserves_backups(self):
        self.run_cli("relationships")
        output = self.state / "reports"
        before = (output / "skill-relationships.json").read_bytes()
        original = os.replace
        def replace(source, target):
            if Path(source).name in {"staged-1", "backup-0"}:
                raise OSError("report fault")
            return original(source, target)
        with patch.object(os, "replace", side_effect=replace):
            with self.assertRaisesRegex(SystemExit, "report backups preserved"):
                self.run_cli("relationships")
        backups = list(output.glob(".relationship-report-*/backup-0"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), before)
        self.assertEqual(self.run_cli("relationships")[0], 0)
        self.assertEqual(backups[0].read_bytes(), before)

    def test_direct_install_and_snapshot_path_boundaries(self):
        source = self.project / "dist/codex/skills/alpha"
        before = rel.digest_tree(source)
        for target in (source, source / "nested", source.parent):
            with self.subTest(target=target), self.assertRaises(SystemExit):
                sync.atomic_install_build(source, target, "alpha", before)
            self.assertEqual(rel.digest_tree(source), before)
        alias = self.root / "source-alias"
        alias.symlink_to(source, target_is_directory=True)
        with self.assertRaises(SystemExit):
            sync.atomic_install_build(source, alias, "alpha", before)
        file = self.local / "file"
        file.write_text("keep")
        with self.assertRaises(SystemExit):
            sync.atomic_install_build(source, file, "alpha", before)
        self.assertEqual(file.read_text(), "keep")
        for state in (self.target, self.target / "state", self.target.parent):
            with self.subTest(state=state), self.assertRaisesRegex(SystemExit, "must not overlap"):
                sync.create_agent_install_snapshot(state, "alpha", "codex", self.target, {})
        empty = self.local / "empty"
        empty.mkdir()
        sync.atomic_install_build(source, empty, "alpha", before)
        self.assertEqual(rel.digest_tree(empty), before)
        absent = self.local / "absent"
        sync.atomic_install_build(source, absent, "alpha", before)
        self.assertEqual(rel.digest_tree(absent), before)

    def test_required_git_guard_fails_closed(self):
        result = subprocess.run([sys.executable, str(ROOT / "scripts/pr_review_guard.py")],
                                env=dict(os.environ, PATH=str(self.root / "no-tools")),
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("git", result.stderr)
        self.assertNotIn("PASS:", result.stdout)

    def test_recursive_exclusions_in_generated_artifact(self):
        skill = self.project / "skills/alpha"
        for prefix in (Path("."), Path("nested/deep")):
            for name in ("node_modules", "dist", "__pycache__", ".git"):
                directory = skill / prefix / name
                directory.mkdir(parents=True, exist_ok=True)
                (directory / "private.txt").write_text("transient")
            (skill / prefix / ".DS_Store").write_text("transient")
            (skill / prefix / "module.pyc").write_text("transient")
        builder.build("codex", [], None, True)
        output = self.project / "dist/codex/skills/alpha"
        self.assertFalse(list(output.rglob("private.txt")))
        self.assertFalse(list(output.rglob("*.pyc")))
        self.assertFalse(list(output.rglob(".DS_Store")))
        self.assertEqual(self.report()["summary"]["build_complete_count"], 2)

    def test_codex_official_root_and_legacy_root_share_attribution(self):
        adapters, _ = rel.load_adapters(ROOT, [], {"HOME": str(self.root / "home")})
        codex = next(a for a in adapters if a["id"] == "codex")
        paths = {r.get("path") for r in codex["local_skill_roots"]}
        self.assertIn(str(self.root / "home/.agents/skills"), paths)
        self.assertIn(str(self.root / "home/.codex/skills"), paths)
        workbuddy = next(a for a in adapters if a["id"] == "workbuddy")
        wb_paths = {r.get("path") for r in workbuddy["local_skill_roots"]}
        self.assertEqual(wb_paths, {
            str(self.root / "home/.workbuddy/skills"),
            str(self.root / "home/.agents/skills"),
        })
        workbuddy_ai = next(a for a in adapters if a["id"] == "workbuddy-ai")
        wb_ai_paths = {r.get("path") for r in workbuddy_ai["local_skill_roots"]}
        self.assertEqual(wb_ai_paths, {str(self.root / "home/.workbuddy-ai/skills")})
        self.assertNotIn(str(self.root / "home/.workbuddy-ai/skills"), wb_paths)
        self.assertNotIn(str(self.root / "home/.workbuddy/skills"), wb_ai_paths)
        dsh = next(a for a in adapters if a["id"] == "dsh")
        dsh_paths = {r.get("path") for r in dsh["local_skill_roots"]}
        self.assertEqual(dsh_paths, {
            str(self.root / "home/.dsh/skills"),
            str(self.root / "home/.agents/skills"),
        })
        self.assertNotIn(str(self.root / "home/.dsh/skills"), wb_paths)
        self.assertNotIn(str(self.root / "home/.dsh/skills"), wb_ai_paths)
        self.assertNotIn(str(self.root / "home/.workbuddy/skills"), dsh_paths)
        self.assertNotIn(str(self.root / "home/.workbuddy-ai/skills"), dsh_paths)
        opencode = next(a for a in adapters if a["id"] == "opencode")
        opencode_paths = {r.get("path") for r in opencode["local_skill_roots"]}
        self.assertEqual(opencode_paths, {
            str(self.root / "home/.config/opencode/skills"),
            str(self.root / "home/.claude/skills"),
            str(self.root / "home/.agents/skills"),
        })
        self.assertNotIn(str(self.root / "home/.config/opencode/skills"), wb_paths)
        self.assertNotIn(str(self.root / "home/.config/opencode/skills"), wb_ai_paths)
        self.assertNotIn(str(self.root / "home/.config/opencode/skills"), dsh_paths)
        self.assertNotIn(str(self.root / "home/.claude/skills"), wb_paths)
        self.assertNotIn(str(self.root / "home/.claude/skills"), dsh_paths)
        self.assertNotIn(str(self.root / "home/.workbuddy/skills"), opencode_paths)
        self.assertNotIn(str(self.root / "home/.workbuddy-ai/skills"), opencode_paths)
        self.assertNotIn(str(self.root / "home/.dsh/skills"), opencode_paths)
        self.assertNotIn(str(self.root / "home/.codex/skills"), opencode_paths)
        antigravity = next(a for a in adapters if a["id"] == "antigravity")
        antigravity_paths = {r.get("path") for r in antigravity["local_skill_roots"]}
        self.assertEqual(antigravity_paths, {
            str(self.root / "home/.gemini/config/skills"),
            str(self.root / "home/.agents/skills"),
        })
        for other_paths in (paths, wb_paths, wb_ai_paths, dsh_paths, opencode_paths):
            self.assertNotIn(str(self.root / "home/.gemini/config/skills"), other_paths)
        for excluded_path in (
            "home/.workbuddy/skills",
            "home/.workbuddy-ai/skills",
            "home/.dsh/skills",
            "home/.codex/skills",
            "home/.config/opencode/skills",
            "home/.claude/skills",
            "home/.gemini/antigravity-cli/skills",
            "home/.gemini/skills",
            "home/.gemini/antigravity/skills",
        ):
            self.assertNotIn(str(self.root / excluded_path), antigravity_paths)
        shared_legacy = [r for r in rel.deduplicate_roots(adapters)
                         if r.get("path") == str(self.root / "home/.agents/skills")]
        self.assertEqual(len(shared_legacy), 1)
        self.assertEqual(shared_legacy[0]["agent_ids"], ["antigravity", "codex", "dsh", "opencode", "workbuddy"])
        antigravity_native = [r for r in rel.deduplicate_roots(adapters)
                              if r.get("path") == str(self.root / "home/.gemini/config/skills")]
        self.assertEqual(len(antigravity_native), 1)
        self.assertEqual(antigravity_native[0]["agent_ids"], ["antigravity"])
        preferences = rel.agent_root_preferences(adapters)
        self.assertEqual(
            [r.get("path") for r in preferences["antigravity"]["native"]],
            [str(self.root / "home/.gemini/config/skills")],
        )
        self.assertEqual(
            [r.get("path") for r in preferences["antigravity"]["compatibility"]],
            [str(self.root / "home/.agents/skills")],
        )
        claude_compat = [r for r in rel.deduplicate_roots(adapters)
                         if r.get("path") == str(self.root / "home/.claude/skills")]
        self.assertEqual(len(claude_compat), 1)
        self.assertEqual(claude_compat[0]["agent_ids"], ["opencode"])
        env_names = {root["resolver"] for root in workbuddy["local_skill_roots"] + workbuddy_ai["local_skill_roots"]}
        self.assertTrue(all(not name.startswith("env:WORKBUDDY_CONFIG_DIR") for name in env_names))
        dsh_env_names = {root["resolver"] for root in dsh["local_skill_roots"]}
        self.assertTrue(all(not name.startswith("env:DSH_") for name in dsh_env_names))
        antigravity_env_names = {root["resolver"] for root in antigravity["local_skill_roots"]}
        self.assertTrue(all(not name.startswith("env:") for name in antigravity_env_names))
        opencode_resolvers = {root.get("path"): root["resolver"] for root in opencode["local_skill_roots"]}
        self.assertEqual(
            opencode_resolvers[str(self.root / "home/.config/opencode/skills")],
            "home-relative:.config/opencode/skills",
        )
        # A root claimed by two Builders is attributed to both, independent of adapter config.
        shared = str(self.root / "home/.shared/skills")
        adapters_shared, _ = rel.load_adapters(
            ROOT, [f"codex={shared}", f"workbuddy={shared}"], {"HOME": str(self.root / "home")}
        )
        shared_roots = [r for r in rel.deduplicate_roots(adapters_shared)
                        if set(r.get("agent_ids", [])) == {"codex", "workbuddy"}]
        self.assertGreaterEqual(len(shared_roots), 1)
        self.assertIn(shared, {root.get("path") for root in shared_roots})
        self.assertTrue(all(root["agent_ids"] == ["codex", "workbuddy"] for root in shared_roots))

    def test_opencode_xdg_root_fallback_and_repair(self):
        home = self.root / "home"
        xdg = self.root / "xdg"
        adapters, issues = rel.load_adapters(
            ROOT, [], {"HOME": str(home), "XDG_CONFIG_HOME": str(xdg)}
        )
        self.assertEqual(issues, [])
        opencode = next(adapter for adapter in adapters if adapter["id"] == "opencode")
        by_path = {root.get("path"): root for root in opencode["local_skill_roots"]}
        xdg_root = xdg / "opencode/skills"
        self.assertEqual(by_path[str(xdg_root)]["resolver"], "env:XDG_CONFIG_HOME/opencode/skills")
        self.assertEqual(by_path[str(xdg_root)]["status"], "missing-root")
        self.assertNotIn(str(home / ".config/opencode/skills"), by_path)

        adapters_default, _ = rel.load_adapters(ROOT, [], {"HOME": str(home)})
        opencode_default = next(adapter for adapter in adapters_default if adapter["id"] == "opencode")
        default_by_path = {root.get("path"): root for root in opencode_default["local_skill_roots"]}
        self.assertEqual(
            default_by_path[str(home / ".config/opencode/skills")]["resolver"],
            "home-relative:.config/opencode/skills",
        )
        self.assertNotIn(str(xdg_root), default_by_path)

        bad_resolvers = (
            {"type": "env", "name": "XDG_CONFIG_HOME", "path": "../escape"},
            {"type": "env", "name": "XDG_CONFIG_HOME", "path": "/absolute"},
            {"type": "env", "name": "XDG_CONFIG_HOME", "path": "opencode\\skills"},
            {"type": "env", "name": "XDG_CONFIG_HOME", "default_home": "../escape"},
            {"type": "env", "name": "XDG_CONFIG_HOME", "default_home": None},
            {"type": "env", "name": "XDG_CONFIG_HOME", "default_home": ".config\\opencode\\skills"},
            {"type": "env", "name": "XDG_CONFIG_HOME", "required": True,
             "default_home": ".config/opencode/skills"},
            {"type": "env", "name": "XDG_CONFIG_HOME", "required": True, "default_home": None},
            {"type": "home-relative", "path": ".opencode\\skills"},
        )
        bad_platform = self.project / "platforms/opencode-invalid"
        bad_platform.mkdir()
        (bad_platform / "CHANGELOG.md").write_text("## [1.0.0] - 2026-09-08\n")
        for bad in bad_resolvers:
            with self.subTest(resolver=bad), self.assertRaises(rel.RelationshipError):
                rel.validate_resolver(bad, "root", {"HOME": str(home), "XDG_CONFIG_HOME": str(xdg)})
            (bad_platform / "adapter.json").write_text(json.dumps({
                "schema_version": 1, "id": "opencode-invalid", "version": "1.0.0",
                "artifact_version": "0.1.0", "skills_path": ".",
                "local_skill_roots": [bad],
            }))
            with self.subTest(resolver=bad), self.assertRaises(builder.BuildError):
                builder.read_adapter("opencode-invalid")
        shutil.rmtree(bad_platform)

        platform = self.project / "platforms/opencode"
        platform.mkdir()
        (platform / "adapter.json").write_text(json.dumps({
            "schema_version": 1, "id": "opencode", "version": "1.0.0",
            "artifact_version": "0.1.0", "skills_path": ".",
            "skill_append": "SKILL.append.md",
            "local_skill_roots": [{
                "type": "env", "name": "XDG_CONFIG_HOME",
                "path": "opencode/skills", "default_home": ".config/opencode/skills",
            }],
        }))
        (platform / "CHANGELOG.md").write_text("## [1.0.0] - 2026-09-08\n")
        shutil.copy2(ROOT / "platforms/opencode/SKILL.append.md", platform / "SKILL.append.md")
        builder.build("opencode", [], None, False)
        built = self.project / "dist/opencode/alpha"
        built_text = (built / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("## OpenCode Build Adaptation", built_text)
        self.assertIn("@alpha", built_text)
        install = xdg_root / "alpha"
        install.parent.mkdir(parents=True)
        shutil.copytree(built, install)
        (install / "LOCAL.txt").write_text("preserve")
        self.registry["groups"]["alpha"]["locations"] = {
            "local:opencode": {
                "kind": "local", "agent_id": "opencode", "path": str(install),
            }
        }
        self.save()
        with patch.dict(os.environ, {"HOME": str(home), "XDG_CONFIG_HOME": str(xdg)}):
            code, result = self.run_cli(
                "repair-agent-install", "alpha", "--agent", "opencode", "--discard-local-changes"
            )
        self.assertEqual(code, 0, result)
        self.assertEqual(result["status"], "reinstalled")
        self.assertEqual(rel.digest_tree(install), rel.digest_tree(built))
        self.assertFalse((install / "LOCAL.txt").exists())

    def test_antigravity_native_root_init_repair_and_undeclared_root_rejection(self):
        home = self.root / "home"
        native_root = home / ".gemini/config/skills"
        shared_root = home / ".agents/skills"
        native_root.mkdir(parents=True)
        shared_root.mkdir(parents=True)
        codex_adapter = self.project / "platforms/codex/adapter.json"
        codex_data = json.loads(codex_adapter.read_text(encoding="utf-8"))
        codex_data["local_skill_roots"].append({"type": "home-relative", "path": ".agents/skills"})
        codex_adapter.write_text(json.dumps(codex_data), encoding="utf-8")
        builder.build("codex", [], None, True)
        platform = self.project / "platforms/antigravity"
        shutil.copytree(ROOT / "platforms/antigravity", platform)
        builder.build("antigravity", [], None, False)
        built = self.project / "dist/antigravity/alpha"
        built_text = (built / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("## Antigravity Build Adaptation", built_text)
        self.assertIn("/alpha", built_text)

        # Undeclared CLI-only root must be rejected by link-location before persisting state.
        cli_only_target = home / ".gemini/antigravity-cli/skills/alpha"
        before_registry = (self.state / "registry.json").read_bytes()
        with patch.dict(os.environ, {"HOME": str(home)}):
            with self.assertRaisesRegex(SystemExit, "outside the antigravity adapter roots"):
                self.run_cli(
                    "link-location", "alpha",
                    "--location-id", "local:antigravity", "--kind", "local",
                    "--agent-id", "antigravity", "--path", str(cli_only_target),
                )
        self.assertEqual((self.state / "registry.json").read_bytes(), before_registry)
        self.assertFalse(cli_only_target.exists())

        # Unregistered antigravity install auto-initializes into its single native root
        # even when the shared ~/.agents/skills compatibility root also exists.
        install = native_root / "alpha"
        with patch.dict(os.environ, {"HOME": str(home)}):
            code, init_result = self.run_cli("repair-agent-install", "alpha", "--agent", "antigravity")
        self.assertEqual(code, 0, init_result)
        self.assertEqual(init_result["status"], "reinstalled")
        self.assertEqual(Path(init_result["target_path"]), install)
        self.assertFalse((shared_root / "alpha").exists())
        self.assertEqual(rel.digest_tree(install), rel.digest_tree(built))
        self.assertEqual(rel.execution_modes(install), rel.execution_modes(built))
        saved_registry = json.loads((self.state / "registry.json").read_text(encoding="utf-8"))
        registered = saved_registry["groups"]["alpha"]["locations"]["local:antigravity"]
        self.assertEqual(registered["agent_id"], "antigravity")
        self.assertEqual(Path(registered["path"]), install)

        # Second invocation is idempotent without writing snapshots.
        with patch.dict(os.environ, {"HOME": str(home)}):
            code, second_result = self.run_cli("repair-agent-install", "alpha", "--agent", "antigravity")
        self.assertEqual(code, 0, second_result)
        self.assertEqual(second_result["status"], "already-current")
        self.assertFalse(self.snapshot_names())

        # Local modification is rejected without --discard-local-changes, then repaired cleanly.
        (install / "LOCAL.txt").write_text("preserve", encoding="utf-8")
        before_registry = (self.state / "registry.json").read_bytes()
        with patch.dict(os.environ, {"HOME": str(home)}):
            with self.assertRaisesRegex(SystemExit, "--discard-local-changes"):
                self.run_cli("repair-agent-install", "alpha", "--agent", "antigravity")
        self.assertEqual((self.state / "registry.json").read_bytes(), before_registry)
        self.assertEqual((install / "LOCAL.txt").read_text(encoding="utf-8"), "preserve")
        self.assertFalse(self.snapshot_names())

        with patch.dict(os.environ, {"HOME": str(home)}):
            code, repaired = self.run_cli(
                "repair-agent-install", "alpha", "--agent", "antigravity", "--discard-local-changes"
            )
        self.assertEqual(code, 0, repaired)
        self.assertEqual(repaired["status"], "reinstalled")
        self.assertEqual(rel.digest_tree(install), rel.digest_tree(built))
        self.assertFalse((install / "LOCAL.txt").exists())

        with patch.dict(os.environ, {"HOME": str(home)}):
            code, after_repair = self.run_cli("repair-agent-install", "alpha", "--agent", "antigravity")
        self.assertEqual(code, 0, after_repair)
        self.assertEqual(after_repair["status"], "already-current")

    def test_unregistered_agent_does_not_hijack_other_agents_explicit_shared_install(self):
        home = self.root / "home"
        shared_root = home / ".agents/skills"
        native_root = home / ".gemini/config/skills"
        shared_root.mkdir(parents=True)
        native_root.mkdir(parents=True)
        codex_adapter = self.project / "platforms/codex/adapter.json"
        codex_data = json.loads(codex_adapter.read_text(encoding="utf-8"))
        codex_data["local_skill_roots"].append({"type": "home-relative", "path": ".agents/skills"})
        codex_adapter.write_text(json.dumps(codex_data), encoding="utf-8")
        for name in ("antigravity", "dsh", "opencode", "workbuddy"):
            shutil.copytree(ROOT / "platforms" / name, self.project / "platforms" / name)
        for name in ("codex", "antigravity", "dsh", "opencode", "workbuddy"):
            builder.build(name, [], None, True)

        codex_shared = shared_root / "alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", codex_shared)
        codex_before = rel.digest_tree(codex_shared)
        other_paths = {
            "dsh": home / ".dsh/skills/alpha",
            "opencode": home / ".config/opencode/skills/alpha",
            "workbuddy": home / ".workbuddy/skills/alpha",
        }
        for name, dest in other_paths.items():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(self.project / "dist" / name / "alpha", dest)

        def reset_registry():
            self.registry["groups"]["alpha"]["roles"]["local"] = str(codex_shared)
            self.registry["groups"]["alpha"]["locations"] = {
                "local:codex": {
                    "kind": "local", "agent_id": "codex",
                    "derived_from": "build:codex", "path": str(codex_shared),
                },
                **{
                    f"local:{name}": {
                        "kind": "local", "agent_id": name,
                        "derived_from": f"build:{name}", "path": str(dest),
                    }
                    for name, dest in other_paths.items()
                },
            }
            self.save()

        # Case 1: --discard-local-changes must initialize native ~/.gemini/config/skills/alpha
        # and leave Codex's explicitly owned ~/.agents/skills/alpha untouched.
        reset_registry()
        with patch.dict(os.environ, {"HOME": str(home)}):
            code, result = self.run_cli(
                "repair-agent-install", "alpha", "--agent", "antigravity", "--discard-local-changes"
            )
        self.assertEqual(code, 0, result)
        self.assertEqual(result["status"], "reinstalled")
        self.assertEqual(Path(result["target_path"]), native_root / "alpha")
        self.assertEqual(rel.digest_tree(codex_shared), codex_before)
        self.assertEqual(rel.digest_tree(native_root / "alpha"), rel.digest_tree(self.project / "dist/antigravity/alpha"))
        saved = json.loads((self.state / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual(Path(saved["groups"]["alpha"]["locations"]["local:codex"]["path"]), codex_shared)
        self.assertEqual(Path(saved["groups"]["alpha"]["locations"]["local:antigravity"]["path"]), native_root / "alpha")

        # Case 2: Even when Codex's shared path happens to contain Antigravity bytes,
        # already-current must not attach a second location ID for antigravity onto codex's path.
        shutil.rmtree(native_root / "alpha")
        shutil.rmtree(codex_shared)
        shutil.copytree(self.project / "dist/antigravity/alpha", codex_shared)
        reset_registry()
        with patch.dict(os.environ, {"HOME": str(home)}):
            code, result = self.run_cli("repair-agent-install", "alpha", "--agent", "antigravity")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["status"], "reinstalled")
        self.assertEqual(Path(result["target_path"]), native_root / "alpha")
        saved = json.loads((self.state / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual(Path(saved["groups"]["alpha"]["locations"]["local:codex"]["path"]), codex_shared)
        self.assertEqual(Path(saved["groups"]["alpha"]["locations"]["local:antigravity"]["path"]), native_root / "alpha")

        # Case 3: Pre-existing duplicate same-path ownership in locations is rejected
        # before any mutation on both repair-agent-install and rollback.
        snap = sync.create_agent_install_snapshot(
            self.state, "alpha", "antigravity", codex_shared,
            {"build_id": "build:antigravity", "output_digest": rel.digest_tree(codex_shared)},
        )
        reset_registry()
        self.registry["groups"]["alpha"]["locations"]["local:antigravity"] = {
            "kind": "local", "agent_id": "antigravity",
            "derived_from": "build:antigravity", "path": str(codex_shared),
        }
        self.save()
        before_reg = (self.state / "registry.json").read_bytes()
        with patch.dict(os.environ, {"HOME": str(home)}):
            with self.assertRaisesRegex(SystemExit, "already registered as"):
                self.run_cli("repair-agent-install", "alpha", "--agent", "antigravity")
            with self.assertRaisesRegex(SystemExit, "already registered as"):
                self.run_cli("rollback", "alpha", "--snapshot", snap, "--roles", "local")
        self.assertEqual((self.state / "registry.json").read_bytes(), before_reg)

    def test_portable_sync_refusal_prefers_registered_owner_over_alphabetical_agent(self):
        home = self.root / "home"
        shared_root = home / ".agents/skills"
        native_root = home / ".gemini/config/skills"
        shared_root.mkdir(parents=True)
        native_root.mkdir(parents=True)
        codex_adapter = self.project / "platforms/codex/adapter.json"
        codex_data = json.loads(codex_adapter.read_text(encoding="utf-8"))
        codex_data["local_skill_roots"].append({"type": "home-relative", "path": ".agents/skills"})
        codex_adapter.write_text(json.dumps(codex_data), encoding="utf-8")
        shutil.copytree(ROOT / "platforms/antigravity", self.project / "platforms/antigravity")
        builder.build("codex", [], None, True)
        builder.build("antigravity", [], None, False)

        shared_install = shared_root / "alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", shared_install)
        native_install = native_root / "alpha"
        shutil.copytree(self.project / "dist/antigravity/alpha", native_install)

        # Registered Codex owner on shared ~/.agents/skills must recommend codex, not antigravity.
        self.registry["groups"]["alpha"]["roles"]["local"] = str(shared_install)
        self.registry["groups"]["alpha"]["locations"] = {
            "local:codex": {
                "kind": "local", "agent_id": "codex",
                "derived_from": "build:codex", "path": str(shared_install),
            }
        }
        self.save()
        with patch.dict(os.environ, {"HOME": str(home)}):
            with self.assertRaisesRegex(SystemExit, "build codex and use repair-agent-install instead"):
                self.run_cli("sync", "alpha", "--source", "repo")

        # Unregistered shared-root copy must not arbitrarily recommend the alphabetically first Agent.
        self.registry["groups"]["alpha"]["locations"] = {}
        self.save()
        with patch.dict(os.environ, {"HOME": str(home)}):
            with self.assertRaisesRegex(SystemExit, "build the intended Agent and use repair-agent-install instead"):
                self.run_cli("sync", "alpha", "--source", "repo")

        # Exclusive native-root copy recommends its owning Agent.
        self.registry["groups"]["alpha"]["roles"]["local"] = str(native_install)
        self.save()
        with patch.dict(os.environ, {"HOME": str(home)}):
            with self.assertRaisesRegex(SystemExit, "build antigravity and use repair-agent-install instead"):
                self.run_cli("sync", "alpha", "--source", "repo")

        # Incomplete local records (missing or empty agent_id) outside declared roots
        # must still be protected fail-closed by portable sync refusal.
        outside_install = self.root / "outside-local/alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", outside_install)
        outside_before = rel.digest_tree(outside_install)
        for bad_record in (
            {"kind": "local", "path": str(outside_install)},
            {"kind": "local", "agent_id": "", "path": str(outside_install)},
        ):
            with self.subTest(bad_record=bad_record):
                self.registry["groups"]["alpha"]["roles"]["local"] = str(outside_install)
                self.registry["groups"]["alpha"]["locations"] = {"local:legacy": bad_record}
                self.save()
                with patch.dict(os.environ, {"HOME": str(home)}):
                    with self.assertRaisesRegex(SystemExit, "build the registered Agent and use repair-agent-install instead"):
                        self.run_cli("sync", "alpha", "--source", "repo")
                self.assertEqual(rel.digest_tree(outside_install), outside_before)

        # Stale local record assigning an Agent ID whose roots do not contain the target
        # must fall back to the matching root's Agent rather than recommending an unusable repair.
        shutil.copytree(ROOT / "platforms/workbuddy-ai", self.project / "platforms/workbuddy-ai")
        wb_ai_install = home / ".workbuddy-ai/skills/alpha"
        wb_ai_install.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(self.project / "dist/antigravity/alpha", wb_ai_install)
        self.registry["groups"]["alpha"]["roles"]["local"] = str(wb_ai_install)
        self.registry["groups"]["alpha"]["locations"] = {
            "local:stale": {
                "kind": "local", "agent_id": "codex",
                "derived_from": "build:codex", "path": str(wb_ai_install),
            }
        }
        self.save()
        with patch.dict(os.environ, {"HOME": str(home)}):
            with self.assertRaisesRegex(SystemExit, "build workbuddy-ai and use repair-agent-install instead"):
                self.run_cli("sync", "alpha", "--source", "repo")

    def test_missing_target_case_alias_and_occupied_location_id_rejected(self):
        home = self.root / "home"
        shared_root = home / ".agents/skills"
        native_root = home / ".gemini/config/skills"
        shared_root.mkdir(parents=True)
        native_root.mkdir(parents=True)
        codex_adapter = self.project / "platforms/codex/adapter.json"
        codex_data = json.loads(codex_adapter.read_text(encoding="utf-8"))
        codex_data["local_skill_roots"].append({"type": "home-relative", "path": ".agents/skills"})
        codex_adapter.write_text(json.dumps(codex_data), encoding="utf-8")
        shutil.copytree(ROOT / "platforms/antigravity", self.project / "platforms/antigravity")
        builder.build("codex", [], None, True)
        builder.build("antigravity", [], None, False)

        # Part 1 (R2-2): Missing child under differently capitalized parent alias
        # must be recognized as the same location across link-location, legacy inheritance,
        # repair-agent-install, and rollback (tested with controlled substitute so Linux CI
        # exercises the same branch as case-insensitive macOS APFS).
        lower_missing = shared_root / "alpha"
        upper_parent = home / ".Agents/skills"
        upper_missing = upper_parent / "alpha"
        upper_child_missing = upper_parent / "Alpha"
        real_exists = Path.exists
        real_samefile = os.path.samefile

        def aliased_exists(path_obj):
            if path_obj == upper_parent:
                return True
            return real_exists(path_obj)

        def aliased_samefile(a, b):
            pa, pb = Path(a), Path(b)
            if {pa, pb} == {shared_root, upper_parent} or pa == pb == upper_parent:
                return True
            return real_samefile(a, b)

        with patch.object(Path, "exists", aliased_exists), \
             patch.object(os.path, "samefile", aliased_samefile), \
             patch.object(rel, "_is_case_insensitive_mount", return_value=True):
            self.assertTrue(rel.same_location(lower_missing, upper_missing))
            self.assertTrue(sync.paths_refer_to_same_location(lower_missing, upper_missing))
            self.assertTrue(rel.same_location(lower_missing, upper_child_missing))
            self.assertTrue(sync.paths_refer_to_same_location(lower_missing, upper_child_missing))

            self.registry["groups"]["alpha"]["roles"]["local"] = str(lower_missing)
            self.registry["groups"]["alpha"]["locations"] = {
                "local:codex": {
                    "kind": "local", "agent_id": "codex",
                    "derived_from": "build:codex", "path": str(upper_missing),
                }
            }
            self.save()
            before_registry = (self.state / "registry.json").read_bytes()
            with patch.dict(os.environ, {"HOME": str(home)}):
                with self.assertRaisesRegex(SystemExit, "path is already registered as 'local:codex'"):
                    self.run_cli(
                        "link-location", "alpha",
                        "--location-id", "local:antigravity", "--kind", "local",
                        "--agent-id", "antigravity", "--path", str(lower_missing),
                    )
            self.assertEqual((self.state / "registry.json").read_bytes(), before_registry)

            # Unregistered antigravity must NOT inherit roles.local when local:codex owns its alias;
            # it must instead initialize into ~/.gemini/config/skills/alpha.
            with patch.dict(os.environ, {"HOME": str(home)}):
                code, res = self.run_cli("repair-agent-install", "alpha", "--agent", "antigravity")
            self.assertEqual(code, 0, res)
            self.assertEqual(Path(res["target_path"]), native_root / "alpha")
            self.assertFalse(lower_missing.exists())

            # Rollback must also reject same-path alias conflict before any mutation.
            alias_snap = sync.create_agent_install_snapshot(
                self.state, "alpha", "antigravity", native_root / "alpha",
                {"build_id": "build:antigravity", "output_digest": rel.digest_tree(native_root / "alpha")},
            )
            self.registry["groups"]["alpha"]["roles"]["local"] = str(lower_missing)
            self.registry["groups"]["alpha"]["locations"] = {
                "local:codex": {
                    "kind": "local", "agent_id": "codex",
                    "derived_from": "build:codex", "path": str(upper_missing),
                },
                "local:antigravity": {
                    "kind": "local", "agent_id": "antigravity",
                    "derived_from": "build:antigravity", "path": str(lower_missing),
                },
            }
            self.save()
            before_alias_reg = (self.state / "registry.json").read_bytes()
            with patch.dict(os.environ, {"HOME": str(home)}):
                with self.assertRaisesRegex(SystemExit, "target path is already registered as 'local:codex'"):
                    self.run_cli("rollback", "alpha", "--snapshot", alias_snap, "--roles", "local")
            self.assertEqual((self.state / "registry.json").read_bytes(), before_alias_reg)

        # Case-only equality aliases must be treated as within each other by path_is_within
        # so --prune-retired cannot delete a newly registered differently-capitalized directory.
        retired_lower = self.root / "retired-dir/alpha"
        retired_lower.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(self.project / "dist/antigravity/alpha", retired_lower)
        retired_upper = self.root / "Retired-Dir/alpha"
        with patch.object(Path, "exists", lambda p: True if p == retired_upper else real_exists(p)), \
             patch.object(os.path, "samefile", lambda a, b: True if {Path(a), Path(b)} == {retired_lower, retired_upper} else real_samefile(a, b)):
            self.assertTrue(sync.path_is_within(retired_lower, retired_upper))
            self.assertTrue(rel.path_is_within(retired_lower, retired_upper))
            self.registry["groups"]["alpha"]["locations"] = {
                "external:alias": {"kind": "external", "source_id": "alias", "path": str(retired_upper)},
            }
            self.registry["groups"]["alpha"]["retired_installs"] = [
                {"path": str(retired_lower), "agent_id": "antigravity", "location_id": "local:antigravity"}
            ]
            self.save()
            with self.assertRaisesRegex(SystemExit, "retired install would overlap a managed or retired location"):
                sync.plan_retired_installs(
                    self.state, "alpha", self.registry["groups"]["alpha"], self.project, registry=self.registry
                )
            self.assertTrue(retired_lower.exists())

        # _is_case_insensitive_mount must not cross a mount boundary into candidate.parent.
        mount_root = self.root / "MountRoot"
        mount_root.mkdir()
        real_stat = Path.stat
        def crossed_mount_stat(path_obj, *args, **kwargs):
            st = real_stat(path_obj, *args, **kwargs)
            if path_obj == mount_root:
                return os.stat_result((st.st_mode, st.st_ino, st.st_dev + 999, *st[3:]))
            return st
        with patch.object(Path, "stat", crossed_mount_stat):
            self.assertFalse(rel._is_case_insensitive_mount(mount_root))

        # Part 2 (R2-3 & R3-2): Legacy roles.local synthesizing an occupied location ID
        # (owned by another Agent or malformed JSON null) must be rejected before any write
        # on already-current, --discard-local-changes, native init, and rollback.
        ag_legacy = native_root / "alpha"
        if ag_legacy.exists():
            shutil.rmtree(ag_legacy)
        shutil.copytree(self.project / "dist/antigravity/alpha", ag_legacy)
        codex_other = self.root / "home/skills/alpha"
        if not codex_other.exists():
            codex_other.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(self.project / "dist/codex/skills/alpha", codex_other)
        snap = sync.create_agent_install_snapshot(
            self.state, "alpha", "antigravity", ag_legacy,
            {"build_id": "build:antigravity", "output_digest": rel.digest_tree(ag_legacy)},
        )
        occupied_record = {
            "kind": "local",
            "agent_id": "codex",
            "derived_from": "build:codex",
            "path": str(codex_other),
            "provenance": {"marker": "keep-codex"},
        }
        for slot_value in (occupied_record, None):
            with self.subTest(slot_value=slot_value):
                self.registry["groups"]["alpha"]["roles"]["local"] = str(ag_legacy)
                self.registry["groups"]["alpha"]["locations"] = {"local:antigravity": slot_value}
                self.save()
                before_reg = (self.state / "registry.json").read_bytes()
                (ag_legacy / "LOCAL.txt").unlink(missing_ok=True)
                with patch.dict(os.environ, {"HOME": str(home)}):
                    with self.assertRaisesRegex(SystemExit, "location ID 'local:antigravity'"):
                        self.run_cli("repair-agent-install", "alpha", "--agent", "antigravity")
                    (ag_legacy / "LOCAL.txt").write_text("keep", encoding="utf-8")
                    with self.assertRaisesRegex(SystemExit, "location ID 'local:antigravity'"):
                        self.run_cli("repair-agent-install", "alpha", "--agent", "antigravity", "--discard-local-changes")
                    with self.assertRaisesRegex(SystemExit, "location ID 'local:antigravity'"):
                        self.run_cli("rollback", "alpha", "--snapshot", snap, "--roles", "local")
                self.assertEqual((self.state / "registry.json").read_bytes(), before_reg)
                self.assertEqual((ag_legacy / "LOCAL.txt").read_text(encoding="utf-8"), "keep")

        # Also test null slot blocking native auto-initialization when roles.local is absent.
        self.registry["groups"]["alpha"]["roles"].pop("local", None)
        self.registry["groups"]["alpha"]["locations"] = {"local:antigravity": None}
        self.save()
        before_null_reg = (self.state / "registry.json").read_bytes()
        with patch.dict(os.environ, {"HOME": str(home)}):
            with self.assertRaisesRegex(SystemExit, "location ID 'local:antigravity'"):
                self.run_cli("repair-agent-install", "alpha", "--agent", "antigravity")
        self.assertEqual((self.state / "registry.json").read_bytes(), before_null_reg)

    def test_native_repair_refuses_conflicting_owners_before_any_change(self):
        group = self.registry["groups"]["alpha"]
        group["roles"].pop("local")
        for kind, extra in (("external", {"source_id": "backup"}), ("project", {"project_id": "peer"}),
                            ("local", {"agent_id": "different"})):
            for replacement in (False, True):
                with self.subTest(kind=kind, replacement=replacement):
                    extra_file = self.target / "LOCAL.txt"
                    if replacement:
                        extra_file.write_text("preserve")
                    group["locations"] = {"peer": {"kind": kind, "path": str(self.target), **extra}}
                    self.save()
                    before = (self.state / "registry.json").read_bytes()
                    with self.assertRaisesRegex(SystemExit, "already registered"):
                        self.repair()
                    self.assertEqual(before, (self.state / "registry.json").read_bytes())
                    self.assertEqual(extra_file.exists(), replacement)
                    self.assertFalse(self.snapshot_names())
                    extra_file.unlink(missing_ok=True)
        group.pop("locations")
        self.save()
        for _ in range(2):
            self.assertEqual(self.repair()[1]["status"], "already-current")
        self.assertFalse(self.snapshot_names())

    def test_native_repair_requires_unique_source_and_separate_state(self):
        group = self.registry["groups"]["alpha"]
        group["roles"].pop("local")
        self.save()
        duplicate = self.project / "skills/alias"
        shutil.copytree(self.project / "skills/alpha", duplicate)
        before = (self.state / "registry.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "unique portable"):
            self.repair()
        self.assertEqual(before, (self.state / "registry.json").read_bytes())
        shutil.rmtree(duplicate)
        for path in (self.local, self.target / "data"):
            self.state = path
            self.save()
            for command in (("repair-agent-install", "alpha", "--agent", "codex"),
                            ("link-location", "alpha", "--kind", "local", "--agent-id", "codex",
                             "--location-id", "local:codex", "--path", str(self.target))):
                before = (self.state / "registry.json").read_bytes()
                with self.assertRaisesRegex(SystemExit, "state and Agent install"):
                    self.run_cli(*command)
                self.assertEqual(before, (self.state / "registry.json").read_bytes())
                self.assertFalse(self.snapshot_names())

    def test_prune_preflights_active_install_and_ancestors_before_registration(self):
        group = self.registry["groups"]["alpha"]
        group["roles"].pop("local")
        for retired in (self.local, self.target / "inside"):
            retired.mkdir(exist_ok=True)
            shutil.copy2(self.target / "SKILL.md", retired / "SKILL.md")
            group["retired_installs"] = [{"path": str(retired), "agent_id": "codex"}]
            self.save()
            before = (self.state / "registry.json").read_bytes()
            for command in (("repair-agent-install", "alpha", "--agent", "codex", "--discard-local-changes"),
                            ("link-location", "alpha", "--kind", "local", "--agent-id", "codex",
                             "--location-id", "local:codex", "--path", str(self.target))):
                with self.assertRaisesRegex(SystemExit, "overlap"):
                    self.run_cli(*command, "--prune-retired")
                self.assertTrue((self.target / "SKILL.md").exists())
                self.assertTrue((retired / "SKILL.md").exists())
                self.assertEqual(before, (self.state / "registry.json").read_bytes())
                self.assertFalse(self.snapshot_names())
            group["locations"] = {"local:codex": {"kind": "local", "agent_id": "codex", "path": str(self.target)}}
            with self.assertRaisesRegex(SystemExit, "overlap"):
                sync.prune_retired_installs(self.state, "alpha", group, self.project)
            group.pop("locations")
            (retired / "SKILL.md").unlink()
            if retired != self.local:
                retired.rmdir()
        group["retired_installs"] = [{"path": str(self.target), "agent_id": "codex"}]
        self.save()
        for _ in range(2):
            result = self.run_cli("repair-agent-install", "alpha", "--agent", "codex", "--prune-retired")[1]
            self.assertEqual(result["status"], "already-current")
            self.assertEqual(result["retired_paths"], [])
            self.assertTrue(self.target.is_dir())
            self.assertFalse(self.snapshot_names())

    def _write_shared_root_adapters(self):
        codex_adapter = self.project / "platforms/codex/adapter.json"
        codex_data = json.loads(codex_adapter.read_text())
        codex_data["local_skill_roots"].append({"type": "home-relative", "path": ".agents/skills"})
        codex_adapter.write_text(json.dumps(codex_data))
        workbuddy = self.project / "platforms/workbuddy"
        workbuddy.mkdir(parents=True)
        (workbuddy / "adapter.json").write_text(json.dumps({
            "id": "workbuddy", "schema_version": 1, "version": "1.0.0",
            "artifact_version": "1.0.0", "skills_path": ".", "skill_append": "SKILL.append.md",
            "local_skill_roots": [{"type": "home-relative", "path": ".agents/skills"}],
        }))
        (workbuddy / "SKILL.append.md").write_text("## workbuddy adaptation\n")
        (workbuddy / "CHANGELOG.md").write_text("## [1.0.0] - 2026-09-08\n")
        builder.build("codex", [], None, True)
        builder.build("workbuddy", [], None, True)
        shared = self.root / "home/.agents/skills"
        shared.mkdir(parents=True, exist_ok=True)
        return shared

    def test_shared_root_copy_attributed_to_matching_agent_build(self):
        shared = self._write_shared_root_adapters()
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        self.assertNotEqual(alpha["agent_builds"]["codex"]["output_digest"],
                            alpha["agent_builds"]["workbuddy"]["output_digest"])

        shutil.copytree(self.project / "dist/workbuddy/alpha", shared / "alpha")
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        shared_installs = [i for i in alpha["local_installs"] if Path(i["path"]) == shared / "alpha"]
        self.assertEqual([(i["agent_id"], i["statuses"]) for i in shared_installs],
                         [("workbuddy", ["synced"])])
        self.assertNotIn("agent-install-diverged", alpha["statuses"])
        self.assertFalse([issue for issue in report["issues"] if issue["code"] == "agent-install-diverged"])
        rel.validate_contract(report)

        shutil.rmtree(shared / "alpha")
        shutil.copytree(self.project / "dist/codex/skills/alpha", shared / "alpha")
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        shared_installs = [i for i in alpha["local_installs"] if Path(i["path"]) == shared / "alpha"]
        self.assertEqual([(i["agent_id"], i["statuses"]) for i in shared_installs],
                         [("codex", ["synced"])])
        self.assertNotIn("agent-install-diverged", alpha["statuses"])
        rel.validate_contract(report)

    def test_shared_root_identical_builds_keep_every_matching_agent(self):
        shared = self._write_shared_root_adapters()
        (self.project / "platforms/workbuddy/SKILL.append.md").write_text("")
        builder.build("workbuddy", [], None, True)
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        self.assertEqual(alpha["agent_builds"]["codex"]["output_digest"],
                         alpha["agent_builds"]["workbuddy"]["output_digest"])
        shutil.copytree(self.project / "dist/workbuddy/alpha", shared / "alpha")
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        shared_installs = [i for i in alpha["local_installs"] if Path(i["path"]) == shared / "alpha"]
        self.assertEqual([(i["agent_id"], i["statuses"]) for i in shared_installs],
                         [("codex", ["synced"]), ("workbuddy", ["synced"])])
        rel.validate_contract(report)

    def test_shared_root_modified_or_mode_changed_copy_still_diverges(self):
        shared = self._write_shared_root_adapters()
        shutil.copytree(self.project / "dist/workbuddy/alpha", shared / "alpha")
        skill_file = shared / "alpha/SKILL.md"
        original = skill_file.read_text()
        skill_file.write_text(original + "\nLocal edit.\n")
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        shared_installs = [i for i in alpha["local_installs"] if Path(i["path"]) == shared / "alpha"]
        self.assertEqual([(i["agent_id"], i["statuses"]) for i in shared_installs],
                         [("codex", ["agent-install-diverged"]), ("workbuddy", ["agent-install-diverged"])])
        self.assertIn("agent-install-diverged", alpha["statuses"])
        self.assertTrue([issue for issue in report["issues"]
                         if issue["code"] == "agent-install-diverged" and issue.get("sync_id") == "alpha"])
        rel.validate_contract(report)

        skill_file.write_text(original)
        skill_file.chmod(0o755)
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        shared_installs = [i for i in alpha["local_installs"] if Path(i["path"]) == shared / "alpha"]
        self.assertEqual([(i["agent_id"], i["statuses"]) for i in shared_installs],
                         [("workbuddy", ["agent-install-diverged"])])
        rel.validate_contract(report)

    def test_registered_shared_root_location_keeps_declared_agent(self):
        shared = self._write_shared_root_adapters()
        shutil.copytree(self.project / "dist/codex/skills/alpha", shared / "alpha")
        self.registry["groups"]["alpha"]["locations"] = {
            "local:workbuddy": {
                "kind": "local", "agent_id": "workbuddy",
                "derived_from": "build:workbuddy", "path": str(shared / "alpha"),
            }
        }
        self.registry["groups"]["alpha"]["roles"].pop("local", None)
        self.save()
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        shared_installs = [i for i in alpha["local_installs"] if Path(i["path"]) == shared / "alpha"]
        self.assertEqual([(i["agent_id"], i["statuses"]) for i in shared_installs],
                         [("workbuddy", ["agent-install-diverged"])])
        self.assertIn("agent-install-diverged", alpha["statuses"])
        rel.validate_contract(report)

        shutil.rmtree(shared / "alpha")
        shutil.copytree(self.project / "dist/workbuddy/alpha", shared / "alpha")
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        shared_installs = [i for i in alpha["local_installs"] if Path(i["path"]) == shared / "alpha"]
        self.assertEqual([(i["agent_id"], i["statuses"]) for i in shared_installs],
                         [("workbuddy", ["synced"])])
        rel.validate_contract(report)

    def test_agent_root_preferences_distinguish_native_and_shared_roots(self):
        adapters, issues = rel.load_adapters(ROOT, [], {"HOME": str(self.root / "home")})
        self.assertFalse(issues)
        preferences = rel.agent_root_preferences(adapters)
        home = str(self.root / "home")
        def paths(agent_id, kind):
            return {root["path"] for root in preferences[agent_id][kind] if root.get("path")}
        self.assertEqual(paths("codex", "native"), {f"{home}/.codex/skills"})
        self.assertEqual(paths("codex", "compatibility"), {f"{home}/.agents/skills"})
        self.assertEqual(paths("dsh", "native"), {f"{home}/.dsh/skills"})
        self.assertEqual(paths("dsh", "compatibility"), {f"{home}/.agents/skills"})
        self.assertEqual(paths("workbuddy", "native"), {f"{home}/.workbuddy/skills"})
        self.assertEqual(paths("workbuddy", "compatibility"), {f"{home}/.agents/skills"})
        self.assertEqual(paths("workbuddy-ai", "native"), {f"{home}/.workbuddy-ai/skills"})
        self.assertEqual(paths("workbuddy-ai", "compatibility"), set())

    def test_repair_initializes_unregistered_install_in_native_root(self):
        shared = self._write_shared_root_adapters()
        self.registry["groups"]["alpha"]["roles"].pop("local")
        self.save()
        shutil.rmtree(self.target)
        code, result = self.run_cli("repair-agent-install", "alpha", "--agent", "codex")
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "reinstalled")
        self.assertEqual(Path(result["target_path"]), self.local / "alpha")
        self.assertIsNone(result["snapshot"])
        self.assertTrue((self.local / "alpha/SKILL.md").is_file())
        self.assertFalse((shared / "alpha").exists())
        locations = sync.load_registry(self.state)["groups"]["alpha"]["locations"]
        self.assertEqual(locations["local:codex"]["agent_id"], "codex")
        self.assertEqual(locations["local:codex"]["path"], sync.normalized_absolute(self.local / "alpha"))
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        self.assertEqual(alpha["local_installs"][0]["path"], sync.normalized_absolute(self.local / "alpha"))
        self.assertEqual(alpha["local_installs"][0]["statuses"], ["synced"])
        self.assertIn("synced", alpha["statuses"])

    def test_repair_requires_explicit_registration_for_shared_only_agent(self):
        shared = self._write_shared_root_adapters()
        self.registry["groups"]["alpha"]["roles"].pop("local")
        self.save()
        before = (self.state / "registry.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "shared compatibility root"):
            self.run_cli("repair-agent-install", "alpha", "--agent", "workbuddy")
        self.assertEqual((self.state / "registry.json").read_bytes(), before)
        self.assertFalse((shared / "alpha").exists())
        code, _ = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy",
            "--kind", "local", "--agent-id", "workbuddy", "--path", str(shared / "alpha"),
        )
        self.assertEqual(code, 0)
        code, result = self.run_cli("repair-agent-install", "alpha", "--agent", "workbuddy")
        self.assertEqual(code, 0)
        self.assertEqual(Path(result["target_path"]), shared / "alpha")
        self.assertTrue((shared / "alpha/SKILL.md").is_file())

    def test_repair_requires_explicit_registration_for_multiple_native_roots(self):
        codex_adapter = self.project / "platforms/codex/adapter.json"
        codex_data = json.loads(codex_adapter.read_text())
        codex_data["local_skill_roots"].append({"type": "home-relative", "path": ".codex/skills"})
        codex_adapter.write_text(json.dumps(codex_data))
        (self.root / "home/.codex/skills").mkdir(parents=True)
        builder.build("codex", [], None, True)
        self.registry["groups"]["alpha"]["roles"].pop("local")
        self.save()
        before = (self.state / "registry.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "multiple native install roots"):
            self.run_cli("repair-agent-install", "alpha", "--agent", "codex")
        self.assertEqual((self.state / "registry.json").read_bytes(), before)

    def test_retarget_prune_validates_new_retirement_before_rewrite(self):
        group = self.registry["groups"]["alpha"]
        group["locations"] = {"local:codex": {"kind": "local", "agent_id": "codex",
                                                "path": str(self.target)}}
        self.save()
        native = self.target.with_name("moved")
        command = ("link-location", "alpha", "--location-id", "local:codex", "--kind", "local",
                   "--agent-id", "codex", "--path", str(native), "--replace", "--prune-retired")
        original = self.target / "SKILL.md"
        data = original.read_bytes()
        before = (self.state / "registry.json").read_bytes()
        original.unlink()
        with self.assertRaisesRegex(SystemExit, "without SKILL"):
            self.run_cli(*command)
        self.assertEqual(before, (self.state / "registry.json").read_bytes())
        self.assertFalse(self.snapshot_names())
        original.write_bytes(data)
        for _ in range(2):
            self.assertEqual(self.run_cli(*command)[0], 0)
            self.assertFalse(self.target.exists())
            self.assertEqual(len(self.snapshot_names()), 1)

    def test_rollback_rejects_overlapping_state_before_snapshot(self):
        (self.target / "new").write_text("change")
        result = self.repair()[1]
        original_state = self.state
        self.state = self.target / "state"
        shutil.copytree(original_state, self.state)
        before = (self.state / "registry.json").read_bytes()
        snapshots = self.snapshot_names()
        with self.assertRaisesRegex(SystemExit, "state and Agent install"):
            self.run_cli("rollback", "alpha", "--snapshot", result["snapshot"], "--roles", "local")
        self.assertEqual(before, (self.state / "registry.json").read_bytes())
        self.assertEqual(snapshots, self.snapshot_names())

    def test_shared_root_install_migrates_to_native_root(self):
        shared = self._write_shared_root_adapters()
        workbuddy_adapter = self.project / "platforms/workbuddy/adapter.json"
        workbuddy_data = json.loads(workbuddy_adapter.read_text())
        workbuddy_data["local_skill_roots"].append({"type": "home-relative", "path": ".workbuddy/skills"})
        workbuddy_adapter.write_text(json.dumps(workbuddy_data))
        builder.build("workbuddy", [], None, True)
        shared_install = shared / "alpha"
        shutil.copytree(self.project / "dist/workbuddy/alpha", shared_install)
        native = self.root / "home/.workbuddy/skills/alpha"
        self.registry["groups"]["alpha"]["roles"].pop("local")
        self.registry["groups"]["alpha"]["locations"] = {
            "local:workbuddy": {
                "kind": "local", "agent_id": "workbuddy",
                "derived_from": "build:workbuddy", "path": str(shared_install),
            }
        }
        self.save()
        code, moved = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy",
            "--kind", "local", "--agent-id", "workbuddy", "--path", str(native), "--replace",
        )
        self.assertEqual(code, 0)
        self.assertEqual(moved["location"]["path"], sync.normalized_absolute(native))
        self.assertEqual(moved["retired_location_ids"], [])
        code, repaired = self.run_cli(
            "repair-agent-install", "alpha", "--agent", "workbuddy", "--prune-retired"
        )
        self.assertEqual(code, 0)
        self.assertEqual(Path(repaired["target_path"]), native)
        self.assertTrue((native / "SKILL.md").is_file())
        self.assertFalse(shared_install.exists())
        report = self.report()
        alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
        workbuddy_installs = [i for i in alpha["local_installs"] if i["agent_id"] == "workbuddy"]
        self.assertEqual([i["path"] for i in workbuddy_installs], [sync.normalized_absolute(native)])
        self.assertEqual(workbuddy_installs[0]["statuses"], ["synced"])

    def test_workbuddy_editions_select_distinct_repair_targets(self):
        china = self.root / "home/.workbuddy/skills/alpha"
        intl = self.root / "home/.workbuddy-ai/skills/alpha"
        china.mkdir(parents=True)
        intl.mkdir(parents=True)
        group = {
            "locations": {
                "local:workbuddy": {"kind": "local", "agent_id": "workbuddy", "path": str(china)},
                "local:workbuddy-ai": {"kind": "local", "agent_id": "workbuddy-ai", "path": str(intl)},
            }
        }
        adapters, _ = rel.load_adapters(ROOT, [], {"HOME": str(self.root / "home")})
        roots = rel.deduplicate_roots(adapters)
        china_id, china_path = sync.registered_agent_install(group, "workbuddy", roots)
        intl_id, intl_path = sync.registered_agent_install(group, "workbuddy-ai", roots)
        self.assertEqual(china_id, "local:workbuddy")
        self.assertEqual(intl_id, "local:workbuddy-ai")
        self.assertEqual(china_path, china.expanduser().absolute())
        self.assertEqual(intl_path, intl.expanduser().absolute())
        merged = {
            "locations": {
                "local:workbuddy-a": {"kind": "local", "agent_id": "workbuddy", "path": str(china)},
                "local:workbuddy-b": {"kind": "local", "agent_id": "workbuddy", "path": str(intl)},
            }
        }
        with self.assertRaisesRegex(SystemExit, "multiple registered local installs for Agent 'workbuddy'"):
            sync.registered_agent_install(merged, "workbuddy", roots)
        report = {
            "generated_at": "2026-09-17T00:00:00Z",
            "project": {"id": "skill", "root": "/projects/skill"},
            "summary": {"skill_count": 1},
            "skills": [{
                "sync_id": "alpha",
                "portable": {"path": "/projects/skill/skills/alpha", "core_version": "1.0.0"},
                "local_installs": [
                    {"agent_id": "workbuddy", "path": str(china), "statuses": ["synced"]},
                    {"agent_id": "workbuddy-ai", "path": str(intl), "statuses": ["stale"]},
                ],
                "locations": [],
                "agent_builds": {
                    "workbuddy": {
                        "present": True, "core_version": "1.0.0",
                        "adapter_version": "1.1.1", "artifact_version": "0.1.0",
                    },
                    "workbuddy-ai": {
                        "present": True, "core_version": "1.0.0",
                        "adapter_version": "1.0.0", "artifact_version": "0.1.0",
                    },
                },
                "statuses": ["synced", "stale"],
            }],
            "unlinked_local_skills": [],
            "issues": [],
            "scan_sources": [],
            "agent_builders": [
                {"id": "workbuddy", "adapter_version": "1.1.1", "artifact_version": "0.1.0"},
                {"id": "workbuddy-ai", "adapter_version": "1.0.0", "artifact_version": "0.1.0"},
            ],
        }
        markdown = rel.markdown_report(report)
        self.assertIn("| workbuddy | workbuddy-ai |", markdown)
        self.assertIn("local `synced`", markdown)
        self.assertIn("local `stale`", markdown)

    def _write_workbuddy_edition_adapters(self):
        for agent_id, relatives in (
            ("workbuddy", (".workbuddy/skills", ".agents/skills")),
            ("workbuddy-ai", (".workbuddy-ai/skills",)),
        ):
            adapter = self.project / "platforms" / agent_id
            adapter.mkdir(parents=True, exist_ok=True)
            (adapter / "adapter.json").write_text(json.dumps({
                "id": agent_id, "schema_version": 1, "version": "1.0.0", "artifact_version": "1.0.0",
                "skills_path": ".",
                "local_skill_roots": [{"type": "home-relative", "path": relative} for relative in relatives],
            }))

    def test_link_location_replace_retargets_mislabeled_workbuddy_install(self):
        self._write_workbuddy_edition_adapters()
        china = self.root / "home/.workbuddy/skills/alpha"
        intl = self.root / "home/.workbuddy-ai/skills/alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", china)
        shutil.copytree(self.project / "dist/codex/skills/alpha", intl)
        (intl / "LOCAL.txt").write_text("preserve")
        self.registry["groups"]["alpha"]["locations"] = {
            "local:workbuddy": {
                "kind": "local", "agent_id": "workbuddy",
                "derived_from": "build:workbuddy", "path": str(intl),
            }
        }
        self.save()
        retag = ("link-location", "alpha", "--location-id", "local:workbuddy-ai", "--kind", "local",
                 "--agent-id", "workbuddy-ai", "--path", str(intl))
        same_id = ("link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
                   "--agent-id", "workbuddy-ai", "--path", str(intl))
        self.assert_rejected_preserving_state(retag, "path is already registered as 'local:workbuddy'", intl)
        self.assert_rejected_preserving_state(same_id, "already exists with different data", intl)
        self.assert_rejected_preserving_state(
            ("link-location", "alpha", "--location-id", "local:workbuddy-ai", "--kind", "local",
             "--agent-id", "workbuddy-ai", "--path", str(china), "--replace"),
            "outside the workbuddy-ai adapter roots", china, intl)
        self.assert_rejected_preserving_state(retag, "path is already registered as 'local:workbuddy'", intl)
        snapshots = self.snapshot_names()
        code, registered = self.run_cli(*retag, "--replace")
        self.assertEqual(code, 0)
        self.assertEqual(registered["location"]["agent_id"], "workbuddy-ai")
        self.assertEqual(registered["location"]["derived_from"], "build:workbuddy-ai")
        self.assertEqual(registered["retired_location_ids"], ["local:workbuddy"])
        self.assertTrue(registered["replaced"])
        self.assertEqual((intl / "LOCAL.txt").read_text(), "preserve")
        self.assertEqual(self.snapshot_names(), snapshots)
        locations = sync.load_registry(self.state)["groups"]["alpha"]["locations"]
        self.assertNotIn("local:workbuddy", locations)
        self.assertEqual(locations["local:workbuddy-ai"]["agent_id"], "workbuddy-ai")
        adapters, issues = rel.load_adapters(self.project, [])
        self.assertFalse(issues)
        roots = [{"path": root["path"], "agent_id": adapter["id"]}
                 for adapter in adapters for root in adapter["local_skill_roots"] if root.get("path")]
        location_id, target = sync.registered_agent_install(
            sync.load_registry(self.state)["groups"]["alpha"], "workbuddy-ai", roots)
        self.assertEqual(location_id, "local:workbuddy-ai")
        self.assertEqual(target, intl.expanduser().absolute())
        with self.assertRaisesRegex(SystemExit, "no registered local install for Agent 'workbuddy'"):
            sync.registered_agent_install(sync.load_registry(self.state)["groups"]["alpha"], "workbuddy", roots)
        code, again = self.run_cli(*retag)
        self.assertEqual(code, 0)
        self.assertFalse(again["replaced"])
        self.assertEqual(again["retired_location_ids"], [])
        self.assertEqual((intl / "LOCAL.txt").read_text(), "preserve")
        self.assertEqual(self.snapshot_names(), snapshots)

        (china / "LOCAL.txt").write_text("china-preserve")
        code, china_result = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
            "--agent-id", "workbuddy", "--path", str(china), "--replace")
        self.assertEqual(code, 0)
        self.assertEqual(china_result["location"]["agent_id"], "workbuddy")
        self.assertEqual(china_result["retired_location_ids"], [])
        self.assertEqual((china / "LOCAL.txt").read_text(), "china-preserve")
        self.assertEqual((intl / "LOCAL.txt").read_text(), "preserve")
        locations = sync.load_registry(self.state)["groups"]["alpha"]["locations"]
        self.assertEqual(locations["local:workbuddy-ai"]["path"], sync.normalized_absolute(intl))

    def test_link_location_replace_preserves_identity_and_rollback(self):
        self._write_workbuddy_edition_adapters()
        legacy = self.root / "home/.agents/skills/alpha"
        product = self.root / "home/.workbuddy/skills/alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", legacy)
        shutil.copytree(self.project / "dist/codex/skills/alpha", product)
        (legacy / "LOCAL.txt").write_text("legacy-restore")
        self.registry["groups"]["alpha"]["locations"] = {
            "local:workbuddy": {
                "kind": "local", "agent_id": "workbuddy",
                "derived_from": "build:workbuddy:abc123", "path": str(legacy),
            }
        }
        self.save()
        adapters, issues = rel.load_adapters(self.project, [])
        self.assertFalse(issues)
        roots = [{"path": root["path"], "agent_id": adapter["id"]}
                 for adapter in adapters for root in adapter["local_skill_roots"] if root.get("path")]
        location_id, target = sync.registered_agent_install(
            self.registry["groups"]["alpha"], "workbuddy", roots)
        self.assertEqual(location_id, "local:workbuddy")
        self.assertEqual(target, legacy.expanduser().absolute())
        snapshot_id = sync.create_agent_install_snapshot(
            self.state, "alpha", "workbuddy", legacy,
            {"build_id": "build:workbuddy:abc123", "output_digest": rel.digest_tree(legacy)})
        self.registry["groups"]["alpha"].setdefault("snapshots", []).append(snapshot_id)
        self.save()
        (legacy / "LOCAL.txt").write_text("changed-after-snapshot")

        duplicate = ("link-location", "alpha", "--location-id", "local:workbuddy-legacy",
                     "--kind", "local", "--agent-id", "workbuddy", "--path", str(legacy))
        self.assert_rejected_preserving_state(duplicate, "path is already registered as 'local:workbuddy'", legacy)
        self.assert_rejected_preserving_state(
            ("link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "project",
             "--project-id", "app", "--path", str(legacy), "--replace"),
            "cannot change location kind", legacy)
        intl = self.root / "home/.workbuddy-ai/skills/alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", intl)
        self.assert_rejected_preserving_state(
            ("link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
             "--agent-id", "workbuddy-ai", "--path", str(intl), "--replace"),
            "cannot change agent_id", legacy, product, intl)

        code, keep = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
            "--agent-id", "workbuddy", "--path", str(legacy), "--replace")
        self.assertEqual(code, 0)
        self.assertEqual(keep["location"]["derived_from"], "build:workbuddy:abc123")
        self.assertFalse(keep["replaced"])
        self.assertEqual(keep["rewritten_snapshot_ids"], [])

        code, migrated = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
            "--agent-id", "workbuddy", "--path", str(product), "--replace")
        self.assertEqual(code, 0)
        self.assertTrue(migrated["replaced"])
        self.assertEqual(migrated["location"]["agent_id"], "workbuddy")
        self.assertEqual(migrated["location"]["path"], sync.normalized_absolute(product))
        self.assertEqual(migrated["location"]["derived_from"], "build:workbuddy:abc123")
        self.assertEqual(migrated["rewritten_snapshot_ids"], [snapshot_id])
        self.assertEqual((legacy / "LOCAL.txt").read_text(), "changed-after-snapshot")
        manifest = json.loads((self.state / "snapshots/alpha" / snapshot_id / "manifest.json").read_text())
        self.assertEqual(manifest["agent_id"], "workbuddy")
        self.assertEqual(manifest["original_path"], sync.normalized_absolute(product))
        self.assertTrue((self.state / "snapshots/alpha" / snapshot_id / "local-workbuddy").is_dir())

        (product / "LOCAL.txt").write_text("product-current")
        code, rolled = self.run_cli("rollback", "alpha", "--snapshot", snapshot_id, "--roles", "local")
        self.assertEqual(code, 0)
        self.assertEqual((product / "LOCAL.txt").read_text(), "legacy-restore")
        self.assertEqual(rolled["rolled_back_to"], snapshot_id)

    def test_snapshot_retag_preflights_all_matches_before_mutation(self):
        snapshots_dir = self.state / "snapshots/alpha"
        first = snapshots_dir / "20260101T000000Z"
        second = snapshots_dir / "20260101T000001Z"
        for snapshot_dir in (first, second):
            snapshot_dir.mkdir(parents=True)
            (snapshot_dir / "manifest.json").write_text(json.dumps({
                "operation": "repair-agent-install",
                "group": "alpha",
                "agent_id": "workbuddy",
                "original_path": sync.normalized_absolute(self.target),
            }))
        (first / "local-workbuddy").mkdir()
        before_manifest = (first / "manifest.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "missing payload local-workbuddy"):
            sync.rewrite_agent_install_snapshots(
                self.state, "alpha", old_agent="workbuddy", new_agent="workbuddy-ai",
                old_path=self.target, new_path=self.target,
            )
        self.assertEqual((first / "manifest.json").read_bytes(), before_manifest)
        self.assertTrue((first / "local-workbuddy").is_dir())
        self.assertFalse((first / "local-workbuddy-ai").exists())

    def test_link_location_replace_rolls_back_snapshots_when_registry_save_fails(self):
        self._write_workbuddy_edition_adapters()
        legacy = self.root / "home/.agents/skills/alpha"
        product = self.root / "home/.workbuddy/skills/alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", legacy)
        shutil.copytree(self.project / "dist/codex/skills/alpha", product)
        (legacy / "LOCAL.txt").write_text("restore-after-save-failure")
        self.registry["groups"]["alpha"]["locations"] = {
            "local:workbuddy": {
                "kind": "local", "agent_id": "workbuddy",
                "derived_from": "build:workbuddy:abc123", "path": str(legacy),
            }
        }
        self.save()
        snapshot_id = sync.create_agent_install_snapshot(
            self.state, "alpha", "workbuddy", legacy,
            {"build_id": "build:workbuddy:abc123", "output_digest": rel.digest_tree(legacy)},
        )
        self.registry = sync.load_registry(self.state)
        self.registry["groups"]["alpha"].setdefault("snapshots", []).append(snapshot_id)
        self.save()
        registry_before = (self.state / "registry.json").read_bytes()
        snapshot_dir = self.state / "snapshots/alpha" / snapshot_id
        manifest_before = (snapshot_dir / "manifest.json").read_bytes()

        with patch.object(sync, "save_registry", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.run_cli(
                    "link-location", "alpha", "--location-id", "local:workbuddy",
                    "--kind", "local", "--agent-id", "workbuddy", "--path", str(product),
                    "--replace",
                )

        self.assertEqual((self.state / "registry.json").read_bytes(), registry_before)
        self.assertEqual((snapshot_dir / "manifest.json").read_bytes(), manifest_before)
        self.assertTrue((snapshot_dir / "local-workbuddy").is_dir())
        self.assertFalse((snapshot_dir / "local-workbuddy-ai").exists())

        code, migrated = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
            "--agent-id", "workbuddy", "--path", str(product), "--replace",
        )
        self.assertEqual(code, 0)
        self.assertEqual(migrated["rewritten_snapshot_ids"], [snapshot_id])
        (product / "LOCAL.txt").write_text("current")
        self.assertEqual(
            self.run_cli("rollback", "alpha", "--snapshot", snapshot_id, "--roles", "local")[0],
            0,
        )
        self.assertEqual((product / "LOCAL.txt").read_text(), "restore-after-save-failure")

    def test_multi_source_snapshot_preflight_failure_restores_earlier_source(self):
        self._write_workbuddy_edition_adapters()
        codex_adapter = self.project / "platforms/codex/adapter.json"
        adapter_data = json.loads(codex_adapter.read_text())
        adapter_data["local_skill_roots"] = [
            {"type": "home-relative", "path": ".agents/skills"},
            {"type": "home-relative", "path": ".codex/skills"},
        ]
        codex_adapter.write_text(json.dumps(adapter_data))
        legacy = self.root / "home/.agents/skills/alpha"
        official = self.root / "home/.codex/skills/alpha"
        legacy.parent.mkdir(parents=True)
        shutil.copytree(self.project / "dist/codex/skills/alpha", legacy)
        shutil.copytree(self.project / "dist/codex/skills/alpha", official)
        (official / "LOCAL.txt").write_text("codex-snapshot")
        self.registry["groups"]["alpha"]["locations"] = {
            "local:codex": {
                "kind": "local", "agent_id": "codex",
                "derived_from": "build:codex", "path": str(official),
            },
            "local:codex-legacy": {
                "kind": "local", "agent_id": "codex",
                "derived_from": "build:codex", "path": str(legacy),
            },
        }
        self.save()
        snapshot_id = sync.create_agent_install_snapshot(
            self.state, "alpha", "codex", official,
            {"build_id": "build:codex", "output_digest": rel.digest_tree(official)},
        )
        broken = self.state / "snapshots/alpha/20200101T000000Z"
        broken.mkdir()
        (broken / "manifest.json").write_text(json.dumps({
            "operation": "repair-agent-install",
            "group": "alpha",
            "agent_id": "codex",
            "original_path": sync.normalized_absolute(legacy),
        }) + "\n")
        self.registry = sync.load_registry(self.state)
        self.registry["groups"]["alpha"].setdefault("snapshots", []).append(snapshot_id)
        self.save()
        registry_before = (self.state / "registry.json").read_bytes()
        manifest_path = self.state / "snapshots/alpha" / snapshot_id / "manifest.json"
        manifest_before = manifest_path.read_bytes()
        with self.assertRaisesRegex(SystemExit, "missing payload local-codex"):
            self.run_cli(
                "link-location", "alpha", "--location-id", "local:codex-legacy", "--kind", "local",
                "--agent-id", "codex", "--path", str(official), "--replace",
            )
        self.assertEqual((self.state / "registry.json").read_bytes(), registry_before)
        self.assertEqual(manifest_path.read_bytes(), manifest_before)
        self.assertTrue((self.state / "snapshots/alpha" / snapshot_id / "local-codex").is_dir())
        kept = sync.load_registry(self.state)
        kept["groups"]["alpha"]["locations"].pop("local:codex-legacy")
        sync.save_registry(self.state, kept)
        (official / "LOCAL.txt").write_text("changed")
        self.assertEqual(
            self.run_cli("rollback", "alpha", "--snapshot", snapshot_id, "--roles", "local")[0], 0)
        self.assertEqual((official / "LOCAL.txt").read_text(), "codex-snapshot")

    def test_same_agent_path_replace_moves_matching_legacy_role(self):
        self._write_workbuddy_edition_adapters()
        legacy = self.root / "home/.agents/skills/alpha"
        product = self.root / "home/.workbuddy/skills/alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", legacy)
        shutil.copytree(self.project / "dist/codex/skills/alpha", product)
        self.registry["groups"]["alpha"]["roles"]["local"] = str(legacy)
        self.registry["groups"]["alpha"]["locations"] = {
            "local:workbuddy": {
                "kind": "local", "agent_id": "workbuddy",
                "derived_from": "build:workbuddy", "path": str(legacy),
            }
        }
        self.save()
        code, migrated = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
            "--agent-id", "workbuddy", "--path", str(product), "--replace")
        self.assertEqual(code, 0)
        group = sync.load_registry(self.state)["groups"]["alpha"]
        self.assertEqual(group["roles"]["local"], sync.normalized_absolute(product))
        self.assertEqual(group["locations"]["local:workbuddy"]["path"], sync.normalized_absolute(product))
        adapters, issues = rel.load_adapters(self.project, [])
        self.assertFalse(issues)
        roots = [{"path": root["path"], "agent_id": adapter["id"]}
                 for adapter in adapters for root in adapter["local_skill_roots"] if root.get("path")]
        location_id, target = sync.registered_agent_install(group, "workbuddy", roots)
        self.assertEqual(location_id, "local:workbuddy")
        self.assertEqual(target, product.expanduser().absolute())

    def _adapter_roots(self):
        adapters, issues = rel.load_adapters(self.project, [])
        self.assertFalse(issues)
        return [
            {"path": root["path"], "agent_id": adapter["id"]}
            for adapter in adapters
            for root in adapter["local_skill_roots"]
            if root.get("path")
        ]

    def test_shared_legacy_role_stays_when_another_agent_resolves_it(self):
        self._write_workbuddy_edition_adapters()
        codex_adapter = self.project / "platforms/codex/adapter.json"
        codex_data = json.loads(codex_adapter.read_text())
        codex_data["local_skill_roots"].append({"type": "home-relative", "path": ".agents/skills"})
        codex_adapter.write_text(json.dumps(codex_data))
        workbuddy_adapter = self.project / "platforms/workbuddy/adapter.json"
        workbuddy_data = json.loads(workbuddy_adapter.read_text())
        workbuddy_data["skills_path"] = "skills"
        workbuddy_adapter.write_text(json.dumps(workbuddy_data))
        (self.project / "platforms/workbuddy/CHANGELOG.md").write_text("## [1.0.0] - 2026-09-08\n")
        (self.project / "platforms/workbuddy-ai/CHANGELOG.md").write_text("## [1.0.0] - 2026-09-08\n")
        builder.build("codex", [], None, True)  # Adapter input changed; refresh its fingerprint.
        builder.build("workbuddy", [], None, False)
        legacy = self.root / "home/.agents/skills/alpha"
        product = self.root / "home/.workbuddy/skills/alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", legacy)
        shutil.copytree(self.project / "dist/workbuddy/skills/alpha", product)
        self.registry["groups"]["alpha"]["roles"]["local"] = str(legacy)
        self.registry["groups"]["alpha"]["locations"] = {
            "local:workbuddy": {
                "kind": "local", "agent_id": "workbuddy",
                "derived_from": "build:workbuddy", "path": str(legacy),
            }
        }
        self.save()
        roots = self._adapter_roots()
        group = self.registry["groups"]["alpha"]
        # While WorkBuddy explicitly owns the shared legacy path, unregistered Codex
        # must not inherit or hijack it.
        self.assertEqual(sync.registered_agent_install(group, "workbuddy", roots)[1], legacy.expanduser().absolute())
        with self.assertRaisesRegex(SystemExit, "no registered local install for Agent 'codex'"):
            sync.registered_agent_install(group, "codex", roots)

        # Migrating WorkBuddy to its native product root leaves roles.local in place
        # because Codex can resolve that vacated shared path, after which Codex
        # inherits and repairs it cleanly without duplicate same-path ownership.
        code, migrated = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
            "--agent-id", "workbuddy", "--path", str(product), "--replace")
        self.assertEqual(code, 0)
        self.assertTrue(migrated["replaced"])
        group = sync.load_registry(self.state)["groups"]["alpha"]
        self.assertEqual(group["roles"]["local"], sync.normalized_absolute(legacy))
        self.assertEqual(group["locations"]["local:workbuddy"]["path"], sync.normalized_absolute(product))
        roots = self._adapter_roots()
        self.assertEqual(sync.registered_agent_install(group, "codex", roots)[1], legacy.expanduser().absolute())
        self.assertEqual(sync.registered_agent_install(group, "workbuddy", roots)[1], product.expanduser().absolute())

        code, repaired = self.run_cli("repair-agent-install", "alpha", "--agent", "codex")
        self.assertEqual(code, 0)
        self.assertEqual(repaired["status"], "already-current")
        self.assertEqual(Path(repaired["target_path"]), legacy.expanduser().absolute())
        group = sync.load_registry(self.state)["groups"]["alpha"]
        self.assertEqual(group["locations"]["local:codex"]["path"], sync.normalized_absolute(legacy))

        (legacy / "LOCAL.txt").write_text("legacy-snap")
        (product / "LOCAL.txt").write_text("product-live")
        role_snapshot = sync.create_snapshot(self.state, "alpha", sync.load_registry(self.state)["groups"]["alpha"], "pre-migration", None)
        codex_snapshot = sync.create_agent_install_snapshot(
            self.state, "alpha", "codex", legacy,
            {"build_id": "build:codex", "output_digest": rel.digest_tree(legacy)},
        )
        (legacy / "LOCAL.txt").write_text("legacy-live")
        code, codex_again = self.run_cli(
            "repair-agent-install", "alpha", "--agent", "codex", "--discard-local-changes")
        self.assertEqual(code, 0)
        self.assertEqual(Path(codex_again["target_path"]), legacy.expanduser().absolute())
        code, workbuddy_repair = self.run_cli(
            "repair-agent-install", "alpha", "--agent", "workbuddy", "--discard-local-changes")
        self.assertEqual(code, 0)
        self.assertEqual(workbuddy_repair["status"], "reinstalled")
        self.assertEqual(Path(workbuddy_repair["target_path"]), product.expanduser().absolute())

        (legacy / "LOCAL.txt").write_text("legacy-live")
        (product / "LOCAL.txt").write_text("product-live")
        code, rolled = self.run_cli("rollback", "alpha", "--snapshot", codex_snapshot, "--roles", "local")
        self.assertEqual(code, 0)
        self.assertEqual((legacy / "LOCAL.txt").read_text(), "legacy-snap")
        self.assertEqual((product / "LOCAL.txt").read_text(), "product-live")
        (legacy / "LOCAL.txt").write_text("legacy-after")
        (product / "LOCAL.txt").write_text("product-after")
        code, role_rolled = self.run_cli("rollback", "alpha", "--snapshot", role_snapshot, "--roles", "local")
        self.assertEqual(code, 0)
        self.assertEqual(role_rolled["restored_roles"], ["local"])
        self.assertEqual((legacy / "LOCAL.txt").read_text(), "legacy-snap")
        self.assertEqual((product / "LOCAL.txt").read_text(), "product-after")

    def test_legacy_role_does_not_follow_migration_into_other_agent_root(self):
        self._write_workbuddy_edition_adapters()
        codex_adapter = self.project / "platforms/codex/adapter.json"
        codex_data = json.loads(codex_adapter.read_text())
        codex_data["local_skill_roots"].append({"type": "home-relative", "path": ".agents/skills"})
        codex_adapter.write_text(json.dumps(codex_data))
        legacy = self.root / "home/.workbuddy/skills/alpha"
        codex_root = self.root / "home/.agents/skills/alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", legacy)
        shutil.copytree(self.project / "dist/codex/skills/alpha", codex_root)
        self.registry["groups"]["alpha"]["roles"]["local"] = str(legacy)
        self.registry["groups"]["alpha"]["locations"] = {
            "local:workbuddy": {
                "kind": "local", "agent_id": "workbuddy",
                "derived_from": "build:workbuddy", "path": str(legacy),
            }
        }
        self.save()
        code, migrated = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
            "--agent-id", "workbuddy", "--path", str(codex_root), "--replace")
        self.assertEqual(code, 0)
        self.assertTrue(migrated["replaced"])
        group = sync.load_registry(self.state)["groups"]["alpha"]
        self.assertEqual(group["roles"]["local"], sync.normalized_absolute(legacy))
        self.assertEqual(group["locations"]["local:workbuddy"]["path"], sync.normalized_absolute(codex_root))

    def test_distinct_explicit_and_legacy_local_paths_remain_ambiguous(self):
        self._write_workbuddy_edition_adapters()
        legacy = self.root / "home/.workbuddy/skills/alpha"
        explicit = self.root / "home/.agents/skills/alpha"
        for path in (legacy, explicit):
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(self.project / "dist/codex/skills/alpha", path)
        self.registry["groups"]["alpha"]["roles"]["local"] = str(legacy)
        self.save()

        code, registered = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy-explicit",
            "--kind", "local", "--agent-id", "workbuddy", "--path", str(explicit),
        )
        self.assertEqual(code, 0)
        self.assertFalse(registered["replaced"])
        group = sync.load_registry(self.state)["groups"]["alpha"]
        roots = self._adapter_roots()
        with self.assertRaisesRegex(
            SystemExit, "multiple registered local installs for Agent 'workbuddy'"
        ):
            sync.registered_agent_install(group, "workbuddy", roots)

    def test_unlink_location_unblocks_different_kind_same_path_registration(self):
        path = self.target
        code, project = self.run_cli(
            "link-location", "alpha", "--location-id", "project:app", "--kind", "project",
            "--project-id", "app", "--path", str(path),
        )
        self.assertEqual(code, 0)
        registry_before = (self.state / "registry.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "path is already registered"):
            self.run_cli(
                "link-location", "alpha", "--location-id", "local:codex", "--kind", "local",
                "--agent-id", "codex", "--path", str(path),
            )
        self.assertEqual((self.state / "registry.json").read_bytes(), registry_before)
        code, removed = self.run_cli(
            "unlink-location", "alpha", "--location-id", "project:app",
        )
        self.assertEqual(code, 0)
        self.assertEqual(removed["location_id"], "project:app")
        code, registered = self.run_cli(
            "link-location", "alpha", "--location-id", "local:codex", "--kind", "local",
            "--agent-id", "codex", "--path", str(path),
        )
        self.assertEqual(code, 0)
        self.assertEqual(registered["location"]["agent_id"], "codex")

    def test_snapshot_rewrite_retries_undo_when_inner_restore_fails(self):
        self._write_workbuddy_edition_adapters()
        legacy = self.root / "home/.agents/skills/alpha"
        product = self.root / "home/.workbuddy/skills/alpha"
        shutil.copytree(self.project / "dist/codex/skills/alpha", legacy)
        shutil.copytree(self.project / "dist/codex/skills/alpha", product)
        self.registry["groups"]["alpha"]["locations"] = {
            "local:workbuddy": {
                "kind": "local", "agent_id": "workbuddy",
                "derived_from": "build:workbuddy", "path": str(legacy),
            }
        }
        self.save()
        manifests = {}
        for name in ("20200101T000000Z", "20200101T000001Z"):
            snapshot_dir = self.state / "snapshots/alpha" / name
            snapshot_dir.mkdir(parents=True)
            (snapshot_dir / "local-workbuddy").mkdir()
            (snapshot_dir / "manifest.json").write_text(json.dumps({
                "operation": "repair-agent-install",
                "group": "alpha",
                "agent_id": "workbuddy",
                "original_path": sync.normalized_absolute(legacy),
            }, indent=2, sort_keys=True) + "\n")
            manifests[name] = (snapshot_dir / "manifest.json").read_bytes()
        registry_before = (self.state / "registry.json").read_bytes()
        text_calls = {"n": 0}
        byte_calls = {"n": 0}
        real_text = Path.write_text
        real_bytes = Path.write_bytes

        def write_text(target, data, *args, **kwargs):
            if target.name == "manifest.json" and "snapshots" in target.parts:
                text_calls["n"] += 1
                if text_calls["n"] == 2:
                    raise OSError("injected manifest write failure")
            return real_text(target, data, *args, **kwargs)

        def write_bytes(target, data):
            if target.name == "manifest.json" and "snapshots" in target.parts:
                byte_calls["n"] += 1
                if byte_calls["n"] == 1:
                    raise OSError("injected manifest restore failure")
            return real_bytes(target, data)

        with patch.object(Path, "write_text", write_text), patch.object(Path, "write_bytes", write_bytes):
            with self.assertRaisesRegex(OSError, "injected manifest write failure"):
                self.run_cli(
                    "link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
                    "--agent-id", "workbuddy", "--path", str(product), "--replace")
        self.assertGreaterEqual(byte_calls["n"], 2)
        self.assertEqual((self.state / "registry.json").read_bytes(), registry_before)
        for name, original in manifests.items():
            self.assertEqual((self.state / "snapshots/alpha" / name / "manifest.json").read_bytes(), original)
        code, migrated = self.run_cli(
            "link-location", "alpha", "--location-id", "local:workbuddy", "--kind", "local",
            "--agent-id", "workbuddy", "--path", str(product), "--replace")
        self.assertEqual(code, 0)
        self.assertEqual(migrated["location"]["path"], sync.normalized_absolute(product))

    def test_cross_group_nested_install_preserved(self):
        nested = self.target / "nested/gamma"
        shutil.copytree(self.project / "dist/codex/skills/gamma", nested)
        before = rel.digest_tree(self.target)
        registry_before = (self.state / "registry.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "must not be nested"):
            self.run_cli("link-location", "gamma", "--location-id", "local:codex", "--kind", "local",
                         "--agent-id", "codex", "--path", str(nested))
        self.assertEqual((self.state / "registry.json").read_bytes(), registry_before)
        self.assertEqual(rel.digest_tree(self.target), before)
        self.assertFalse(self.snapshot_names())

        # Existing unsafe registries must be rejected independently of link-location.
        self.registry["groups"]["gamma"]["roles"]["local"] = str(nested)
        self.save()
        registry_before = (self.state / "registry.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "must not be nested"):
            self.repair()
        self.assertEqual(rel.digest_tree(self.target), before)
        self.assertEqual((self.state / "registry.json").read_bytes(), registry_before)
        self.assertFalse(self.snapshot_names())
        for candidate in (nested, self.target.parent):
            with self.subTest(candidate=candidate), self.assertRaisesRegex(SystemExit, "must not be nested"):
                sync.validate_location_identity(self.registry, "gamma", candidate)

        # After correcting the registry, the authorized repair remains idempotent.
        self.registry["groups"]["gamma"]["roles"].pop("local")
        self.save()
        code, repaired = self.repair()
        self.assertEqual(code, 0)
        self.assertEqual(self.repair()[1]["status"], "already-current")
        # The rollback entry must also protect an unselected group added later.
        shutil.copytree(self.project / "dist/codex/skills/gamma", nested)
        self.registry = sync.load_registry(self.state)
        self.registry["groups"]["gamma"]["roles"]["local"] = str(nested)
        self.save()
        before = rel.digest_tree(self.target)
        snapshots = self.snapshot_names()
        registry_before = (self.state / "registry.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "must not be nested"):
            self.run_cli("rollback", "alpha", "--snapshot", repaired["snapshot"])
        self.assertEqual(rel.digest_tree(self.target), before)
        self.assertEqual(self.snapshot_names(), snapshots)
        self.assertEqual((self.state / "registry.json").read_bytes(), registry_before)

    def test_changed_install_identity_rejected(self):
        skill = self.target / "SKILL.md"
        original = skill.read_text()
        skill.write_text(original.replace('sync_id: "alpha"', 'sync_id: "gamma"'))
        before = rel.digest_tree(self.target)
        registry_before = (self.state / "registry.json").read_bytes()
        self.assertTrue(any(i["code"] == "identity-conflict" for i in self.report()["issues"]))
        with self.assertRaisesRegex(SystemExit, "metadata.sync_id conflicts"):
            self.repair()
        self.assertEqual(rel.digest_tree(self.target), before)
        self.assertEqual((self.state / "registry.json").read_bytes(), registry_before)
        self.assertFalse(self.snapshot_names())
        # Missing identity is still repairable after an explicit registration.
        skill.write_text(original.replace('  sync_id: "alpha"\n', ""))
        self.assertEqual(self.repair()[0], 0)
        snapshots = self.snapshot_names()
        self.assertEqual(self.repair()[1]["status"], "already-current")
        self.assertEqual(self.snapshot_names(), snapshots)

    def test_external_identity_change_not_associated(self):
        for kind, owner_flag in (("external", "--source-id"), ("project", "--project-id")):
            with self.subTest(kind=kind):
                ext = self.root / kind / "skills/alpha"
                shutil.copytree(self.project / "skills/alpha", ext)
                self.assertEqual(self.run_cli("link-location", "alpha", "--location-id", f"{kind}:bundle",
                                             "--kind", kind, owner_flag, "bundle", "--path", str(ext))[0], 0)
                skill = ext / "SKILL.md"
                original = skill.read_text()
                skill.write_text(original.replace('sync_id: "alpha"', 'sync_id: "gamma"'))
                for _ in range(2):
                    report = self.report()
                    self.assertTrue(any(i["code"] == "identity-conflict" and i.get("path") == str(ext)
                                        for i in report["issues"]))
                    self.assertFalse(any(loc["path"] == str(ext) for s in report["skills"] for loc in s["locations"]))
                skill.write_text(original)
                self.assertTrue(any(loc["path"] == str(ext) for s in self.report()["skills"] for loc in s["locations"]))
                skill.write_text(original.replace('  sync_id: "alpha"\n', ""))
                report = self.report()
                self.assertFalse(any(loc["path"] == str(ext) for s in report["skills"] for loc in s["locations"]))
                self.assertTrue(any(i["code"] == "missing-sync-id" and i.get("path") == str(ext) for i in report["issues"]))
                skill.write_text(original)

    def test_repeated_existing_local_root(self):
        self.assertEqual(self.run_cli("relationships")[0], 0)
        alias = self.root / "alias-root"
        alias.symlink_to(self.local, target_is_directory=True)
        argv = ("relationships", "--local-root", f"codex={self.local}",
                "--local-root", f"codex={self.local}", "--local-root", f"codex={alias}")
        for _ in range(2):
            self.assertEqual(self.run_cli(*argv)[0], 0)
            report = json.loads((self.state / "reports/skill-relationships.json").read_text())
            self.assertEqual(len(report["agent_builders"][0]["local_skill_roots"]), 1)
            self.assertEqual(report["summary"]["local_skill_count"], 1)
        upper = self.local.with_name("SKILLS")
        real_samefile = os.path.samefile
        simulated = not upper.exists()
        if simulated:
            upper.mkdir()
        def samefile(a, b):
            if simulated and {str(a), str(b)} == {str(upper), str(self.local)}:
                return True
            return real_samefile(a, b)
        with patch.object(os.path, "samefile", side_effect=samefile):
            self.assertEqual(self.run_cli("relationships", "--local-root", f"codex={upper}")[0], 0)
            report = json.loads((self.state / "reports/skill-relationships.json").read_text())
            self.assertEqual(len(report["agent_builders"][0]["local_skill_roots"]), 1)

    def test_multiple_related_roots_same_project(self):
        roots = [self.root / "app/skills", self.root / "app/extra-skills"]
        for root in roots:
            shutil.copytree(self.project / "skills/alpha", root / "alpha")
        # Exercise persisted roots/locations as well as explicit root inputs.
        self.registry["projects"] = {"app": {"skill_roots": [str(r) for r in roots]}}
        self.registry["groups"]["alpha"]["locations"] = {
            f"project:app-{index}": {"kind": "project", "project_id": "app", "path": str(root / "alpha")}
            for index, root in enumerate(roots)}
        self.save()
        argv = ("relationships", "--project", f"app={roots[0]}", "--project", f"app={roots[1]}")
        for _ in range(2):
            self.assertEqual(self.run_cli(*argv)[0], 0)
            report = self.report()
            alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
            self.assertIn("identity-conflict", alpha["statuses"])
            self.assertEqual(alpha["locations"], [])
            self.assertEqual(sum(i["code"] == "identity-conflict" for i in report["issues"]), 2)
            gamma = next(s for s in report["skills"] if s["sync_id"] == "gamma")
            self.assertNotIn("identity-conflict", gamma["statuses"])
        self.assertEqual(self.run_cli(*argv, "--strict")[0], 2)
        shutil.rmtree(roots[1] / "alpha")
        self.registry["groups"]["alpha"]["locations"].pop("project:app-1")
        self.save()
        self.assertEqual(self.run_cli(*argv, "--strict")[0], 0)
        alpha = next(s for s in self.report()["skills"] if s["sync_id"] == "alpha")
        self.assertEqual(len(alpha["locations"]), 1)

    def test_nested_agent_builds_fresh(self):
        skill = self.project / "skills/alpha"
        nested = skill / "references/example/agent-builds"
        nested.mkdir(parents=True)
        (nested / "example.json").write_text("{}")
        override = skill / "agent-builds/codex"
        override.mkdir()
        (override / "adapter.txt").write_text("overlay")
        for _ in range(2):
            builder.build("codex", [], None, True)
            output = self.project / "dist/codex/skills/alpha"
            self.assertEqual((output / "references/example/agent-builds/example.json").read_text(), "{}")
            self.assertFalse((output / "agent-builds").exists())
            self.assertEqual((output / "adapter.txt").read_text(), "overlay")
            alpha = next(s for s in self.report()["skills"] if s["sync_id"] == "alpha")
            self.assertNotIn("agent-build-stale", alpha["statuses"])
        (nested / "example.json").write_text('{"changed": true}')
        self.assertIn("agent-build-stale", self.report()["skills"][0]["statuses"])
        builder.build("codex", [], None, True)
        self.assertNotIn("agent-build-stale", self.report()["skills"][0]["statuses"])

    def test_state_lock_does_not_mutate_local_skill(self):
        before = rel.digest_tree(self.target)
        project_before = rel.digest_tree(self.project / "skills")
        registry_before = (self.state / "registry.json").read_bytes()
        output = self.root / "reports-output"
        for state in (self.target, self.target / "runtime-state", self.project / "runtime-state"):
            with self.subTest(state=state), self.assertRaisesRegex(rel.RelationshipError, "lock conflicts"):
                rel.generate_and_write(project_root=self.project, state_dir=state,
                                       registry=self.registry, output_dir=output)
            self.assertFalse(output.exists())
            self.assertFalse((state / ".relationships.lock").exists())
            self.assertEqual(rel.digest_tree(self.target), before)
            self.assertEqual(rel.digest_tree(self.project / "skills"), project_before)
            self.assertEqual((self.state / "registry.json").read_bytes(), registry_before)
        alias = self.root / "state-alias"
        alias.symlink_to(self.state, target_is_directory=True)
        file = self.root / "state-file"
        file.write_text("keep")
        for state in (alias, alias / "nested", file, file / "nested"):
            with self.subTest(state=state), self.assertRaises(rel.RelationshipError):
                rel.generate_and_write(project_root=self.project, state_dir=state,
                                       registry=self.registry, output_dir=output)
            self.assertFalse(output.exists())
        for _ in range(2):
            rel.generate_and_write(project_root=self.project, state_dir=self.state,
                                   registry=self.registry, output_dir=output)
        self.assertEqual(file.read_text(), "keep")
        self.assertEqual(rel.digest_tree(self.target), before)

    def test_missing_build_not_synced_install(self):
        manifest = self.manifest_path.read_text()
        cases = ("missing", "invalid")
        for case in cases:
            with self.subTest(case=case):
                if not self.manifest_path.exists():
                    builder.build("codex", [], None, False)
                self.manifest_path.write_text(manifest)
                if case == "missing":
                    shutil.rmtree(self.project / "dist/codex")
                else:
                    self.manifest_path.write_text("{invalid")
                report = self.report()
                alpha = next(s for s in report["skills"] if s["sync_id"] == "alpha")
                self.assertEqual(alpha["local_installs"][0]["statuses"], ["agent-build-missing"])
                invalid = copy.deepcopy(report)
                invalid["skills"][0]["local_installs"][0]["statuses"] = ["synced"]
                with self.assertRaisesRegex(rel.RelationshipError, "without a trusted build"):
                    rel.validate_contract(invalid)
                if case == "invalid":
                    self.manifest_path.write_text(manifest)
                builder.build("codex", [], None, case == "invalid")
                self.assertEqual(self.report()["skills"][0]["local_installs"][0]["statuses"], ["synced"])

    def assert_rejected_preserving_state(self, argv, fragment, *inputs):
        state_before = sync.state_tree_manifest(self.state)
        input_before = [sync.state_tree_manifest(path) for path in inputs]
        with self.assertRaisesRegex(SystemExit, fragment):
            self.run_cli(*argv)
        self.assertEqual(sync.state_tree_manifest(self.state), state_before)
        self.assertEqual([sync.state_tree_manifest(path) for path in inputs], input_before)

    def test_ordinary_role_commands_protect_registered_locations(self):
        external = self.root / "external/alpha"
        shutil.copytree(self.project / "skills/alpha", external)
        self.registry["groups"]["alpha"]["roles"] = {
            "repo": str(self.project / "skills/alpha"), "external": str(external)}
        self.save()
        snapshot = sync.create_snapshot(self.state, "alpha", self.registry["groups"]["alpha"], "sync", "repo")
        self.registry["groups"]["alpha"]["roles"].pop("external")
        self.save()
        nested = external / "nested/gamma"
        shutil.copytree(self.project / "skills/gamma", nested)
        self.run_cli("link-location", "gamma", "--location-id", "external:bundle", "--kind", "external",
                     "--source-id", "bundle", "--path", str(nested))
        self.assert_rejected_preserving_state(("link", "alpha", "--external", str(external)),
                                             "must not be nested", external)

        # Existing unsafe state must also fail at every overwriting role entry.
        self.registry = sync.load_registry(self.state)
        self.registry["groups"]["alpha"]["roles"]["external"] = str(external)
        self.save()
        operations = [
            ("sync", "alpha", "--source", "repo"),
            ("convert", "alpha", "--source-path", str(self.project / "skills/alpha"), "--source-role", "repo",
             "--target-path", str(external), "--target-role", "external"),
            ("rollback", "alpha", "--snapshot", snapshot, "--roles", "external"),
        ]
        for argv in operations:
            with self.subTest(operation=argv[0]):
                self.assert_rejected_preserving_state(argv, "must not be nested", external, self.project / "skills/alpha")

        # Cover reverse containment, exact identity, symlink and native case aliases.
        alias = self.root / "external-alias"
        alias.symlink_to(external, target_is_directory=True)
        cases = [(external.parent, "must not be nested"), (external, "already registered"),
                 (alias, "already registered")]
        case_alias = external.with_name("ALPHA")
        if case_alias.exists() and os.path.samefile(case_alias, external):
            cases.append((case_alias, "already registered"))
        for path, message in cases:
            with self.subTest(path=path):
                self.registry["groups"]["gamma"]["locations"]["external:bundle"]["path"] = str(path)
                self.save()
                self.assert_rejected_preserving_state(operations[0], message, external)

        # Correct the location to a separate real copy and retain normal role workflows.
        gamma = self.root / "gamma-copy"
        shutil.move(str(nested), gamma)
        self.registry["groups"]["gamma"]["locations"]["external:bundle"]["path"] = str(gamma)
        self.save()
        self.assertEqual(self.run_cli("link", "alpha", "--external", str(external))[0], 0)
        for _ in range(2):
            self.assertEqual(self.run_cli(*operations[0])[0], 0)
            self.assertEqual(rel.digest_tree(external, portable=True), rel.digest_tree(self.project / "skills/alpha", portable=True))
            self.assertEqual(sync.read_skill_metadata(gamma)["sync_id"], "gamma")
        self.assertEqual(self.run_cli(*operations[1])[0], 0)
        self.assertEqual(self.run_cli(*operations[2])[0], 0)

    def test_agent_rollback_rejects_changed_target_identity(self):
        (self.target / "LOCAL.txt").write_text("restore alpha edits")
        _, repaired = self.repair()
        metadata = self.target / "SKILL.md"
        original = metadata.read_text()
        metadata.write_text(original.replace('sync_id: "alpha"', 'sync_id: "gamma"'))
        (self.target / "GAMMA.txt").write_text("unselected Skill data")
        self.assertTrue(any(i["code"] == "identity-conflict" for i in self.report()["issues"]))
        argv = ("rollback", "alpha", "--snapshot", repaired["snapshot"], "--roles", "local")
        for _ in range(2):
            self.assert_rejected_preserving_state(argv, "metadata.sync_id conflicts", self.target)
        # Registered missing identities remain recoverable.
        metadata.write_text(original.replace('  sync_id: "alpha"\n', ""))
        self.assertEqual(self.run_cli(*argv)[0], 0)
        self.assertEqual((self.target / "LOCAL.txt").read_text(), "restore alpha edits")
        snapshots = self.snapshot_names()
        self.assertEqual(self.run_cli(*argv)[1]["status"], "already-current")
        self.assertEqual(self.snapshot_names(), snapshots)

        # Rollback can also restore a damaged install whose entry file vanished.
        metadata.unlink()
        self.assertEqual(self.run_cli(*argv)[0], 0)
        self.assertEqual(sync.read_skill_metadata(self.target)["sync_id"], "alpha")
        snapshots = self.snapshot_names()
        self.assertEqual(self.run_cli(*argv)[1]["status"], "already-current")
        self.assertEqual(self.snapshot_names(), snapshots)

    def test_invalid_adapter_cannot_disable_sync_protection(self):
        overlay = self.project / "skills/alpha/agent-builds/codex"
        overlay.mkdir()
        (overlay / "AGENT.txt").write_text("required Agent output")
        builder.build("codex", [], None, True)
        self.repair()
        self.registry = sync.load_registry(self.state)
        self.registry["groups"]["alpha"].pop("locations")
        self.save()
        adapter = self.project / "platforms/codex/adapter.json"
        original = adapter.read_text()
        other = self.project / "platforms/other"
        other.mkdir()
        config = {"id": "other", "schema_version": 1, "version": "1.0.0", "artifact_version": "1.0.0",
                  "skills_path": "skills", "local_skill_roots": [{"type": "home-relative", "path": ".other/skills"}]}
        (other / "adapter.json").write_text(json.dumps(config))
        argv = ("sync", "alpha", "--source", "repo")
        self.assert_rejected_preserving_state(argv, "refusing portable repo sync", self.target)
        for malformed in ("{malformed", json.dumps({**json.loads(original), "version": "invalid"})):
            with self.subTest(malformed=malformed):
                adapter.write_text(malformed)
                for _ in range(2):
                    self.assert_rejected_preserving_state(argv, "cannot safely determine", self.target)
                self.assertTrue(any(i["code"] == "agent-build-invalid" for i in self.report()["issues"]))
        adapter.write_text(original)
        with patch.dict(os.environ, {"PR14_SKILLS": ""}):
            self.assert_rejected_preserving_state(argv, "cannot safely determine", self.target)
        self.assert_rejected_preserving_state(argv, "refusing portable repo sync", self.target)
        for _ in range(2):
            self.assertEqual(self.repair()[1]["status"], "already-current")
        # Valid configuration still permits ordinary external synchronization.
        external = self.root / "external-alpha"
        shutil.copytree(self.project / "skills/alpha", external)
        self.registry["groups"]["alpha"]["roles"].pop("local")
        self.registry["groups"]["alpha"]["roles"]["external"] = str(external)
        self.save()
        for _ in range(2):
            self.assertEqual(self.run_cli(*argv)[0], 0)
        self.assertEqual((self.target / "AGENT.txt").read_text(), "required Agent output")

    def test_repair_and_rollback_preserve_executable_permissions(self):
        skill = self.project / "skills/alpha"
        for relative in ("run.sh", "scripts/nested/run.sh"):
            script = skill / relative
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_text("#!/bin/sh\nexit 0\n")
            script.chmod(0o755)
        builder.build("codex", [], None, True)
        self.repair()
        built = self.project / "dist/codex/skills/alpha"
        built_digest = rel.digest_tree(built)
        for relative in ("run.sh", "scripts/nested/run.sh"):
            with self.subTest(relative=relative):
                script = self.target / relative
                script.chmod(0o644)
                self.assertEqual(rel.digest_tree(self.target), built_digest)  # v2 compatibility
                report = self.report()
                alpha = report["skills"][0]
                self.assertIn("agent-install-diverged", alpha["local_installs"][0]["statuses"])
                self.assertEqual(report["summary"]["agent_install_diverged_count"], 1)
                self.assert_rejected_preserving_state(("repair-agent-install", "alpha", "--agent", "codex"),
                                                     "existing copy was preserved", self.target)
                code, repaired = self.repair()
                self.assertEqual(code, 0)
                self.assertEqual(script.stat().st_mode & 0o111, 0o111)
                self.assertEqual(subprocess.run([str(script)], capture_output=True).returncode, 0)
                snapshots = self.snapshot_names()
                self.assertEqual(self.repair()[1]["status"], "already-current")
                self.assertEqual(self.snapshot_names(), snapshots)
                self.assertEqual(self.report()["skills"][0]["local_installs"][0]["statuses"], ["synced"])
                # Permission-only rollback must not take the digest-only shortcut either.
                argv = ("rollback", "alpha", "--snapshot", repaired["snapshot"], "--roles", "local")
                self.assertEqual(self.run_cli(*argv)[0], 0)
                self.assertEqual(script.stat().st_mode & 0o111, 0)
                snapshots = self.snapshot_names()
                self.assertEqual(self.run_cli(*argv)[1]["status"], "already-current")
                self.assertEqual(self.snapshot_names(), snapshots)
                self.repair()

    def test_registered_nested_local_is_inventoried(self):
        self.run_cli("relationships")
        nested = self.local / "collection/deeper/alpha"
        nested.parent.mkdir(parents=True)
        self.target.rename(nested)
        self.target = nested
        self.registry["groups"]["alpha"]["roles"].pop("local")
        self.save()
        self.assertEqual(self.run_cli("link-location", "alpha", "--location-id", "local:codex", "--kind", "local",
                                     "--agent-id", "codex", "--path", str(nested))[0], 0)
        self.assertEqual(self.repair()[1]["status"], "already-current")
        for _ in range(2):
            report = self.report()
            self.assertEqual(report["summary"]["local_skill_count"], 1)
            self.assertEqual([item["path"] for item in report["skills"][0]["local_installs"]], [str(nested)])
            self.assertNotIn("project-only", report["skills"][0]["statuses"])
        self.assertEqual(self.run_cli("relationships", "--local-root", f"codex={nested.parent}")[0], 0)
        report = json.loads((self.state / "reports/skill-relationships.json").read_text())
        self.assertEqual(report["summary"]["local_skill_count"], 1)
        metadata = nested / "SKILL.md"
        original = metadata.read_text()
        metadata.write_text(original.replace('sync_id: "alpha"', 'sync_id: "gamma"'))
        for _ in range(2):
            report = self.report()
            self.assertTrue(all(not s["local_installs"] for s in report["skills"]))
            self.assertIn("identity-conflict", report["unlinked_local_skills"][0]["statuses"])
        metadata.write_text(original.replace('  sync_id: "alpha"\n', ""))
        self.assertEqual(self.report()["skills"][0]["local_installs"][0]["identity_status"], "registered-incomplete")
        metadata.write_text("malformed frontmatter")
        report = self.report()
        self.assertTrue(any(i.get("path") == str(nested) and i["code"] == "missing-copy" for i in report["issues"]))
        metadata.write_text(original)
        self.assertEqual(self.report()["skills"][0]["local_installs"][0]["statuses"], ["synced"])
        # Missing entries stay diagnostic and are repairable from the registered path.
        shutil.rmtree(nested)
        self.assertIn("missing-copy", self.report()["skills"][0]["statuses"])
        self.assertEqual(self.repair()[0], 0)
        self.assertEqual(self.repair()[1]["status"], "already-current")

    def test_install_permission_verification_preserves_target_on_failure(self):
        script = self.project / "skills/alpha/run.sh"
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(0o755)
        builder.build("codex", [], None, True)
        source = self.project / "dist/codex/skills/alpha"
        digest = rel.digest_tree(source)
        before = sync.state_tree_manifest(self.target)
        copytree = shutil.copytree
        replace = os.replace

        def lose_staged_mode(source_path, target_path, *args, **kwargs):
            result = copytree(source_path, target_path, *args, **kwargs)
            if Path(target_path).name == "new":
                (Path(target_path) / "run.sh").chmod(0o644)
            return result

        def lose_installed_mode(source_path, target_path):
            result = replace(source_path, target_path)
            if Path(source_path).name == "new":
                (Path(target_path) / "run.sh").chmod(0o644)
            return result

        for method, side_effect in (("copytree", lose_staged_mode), ("replace", lose_installed_mode)):
            owner = shutil if method == "copytree" else os
            with self.subTest(stage=method), patch.object(owner, method, side_effect=side_effect):
                with self.assertRaisesRegex(SystemExit, "executable permission verification"):
                    sync.atomic_install_build(source, self.target, "alpha", digest)
            self.assertEqual(sync.state_tree_manifest(self.target), before)
            self.assertFalse(list(self.local.glob(".alpha-install-*")))
        self.assertEqual(self.repair()[0], 0)
        self.assertEqual(self.repair()[1]["status"], "already-current")



if __name__ == "__main__":
    unittest.main(verbosity=2)
