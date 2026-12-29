# Antigravity Adapter Changelog

## [Unreleased]

## [1.0.0] - 2026-12-29

- Change-Type: initial
- Summary: Add the Google Antigravity (`antigravity`) adapter with its own Agent ID, Antigravity personal Skill roots, and generated Skill-collection artifact.
- Compatibility: New adapter; the Antigravity adapter itself leaves existing Codex, WorkBuddy, WorkBuddy AI, DeepSeek Harness, and OpenCode adapter contracts and portable Skill workflows unchanged (separate from portable Skill releases such as `sync-skills` `0.8.1`), while pre-existing local `dist/<other-agent>/` builds of `sync-skills` require a one-time rebuild because `input_digest` hashes `skills/sync-skills/agent-builds/`.
- Stable-Contract: Discover and trigger Skills progressively from the portable `name` and `description`, invoke explicitly with `/<skill-name>` across Antigravity App, CLI, and IDE, and do not require Codex `$` invocation syntax or `agents/openai.yaml`; inventory the native personal root `~/.gemini/config/skills` and the shared cross-tool compatibility root `~/.agents/skills` as one-level directory bundles; prefer the native root over compatibility roots in generated guidance; compare a local install only to the same-Agent `antigravity` build.
- Readiness: Checked the official Google Antigravity Skills documentation at https://antigravity.google/docs/skills.md and Customization Discovery documentation at https://antigravity.google/docs/customization-discovery.md on 2026-12-29 alongside local Antigravity App (`2.43.1`) and Antigravity CLI (`1.6.5`): personal skills shared across Antigravity App, CLI, and IDE live one level deep under `~/.gemini/config/skills/<skill-folder>/SKILL.md`, with `~/.agents/skills/<skill-folder>/SKILL.md` discovered at lower priority across tools. The adapter writes a plain Skill collection (`skills_path: "."`) because each generated Skill installs directly under a discovered personal root without plugin `<plugin>:<skill>` namespacing. Workspace roots (`.agents/skills/` and legacy `.agent/skills/`, `_agents/skills/`, `_agent/skills/`), CLI-only personal roots (`~/.gemini/antigravity-cli/skills/` and `~/.gemini/skills/`), legacy Antigravity IDE root (`~/.gemini/antigravity/skills/`), plugin bundles (`~/.gemini/config/plugins/<plugin>/skills/`), and manifest-declared paths (`skills.json`) are excluded from default auto-inventory and can be supplied through explicit relationship-report arguments.

## [artifact 0.1.0] - 2026-12-29

- Change-Type: initial
- Summary: Initial Antigravity Skill-collection artifact.
- Compatibility: New artifact; consumers install generated Skills under an Antigravity personal Skill root, preferring the native `~/.gemini/config/skills` root across Antigravity App, CLI, and IDE and keeping shared `~/.agents/skills` installs separate from Codex, DeepSeek Harness, OpenCode, and WorkBuddy builds.
