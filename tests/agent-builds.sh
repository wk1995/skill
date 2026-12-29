#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
BUILD="$ROOT/scripts/agent_build.py"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

python3 "$BUILD" --check
adapters="$(python3 "$BUILD" --list | cut -f1 | tr '\n' ' ')"
[[ " $adapters" == *" antigravity "* ]] || fail "Antigravity adapter was not discovered"
[[ " $adapters" == *" codex "* ]] || fail "Codex adapter was not discovered"
[[ " $adapters" == *" dsh "* ]] || fail "DeepSeek Harness adapter was not discovered"
[[ " $adapters" == *" opencode "* ]] || fail "OpenCode adapter was not discovered"
[[ " $adapters" == *" workbuddy "* ]] || fail "WorkBuddy adapter was not discovered"
[[ " $adapters" == *" workbuddy-ai "* ]] || fail "WorkBuddy AI adapter was not discovered"

antigravity_output="$tmp/antigravity"
codex_output="$tmp/codex"
dsh_output="$tmp/dsh"
opencode_output="$tmp/opencode"
workbuddy_output="$tmp/workbuddy"
workbuddy_ai_output="$tmp/workbuddy-ai"
antigravity_build_output="$(python3 "$BUILD" antigravity --output "$antigravity_output")"
codex_build_output="$(python3 "$BUILD" codex --output "$codex_output")"
dsh_build_output="$(python3 "$BUILD" dsh --output "$dsh_output")"
opencode_build_output="$(python3 "$BUILD" opencode --output "$opencode_output")"
workbuddy_build_output="$(python3 "$BUILD" workbuddy --output "$workbuddy_output")"
workbuddy_ai_build_output="$(python3 "$BUILD" workbuddy-ai --output "$workbuddy_ai_output")"
grep -Fq 'skill_sync.py relationships' <<<"$antigravity_build_output" || fail "Antigravity build did not print the relationship refresh command"
grep -Fq 'skill_sync.py relationships' <<<"$codex_build_output" || fail "Codex build did not print the relationship refresh command"
grep -Fq 'skill_sync.py relationships' <<<"$dsh_build_output" || fail "DeepSeek Harness build did not print the relationship refresh command"
grep -Fq 'skill_sync.py relationships' <<<"$opencode_build_output" || fail "OpenCode build did not print the relationship refresh command"
grep -Fq 'skill_sync.py relationships' <<<"$workbuddy_build_output" || fail "WorkBuddy build did not print the relationship refresh command"
grep -Fq 'skill_sync.py relationships' <<<"$workbuddy_ai_build_output" || fail "WorkBuddy AI build did not print the relationship refresh command"

[[ -f "$codex_output/.codex-plugin/plugin.json" ]] || fail "Codex plugin manifest is missing"
[[ -f "$antigravity_output/.agent-build.json" ]] || fail "Antigravity build manifest is missing"
[[ -f "$codex_output/.agent-build.json" ]] || fail "Codex build manifest is missing"
[[ -f "$dsh_output/.agent-build.json" ]] || fail "DeepSeek Harness build manifest is missing"
[[ -f "$opencode_output/.agent-build.json" ]] || fail "OpenCode build manifest is missing"
[[ -f "$workbuddy_output/.agent-build.json" ]] || fail "WorkBuddy build manifest is missing"
[[ -f "$workbuddy_ai_output/.agent-build.json" ]] || fail "WorkBuddy AI build manifest is missing"

for skill_dir in "$ROOT"/skills/*; do
  [[ -d "$skill_dir" ]] || continue
  skill="$(basename "$skill_dir")"
  [[ -f "$antigravity_output/$skill/SKILL.md" ]] || fail "Antigravity did not build $skill"
  [[ -f "$codex_output/skills/$skill/SKILL.md" ]] || fail "Codex did not build $skill"
  [[ -f "$dsh_output/$skill/SKILL.md" ]] || fail "DeepSeek Harness did not build $skill"
  [[ -f "$opencode_output/$skill/SKILL.md" ]] || fail "OpenCode did not build $skill"
  [[ -f "$workbuddy_output/$skill/SKILL.md" ]] || fail "WorkBuddy did not build $skill"
  [[ -f "$workbuddy_ai_output/$skill/SKILL.md" ]] || fail "WorkBuddy AI did not build $skill"
  [[ ! -e "$antigravity_output/$skill/agent-builds" ]] || fail "Antigravity artifact leaked agent-builds for $skill"
  [[ ! -e "$codex_output/skills/$skill/agent-builds" ]] || fail "Codex artifact leaked agent-builds for $skill"
  [[ ! -e "$dsh_output/$skill/agent-builds" ]] || fail "DeepSeek Harness artifact leaked agent-builds for $skill"
  [[ ! -e "$opencode_output/$skill/agent-builds" ]] || fail "OpenCode artifact leaked agent-builds for $skill"
  [[ ! -e "$workbuddy_output/$skill/agent-builds" ]] || fail "WorkBuddy artifact leaked agent-builds for $skill"
  [[ ! -e "$workbuddy_ai_output/$skill/agent-builds" ]] || fail "WorkBuddy AI artifact leaked agent-builds for $skill"
  if [[ "$skill" == pr-review-loop ]]; then
    [[ ! -e "$antigravity_output/$skill/pr-review-loop.yml" ]] || fail "Antigravity artifact leaked project review policy"
    [[ ! -e "$codex_output/skills/$skill/pr-review-loop.yml" ]] || fail "Codex artifact leaked project review policy"
    [[ ! -e "$dsh_output/$skill/pr-review-loop.yml" ]] || fail "DeepSeek Harness artifact leaked project review policy"
    [[ ! -e "$opencode_output/$skill/pr-review-loop.yml" ]] || fail "OpenCode artifact leaked project review policy"
    [[ ! -e "$workbuddy_output/$skill/pr-review-loop.yml" ]] || fail "WorkBuddy artifact leaked project review policy"
    [[ ! -e "$workbuddy_ai_output/$skill/pr-review-loop.yml" ]] || fail "WorkBuddy AI artifact leaked project review policy"
  fi
  grep -Fq '## Antigravity Build Adaptation' "$antigravity_output/$skill/SKILL.md" || fail "Antigravity adaptation missing for $skill"
  grep -Fq "/$skill" "$antigravity_output/$skill/SKILL.md" || fail "Antigravity slash invocation missing for $skill"
  grep -Fq '## Codex Build Adaptation' "$codex_output/skills/$skill/SKILL.md" || fail "Codex adaptation missing for $skill"
  grep -Fq "\$$skill" "$codex_output/skills/$skill/SKILL.md" || fail "Codex invocation was not rendered for $skill"
  grep -Fq '## DeepSeek Harness Build Adaptation' "$dsh_output/$skill/SKILL.md" || fail "DeepSeek Harness adaptation missing for $skill"
  grep -Fq '## OpenCode Build Adaptation' "$opencode_output/$skill/SKILL.md" || fail "OpenCode adaptation missing for $skill"
  grep -Fq "@$skill" "$opencode_output/$skill/SKILL.md" || fail "OpenCode explicit invocation missing for $skill"
  grep -Fq '## WorkBuddy Build Adaptation' "$workbuddy_output/$skill/SKILL.md" || fail "WorkBuddy adaptation missing for $skill"
  grep -Fq '## WorkBuddy AI Build Adaptation' "$workbuddy_ai_output/$skill/SKILL.md" || fail "WorkBuddy AI adaptation missing for $skill"
  [[ ! -e "$antigravity_output/$skill/agents/openai.yaml" ]] || fail "Antigravity artifact contains Codex UI metadata for $skill"
  [[ ! -e "$dsh_output/$skill/agents/openai.yaml" ]] || fail "DeepSeek Harness artifact contains Codex UI metadata for $skill"
  [[ ! -e "$opencode_output/$skill/agents/openai.yaml" ]] || fail "OpenCode artifact contains Codex UI metadata for $skill"
  [[ ! -e "$workbuddy_output/$skill/agents/openai.yaml" ]] || fail "WorkBuddy artifact contains Codex UI metadata for $skill"
  [[ ! -e "$workbuddy_ai_output/$skill/agents/openai.yaml" ]] || fail "WorkBuddy AI artifact contains Codex UI metadata for $skill"
done

[[ -f "$codex_output/skills/sync-skills/agents/openai.yaml" ]] || fail "Codex override was not materialized"
grep -Fq '## Antigravity Sync Adaptation' "$antigravity_output/sync-skills/SKILL.md" || fail "per-Skill Antigravity instructions were not appended"
grep -Fq '## Codex Sync Adaptation' "$codex_output/skills/sync-skills/SKILL.md" || fail "per-Skill Codex instructions were not appended"
grep -Fq '## DeepSeek Harness Sync Adaptation' "$dsh_output/sync-skills/SKILL.md" || fail "per-Skill DeepSeek Harness instructions were not appended"
grep -Fq '## OpenCode Sync Adaptation' "$opencode_output/sync-skills/SKILL.md" || fail "per-Skill OpenCode instructions were not appended"
grep -Fq '## WorkBuddy Sync Adaptation' "$workbuddy_output/sync-skills/SKILL.md" || fail "per-Skill WorkBuddy instructions were not appended"
grep -Fq '## WorkBuddy AI Sync Adaptation' "$workbuddy_ai_output/sync-skills/SKILL.md" || fail "per-Skill WorkBuddy AI instructions were not appended"
grep -Fq '"adapter_version": "1.0.0"' "$antigravity_output/.agent-build.json" || fail "Antigravity adapter version missing from build manifest"
grep -Fq '"artifact_version": "0.1.0"' "$antigravity_output/.agent-build.json" || fail "Antigravity artifact version missing from build manifest"
grep -Fq '"adapter_version": "1.0.0"' "$dsh_output/.agent-build.json" || fail "DeepSeek Harness adapter version missing from build manifest"
grep -Fq '"artifact_version": "0.1.0"' "$dsh_output/.agent-build.json" || fail "DeepSeek Harness artifact version missing from build manifest"
grep -Fq '"adapter_version": "1.0.0"' "$opencode_output/.agent-build.json" || fail "OpenCode adapter version missing from build manifest"
grep -Fq '"artifact_version": "0.1.0"' "$opencode_output/.agent-build.json" || fail "OpenCode artifact version missing from build manifest"
grep -Fq '"adapter_version": "1.0.1"' "$workbuddy_ai_output/.agent-build.json" || fail "WorkBuddy AI adapter version missing from build manifest"
grep -Fq '"artifact_version": "1.0.0"' "$workbuddy_ai_output/.agent-build.json" || fail "WorkBuddy AI artifact version missing from build manifest"
grep -Fq '"adapter_version": "1.1.2"' "$codex_output/.agent-build.json" || fail "adapter version missing from build manifest"
grep -Fq '"artifact_version": "1.0.0"' "$codex_output/.agent-build.json" || fail "artifact version missing from build manifest"
grep -Fq '"schema_version": 2' "$codex_output/.agent-build.json" || fail "build manifest v2 is missing"
grep -Fq '"sync_id": "sync-skills"' "$codex_output/.agent-build.json" || fail "stable Skill identity missing from build manifest"
grep -Fq '"portable_digest":' "$codex_output/.agent-build.json" || fail "portable source digest missing from build manifest"
grep -Fq '"output_digest":' "$codex_output/.agent-build.json" || fail "output digest missing from build manifest"

PYTHONDONTWRITEBYTECODE=1 python3 - "$ROOT/platforms/codex/adapter.json" "$codex_output/.codex-plugin/plugin.json" <<'PY'
import json
import sys
from pathlib import Path

adapter = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
plugin = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
assert plugin["version"] == adapter["artifact_version"]
assert plugin["skills"] == "./skills/"
print("PASS: Codex plugin manifest matches the adapter artifact version")
PY

PYTHONDONTWRITEBYTECODE=1 python3 - "$BUILD" "$tmp" <<'PY'
import importlib.util
import json
import sys
from pathlib import Path

script = Path(sys.argv[1])
fixture_root = Path(sys.argv[2]) / "extension-fixture"
spec = importlib.util.spec_from_file_location("agent_build", script)
assert spec is not None and spec.loader is not None
agent_build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent_build)

(fixture_root / "platforms" / "new-agent").mkdir(parents=True)
(fixture_root / "skills" / "demo" / "agent-builds").mkdir(parents=True)
(fixture_root / "platforms" / "new-agent" / "adapter.json").write_text(
    json.dumps({
        "schema_version": 1,
        "id": "new-agent",
        "version": "1.0.0",
        "artifact_version": "1.0.0",
        "skills_path": "skills",
        "skill_append": "SKILL.append.md",
        "local_skill_roots": [{"type": "home-relative", "path": ".new-agent/skills"}],
    }),
    encoding="utf-8",
)
(fixture_root / "platforms" / "new-agent" / "SKILL.append.md").write_text(
    "## New Agent\n\nBuilt for {{skill_name}} by {{adapter_id}}.\n",
    encoding="utf-8",
)
(fixture_root / "platforms" / "new-agent" / "CHANGELOG.md").write_text(
    "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2026-09-07\n\n- Initial adapter.\n",
    encoding="utf-8",
)
(fixture_root / "skills" / "demo" / "SKILL.md").write_text(
    """---
name: demo
description: Demonstrate an extensible Agent build.
metadata:
  sync_id: "demo"
  version: "2.3.4"
---

# Demo
""",
    encoding="utf-8",
)

agent_build.ROOT = fixture_root
agent_build.SKILLS_DIR = fixture_root / "skills"
agent_build.PLATFORMS_DIR = fixture_root / "platforms"
agent_build.DEFAULT_OUTPUT_DIR = fixture_root / "dist"
agent_build.validate_all()
output = agent_build.build("new-agent", [], None, False)
generated = (output / "skills" / "demo" / "SKILL.md").read_text(encoding="utf-8")
assert "Built for demo by new-agent." in generated
assert not (output / "skills" / "demo" / "agent-builds").exists()
manifest = json.loads((output / ".agent-build.json").read_text(encoding="utf-8"))
assert manifest["schema_version"] == 2
assert manifest["skills"][0]["sync_id"] == "demo"
assert manifest["skills"][0]["core_version"] == "2.3.4"
assert len(manifest["skills"][0]["portable_digest"]) == 64
assert len(manifest["skills"][0]["output_digest"]) == 64

for unsafe in (".git", "scripts", ".skill-sync", "README.md", "dist"):
    try:
        agent_build.safe_output(fixture_root / unsafe)
    except agent_build.BuildError as error:
        assert "repository" in str(error) or "dist" in str(error), str(error)
    else:
        raise AssertionError(f"repository output must be rejected: {unsafe}")

unrecognized = fixture_root.parent / "unrecognized-output"
unrecognized.mkdir()
sentinel = unrecognized / "keep.txt"
sentinel.write_text("keep\n", encoding="utf-8")
try:
    agent_build.build("new-agent", [], str(unrecognized), True)
except agent_build.BuildError as error:
    assert ".agent-build.json" in str(error), str(error)
else:
    raise AssertionError("--force must reject an existing directory that is not a generated artifact")
assert sentinel.read_text(encoding="utf-8") == "keep\n"

first_manifest = (output / ".agent-build.json").read_text(encoding="utf-8")

rogue_override = fixture_root / "skills" / "demo" / "agent-builds" / "rogue-agent"
rogue_override.mkdir()
(rogue_override / "unexpected.txt").write_text("must not be ignored\n", encoding="utf-8")
try:
    agent_build.build("new-agent", [], None, True)
except agent_build.BuildError as error:
    assert "has no matching platform adapter" in str(error), str(error)
else:
    raise AssertionError("direct builds must validate and reject undeclared Agent overrides")
assert (output / ".agent-build.json").read_text(encoding="utf-8") == first_manifest
(rogue_override / "unexpected.txt").unlink()
rogue_override.rmdir()

nested_fragment = (
    fixture_root / "skills" / "demo" / "agent-builds" / "new-agent" / "nested" / "SKILL.append.md"
)
nested_fragment.parent.mkdir(parents=True)
nested_fragment.write_text("Leaked {{skill_name}} instructions.\n", encoding="utf-8")
try:
    agent_build.build("new-agent", [], None, True)
except agent_build.BuildError as error:
    assert "reserved override file" in str(error), str(error)
else:
    raise AssertionError("direct builds must reject nested reserved append fragments")
assert not (output / "skills" / "demo" / "nested" / "SKILL.append.md").exists()
assert (output / ".agent-build.json").read_text(encoding="utf-8") == first_manifest
nested_fragment.unlink()
nested_fragment.parent.rmdir()
(nested_fragment.parent.parent).rmdir()

for source in (fixture_root / "skills" / "demo", fixture_root / "platforms" / "new-agent"):
    for prefix in (Path(), Path("nested")):
        for name in (".email-management/canary", "email-management.local.json", "email-management.local.toml"):
            path = source / prefix / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("synthetic local-only data", encoding="utf-8")
            try:
                agent_build.build("new-agent", [], None, True)
            except agent_build.BuildError as error:
                assert "Local email data found" in str(error), str(error)
            else:
                raise AssertionError("build must reject local email data before replacing the artifact")
            assert path.read_text(encoding="utf-8") == "synthetic local-only data"
            assert (output / ".agent-build.json").read_text(encoding="utf-8") == first_manifest
            assert not list(output.parent.glob(f".{output.name}-build-*"))
            fresh = output.parent / "absent" / "build"
            try:
                agent_build.build("new-agent", [], str(fresh), False)
            except agent_build.BuildError as error:
                assert "Local email data found" in str(error), str(error)
            else:
                raise AssertionError("build must reject local email data before creating an artifact")
            assert not fresh.parent.exists()
            path.unlink()
            if name.startswith(".email-management/"):
                path.parent.rmdir()

rebuilt = agent_build.build("new-agent", [], None, True)
assert rebuilt == output
assert (rebuilt / ".agent-build.json").read_text(encoding="utf-8") == first_manifest
assert agent_build.build("new-agent", [], None, True) == output
print("PASS: a new Agent is added by one platform directory without builder or Skill changes")
PY

printf 'PASS: declarative Agent builds preserve portable cores and materialize platform overrides\n'
