#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
SCRIPT="$ROOT/skills/sync-skills/scripts/skill_sync.py"

PYTHONDONTWRITEBYTECODE=1 python3 - "$SCRIPT" <<'PY'
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

script = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("skill_sync", script)
skill_sync = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(skill_sync)

# Adapter roots belong to the machine, not to this fixture: the regression only
# exercises the retirement bookkeeping, so both validations are stubbed.
skill_sync.adapter_roots_for_project = lambda args: ([], [])
skill_sync.validate_agent_target = lambda agent_id, target, adapters, roots: None


def skill(path: Path, name: str = "demo", sync_id=None) -> Path:
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: test fixture\nmetadata:\n"
        f"  sync_id: \"{sync_id or name}\"\n  version: \"0.0.1\"\n---\n",
        encoding="utf-8",
    )
    return path


def run(argv: list[str]) -> tuple[int, dict]:
    args = skill_sync.build_parser().parse_args(argv)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = args.func(args)
    return code, json.loads(output.getvalue())


def rejects(argv: list[str], expected: str) -> None:
    try:
        run(argv)
    except SystemExit as exc:
        assert expected in str(exc), str(exc)
    else:
        raise AssertionError(f"expected rejection containing {expected!r}: {argv}")


with tempfile.TemporaryDirectory() as raw_tmp:
    tmp = Path(raw_tmp).resolve()
    repo = skill(tmp / "repo", "demo", "demo")
    state = tmp / "state"
    agent_old = skill(tmp / "agent-a" / "demo", "demo", "demo")
    agent_new = tmp / "agent-b" / "demo"

    run(["--state-dir", str(state), "link", "demo", "--repo", str(repo)])
    _, linked = run([
        "--state-dir", str(state), "link-location", "demo",
        "--location-id", "local:workbuddy", "--kind", "local",
        "--agent-id", "workbuddy", "--path", str(agent_old),
    ])
    assert linked["retired_paths"] == [], linked

    shutil.copytree(agent_old, agent_new)
    _, moved = run([
        "--state-dir", str(state), "link-location", "demo",
        "--location-id", "local:workbuddy", "--kind", "local",
        "--agent-id", "workbuddy", "--path", str(agent_new), "--replace",
    ])
    assert moved["retired_paths"] == [str(agent_old)], moved
    assert [entry["path"] for entry in moved["orphaned_installs"]] == [str(agent_old)], moved
    assert agent_old.is_dir(), "retiring a path must never delete it implicitly"

    status_code, status = run(["--state-dir", str(state), "status", "demo"])
    assert status_code == 2, status
    assert status["clean"] is False, status
    assert [entry["path"] for entry in status["orphaned_installs"]] == [str(agent_old)], status

    # A retired copy whose SKILL.md belongs to another identity is never deleted.
    # The identity can only diverge after retirement: link-location rejects a
    # mismatched copy up front, so mutate the abandoned install directly.
    (agent_old / "SKILL.md").write_text(
        "---\nname: demo\ndescription: test fixture\nmetadata:\n"
        "  sync_id: \"other-skill\"\n  version: \"0.0.1\"\n---\n",
        encoding="utf-8",
    )
    rejects([
        "--state-dir", str(state), "link-location", "demo",
        "--location-id", "local:workbuddy", "--kind", "local",
        "--agent-id", "workbuddy", "--path", str(agent_new), "--replace", "--prune-retired",
    ], "another Skill identity")
    assert agent_old.is_dir()
    (agent_old / "SKILL.md").write_text(
        "---\nname: demo\ndescription: test fixture\nmetadata:\n"
        "  sync_id: \"demo\"\n  version: \"0.0.1\"\n---\n",
        encoding="utf-8",
    )

    # Re-registering the retired path forgets the record instead of pruning it.
    _, restored = run([
        "--state-dir", str(state), "link-location", "demo",
        "--location-id", "local:workbuddy", "--kind", "local",
        "--agent-id", "workbuddy", "--path", str(agent_old), "--replace",
    ])
    assert all(entry["path"] != str(agent_old) for entry in restored["retired_installs"]), restored
    assert all(entry["path"] != str(agent_old) for entry in restored["orphaned_installs"]), restored

    # An authorized prune snapshots the retired copy and then removes it.
    _, pruned = run([
        "--state-dir", str(state), "link-location", "demo",
        "--location-id", "local:workbuddy", "--kind", "local",
        "--agent-id", "workbuddy", "--path", str(agent_new), "--replace", "--prune-retired",
    ])
    assert pruned["pruned_paths"] == [str(agent_old)], pruned
    assert not agent_old.exists(), "authorized prune must delete the retired install"
    snapshot = state / "snapshots" / "demo" / pruned["pruned_installs"][0]["snapshot"]
    assert (snapshot / "manifest.json").is_file(), snapshot
    assert (snapshot / "local-workbuddy" / "SKILL.md").is_file(), snapshot
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["operation"] == "prune-retired-install", manifest
    assert manifest["original_path"] == str(agent_old), manifest
    assert pruned["retired_installs"] == [], pruned

    _, after = run(["--state-dir", str(state), "status", "demo"])
    assert after["orphaned_installs"] == [], after
    assert after["clean"] is True, after

    # A rejected record must never delete an earlier valid one: validation has
    # to finish for every record before the first removal.
    guard_old = skill(tmp / "guard-a" / "demo", "demo", "demo")
    guard_mid = tmp / "guard-b" / "demo"
    shutil.copytree(guard_old, guard_mid)
    guard_new = tmp / "guard-c" / "demo"
    for target in (guard_old, guard_mid, guard_new):
        run([
            "--state-dir", str(state), "link-location", "demo",
            "--location-id", "local:workbuddy", "--kind", "local",
            "--agent-id", "workbuddy", "--path", str(target), "--replace",
        ])
    shutil.rmtree(guard_mid)
    os.symlink(guard_old, guard_mid)
    rejects([
        "--state-dir", str(state), "link-location", "demo",
        "--location-id", "local:workbuddy", "--kind", "local",
        "--agent-id", "workbuddy", "--path", str(guard_new), "--replace", "--prune-retired",
    ], "symbolic-link")
    assert agent_new.is_dir(), "a rejected prune must not delete an earlier candidate"
    assert guard_old.is_dir(), "a rejected prune must not delete an earlier candidate"

print("PASS: retired install paths are recorded, reported, and pruned only when authorized")
PY
