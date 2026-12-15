#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"

PYTHONDONTWRITEBYTECODE=1 python3 - "$ROOT" <<'PY'
import json
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
build = root / "skills/build-pipeline-engineering"
source = root / "skills/source-version-train"

schema = json.loads((build / "references/build-handoff.schema.json").read_text(encoding="utf-8"))
assert schema["title"] == "Build handoff receipt v1"
assert schema["properties"]["schema_version"]["const"] == 1
assert schema["properties"]["upload"]["properties"]["owner"]["enum"] == ["build", "publish"]
assert schema["properties"]["build_input_digest"]["pattern"].startswith("^[0-9a-f]")
assert set(schema["required"]) >= {"repository", "source_sha", "build_input_digest", "artifacts", "upload", "destination_receipt"}
source_schema = source / "references/build-handoff.schema.json"
if source_schema.exists():  # the matching source Skill PR may not be merged yet
    assert schema == json.loads(source_schema.read_text(encoding="utf-8"))

frontmatter = (build / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[1]
assert re.search(r'^  version: "2\.2\.0"$', frontmatter, re.MULTILINE)

skill = (build / "SKILL.md").read_text(encoding="utf-8")
model = (build / "references/build-pipeline-model.md").read_text(encoding="utf-8")
guide = (build / "references/build-environment-and-identity.md").read_text(encoding="utf-8")
for needle in ("build_input_digest", "upload owner", "validate-environment", "unverified", "build-handoff.schema.json"):
    assert needle in skill, needle
for needle in ("one declared upload owner", "Build identity is a stable digest", "cache", "byte-reproducible"):
    assert needle in model, needle
for needle in ("schema_version: 1", "immutable commit SHAs", "environment-ready", "install-verified",
               "hosted label", "rm --one-file-system", "fault-injection"):
    assert needle in guide, needle

english = (build / "README.md").read_text(encoding="utf-8")
chinese = (build / "README.zh-CN.md").read_text(encoding="utf-8")
for needle in ("build-input digest", "one upload owner", "unverified", "validate-environment"):
    assert needle in english, needle
for needle in ("build-input digest", "唯一上传方", "unverified", "验证构建环境"):
    assert needle in chinese, needle
for heading in ("How To Use It", "When It Triggers", "When It Does Not Trigger"):
    assert f"## {heading}" in english
for heading in ("如何使用", "何时触发", "何时不触发"):
    assert f"## {heading}" in chinese

changelog = (build / "CHANGELOG.md").read_text(encoding="utf-8")
assert "## [2.2.0] - 2026-12-15" in changelog
assert "- Change-Type: feature" in changelog
assert "## [Unreleased]" in changelog

print("PASS: build-pipeline handoff, identity, and evidence contracts")
PY
