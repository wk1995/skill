# Agent Build Architecture

This document defines how portable Skill sources are adapted for Antigravity, Codex, WorkBuddy, WorkBuddy AI, DeepSeek Harness, OpenCode, and future Agent runtimes without spreading platform rules across every Skill.

## Responsibility Boundaries

The repository has three layers:

```text
skills/<skill>/                    portable source and core version
  SKILL.md
  README.md
  README.zh-CN.md
  CHANGELOG.md
  agent-builds/<agent>/            optional per-Skill overrides

platforms/<agent>/                 defaults for all Skills on one Agent
  adapter.json
  SKILL.append.md                  optional generated instruction suffix
  root/                            optional artifact-root overlay

dist/<agent>/                      generated artifact; never committed
```

`SKILL.md` contains only the workflow that remains true across Agents: purpose, routing, domain procedure, safety boundaries, and stable core metadata. It must not document an Agent's installation path, invocation prefix, UI manifest, or discovery implementation.

`platforms/<agent>/` owns the default packaging and runtime adaptation for every Skill. `skills/<skill>/agent-builds/<agent>/` is an overlay used only when one Skill needs extra platform files or instructions. Codex `agents/openai.yaml` metadata is therefore stored in the Codex override and materialized at the standard path only in `dist/codex`.

## Declarative Adapter Contract

Every adapter is discovered by scanning `platforms/*/adapter.json`; there is no central Agent list. The manifest fields are:

- `schema_version`: currently `1`.
- `id`: lowercase hyphenated Agent identifier matching the directory name.
- `version`: adapter implementation/configuration version.
- `artifact_version`: version of the generated distributable bundle.
- `skills_path`: relative directory in the artifact where Skills are written; `.` is allowed.
- `local_skill_roots`: non-empty list of declarative, side-effect-free local installation resolvers. `home-relative` resolves below the current user's home; optional or required `env` reads one named absolute-path environment variable (or an absolute base directory), with optional safe relative `path` appended to it and optional `default_home` used as a home-relative fallback when the variable is unset. A `default_home` fallback cannot be combined with a required variable.
- `root_overlay`: optional directory copied once to the artifact root.
- `skill_overlay`: optional directory copied into every generated Skill.
- `skill_append`: optional Markdown fragment appended to every generated `SKILL.md`.

Adapter fragments may use `{{skill_name}}`, `{{adapter_id}}`, `{{adapter_version}}`, and `{{artifact_version}}`. A Skill override may contain one top-level `SKILL.append.md` fragment and any files that should overlay the built Skill. The reserved fragment is appended rather than copied; nested files with that reserved name are rejected.

Build inputs must be regular files and directories. Symbolic links, undeclared Agent override directories, nested reserved append fragments, and parent-traversal paths are rejected by both `--check` and direct builds. Repository-local outputs must be children of `dist/`. With `--force`, the builder replaces only a directory whose regular `.agent-build.json` identifies it as an artifact for the selected platform; unrelated directories and files are preserved. The builder stages the complete artifact before replacing a validated existing output.

## Build Flow

Run:

```bash
python3 scripts/agent_build.py --list
python3 scripts/agent_build.py --check
python3 scripts/agent_build.py antigravity --skill sync-skills
python3 scripts/agent_build.py codex
python3 scripts/agent_build.py dsh --skill sync-skills
python3 scripts/agent_build.py opencode --skill sync-skills
python3 scripts/agent_build.py workbuddy --skill sync-skills
python3 scripts/agent_build.py workbuddy-ai --skill sync-skills
```

For each selected Skill, the builder:

1. copies the portable source while excluding `agent-builds/` and the root `pr-review-loop.yml` policy of the Skill identified by `metadata.sync_id: pr-review-loop` (including after a rename);
2. applies the adapter-wide Skill overlay;
3. applies `agent-builds/<agent>/` for that Skill;
4. appends adapter-wide and per-Skill instruction fragments;
5. records stable sync IDs, core versions, portable source digests, output digests, and safe relative artifact paths in `.agent-build.json` schema v2.

The manifest-v2 identity chain allows relationship reporting to compare portable source to build and then compare a local installation only to the corresponding same-Agent build. A schema-v1 artifact may be inspected as legacy output but is not trusted for installation repair because it lacks stable identity and portable provenance.

Codex builds also copy `.codex-plugin/plugin.json` from the adapter root overlay. This follows the official OpenAI plugin package boundary: a plugin has a root manifest and can bundle Skills under `skills/`; a generated Skill may contain `agents/openai.yaml` for its own Codex interface metadata.

## Open/Closed Extension Rule

Adding a new Agent with common behavior requires only a new `platforms/<agent>/` directory containing `adapter.json` and any adapter-owned files. Existing Skills, the generic builder, and the central catalog remain unchanged. Add `skills/<skill>/agent-builds/<agent>/` only for genuine exceptions.

The `agent-builds/` directory is required on every managed Skill so the override boundary is explicit. An otherwise-empty directory may contain `.gitkeep`.

## Version Policy

All three versions follow the required [Versioning Policy](versioning-policy.md):
PATCH for compatible fixes, MINOR for compatible additions, and MAJOR for breaking
changes with migration evidence. Assess each version within its own boundary;
integer manifest schema versions follow their separate format contract.

Three versions have distinct meanings:

- `metadata.version` in `SKILL.md`: portable Skill behavior.
- `version` in `platforms/<agent>/adapter.json`: adapter rules and builder contract used by that Agent.
- `artifact_version` in the adapter manifest: installable bundle release.

Adding Agent support, moving UI metadata into an adapter override, or changing only packaging must not bump the portable Skill version. Change the adapter and/or artifact version and record it in that adapter's `CHANGELOG.md`. Bump a Skill core version only when its cross-Agent workflow, triggers, inputs, outputs, or safety behavior changes.

## Current Outputs

```text
dist/antigravity/
  .agent-build.json
  <skill>/
    SKILL.md

dist/codex/
  .codex-plugin/plugin.json
  .agent-build.json
  skills/<skill>/
    SKILL.md
    agents/openai.yaml             when the Skill supplies a Codex override

dist/workbuddy/
  .agent-build.json
  <skill>/
    SKILL.md

dist/workbuddy-ai/
  .agent-build.json
  <skill>/
    SKILL.md

dist/dsh/
  .agent-build.json
  <skill>/
    SKILL.md

dist/opencode/
  .agent-build.json
  <skill>/
    SKILL.md
```

Generated output is ignored by Git. Installation commands belong to their adapter documentation or packaging layer; portable Skill READMEs describe how to use the workflow, not how a specific Agent installs it.

After a successful build, the builder prints the machine-local `skill_sync.py relationships` refresh command. Report generation never invokes a build implicitly.

## Native And Shared Local Roots

A resolved local root declared by exactly one Builder is that Agent's **native**
root. A physical root declared by multiple Builders, such as `~/.agents/skills`,
is a **shared compatibility** root: it can hold only one Agent build variant,
because every client discovers the same `<root>/<name>/SKILL.md` path and has no
per-Agent conditional loading. Per-Agent adaptations therefore belong in each
Agent's native root; shared roots are a compatibility fallback only.

`skill_sync.py` classifies roots this way before selecting an install target.
When `repair-agent-install` runs for an Agent with no registered local install
and exactly one resolved native root, it registers `local:<agent>` and installs
to `<native-root>/<skill-name>`. If an Agent has multiple native roots or only
shared compatibility roots, the command fails closed and requires an explicit
`link-location`. Existing registrations under a shared root remain valid; to
migrate one to the native root, retarget the location with `link-location
--replace` and then run `repair-agent-install --prune-retired`:

```bash
python3 skills/sync-skills/scripts/skill_sync.py link-location my-skill-id \
  --location-id local:workbuddy --kind local --agent-id workbuddy \
  --path ~/.workbuddy/skills/my-skill --replace
python3 skills/sync-skills/scripts/skill_sync.py repair-agent-install my-skill-id \
  --agent workbuddy --prune-retired
```

Relationship reports attribute a shared-root copy before comparing it: a
registered copy belongs to its registered `agent_id`; an unregistered copy
belongs to the declaring Agent(s) whose trusted build digest matches its
content; when no build matches, all declaring Agents keep the copy so real local
modification is still reported as `agent-install-diverged`.

### Codex local roots (adapter 1.1.1)

As checked on 2026-09-08, the [official Skills documentation](https://learn.chatgpt.com/docs/build-skills) lists `$HOME/.agents/skills` as the user scope (the former `developers.openai.com/codex/skills` URL redirects there). Adapter 1.1.1 discovers this root and retains `.codex/skills` for legacy local installations. A physical root shared with another adapter retains both Agent IDs. This describes inventory configuration, not a claim that every historical client version loads the same directories.

### WorkBuddy local roots (adapter 1.1.1)

As checked on 2026-09-17, China `WorkBuddy.app` (`com.tencent.workbuddy.mac`) uses `dataFolderName` `.workbuddy`. Adapter 1.1.1 inventories `~/.workbuddy/skills` for that product and retains `~/.agents/skills` so 1.1.0 `workbuddy` installs remain valid. A physical root shared with Codex keeps both Agent IDs; do not retarget those 1.1.0 installs to `codex`. International WorkBuddy AI is a different Agent (`workbuddy-ai`) and is not claimed by this adapter. Do not attach the process-injected `WORKBUDDY_CONFIG_DIR` variable to this adapter; a custom directory must be registered with `link-location`.

### WorkBuddy AI local roots (adapter 1.0.0)

As checked on 2026-09-17, international `WorkBuddy AI.app` (`com.workbuddy.workbuddy-ai`) uses `dataFolderName` / `customUserDataDir` `.workbuddy-ai`. Adapter 1.0.0 inventories `~/.workbuddy-ai/skills` for that product. China WorkBuddy remains `workbuddy`. The two products share the environment variable name `WORKBUDDY_CONFIG_DIR` at process injection time; this adapter therefore does not read that variable. A custom directory must be registered with `link-location`.

### DeepSeek Harness local roots (adapter 1.0.0)

As checked on 2026-10-19 against the `@deepseek-ai/dsh-skill-filesystem` provider `0.2.0-rc.2` bundled in DeepSeek Harness `0.2.0-rc.2`, the Harness discovers one level of directory-bundle (`<name>/SKILL.md`) and flat Markdown (`<name>.md`) Skills from project roots `<projectRoot>/.dsh/skills` and `<projectRoot>/.agents/skills`, configured custom roots, and user roots `$DSH_HOME/skills` (default `~/.dsh/skills`) and `$DSH_AGENTS_HOME/skills` (default `~/.agents/skills`). Adapter 1.0.0 inventories directory-bundle Skills under the two default user roots for machine-local relationship reporting; project roots belong to the report's explicit project arguments. A physical root shared with Codex and WorkBuddy retains all Agent IDs. Do not attach the `DSH_HOME` or `DSH_AGENTS_HOME` variables to this adapter: `DSH_HOME` is injected into model-facing shells and `DSH_AGENTS_HOME` is an optional process-environment override, so neither is a stable inventory root. A custom directory is not auto-inventoried; add it to the report as an explicit project or external location (or with `--local-root`). Local-install registration and `repair-agent-install` accept only the adapter-declared roots. The adapter writes a plain Skill collection (`skills_path: "."`) because each Skill installs directly under a discovered user root.

### OpenCode local roots (adapter 1.0.0)

As checked on 2026-10-19 against the [OpenCode V2 Skills documentation](https://opencode.ai/v2/docs/skills) and the installed OpenCode V2 runtime on 2026-12-15, OpenCode discovers Skills globally from `~/.config/opencode/skills` (or `$XDG_CONFIG_HOME/opencode/skills` when `XDG_CONFIG_HOME` is set) plus the global compatibility roots `~/.claude/skills` and `~/.agents/skills`, and per project from `.opencode/skills`, `.claude/skills`, and `.agents/skills` searched from the current directory to the filesystem root; every source accepts a `<name>/SKILL.md` directory bundle and a flat `<name>.md` file. Adapter 1.0.0 inventories the three global roots for machine-local relationship reporting as directory bundles, which is the shape this builder emits; the native root resolves from `XDG_CONFIG_HOME` with `~/.config` as its default. Flat Markdown copies are not represented by the directory-bundle relationship inventory; nested grouping directories and project sources are not part of the default inventory and can be added through the report's explicit project or external arguments (or `--local-root`). OpenCode ranks the native global root above both compatibility roots and loads the later source when duplicate Skill IDs exist; `~/.agents/skills` is shared with Antigravity, Codex, DeepSeek Harness, and WorkBuddy and retains all of those Agent IDs, while `~/.claude/skills` is claimed by this adapter alone because it is a documented OpenCode global source and no other adapter here declares it. A directory added through the `skills` array in `opencode.json`, an HTTP skill catalog, MCP-provided or Console-shared Skills, a system configuration directory, or a config directory replaced through `OPENCODE_CONFIG_DIR` is not auto-inventoried; add it to the report as an explicit project or external location (or with `--local-root`). Local-install registration and `repair-agent-install` accept only the adapter-declared roots; prefer the native root so compatibility roots do not collide with another Agent. The adapter writes a plain Skill collection (`skills_path: "."`) because each generated Skill installs directly under a discovered global root, where OpenCode derives the Skill ID from the directory name.

### Antigravity local roots (adapter 1.0.0)

As checked on 2026-12-29 against the [Google Antigravity Skills documentation](https://antigravity.google/docs/skills) and [Customization discovery documentation](https://antigravity.google/docs/customization-discovery) alongside local Antigravity App (`2.43.1`) and Antigravity CLI (`1.6.5`), Antigravity discovers personal Skills shared across Antigravity App, CLI, and IDE one level deep under `~/.gemini/config/skills/<skill-folder>/SKILL.md`, plus the cross-tool root `~/.agents/skills/<skill-folder>/SKILL.md` at lower priority on name conflicts. Adapter 1.0.0 inventories both default personal roots for machine-local relationship reporting as directory bundles, which is the shape this builder emits; `~/.gemini/config/skills` is the single native root for automatic initialization, while `~/.agents/skills` is shared with Codex, DeepSeek Harness, OpenCode, and WorkBuddy and retains all of those Agent IDs. Workspace folders (`.agents/skills/` and legacy `.agent/skills/`, `_agents/skills/`, `_agent/skills/` up to the repository root), Antigravity CLI-only personal roots (`~/.gemini/antigravity-cli/skills/` and `~/.gemini/skills/`, which are not read by the Antigravity App and override `~/.gemini/config/skills/` in the CLI), the legacy standalone IDE root (`~/.gemini/antigravity/skills/`), plugin-bundled Skills (`~/.gemini/config/plugins/<plugin-folder>/skills/`, namespaced `<plugin>:<skill>`), manifest-referenced paths (`skills.json`), and repository `personal_customization_dir` folders are not auto-inventoried; add them through explicit relationship-report arguments (project, external, or `--local-root`). Local-install registration and `repair-agent-install` accept only the adapter-declared roots; prefer the native root `~/.gemini/config/skills` so compatibility roots do not collide with another Agent. The adapter writes a plain Skill collection (`skills_path: "."`) because each generated Skill installs directly under a discovered personal root and exposes `/<skill-name>` without plugin namespacing.

## Development Origin And Install Freshness

Manifest-v2 builds additionally record generated-file execute bits in `output_modes`, a top-level `source` object containing Git
origin evidence, and each Skill records `input_digest` over portable source,
overrides, adapter inputs, builder code and execute bits. These additive fields do not alter
portable metadata or output digests. Older manifests remain inventory-readable,
but repair requires rebuilding to obtain input evidence. A clean configured
default branch is `mainline`; this is not certification of an official release.

Repair compares current selected inputs before any snapshot or registry write,
including already-current installs. Development or unknown builds require
`--allow-development` for a test install; replacing differing files separately
requires `--discard-local-changes`. The external registry stores build-time and
installation-time origins and digests, and rollback restores prior provenance.

Relationship reports expose recorded/current input digests and mark mismatches stale. Generated-mode evidence is validated before accepting any records from an Agent build. All content and mode consumers share recursive transient-path exclusions.

New Agent snapshots include `original_modes`; snapshot creation verifies copied modes and rollback rejects mode drift before writes. Legacy snapshots without this evidence retain their previous compatibility behavior.

Build publication moves an existing artifact into a private backup before publishing the staged result. A failed publication restores that backup; if restoration also fails, both previous and new artifacts remain at the reported recovery paths.
