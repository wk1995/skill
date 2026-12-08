#!/usr/bin/env python3
"""Read and persist the machine-local parent for requirement projects.

Exit codes: 0 on success, 1 when no default is saved, 2 on a settings error.
"""

import argparse
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory


def is_same_path(left: Path, right: Path) -> bool:
    if left == right:
        return True
    try:
        return left.samefile(right)
    except OSError:
        return False


def ensure_usable_directory_chain(candidate: Path, label: str) -> None:
    for node in reversed((candidate, *candidate.parents)):
        try:
            info = os.lstat(node)
        except FileNotFoundError:
            break
        if stat.S_ISLNK(info.st_mode):
            try:
                target = os.stat(node)
            except FileNotFoundError as error:
                raise ValueError(f"{label} uses a dangling symlink: {node}") from error
            if not stat.S_ISDIR(target.st_mode):
                raise ValueError(f"{label} is not a directory: {node}")
        elif not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"{label} is not a directory: {node}")


def ensure_outside_git(directory: Path, message: str) -> None:
    for ancestor in (directory, *directory.parents):
        marker = ancestor / ".git"
        if marker.exists() or marker.is_symlink():
            raise ValueError(message)


def settings_file(environ=None, platform=None) -> Path:
    values = os.environ if environ is None else environ
    system = sys.platform if platform is None else platform
    xdg = values.get("XDG_CONFIG_HOME")
    if xdg:
        base = Path(xdg)
    elif system.startswith("win"):
        appdata = values.get("APPDATA")
        if not appdata:
            raise ValueError("APPDATA must be set when XDG_CONFIG_HOME is unset on Windows")
        base = Path(appdata)
    else:
        base = Path.home() / ".config"
    if not base.is_absolute():
        raise ValueError("The settings base directory must be an absolute path")
    settings_dir = base / "agent-client-projects"
    ensure_usable_directory_chain(settings_dir, "The settings directory")
    resolved_dir = settings_dir.resolve()
    ensure_usable_directory_chain(resolved_dir, "The settings directory")
    return resolved_dir / "config.json"


def directory_path(value: str, label: str = "The default requirement parent") -> Path:
    raw = Path(value).expanduser()
    if not raw.is_absolute():
        raise ValueError(f"{label} must be an absolute path")
    ensure_usable_directory_chain(raw, label)
    path = raw.resolve()
    ensure_usable_directory_chain(path, label)
    if is_same_path(path, Path(path.anchor)):
        raise ValueError(f"{label} must not be a filesystem root")
    if is_same_path(path, Path.home().resolve()):
        raise ValueError(f"{label} must not be the home directory; use a subdirectory")
    ensure_outside_git(path, f"{label} must be outside Git worktrees")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("get", help="print the configured path, or exit 1 if unset")
    setter = commands.add_parser("set", help="save a default parent path")
    setter.add_argument("directory")
    commands.add_parser("unset", help="remove the saved default, or exit 1 if unset")
    checker = commands.add_parser("check", help="validate a requirement root, or exit 2 if unusable")
    checker.add_argument("directory")
    args = parser.parse_args()

    try:
        if args.command == "check":
            path = directory_path(args.directory, label="The requirement root")
            print(path)
            return 0

        config = settings_file()
        ensure_outside_git(config.parent, "The settings directory must be outside Git worktrees")
        if config.is_symlink() or (config.exists() and not config.is_file()):
            raise ValueError(f"The settings file must be a regular file: {config}")
        if args.command == "get":
            try:
                raw = config.read_text(encoding="utf-8")
            except FileNotFoundError:
                return 1
            try:
                settings = json.loads(raw)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON in {config}: {error}") from error
            value = settings.get("default_requirements_root") if isinstance(settings, dict) else None
            if not isinstance(value, str) or not value:
                raise ValueError(f"Missing or invalid default_requirements_root in {config}")
            print(directory_path(value, label="The default requirement parent"))
            return 0

        if args.command == "unset":
            try:
                config.unlink()
            except FileNotFoundError:
                return 1
            print(f"Removed {config}")
            return 0

        path = directory_path(args.directory, label="The default requirement parent")
        config.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=config.parent) as tmp:
            staged = Path(tmp) / config.name
            staged.write_text(
                json.dumps({"default_requirements_root": str(path)}, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            staged.replace(config)
        print(path)
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
