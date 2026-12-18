#!/usr/bin/env python3
"""Read-only GitHub branch/PR inventory for source version trains.

The inventory and selection helpers accept repository branch templates and
requirement prefixes from CLI flags or from `.release/code-release-train.yml`.
They never mutate GitHub state: branches, PRs, tags, versions, and releases are
only read.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

# A supported version is major.minor.patch, such as 5.1.3. Each component is a
# canonical integer: 0 or a decimal without leading zeroes, so 1.01.0 is rejected.
VERSION_IDENTIFIER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
DEFAULT_INTEGRATION_TEMPLATE = "dev_{version}"
DEFAULT_PUBLISH_TEMPLATE = "publish_{version}"
DEFAULT_FINALIZATION_TEMPLATE = "finalize_{version}"
DEFAULT_REQUIREMENT_PREFIXES = ("feature/", "bugfix/")
DEFAULT_CANDIDATE_REF_PREFIX = "refs/release-candidates/"
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")

# States emitted by inventory must exist in the source-version-train contract.
CONTRACT_STATES = frozenset(
    {
        "development",
        "misrouted",
        "pending",
        "blocked",
        "ready",
        "integrated",
        "publish-source",
        "release-candidate",
        "packaged",
        "published",
        "tagged-pending-merge",
        "source-only",
        "tagged-source",
    }
)


def run(*args: str) -> str:
    result = subprocess.run(args, text=True, capture_output=True)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"{' '.join(args)} failed: {detail}")
    return result.stdout


def gh_json(*args: str) -> Any:
    return json.loads(run("gh", *args))


def resolve_repo(explicit: str | None) -> str:
    if explicit:
        return explicit
    return run("gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()


def check_ref(name: str) -> str:
    """Check full branch/tag names, including each path component."""
    if (not isinstance(name, str) or name.startswith("-") or name.endswith(".")
            or any(token in name for token in ("..", "@{"))
            or any(ord(c) <= 32 or ord(c) == 127 or c in "~^:?*[\\" for c in name)
            or any(not part or part.startswith(".") or part.endswith(".lock") for part in name.split("/"))):
        raise RuntimeError(f"invalid Git ref name: {name!r}")
    return name


def validate_template(template: str, label: str = "template") -> str:
    """Accept only a template whose sole placeholder is `{version}`."""
    if not isinstance(template, str) or not template:
        raise RuntimeError(f"{label} must be a non-empty string")
    tokens = PLACEHOLDER.findall(template)
    if tokens != ["version"]:
        raise RuntimeError(f"{label} may only use the {{version}} placeholder; got {template!r}")
    if template.count("{") != 1 or template.count("}") != 1:
        raise RuntimeError(f"{label} has an invalid placeholder; got {template!r}")
    check_ref(template.replace("{version}", "1.0.0"))
    return template


def render_template(template: str, version: str, label: str = "template") -> str:
    validate_template(template, label)
    require_numeric_version(version)
    return check_ref(template.replace("{version}", version))


def template_matches(template: str, target: str, label: str = "template") -> bool:
    validate_template(template, label)
    prefix, suffix = template.split("{version}", 1)
    pattern = (
        "^"
        + re.escape(prefix)
        + r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
        + re.escape(suffix)
        + "$"
    )
    return re.fullmatch(pattern, target) is not None


def parse_requirement_prefixes(value: str | Sequence[str] | None) -> tuple[str, ...]:
    if value is None:
        return DEFAULT_REQUIREMENT_PREFIXES
    if isinstance(value, str):
        raw = [item.strip() for item in value.split(",")]
    else:
        if not isinstance(value, (list, tuple)) or not all(isinstance(item, str) and item.strip() for item in value):
            raise RuntimeError("expected a list of nonempty strings")
        raw = [item.strip() for item in value]
    prefixes = tuple(item for item in raw if item)
    if not prefixes:
        raise RuntimeError("requirement prefixes must not be empty")
    for prefix in prefixes:
        check_ref(prefix + "example")
        if any(character in prefix for character in " \t\r\n~^:?*[\\") or ".." in prefix:
            raise RuntimeError(f"invalid requirement prefix: {prefix!r}")
        if prefix.startswith("/") or prefix.startswith("-"):
            raise RuntimeError(f"invalid requirement prefix: {prefix!r}")
    return prefixes


def parse_required_checks(value: str | Sequence[str] | None) -> tuple[str, ...] | None:
    if value is None:
        return None
    if isinstance(value, str):
        raw = [item.strip() for item in value.split(",")]
    else:
        if not isinstance(value, (list, tuple)) or not all(isinstance(item, str) and item.strip() for item in value):
            raise RuntimeError("expected a list of nonempty strings")
        raw = [item.strip() for item in value]
    checks = tuple(item for item in raw if item)
    return checks or None


def load_config(path: str | Path) -> dict[str, Any]:
    """Read the small YAML subset used by code-release-train.yml.

    Supports nested mappings, inline lists `[a, b]`, scalar values, and comments.
    It intentionally avoids a PyYAML dependency so the Skill stays portable.
    """
    config: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, config)]
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        line = raw_line.split(" #", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        key, separator, raw_value = line.strip().partition(":")
        if not separator or not re.fullmatch(r"[a-zA-Z0-9_-]+", key) or "\t" in line:
            raise RuntimeError(f"unsupported configuration line: {line!r}")
        key = key.strip()
        value = raw_value.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        if indent != (0 if len(stack) == 1 else stack[-1][0] + 2):
            raise RuntimeError(f"unsupported indentation for {key}")
        parent = stack[-1][1]
        if key in parent:
            raise RuntimeError(f"duplicate configuration key: {key}")
        if value.startswith(("[", "{", "'", '"')) and not value.endswith({"[": "]", "{": "}", "'": "'", '"': '"'}[value[0]]):
            raise RuntimeError(f"unterminated value for {key}")
        if not value:
            child: dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
            continue
        if value.startswith("[") and value.endswith("]"):
            items = [item.strip().strip("\"'") for item in value[1:-1].split(",")]
            parent[key] = [item for item in items if item]
        elif value.lower() in {"true", "false"}:
            parent[key] = value.lower() == "true"
        elif re.fullmatch(r"-?[0-9]+", value):
            parent[key] = int(value)
        elif value.startswith("\"") and value.endswith("\""):
            parent[key] = value[1:-1]
        elif value.startswith("'") and value.endswith("'"):
            parent[key] = value[1:-1]
        else:
            parent[key] = value
    for name in ("repository", "branches", "code_gates", "source_release", "enforcement"):
        if not isinstance(config.get(name, {}), dict):
            raise RuntimeError(f"{name} must be a mapping")
    return config


def config_branch_options(config: dict[str, Any]) -> dict[str, Any]:
    branches = config.get("branches", {}) if isinstance(config.get("branches"), dict) else {}
    gates = config.get("code_gates", {}) if isinstance(config.get("code_gates"), dict) else {}
    options: dict[str, Any] = {}
    if "requirement_prefixes" in branches:
        options["requirement_prefixes"] = parse_requirement_prefixes(branches["requirement_prefixes"])
    if "integration_template" in branches:
        options["integration_template"] = validate_template(
            str(branches["integration_template"]), "integration_template"
        )
    if "publish_template" in branches:
        options["publish_template"] = validate_template(str(branches["publish_template"]), "publish_template")
    if "finalization_template" in branches:
        options["finalization_template"] = validate_template(
            str(branches["finalization_template"]), "finalization_template"
        )
    if "required_checks" in gates:
        options["required_checks"] = parse_required_checks(gates["required_checks"])
    return options


def resolve_options(args: argparse.Namespace) -> dict[str, Any]:
    options: dict[str, Any] = {
        "requirement_prefixes": DEFAULT_REQUIREMENT_PREFIXES,
        "integration_template": DEFAULT_INTEGRATION_TEMPLATE,
        "publish_template": DEFAULT_PUBLISH_TEMPLATE,
        "finalization_template": DEFAULT_FINALIZATION_TEMPLATE,
        "required_checks": None,
    }
    config_path = getattr(args, "config", None)
    if config_path:
        options.update(config_branch_options(load_config(config_path)))
    if getattr(args, "requirement_prefixes", None) is not None:
        options["requirement_prefixes"] = parse_requirement_prefixes(args.requirement_prefixes)
    if getattr(args, "integration_template", None) is not None:
        options["integration_template"] = validate_template(
            args.integration_template, "integration_template"
        )
    if getattr(args, "publish_template", None) is not None:
        options["publish_template"] = validate_template(args.publish_template, "publish_template")
    if getattr(args, "finalization_template", None) is not None:
        options["finalization_template"] = validate_template(
            args.finalization_template, "finalization_template"
        )
    if getattr(args, "required_checks", None) is not None:
        options["required_checks"] = parse_required_checks(args.required_checks)
    if len({options[key] for key in ("publish_template", "integration_template", "finalization_template")}) != 3:
        raise RuntimeError("train branch templates must be distinct")
    if getattr(args, "version", None):
        train_refs(options, args.version)
    return options


def train_refs(branches: dict[str, Any], version: str) -> dict[str, str]:
    options = config_branch_options({"branches": branches})
    refs = {name: "refs/heads/" + render_template(options.get(name + "_template", default), version)
            for name, default in (("integration", DEFAULT_INTEGRATION_TEMPLATE),
                                  ("publish", DEFAULT_PUBLISH_TEMPLATE),
                                  ("finalization", DEFAULT_FINALIZATION_TEMPLATE))}
    if len({ref.casefold() for ref in refs.values()}) != len(refs):
        raise RuntimeError("train branches must be distinct")
    return refs


def list_branches(repo: str, requirement_prefixes: Sequence[str] = DEFAULT_REQUIREMENT_PREFIXES) -> list[str]:
    refs: list[str] = []
    for prefix in parse_requirement_prefixes(requirement_prefixes):
        output = run(
            "gh",
            "api",
            "--paginate",
            f"repos/{repo}/git/matching-refs/heads/{prefix}",
            "--jq",
            ".[].ref",
        )
        refs.extend(
            line.split("refs/heads/", 1)[1]
            for line in output.splitlines()
            if line.startswith("refs/heads/")
        )
    return sorted(set(refs))


def checks_state(
    checks: list[dict[str, Any]] | None, required_checks: Sequence[str] | None = None
) -> str:
    """Normalize CheckRun and StatusContext entries into one check state.

    Returns one of success, failed, pending, skipped, missing, no-checks.
    A skipped or cancelled check is never treated as success.
    """
    entries = list(checks or [])
    if required_checks:
        names = set(required_checks)
        present = {
            str(entry.get("name") or entry.get("context") or "")
            for entry in entries
        }
        if names - present:
            return "missing"
        entries = [
            entry
            for entry in entries
            if str(entry.get("name") or entry.get("context") or "") in names
        ]
    if not entries:
        return "no-checks"
    states: list[str] = []
    for check in entries:
        status = str(check.get("status") or "").upper()
        conclusion = str(check.get("conclusion") or "").upper()
        context_state = str(check.get("state") or "").upper()
        if context_state:
            if context_state in {"SUCCESS"}:
                states.append("success")
            elif context_state in {"FAILURE", "ERROR"}:
                states.append("failed")
            elif context_state in {"PENDING", "EXPECTED"}:
                states.append("pending")
            else:
                states.append("failed")
            continue
        if status and status != "COMPLETED":
            states.append("pending")
            continue
        if conclusion in {"SUCCESS"}:
            states.append("success")
        elif conclusion in {"SKIPPED", "NEUTRAL"}:
            states.append("skipped")
        elif conclusion in {"CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "STALE", "FAILURE"}:
            states.append("failed")
        else:
            states.append("pending")
    for state in ("failed", "pending", "skipped"):
        if state in states:
            return state
    return "success"


def find_pr(repo: str, branch: str) -> dict[str, Any] | None:
    fields = "number,title,state,isCrossRepository,isDraft,baseRefName,reviewDecision,statusCheckRollup,url"
    prs = gh_json("pr", "list", "--repo", repo, "--head", branch, "--state", "all", "--limit", "100", "--json", fields)
    prs = [pr for pr in prs if not pr["isCrossRepository"]]
    open_prs = [pr for pr in prs if pr.get("state") == "OPEN"]
    if len(open_prs) > 1:
        raise RuntimeError(f"ambiguous open PRs for {branch}")
    return open_prs[0] if open_prs else (prs[0] if prs else None)


@dataclass
class BranchStatus:
    branch: str
    state: str
    target: str
    review: str
    checks: str
    url: str


def inspect(
    repo: str,
    branch: str,
    integration_template: str = DEFAULT_INTEGRATION_TEMPLATE,
    version: str | None = None,
    required_checks: Sequence[str] | None = None,
) -> BranchStatus:
    pr = find_pr(repo, branch)
    if not pr:
        return BranchStatus(branch, "development", "-", "-", "-", "")
    if pr.get("state") not in {"OPEN", "MERGED"}:
        return BranchStatus(branch, "development", "-", "-", "-", "")
    review = str(pr.get("reviewDecision") or "PENDING").upper()
    checks = checks_state(pr.get("statusCheckRollup"), required_checks)
    target = str(pr.get("baseRefName", "-"))
    if version is not None:
        expected_target = render_template(integration_template, version, "integration_template")
        target_matches = target == expected_target
    else:
        target_matches = template_matches(integration_template, target, "integration_template")
    if not target_matches:
        return BranchStatus(branch, "misrouted", target, review, checks, str(pr.get("url", "")))
    if pr.get("state") == "MERGED":
        return BranchStatus(branch, "integrated", target, "-", "-", str(pr.get("url", "")))
    ready = not pr.get("isDraft") and review == "APPROVED" and checks == "success"
    if ready:
        state = "ready"
    elif checks in {"failed", "skipped", "missing"}:
        state = "blocked"
    else:
        state = "pending"
    return BranchStatus(branch, state, target, review, checks, str(pr.get("url", "")))


def inventory(args: argparse.Namespace) -> int:
    repo = resolve_repo(getattr(args, "repo", None))
    options = resolve_options(args)
    statuses = [
        inspect(
            repo,
            branch,
            integration_template=options["integration_template"],
            required_checks=options["required_checks"],
        )
        for branch in list_branches(repo, options["requirement_prefixes"])
    ]
    for status in statuses:
        if status.state not in CONTRACT_STATES:
            raise RuntimeError(f"inventory emitted state outside the contract: {status.state}")
    if getattr(args, "format", "table") == "json":
        print(json.dumps([status.__dict__ for status in statuses], ensure_ascii=False, indent=2))
        return 0
    print(f"Repository: {repo}")
    print("| Branch | State | PR target | Review | Checks |")
    print("| --- | --- | --- | --- | --- |")
    for item in statuses:
        branch = f"[{item.branch}]({item.url})" if item.url else item.branch
        print(f"| {branch} | {item.state} | {item.target} | {item.review} | {item.checks} |")
    return 0


def require_numeric_version(version: str) -> str:
    if not VERSION_IDENTIFIER.fullmatch(version or ""):
        raise RuntimeError(
            f"Version must be major.minor.patch such as 5.1.3; got {version!r}"
        )
    return version


def accept_version(args: argparse.Namespace) -> str:
    """Reject a non-numeric version before initialization, reuse, or tagging."""
    if not getattr(args, "version", None):
        raise RuntimeError(f"{args.command} requires --version")
    return require_numeric_version(args.version)


def initialize(args: argparse.Namespace) -> int:
    version = accept_version(args)
    options = resolve_options(args)
    print(
        json.dumps(
            {
                "action": "initialize",
                "version": version,
                "integration_branch": render_template(options["integration_template"], version),
                "publish_branch": render_template(options["publish_template"], version),
                "finalization_branch": render_template(options["finalization_template"], version),
            },
            ensure_ascii=False,
        )
    )
    return 0


def reuse(args: argparse.Namespace) -> int:
    version = accept_version(args)
    resolve_options(args)
    print(json.dumps({"action": "reuse", "version": version}, ensure_ascii=False))
    return 0


def tag(args: argparse.Namespace) -> int:
    version = accept_version(args)
    resolve_options(args)
    print(json.dumps({"action": "tag", "version": version, "tag": f"v{version}"}, ensure_ascii=False))
    return 0


def should_delete_hidden_candidate(
    *,
    tagged: bool,
    failed_before_tag: bool = False,
    verified_finalization: bool = False,
    delete_untagged_failed_candidate: bool = True,
    delete_candidate_after_verified_finalization: bool = True,
) -> bool:
    """Return whether the hidden candidate may be deleted.

    An existing tag always protects the candidate until verified finalization.
    No switch combination may delete a tagged candidate before that check passes.
    """
    if tagged:
        return bool(verified_finalization and delete_candidate_after_verified_finalization)
    return bool(failed_before_tag and delete_untagged_failed_candidate)


def hidden_candidate_ref(template: str, version: str, attempt: str | int) -> str:
    """Resolve a hidden candidate ref that cannot be used as a PR branch."""
    if not isinstance(template, str) or not template.startswith(DEFAULT_CANDIDATE_REF_PREFIX):
        raise RuntimeError(
            f"release_candidate_template must start with {DEFAULT_CANDIDATE_REF_PREFIX!r}; got {template!r}"
        )
    if PLACEHOLDER.findall(template) != ["version", "attempt"] or template.count("{") != 2 or template.count("}") != 2:
        raise RuntimeError(
            "release_candidate_template may only use {version} and {attempt}; got " + repr(template)
        )
    require_numeric_version(version)
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*", str(attempt)):
        raise RuntimeError("attempt must be a single nonempty ref component")
    rendered = template.replace("{version}", version).replace("{attempt}", str(attempt))
    if "{" in rendered or "}" in rendered:
        raise RuntimeError(f"release_candidate_template has unsupported placeholders: {template!r}")
    if not rendered.startswith(DEFAULT_CANDIDATE_REF_PREFIX):
        raise RuntimeError(f"hidden candidate ref must stay under {DEFAULT_CANDIDATE_REF_PREFIX!r}")
    return check_ref(rendered)


def hidden_candidate_in_pull_requests(
    candidate_refs: Iterable[str], pull_requests: Iterable[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Return PRs whose head or base matches a hidden candidate ref or branch name."""
    refs = {ref.removeprefix("refs/heads/") for ref in candidate_refs}
    conflicts: list[dict[str, Any]] = []
    for pr in pull_requests:
        head = str(pr.get("headRefName") or pr.get("head", {}).get("ref") or "").removeprefix("refs/heads/")
        base = str(pr.get("baseRefName") or pr.get("base", {}).get("ref") or "").removeprefix("refs/heads/")
        if head in refs or base in refs:
            conflicts.append(pr)
    return conflicts


def select(args: argparse.Namespace) -> int:
    if not args.version or not args.branches:
        raise RuntimeError("select requires --version and --branches")
    require_numeric_version(args.version)
    options = resolve_options(args)
    repo = resolve_repo(getattr(args, "repo", None))
    available = set(list_branches(repo, options["requirement_prefixes"]))
    requested = [branch.strip() for branch in args.branches.split(",") if branch.strip()]
    if not requested or len(requested) != len(set(requested)):
        raise RuntimeError("select requires distinct branches")
    missing = sorted(set(requested) - available)
    if missing:
        raise RuntimeError(f"Branches not found in {repo}: {', '.join(missing)}")
    statuses = [
        inspect(
            repo,
            branch,
            integration_template=options["integration_template"],
            version=args.version,
            required_checks=options["required_checks"],
        )
        for branch in requested
    ]
    expected_target = render_template(options["integration_template"], args.version, "integration_template")
    conflicting = [item.branch for item in statuses if item.target not in ("-", expected_target)]
    if conflicting:
        raise RuntimeError(
            f"Feature branches have PRs outside {expected_target}; close or retarget them first: {', '.join(conflicting)}"
        )
    if getattr(args, "require_ready", False):
        invalid = [
            item.branch
            for item in statuses
            if item.state != "ready" or item.target != expected_target
        ]
        if invalid:
            raise RuntimeError(f"Not ready for integration into {expected_target}: {', '.join(invalid)}")
    print(
        json.dumps(
            {"version": args.version, "target": expected_target, "branches": [item.__dict__ for item in statuses]},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def add_branch_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", help="Path to code-release-train.yml")
    parser.add_argument("--integration-template", help="Integration branch template; only {version} is allowed")
    parser.add_argument("--publish-template", help="Visible publication branch template")
    parser.add_argument("--finalization-template", help="Finalization branch template")
    parser.add_argument(
        "--requirement-prefixes",
        help="Comma-separated requirement branch prefixes; defaults to feature/,bugfix/",
    )
    parser.add_argument(
        "--required-checks",
        help="Comma-separated required code-check names; missing checks block ready",
    )


def main() -> int:
    repository_option = argparse.ArgumentParser(add_help=False)
    repository_option.add_argument("--repo", default=argparse.SUPPRESS, help="OWNER/REPO; defaults to the current gh repository")
    parser = argparse.ArgumentParser(description=__doc__, parents=[repository_option])
    subparsers = parser.add_subparsers(dest="command", required=True)
    inventory_parser = subparsers.add_parser(
        "inventory", parents=[repository_option], help="List requirement branch status"
    )
    inventory_parser.add_argument("--format", choices=("table", "json"), default="table")
    add_branch_options(inventory_parser)
    inventory_parser.set_defaults(handler=inventory)
    select_parser = subparsers.add_parser(
        "select", parents=[repository_option], help="Validate an explicit version-train selection"
    )
    select_parser.add_argument("--version", required=True)
    select_parser.add_argument("--branches", required=True, help="Comma-separated feature/bugfix branches")
    select_parser.add_argument(
        "--require-ready",
        action="store_true",
        help="Require ready PRs targeting the resolved integration branch; use after train PRs have been created.",
    )
    add_branch_options(select_parser)
    select_parser.set_defaults(handler=select)
    for command, handler, help_text in (
        ("initialize", initialize, "Validate a version before creating its integration train"),
        ("reuse", reuse, "Validate a version before reusing its integration train"),
        ("tag", tag, "Validate a version before creating its immutable source tag"),
    ):
        command_parser = subparsers.add_parser(command, parents=[repository_option], help=help_text)
        command_parser.add_argument("--version", required=True)
        add_branch_options(command_parser)
        command_parser.set_defaults(handler=handler)
    args = parser.parse_args()
    try:
        return args.handler(args)
    except (RuntimeError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
