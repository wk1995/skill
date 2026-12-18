#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"

PYTHONDONTWRITEBYTECODE=1 python3 - "$ROOT" <<'PY'
import importlib.util
import subprocess
import tempfile
import os
import json
import sys
from argparse import Namespace
from pathlib import Path

root = Path(sys.argv[1])
scripts = root / "skills/source-version-train/scripts"
sys.path.insert(0, str(scripts))


def load(name):
    spec = importlib.util.spec_from_file_location(name, scripts / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


inventory = load("code_release_train")
safety = load("release_safety")

template_path = root / "skills/source-version-train/assets/code-release-train.yml"
config = inventory.load_config(template_path)
assert config["branches"]["requirement_prefixes"] == ["feature/", "bugfix/"]
assert config["branches"]["integration_template"] == "dev_{version}"
assert config["branches"]["release_candidate_template"].startswith("refs/release-candidates/")
assert config["branches"]["delete_untagged_failed_candidate"] is True
assert config["branches"]["delete_candidate_after_verified_finalization"] is True
assert "delete_release_candidate_after_attempt" not in template_path.read_text()
assert config["enforcement"]["platform_gates"] is True
assert config["source"]["build_counter"]["enabled"] is False
assert config["source_release"]["package_evidence"]["linux"] == ["deb", "rpm", "appimage", "tar"]
assert config["source_release"]["build_handoff"]["schema_version"] == 1
assert inventory.config_branch_options(config)["integration_template"] == "dev_{version}"

for bad in ("dev", "dev_{version}_{x}", "dev_{foo}", "dev/{version}/", "dev_{version} ", "", "dev_{version}.."):
    try:
        inventory.validate_template(bad)
    except RuntimeError:
        pass
    else:
        raise AssertionError(f"accepted invalid template {bad!r}")
for good in ("dev_{version}", "integration_{version}", "release/{version}"):
    inventory.validate_template(good)
assert inventory.render_template("integration_{version}", "1.4.0") == "integration_1.4.0"
assert inventory.template_matches("integration_{version}", "integration_1.4.0")
assert not inventory.template_matches("integration_{version}", "dev_1.4.0")

assert inventory.parse_requirement_prefixes("feat/, fix/") == ("feat/", "fix/")
assert inventory.parse_required_checks("test, lint") == ("test", "lint")

def reject(call):
    try:
        call()
    except RuntimeError:
        return
    raise AssertionError("invalid input accepted")


for template in ("x//{version}", "x/{version}.lock", ".hidden/{version}", "x/{version}."):
    reject(lambda: inventory.validate_template(template))
with tempfile.TemporaryDirectory() as tmp:
    config_file = Path(tmp) / "config.yml"
    for invalid in ("code_gates:\n  required_checks:\n    - test",
                    "branches:\n  integration_template: A\n  integration_template: dev_{version}",
                    "code_gates: []", "code_gates:\n  required_checks: [bad"):
        config_file.write_text(invalid)
        reject(lambda: inventory.resolve_options(Namespace(config=config_file)))
    def cli(name, *args, **kw):
        return subprocess.run([sys.executable, str(scripts / (name + ".py")), *args],
                              capture_output=True, text=True, **kw)
    cmd = ("candidate-ref", "--version", "1.2.3", "--template",
           "refs/release-candidates/{version}/{attempt}", "--attempt")
    result = cli("release_safety", *cmd, "1")
    assert result.returncode == 0 and result.stdout.strip() == "refs/release-candidates/1.2.3/1", result
    for attempt in ("../1", "a/b", "x.lock", "", "a:b"):
        assert cli("release_safety", *cmd, attempt).returncode == 2
    env = dict(os.environ, PATH=tmp)
    result = cli("release_safety", "doctor", env=env)
    assert result.returncode == 2 and not json.loads(result.stdout)["ok"]
    for name, args in (("code_release_train", ["inventory"]), ("release_safety",
                       ["verify-finalization", "--default", "main", "--tag", "v1.0.0",
                        "--candidate", "a"*40, "--baseline", "b"*40])):
        result = cli(name, *args, env=env)
        assert result.returncode == 2 and "Traceback" not in result.stderr
    for name in ("initialize", "reuse", "tag"):
        assert cli("code_release_train", name, "--version", "1.2.3",
                   "--publish-template", "dev_{version}").returncode == 2

# Default template behavior is unchanged; custom templates route correctly.
pr = {
    "state": "OPEN", "isDraft": False, "baseRefName": "dev_1.4.0",
    "reviewDecision": "APPROVED",
    "statusCheckRollup": [{"status": "COMPLETED", "conclusion": "SUCCESS"}],
    "url": "https://example.invalid/pr/1",
}
inventory.find_pr = lambda repo, branch: pr
assert inventory.inspect("acme/demo", "feature/a").state == "ready"
pr = dict(pr, baseRefName="integration_1.4.0")
assert inventory.inspect("acme/demo", "feature/a").state == "misrouted"
assert inventory.inspect("acme/demo", "feature/a", "integration_{version}", "1.4.0").state == "ready"
pr = dict(pr, state="MERGED")
assert inventory.inspect("acme/demo", "feature/a", "integration_{version}").state == "integrated"
assert inventory.inspect("acme/demo", "feature/a").state == "misrouted"
contract = (root / "skills/source-version-train/references/code-train-contract.md").read_text()
assert "`integrated`" in contract and "| `merged` |" not in contract

# CheckRun and StatusContext normalization.
assert inventory.checks_state([{"status": "COMPLETED", "conclusion": "SUCCESS"}]) == "success"
assert inventory.checks_state([{"__typename": "StatusContext", "state": "SUCCESS", "context": "ci"}]) == "success"
assert inventory.checks_state([{"__typename": "CheckRun", "name": "ci", "status": "IN_PROGRESS"}]) == "pending"
assert inventory.checks_state([{"__typename": "CheckRun", "name": "ci", "status": "COMPLETED", "conclusion": "CANCELLED"}]) == "failed"
assert inventory.checks_state([{"__typename": "CheckRun", "name": "ci", "status": "COMPLETED", "conclusion": "SKIPPED"}]) == "skipped"
assert inventory.checks_state([{"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS"}], ["lint", "test"]) == "missing"
assert inventory.checks_state([{"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS"}, {"name": "test", "status": "COMPLETED", "conclusion": "SKIPPED"}], ["lint", "test"]) == "skipped"

# Candidate refs never live under refs/heads and are rejected if they do.
ref = inventory.hidden_candidate_ref("refs/release-candidates/{version}/{attempt}", "1.4.0", 2)
assert ref == "refs/release-candidates/1.4.0/2", ref
for bad_template in ("release-candidate/{version}/{attempt}", "refs/heads/{version}/{attempt}"):
    try:
        inventory.hidden_candidate_ref(bad_template, "1.4.0", 1)
    except RuntimeError:
        pass
    else:
        raise AssertionError(f"accepted non-hidden candidate template {bad_template!r}")
assert inventory.hidden_candidate_in_pull_requests(
    [ref], [{"number": 7, "headRefName": "refs/release-candidates/1.4.0/2", "baseRefName": "main"}]
)
assert not inventory.hidden_candidate_in_pull_requests([ref], [{"number": 8, "headRefName": "feature/x", "baseRefName": "main"}])

# Tagged candidates are never deleted before verified finalization for any switch combination.
for delete_untagged in (False, True):
    for delete_verified in (False, True):
        assert not inventory.should_delete_hidden_candidate(
            tagged=True, failed_before_tag=True, verified_finalization=False,
            delete_untagged_failed_candidate=delete_untagged,
            delete_candidate_after_verified_finalization=delete_verified,
        )
        assert inventory.should_delete_hidden_candidate(
            tagged=True, verified_finalization=True,
            delete_untagged_failed_candidate=delete_untagged,
            delete_candidate_after_verified_finalization=delete_verified,
        ) == delete_verified
assert inventory.should_delete_hidden_candidate(tagged=False, failed_before_tag=True)
assert not inventory.should_delete_hidden_candidate(tagged=False, failed_before_tag=False)

# Inventory/select read-only behavior with config templates and status contract.
def fake_run(*args):
    if "matching-refs/heads/feat/" in " ".join(args):
        return "refs/heads/feat/login\n"
    if "matching-refs/heads/bugfix/" in " ".join(args):
        return ""
    raise AssertionError(args)

inventory.run = fake_run
assert inventory.list_branches("acme/demo", ("feat/", "bugfix/")) == ["feat/login"]

inventory.resolve_repo = lambda explicit: explicit or "acme/demo"
inventory.list_branches = lambda repo, prefixes=("feature/", "bugfix/"): ["feature/login"]
inventory.inspect = lambda repo, branch, **kwargs: inventory.BranchStatus(branch, "ready", "integration_1.4.0", "APPROVED", "success", "")
assert inventory.select(Namespace(
    repo="acme/demo", version="1.4.0", branches="feature/login", require_ready=True,
    config=None, integration_template="integration_{version}", requirement_prefixes="feature/",
    publish_template=None, finalization_template=None, required_checks=None,
)) == 0

# Doctor blockers are machine-readable and read-only.
clean_probe = {
    "git": True, "gh": True, "authenticated": True, "rulesets_status": 200,
    "protection_status": 200, "identity": "github-app", "app_permissions_ok": True,
    "app_triggers_workflows": True, "default_merge_methods": ["merge-commit"],
    "required_checks": ["test"], "jobs": {"test": {"skipped": False}},
    "finalization_checks": ["test"], "release_events": {}, "hidden_candidate_refs": [ref],
    "pull_requests": [],
}
assert safety.evaluate_doctor(clean_probe)["ok"] is True
probe = dict(clean_probe, rulesets_status=403)
result = safety.evaluate_doctor(probe)
assert not result["ok"] and any(item["id"] == "platform_capabilities" for item in result["checks"])
probe = dict(clean_probe, identity="github-actions", permission_issue="actions:read cannot call actions:write",
             jobs={"test": {"skipped": True}}, finalization_checks=[],
             release_events={"pull_request": True}, hidden_candidate_refs=[ref],
             pull_requests=[{"number": 9, "headRefName": "refs/release-candidates/1.4.0/2", "baseRefName": "main"}])
result = safety.evaluate_doctor(probe)
ids = {item["id"] for item in result["checks"] if item["status"] == "blocked"}
assert {"required_check:test", "finalization_checks", "workflow_permissions",
        "event_scope:pull_request", "hidden_candidate_pr"} <= ids, ids
assert any(item["id"] == "github_token_events" and item["status"] == "warning" for item in result["checks"])

# Attempt record validation.
record = {
    "schema_version": 1, "repository": "acme/demo", "version": "1.4.0",
    "publication": {"ref": "refs/heads/publish_1.4.0", "sha": "a" * 40},
    "default_baseline": "b" * 40, "adjustment_inputs": {}, "candidate_sha": "c" * 40,
    "build_input_digest": "d" * 64,
    "packages": [{"name": "app.deb", "sha256": "e" * 64, "location": "artifact://1"}],
    "destinations": [{"name": "artifacts", "status": "success", "receipt": "verified://1"}],
    "recoverable_objects": ["bundle://candidate"],
}
assert safety.validate_record(record) == []
bad = dict(record, version="1.01.0", destinations=[{"name": "artifacts", "status": "uncertain"}])
problems = safety.validate_record(bad)
assert any("version" in problem for problem in problems)
assert any("uncertain" in problem for problem in problems)

for update in ({"schema_version": True}, {"publication": {"ref": "x", "sha": "x"}},
               {"build_input_digest": "x"}, {"packages": [dict(record["packages"][0], sha256="bad")]},
               {"destinations": [{"name": "x", "status": "success"}]}, {"recoverable_objects": [""]}):
    assert safety.validate_record(dict(record, **update)), update
for field in ("rulesets_status", "protection_status", "jobs", "default_merge_methods", "pull_requests"):
    assert not safety.evaluate_doctor({k:v for k,v in clean_probe.items() if k!=field})["ok"], field
assert not safety.evaluate_doctor(dict(clean_probe, identity="unknown"))["ok"]

print("PASS: source-version-train inventory/config/doctor/record contracts")
PY

PYTHONDONTWRITEBYTECODE=1 python3 - "$ROOT" <<'PY'
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1])
scripts = root / "skills/source-version-train/scripts"
sys.path.insert(0, str(scripts))
import release_safety as safety

env = os.environ.copy()
env.update({
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_AUTHOR_NAME": "Train test", "GIT_AUTHOR_EMAIL": "train@example.invalid",
    "GIT_COMMITTER_NAME": "Train test", "GIT_COMMITTER_EMAIL": "train@example.invalid",
})


def run(*args, cwd=None, input=None, check=True):
    result = subprocess.run(args, cwd=cwd, env=env, input=input, text=True, capture_output=True)
    if check:
        assert result.returncode == 0, (args, result.stderr, result.stdout)
    return result.stdout.strip()


# Byte-preserving plumbing: CRLF and UTF-8 bytes survive hash-object/mktree.
with tempfile.TemporaryDirectory(prefix="train-bytes-") as raw:
    repo = Path(raw) / "repo"
    run("git", "init", "-q", str(repo))
    payload = b"line1\r\nline2\r\n\xe4\xb8\xad\xe6\x96\x87\r\n"
    hashed = safety.git_bytes(["hash-object", "-w", "--stdin"], cwd=repo, stdin=payload)
    assert hashed.returncode == 0, hashed.stderr
    oid = hashed.stdout.decode().strip()
    stored = safety.git_bytes(["cat-file", "blob", oid], cwd=repo)
    assert stored.returncode == 0 and stored.stdout == payload, stored.stdout
    tree_input = f"100644 blob {oid}\tname with space\r\n".encode("utf-8")
    made = safety.git_bytes(["mktree"], cwd=repo, stdin=tree_input)
    assert made.returncode == 0, made.stderr
    listing = safety.git_bytes(["ls-tree", made.stdout.decode().strip()], cwd=repo)
    assert listing.returncode == 0, listing.stderr
    assert b"name with space" in listing.stdout, listing.stdout


def init_remote(tmp):
    remote = tmp / "remote.git"
    local = tmp / "local"
    run("git", "init", "--bare", "-q", str(remote))
    run("git", "init", "-q", str(local))
    run("git", "-C", str(local), "remote", "add", "origin", str(remote))
    return remote, local


def commit_in(remote, tree, message, *parents):
    args = ["git", "-C", str(remote), "commit-tree", tree]
    for parent in parents:
        args.extend(["-p", parent])
    return run(*args, input=message + "\n")


def tree_with(remote, files):
    lines = []
    for name, content in files.items():
        oid = run("git", "-C", str(remote), "hash-object", "-w", "--stdin", input=content)
        lines.append(f"100644 blob {oid}\t{name}\n")
    return run("git", "-C", str(remote), "mktree", input="".join(lines))


def verify_scenarios():
    with tempfile.TemporaryDirectory(prefix="train-final-") as raw:
        tmp = Path(raw)
        for scenario, expected in (
            ("fast-forward", True), ("merge", True), ("later-descendant", True),
            ("forged-merge", False), ("squash", False), ("conflict-edit", False),
            ("wrong-tag", False), ("missing-tag", False), ("missing-default", False),
        ):
            case = tmp / scenario
            case.mkdir()
            remote, local = init_remote(case)
            base_tree = tree_with(remote, {"app.txt": "base\n"})
            base = commit_in(remote, base_tree, "base")
            cand_tree = tree_with(remote, {"app.txt": "base\n", "feature.txt": "candidate\n"})
            candidate = commit_in(remote, cand_tree, "candidate", base)
            adv_tree = tree_with(remote, {"app.txt": "base\n", "other.txt": "default advance\n"})
            advanced = commit_in(remote, adv_tree, "advanced", base)
            merge_tree = run("git", "-C", str(remote), "merge-tree", "--write-tree", candidate, advanced).splitlines()[0]
            legal_merge = commit_in(remote, merge_tree, "legal merge", advanced, candidate)
            forged_tree = tree_with(remote, {"app.txt": "base\n", "feature.txt": "candidate\n", "other.txt": "default advance\n", "sneaky.txt": "edit\n"})
            forged_merge = commit_in(remote, forged_tree, "forged merge", advanced, candidate)
            tips = {
                "fast-forward": candidate,
                "merge": legal_merge,
                "later-descendant": commit_in(remote, legal_merge and run("git", "-C", str(remote), "rev-parse", f"{legal_merge}^{{tree}}"), "later", legal_merge),
                "forged-merge": forged_merge,
                "squash": commit_in(remote, cand_tree, "squash", advanced),
                "conflict-edit": forged_merge,
            }
            if scenario != "missing-default":
                run("git", "-C", str(remote), "update-ref", "refs/heads/trunk", tips.get(scenario, legal_merge))
            if scenario != "missing-tag":
                tagged = base if scenario == "wrong-tag" else candidate
                run("git", "-C", str(remote), "tag", "v1.4.0", tagged)
            result = None
            try:
                result = safety.verify_finalization("origin", "trunk", "v1.4.0", candidate, base, cwd=local)
            except RuntimeError as error:
                if expected:
                    raise AssertionError((scenario, error))
            assert (result is not None) == expected, (scenario, result)
            if expected and scenario == "merge":
                assert result["mode"] == "merge-commit" and result["candidate"] == candidate
    print("PASS: finalization verification rejects forged merges and accepts legal merges")


def cleanup_scenarios():
    with tempfile.TemporaryDirectory(prefix="train-cleanup-") as raw:
        tmp = Path(raw)
        remote, local = init_remote(tmp)
        tree = tree_with(remote, {"a.txt": "a\n"})
        base = commit_in(remote, tree, "base")
        candidate = commit_in(remote, tree, "candidate", base)
        dev = commit_in(remote, tree, "dev", base)
        publication = commit_in(remote, tree, "publication", dev)
        finalization = candidate
        config = safety.load_config(root / "skills/source-version-train/assets/code-release-train.yml")
        config["repository"]["default_branch"] = "trunk"
        options = dict(version="1.4.0", attempt="1", default_branch="trunk", baseline_sha=base, config=config)
        run("git", "-C", str(remote), "symbolic-ref", "HEAD", "refs/heads/trunk")
        run("git", "-C", str(remote), "update-ref", "refs/heads/trunk", base)
        run("git", "-C", str(remote), "tag", "v1.4.0", candidate)
        refs = {
            "refs/heads/publish_1.4.0": publication,
            "refs/heads/dev_1.4.0": dev,
            "refs/release-candidates/1.4.0/1": candidate,
            "refs/heads/finalize_1.4.0": finalization,
        }
        for ref, sha in refs.items():
            run("git", "-C", str(remote), "update-ref", ref, sha)
        # A fresh runner can recover before any candidate push. No destination is contacted.
        import hashlib
        bundle = tmp / "checkpoint.bundle"
        hidden = "refs/release-candidates/1.4.0/1"
        run("git", "-C", str(remote), "bundle", "create", str(bundle), hidden)
        runner = tmp / "runner"
        run("git", "init", "-q", str(runner))
        payload = b"test package"
        checkpoint = dict(schema_version=1, repository="acme/demo", version="1.4.0",
            candidate_sha=candidate, candidate_ref=hidden, default_baseline=base,
            publication={"ref":"refs/heads/publish_1.4.0", "sha":publication},
            adjustment_inputs={}, build_input_digest="a" * 64, recoverable_objects=[str(bundle)],
            packages=[dict(name="app.zip", location="artifact://1", sha256=hashlib.sha256(payload).hexdigest())],
            destinations=[dict(name="archive", status="success", receipt="verified://1")])
        def recover(**changes):
            return safety.recover_candidate(dict(checkpoint, **changes), "acme/demo", "1.4.0", bundle, tmp, cwd=runner)
        for changes in ({}, {"candidate_sha": dev}, {"candidate_ref": "refs/heads/trunk"},
                        {"destinations": [dict(name="archive", status="uncertain", receipt="id")]},
                        {"packages": [dict(checkpoint["packages"][0], name="../app.zip")]},
                        {"packages": [dict(checkpoint["packages"][0], sha256="0"*64)]}):
            try:
                recover(**changes)
            except RuntimeError:
                pass
            else:
                raise AssertionError(changes)
            assert not run("git", "-C", str(runner), "for-each-ref")
            (tmp / "app.zip").write_bytes(payload)
        for _ in range(2):
            assert recover()["skip_destinations"] == ["archive"]
            assert run("git", "-C", str(runner), "rev-parse", hidden) == candidate
        def refused(**changes):
            params = dict(expected_refs={"refs/heads/dev_1.4.0": dev},
                          integration_ref="refs/heads/dev_1.4.0",
                          publication_ref="refs/heads/publish_1.4.0", publication_sha=publication,
                          candidate_ref="refs/release-candidates/1.4.0/1", candidate_sha=candidate,
                          cwd=local, **options)
            params.update(changes)
            before = run("git", "-C", str(remote), "show-ref")
            try:
                safety.cleanup_branches("origin", **params)
            except RuntimeError:
                pass
            else:
                raise AssertionError(changes)
            assert run("git", "-C", str(remote), "show-ref") == before
        refused()
        run("git", "-C", str(remote), "update-ref", "refs/heads/trunk", candidate)
        refused(expected_refs={"refs/heads/trunk": candidate})
        refused(integration_ref=None)
        refused(default_branch="dev_1.4.0")
        refused(candidate_ref="refs/tags/v1.4.0")
        refused(baseline_sha=dev)
        refused(source_only=True)
        refused(finalization_ref="refs/heads/finalize_1.4.0", finalization_sha=dev)
        refused(config=dict(config, branches={"delete_candidate_after_verified_finalization": False}))
        refused(config=dict(config, branches={}))
        refused(config=dict(config, source_release={}))
        run("git", "-C", str(local), "remote", "set-url", "--push", "origin", str(tmp / "other"))
        refused()
        run("git", "-C", str(local), "config", "--unset", "remote.origin.pushurl")
        # A push can delete unrelated local refs through the fetch mapping.
        run("git", "-C", str(local), "config", "--replace-all", "remote.origin.fetch",
            "+refs/heads/dev_1.4.0:refs/heads/local-only")
        refused()
        run("git", "-C", str(local), "config", "--replace-all", "remote.origin.fetch",
            "+refs/heads/*:refs/remotes/origin/*")
        run("git", "-C", str(local), "config", "remote.origin.mirror", "true")
        refused()
        run("git", "-C", str(local), "config", "--unset", "remote.origin.mirror")
        # Race after inspection. The lease on the dev branch must protect the whole transaction.
        original = safety.git_bytes
        def race(args, **kwargs):
            if args[0] == "push":
                run("git", "-C", str(remote), "update-ref", "refs/heads/dev_1.4.0", publication)
            return original(args, **kwargs)
        safety.git_bytes = race
        try:
            safety.cleanup_branches("origin", expected_refs={"refs/heads/dev_1.4.0": dev},
                publication_ref="refs/heads/publish_1.4.0", publication_sha=publication,
                candidate_ref="refs/release-candidates/1.4.0/1", candidate_sha=candidate,
                integration_ref="refs/heads/dev_1.4.0", cwd=local, **options)
        except RuntimeError:
            pass
        else:
            raise AssertionError("concurrent change not detected")
        finally:
            safety.git_bytes = original
        for ref, sha in refs.items():
            actual = run("git", "-C", str(remote), "rev-parse", ref)
            assert actual == (publication if ref.endswith("/dev_1.4.0") else sha)
        run("git", "-C", str(remote), "update-ref", "refs/heads/dev_1.4.0", dev)
        result = safety.cleanup_branches(
            "origin",
            expected_refs={"refs/heads/dev_1.4.0": dev},
            publication_ref="refs/heads/publish_1.4.0", publication_sha=publication,
            candidate_ref="refs/release-candidates/1.4.0/1", candidate_sha=candidate,
            finalization_ref="refs/heads/finalize_1.4.0", finalization_sha=finalization,
            integration_ref="refs/heads/dev_1.4.0", cwd=local, **options,
        )
        assert set(result["deleted"]) == {"refs/heads/dev_1.4.0", "refs/release-candidates/1.4.0/1", "refs/heads/finalize_1.4.0"}
        remaining = run("git", "-C", str(remote), "for-each-ref", "--format=%(refname)").splitlines()
        assert remaining == ["refs/heads/publish_1.4.0", "refs/heads/trunk", "refs/tags/v1.4.0"], remaining
        retry = safety.cleanup_branches(
            "origin",
            expected_refs={"refs/heads/dev_1.4.0": dev},
            publication_ref="refs/heads/publish_1.4.0", publication_sha=publication,
            candidate_ref="refs/release-candidates/1.4.0/1", candidate_sha=candidate,
            finalization_ref="refs/heads/finalize_1.4.0", finalization_sha=finalization,
            integration_ref="refs/heads/dev_1.4.0", cwd=local, **options,
        )
        assert retry["deleted"] == [] and len(retry["already_deleted"]) == 3, retry

        # A drifted branch aborts the whole batch and preserves every ref.
        run("git", "-C", str(remote), "update-ref", "refs/heads/dev_1.4.0", dev)
        run("git", "-C", str(remote), "update-ref", "refs/release-candidates/1.4.0/1", candidate)
        newer = commit_in(remote, tree, "new work", dev)
        run("git", "-C", str(remote), "update-ref", "refs/heads/dev_1.4.0", newer)
        try:
            safety.cleanup_branches(
                "origin", expected_refs={"refs/heads/dev_1.4.0": dev},
                publication_ref="refs/heads/publish_1.4.0", publication_sha=publication,
                candidate_ref="refs/release-candidates/1.4.0/1", candidate_sha=candidate,
                integration_ref="refs/heads/dev_1.4.0", cwd=local, **options,
            )
        except RuntimeError:
            pass
        else:
            raise AssertionError("cleanup deleted a drifted branch")
        present = run("git", "-C", str(remote), "for-each-ref", "--format=%(refname)").splitlines()
        assert "refs/heads/dev_1.4.0" in present and "refs/release-candidates/1.4.0/1" in present, present
        try:
            safety.cleanup_branches(
                "origin", expected_refs={"refs/heads/publish_1.4.0": publication},
                publication_ref="refs/heads/publish_1.4.0", publication_sha=publication,
                candidate_ref="refs/release-candidates/1.4.0/1", candidate_sha=candidate, cwd=local, **options,
            )
        except RuntimeError:
            pass
        else:
            raise AssertionError("cleanup accepted visible publication deletion")
        run("git", "-C", str(remote), "update-ref", "refs/heads/dev_1.4.0", dev)
        run("git", "-C", str(remote), "tag", "-d", "v1.4.0")
        refused()
        assert safety.cleanup_branches(
            "origin", expected_refs={"refs/heads/dev_1.4.0": dev},
            publication_ref="refs/heads/publish_1.4.0", publication_sha=publication,
            candidate_ref="refs/release-candidates/1.4.0/1", candidate_sha=candidate,
            integration_ref="refs/heads/dev_1.4.0", source_only=True, cwd=local, **options,
        )["deleted"] == ["refs/heads/dev_1.4.0", "refs/release-candidates/1.4.0/1"]
    print("PASS: atomic cleanup preserves drifted refs and is retry-safe")


verify_scenarios()
cleanup_scenarios()
PY

printf 'PASS: source-version-train safety contracts\n'
