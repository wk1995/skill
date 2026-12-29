#!/usr/bin/env python3
"""Synchronize linked Agent Skill directory copies with snapshots and rollback."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from skill_relationships import (  # noqa: E402
    RelationshipError,
    agent_root_preferences,
    REPORT_FILENAMES,
    REPORT_FORMATS,
    digest_tree as relationship_digest_tree,
    execution_modes,
    generate_and_write,
    is_local_review_policy,
    load_adapters,
    normalized_absolute,
    path_is_within as relationship_path_is_within,
    read_builds,
    same_location as relationship_same_location,
)
from skill_provenance import git_source, ignored_input, input_digest, modes_match  # noqa: E402


IGNORE_DIRS = {".git", "node_modules", "dist", "__pycache__", ".pytest_cache"}
IGNORE_FILES = {".DS_Store"}
BYTECODE_SUFFIXES = {".pyc", ".pyo"}
LEGACY_STATE_DIR = ".skill-sync"
STATE_APP_DIR = "sync-skills"
ROLE_FLAGS = ("repo", "local", "project", "external")
SYNC_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def utc_snapshot_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def iso_from_timestamp(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def min_iso(values: list[str | None]) -> str | None:
    parsed = [(parse_iso(value), value) for value in values if value]
    parsed = [(dt, value) for dt, value in parsed if dt is not None]
    if not parsed:
        return None
    return min(parsed, key=lambda item: item[0])[1]


def max_iso(values: list[str | None]) -> str | None:
    parsed = [(parse_iso(value), value) for value in values if value]
    parsed = [(dt, value) for dt, value in parsed if dt is not None]
    if not parsed:
        return None
    return max(parsed, key=lambda item: item[0])[1]


def resolve_path(path: str | None) -> str | None:
    if not path:
        return None
    return str(Path(path).expanduser().resolve())


def find_repository_root(start: Path | None = None) -> Path:
    """Find a checkout root without depending on the git executable."""
    current = (start or Path.cwd()).expanduser().resolve()
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return current


def default_state_dir(
    start: Path | None = None,
    environment: dict[str, str] | None = None,
) -> Path:
    """Return a machine-local XDG state path isolated per checkout."""
    env = os.environ if environment is None else environment
    configured = env.get("XDG_STATE_HOME")
    if configured:
        state_home = Path(configured).expanduser()
        if not state_home.is_absolute():
            raise SystemExit("XDG_STATE_HOME must be an absolute path")
    else:
        home = env.get("HOME")
        if not home:
            raise SystemExit("HOME is required when XDG_STATE_HOME is not set")
        state_home = Path(home).expanduser() / ".local" / "state"

    repository = find_repository_root(start)
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", repository.name).strip("-.") or "repository"
    identity = hashlib.sha256(os.fsencode(str(repository))).hexdigest()[:16]
    state_dir = (state_home / STATE_APP_DIR / f"{slug}-{identity}").resolve()
    if path_is_within(state_dir, repository):
        raise SystemExit("default sync state directory must be outside the repository")
    return state_dir


def should_ignore(path: Path, root: Path | None = None, sync_id: str | None = None) -> bool:
    if root is not None and is_local_review_policy(path, root, sync_id):
        return True
    return ignored_input(path.relative_to(root) if root is not None else path)


def require_skill_dir(path: str, role: str) -> Path:
    skill_dir = Path(path)
    if not skill_dir.exists():
        raise SystemExit(f"{role}: path does not exist: {path}")
    if not skill_dir.is_dir():
        raise SystemExit(f"{role}: path is not a directory: {path}")
    if not (skill_dir / "SKILL.md").is_file():
        raise SystemExit(f"{role}: missing SKILL.md: {path}")
    return skill_dir


def copy_skill_tree(source: Path, target: Path, sync_id: str | None = None) -> None:
    source_real = source.resolve()
    target_real = target.resolve()
    if paths_refer_to_same_location(source_real, target_real):
        raise SystemExit(f"refusing to copy a skill onto itself: {source_real}")
    if path_is_within(target_real, source_real):
        raise SystemExit(f"refusing to copy a skill into its own subtree: {target_real} is inside {source_real}")
    if path_is_within(source_real, target_real):
        raise SystemExit(f"refusing to copy a skill from inside its target: {source_real} is inside {target_real}")
    if target.exists() and not target.is_dir():
        raise SystemExit(f"target exists and is not a directory: {target}")
    if sync_id is None:
        for candidate in (source, target):
            if (candidate / "SKILL.md").is_file():
                sync_id = read_skill_metadata(candidate).get("sync_id")
                if sync_id:
                    break
        if sync_id is None and (source.name == "pr-review-loop" or target.name == "pr-review-loop"):
            sync_id = "pr-review-loop"
    target.mkdir(parents=True, exist_ok=True)

    for child in target.iterdir():
        if should_ignore(child, target, sync_id) or child.name in IGNORE_DIRS:
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()

    for item in source.iterdir():
        if should_ignore(item, source, sync_id):
            continue
        destination = target / item.name
        if item.is_dir():
            shutil.copytree(item, destination, ignore=lambda directory, names: ignore_names(directory, names, source, sync_id))
        else:
            shutil.copy2(item, destination)


def iter_skill_files(path: Path, sync_id: str | None = None) -> list[Path]:
    return sorted(p for p in path.rglob("*") if p.is_file() and not should_ignore(p, path, sync_id))


def is_relative_to(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def paths_refer_to_same_location(first: Path, second: Path) -> bool:
    """Compare resolved paths by spelling and filesystem identity, including missing targets."""
    return relationship_same_location(first, second)


def path_is_within(child: Path, parent: Path) -> bool:
    """Return whether child is below or equal to parent, including case-insensitive aliases."""
    return relationship_path_is_within(child, parent)


def normalized_role_paths(roles: dict[str, str]) -> dict[str, str]:
    """Resolve every registered role path for stable equality checks."""
    return {
        role: str(Path(path).expanduser().resolve())
        for role, path in roles.items()
        if path
    }


def role_path_issues(roles: dict[str, str]) -> list[str]:
    """Return same-path and nesting conflicts across all registered roles."""
    normalized = normalized_role_paths(roles)
    items = sorted(normalized.items())
    issues: list[str] = []
    for index, (role_a, path_a) in enumerate(items):
        for role_b, path_b in items[index + 1:]:
            path_a_obj = Path(path_a)
            path_b_obj = Path(path_b)
            if paths_refer_to_same_location(path_a_obj, path_b_obj):
                issues.append(
                    "roles resolve to the same path: "
                    f"{role_a}, {role_b} -> {path_a}"
                )
            elif path_is_within(path_b_obj, path_a_obj):
                issues.append(
                    f"role {role_b} is inside role {role_a}: {path_b} is inside {path_a}"
                )
            elif path_is_within(path_a_obj, path_b_obj):
                issues.append(
                    f"role {role_a} is inside role {role_b}: {path_a} is inside {path_b}"
                )
    return issues


def validate_role_paths(roles: dict[str, str]) -> dict[str, str]:
    """Return normalized roles or refuse to persist an unsafe registry."""
    normalized = normalized_role_paths(roles)
    issues = role_path_issues(normalized)
    if issues:
        raise SystemExit(
            "refusing unsafe role paths: " + "; ".join(issues)
            + ". A symlinked copy is already identical to its target, so link only real copies."
        )
    return normalized


def is_empty_dir(path: Path) -> bool:
    return path.is_dir() and not any(path.iterdir())


def ignore_names(directory: str, names: list[str], root: Path | None = None, sync_id: str | None = None) -> set[str]:
    ignored: set[str] = set()
    for name in names:
        candidate = Path(directory) / name
        if should_ignore(candidate, root, sync_id):
            ignored.add(name)
    return ignored


def digest_skill_dir(path: Path, sync_id: str | None = None) -> str:
    hasher = hashlib.sha256()
    for file_path in iter_skill_files(path, sync_id):
        relative = file_path.relative_to(path).as_posix()
        hasher.update(relative.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(file_path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()


def latest_skill_update_time(path: Path) -> str:
    git_time = git_commit_time(path, first=False)
    if git_time:
        return git_time
    newest = path.stat().st_mtime
    for file_path in iter_skill_files(path):
        newest = max(newest, file_path.stat().st_mtime)
    return iso_from_timestamp(newest)


def git_commit_time(path: Path, first: bool) -> str | None:
    if not shutil.which("git"):
        return None
    args = ["git", "-C", str(path), "log", "--format=%cI"]
    if first:
        args.append("--reverse")
    else:
        args.append("-1")
    args.extend(["--", "."])
    try:
        result = subprocess.run(args, check=False, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return None


def git_remote_url(path: Path) -> str | None:
    if not shutil.which("git"):
        return None
    try:
        result = subprocess.run(
            ["git", "-C", str(path), "remote", "get-url", "origin"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    remote = result.stdout.strip()
    return remote or None


def git_current_branch(path: Path) -> str | None:
    if not shutil.which("git"):
        return None
    try:
        result = subprocess.run(
            ["git", "-C", str(path), "branch", "--show-current"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    branch = result.stdout.strip()
    return branch or None


def git_default_branch(path: Path) -> str | None:
    if not shutil.which("git"):
        return None
    commands = [
        ["git", "-C", str(path), "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"],
        ["git", "-C", str(path), "rev-parse", "--abbrev-ref", "origin/HEAD"],
    ]
    for command in commands:
        try:
            result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode != 0:
            continue
        branch = result.stdout.strip()
        if branch.startswith("origin/"):
            return branch.removeprefix("origin/")
        if branch:
            return branch
    return None


def read_skill_metadata(path: Path) -> dict[str, Any]:
    skill_md = path / "SKILL.md"
    text = skill_md.read_text(encoding="utf-8").lstrip("\ufeff")
    frontmatter = ""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            frontmatter = text[3:end]
    name = match_yaml_scalar(frontmatter, "name")
    sync_id = match_yaml_scalar(frontmatter, "sync_id")
    version = match_yaml_scalar(frontmatter, "version")
    urls = parse_metadata_url_values(frontmatter)
    return {"name": name, "sync_id": sync_id, "version": version, "urls": urls}


def parse_metadata_url_values(frontmatter: str) -> list[str]:
    urls: list[str] = []
    in_urls = False
    urls_indent = 0
    for line in frontmatter.splitlines():
        if not in_urls:
            match = re.match(r"^(\s*)urls\s*:\s*$", line)
            if match:
                in_urls = True
                urls_indent = len(match.group(1))
            continue

        if line.strip() == "":
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent <= urls_indent and not line.lstrip().startswith("-"):
            break
        value_match = re.match(r"^\s*value\s*:\s*[\"']?([^\"'\n]+)[\"']?\s*$", line)
        if value_match:
            urls.append(value_match.group(1).strip())
    return urls


def match_yaml_scalar(text: str, key: str) -> str | None:
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*:\s*[\"']?([^\"'\n]+)[\"']?\s*$", re.MULTILINE)
    match = pattern.search(text)
    return match.group(1).strip() if match else None


def load_registry(state_dir: Path) -> dict[str, Any]:
    registry_path = state_dir / "registry.json"
    if not registry_path.exists():
        return {"groups": {}}
    return json.loads(registry_path.read_text(encoding="utf-8"))


def save_registry(state_dir: Path, registry: dict[str, Any]) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    registry_path = state_dir / "registry.json"
    registry_path.write_text(json.dumps(registry, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def relationship_project_root(args: argparse.Namespace) -> Path:
    configured = getattr(args, "project_root", None)
    return Path(configured).expanduser().resolve() if configured else find_repository_root()


def refresh_relationship_report(
    args: argparse.Namespace,
    registry: dict[str, Any],
) -> tuple[int, dict[str, Any]]:
    state_dir = Path(args.state_dir).expanduser().resolve()
    project_root = relationship_project_root(args)
    retry = shlex.join([sys.executable, str(SCRIPT_DIR / "skill_sync.py"),
                        "--state-dir", str(state_dir), "--project-root", str(project_root), "relationships"])
    try:
        report, paths = generate_and_write(
            project_root=project_root,
            state_dir=state_dir,
            registry=registry,
        )
        return 0, {
            "report_status": "fresh",
            "report_paths": paths,
            "report_input_fingerprint": report["input_fingerprint"],
            "report_issue_count": report["summary"]["issue_count"],
        }
    except (OSError, RelationshipError, json.JSONDecodeError) as error:
        reports_dir = state_dir / "reports"
        previous = {
            output_format: str(path.resolve())
            for output_format, path in ((key, reports_dir / filename) for key, filename in REPORT_FILENAMES.items())
            if path.is_file() and not path.is_symlink()
        }
        return 2, {
            "report_status": "stale",
            "report_error": str(error),
            "previous_report_paths": previous,
            "report_retry_command": retry,
        }


def finish_mutation(
    args: argparse.Namespace,
    registry: dict[str, Any],
    result: dict[str, Any],
    group: dict[str, Any] | None = None,
    key: str | None = None,
) -> int:
    if group is not None and key is not None:
        state_dir = Path(args.state_dir).expanduser().resolve()
        if getattr(args, "prune_retired", False):
            result.update(prune_retired_installs(
                state_dir, key, group, project_root=relationship_project_root(args), registry=registry,
            ))
            group["updated_at"] = now_iso()
            save_registry(state_dir, registry)
        result.update(retired_install_state(group))
    code, report_result = refresh_relationship_report(args, registry)
    result.update(report_result)
    print(json.dumps(result, indent=2, sort_keys=True))
    return code


def sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def state_tree_manifest(root: Path) -> dict[str, dict[str, Any]]:
    """Describe a state tree without following links or accepting special files."""
    if root.is_symlink():
        raise SystemExit(f"state directory must not be a symlink: {root}")
    if not root.exists():
        raise SystemExit(f"state directory does not exist: {root}")
    if not root.is_dir():
        raise SystemExit(f"state path is not a directory: {root}")

    manifest: dict[str, dict[str, Any]] = {}
    for current, directory_names, file_names in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in sorted(directory_names):
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                raise SystemExit(f"state tree contains a symlink: {relative}")
            if not path.is_dir():
                raise SystemExit(f"state tree contains a special entry: {relative}")
            manifest[f"{relative}/"] = {
                "type": "directory",
                "mode": path.stat().st_mode & 0o7777,
            }
        for name in sorted(file_names):
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                raise SystemExit(f"state tree contains a symlink: {relative}")
            if not path.is_file():
                raise SystemExit(f"state tree contains a special entry: {relative}")
            manifest[relative] = {
                "type": "file",
                "mode": path.stat().st_mode & 0o7777,
                "size": path.stat().st_size,
                "sha256": sha256_file(path),
            }
    return manifest


def migrate_state_tree(source: Path, destination: Path) -> str:
    """Copy legacy state atomically, preserving the source for Git migration safety."""
    source = source.expanduser().absolute()
    destination = destination.expanduser().absolute()
    if paths_refer_to_same_location(source, destination):
        raise SystemExit(f"legacy and destination state directories are the same: {source}")
    if path_is_within(destination, source):
        raise SystemExit(f"destination state directory is inside the legacy state directory: {destination}")
    if path_is_within(source, destination):
        raise SystemExit(f"legacy state directory is inside the destination state directory: {source}")

    source_manifest = state_tree_manifest(source)
    if destination.exists() or destination.is_symlink():
        destination_manifest = state_tree_manifest(destination)
        if destination_manifest == source_manifest:
            return "already-migrated"
        raise SystemExit(
            f"destination state directory already exists with different content: {destination}"
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    staging_root = Path(tempfile.mkdtemp(prefix=".sync-skills-migrate-", dir=destination.parent))
    staging_payload = staging_root / "state"
    try:
        shutil.copytree(source, staging_payload, copy_function=shutil.copy2)
        if state_tree_manifest(staging_payload) != source_manifest:
            raise SystemExit("copied state failed verification; legacy state was preserved")
        os.replace(staging_payload, destination)
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)
    return "migrated"


def command_migrate_state(args: argparse.Namespace) -> int:
    source = Path(args.legacy_state_dir)
    destination = Path(args.state_dir)
    result = migrate_state_tree(source, destination)
    print(json.dumps({
        "destination": str(destination.expanduser().resolve()),
        "legacy_source": str(source.expanduser().resolve()),
        "source_preserved": True,
        "status": result,
    }, indent=2, sort_keys=True))
    return 0


def validate_sync_id(sync_id: str) -> str:
    if not SYNC_ID.fullmatch(sync_id):
        raise SystemExit(f"invalid sync ID: {sync_id!r}; use lowercase letters, digits, and hyphens")
    return sync_id


def group_id(key: str, group: dict[str, Any]) -> str:
    return str(group.get("sync_id") or key)


def group_name(key: str, group: dict[str, Any]) -> str:
    return str(group.get("name") or key)


def find_group(registry: dict[str, Any], reference: str) -> tuple[str, dict[str, Any]] | None:
    groups = registry.setdefault("groups", {})
    if reference in groups:
        return reference, groups[reference]
    for key, group in groups.items():
        aliases = set(group.get("aliases", []))
        if reference in aliases or reference == group_id(key, group) or reference == group_name(key, group):
            return key, group
    return None


def get_or_create_group(
    registry: dict[str, Any], sync_id: str, name: str | None = None
) -> tuple[str, dict[str, Any]]:
    groups = registry.setdefault("groups", {})
    match = find_group(registry, sync_id)
    if match:
        key, group = match
    else:
        sync_id = validate_sync_id(sync_id)
        key = sync_id
        groups[key] = {
            "sync_id": sync_id,
            "name": name or sync_id,
            "roles": {},
            "role_urls": {},
            "snapshots": [],
            "skill_urls": [],
            "version_history": {},
        }
        group = groups[key]
    group.setdefault("sync_id", group_id(key, group))
    group.setdefault("name", name or group_name(key, group))
    group.setdefault("aliases", [])
    group.setdefault("roles", {})
    group.setdefault("role_urls", {})
    group.setdefault("snapshots", [])
    group.setdefault("skill_urls", [])
    group.setdefault("version_history", {})
    return key, group


def existing_members(group: dict[str, Any]) -> dict[str, str]:
    return {role: path for role, path in group.get("roles", {}).items() if Path(path).exists()}


def build_member_state(group: dict[str, Any]) -> dict[str, dict[str, Any]]:
    state: dict[str, dict[str, Any]] = {}
    for role, path in existing_members(group).items():
        skill_dir = require_skill_dir(path, role)
        metadata = read_skill_metadata(skill_dir)
        git_first_commit_at = git_commit_time(skill_dir, first=True)
        git_latest_commit_at = git_commit_time(skill_dir, first=False)
        remote_url = group.get("role_urls", {}).get(role) or git_remote_url(skill_dir)
        content_updated_at = git_latest_commit_at or latest_skill_update_time(skill_dir)
        state[role] = {
            "path": str(skill_dir),
            "url": remote_url,
            "digest": digest_skill_dir(skill_dir, group.get("sync_id")),
            "content_updated_at": content_updated_at,
            "content_updated_at_source": "git" if git_latest_commit_at else "filesystem",
            "git_first_commit_at": git_first_commit_at,
            "git_latest_commit_at": git_latest_commit_at,
            "metadata_urls": metadata["urls"],
            "name": metadata["name"],
            "sync_id": metadata["sync_id"],
            "version": metadata["version"],
            "source": git_source(skill_dir),
        }
    return state


def validate_group_members(group: dict[str, Any], current: dict[str, dict[str, Any]]) -> None:
    declared = group.get("sync_id")
    member_ids = {info.get("sync_id") for info in current.values() if info.get("sync_id")}
    if len(member_ids) > 1:
        raise SystemExit("linked Skill copies declare different metadata.sync_id values")
    if declared and member_ids and member_ids != {declared}:
        actual = next(iter(member_ids))
        raise SystemExit(f"linked Skill metadata.sync_id {actual!r} does not match group {declared!r}")


def read_sync_metadata(path: Path, role: str) -> dict[str, Any]:
    metadata = read_skill_metadata(path)
    sync_id = metadata.get("sync_id")
    if not sync_id:
        raise SystemExit(f"{role}: SKILL.md must define metadata.sync_id for new sync groups")
    metadata["sync_id"] = validate_sync_id(str(sync_id))
    return metadata


def create_snapshot(state_dir: Path, group_name: str, group: dict[str, Any], operation: str, source: str | None) -> str:
    base_snapshot_id = utc_snapshot_id()
    snapshot_id = base_snapshot_id
    snapshot_dir = state_dir / "snapshots" / group_name / snapshot_id
    sequence = 2
    while snapshot_dir.exists():
        snapshot_id = f"{base_snapshot_id}-{sequence}"
        snapshot_dir = state_dir / "snapshots" / group_name / snapshot_id
        sequence += 1
    snapshot_dir.mkdir(parents=True, exist_ok=False)

    member_state = build_member_state(group)
    for role, info in member_state.items():
        copy_skill_tree(Path(str(info["path"])), snapshot_dir / role, group_id(group_name, group))

    manifest = {
        "group": group_name,
        "created_at": now_iso(),
        "operation": operation,
        "source": source,
        "members": member_state,
    }
    (snapshot_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return snapshot_id


def update_group_state(group: dict[str, Any]) -> None:
    current = build_member_state(group)
    validate_group_members(group, current)
    operation_at = now_iso()
    merge_metadata_urls(group, current)
    if not group.get("created_at"):
        group["created_at"] = infer_group_created_at(current) or operation_at
    group["last_state"] = current
    group["updated_at"] = operation_at
    update_version_history(group, current, operation_at)


def infer_group_created_at(current: dict[str, dict[str, Any]]) -> str | None:
    return min_iso([info.get("git_first_commit_at") or info.get("content_updated_at") for info in current.values()])


def merge_metadata_urls(group: dict[str, Any], current: dict[str, dict[str, Any]]) -> None:
    skill_urls = group.setdefault("skill_urls", [])
    for info in current.values():
        for url in info.get("metadata_urls", []) or []:
            if url not in skill_urls:
                skill_urls.append(url)


def update_version_history(group: dict[str, Any], current: dict[str, dict[str, Any]], observed_at: str) -> None:
    history = group.setdefault("version_history", {})
    for role, info in current.items():
        version = info.get("version") or "unknown"
        digest = info.get("digest") or "unknown"
        inferred_created_at = info.get("git_first_commit_at") or info.get("content_updated_at") or observed_at
        inferred_updated_at = info.get("git_latest_commit_at") or info.get("content_updated_at") or observed_at
        version_entry = history.setdefault(version, {
            "version": version,
            "created_at": inferred_created_at,
            "updated_at": inferred_updated_at,
            "digests": {},
            "skill_urls": sorted(set(group.get("skill_urls", []))),
        })
        version_entry["skill_urls"] = sorted(set(version_entry.get("skill_urls", [])) | set(group.get("skill_urls", [])))
        if not version_entry.get("created_at"):
            version_entry["created_at"] = inferred_created_at
        version_entry["updated_at"] = max_iso([version_entry.get("updated_at"), inferred_updated_at]) or inferred_updated_at
        digests = version_entry.setdefault("digests", {})
        digest_entry = digests.setdefault(digest, {
            "digest": digest,
            "created_at": inferred_created_at,
            "updated_at": inferred_updated_at,
            "roles": [],
            "role_urls": {},
            "content_updated_at_by_role": {},
        })
        if not digest_entry.get("created_at"):
            digest_entry["created_at"] = inferred_created_at
        digest_entry["updated_at"] = max_iso([digest_entry.get("updated_at"), inferred_updated_at]) or inferred_updated_at
        roles = set(digest_entry.get("roles", []))
        roles.add(role)
        digest_entry["roles"] = sorted(roles)
        if info.get("url"):
            digest_entry.setdefault("role_urls", {})[role] = info.get("url")
        digest_entry.setdefault("content_updated_at_by_role", {})[role] = info.get("content_updated_at")


def apply_url_args(group: dict[str, Any], args: argparse.Namespace) -> None:
    for url in getattr(args, "skill_url", None) or []:
        if url not in group.setdefault("skill_urls", []):
            group["skill_urls"].append(url)
    for role in ROLE_FLAGS:
        role_url = getattr(args, f"{role}_url", None)
        if role_url:
            group.setdefault("role_urls", {})[role] = role_url


def command_link(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    registry = load_registry(state_dir)
    paths = {
        role: resolve_path(getattr(args, role))
        for role in ROLE_FLAGS
        if getattr(args, role)
    }
    existing = find_group(registry, args.group)
    legacy_group = bool(existing and "sync_id" not in existing[1])
    if existing:
        key, group = get_or_create_group(registry, args.group, args.name)
    else:
        if not paths:
            raise SystemExit("new sync groups require at least one Skill path with metadata.sync_id")
        source_metadata = [read_sync_metadata(Path(path), role) for role, path in paths.items()]
        source_ids = {str(metadata["sync_id"]) for metadata in source_metadata}
        if len(source_ids) != 1:
            raise SystemExit("linked Skill copies declare different metadata.sync_id values")
        key = next(iter(source_ids))
        if args.group != key:
            raise SystemExit(
                f"new sync groups must use metadata.sync_id {key!r} as the group ID, not {args.group!r}"
            )
        group = get_or_create_group(registry, key, args.name or source_metadata[0].get("name"))[1]
    apply_url_args(group, args)

    expected_id = group_id(key, group)
    resolved_roles: dict[str, str] = {}
    for role in ROLE_FLAGS:
        path = resolve_path(getattr(args, role))
        if path:
            require_skill_dir(path, role)
            resolved_roles[role] = path

    candidate_roles = dict(group.get("roles", {}))
    candidate_roles.update(resolved_roles)
    for role, path in resolved_roles.items():
        skill_dir = require_skill_dir(path, role)
        metadata = read_skill_metadata(skill_dir)
        if metadata.get("sync_id") and str(metadata["sync_id"]) != expected_id:
            raise SystemExit(
                f"{role}: metadata.sync_id {metadata['sync_id']!r} does not match group {expected_id!r}"
            )
        if not metadata.get("sync_id") and not legacy_group:
            read_sync_metadata(skill_dir, role)
    group["roles"] = validate_role_paths(candidate_roles)
    validate_group_role_locations(registry, expected_id, group)

    group["sync_id"] = expected_id
    if args.name:
        previous_name = group_name(key, group)
        if previous_name != args.name:
            aliases = set(group.get("aliases", []))
            aliases.add(previous_name)
            aliases.discard(args.name)
            group["aliases"] = sorted(alias for alias in aliases if alias)
        group["name"] = args.name

    update_group_state(group)
    save_registry(state_dir, registry)
    return finish_mutation(args, registry, {"group": key, "name": group_name(key, group), "sync_id": expected_id, "created_at": group["created_at"], "updated_at": group["updated_at"], "roles": group["roles"], "role_urls": group.get("role_urls", {}), "skill_urls": group.get("skill_urls", []), "state_dir": str(state_dir)})


def command_convert(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    registry = load_registry(state_dir)
    source = require_skill_dir(str(Path(args.source_path).expanduser().resolve()), args.source_role)
    source_metadata = read_skill_metadata(source)
    existing = find_group(registry, args.group)
    legacy_group = bool(existing and "sync_id" not in existing[1])
    source_sync_id = source_metadata.get("sync_id")
    if source_sync_id:
        source_metadata["sync_id"] = validate_sync_id(str(source_sync_id))
    elif not legacy_group:
        read_sync_metadata(source, args.source_role)
    if existing:
        key, group = get_or_create_group(registry, args.group)
        expected_id = group_id(key, group)
        if source_sync_id and expected_id != source_metadata["sync_id"]:
            raise SystemExit(
                f"source metadata.sync_id {source_metadata['sync_id']!r} does not match group {expected_id!r}"
            )
    else:
        if not source_sync_id:
            read_sync_metadata(source, args.source_role)
        if args.group != source_metadata["sync_id"]:
            raise SystemExit(
                f"new sync groups must use metadata.sync_id {source_metadata['sync_id']!r} as the group ID, not {args.group!r}"
            )
        key, group = get_or_create_group(registry, args.group, source_metadata.get("name"))
        expected_id = group_id(key, group)
    apply_url_args(group, args)

    requested_name = getattr(args, "name", None) or source_metadata.get("name")
    if requested_name and requested_name != group_name(key, group):
        aliases = set(group.get("aliases", []))
        aliases.add(group_name(key, group))
        aliases.discard(str(requested_name))
        group["aliases"] = sorted(alias for alias in aliases if alias)
        group["name"] = str(requested_name)

    target = Path(args.target_path).expanduser().resolve()
    if source == target:
        raise SystemExit("source and target paths are the same")
    if is_relative_to(target, source):
        raise SystemExit("target path must not be inside the source skill directory")
    if args.source_role == args.target_role:
        raise SystemExit("source-role and target-role must be different")
    if target.exists() and target.is_file():
        raise SystemExit(f"target exists and is not a directory: {target}")
    if target.exists() and not is_empty_dir(target):
        require_skill_dir(str(target), args.target_role)

    candidate_roles = dict(group.get("roles", {}))
    candidate_roles[args.source_role] = str(source)
    candidate_roles[args.target_role] = str(target)
    group["roles"] = validate_role_paths(candidate_roles)
    validate_group_role_locations(registry, expected_id, group)
    if args.source_url:
        group.setdefault("role_urls", {})[args.source_role] = args.source_url
    if args.target_url:
        group.setdefault("role_urls", {})[args.target_role] = args.target_url
    snapshot_id = None
    if target.exists() and not is_empty_dir(target):
        snapshot_id = create_snapshot(state_dir, key, group, "convert", args.source_role)
        group.setdefault("snapshots", []).append(snapshot_id)

    target.parent.mkdir(parents=True, exist_ok=True)
    copy_skill_tree(source, target, expected_id)
    operation_at = now_iso()
    group["last_convert"] = {
        "at": operation_at,
        "source": args.source_role,
        "target": args.target_role,
        "source_path": str(source),
        "target_path": str(target),
        "snapshot": snapshot_id,
        "source_url": group.get("role_urls", {}).get(args.source_role),
        "target_url": group.get("role_urls", {}).get(args.target_role),
    }
    update_group_state(group)
    save_registry(state_dir, registry)
    return finish_mutation(args, registry, {"group": key, "name": group_name(key, group), "sync_id": expected_id, "source": args.source_role, "target": args.target_role, "target_path": str(target), "snapshot": snapshot_id, "updated_at": operation_at, "skill_urls": group.get("skill_urls", []), "source_url": group.get("role_urls", {}).get(args.source_role), "target_url": group.get("role_urls", {}).get(args.target_role)})


def command_status(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    registry = load_registry(state_dir)
    key, group = get_group(registry, args.group)
    path_issues = role_path_issues(group.get("roles", {}))
    current = build_member_state(group)
    validate_group_members(group, current)
    digests = {info["digest"] for info in current.values()}
    retired = retired_install_state(group)
    result = {
        "group": args.group,
        "sync_id": group_id(key, group),
        "name": group_name(key, group),
        "clean": len(digests) <= 1 and not path_issues and not retired["orphaned_installs"],
        "members": current,
        "registered_agent_installs": {location_id: location
            for location_id, location in group.get("locations", {}).items()
            if location.get("kind") == "local"},
        "path_issues": path_issues,
        "retired_installs": retired["retired_installs"],
        "retired_paths": retired["retired_paths"],
        "orphaned_installs": retired["orphaned_installs"],
        "role_urls": group.get("role_urls", {}),
        "skill_urls": group.get("skill_urls", []),
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["clean"] else 2


def command_versions(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    registry = load_registry(state_dir)
    key, group = get_group(registry, args.group)
    result = {
        "group": args.group,
        "sync_id": group_id(key, group),
        "name": group_name(key, group),
        "created_at": group.get("created_at"),
        "updated_at": group.get("updated_at"),
        "role_urls": group.get("role_urls", {}),
        "skill_urls": group.get("skill_urls", []),
        "version_history": group.get("version_history", {}),
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def command_sync(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    registry = load_registry(state_dir)
    key, group = get_group(registry, args.group)
    group["roles"] = validate_role_paths(group.get("roles", {}))
    validate_group_role_locations(registry, group_id(key, group), group)
    current = build_member_state(group)
    validate_group_members(group, current)
    if len(current) < 2:
        raise SystemExit("sync requires at least two existing linked roles")

    source_role = args.source or choose_source(group, current)
    if source_role not in current:
        raise SystemExit(f"source role is not linked or does not exist: {source_role}")

    refuse_portable_sync_to_agent_install(args, group, current, source_role)

    source_path = Path(str(current[source_role]["path"]))
    snapshot_id = create_snapshot(state_dir, key, group, "sync", source_role)
    snapshot_dir = state_dir / "snapshots" / key / snapshot_id
    differences_by_role = {}
    for role, info in current.items():
        if role == source_role:
            continue
        differences_by_role[role] = summarize_diff(compare_skill_dirs(snapshot_dir / role, source_path))
        copy_skill_tree(source_path, Path(str(info["path"])), group_id(key, group))

    updated_roles = sorted(r for r in current if r != source_role)
    operation_at = now_iso()
    group.setdefault("snapshots", []).append(snapshot_id)
    group["last_sync"] = {
        "at": operation_at,
        "source": source_role,
        "snapshot": snapshot_id,
        "updated_roles": updated_roles,
        "differences_by_role": differences_by_role,
    }
    update_group_state(group)
    save_registry(state_dir, registry)
    return finish_mutation(args, registry, {"group": key, "name": group_name(key, group), "sync_id": group_id(key, group), "source": source_role, "snapshot": snapshot_id, "updated_roles": updated_roles, "updated_at": operation_at, "differences_by_role": differences_by_role})


def command_diff(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    registry = load_registry(state_dir)
    key, group = get_group(registry, args.group)
    from_path = resolve_diff_path(state_dir, key, group, args.role, args.from_path, args.from_snapshot, False)
    to_path = resolve_diff_path(state_dir, key, group, args.role, args.to_path, args.to_snapshot, args.to_current)
    result = compare_skill_dirs(from_path, to_path)
    result.update({
        "group": args.group,
        "sync_id": group_id(key, group),
        "role": args.role,
        "from": str(from_path),
        "to": str(to_path),
    })
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def command_snapshots(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    registry = load_registry(state_dir)
    key, group = get_group(registry, args.group)
    snapshots_dir = state_dir / "snapshots" / key
    snapshots = []
    if snapshots_dir.exists():
        for snapshot_dir in sorted(p for p in snapshots_dir.iterdir() if p.is_dir()):
            manifest_path = snapshot_dir / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
            snapshots.append({"snapshot": snapshot_dir.name, "manifest": manifest})
    print(json.dumps({"group": key, "name": group_name(key, group), "sync_id": group_id(key, group), "snapshots": snapshots}, indent=2, sort_keys=True))
    return 0


def command_rollback(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    registry = load_registry(state_dir)
    key, group = get_group(registry, args.group)
    group["roles"] = validate_role_paths(group.get("roles", {}))
    validate_group_role_locations(registry, group_id(key, group), group)
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z(?:-[0-9]+)?", args.snapshot):
        raise SystemExit("invalid snapshot ID")
    snapshot_dir = state_dir / "snapshots" / key / args.snapshot
    if snapshot_dir.is_symlink():
        raise SystemExit("snapshot must not be a symbolic link")
    if not snapshot_dir.is_dir():
        raise SystemExit(f"snapshot not found: {args.snapshot}")

    manifest_path = snapshot_dir / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SystemExit(f"invalid snapshot manifest: {error}") from error
    if not isinstance(manifest, dict):
        raise SystemExit("snapshot manifest must be an object")
    if manifest.get("operation") == "repair-agent-install":
        return rollback_agent_install(args, registry, key, group, snapshot_dir, manifest)

    roles = args.roles or sorted(existing_members(group))
    for role in roles:
        if role not in group["roles"] or not (snapshot_dir / role).is_dir():
            raise SystemExit(f"snapshot does not contain role: {role}")
    pre_rollback = create_snapshot(state_dir, key, group, "pre-rollback", None)
    restored = []
    for role in roles:
        source = snapshot_dir / role
        if not source.is_dir():
            raise SystemExit(f"snapshot does not contain role: {role}")
        target = Path(group["roles"][role])
        copy_skill_tree(source, target, group_id(key, group))
        restored.append(role)

    operation_at = now_iso()
    group.setdefault("snapshots", []).append(pre_rollback)
    group["last_rollback"] = {
        "at": operation_at,
        "snapshot": args.snapshot,
        "pre_rollback_snapshot": pre_rollback,
        "restored_roles": restored,
    }
    update_group_state(group)
    save_registry(state_dir, registry)
    return finish_mutation(args, registry, {"group": key, "name": group_name(key, group), "sync_id": group_id(key, group), "rolled_back_to": args.snapshot, "pre_rollback_snapshot": pre_rollback, "restored_roles": restored, "updated_at": operation_at})


def rollback_agent_install(args: argparse.Namespace, registry: dict[str, Any], key: str,
                           group: dict[str, Any], snapshot_dir: Path, manifest: dict[str, Any]) -> int:
    agent_id = manifest.get("agent_id")
    if not isinstance(agent_id, str) or not SYNC_ID.fullmatch(agent_id) or manifest.get("group") != key:
        raise SystemExit("invalid Agent install snapshot identity")
    if args.roles and args.roles not in (["local"], [f"local-{agent_id}"]):
        raise SystemExit("Agent install snapshots restore only their local install")
    adapters, roots = adapter_roots_for_project(args)
    location_id, target = registered_agent_install(group, agent_id, roots)
    validate_agent_target(agent_id, target, adapters, roots)
    validate_install_state(Path(args.state_dir).expanduser().resolve(), target)
    project_root = relationship_project_root(args)
    if path_is_within(target, project_root) or path_is_within(project_root, target):
        raise SystemExit("Agent install must not overlap the portable project")
    validate_location_identity(registry, group_id(key, group), target)
    validate_agent_location_slot(group, location_id, agent_id, target)
    if manifest.get("original_path") != normalized_absolute(target):
        raise SystemExit("snapshot original_path does not match the registered install")
    source = snapshot_dir / f"local-{agent_id}"
    validate_install_directory(source)
    expected_digest = manifest.get("original_digest")
    managed_digest = relationship_digest_tree(source, sync_id=group_id(key, group))
    legacy_digest = relationship_digest_tree(source, sync_id=group_id(key, group), include_local_policy=True)
    if expected_digest not in (managed_digest, legacy_digest):
        raise SystemExit("Agent install snapshot failed digest verification")
    if ("original_modes" in manifest
            and not modes_match(manifest["original_modes"], execution_modes(source, sync_id=group_id(key, group)))):
        raise SystemExit("Agent install snapshot failed executable permission verification")
    original_id = read_skill_metadata(source).get("sync_id")
    if original_id not in (None, group_id(key, group)):
        raise SystemExit("snapshot metadata.sync_id conflicts with the group")
    if path_is_within(target, source) or path_is_within(source, target):
        raise SystemExit("snapshot and install must not overlap")
    if target.exists():
        validate_install_identity(target, group_id(key, group))
    def restore_provenance() -> bool:
        location = group.get("locations", {}).get(location_id)
        if location is None:
            return False
        previous = location.pop("provenance", None)
        restored = manifest.get("original_provenance")
        if isinstance(restored, dict):
            location["provenance"] = restored
        return previous != location.get("provenance")

    if (target.exists() and relationship_digest_tree(target, sync_id=group_id(key, group)) == managed_digest
            and execution_modes(target, sync_id=group_id(key, group)) == execution_modes(source, sync_id=group_id(key, group))):
        if restore_provenance():
            save_registry(Path(args.state_dir).expanduser().resolve(), registry)
        return finish_mutation(args, registry, {"group": key, "rolled_back_to": args.snapshot,
                                               "pre_rollback_snapshot": None, "status": "already-current"})
    state_dir = Path(args.state_dir).expanduser().resolve()
    undo = None
    if target.exists():
        undo = create_agent_install_snapshot(state_dir, key, agent_id, target,
                                             {"build_id": f"build:{agent_id}", "output_digest": expected_digest,
                                              "original_provenance": group.get("locations", {}).get(location_id, {}).get("provenance")})
    try:
        atomic_install_build(source, target, group_id(key, group), managed_digest,
                             allow_missing_sync_id=original_id is None)
    except (OSError, SystemExit, RelationshipError) as error:
        raise SystemExit(f"{error}; recovery snapshot: {state_dir / 'snapshots' / key / undo if undo else snapshot_dir}") from error
    if undo:
        group.setdefault("snapshots", []).append(undo)
    restore_provenance()
    group["last_rollback"] = {"at": now_iso(), "snapshot": args.snapshot,
                              "pre_rollback_snapshot": undo, "restored_roles": ["local"]}
    save_registry(state_dir, registry)
    return finish_mutation(args, registry, {"group": key, "rolled_back_to": args.snapshot,
                                           "pre_rollback_snapshot": undo, "restored_roles": ["local"]})


def get_group(registry: dict[str, Any], reference: str) -> tuple[str, dict[str, Any]]:
    match = find_group(registry, reference)
    if not match:
        raise SystemExit(f"group not found: {reference}")
    key, group = match
    group.setdefault("sync_id", group_id(key, group))
    group.setdefault("name", group_name(key, group))
    group.setdefault("aliases", [])
    return key, group


def command_rename(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    registry = load_registry(state_dir)
    match = find_group(registry, args.group)
    if not match:
        raise SystemExit(f"group not found: {args.group}")
    old_key, group = match
    # A missing sync_id marks a legacy name-keyed registry that may be
    # migrated. Once a stable ID exists, it is immutable; only the display
    # name may change.
    legacy_group = "sync_id" not in group
    group.setdefault("sync_id", group_id(old_key, group))
    group.setdefault("name", group_name(old_key, group))
    group.setdefault("aliases", [])
    new_id = validate_sync_id(args.to)
    groups = registry.setdefault("groups", {})
    if new_id != old_key and new_id in groups:
        raise SystemExit(f"sync ID already exists: {new_id}")
    if new_id == old_key and not args.name:
        raise SystemExit("rename requires a different --to sync ID or --name")

    old_name = group_name(old_key, group)
    old_id = group_id(old_key, group)
    if not legacy_group and new_id != old_id:
        raise SystemExit(
            f"cannot change immutable sync ID {old_id!r}; use --to {old_id!r} and optionally --name"
        )
    aliases = set(group.get("aliases", []))
    aliases.update({old_key, old_id, old_name})
    aliases.discard(new_id)
    group["sync_id"] = new_id
    group["name"] = args.name or old_name
    group["aliases"] = sorted(alias for alias in aliases if alias)

    if new_id != old_key:
        old_snapshots = state_dir / "snapshots" / old_key
        new_snapshots = state_dir / "snapshots" / new_id
        if old_snapshots.exists():
            if new_snapshots.exists():
                raise SystemExit(f"snapshot destination already exists: {new_snapshots}")
            new_snapshots.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old_snapshots), str(new_snapshots))
        groups.pop(old_key, None)
        groups[new_id] = group

    save_registry(state_dir, registry)
    return finish_mutation(args, registry, {"from": old_key, "group": new_id, "name": group["name"], "sync_id": new_id, "aliases": group["aliases"], "state_dir": str(state_dir)})


def resolve_diff_path(state_dir: Path, group_name: str, group: dict[str, Any], role: str, explicit_path: str | None, snapshot: str | None, current: bool) -> Path:
    selected = [bool(explicit_path), bool(snapshot), current]
    if sum(1 for item in selected if item) != 1:
        raise SystemExit("choose exactly one diff source: explicit path, snapshot, or current")
    if explicit_path:
        return require_skill_dir(str(Path(explicit_path).expanduser().resolve()), "diff-path")
    if snapshot:
        path = state_dir / "snapshots" / group_name / snapshot / role
        if not path.is_dir():
            raise SystemExit(f"snapshot role not found: {snapshot}/{role}")
        return require_skill_dir(str(path), role)
    if role not in group.get("roles", {}):
        raise SystemExit(f"role is not linked: {role}")
    return require_skill_dir(group["roles"][role], role)


def compare_skill_dirs(from_dir: Path, to_dir: Path) -> dict[str, Any]:
    from_files = {p.relative_to(from_dir).as_posix(): p for p in iter_skill_files(from_dir)}
    to_files = {p.relative_to(to_dir).as_posix(): p for p in iter_skill_files(to_dir)}
    added = sorted(set(to_files) - set(from_files))
    removed = sorted(set(from_files) - set(to_files))
    common = sorted(set(from_files) & set(to_files))
    modified_text = []
    modified_binary = []

    for relative in common:
        from_bytes = from_files[relative].read_bytes()
        to_bytes = to_files[relative].read_bytes()
        if from_bytes == to_bytes:
            continue
        try:
            from_text = from_bytes.decode("utf-8").splitlines()
            to_text = to_bytes.decode("utf-8").splitlines()
        except UnicodeDecodeError:
            modified_binary.append(relative)
            continue
        diff_lines = list(difflib.unified_diff(from_text, to_text, fromfile=f"from/{relative}", tofile=f"to/{relative}", lineterm=""))
        modified_text.append({"path": relative, "diff": diff_lines[:400], "truncated": len(diff_lines) > 400})

    return {
        "changed": bool(added or removed or modified_text or modified_binary),
        "added_files": added,
        "removed_files": removed,
        "modified_text_files": modified_text,
        "modified_binary_files": modified_binary,
    }


def summarize_diff(diff: dict[str, Any]) -> dict[str, Any]:
    return {
        "changed": diff["changed"],
        "added_files": diff["added_files"],
        "removed_files": diff["removed_files"],
        "modified_text_files": [item["path"] for item in diff["modified_text_files"]],
        "modified_binary_files": diff["modified_binary_files"],
    }


def choose_source(group: dict[str, Any], current: dict[str, dict[str, str | None]]) -> str:
    version_source = choose_source_by_version_on_mainline(group, current)
    if version_source:
        return version_source

    previous = group.get("last_state", {})
    changed = []
    for role, info in current.items():
        previous_digest = previous.get(role, {}).get("digest")
        if previous_digest and previous_digest != info["digest"]:
            changed.append(role)

    if len(changed) == 1:
        return changed[0]
    if len(changed) > 1:
        raise SystemExit(f"conflict: multiple roles changed since last link/sync: {', '.join(sorted(changed))}; rerun with --source")

    if len({info["digest"] for info in current.values()}) > 1:
        raise SystemExit("conflict: divergent copies have no verified unique source; inspect diff/status and rerun with --source")
    return "repo" if "repo" in current else sorted(current)[0]


def choose_source_by_version_on_mainline(group: dict[str, Any], current: dict[str, dict[str, str | None]]) -> str | None:
    repo_path = group.get("roles", {}).get("repo")
    if not repo_path:
        return None
    repo_dir = Path(str(repo_path))
    current_branch = git_current_branch(repo_dir)
    default_branch = git_default_branch(repo_dir)
    if not default_branch or current_branch != default_branch:
        return None

    if len({info.get("version") for info in current.values()}) <= 1:
        return None

    if len({info["digest"] for info in current.values()}) == 1:
        return "repo"
    evidence = {role: {"version": info.get("version"), "digest": info.get("digest"),
                       "path": info.get("path"), "source": info.get("source")}
                for role, info in current.items()}
    raise SystemExit(
        "conflict: version order does not establish release provenance or content freshness; "
        "inspect the differences and rerun with --source: " + json.dumps(evidence, sort_keys=True)
    )


def parse_version(value: str | None) -> tuple[int, int, int, int, tuple[tuple[int, int | str], ...]] | None:
    if not value:
        return None
    version = value.strip().split("+", 1)[0]
    match = re.fullmatch(r"v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-(.+))?", version)
    if not match:
        return None
    major, minor, patch, prerelease = match.groups()
    prerelease_parts = tuple(split_version_suffix(prerelease or ""))
    release_rank = 1 if not prerelease_parts else 0
    return (int(major), int(minor or 0), int(patch or 0), release_rank, prerelease_parts)


def split_version_suffix(value: str) -> list[tuple[int, int | str]]:
    if not value:
        return []
    parts = value.split(".")
    if any(not part for part in parts):
        return []
    return [(0, int(part)) if part.isdigit() else (1, part) for part in parts]


def command_relationships(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser().resolve()
    project_root = relationship_project_root(args)
    registry = load_registry(state_dir)
    try:
        report, paths = generate_and_write(
            project_root=project_root,
            state_dir=state_dir,
            registry=registry,
            local_root_args=args.local_root,
            project_args=args.project,
            output_dir=Path(args.output_dir).expanduser().absolute() if args.output_dir else None,
            output_format=args.format,
        )
    except RelationshipError as error:
        raise SystemExit(str(error)) from error
    retired: dict[str, list[dict[str, Any]]] = {"retired_installs": [], "orphaned_installs": []}
    for registered_group in registry.get("groups", {}).values():
        if isinstance(registered_group, dict):
            state = retired_install_state(registered_group)
            retired["retired_installs"].extend(state["retired_installs"])
            retired["orphaned_installs"].extend(state["orphaned_installs"])
    result = {
        "report_status": "fresh",
        "report_paths": paths,
        "input_fingerprint": report["input_fingerprint"],
        "summary": report["summary"],
        "retired_installs": retired["retired_installs"],
        "orphaned_installs": retired["orphaned_installs"],
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.strict:
        non_clean = any(
            status not in {"synced", "project-only"}
            for skill in report["skills"]
            for status in skill["statuses"]
        ) or bool(report["issues"] or report["unlinked_local_skills"] or retired["orphaned_installs"])
        return 2 if non_clean else 0
    return 0


def validate_location_identity(
    registry: dict[str, Any],
    sync_id: str,
    candidate_path: Path,
) -> None:
    candidate = candidate_path.expanduser().absolute()
    for key, group in registry.get("groups", {}).items():
        if not isinstance(group, dict):
            continue
        other_sync_id = group_id(key, group)
        raw_paths = list(group.get("roles", {}).values())
        raw_paths.extend(
            location.get("path")
            for location in group.get("locations", {}).values()
            if isinstance(location, dict) and location.get("path")
        )
        for raw_path in raw_paths:
            existing = Path(str(raw_path)).expanduser().absolute()
            if other_sync_id != sync_id and paths_refer_to_same_location(candidate, existing):
                raise SystemExit(
                    f"location path is already registered to {other_sync_id!r}: {candidate}"
                )
            if (
                path_is_within(candidate, existing) or path_is_within(existing, candidate)
            ) and not paths_refer_to_same_location(candidate, existing):
                raise SystemExit(
                    f"registered Skill location paths must not be nested: {candidate}, {existing}"
                )


def validate_group_role_locations(registry: dict[str, Any], sync_id: str, group: dict[str, Any]) -> None:
    """Protect explicit locations as well as legacy roles before role mutations."""
    for path in group.get("roles", {}).values():
        validate_location_identity(registry, sync_id, Path(path))


def compatible_derived_from(agent_id: str, value: object) -> bool:
    if not isinstance(value, str):
        return False
    exact = f"build:{agent_id}"
    return value == exact or value.startswith(f"{exact}:")


def same_path_location_ids(locations: dict[str, Any], path: Path, skip_id: str) -> list[str]:
    matches: list[str] = []
    for location_id, recorded in locations.items():
        if location_id == skip_id or not isinstance(recorded, dict) or not recorded.get("path"):
            continue
        if paths_refer_to_same_location(path, Path(str(recorded["path"]))):
            matches.append(location_id)
    return matches


def preserved_derived_from(recorded: dict[str, Any] | None, agent_id: str) -> str:
    if (
        isinstance(recorded, dict)
        and recorded.get("kind") == "local"
        and recorded.get("agent_id") == agent_id
        and compatible_derived_from(agent_id, recorded.get("derived_from"))
    ):
        return str(recorded["derived_from"])
    return f"build:{agent_id}"


def rewrite_agent_install_snapshots(
    state_dir: Path,
    group_key: str,
    *,
    old_agent: str,
    new_agent: str,
    old_path: Path,
    new_path: Path,
    changes: list[tuple[Path, bytes, Path, Path, bool]] | None = None,
) -> list[str]:
    if not isinstance(old_agent, str) or not SYNC_ID.fullmatch(old_agent):
        return []
    if not isinstance(new_agent, str) or not SYNC_ID.fullmatch(new_agent):
        raise SystemExit("invalid Agent ID for snapshot rewrite")
    snapshots_dir = state_dir / "snapshots" / group_key
    if not snapshots_dir.is_dir():
        return []
    old_original = normalized_absolute(old_path)
    new_original = normalized_absolute(new_path)
    matches: list[tuple[Path, Path, dict[str, Any], Path, Path, bytes]] = []
    for snapshot_dir in sorted(path for path in snapshots_dir.iterdir() if path.is_dir()):
        if snapshot_dir.is_symlink():
            continue
        manifest_path = snapshot_dir / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or manifest.get("operation") != "repair-agent-install":
            continue
        if manifest.get("group") != group_key or manifest.get("agent_id") != old_agent:
            continue
        if manifest.get("original_path") != old_original:
            continue
        old_payload = snapshot_dir / f"local-{old_agent}"
        new_payload = snapshot_dir / f"local-{new_agent}"
        if not old_payload.is_dir():
            raise SystemExit(
                f"cannot rewrite snapshot {snapshot_dir.name}: missing payload local-{old_agent}"
            )
        if old_agent != new_agent and new_payload.exists() and not paths_refer_to_same_location(old_payload, new_payload):
            raise SystemExit(
                f"cannot rewrite snapshot {snapshot_dir.name}: payload local-{new_agent} already exists"
            )
        matches.append((
            snapshot_dir,
            manifest_path,
            manifest,
            old_payload,
            new_payload,
            manifest_path.read_bytes(),
        ))

    # Preflight every matching snapshot before changing any one of them. The
    # registry is still unchanged at this point, so a malformed later snapshot
    # must not leave earlier snapshots half-retagged.
    rewritten: list[str] = []
    moved: list[tuple[Path, Path]] = []
    written: list[tuple[Path, bytes]] = []
    changes_start = len(changes) if changes is not None else 0
    try:
        for snapshot_dir, manifest_path, manifest, old_payload, new_payload, original_bytes in matches:
            moved_here = False
            if old_agent != new_agent and not paths_refer_to_same_location(old_payload, new_payload):
                old_payload.rename(new_payload)
                moved.append((old_payload, new_payload))
                moved_here = True
            if manifest.get("agent_id") == new_agent and manifest.get("original_path") == new_original:
                continue
            written.append((manifest_path, original_bytes))
            manifest["agent_id"] = new_agent
            manifest["original_path"] = new_original
            if changes is not None:
                changes.append((manifest_path, original_bytes, old_payload, new_payload, moved_here))
            manifest_path.write_text(
                json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            rewritten.append(snapshot_dir.name)
    except BaseException as error:
        restore_failures: list[str] = []
        for manifest_path, original_bytes in reversed(written):
            try:
                manifest_path.write_bytes(original_bytes)
            except OSError as restore_error:
                restore_failures.append(f"restore {manifest_path}: {restore_error}")
        for old_payload, new_payload in reversed(moved):
            try:
                if new_payload.exists() and not old_payload.exists():
                    new_payload.rename(old_payload)
            except OSError as restore_error:
                restore_failures.append(f"restore {new_payload}: {restore_error}")
        if restore_failures:
            # The caller retries this same undo log. Dropping it here would
            # leave an already rewritten snapshot after the failed replace.
            raise OSError(str(error)) from OSError("; ".join(restore_failures))
        if changes is not None:
            del changes[changes_start:]
        raise
    return rewritten


def restore_agent_install_snapshot_rewrites(
    changes: list[tuple[Path, bytes, Path, Path, bool]],
) -> None:
    """Undo snapshot retagging when the accompanying registry commit fails."""
    failures: list[str] = []
    for manifest_path, original_bytes, old_payload, new_payload, moved in reversed(changes):
        try:
            manifest_path.write_bytes(original_bytes)
        except OSError as error:
            failures.append(f"restore {manifest_path}: {error}")
        if moved:
            try:
                if new_payload.exists() and not old_payload.exists():
                    new_payload.rename(old_payload)
            except OSError as error:
                failures.append(f"restore {new_payload}: {error}")
    if failures:
        raise OSError("; ".join(failures))


def retired_install_records(group: dict[str, Any]) -> list[dict[str, Any]]:
    """Return well-formed retired install records; malformed entries are ignored."""
    records = group.get("retired_installs")
    if not isinstance(records, list):
        return []
    return [
        dict(record) for record in records
        if isinstance(record, dict)
        and isinstance(record.get("path"), str) and record["path"]
        and isinstance(record.get("agent_id"), str) and record["agent_id"]
    ]


def registered_local_install_paths(group: dict[str, Any]) -> list[Path]:
    """Every path this group still manages for a local Agent install."""
    paths: list[Path] = []
    locations = group.get("locations")
    if isinstance(locations, dict):
        for location in locations.values():
            if isinstance(location, dict) and location.get("kind") == "local" and location.get("path"):
                paths.append(Path(str(location["path"])))
    roles = group.get("roles")
    if isinstance(roles, dict) and roles.get("local"):
        paths.append(Path(str(roles["local"])))
    return paths


def retired_install_is_registered(group: dict[str, Any], path: Path) -> bool:
    return any(
        paths_refer_to_same_location(path, registered)
        for registered in registered_local_install_paths(group)
    )


def record_retired_install(
    group: dict[str, Any], location_id: str, agent_id: str, path: Path, retired_at: str,
) -> None:
    """Record a path the group no longer manages so it can be reported and pruned."""
    records = [
        record for record in retired_install_records(group)
        if not paths_refer_to_same_location(Path(record["path"]), path)
    ]
    records.append({
        "location_id": location_id,
        "agent_id": agent_id,
        "path": normalized_absolute(path),
        "retired_at": retired_at,
        "reason": "location-path-replaced",
    })
    group["retired_installs"] = records


def drop_reregistered_retired_installs(group: dict[str, Any]) -> None:
    """Forget retired records whose path is registered again."""
    kept = [
        record for record in retired_install_records(group)
        if not retired_install_is_registered(group, Path(record["path"]))
    ]
    if kept:
        group["retired_installs"] = kept
    else:
        group.pop("retired_installs", None)


def retired_install_state(group: dict[str, Any]) -> dict[str, Any]:
    """Describe retired installs and the ones that still exist on disk."""
    retired: list[dict[str, Any]] = []
    orphaned: list[dict[str, Any]] = []
    for record in retired_install_records(group):
        path = Path(record["path"])
        entry = dict(record)
        entry["registered"] = retired_install_is_registered(group, path)
        entry["exists"] = bool(path.exists() or path.is_symlink())
        retired.append(entry)
        if entry["exists"] and not entry["registered"]:
            orphaned.append(entry)
    return {
        "retired_installs": retired,
        "retired_paths": [entry["path"] for entry in retired],
        "orphaned_installs": orphaned,
    }


def create_retired_install_snapshot(
    state_dir: Path, group_key: str, agent_id: str, source: Path, retired_at: str | None,
) -> str:
    """Snapshot a retired install before it is deleted."""
    validate_install_directory(source)
    if path_is_within(state_dir, source) or path_is_within(source, state_dir):
        raise SystemExit("snapshot state and Agent install must not overlap")
    if not SYNC_ID.fullmatch(group_key) or not SYNC_ID.fullmatch(agent_id):
        raise SystemExit("invalid Agent snapshot group or Agent ID")
    base = utc_snapshot_id()
    snapshot_id = f"{base}-retired"
    snapshot_dir = state_dir / "snapshots" / group_key / snapshot_id
    sequence = 2
    while snapshot_dir.exists():
        snapshot_id = f"{base}-retired-{sequence}"
        snapshot_dir = state_dir / "snapshots" / group_key / snapshot_id
        sequence += 1
    snapshot_dir.mkdir(parents=True, exist_ok=False)
    try:
        copy_skill_tree(source, snapshot_dir / f"local-{agent_id}", group_key)
        manifest = {
            "group": group_key,
            "created_at": now_iso(),
            "operation": "prune-retired-install",
            "agent_id": agent_id,
            "original_path": normalized_absolute(source),
            "original_digest": relationship_digest_tree(source, sync_id=group_key),
            "original_modes": execution_modes(source, sync_id=group_key),
            "retired_at": retired_at,
        }
        (snapshot_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        if relationship_digest_tree(snapshot_dir / f"local-{agent_id}", sync_id=group_key) != manifest["original_digest"]:
            raise SystemExit("retired install snapshot failed digest verification")
        if execution_modes(snapshot_dir / f"local-{agent_id}", sync_id=group_key) != manifest["original_modes"]:
            raise SystemExit("retired install snapshot failed executable permission verification")
        return snapshot_id
    except BaseException:
        shutil.rmtree(snapshot_dir, ignore_errors=True)
        raise


def validate_install_state(state_dir: Path, target: Path) -> None:
    if path_is_within(state_dir, target) or path_is_within(target, state_dir):
        raise SystemExit("snapshot state and Agent install must not overlap")


def plan_retired_installs(
    state_dir: Path, group_key: str, group: dict[str, Any],
    project_root: Path | None = None, *, registry: dict[str, Any] | None = None,
    pending: Path | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Preflight all removals, including a target about to be registered."""
    active = [Path(path) for owner in (registry or {"groups": {group_key: group}})["groups"].values()
              for path in [*owner.get("roles", {}).values(),
                           *(loc["path"] for loc in owner.get("locations", {}).values())]]
    if pending is not None:
        active.append(pending)
    skipped: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    # Classify every record before the first mutation, so a rejected record can
    # never leave an earlier one deleted without a report.
    for record in retired_install_records(group):
        path = Path(record["path"])
        if retired_install_is_registered(group, path) or (
            pending is not None and paths_refer_to_same_location(path, pending)
        ):
            skipped.append({**record, "skip_reason": "registered-again"})
            continue
        if not (path.exists() or path.is_symlink()):
            skipped.append({**record, "skip_reason": "absent"})
            continue
        if path.is_symlink() or not path.is_dir():
            raise SystemExit(f"refusing to prune a non-directory or symbolic-link retired install: {path}")
        if project_root is not None and (
            path_is_within(path, project_root) or path_is_within(project_root, path)
        ):
            raise SystemExit(f"refusing to prune a retired install that overlaps the portable project: {path}")
        if not (path / "SKILL.md").is_file():
            raise SystemExit(f"refusing to prune a retired path without SKILL.md: {path}")
        if read_skill_metadata(path).get("sync_id") != group_key:
            raise SystemExit(f"refusing to prune a retired path for another Skill identity: {path}")
        validate_install_state(state_dir, path)
        validate_install_directory(path)
        if not SYNC_ID.fullmatch(record["agent_id"]) or not SYNC_ID.fullmatch(group_key):
            raise SystemExit("invalid Agent snapshot group or Agent ID")
        if any(path_is_within(path, other) or path_is_within(other, path)
               for other in active + [Path(item["path"]) for item in candidates]):
            raise SystemExit(f"retired install would overlap a managed or retired location: {path}")
        candidates.append(record)
    return candidates, skipped


def prune_retired_installs(
    state_dir: Path, group_key: str, group: dict[str, Any],
    project_root: Path | None = None, *, registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Delete orphaned retired installs after a snapshot; nothing else is removed."""
    candidates, skipped = plan_retired_installs(state_dir, group_key, group, project_root, registry=registry)
    pruned: list[dict[str, Any]] = []
    for record in candidates:
        path = Path(record["path"])
        snapshot_id = create_retired_install_snapshot(
            state_dir, group_key, str(record["agent_id"]), path, record.get("retired_at"),
        )
        shutil.rmtree(path)
        pruned.append({**record, "snapshot": snapshot_id})
    group.pop("retired_installs", None)
    return {
        "pruned_installs": pruned,
        "skipped_retired_installs": skipped,
        "pruned_paths": [entry["path"] for entry in pruned],
    }


def command_link_location(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser().resolve()
    registry_path = state_dir / "registry.json"
    registry_before = registry_path.read_bytes() if registry_path.exists() else None
    registry = load_registry(state_dir)
    key, group = get_group(registry, args.group)
    sync_id = group_id(key, group)
    path = Path(args.path).expanduser().absolute()
    validate_location_identity(registry, sync_id, path)
    if path.exists():
        skill_dir = require_skill_dir(str(path), args.location_id)
        metadata = read_skill_metadata(skill_dir)
        actual_sync_id = metadata.get("sync_id")
        if actual_sync_id and actual_sync_id != sync_id:
            raise SystemExit(
                f"location metadata.sync_id {actual_sync_id!r} does not match group {sync_id!r}"
            )
        if not actual_sync_id and args.kind != "local":
            raise SystemExit("project and external locations must define metadata.sync_id")

    if args.kind == "project" and not args.project_id:
        raise SystemExit("--project-id is required for project locations")
    if args.kind == "local" and not args.agent_id:
        raise SystemExit("--agent-id is required for local locations")
    if args.kind == "external" and not args.source_id:
        raise SystemExit("--source-id is required for external locations")

    location: dict[str, Any] = {
        "kind": args.kind,
        "path": normalized_absolute(path),
    }
    if args.kind == "project":
        location["project_id"] = args.project_id
        project = registry.setdefault("projects", {}).setdefault(args.project_id, {})
        roots = set(project.get("skill_roots", []))
        roots.add(normalized_absolute(path.parent))
        project["skill_roots"] = sorted(roots)
        if args.adapter_root:
            adapter_root = Path(args.adapter_root).expanduser().absolute()
            project["adapter_root"] = normalized_absolute(adapter_root)
    elif args.kind == "local":
        adapters, roots = adapter_roots_for_project(args)
        validate_agent_target(args.agent_id, path, adapters, roots)
        validate_install_state(state_dir, path)
        if args.derived_from and not compatible_derived_from(args.agent_id, args.derived_from):
            raise SystemExit("derived_from must reference the same Agent build")
        location["agent_id"] = args.agent_id
        location["derived_from"] = args.derived_from or f"build:{args.agent_id}"
    else:
        location["source_id"] = args.source_id

    locations = group.setdefault("locations", {})
    if not isinstance(locations, dict):
        raise SystemExit("malformed locations registry; refusing mutation")
    malformed_location_ids = sorted(
        str(location_id)
        for location_id, recorded in locations.items()
        if not isinstance(recorded, dict)
    )
    if malformed_location_ids:
        raise SystemExit(
            "malformed location record(s); refusing mutation: "
            + ", ".join(malformed_location_ids)
        )
    existing = locations.get(args.location_id)
    if (isinstance(existing, dict) and existing.get("kind") == "local"
            and existing.get("agent_id") == args.agent_id
            and existing.get("path") == location.get("path") and "provenance" in existing):
        location["provenance"] = existing["provenance"]
    replace = bool(getattr(args, "replace", False))
    same_path_ids = same_path_location_ids(locations, path, args.location_id)
    if args.kind == "local" and not args.derived_from:
        location["derived_from"] = preserved_derived_from(existing, args.agent_id)
    if existing and existing != location and not replace:
        raise SystemExit(
            f"location ID already exists with different data: {args.location_id}; "
            "rerun with --replace to update the registered Agent identity"
        )
    if same_path_ids and not replace:
        raise SystemExit(
            f"path is already registered as {same_path_ids[0]!r}; "
            "retire that location before registering another Agent, or rerun with "
            "--replace to migrate the same Agent to this path"
        )

    sources: list[tuple[str, dict[str, Any]]] = []
    if existing:
        sources.append((args.location_id, existing))
    for location_id in same_path_ids:
        recorded = locations.get(location_id)
        if isinstance(recorded, dict):
            sources.append((location_id, recorded))

    rewritten_snapshot_ids: list[str] = []
    snapshot_changes: list[tuple[Path, bytes, Path, Path, bool]] = []
    retired: list[str] = []
    if replace:
        for _, recorded in sources:
            if recorded.get("kind") != args.kind:
                raise SystemExit("--replace cannot change location kind")
            recorded_path = Path(str(recorded["path"])) if recorded.get("path") else None
            same_path = bool(recorded_path and paths_refer_to_same_location(path, recorded_path))
            if args.kind == "local":
                if recorded.get("agent_id") != args.agent_id:
                    old_agent = recorded.get("agent_id")
                    old_root = any(
                        root.get("agent_id") == old_agent
                        and path_is_within(path, Path(str(root["path"])))
                        for root in roots
                        if root.get("path")
                    )
                    if not same_path or old_root:
                        raise SystemExit(
                            "--replace cannot change agent_id on a shared or moved path; "
                            "register the other Agent at its own path"
                        )
            else:
                if not same_path:
                    raise SystemExit("--replace cannot change the registered path")
                if args.kind == "project" and recorded.get("project_id") != args.project_id:
                    raise SystemExit("--replace cannot change project_id")
                if args.kind == "external" and recorded.get("source_id") != args.source_id:
                    raise SystemExit("--replace cannot change source_id")
            if (same_path and args.kind == "local" and recorded.get("agent_id") == args.agent_id
                    and "provenance" in recorded):
                location["provenance"] = recorded["provenance"]
        if args.kind == "local" and not args.derived_from:
            for _, recorded in sources:
                if (
                    recorded.get("agent_id") == args.agent_id
                    and compatible_derived_from(args.agent_id, recorded.get("derived_from"))
                ):
                    location["derived_from"] = str(recorded["derived_from"])
                    break
        for location_id, recorded in sources:
            if location_id != args.location_id:
                retired.append(location_id)
            elif args.kind == "local" and recorded.get("path"):
                old = Path(recorded["path"])
                if not paths_refer_to_same_location(path, old):
                    record_retired_install(group, location_id, args.agent_id, old, now_iso())
        roles = group.get("roles")
        if args.kind == "local" and isinstance(roles, dict) and roles.get("local"):
            legacy_local = Path(str(roles["local"]))
            moved_from_legacy = any(
                recorded.get("path")
                and paths_refer_to_same_location(legacy_local, Path(str(recorded["path"])))
                and not paths_refer_to_same_location(legacy_local, path)
                for _, recorded in sources
                if recorded.get("kind") == "local" and recorded.get("agent_id") == args.agent_id
            )
            # roles.local is one shared pointer. Moving it drops any other Agent
            # that still resolves the old path, and role rollback follows the pointer.
            if (
                moved_from_legacy
                and not other_agent_resolves_path(group, legacy_local, roots, args.agent_id)
                and not other_agent_root_contains_path(path, roots, args.agent_id)
            ):
                roles["local"] = normalized_absolute(path)

    locations[args.location_id] = location
    for location_id in retired:
        locations.pop(location_id, None)
    drop_reregistered_retired_installs(group)
    # Validate the resulting registry, including the newly retired path,
    # before rewriting snapshots or persisting the replacement.
    if getattr(args, "prune_retired", False):
        plan_retired_installs(state_dir, key, group, relationship_project_root(args), registry=registry)
    if replace:
        try:
            for location_id, recorded in sources:
                if recorded.get("kind") == "local" and recorded.get("agent_id") and recorded.get("path"):
                    rewritten_snapshot_ids.extend(rewrite_agent_install_snapshots(
                        state_dir, key,
                        old_agent=str(recorded["agent_id"]),
                        new_agent=str(args.agent_id),
                        old_path=Path(str(recorded["path"])),
                        new_path=path,
                        changes=snapshot_changes,
                    ))
        except BaseException as error:
            if snapshot_changes:
                try:
                    restore_agent_install_snapshot_rewrites(snapshot_changes)
                except OSError as restore_error:
                    raise SystemExit(
                        f"{error}; mutation rollback failed: {restore_error}"
                    ) from error
            raise
    registry["schema_version"] = max(2, int(registry.get("schema_version", 1)))
    operation_at = now_iso()
    group["updated_at"] = operation_at
    try:
        save_registry(state_dir, registry)
    except BaseException as error:
        rollback_failures: list[str] = []
        if snapshot_changes:
            try:
                restore_agent_install_snapshot_rewrites(snapshot_changes)
            except OSError as restore_error:
                rollback_failures.append(str(restore_error))
        try:
            if registry_before is None:
                if registry_path.exists():
                    registry_path.unlink()
            else:
                registry_path.write_bytes(registry_before)
        except OSError as restore_error:
            rollback_failures.append(f"restore {registry_path}: {restore_error}")
        if rollback_failures:
            raise SystemExit(
                f"{error}; mutation rollback failed: {'; '.join(rollback_failures)}"
            ) from error
        raise
    return finish_mutation(args, registry, {
        "group": key,
        "sync_id": sync_id,
        "location_id": args.location_id,
        "location": location,
        "retired_location_ids": retired,
        "rewritten_snapshot_ids": sorted(set(rewritten_snapshot_ids)),
        "replaced": bool((existing and existing != location) or retired),
        "updated_at": operation_at,
    }, group=group, key=key)


def command_unlink_location(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser().resolve()
    registry = load_registry(state_dir)
    key, group = get_group(registry, args.group)
    locations = group.get("locations", {})
    if not isinstance(locations, dict):
        raise SystemExit("malformed locations registry; refusing mutation")
    if args.location_id not in locations:
        raise SystemExit(f"location ID not found: {args.location_id}")
    removed = locations.pop(args.location_id)
    operation_at = now_iso()
    group["updated_at"] = operation_at
    registry["schema_version"] = max(2, int(registry.get("schema_version", 1)))
    save_registry(state_dir, registry)
    return finish_mutation(args, registry, {
        "group": key,
        "sync_id": group_id(key, group),
        "location_id": args.location_id,
        "removed_location": removed,
        "updated_at": operation_at,
    })


def explicit_agent_install_paths(
    group: dict[str, Any],
    agent_id: str,
) -> list[Path]:
    paths: list[Path] = []
    for location in group.get("locations", {}).values():
        if (
            isinstance(location, dict)
            and location.get("kind") == "local"
            and location.get("agent_id") == agent_id
            and location.get("path")
        ):
            paths.append(Path(str(location["path"])).expanduser().absolute())
    return paths


def agent_resolves_path_without_legacy_role(
    group: dict[str, Any],
    agent_id: str,
    path: Path,
    roots: list[dict[str, Any]],
) -> bool:
    explicit = explicit_agent_install_paths(group, agent_id)
    if explicit:
        return any(paths_refer_to_same_location(path, candidate) for candidate in explicit)
    return any(
        root.get("agent_id") == agent_id
        and root.get("path")
        and path_is_within(path, Path(str(root["path"])))
        for root in roots
    )


def agent_root_contains_path(
    agent_id: str,
    path: Path,
    roots: list[dict[str, Any]],
) -> bool:
    return any(
        root.get("agent_id") == agent_id
        and root.get("path")
        and path_is_within(path, Path(str(root["path"])))
        for root in roots
    )


def agent_uses_legacy_role(
    group: dict[str, Any],
    agent_id: str,
    path: Path,
    roots: list[dict[str, Any]],
) -> bool:
    return not explicit_agent_install_paths(group, agent_id) and agent_root_contains_path(
        agent_id, path, roots
    )


def adapter_roots_for_project(args: argparse.Namespace) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        adapters, issues = load_adapters(relationship_project_root(args), [])
    except RelationshipError as error:
        raise SystemExit(str(error)) from error
    if issues:
        raise SystemExit("cannot safely determine Agent install roots: "
                         + "; ".join(issue["message"] for issue in issues))
    preferences = agent_root_preferences(adapters)
    roots = []
    for adapter in adapters:
        agent_id = adapter["id"]
        compatibility = [
            root
            for root in preferences.get(agent_id, {}).get("compatibility", [])
            if root.get("path")
        ]
        for root in adapter["local_skill_roots"]:
            if not root.get("path"):
                continue
            shared = any(
                paths_refer_to_same_location(Path(str(root["path"])), Path(str(candidate["path"])))
                for candidate in compatibility
            )
            roots.append({**root, "agent_id": agent_id, "shared": shared})
    return adapters, roots


def validate_agent_location_slot(
    group: dict[str, Any],
    location_id: str,
    agent_id: str,
    target: Path,
) -> None:
    """Ensure neither location_id nor target path is owned by another record."""
    locations = group.get("locations", {})
    if not isinstance(locations, dict):
        raise SystemExit("malformed locations registry; refusing mutation")
    if location_id in locations:
        recorded = locations[location_id]
        recorded_path = (
            Path(str(recorded["path"])).expanduser().absolute()
            if isinstance(recorded, dict) and recorded.get("path")
            else None
        )
        if (
            not isinstance(recorded, dict)
            or recorded.get("kind") != "local"
            or recorded.get("agent_id") != agent_id
            or recorded_path is None
            or not paths_refer_to_same_location(target, recorded_path)
        ):
            raise SystemExit(
                f"location ID {location_id!r} is already registered to a different target or Agent; "
                "resolve it with link-location first"
            )
    conflicting_ids = same_path_location_ids(locations, target, location_id)
    if conflicting_ids:
        raise SystemExit(
            f"target path is already registered as {conflicting_ids[0]!r}; "
            "retire or retarget that location first"
        )


def refuse_portable_sync_to_agent_install(
    args: argparse.Namespace,
    group: dict[str, Any],
    current: dict[str, dict[str, Any]],
    source_role: str,
) -> None:
    if source_role != "repo":
        return
    _, roots = adapter_roots_for_project(args)
    explicit_local_entries: list[tuple[Path, str | None]] = [
        (
            Path(str(location["path"])).expanduser().absolute(),
            str(location["agent_id"]).strip() if isinstance(location.get("agent_id"), str) and location["agent_id"].strip() else None,
        )
        for location in group.get("locations", {}).values()
        if isinstance(location, dict)
        and location.get("kind") == "local"
        and location.get("path")
    ]
    for role, info in current.items():
        if role == source_role:
            continue
        target = Path(str(info["path"])).expanduser().resolve()
        matching_entries = [
            owner
            for owner_path, owner in explicit_local_entries
            if paths_refer_to_same_location(target, owner_path)
        ]
        is_explicit_local = bool(matching_entries)
        registered_owners = sorted({owner for owner in matching_entries if owner})
        matching_agents = sorted({
            root["agent_id"]
            for root in roots
            if path_is_within(target, Path(root["path"]))
        })
        if is_explicit_local or matching_agents:
            valid_owners = [
                owner
                for owner in registered_owners
                if not matching_agents or owner in matching_agents
            ]
            if len(valid_owners) == 1:
                agent_hint = valid_owners[0]
            elif len(matching_agents) == 1:
                agent_hint = matching_agents[0]
            elif is_explicit_local and not matching_agents:
                agent_hint = "the registered Agent"
            else:
                agent_hint = "the intended Agent"
            raise SystemExit(
                f"refusing portable repo sync into Agent install role {role!r}: {target}; "
                f"build {agent_hint} and use repair-agent-install instead"
            )


def agent_install_candidates(
    group: dict[str, Any],
    agent_id: str,
    roots: list[dict[str, Any]],
) -> list[tuple[str, Path]]:
    matches = [
        (str(location_id), Path(str(location["path"])).expanduser().absolute())
        for location_id, location in group.get("locations", {}).items()
        if isinstance(location, dict)
        and location.get("kind") == "local"
        and location.get("agent_id") == agent_id
        and location.get("path")
    ]
    legacy_local = group.get("roles", {}).get("local")
    if legacy_local:
        path = Path(str(legacy_local)).expanduser().absolute()
        belongs = agent_root_contains_path(agent_id, path, roots)
        same_as_explicit = any(
            paths_refer_to_same_location(path, candidate) for _, candidate in matches
        )
        other_explicit_owner = any(
            isinstance(location, dict)
            and location.get("path")
            and not (location.get("kind") == "local" and location.get("agent_id") == agent_id)
            and paths_refer_to_same_location(
                path, Path(str(location["path"])).expanduser().absolute()
            )
            for location in group.get("locations", {}).values()
        )
        shared_by_other_agent = other_explicit_owner or any(
            agent_uses_legacy_role(group, other_agent, path, roots)
            for other_agent in {
                str(root.get("agent_id"))
                for root in roots
                if root.get("agent_id") and root.get("agent_id") != agent_id
            }
        )
        if belongs and not same_as_explicit and not shared_by_other_agent:
            matches.append((f"local:{agent_id}", path))
    return matches


def other_agent_resolves_path(
    group: dict[str, Any],
    path: Path,
    roots: list[dict[str, Any]],
    agent_id: str,
) -> bool:
    others = sorted({
        root["agent_id"]
        for root in roots
        if root.get("agent_id") and root["agent_id"] != agent_id
    })
    for other in others:
        if agent_resolves_path_without_legacy_role(group, other, path, roots):
            return True
    return False


def other_agent_root_contains_path(
    path: Path,
    roots: list[dict[str, Any]],
    agent_id: str,
) -> bool:
    return any(
        root.get("agent_id") != agent_id
        and root.get("path")
        and path_is_within(path, Path(str(root["path"])))
        for root in roots
    )


def registered_agent_install(
    group: dict[str, Any],
    agent_id: str,
    roots: list[dict[str, Any]],
) -> tuple[str, Path]:
    matches = agent_install_candidates(group, agent_id, roots)
    if not matches:
        raise SystemExit(f"no registered local install for Agent {agent_id!r}")
    if len(matches) > 1 and not all(paths_refer_to_same_location(matches[0][1], match[1]) for match in matches[1:]):
        raise SystemExit(f"multiple registered local installs for Agent {agent_id!r}; select one with link-location first")
    return matches[0]


def portable_skill_name(project_root: Path, sync_id: str) -> str | None:
    skills_root = project_root / "skills"
    if not skills_root.is_dir():
        return None
    matches = [
        candidate.name
        for candidate in sorted(skills_root.iterdir())
        if candidate.is_dir()
        and (candidate / "SKILL.md").is_file()
        and read_skill_metadata(candidate).get("sync_id") == sync_id
    ]
    return matches[0] if len(matches) == 1 else None


def preferred_native_install(
    agent_id: str,
    skill_name: str,
    roots: list[dict[str, Any]],
) -> tuple[str, Path]:
    """Choose an Agent's native root for a new install; shared roots are fallback only."""
    agent_roots = [
        root
        for root in roots
        if root.get("agent_id") == agent_id
        and root.get("path")
        and root.get("status") in (None, "resolved")
    ]
    native = [Path(str(root["path"])) for root in agent_roots if not root.get("shared")]
    if len(native) == 1:
        return f"local:{agent_id}", native[0] / skill_name
    if len(native) > 1:
        raise SystemExit(
            f"multiple native install roots for Agent {agent_id!r}; "
            "register the install explicitly with link-location first"
        )
    if any(root.get("shared") for root in agent_roots):
        raise SystemExit(
            f"Agent {agent_id!r} only declares shared compatibility root(s); "
            "register the install explicitly with link-location first"
        )
    raise SystemExit(f"no registered local install for Agent {agent_id!r}")


def resolve_agent_install_target(
    group: dict[str, Any],
    key: str,
    agent_id: str,
    project_root: Path,
    roots: list[dict[str, Any]],
) -> tuple[str, Path]:
    if agent_install_candidates(group, agent_id, roots):
        return registered_agent_install(group, agent_id, roots)
    sync_id = group_id(key, group)
    skill_name = portable_skill_name(project_root, sync_id)
    if not skill_name or not SYNC_ID.fullmatch(skill_name):
        raise SystemExit("automatic installation requires a unique portable Skill source")
    location_id, target = preferred_native_install(agent_id, skill_name, roots)
    locations = group.get("locations", {})
    if not isinstance(locations, dict):
        raise SystemExit("malformed locations registry; refusing mutation")
    if (location_id in locations or same_path_location_ids(locations, target, location_id)
            or any(paths_refer_to_same_location(target, Path(path)) for path in group.get("roles", {}).values())):
        raise SystemExit(
            f"location ID {location_id!r} or its target is already registered; "
            "register the install explicitly with link-location first"
        )
    return location_id, target


def create_agent_install_snapshot(
    state_dir: Path,
    group_key: str,
    agent_id: str,
    local_path: Path,
    build: dict[str, Any],
) -> str:
    validate_install_directory(local_path)
    if path_is_within(state_dir, local_path) or path_is_within(local_path, state_dir):
        raise SystemExit("snapshot state and Agent install must not overlap")
    if not SYNC_ID.fullmatch(group_key) or not SYNC_ID.fullmatch(agent_id):
        raise SystemExit("invalid Agent snapshot group or Agent ID")
    base = utc_snapshot_id()
    snapshot_id = base
    snapshot_dir = state_dir / "snapshots" / group_key / snapshot_id
    sequence = 2
    while snapshot_dir.exists():
        snapshot_id = f"{base}-{sequence}"
        snapshot_dir = state_dir / "snapshots" / group_key / snapshot_id
        sequence += 1
    snapshot_dir.mkdir(parents=True, exist_ok=False)
    try:
        copy_skill_tree(local_path, snapshot_dir / f"local-{agent_id}", group_key)
        manifest = {
            "group": group_key,
            "created_at": now_iso(),
            "operation": "repair-agent-install",
            "agent_id": agent_id,
            "original_path": normalized_absolute(local_path),
            "original_digest": relationship_digest_tree(local_path, sync_id=group_key),
            "original_modes": execution_modes(local_path, sync_id=group_key),
            "derived_from": build["build_id"],
            "build_digest": build["output_digest"],
            "original_provenance": build.get("original_provenance"),
        }
        (snapshot_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        if relationship_digest_tree(snapshot_dir / f"local-{agent_id}", sync_id=group_key) != manifest["original_digest"]:
            raise SystemExit("Agent install snapshot failed digest verification")
        if execution_modes(snapshot_dir / f"local-{agent_id}", sync_id=group_key) != manifest["original_modes"]:
            raise SystemExit("Agent install snapshot failed executable permission verification")
        return snapshot_id
    except BaseException:
        shutil.rmtree(snapshot_dir, ignore_errors=True)
        raise


def validate_install_directory(target: Path) -> None:
    for component in (target, *target.parents):
        if component.is_symlink():
            raise SystemExit(f"refusing a symbolic-link Agent install path: {component}")
    if target.exists() and not target.is_dir():
        raise SystemExit(f"Agent install target is not a directory: {target}")


def validate_install_identity(target: Path, sync_id: str) -> None:
    if ((target / "SKILL.md").is_file()
            and read_skill_metadata(target).get("sync_id") not in (None, sync_id)):
        raise SystemExit("local metadata.sync_id conflicts with the registered group")


def validate_agent_target(agent_id: str, target: Path, adapters: list[dict[str, Any]],
                          roots: list[dict[str, Any]]) -> None:
    if agent_id not in {adapter["id"] for adapter in adapters}:
        raise SystemExit(f"unsupported Agent Builder: {agent_id}")
    validate_install_directory(target)
    if not any(root["agent_id"] == agent_id
               and path_is_within(target, Path(root["path"]))
               and not paths_refer_to_same_location(target, Path(root["path"])) for root in roots):
        raise SystemExit(f"registered install is outside the {agent_id} adapter roots: {target}")


def shared_machine_policy_path() -> Path:
    """One machine policy for every Agent platform."""
    configured = os.environ.get("XDG_STATE_HOME")
    root = Path(configured).expanduser() if configured else Path.home() / ".local/state"
    if not root.is_absolute():
        raise SystemExit("XDG_STATE_HOME must be an absolute path")
    return root / "skill/pr-review-loop.yml"


def legacy_machine_policy_candidates(adapters: list[dict[str, Any]]) -> list[Path]:
    """Skill-adjacent policies installed before the shared machine file existed."""
    candidates: list[Path] = []
    seen: set[str] = set()
    for adapter in adapters:
        for root in adapter.get("local_skill_roots", []):
            configured = root.get("path")
            if not configured or root.get("status") not in (None, "resolved"):
                continue
            candidate = Path(configured) / "pr-review-loop/pr-review-loop.yml"
            identity = normalized_absolute(candidate)
            if identity not in seen:
                seen.add(identity)
                candidates.append(candidate)
    return candidates


def upgrade_shared_machine_policy(adapters: list[dict[str, Any]]) -> dict[str, Any]:
    """Copy identical legacy machine policies once; never merge or overwrite."""
    destination = shared_machine_policy_path()
    if destination.is_symlink() or (destination.exists() and not destination.is_file()):
        raise SystemExit(f"shared machine policy must be a regular file: {destination}")
    legacy = legacy_machine_policy_candidates(adapters)
    present = [path for path in legacy if path.exists() or path.is_symlink()]
    for path in present:
        if path.is_symlink() or not path.is_file():
            raise SystemExit(f"legacy machine policy must be a regular file: {path}")
    if destination.is_file():
        return {"status": "shared-present", "path": normalized_absolute(destination), "legacy": [normalized_absolute(path) for path in present]}
    if not present:
        return {"status": "absent", "path": normalized_absolute(destination), "legacy": []}
    payloads = {path.read_bytes() for path in present}
    if len(payloads) != 1:
        raise SystemExit(
            "legacy machine policies differ; shared policy was not created: "
            + ", ".join(normalized_absolute(path) for path in present)
        )
    source = present[0]
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".review-policy-upgrade-", dir=destination.parent))
    temporary = staging / "policy"
    try:
        shutil.copy2(source, temporary)
        if temporary.read_bytes() != next(iter(payloads)):
            raise SystemExit("legacy machine policy changed during migration; shared policy was not created")
        try:
            # A hard link publishes the complete regular file atomically, but
            # refuses to overwrite a destination created since preflight.
            os.link(temporary, destination)
        except FileExistsError:
            if destination.is_symlink() or not destination.is_file():
                raise SystemExit(f"shared machine policy must be a regular file: {destination}")
            return {"status": "shared-present", "path": normalized_absolute(destination),
                    "legacy": [normalized_absolute(path) for path in present]}
    finally:
        shutil.rmtree(staging)
    return {
        "status": "upgraded",
        "path": normalized_absolute(destination),
        "source": normalized_absolute(source),
        "legacy": [normalized_absolute(path) for path in present],
    }


def atomic_install_build(build_path: Path, target: Path, sync_id: str | None, expected_digest: str,
                         *, allow_missing_sync_id: bool = False) -> None:
    validate_install_directory(target)
    validate_install_directory(build_path)
    require_skill_dir(str(build_path), "Agent install source")
    if path_is_within(target, build_path) or path_is_within(build_path, target) or paths_refer_to_same_location(target, build_path):
        raise SystemExit("Agent install source and target must be separate, non-nested directories")
    local_policy = target / "pr-review-loop.yml" if sync_id == "pr-review-loop" else None
    if local_policy is not None and (local_policy.exists() or local_policy.is_symlink()):
        if local_policy.is_symlink() or not local_policy.is_file():
            raise SystemExit(f"local review policy must be a regular file: {local_policy}")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging_root = Path(tempfile.mkdtemp(prefix=f".{target.name}-install-", dir=target.parent))
    staged = staging_root / "new"
    previous = staging_root / "previous"
    failed = staging_root / "failed"
    preserve_staging = False
    try:
        shutil.copytree(build_path, staged)
        if local_policy is not None:
            staged_policy = staged / local_policy.name
            if staged_policy.exists() or staged_policy.is_symlink():
                if staged_policy.is_dir() and not staged_policy.is_symlink():
                    raise SystemExit(f"build review policy path must not be a directory: {staged_policy}")
                staged_policy.unlink()
        metadata = read_skill_metadata(staged)
        if metadata.get("sync_id") != sync_id and not (allow_missing_sync_id and metadata.get("sync_id") is None):
            raise SystemExit("staged Agent install does not contain the expected metadata.sync_id")
        if relationship_digest_tree(staged, sync_id=sync_id) != expected_digest:
            raise SystemExit("staged Agent install failed build digest verification")
        expected_modes = execution_modes(build_path, sync_id=sync_id)
        if execution_modes(staged, sync_id=sync_id) != expected_modes:
            raise SystemExit("staged Agent install failed executable permission verification")
        if local_policy is not None and local_policy.is_file():
            shutil.copy2(local_policy, staged / local_policy.name)
        had_target = target.exists()
        if had_target:
            os.replace(target, previous)
        installed = False
        try:
            os.replace(staged, target)
            installed = True
            if relationship_digest_tree(target, sync_id=sync_id) != expected_digest:
                raise SystemExit("installed Agent Skill failed post-install digest verification")
            if execution_modes(target, sync_id=sync_id) != expected_modes:
                raise SystemExit("installed Agent Skill failed executable permission verification")
        except BaseException as install_error:
            try:
                if installed and target.exists():
                    os.replace(target, failed)
                if had_target and previous.exists() and not target.exists():
                    os.replace(previous, target)
            except BaseException as recovery_error:
                preserve_staging = True
                raise SystemExit(
                    f"Agent installation failed ({install_error}); recovery failed ({recovery_error}). "
                    f"Recovery files preserved at {staging_root}; original copy: {previous}"
                ) from recovery_error
            raise
    finally:
        if not preserve_staging:
            shutil.rmtree(staging_root)


def command_upgrade_machine_policy(args: argparse.Namespace) -> int:
    adapters, _roots = adapter_roots_for_project(args)
    result = upgrade_shared_machine_policy(adapters)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def command_repair_agent_install(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).expanduser().resolve()
    registry = load_registry(state_dir)
    key, group = get_group(registry, args.group)
    sync_id = group_id(key, group)
    adapters, roots = adapter_roots_for_project(args)
    project = relationship_project_root(args)
    location_id, target = resolve_agent_install_target(
        group, key, args.agent, project, roots
    )
    validate_agent_target(args.agent, target, adapters, roots)
    validate_install_state(state_dir, target)
    if getattr(args, "prune_retired", False):
        plan_retired_installs(state_dir, key, group, project, registry=registry, pending=target)
    validate_location_identity(registry, sync_id, target)
    validate_agent_location_slot(group, location_id, args.agent, target)
    if path_is_within(target, relationship_project_root(args)) or path_is_within(relationship_project_root(args), target):
        raise SystemExit("Agent install must not overlap the portable project")

    try:
        builds, build_issues, _ = read_builds(relationship_project_root(args), adapters)
    except RelationshipError as error:
        raise SystemExit(str(error)) from error
    build = builds.get(sync_id, {}).get(args.agent)
    if build is None or any(issue.get("agent_id") == args.agent for issue in build_issues):
        details = "; ".join(issue["message"] for issue in build_issues if issue.get("agent_id") == args.agent)
        raise SystemExit(
            f"no trusted {args.agent} manifest v2 build for {sync_id!r}"
            + (f": {details}" if details else "")
        )
    build_path = Path(build["path"])
    # Validate freshness and test-install intent before even an already-current
    # branch can persist registry metadata, or a snapshot can be created.
    manifest = json.loads(Path(build["manifest_path"]).read_text(encoding="utf-8"))
    record = next(item for item in manifest["skills"] if item["sync_id"] == sync_id)
    source_path = project / "skills" / record["name"]
    require_skill_dir(str(source_path), "repo")
    if read_skill_metadata(source_path).get("sync_id") != sync_id:
        raise SystemExit("portable source identity does not match the repair group")
    try:
        actual_inputs = input_digest(source_path, project / "platforms" / args.agent, sync_id)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
    if (build["portable_digest"] != relationship_digest_tree(source_path, portable=True, sync_id=sync_id)
            or record.get("input_digest") != actual_inputs or "output_modes" not in record):
        raise SystemExit("stale or legacy Agent build: rebuild from the selected current source before installation")
    source = git_source(project)
    build_source = manifest.get("source")
    if (source["channel"] != "mainline" or not isinstance(build_source, dict)
            or build_source.get("channel") != "mainline") and not getattr(args, "allow_development", False):
        raise SystemExit("development or unknown build provenance: use --allow-development for an explicit test install")
    provenance = {"verified_source": source, "build_source": build_source,
                  "input_digest": actual_inputs, "portable_digest": build["portable_digest"],
                  "output_digest": build["output_digest"],
                  "test_install": source["channel"] != "mainline" or not isinstance(build_source, dict)
                  or build_source.get("channel") != "mainline"}
    if target.exists():
        require_skill_dir(str(target), f"local:{args.agent}")
        validate_install_identity(target, sync_id)
        local_digest = relationship_digest_tree(target, sync_id=sync_id)
        local_metadata = read_skill_metadata(target)
        if (local_digest == build["output_digest"] and local_metadata.get("sync_id") == sync_id
                and execution_modes(target, sync_id=sync_id) == execution_modes(build_path, sync_id=sync_id)):
            location = {
                "kind": "local",
                "agent_id": args.agent,
                "derived_from": build["build_id"],
                "path": normalized_absolute(target),
                "provenance": provenance,
            }
            group.setdefault("locations", {})[location_id] = location
            drop_reregistered_retired_installs(group)
            registry["schema_version"] = max(2, int(registry.get("schema_version", 1)))
            save_registry(state_dir, registry)
            return finish_mutation(args, registry, {
                "group": key,
                "sync_id": sync_id,
                "agent_id": args.agent,
                "target_path": normalized_absolute(target),
                "snapshot": None,
                "status": "already-current",
                "provenance": provenance,
            }, group=group, key=key)
        if not args.discard_local_changes:
            raise SystemExit(
                "local Agent install differs from its trusted build; the existing copy was preserved. "
                "Export its changes or rerun with --discard-local-changes to authorize snapshot and replacement."
            )

    snapshot_id = None
    if target.exists():
        snapshot_id = create_agent_install_snapshot(state_dir, key, args.agent, target,
            {**build, "original_provenance": group.get("locations", {}).get(location_id, {}).get("provenance")})
    try:
        atomic_install_build(build_path, target, sync_id, build["output_digest"])
    except (OSError, SystemExit, RelationshipError) as error:
        recovery = f"; snapshot: {state_dir / 'snapshots' / key / snapshot_id}" if snapshot_id else ""
        raise SystemExit(f"{error}{recovery}") from error
    location = {
        "kind": "local",
        "agent_id": args.agent,
        "derived_from": build["build_id"],
        "path": normalized_absolute(target),
        "provenance": provenance,
    }
    group.setdefault("locations", {})[location_id] = location
    drop_reregistered_retired_installs(group)
    if snapshot_id:
        group.setdefault("snapshots", []).append(snapshot_id)
    operation_at = now_iso()
    group["last_agent_install_repair"] = {
        "at": operation_at,
        "agent_id": args.agent,
        "derived_from": build["build_id"],
        "snapshot": snapshot_id,
        "target_path": normalized_absolute(target),
    }
    group["updated_at"] = operation_at
    registry["schema_version"] = max(2, int(registry.get("schema_version", 1)))
    save_registry(state_dir, registry)
    return finish_mutation(args, registry, {
        "group": key,
        "sync_id": sync_id,
        "agent_id": args.agent,
        "target_path": normalized_absolute(target),
        "snapshot": snapshot_id,
        "status": "reinstalled",
        "provenance": provenance,
        "updated_at": operation_at,
    }, group=group, key=key)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Synchronize linked Agent Skill directory copies.")
    parser.add_argument(
        "--state-dir",
        default=None,
        help="Registry and snapshot directory. Default: an XDG state directory isolated per checkout.",
    )
    parser.add_argument(
        "--project-root",
        default=str(find_repository_root()),
        help="Skill-management project root used for adapters, portable Skills, and reports.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    migrate_state = subparsers.add_parser(
        "migrate-state",
        help="Copy legacy repository-local state to --state-dir without deleting the source.",
    )
    migrate_state.add_argument(
        "--legacy-state-dir",
        default=LEGACY_STATE_DIR,
        help="Legacy repository-local state directory. Default: .skill-sync",
    )
    migrate_state.set_defaults(func=command_migrate_state)

    upgrade_policy = subparsers.add_parser(
        "upgrade-machine-policy",
        help="Copy identical legacy pr-review-loop machine policies to the shared state file.",
    )
    upgrade_policy.set_defaults(func=command_upgrade_machine_policy)

    relationships = subparsers.add_parser(
        "relationships",
        help="Generate machine-local HTML, JSON and Markdown Skill relationship reports.",
    )
    relationships.add_argument(
        "--local-root",
        action="append",
        default=[],
        metavar="AGENT=PATH",
        help="Override or supplement one supported Builder's local Skill root.",
    )
    relationships.add_argument(
        "--project",
        action="append",
        default=[],
        metavar="NAME=PATH",
        help="Scan one explicitly named related-project Skill root.",
    )
    relationships.add_argument(
        "--format", choices=tuple(REPORT_FORMATS), default="all",
        help="Output format (default: all); both preserves JSON + Markdown output.",
    )
    relationships.add_argument("--output-dir", help="Report directory; must remain outside the repository.")
    relationships.add_argument("--strict", action="store_true", help="Return 2 when the report contains non-clean findings.")
    relationships.set_defaults(func=command_relationships)

    link_location = subparsers.add_parser(
        "link-location",
        help="Explicitly register another project, local Agent install, or external Skill location.",
    )
    link_location.add_argument("group", help="Existing sync ID, Skill name, or alias.")
    link_location.add_argument("--location-id", required=True)
    link_location.add_argument("--kind", choices=("project", "local", "external"), required=True)
    link_location.add_argument("--path", required=True)
    link_location.add_argument("--project-id")
    link_location.add_argument("--agent-id")
    link_location.add_argument("--derived-from")
    link_location.add_argument("--source-id")
    link_location.add_argument("--adapter-root")
    link_location.add_argument(
        "--replace",
        action="store_true",
        help="Replace an existing location ID or same-path registration after validation. Same-path Agent identity migration is allowed only from a non-shared old root. Skill files are not modified.",
    )
    link_location.add_argument(
        "--prune-retired",
        action="store_true",
        help="After snapshotting, delete retired install paths this group no longer manages. Only a directory whose SKILL.md carries this group's metadata.sync_id is removed.",
    )
    link_location.set_defaults(func=command_link_location)

    unlink_location = subparsers.add_parser(
        "unlink-location",
        help="Remove a named project, local Agent, or external location from the registry without touching its files.",
    )
    unlink_location.add_argument("group", help="Existing sync ID, Skill name, or alias.")
    unlink_location.add_argument("--location-id", required=True)
    unlink_location.set_defaults(func=command_unlink_location)

    repair_install = subparsers.add_parser(
        "repair-agent-install",
        help="Repair a registered Agent install or initialize a unique native target from a trusted manifest v2 build.",
    )
    repair_install.add_argument("group", help="Existing sync ID, Skill name, or alias.")
    repair_install.add_argument("--agent", required=True, help="Supported Agent Builder ID.")
    repair_install.add_argument("--allow-development", action="store_true",
                                help="Explicitly install a development or unknown-origin build for testing; still requires fresh inputs.")
    repair_install.add_argument(
        "--discard-local-changes",
        action="store_true",
        help="After snapshotting, replace a local install that differs from the trusted build.",
    )
    repair_install.add_argument(
        "--prune-retired",
        action="store_true",
        help="After snapshotting, delete retired install paths this group no longer manages. Only a directory whose SKILL.md carries this group's metadata.sync_id is removed.",
    )
    repair_install.set_defaults(func=command_repair_agent_install)

    link = subparsers.add_parser("link", help="Create or update a linked skill group.")
    link.add_argument("group", help="Stable metadata.sync_id (legacy group names remain valid as aliases).")
    link.add_argument("--name", help="Current display/trigger name; it may change without changing the sync ID.")
    link.add_argument("--skill-url", action="append", help="Canonical repository, documentation, registry, or source URL for the logical skill. Can be repeated.")
    for role in ROLE_FLAGS:
        link.add_argument(f"--{role}", help=f"Path for the {role} role.")
        link.add_argument(f"--{role}-url", help=f"Repository, source, or documentation URL for the {role} role.")
    link.set_defaults(func=command_link)

    convert = subparsers.add_parser("convert", help="Copy a skill path to a target path and link both roles.")
    convert.add_argument("group", help="Stable metadata.sync_id (legacy group names remain valid as aliases).")
    convert.add_argument("--source-path", required=True)
    convert.add_argument("--target-path", required=True)
    convert.add_argument("--source-role", default="external")
    convert.add_argument("--target-role", default="repo")
    convert.add_argument("--source-url", help="Repository, source, or documentation URL for the source role.")
    convert.add_argument("--target-url", help="Repository, source, or documentation URL for the target role.")
    convert.add_argument("--name", help="Current display/trigger name; it may change without changing the sync ID.")
    convert.add_argument("--skill-url", action="append", help="Canonical repository, documentation, registry, or source URL for the logical skill. Can be repeated.")
    convert.set_defaults(func=command_convert)

    rename = subparsers.add_parser(
        "rename",
        help="Migrate a legacy group or rename a Skill without changing an existing stable sync ID.",
    )
    rename.add_argument("group", help="Existing sync ID, Skill name, or registered alias.")
    rename.add_argument(
        "--to",
        required=True,
        help="Stable sync ID to assign during legacy migration; must remain unchanged for existing groups.",
    )
    rename.add_argument("--name", help="Optional new display/trigger name.")
    rename.set_defaults(func=command_rename)

    status = subparsers.add_parser("status", help="Show linked role digests and versions.")
    status.add_argument("group")
    status.set_defaults(func=command_status)

    versions = subparsers.add_parser("versions", help="Show recorded versions and update times.")
    versions.add_argument("group")
    versions.set_defaults(func=command_versions)

    sync = subparsers.add_parser("sync", help="Copy one linked role to the other linked roles.")
    sync.add_argument("group")
    sync.add_argument("--source", help="Role to use as source. Required when conflicts exist.")
    sync.set_defaults(func=command_sync)

    snapshots = subparsers.add_parser("snapshots", help="List snapshots for a group.")
    snapshots.add_argument("group")
    snapshots.set_defaults(func=command_snapshots)

    diff = subparsers.add_parser("diff", help="Show file differences between snapshots, current roles, or explicit paths.")
    diff.add_argument("group")
    diff.add_argument("--role", default="repo")
    diff.add_argument("--from-path")
    diff.add_argument("--to-path")
    diff.add_argument("--from-snapshot")
    diff.add_argument("--to-snapshot")
    diff.add_argument("--to-current", action="store_true")
    diff.set_defaults(func=command_diff)

    rollback = subparsers.add_parser("rollback", help="Restore linked roles from a snapshot.")
    rollback.add_argument("group")
    rollback.add_argument("--snapshot", required=True)
    rollback.add_argument("--roles", nargs="+", help="Optional subset of roles to restore.")
    rollback.set_defaults(func=command_rollback)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.state_dir is None:
        args.state_dir = str(default_state_dir(Path(args.project_root)))
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
