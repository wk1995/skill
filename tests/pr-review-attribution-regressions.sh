#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"

PYTHONDONTWRITEBYTECODE=1 python3 - "$ROOT" <<'PY'
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
skill = root / "skills/pr-review-loop"
texts = {
    "SKILL.md": (skill / "SKILL.md").read_text(encoding="utf-8"),
    "README.md": (skill / "README.md").read_text(encoding="utf-8"),
    "README.zh-CN.md": (skill / "README.zh-CN.md").read_text(encoding="utf-8"),
}

frontmatter = texts["SKILL.md"].split("---", 2)[1]
assert re.search(r'^  version: "2\.0\.0"$', frontmatter, re.MULTILINE), frontmatter

attribution = texts["SKILL.md"]
assert "| Commit message | Follow the `git-commit-message` policy and its preflight" in attribution
assert "The `git-commit-message`" in attribution
assert "sole authority" in attribution
assert "ai_prefix: false" in attribution
assert "carrying the same platform and model" not in attribution
assert "## Regression Evidence And CI Checks" in attribution
assert "first review round" in attribution and "not only" in attribution
assert "fails on the pinned head" in attribution and "passes after" in attribution
assert "authenticated identity belonging to the running AI" in attribution
assert "impersonate the PR author" in attribution
assert "comment author identity actually used" in attribution

for name in ("README.md", "README.zh-CN.md"):
    body = texts[name]
    assert "git-commit-message" in body, name
    assert "CI" in body or "CI check" in body, name
    assert "test" in body or "测试" in body, name
    for heading in (("How To Use It", "When It Triggers", "When It Does Not Trigger")
                    if name == "README.md" else ("如何使用", "何时触发", "何时不触发")):
        assert f"## {heading}" in body, (name, heading)

changelog = (skill / "CHANGELOG.md").read_text(encoding="utf-8")
release = changelog.split("## [2.0.0] - ", 1)[1].split("\n## ", 1)[0]
assert "- Change-Type: breaking" in release
assert "- Migration:" in release and "- Breaking-Change:" in release
assert "Every artifact this loop produces" not in attribution
assert "partially fixed as not-fixed" in attribution
assert "preflight fails, stop" in attribution
assert "repository fallback" in attribution
assert "sole authority" in changelog

print("PASS: pr-review-loop attribution and regression contracts")
PY
