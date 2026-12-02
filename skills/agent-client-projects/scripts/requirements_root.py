#!/usr/bin/env python3
"""Read and persist the machine-local parent for requirement projects.

Exit codes: 0 on success, 1 when no default is saved, 2 on a settings error.
"""

import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def settings_file() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    if not base.is_absolute():
        raise ValueError("XDG_CONFIG_HOME must be an absolute path")
    return (base / "agent-client-projects").resolve() / "config.json"


def directory_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError("The default requirement parent must be an absolute path")
    path = path.resolve()
    if path == Path(path.anchor):
        raise ValueError("The default requirement parent must not be a filesystem root")
    if path == Path.home().resolve():
        raise ValueError(
            "The default requirement parent must not be the home directory; use a subdirectory"
        )
    if path.exists() and not path.is_dir():
        raise ValueError(f"The default requirement parent is not a directory: {path}")
    return path


def ensure_config_outside_git(directory: Path) -> None:
    for ancestor in (directory, *directory.parents):
        marker = ancestor / ".git"
        if marker.exists() or marker.is_symlink():
            raise ValueError("The settings directory must be outside Git worktrees")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("get", help="print the configured path, or exit 1 if unset")
    setter = commands.add_parser("set", help="save a default parent path")
    setter.add_argument("directory")
    commands.add_parser("unset", help="remove the saved default, or exit 1 if unset")
    args = parser.parse_args()

    try:
        config = settings_file()
        ensure_config_outside_git(config.parent)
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
            print(directory_path(value))
            return 0

        if args.command == "unset":
            try:
                config.unlink()
            except FileNotFoundError:
                return 1
            print(f"Removed {config}")
            return 0

        path = directory_path(args.directory)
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
