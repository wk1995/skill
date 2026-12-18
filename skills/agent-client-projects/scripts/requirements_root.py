#!/usr/bin/env python3
"""Select a new requirement root or manage the machine-local default parent.

Exit codes: 0 on success, 1 when unset or no destination is available, 2 on validation or settings errors.
"""

import argparse
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory


CONFIG_NAME = ".agent-client-project.json"


def enclosing_requirement(cwd: Path):
    """Find a saved requirement even from inside one of its Git worktrees."""
    if not cwd.is_absolute() or not cwd.is_dir():
        raise ValueError("The original working directory must be an existing absolute directory")
    cwd = cwd.resolve(strict=True)
    found = None
    for node in (cwd, *cwd.parents):
        marker = node / CONFIG_NAME
        try:
            info = marker.lstat()
        except FileNotFoundError:
            continue
        if found is not None or not stat.S_ISREG(info.st_mode):
            raise ValueError(f"Ambiguous or invalid requirement config: {marker}")
        found = validate_directory_path(node, "The enclosing requirement")
    return found


def separate_destination(root: Path, current):
    if current is not None and (
        any(is_same_path(node, current) for node in (root, *root.parents))
        or any(is_same_path(node, root) for node in current.parents)
    ):
        raise ValueError(f"The new requirement must be separate from {current}")
    for node in root.parents:
        marker = node / CONFIG_NAME
        if marker.exists() or marker.is_symlink():
            raise ValueError(f"The destination belongs to another requirement: {node}")
    return root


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


def validate_directory_path(raw: Path, label: str) -> Path:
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
    resolved_dir = validate_directory_path(
        base / "agent-client-projects",
        "The settings directory",
    )
    return resolved_dir / "config.json"


def directory_path(value: str, label: str = "The default requirement parent") -> Path:
    return validate_directory_path(Path(value).expanduser(), label)


def checked_settings_file() -> Path:
    config = settings_file()
    if config.is_symlink() or (config.exists() and not config.is_file()):
        raise ValueError(f"The settings file must be a regular file: {config}")
    return config


def default_parent(config: Path):
    try:
        raw = config.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        settings = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON in {config}: {error}") from error
    value = settings.get("default_requirements_root") if isinstance(settings, dict) else None
    if not isinstance(value, str) or not value:
        raise ValueError(f"Missing or invalid default_requirements_root in {config}")
    return directory_path(value)


def select_root(args):
    """Select without creating anything. Only new requirements use this heuristic."""
    label = "The requirement root"
    cwd = Path.cwd() if args.cwd is None else Path(args.cwd).expanduser()
    current = enclosing_requirement(cwd)
    if args.root is not None:
        root = separate_destination(directory_path(args.root, label), current)
        return {"root": str(root), "source": "explicit"}

    cwd = cwd.resolve(strict=True)
    parent = default_parent(checked_settings_file())
    if next(cwd.iterdir(), None) is None:
        try:
            candidate = validate_directory_path(cwd, label)
            if current is not None:
                raise ValueError("The current directory belongs to another requirement")
            if parent is not None and is_same_path(candidate, parent):
                raise ValueError("The default parent cannot be used as the requirement root")
        except ValueError:
            if args.current:
                raise
        else:
            return {"root": str(candidate), "source": "current"}
    elif args.current:
        raise ValueError("The current directory is not empty")

    source = "default"
    if parent is None and current is not None:
        parent = current.parent
        source = "sibling"
    if parent is None or args.folder is None:
        return None
    name = args.folder
    if (not name.strip() or name.casefold() in {".", "..", ".git"} or "/" in name
            or "\\" in name or Path(name).anchor):
        raise ValueError("The requirement folder must be a single directory name")
    target = parent / name
    root = separate_destination(validate_directory_path(target, label), current)
    if target.is_symlink() or root != target:
        raise ValueError("The requirement folder must be a direct child of the default parent")
    if root.exists() and next(root.iterdir(), None) is not None:
        raise ValueError(f"Default destination already in use: {root}. Verify before explicit reuse")
    return {"root": str(root), "source": source}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("get", help="print the configured path, or exit 1 if unset")
    setter = commands.add_parser("set", help="save a default parent path")
    setter.add_argument("directory")
    commands.add_parser("unset", help="remove the saved default, or exit 1 if unset")
    checker = commands.add_parser("check", help="validate a requirement root, or exit 2 if unusable")
    checker.add_argument("directory")
    select = commands.add_parser("select", help="preview the root for a new requirement without writing")
    select.add_argument("--cwd", help="original local working directory, defaults to the process cwd")
    mode = select.add_mutually_exclusive_group()
    mode.add_argument("--root", help="explicit path, overriding current directory and default parent")
    mode.add_argument("--current", action="store_true", help="require the empty current directory, never fall back")
    select.add_argument("--folder", help="new folder under the default parent or beside the current requirement")
    args = parser.parse_args()

    try:
        if args.command == "check":
            path = directory_path(args.directory, label="The requirement root")
            print(path)
            return 0

        if args.command == "select":
            choice = select_root(args)
            if choice is None:
                return 1
            print(json.dumps(choice, ensure_ascii=False))
            return 0

        config = checked_settings_file()
        if args.command == "get":
            parent = default_parent(config)
            if parent is None:
                return 1
            print(parent)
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
