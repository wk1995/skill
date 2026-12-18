# OpenCode Adapter Changelog

## [Unreleased]

## [1.0.0] - 2026-12-15

- Change-Type: initial
- Summary: Add the OpenCode (`opencode`) adapter with its own Agent ID, OpenCode global Skill roots, and generated Skill-collection artifact.
- Compatibility: New adapter; existing Codex, WorkBuddy, WorkBuddy AI, and DeepSeek Harness consumers, portable Skills, and their artifacts are unchanged.
- Stable-Contract: Discover and trigger Skills from the portable `name` and `description`, load by the directory-derived Skill ID through the `skill` tool or an explicit `@id` mention, and do not require Codex `$` invocation syntax or `agents/openai.yaml`; inventory the native global root `~/.config/opencode/skills` (or `$XDG_CONFIG_HOME/opencode/skills`) plus the global compatibility roots `~/.claude/skills` and `~/.agents/skills` as directory bundles; prefer the native root over compatibility roots in generated guidance; compare a local install only to the same-Agent `opencode` build.
- Readiness: Checked the OpenCode V2 Skills documentation at https://opencode.ai/v2/docs/skills on 2026-10-19 and the installed OpenCode V2 runtime on 2026-12-15: global discovery sources are `~/.config/opencode/skills` (or `$XDG_CONFIG_HOME/opencode/skills`) plus the compatibility roots `~/.claude/skills` and `~/.agents/skills`, project sources are `.opencode/skills`, `.claude/skills`, and `.agents/skills` searched from the current directory to the filesystem root, and every source accepts a `<name>/SKILL.md` directory bundle or a flat `<name>.md` file. The adapter writes a plain Skill collection (`skills_path: "."`) because each generated Skill installs directly under a discovered global root, where OpenCode derives the Skill ID from the directory name. The relationship report inventories directory-bundle copies (`<name>/SKILL.md`) only, so flat Markdown copies are not represented; nested grouping directories, project sources, and non-XDG relocated roots can be added through explicit relationship-report arguments.

## [artifact 0.1.0] - 2026-12-15

- Change-Type: initial
- Summary: Initial OpenCode Skill-collection artifact.
- Compatibility: New artifact; consumers install generated Skills under an OpenCode global Skill root, preferring the native `~/.config/opencode/skills` (or `$XDG_CONFIG_HOME/opencode/skills`) over compatibility roots and keeping shared `~/.agents/skills` installs separate from Codex, WorkBuddy, WorkBuddy AI, and DeepSeek Harness builds.
