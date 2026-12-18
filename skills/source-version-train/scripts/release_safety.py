#!/usr/bin/env python3
"""Read-only verification, safe cleanup, record validation, and doctor helpers
for source version trains.

Every subcommand is deliberately conservative: failures preserve branches, tags,
and evidence, and `doctor` never mutates GitHub state.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from code_release_train import (
    VERSION_IDENTIFIER,
    hidden_candidate_ref,
    require_numeric_version,
    check_ref, load_config, train_refs,
)

SHA = re.compile(r"^[0-9a-f]{40}$")


def git_bytes(args: Sequence[str], *, cwd: str | Path | None = None, stdin: bytes | None = None,
              env: dict[str, str] | None = None) -> subprocess.CompletedProcess[bytes]:
    """Run Git without text-mode newline conversion.

    Using bytes preserves CRLF and non-ASCII content, including Git plumbing
    input such as `mktree`, on every platform.
    """
    full_env = os.environ.copy()
    full_env.update(
        {
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_GRAFT_FILE": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    if env:
        full_env.update(env)
    return subprocess.run(
        ["git", *args], cwd=cwd, env=full_env, input=stdin, capture_output=True, check=False
    )


def git_text(args: Sequence[str], *, cwd: str | Path | None = None, env: dict[str, str] | None = None) -> str:
    result = git_bytes(args, cwd=cwd, env=env)
    if result.returncode:
        detail = result.stderr.decode("utf-8", "replace").strip() or result.stdout.decode("utf-8", "replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {detail}")
    return result.stdout.decode("utf-8", "replace").strip()


def git_ok(args: Sequence[str], *, cwd: str | Path | None = None) -> bool:
    return git_bytes(args, cwd=cwd).returncode == 0


def validate_record(record: dict[str, Any]) -> list[str]:
    """Validate a durable attempt record and return a list of problems."""
    problems: list[str] = []
    if not isinstance(record, dict):
        return ["attempt record must be an object"]
    if type(record.get("schema_version")) is not int or record["schema_version"] != 1:
        problems.append("schema_version must be 1")
    for key in ("repository", "version", "candidate_sha", "build_input_digest"):
        if not isinstance(record.get(key), str) or not record[key].strip():
            problems.append(f"missing {key}")
    if not isinstance(record.get("version"), str) or not VERSION_IDENTIFIER.fullmatch(record["version"]):
        problems.append("version must be canonical major.minor.patch")
    if record.get("candidate_sha") and not SHA.fullmatch(str(record["candidate_sha"])):
        problems.append("candidate_sha must be a full 40-character SHA")
    if not re.fullmatch("[0-9a-f]{64}", str(record.get("build_input_digest", ""))):
        problems.append("invalid build_input_digest")
    publication = record.get("publication")
    if not isinstance(publication, dict) or not publication.get("ref") or not publication.get("sha"):
        problems.append("publication must include ref and sha")
    elif (not isinstance(publication["ref"], str) or not publication["ref"].startswith("refs/heads/")
          or not isinstance(publication["sha"], str) or not SHA.fullmatch(publication["sha"])):
        problems.append("invalid publication ref or SHA")
    else:
        try:
            check_ref(publication["ref"])
        except RuntimeError:
            problems.append("invalid publication ref")
    for collection in ("packages", "destinations"):
        entries = record.get(collection)
        if isinstance(entries, list):
            names = [str(item.get("name")).casefold() for item in entries if isinstance(item, dict)]
            if len(set(names)) != len(names):
                problems.append(f"duplicate {collection}")
    for key, prefix in (("candidate_ref", "refs/release-candidates/"), ("finalization_ref", "refs/heads/"), ("tag", "")):
        if key in record:
            try:
                if not check_ref(record[key]).startswith(prefix):
                    problems.append(f"invalid {key}")
            except RuntimeError:
                problems.append(f"invalid {key}")
    if not isinstance(record.get("default_baseline"), str) or not SHA.fullmatch(str(record.get("default_baseline"))):
        problems.append("default_baseline must be a full SHA")
    adjustment = record.get("adjustment_inputs")
    if not isinstance(adjustment, dict):
        problems.append("adjustment_inputs must be an object")
    packages = record.get("packages")
    if not isinstance(packages, list):
        problems.append("packages must be a list")
    else:
        for index, package in enumerate(packages):
            if not isinstance(package, dict):
                problems.append(f"packages[{index}] must be an object")
                continue
            for key in ("name", "sha256", "location"):
                if not isinstance(package.get(key), str) or not package[key].strip():
                    problems.append(f"packages[{index}] missing {key}")
            if not re.fullmatch("[0-9a-f]{64}", str(package.get("sha256", ""))):
                problems.append(f"packages[{index}] invalid sha256")
    destinations = record.get("destinations")
    if not isinstance(destinations, list):
        problems.append("destinations must be a list")
    else:
        for index, destination in enumerate(destinations):
            if not isinstance(destination, dict):
                problems.append(f"destinations[{index}] must be an object")
                continue
            if not isinstance(destination.get("name"), str) or not destination["name"].strip():
                problems.append(f"destinations[{index}] missing name")
            if not isinstance(destination.get("status"), str) or destination["status"] not in {"success", "failed", "pending", "uncertain", "not-attempted"}:
                problems.append(f"destinations[{index}] has invalid status")
            if "receipt" in destination and (not isinstance(destination["receipt"], str) or not destination["receipt"].strip()):
                problems.append(f"destinations[{index}] invalid receipt")
            if destination.get("status") in ("uncertain", "success") and not destination.get("receipt"):
                problems.append(f"destinations[{index}] {destination['status']} without receipt or reconciliation key")
    objects = record.get("recoverable_objects")
    if not isinstance(objects, list) or not objects or any(not isinstance(o, str) or not o.strip() for o in objects):
        problems.append("recoverable_objects must list retained candidate objects")
    return problems


def recover_candidate(record: dict[str, Any], repository: str, version: str, bundle: Path,
                      packages: Path, *, cwd: str | Path | None = None) -> dict[str, Any]:
    """Restore only a local hidden ref from a trusted checkpoint and explicit local bundle."""
    errors = validate_record(record)
    if errors:
        raise RuntimeError(", ".join(errors))
    if (record["repository"], record["version"]) != (repository, require_numeric_version(version)):
        raise RuntimeError("checkpoint belongs to a different repository or version")
    ref = record.get("candidate_ref")
    if not ref or not bundle.is_file() or bundle.is_symlink():
        raise RuntimeError("provide a recorded hidden ref and a local Git bundle")
    sha = record["candidate_sha"]
    if any(d["status"] in {"uncertain", "pending"} for d in record["destinations"]):
        raise RuntimeError("reconcile interrupted deliveries before recovery")
    names = set()
    for package in record["packages"]:
        name = package["name"]
        if (name.casefold() in names or "/" in name or "\\" in name or ":" in name
                or name in (".", "..") or Path(name).name != name):
            raise RuntimeError("invalid or duplicate recovery package name")
        names.add(name.casefold())
        artifact = packages / name
        if artifact.is_symlink() or not artifact.is_file() or artifact.resolve().parent != packages.resolve():
            raise RuntimeError("missing or indirect recovery package")
        digest = hashlib.sha256()
        with artifact.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        if digest.hexdigest() != package["sha256"]:
            raise RuntimeError("recovery package hash mismatch")
    path = str(bundle.resolve())
    git_text(["bundle", "verify", path], cwd=cwd)
    if git_text(["bundle", "list-heads", path, ref], cwd=cwd) != f"{sha} {ref}":
        raise RuntimeError("bundle does not retain the recorded candidate")
    current = git_text(["for-each-ref", "--format=%(objectname) %(refname)", ref], cwd=cwd)
    if current and current != f"{sha} {ref}":
        raise RuntimeError("local candidate drifted")
    # Import objects only. A conditional creation cannot replace an existing ref.
    git_text(["bundle", "unbundle", path], cwd=cwd)
    if git_text(["cat-file", "-t", sha], cwd=cwd) != "commit" or not git_ok(
            ["merge-base", "--is-ancestor", record["default_baseline"], sha], cwd=cwd):
        raise RuntimeError("invalid recovered history")
    if not current:
        git_text(["update-ref", "--no-deref", ref, sha, "0" * 40], cwd=cwd)
    return {"candidate_sha": sha, "local_ref": ref,
            "skip_destinations": [d["name"] for d in record["destinations"] if d["status"] == "success"]}


def _first_parent_chain(tip: str, cwd: str | Path | None = None) -> list[str]:
    output = git_text(["rev-list", "--first-parent", tip], cwd=cwd)
    return [line for line in output.splitlines() if line]


def _parents(commit: str, cwd: str | Path | None = None) -> list[str]:
    output = git_text(["rev-list", "--parents", "-n", "1", commit], cwd=cwd)
    parts = output.split()
    return parts[1:]


def _tree(commit: str, cwd: str | Path | None = None) -> str:
    return git_text(["rev-parse", f"{commit}^{{tree}}"], cwd=cwd)


def verify_finalization(
    remote: str,
    default_branch: str,
    tag: str | None,
    candidate_sha: str,
    baseline_sha: str,
    *,
    cwd: str | Path | None = None,
) -> dict[str, Any]:
    """Freshly verify tag identity, ancestry, and a legal final default merge."""
    if not remote or remote.startswith("-"):
        raise RuntimeError("invalid Git remote")
    check_ref(default_branch)
    if tag is not None:
        check_ref(tag)
    if not SHA.fullmatch(candidate_sha):
        raise RuntimeError("candidate SHA must be a full 40-character SHA")
    if not baseline_sha or not SHA.fullmatch(baseline_sha):
        raise RuntimeError("baseline SHA must be a full 40-character SHA")
    if git_text(["rev-parse", "--is-shallow-repository"], cwd=cwd) != "false":
        raise RuntimeError("shallow repository cannot verify remote history")
    if git_bytes(["fetch", "--no-prune", "--no-tags", "--refmap=", remote, f"refs/heads/{default_branch}"], cwd=cwd).returncode:
        raise RuntimeError("failed to fetch remote default branch")
    default_sha = git_text(["rev-parse", "--verify", "FETCH_HEAD^{commit}"], cwd=cwd)
    tag_sha = None
    if tag is not None:
        if git_bytes(["fetch", "--no-prune", "--no-tags", "--refmap=", remote, f"refs/tags/{tag}"], cwd=cwd).returncode:
            raise RuntimeError("failed to fetch remote tag")
        tag_sha = git_text(["rev-parse", "--verify", "FETCH_HEAD^{commit}"], cwd=cwd)
        if tag_sha != candidate_sha:
            raise RuntimeError("remote tag does not peel to the recorded candidate SHA")
    if not git_ok(["merge-base", "--is-ancestor", baseline_sha, candidate_sha], cwd=cwd):
        raise RuntimeError("candidate does not descend from the recorded baseline")
    if not git_ok(["merge-base", "--is-ancestor", candidate_sha, default_sha], cwd=cwd):
        raise RuntimeError("candidate is not an ancestor of the fetched default branch")

    chain = _first_parent_chain(default_sha, cwd=cwd)
    if candidate_sha in chain:
        return {
            "verified": True,
            "mode": "fast-forward-or-descendant",
            "candidate": candidate_sha,
            "tag": tag_sha,
            "default": default_sha,
            "baseline": baseline_sha,
        }

    legal_merge = None
    for commit in chain:
        parents = _parents(commit, cwd=cwd)
        if len(parents) == 2 and candidate_sha in parents:
            other = parents[0] if parents[1] == candidate_sha else parents[1]
            if baseline_sha and not (
                other == baseline_sha or git_ok(["merge-base", "--is-ancestor", baseline_sha, other], cwd=cwd)
            ):
                raise RuntimeError("merge parent does not descend from the recorded default baseline")
            merge_tree = git_bytes(["merge-tree", "--write-tree", candidate_sha, other], cwd=cwd)
            if merge_tree.returncode:
                raise RuntimeError("candidate and default parent do not merge cleanly")
            expected_tree = merge_tree.stdout.decode().splitlines()[0].strip()
            if _tree(commit, cwd=cwd) != expected_tree:
                raise RuntimeError("merge commit tree contains unrecorded edits beyond the clean merge")
            legal_merge = {"commit": commit, "other_parent": other}
            break
        if len(parents) > 2 and candidate_sha in parents:
            raise RuntimeError("octopus merge cannot be verified as a preserving finalization")
    if legal_merge is None:
        raise RuntimeError("default branch does not contain a legal merge or fast-forward of the candidate")
    return {
        "verified": True,
        "mode": "merge-commit",
        "candidate": candidate_sha,
        "tag": tag_sha,
        "default": default_sha,
        "baseline": baseline_sha,
        **legal_merge,
    }


def cleanup_branches(
    remote: str,
    *,
    expected_refs: dict[str, str],
    publication_ref: str,
    publication_sha: str,
    candidate_ref: str,
    candidate_sha: str,
    finalization_ref: str | None = None,
    finalization_sha: str | None = None,
    integration_ref: str | None = None,
    version: str,
    attempt: str,
    default_branch: str,
    baseline_sha: str,
    config: dict[str, Any],
    source_only: bool = False,
    cwd: str | Path | None = None,
) -> dict[str, Any]:
    """Delete only verified branches atomically with compare-and-swap leases.

    Visible publication branches are never deleted. A missing ref is treated as
    already deleted so a retry can complete. Any SHA drift fails the whole batch.
    """
    require_numeric_version(version)
    branches = config.get("branches", {})
    release = config.get("source_release", {})
    if config.get("repository", {}).get("default_branch") != default_branch:
        raise RuntimeError("configured default must match the verified branch")
    if not isinstance(branches, dict) or not isinstance(release, dict):
        raise RuntimeError("invalid cleanup configuration")
    if branches.get("delete_candidate_after_verified_finalization") is not True:
        raise RuntimeError("candidate deletion disabled")
    if not remote or remote.startswith("-") or not re.fullmatch(r"[A-Za-z0-9._-]+", remote):
        raise RuntimeError("cleanup requires a named Git remote")
    check_ref(default_branch)
    names = train_refs(branches, version)
    expected_candidate = hidden_candidate_ref(
        branches.get("release_candidate_template", "refs/release-candidates/{version}/{attempt}"), version, attempt)
    if publication_ref != names["publish"] or candidate_ref != expected_candidate:
        raise RuntimeError("publication or candidate does not match train")
    if f"refs/heads/{default_branch}".casefold() in {ref.casefold() for ref in names.values()}:
        raise RuntimeError("train branch overlaps default")
    if set(expected_refs) != ({integration_ref} if integration_ref else set()):
        raise RuntimeError("only the recorded integration branch may be scheduled")
    if integration_ref and (integration_ref != names["integration"] or
                            release.get("delete_integration_after_default_merge") is not True):
        raise RuntimeError("integration branch does not match train or deletion disabled")
    if (finalization_ref is None) != (finalization_sha is None):
        raise RuntimeError("finalization ref and SHA must be supplied together")
    refs_to_check = {**expected_refs, candidate_ref: candidate_sha}
    if finalization_ref is not None:
        if (finalization_ref != names["finalization"] or finalization_sha != candidate_sha
                or release.get("delete_finalization_after_verified_merge") is not True):
            raise RuntimeError("finalization deletion requires the exact candidate tip and enabled policy")
        refs_to_check[finalization_ref] = finalization_sha
    if any(not isinstance(value, str) or not SHA.fullmatch(value)
           for value in [publication_sha, baseline_sha, *refs_to_check.values()]):
        raise RuntimeError("all recorded SHAs must be full commit IDs")
    prefix = branches.get("tag_prefix", "v")
    if not isinstance(prefix, str):
        raise RuntimeError("invalid tag prefix")
    tag = check_ref(prefix + version)
    # Push uses fetch mappings to update local refs even with explicit
    # remote refspecs. Keep side effects within the tracking namespace.
    specs = git_bytes(["config", "--get-all", f"remote.{remote}.fetch"], cwd=cwd)
    mirror = git_bytes(["config", "--type=bool", "--get", f"remote.{remote}.mirror"], cwd=cwd)
    if (mirror.returncode not in (0, 1) or mirror.stdout.strip() == b"true"
            or specs.returncode not in (0, 1)
            or any(line.removeprefix(b"+") != f"refs/heads/*:refs/remotes/{remote}/*".encode()
                   for line in specs.stdout.splitlines())):
        raise RuntimeError("cleanup requires ordinary remote tracking and no mirror")
    for ref in refs_to_check:
        if ref.startswith("refs/heads/"):
            tracking = f"refs/remotes/{remote}/" + ref.removeprefix("refs/heads/")
            if git_bytes(["symbolic-ref", "-q", tracking], cwd=cwd).returncode != 1:
                raise RuntimeError("refusing symbolic tracking ref")
    fetch_url = git_text(["remote", "get-url", "--all", remote], cwd=cwd)
    if not fetch_url or "\n" in fetch_url or fetch_url != git_text(["remote", "get-url", "--push", "--all", remote], cwd=cwd):
        raise RuntimeError("cleanup requires one identical fetch and push URL")
    default_ref = f"refs/heads/{default_branch}"
    def current_refs():
        lines = git_text(["ls-remote", "--symref", remote, "HEAD", default_ref, f"refs/tags/{tag}",
                          publication_ref, *refs_to_check.keys()], cwd=cwd).splitlines()
        if f"ref: {default_ref}\tHEAD" not in lines:
            raise RuntimeError("wrong or unverifiable remote default branch")
        return lines
    snapshot = current_refs()
    remote_refs = "\n".join(snapshot)
    present: dict[str, str] = {}
    for line in remote_refs.splitlines():
        sha, _, ref = line.partition("\t")
        if ref:
            present[ref] = sha
    if publication_ref not in present or present[publication_ref] != publication_sha:
        raise RuntimeError("publication branch is missing or drifted from its recorded SHA")
    if source_only and f"refs/tags/{tag}" in present:
        raise RuntimeError("source-only cleanup cannot skip an existing tag")
    evidence = verify_finalization(remote, default_branch, None if source_only else tag,
                                   candidate_sha, baseline_sha, cwd=cwd)
    if evidence["default"] != present.get(default_ref):
        raise RuntimeError("default branch drifted")
    # Fetch the objects needed for ancestry checks without creating or moving
    # local branches; FETCH_HEAD is overwritten by each explicit fetch.
    for ref in (publication_ref, integration_ref, candidate_ref, finalization_ref):
        if ref and ref in present:
            if git_bytes(["fetch", "--no-prune", "--no-tags", "--refmap=", remote, ref], cwd=cwd).returncode:
                raise RuntimeError(f"failed to fetch {ref} for cleanup verification")
    if present.get(candidate_ref) not in (None, candidate_sha):
        raise RuntimeError("hidden candidate ref drifted from its recorded SHA")
    if finalization_ref and present.get(finalization_ref) not in (None, finalization_sha):
        raise RuntimeError("finalization branch drifted from its recorded SHA")

    to_delete: list[tuple[str, str]] = []
    skipped: list[str] = []
    for ref, expected in refs_to_check.items():
        if ref in {publication_ref}:
            continue
        current = present.get(ref)
        if current is None:
            skipped.append(ref)
            continue
        if current != expected:
            raise RuntimeError(f"{ref} drifted: expected {expected}, found {current}")
        if ref == integration_ref and integration_ref:
            if not git_ok(["merge-base", "--is-ancestor", expected, publication_sha], cwd=cwd):
                raise RuntimeError("integration branch has commits not contained in the publication")
        to_delete.append((ref, current))

    if current_refs() != snapshot:
        raise RuntimeError("remote refs changed during verification")
    if not to_delete:
        return {"deleted": [], "already_deleted": skipped, "publication": publication_ref}
    args = ["push", "--atomic", "--porcelain", "--no-follow-tags", "--recurse-submodules=no"]
    for ref, expected in to_delete:
        args.append(f"--force-with-lease={ref}:{expected}")
    args.append(remote)
    args.extend(f":{ref}" for ref, _ in to_delete)
    result = git_bytes(args, cwd=cwd)
    if result.returncode:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"atomic cleanup failed; reconcile remote refs before retry: {detail}")
    return {
        "deleted": [ref for ref, _ in to_delete],
        "already_deleted": skipped,
        "publication": publication_ref,
    }


def evaluate_doctor(probe: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a read-only preflight probe and return machine-readable checks."""
    checks: list[dict[str, str]] = []

    def add(check_id: str, status: str, message: str, action: str = "") -> None:
        checks.append({"id": check_id, "status": status, "message": message, "action": action})

    if not isinstance(probe, dict):
        raise RuntimeError("probe must be a JSON object")
    for name in ("default_merge_methods", "required_checks", "finalization_checks", "hidden_candidate_refs"):
        values = probe.get(name, [])
        if not isinstance(values, list) or not all(isinstance(item, str) and item.strip() for item in values):
            raise RuntimeError(f"invalid probe field: {name}")
    if (not isinstance(probe.get("jobs", {}), dict) or not isinstance(probe.get("release_events", {}), dict)
            or not isinstance(probe.get("pull_requests", []), list)
            or not all(isinstance(pr, dict) for pr in probe.get("pull_requests", []))):
        raise RuntimeError("invalid probe job, event or PR evidence")
    for key in ("rulesets_status", "protection_status", "default_merge_methods", "jobs", "required_checks",
                "release_events", "hidden_candidate_refs", "pull_requests", "identity"):
        if key not in probe:
            add(key, "blocked", "Missing probe evidence", f"Collect {key} and rerun doctor")
    for key in ("rulesets_status", "protection_status"):
        if key in probe and probe[key] != 200 and probe[key] != 403:
            add(key, "blocked", "Platform lookup failed", "Verify API access before writes")
    if probe.get("identity") not in ("github-actions", "github-app"):
        add("identity", "blocked", "Unknown workflow identity", "Declare github-app or github-actions")
    if probe.get("git") is not True:
        add("git", "blocked", "git is unavailable", "Install Git and retry")
    if probe.get("gh") is not True:
        add("gh", "blocked", "gh CLI is unavailable", "Install GitHub CLI and retry")
    if probe.get("authenticated") is not True:
        add("auth", "blocked", "GitHub authentication is unavailable", "Authenticate gh")
    if probe.get("rulesets_status") == 403 or probe.get("protection_status") == 403:
        add(
            "platform_capabilities",
            "blocked",
            "Rulesets or branch protection API is unavailable on this plan (403)",
            "Upgrade the repository plan, make it public, or explicitly enter self-check mode",
        )
    identity = probe.get("identity", "github-app")
    if identity == "github-app":
        if probe.get("app_permissions_ok") is not True:
            add(
                "app_permissions",
                "blocked",
                "GitHub App lacks Contents/Pull requests/Actions write or Checks/Administration read",
                "Grant the minimum permissions and use steps.app.outputs.app-slug",
            )
        if probe.get("app_triggers_workflows") is not True:
            add("app_events", "blocked", "GitHub App token is not proven to retrigger workflows", "Verify the App token")
    else:
        add(
            "github_token_events",
            "warning",
            "GITHUB_TOKEN pushes do not trigger ordinary workflows; only the current run can complete writes",
            "Call workflow_dispatch explicitly for the next stage and record the handoff",
        )

    if not set(probe.get("default_merge_methods") or []) & {"merge-commit", "fast-forward"}:
        add("default_merge_method", "blocked", "default branch only permits rewriting merges", "Enable merge commit or fast-forward")
    required = probe.get("required_checks") or []
    jobs = probe.get("jobs") or {}
    for check_name in set(required + (probe.get("finalization_checks") or [])):
        job = jobs.get(check_name)
        if job is None:
            add(f"required_check:{check_name}", "blocked", "required check has no matching workflow job", "Align check name and job name")
        elif not isinstance(job, dict) or job.get("skipped") is not False:
            add(f"required_check:{check_name}", "blocked", "required check can be skipped by its condition", "Ensure the job runs on its protected stages")
    finalization_checks = probe.get("finalization_checks") or []
    if not finalization_checks:
        add("finalization_checks", "blocked", "finalization pattern has no required checks", "Add code checks for the finalization branch")
    if probe.get("permission_issue"):
        add("workflow_permissions", "blocked", str(probe["permission_issue"]), "Grant the permission the called workflow needs")
    for stage, enabled in (probe.get("release_events") or {}).items():
        if enabled:
            add(f"event_scope:{stage}", "blocked", "ordinary PR/push/test events can enter release stages", "Restrict release workflows to authorized events")
    hidden = probe.get("hidden_candidate_refs") or []
    for pr in probe.get("pull_requests") or []:
        head = str(pr.get("headRefName") or pr.get("head", {}).get("ref") or "").removeprefix("refs/heads/")
        base = str(pr.get("baseRefName") or pr.get("base", {}).get("ref") or "").removeprefix("refs/heads/")
        for ref in hidden:
            short = str(ref).removeprefix("refs/heads/")
            if head == short or base == short:
                add("hidden_candidate_pr", "blocked", f"hidden candidate appears on PR #{pr.get('number', '?')}", "Close the PR or move the candidate to refs/release-candidates/")
    if probe.get("signing_credentials_in_repository_secrets"):
        add("signing_environment", "warning", "signing credentials are stored as repository secrets", "Move them to a protected environment limited to release branches")

    blocked = [item for item in checks if item["status"] == "blocked"]
    return {"ok": not blocked, "checks": checks, "blockers": len(blocked)}


def collect_probe(repo: str, config_path: str | None, default_branch: str | None) -> dict[str, Any]:
    """Collect a best-effort read-only probe from local tools and GitHub APIs."""
    probe: dict[str, Any] = {
        "git": bool(shutil.which("git")) and subprocess.run(["git", "--version"], capture_output=True).returncode == 0,
        "gh": bool(shutil.which("gh")) and subprocess.run(["gh", "--version"], capture_output=True).returncode == 0,
        "authenticated": False,
        "identity": "github-app",
        # Local/API discovery cannot infer workflow triggers, job conditions
        # or effective permissions. Missing evidence blocks instead of passing.
    }
    if config_path:
        config = load_config(config_path)
        enforcement = config.get("enforcement", {}) if isinstance(config.get("enforcement"), dict) else {}
        probe["identity"] = enforcement.get("identity", "github-app")
        gates = config.get("code_gates", {}) if isinstance(config.get("code_gates"), dict) else {}
        probe["required_checks"] = gates.get("required_checks", []) or []
    if not probe["gh"]:
        return probe
    auth = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
    probe["authenticated"] = auth.returncode == 0
    if not repo or not probe["authenticated"]:
        return probe
    if not default_branch:
        result = subprocess.run(
            ["gh", "repo", "view", repo, "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name"],
            capture_output=True, text=True,
        )
        if result.returncode or not result.stdout.strip():
            return probe
        default_branch = result.stdout.strip()
    for key, endpoint in (
        ("rulesets_status", f"repos/{repo}/rulesets"),
        ("protection_status", f"repos/{repo}/branches/{default_branch}/protection"),
    ):
        result = subprocess.run(["gh", "api", endpoint], capture_output=True, text=True)
        probe[key] = 200 if result.returncode == 0 else (403 if "403" in result.stderr or "Upgrade" in result.stderr else 500)
    result = subprocess.run(["gh", "api", "--paginate", "--slurp", f"repos/{repo}/pulls?state=open&per_page=100"], capture_output=True, text=True)
    if result.returncode == 0:
        try:
            probe["pull_requests"] = [pr for page in json.loads(result.stdout) for pr in page]
        except json.JSONDecodeError:
            pass
    return probe


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    verify = subparsers.add_parser("verify-finalization", help="Read-only tag/ancestry/merge verification")
    verify.add_argument("--remote", default="origin")
    verify.add_argument("--default", required=True)
    verify.add_argument("--tag", required=True)
    verify.add_argument("--candidate", required=True)
    verify.add_argument("--baseline", required=True)

    cleanup = subparsers.add_parser("cleanup", help="Atomic compare-and-swap branch cleanup")
    cleanup.add_argument("--remote", default="origin")
    cleanup.add_argument("--default", required=True)
    cleanup.add_argument("--baseline", required=True)
    cleanup.add_argument("--version", required=True)
    cleanup.add_argument("--attempt", required=True)
    cleanup.add_argument("--config", required=True)
    cleanup.add_argument("--source-only", action="store_true")
    cleanup.add_argument("--branch", action="append", default=[], help="refs/heads/name=sha to delete")
    cleanup.add_argument("--publication-ref", required=True)
    cleanup.add_argument("--publication-sha", required=True)
    cleanup.add_argument("--candidate-ref", required=True)
    cleanup.add_argument("--candidate-sha", required=True)
    cleanup.add_argument("--integration-ref")
    cleanup.add_argument("--finalization-ref")
    cleanup.add_argument("--finalization-sha")

    record = subparsers.add_parser("validate-record", help="Validate a durable attempt record")
    record.add_argument("--file", required=True)

    recover = subparsers.add_parser("recover-local", help="Restore a local candidate, never push or publish")
    for option in ("file", "repo", "version", "bundle", "packages"):
        recover.add_argument("--" + option, required=True)

    doctor = subparsers.add_parser("doctor", help="Read-only preflight checks")
    doctor.add_argument("--repo")
    doctor.add_argument("--config")
    doctor.add_argument("--default")
    doctor.add_argument("--probe", help="Read a JSON probe fixture instead of querying GitHub")

    candidate = subparsers.add_parser("candidate-ref", help="Resolve a hidden candidate ref outside refs/heads")
    candidate.add_argument("--template", required=True)
    candidate.add_argument("--version", required=True)
    candidate.add_argument("--attempt", required=True)

    args = parser.parse_args()
    try:
        if args.command == "verify-finalization":
            print(json.dumps(verify_finalization(args.remote, args.default, args.tag, args.candidate, args.baseline), indent=2))
            return 0
        if args.command == "cleanup":
            settings = load_config(args.config)
            if ("delete_candidate_after_verified_finalization" not in settings.get("branches", {})
                    or settings.get("repository", {}).get("default_branch") != args.default):
                raise RuntimeError("require the configured default and explicit candidate deletion policy")
            expected: dict[str, str] = {}
            for item in args.branch:
                ref, separator, sha = item.partition("=")
                if not separator or ref in expected or not ref.startswith("refs/heads/"):
                    raise RuntimeError(f"invalid --branch value: {item!r}")
                expected[ref] = sha
            result = cleanup_branches(
                args.remote,
                expected_refs=expected,
                publication_ref=args.publication_ref,
                publication_sha=args.publication_sha,
                candidate_ref=args.candidate_ref,
                candidate_sha=args.candidate_sha,
                finalization_ref=args.finalization_ref,
                finalization_sha=args.finalization_sha,
                integration_ref=args.integration_ref, default_branch=args.default,
                version=args.version, attempt=args.attempt, baseline_sha=args.baseline,
                config=settings, source_only=args.source_only,
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "recover-local":
            record = json.loads(Path(args.file).read_text(encoding="utf-8"))
            print(json.dumps(recover_candidate(record, args.repo, args.version, Path(args.bundle), Path(args.packages))))
            return 0
        if args.command == "validate-record":
            payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
            problems = validate_record(payload)
            print(json.dumps({"valid": not problems, "problems": problems}, indent=2))
            return 0 if not problems else 2
        if args.command == "doctor":
            if args.probe:
                probe = json.loads(Path(args.probe).read_text(encoding="utf-8"))
            else:
                probe = collect_probe(args.repo or "", args.config, args.default)
            result = evaluate_doctor(probe)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["ok"] else 2
        if args.command == "candidate-ref":
            require_numeric_version(args.version)
            print(hidden_candidate_ref(args.template, args.version, args.attempt))
            return 0
    except (RuntimeError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
