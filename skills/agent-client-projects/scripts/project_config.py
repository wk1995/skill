#!/usr/bin/env python3
"""Save a requirement project's Git layout or inspect it before recovery."""

import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unicodedata

from requirements_root import directory_path, ensure_outside_git


CONFIG_NAME = ".agent-client-project.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def folded(name):
    return unicodedata.normalize("NFC", name).casefold()


def path_key(path):
    return tuple(map(folded, path.parts))


def directory_chain(path, *, present=False):
    """Check exact spelling and reject symlink or junction traversal."""
    require(path.is_absolute() and ".." not in path.parts, f"Invalid absolute path: {path}")
    for node in reversed((path, *path.parents)):
        if node == node.parent:
            continue
        names = [entry.name for entry in node.parent.iterdir() if folded(entry.name) == folded(node.name)]
        if not names:
            require(not present, f"Missing directory: {node}")
            return False
        require(names == [node.name], f"Path alias: {node}")
        info = node.lstat()
        require(stat.S_ISDIR(info.st_mode) and node.resolve() == node, f"Not an exact directory: {node}")
    return True


def relative_path(value):
    require(isinstance(value, str) and "\0" not in value, f"Invalid relative path: {value!r}")
    path = Path(value)
    require(
        not path.anchor and path.parts and path.as_posix() == value
        and all(part.casefold() not in {"..", ".git"} for part in path.parts),
        f"Invalid project-relative path: {value!r}",
    )
    return path


def overlaps(left, right):
    left, right = path_key(left), path_key(right)
    return left[:len(right)] == right or right[:len(left)] == left


def git(path, *args, allowed=(0,)):
    result = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(path), *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"},
    )
    require(result.returncode in allowed, f"Git {args[0]} failed in {path}: {os.fsdecode(result.stderr).strip()}")
    return os.fsdecode(result.stdout).removesuffix("\n") if result.returncode == 0 else None


def worktrees(path):
    entries = []
    for record in git(path, "worktree", "list", "--porcelain", "-z").split("\0\0"):
        if record:
            entries.append(dict(line.partition(" ")[::2] for line in record.split("\0") if line))
    return entries


def git_path(path, option):
    return Path(git(path, "rev-parse", "--path-format=absolute", option))


def main_worktree(path):
    directory_chain(path, present=True)
    entries = worktrees(path)
    require(
        entries and entries[0]["worktree"] == str(path) and "bare" not in entries[0]
        and git_path(path, "--show-toplevel") == path,
        f"Expected the repository's main working tree: {path}",
    )
    return git_path(path, "--git-common-dir"), entries


def initialized_submodules(checkout, commit, prefix=Path()):
    initialized = []
    for entry in git(checkout, "ls-tree", "-r", "-z", commit).split("\0"):
        if not entry.startswith("160000 commit "):
            continue
        header, _, name = entry.partition("\t")
        subpath = relative_path(name)
        submodule = checkout / subpath
        marker = submodule / ".git"
        if marker.exists() or marker.is_symlink():
            directory_chain(submodule, present=True)
            require(git_path(submodule, "--show-toplevel") == submodule, f"Invalid submodule: {submodule}")
            full_path = prefix / subpath
            initialized.append(full_path.as_posix())
            initialized.extend(initialized_submodules(submodule, header.split()[2], full_path))
    return initialized


def read_config(root):
    path = root / CONFIG_NAME
    aliases = [entry.name for entry in root.iterdir() if folded(entry.name) == folded(CONFIG_NAME)]
    if not aliases:
        return None, None
    require(aliases == [CONFIG_NAME] and stat.S_ISREG(path.lstat().st_mode), f"Invalid config file: {path}")
    raw = path.read_bytes()
    config = json.loads(raw, object_pairs_hook=unique_fields)
    validate_config(root, config)
    return raw, config


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        require(key not in fields, f"Duplicate config field: {key}")
        fields[key] = value
    return fields


def validate_config(root, config):
    require(
        isinstance(config, dict) and type(config.get("schema_version")) is int and config["schema_version"] == 1,
        "Expected project config schema_version 1",
    )
    name = config.get("project_name")
    require(isinstance(name, str) and name.strip() and "\0" not in name, "Invalid project name")
    sources = config.get("worktrees")
    require(isinstance(sources, list) and sources, "Expected at least one worktree")
    paths, branches = [], {}
    for source in sources:
        require(isinstance(source, dict), "Invalid worktree entry")
        relative = relative_path(source.get("path"))
        require(folded(relative.parts[0]) != folded(CONFIG_NAME), f"Reserved worktree path: {relative}")
        path = root / relative
        main_value = source.get("main_worktree")
        require(isinstance(main_value, str) and "\0" not in main_value, f"Invalid main worktree for {path}")
        main = Path(main_value)
        require(main.is_absolute() and ".." not in main.parts, f"Invalid main worktree: {main}")
        require(not any(overlaps(path, other) for other in paths), f"Overlapping project worktree: {path}")
        paths.append(path)
        commit = source.get("commit")
        require(isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit), f"Invalid commit for {path}")
        require("branch" in source, f"Missing branch or detached marker for {path}")
        branch = source["branch"]
        if branch is not None:
            require(isinstance(branch, str) and not branch.startswith("-"), f"Invalid branch for {path}")
            git(root, "check-ref-format", f"refs/heads/{branch}")
            git(root, "check-ref-format", "--branch", branch)
            main_branches = branches.setdefault(path_key(main), [])
            branch_path = Path(branch)
            require(
                not any(overlaps(branch_path, other) for other in main_branches),
                f"Overlapping worktree branches in {main}: {branch}",
            )
            main_branches.append(branch_path)
        upstream = source.get("upstream")
        if upstream is not None:
            require(branch and isinstance(upstream, str) and upstream.startswith(("refs/heads/", "refs/remotes/")),
                    f"Invalid upstream for {path}")
            git(root, "check-ref-format", upstream)
        submodules = source.get("initialized_submodules", [])
        require(isinstance(submodules, list), f"Invalid submodules for {path}")
        subpaths = [path_key(relative_path(item)) for item in submodules]
        require(len(set(subpaths)) == len(subpaths), f"Duplicate submodule paths for {path}")
    for source in sources:
        main = Path(source["main_worktree"])
        require(not any(overlaps(path, main) for path in paths), f"Main working tree overlaps a project worktree: {main}")
    primary = relative_path(config.get("primary_worktree")).as_posix()
    require(any(source["path"] == primary for source in sources), "Primary must match a configured worktree")


def capture(root, args):
    previous_bytes, previous = read_config(root)
    sources = []
    for value in args.worktree:
        path = root / relative_path(value)
        directory_chain(path, present=True)
        ensure_outside_git(path.parent, f"Worktree is inside another Git checkout: {path}")
        require(git_path(path, "--show-toplevel") == path, f"Expected a Git worktree root: {path}")
        common = git_path(path, "--git-common-dir")
        entries = worktrees(path)
        main = Path(entries[0]["worktree"])
        main_common, _ = main_worktree(main)
        entry = next((entry for entry in entries[1:] if entry["worktree"] == str(path)), None)
        require(common == main_common and entry is not None, f"Expected a linked Git worktree: {path}")
        commit = git(path, "rev-parse", "--verify", "HEAD^{commit}")
        branch_ref = git(path, "symbolic-ref", "--quiet", "HEAD", allowed=(0, 1))
        branch = branch_ref.removeprefix("refs/heads/") if branch_ref else None
        require(
            entry["HEAD"] == commit and entry.get("branch") == branch_ref and (branch or "detached" in entry),
            f"Worktree changed during capture: {path}",
        )
        upstream = git(path, "for-each-ref", "--format=%(upstream)", branch_ref) if branch else None
        sources.append({
            "path": value, "main_worktree": str(main), "branch": branch, "commit": commit,
            "upstream": upstream or None,
            "initialized_submodules": initialized_submodules(path, commit),
        })

    config = {"schema_version": 1, "project_name": args.project, "primary_worktree": args.primary, "worktrees": sources}
    validate_config(root, config)
    if previous and not args.replace_layout:
        def layout(payload):
            return (payload["project_name"], {item["path"]: item["main_worktree"] for item in payload["worktrees"]})

        require(layout(previous) == layout(config), "Saved project or source layout differs; verify the full intended layout before using --replace-layout")
    destination = root / CONFIG_NAME
    contents = (json.dumps(config, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if contents != previous_bytes:
        with TemporaryDirectory(dir=root) as scratch:
            staged = Path(scratch) / CONFIG_NAME
            staged.write_bytes(contents)
            require(read_config(root)[0] == previous_bytes, "Project config changed during capture; recheck it and retry")
            if previous is None:
                os.link(staged, destination)
            else:
                staged.replace(destination)
    print(destination)


def local_branch_commit(main, branch_ref):
    ref_key = folded(branch_ref)
    commit = None
    for line in git(main, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads").splitlines():
        existing, oid = line.split(" ")
        existing_key = folded(existing)
        if existing == branch_ref:
            commit = oid
        elif existing_key == ref_key or existing_key.startswith(ref_key + "/") or ref_key.startswith(existing_key + "/"):
            raise ValueError(f"Conflicting branch {existing} in {main} for {branch_ref}")
    return commit


def recovery_entry(root, source, repositories):
    path = root / source["path"]
    main = Path(source["main_worktree"])
    common, entries = repositories[main]
    saved_commit = source["commit"]
    branch = source.get("branch")
    branch_ref = f"refs/heads/{branch}" if branch else None
    registrations = [
        (repo, entry) for repo, (_, records) in repositories.items() for entry in records
        if path_key(Path(entry["worktree"]).resolve()) == path_key(path)
    ]
    exact = [
        entry for repo, entry in registrations
        if repo == main and entry["worktree"] == str(path)
    ]
    require(len(registrations) == len(exact) <= 1, f"Conflicting Git registration for {path}")
    registered = exact[0] if exact else None
    present = directory_chain(path)
    ensure_outside_git(path.parent, f"Target is inside another Git checkout: {path}")
    if present:
        require(
            registered and git_path(path, "--show-toplevel") == path
            and git_path(path, "--git-common-dir") == common,
            f"Occupied target is not the recorded linked worktree: {path}",
        )
    if registered:
        require(
            registered.get("branch") == branch_ref and (branch or "detached" in registered),
            f"Registered branch or checkout mode differs for {path}",
        )

    if branch:
        occupied = [entry["worktree"] for entry in entries if
                    folded(entry.get("branch", "")) == folded(branch_ref) and entry is not registered]
        require(not occupied, f"Branch {branch} is registered at {', '.join(occupied)}")

    require(git(main, "rev-parse", "--verify", "--quiet", f"{saved_commit}^{{commit}}", allowed=(0, 1))
            == saved_commit, f"Saved commit is unavailable in {main}: {saved_commit}")
    branch_commit = local_branch_commit(main, branch_ref) if branch else None
    commit = branch_commit or saved_commit
    if commit != saved_commit:
        require(git(main, "merge-base", "--is-ancestor", saved_commit, commit, allowed=(0, 1)) is not None,
                f"Branch {branch} no longer contains the saved commit; review {saved_commit} and {commit}")
    if registered:
        require(registered["HEAD"] == commit, f"Registered HEAD differs from the recovery commit for {path}")
    if present:
        return {"action": "reuse", "recovery_commit": commit}
    if registered:
        require("locked" not in registered, f"Missing path has a locked Git registration: {path}")
        return {"action": "stale_registration", "recovery_commit": commit}
    action = "checkout_branch" if branch_commit else "create_branch" if branch else "detach"
    return {"action": action, "recovery_commit": commit}


def client_plan(root, config, client, group_name):
    """Describe the intended local registration without reading or changing a client."""
    primary = str(root / config["primary_worktree"])
    worktrees = [str(root / source["path"]) for source in config["worktrees"]]
    folders = [str(root), *worktrees]
    if client == "codex":
        return {"client": client, "project_name": config["project_name"],
                "source_folders": folders, "primary_folder": primary}
    if client == "workbuddy":
        name = config["project_name"] if group_name is None else group_name
        require(len(folders) <= 16, "A WorkBuddy group can link at most 16 folders (the requirement root and up to 15 worktrees)")
        require(name.strip() and len(name) <= 255 and not re.search(r'[\\/:*?"<>|]', name),
                "Invalid WorkBuddy group name (nonblank, max 255 characters, no reserved characters)")
        return {"client": client, "group_name": name, "linked_folders": folders, "primary_folder": primary}
    require(client == "orca", f"Unsupported client: {client}")
    return {
        "client": client, "workspace_name": config["project_name"], "folder_root": str(root),
        "attached_worktrees": worktrees, "layout_primary": primary,
    }


def plan(root, client=None, group_name=None):
    require(group_name is None or client == "workbuddy", "--group-name requires --client workbuddy")
    _, config = read_config(root)
    require(config is not None, f"Missing project config: {root / CONFIG_NAME}")
    target = client_plan(root, config, client, group_name) if client else None
    repositories = {}
    for source in config["worktrees"]:
        main = Path(source["main_worktree"])
        if main not in repositories:
            repositories[main] = main_worktree(main)
    results = []
    for source in config["worktrees"]:
        try:
            decision = recovery_entry(root, source, repositories)
        except (OSError, RuntimeError, ValueError) as error:
            decision = {"action": "blocked", "reason": str(error)}
        results.append({**source, **decision})
    report = {**config, "worktrees": results}
    report.pop("client_plan", None)
    blocked = any(item["action"] in {"blocked", "stale_registration"} for item in results)
    if target and not blocked:
        target["requires_git_recovery"] = any(item["action"] != "reuse" for item in results)
        report["client_plan"] = target
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if blocked else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    snapshot = commands.add_parser("capture", help="record the complete verified source set")
    snapshot.add_argument("root")
    snapshot.add_argument("--project", required=True)
    snapshot.add_argument("--primary", required=True, help="primary path relative to the project root")
    snapshot.add_argument("--worktree", action="append", required=True, help="source path relative to the project root; repeat per source")
    snapshot.add_argument("--replace-layout", action="store_true", help="replace a verified, intentionally changed source layout")
    inspect = commands.add_parser("plan", help="check all sources without changing Git or client settings")
    inspect.add_argument("root")
    inspect.add_argument("--client", choices=("codex", "orca", "workbuddy"),
                         help="preview the requirement root and worktrees for a local client")
    inspect.add_argument("--group-name", help="preview a different WorkBuddy group name without renaming the project")
    args = parser.parse_args()
    try:
        raw_root = Path(args.root).expanduser()
        directory_chain(raw_root, present=True)
        root = directory_path(str(raw_root), "The requirement root")
        if args.command == "plan":
            return plan(root, args.client, args.group_name)
        capture(root, args)
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
