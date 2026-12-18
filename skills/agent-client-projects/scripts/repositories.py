#!/usr/bin/env python3
"""Manage local repository aliases and resolve their starting branches without changing Git."""

import argparse
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory

from project_config import folded, git, git_path, main_worktree, require, unique_fields, worktrees
from requirements_root import settings_file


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


def verify(key, item, override=None):
    main = Path(item["main_worktree"])
    main_worktree(main)
    branch = override if override is not None else item["base_branch"]
    commit = None
    if branch is not None:
        require(branch and not branch.startswith("-"), "Expected a local branch name")
        ref = f"refs/heads/{branch}"
        git(main, "check-ref-format", ref)
        commit = git(main, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", allowed=(0, 1))
        require(commit, f"Missing local base branch {branch!r} in {main}")
    return {"alias": key, "main_worktree": str(main), "base_branch": branch, "start_commit": commit}


def run(args):
    path = settings_file().with_name("repositories.json")
    original, data = read_registry(path)
    if args.command == "list":
        return data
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
