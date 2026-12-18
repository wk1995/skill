#!/usr/bin/env python3
"""Manage local aliases, resolve them offline, or explicitly refresh origin/main for creation."""

import argparse
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory

from project_config import (directory_chain, folded, git, git_path, main_worktree, read_config,
                            require, unique_fields, worktrees)
from requirements_root import enclosing_requirement, settings_file


def alias_key(name):
    require(isinstance(name, str) and name and name.strip() == name and name.isprintable()
            and name not in {".", ".."} and "/" not in name and "\\" not in name,
            f"Invalid repository alias: {name!r}")
    return folded(name)


def read_registry(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None, {}
    require(stat.S_ISREG(info.st_mode), f"Expected a regular repository registry: {path}")
    raw = path.read_bytes()
    data = json.loads(raw, object_pairs_hook=unique_fields)
    require(isinstance(data, dict), f"Invalid registry: {path}")
    for key, item in data.items():
        require(isinstance(item, dict) and alias_key(key) == key
                and set(item) == {"main_worktree", "base_branch"}, f"Invalid registration: {key}")
        main, branch = item["main_worktree"], item["base_branch"]
        require(isinstance(main, str) and "\0" not in main and Path(main).is_absolute()
                and ".." not in Path(main).parts, f"Invalid main worktree for {key}")
        require(branch is None or isinstance(branch, str) and branch and "\0" not in branch,
                f"Invalid base branch for {key}")
    return raw, data


def save(path, original, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        staged.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        require(read_registry(path)[0] == original, "Repository registry changed, re-read before retrying")
        if original is None:
            os.link(staged, path)
        else:
            staged.replace(path)


def find_main(value):
    path = Path(value).expanduser()
    require(path.is_absolute(), "Supply an absolute repository path")
    path = path.resolve(strict=True)
    require(git_path(path, "--show-toplevel") == path, f"Expected a checkout root: {path}")
    entries = worktrees(path)
    require(entries and any(entry["worktree"] == str(path) for entry in entries),
            f"Unregistered checkout: {path}")
    main = Path(entries[0]["worktree"])
    require(git_path(main, "--git-common-dir") == git_path(path, "--git-common-dir"),
            f"Git common directory mismatch: {path}")
    return str(main)


def resolve_base(main, branch):
    main_worktree(main)
    commit = None
    if branch is not None:
        require(branch and not branch.startswith("-"), "Expected a local branch name")
        ref = f"refs/heads/{branch}"
        git(main, "check-ref-format", ref)
        commit = git(main, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", allowed=(0, 1))
        require(commit, f"Missing local base branch {branch!r} in {main}")
    return {"main_worktree": str(main), "base_branch": branch, "start_commit": commit}


def verify(key, item, override=None):
    branch = override if override is not None else item["base_branch"]
    return {"alias": key, **resolve_base(Path(item["main_worktree"]), branch)}


def from_current(cwd, registry):
    """Reuse repository identities only. A new requirement is not a recovery."""
    root = enclosing_requirement(Path(cwd).expanduser())
    require(root is not None, f"No saved requirement containing {cwd}")
    directory_chain(root, present=True)
    _, config = read_config(root)
    require(config is not None, f"Missing requirement config in {root}")
    repositories = {}
    primary = next(source["main_worktree"] for source in config["worktrees"]
                   if source["path"] == config["primary_worktree"])
    for source in config["worktrees"]:
        linked = root / source["path"]
        directory_chain(linked, present=True)
        main = find_main(str(linked))
        require(main == source["main_worktree"] and main != str(linked),
                f"Linked worktree does not match its recorded main checkout: {linked}")
        if main in repositories:
            continue
        bases = {item["base_branch"] for item in registry.values() if item["main_worktree"] == main}
        require(len(bases) <= 1, f"Conflicting registered bases for {main}. Specify an alias or base.")
        branch = next(iter(bases), None)
        repositories[main] = {**resolve_base(Path(main), branch),
                              "base_ref": f"refs/heads/{branch}" if branch else "refs/remotes/origin/main"}
    return {"current_root": str(root), "primary_main_worktree": primary,
            "repositories": list(repositories.values())}


def fetch_main(directories):
    """Refresh only the default starting ref, after checking the whole batch."""
    mains = [Path(value) for value in directories]
    ref = "refs/remotes/origin/main"
    for main in mains:
        main_worktree(main)
        git(main, "remote", "get-url", "origin")
        target = git(main, "symbolic-ref", "--quiet", ref, allowed=(0, 1))
        require(target is None, f"Refusing to update symbolic {ref} in {main}")

    commits = {}
    for main in dict.fromkeys(mains):
        git(main, "fetch", "--no-tags", "--no-prune", "--no-recurse-submodules",
            "--no-write-fetch-head", "--refmap=", "origin", f"refs/heads/main:{ref}")
        commits[main] = git(main, "rev-parse", "--verify", f"{ref}^{{commit}}")
    return [{"main_worktree": str(main), "base_ref": ref, "start_commit": commits[main]}
            for main in mains]


def run(args):
    if args.command == "fetch-main":
        return fetch_main(args.directory)

    path = settings_file().with_name("repositories.json")
    original, data = read_registry(path)
    if args.command == "list":
        return data
    if args.command == "from-current":
        return from_current(args.cwd, data)
    if args.command == "resolve":
        keys = [alias_key(name) for name in args.alias]
        missing = [key for key in keys if key not in data]
        if missing:
            raise KeyError(", ".join(missing))
        return [verify(key, data[key], args.base_branch) for key in keys]

    key = alias_key(args.alias)
    if args.command == "unregister":
        if key not in data:
            raise KeyError(key)
        del data[key]
        save(path, original, data)
        return {"removed": key}

    item = {"main_worktree": find_main(args.directory), "base_branch": args.base_branch}
    result = verify(key, item)
    if data.get(key) != item:
        require(key not in data or args.replace, f"Alias {key!r} already exists. Verify before using --replace")
        data[key] = item
        save(path, original, data)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    register = commands.add_parser("register", help="save a verified main checkout under a local alias")
    register.add_argument("alias")
    register.add_argument("directory")
    register.add_argument("--base-branch", help="local branch used for new worktrees")
    register.add_argument("--replace", action="store_true", help="replace a verified existing mapping")
    commands.add_parser("list", help="show saved mappings without checking availability")
    lookup = commands.add_parser("resolve", help="verify the complete set, preserving request order")
    lookup.add_argument("alias", nargs="+")
    lookup.add_argument("--base-branch", help="override the local starting branch for this lookup only")
    context = commands.add_parser("from-current", help="infer main checkouts for a separate new requirement")
    context.add_argument("--cwd", required=True, help="original absolute directory inside the saved requirement")
    refresh = commands.add_parser("fetch-main", help="fetch origin/main for new requirement branches")
    refresh.add_argument("directory", nargs="+", help="absolute path of a verified main checkout")
    remove = commands.add_parser("unregister", help="forget a mapping without touching Git or client projects")
    remove.add_argument("alias")
    try:
        result = run(parser.parse_args())
    except KeyError as error:
        print(f"Unregistered repository: {error.args[0]}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
