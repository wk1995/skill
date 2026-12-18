---
name: sync-skills
description: Use when linking, converting, synchronizing, inventorying, generating offline HTML, Markdown and JSON reports, initializing native or repairing existing Agent installs with source provenance and build freshness checks, versioning, auditing, or rolling back Skill copies across repository, project, machine-wide, or explicit external locations.
metadata:
  sync_id: "sync-skills"
  version: "0.8.0"
  urls:
    - type: repository
      value: https://github.com/wk1995/skill.git
    - type: source
      value: skills/sync-skills
  triggering:
    include:
      - The user asks to link, convert, synchronize, audit, version, compare, or roll back Skill copies.
      - The task involves local, project-level, repository-level, or external copies of the same Skill.
      - The task needs Skill provenance URLs, version history, content digests, snapshots, or difference reports.
      - The user needs to migrate legacy repository-local Skill synchronization state.
      - The user needs a machine-local relationship report across supported AI Agent Builders or needs to repair an incomplete Agent installation.
      - The user needs to retarget a registered local Agent install to another supported root, or migrate a stale Agent identity from a non-shared root.
    exclude:
      - The user is only asking to use a Skill for its domain workflow rather than manage Skill copies.
      - The task is ordinary code editing and does not involve Skill synchronization, conversion, auditing, or rollback.
      - The user wants to change a registered install's agent_id without an explicit same-path migration from a non-shared old root.
---

# Sync Skills

## Overview

Use this skill to keep equivalent Skill directories connected across this repository, project-owned locations, machine-wide Agent installations, Agent build artifacts, and explicit external paths. Treat one linked group as one logical Skill with multiple materialized copies and preserve the `portable source -> Agent build -> local install` derivation chain.

## Start Here

1. Identify the stable `metadata.sync_id`, current Skill name, and every copy that should participate in the sync group. The sync ID is immutable; the Skill name may change.
2. Inspect each copy's complete directory tree, including `SKILL.md`, scripts, references, assets, executable extensions, and any build-adapter inputs, before mutating anything.
3. Read `references/sync-model.md` when designing a new sync group, resolving a conflict, changing version policy, or performing a rollback.
4. Use `scripts/skill_sync.py` for deterministic operations whenever copying, snapshotting, status checking, or rollback is needed.
5. Keep runtime state outside the repository. The default is an XDG state directory isolated by checkout; migrate a legacy `.skill-sync/` directory before its tracked files are removed.
6. Read [references/sync-model.md](references/sync-model.md) before repairing an Agent install or interpreting relationship-report statuses.
7. For a request to synchronize all current repository Skills to this machine, follow the repository-to-machine workflow in that reference. Resolve build coverage and installation scope separately; an inventory command does not generate missing builds.

## Location Roles

Use these role names consistently:

- `repo`: the canonical copy inside this repository, usually `skills/<skill-name>`.
- `local`: a machine-wide user copy at an explicitly resolved path.
- `project`: a project-specific copy owned by another workspace.
- `external`: any other explicit path, such as a checked-out plugin, bundle, archive staging folder, or temporary migration location.

A group may contain any subset of these roles. Do not invent paths; resolve each role to an absolute path before linking.

## Common Operations

Copy legacy repository-local state to the external default without deleting the source:

```bash
python skills/sync-skills/scripts/skill_sync.py migrate-state
```

The command verifies the copied tree, preserves file modes, refuses symlinks and path overlap, stops on a differing destination, and is idempotent when the destination already matches. Keep `.skill-sync/` in place until every collaborator has migrated or backed it up and the dedicated stop-tracking change is ready to merge.

Create or update a sync group using the immutable ID declared in `SKILL.md`:

```bash
python skills/sync-skills/scripts/skill_sync.py link my-skill-id --repo skills/my-skill --local /absolute/path/to/my-skill --external /other/path/to/my-skill --skill-url https://github.com/me/my-skill --repo-url https://github.com/me/skills-repo
```

Convert one physical copy into another location and link both:

```bash
python skills/sync-skills/scripts/skill_sync.py convert my-skill-id --source-path /absolute/path/to/my-skill --source-role local --source-url https://example.com/source --target-path skills/my-skill --target-role repo --target-url https://github.com/me/skills-repo

# Migrate a legacy name-keyed registry and set its first stable ID.
python skills/sync-skills/scripts/skill_sync.py rename old-skill-name --to my-skill-id --name new-skill-name

# For an existing stable group, keep --to equal to its current ID and change only the display name.
python skills/sync-skills/scripts/skill_sync.py rename my-skill-id --to my-skill-id --name new-skill-name
```

Inspect divergence:

```bash
python skills/sync-skills/scripts/skill_sync.py status my-skill-id
```

Show recorded versions and their update times:

```bash
python skills/sync-skills/scripts/skill_sync.py versions my-skill-id
```

Synchronize linked copies after checking provenance and resolving any divergence:

```bash
python skills/sync-skills/scripts/skill_sync.py sync my-skill-id
```

Synchronize from an explicit source role:

```bash
python skills/sync-skills/scripts/skill_sync.py sync my-skill-id --source repo
```

Rollback every linked copy to a recorded snapshot:

```bash
python skills/sync-skills/scripts/skill_sync.py rollback my-skill-id --snapshot 20260720T120000Z
```

List available snapshots:

```bash
python skills/sync-skills/scripts/skill_sync.py snapshots my-skill-id
```

Compare the different places between two snapshots or a snapshot and the current copy:

```bash
python skills/sync-skills/scripts/skill_sync.py diff my-skill-id --role local --from-snapshot 20260720T120000Z --to-current
```

Generate the machine-local relationship report using every supported Builder declared by `platforms/*/adapter.json`:

```bash
python skills/sync-skills/scripts/skill_sync.py relationships
python skills/sync-skills/scripts/skill_sync.py relationships --format html
python skills/sync-skills/scripts/skill_sync.py relationships --project app-a=/projects/app-a/skills --strict
```

The default `--format all` writes JSON, Markdown, and a standalone HTML view.
Use `--format html` for the browser view alone; `--format both` retains JSON plus
Markdown. Open the returned `report_paths.html` for viewing. HTML supports local
search, an abnormal-Skill filter, and expandable provenance; it loads no remote
assets. Without JavaScript all records remain readable. The page is a snapshot:
rerun `relationships` to refresh it. Explicit format selection updates only the
selected files, so other previously generated formats may show an older snapshot.

Register another project or a local Agent installation explicitly:

```bash
python skills/sync-skills/scripts/skill_sync.py link-location my-skill-id \
  --location-id project:app-a --kind project --project-id app-a \
  --path /projects/app-a/skills/my-skill
```

A 1.1.0 China WorkBuddy install at `~/.agents/skills/<skill>` remains a valid `workbuddy` location; do not retarget it to `codex`. After the Skill already exists at the product root, optionally migrate the registered path while keeping the Agent identity. A stale same-path identity from a non-shared old root (for example an old `workbuddy` record under `~/.workbuddy-ai`) may be migrated with `--replace` after the new Agent root is validated; shared-root retags remain rejected. It preserves `derived_from`, rewrites matching repair snapshots so rollback still works, and moves a legacy `roles.local` entry only when no other Agent resolves either path. An explicit local location suppresses a legacy role only when it is the same physical path or the legacy role is shared by another Agent; distinct candidates remain ambiguous and fail closed. Skill files are not copied. Same-path duplicate location IDs in the same group are retired:

```bash
python skills/sync-skills/scripts/skill_sync.py link-location my-skill-id \
  --location-id local:workbuddy --kind local --agent-id workbuddy \
  --path ~/.workbuddy/skills/my-skill --replace
python skills/sync-skills/scripts/skill_sync.py repair-agent-install my-skill-id \
  --agent workbuddy
```

Local roots are classified before installation: a root declared by one Builder is that Agent's native root, while a root shared by several Builders (such as `~/.agents/skills`) is a compatibility fallback because one physical directory can hold only one Agent build variant. `repair-agent-install` initializes an unregistered install into the Agent's unique resolved native root; multiple native roots or shared-only roots fail closed and require an explicit `link-location` first. Existing shared-root registrations remain valid; migrate one with `link-location --replace` to the native path followed by `repair-agent-install --prune-retired`.

Remove a named registry location without touching its files:

```bash
python skills/sync-skills/scripts/skill_sync.py unlink-location my-skill-id \
  --location-id project:app-a
```

When a local location starts managing another path, the abandoned install is recorded as a retired path instead of being left behind silently. This is the normal outcome of a Skill directory rename plus a retargeted location, where the old directory would otherwise stay discoverable under the previous name:

```bash
python skills/sync-skills/scripts/skill_sync.py link-location my-skill-id \
  --location-id local:workbuddy --kind local --agent-id workbuddy \
  --path ~/.workbuddy/skills/renamed-skill --replace --prune-retired
```

`link-location` and `repair-agent-install` report `retired_paths` and `orphaned_installs`; `status` reports the same and is not clean while an orphaned install exists. Without `--prune-retired` nothing is deleted. With it, each orphan is snapshotted under `snapshots/<sync-id>/` and removed only when its `SKILL.md` carries this group's `metadata.sync_id`; a copy for another identity, a symlink, or a path without `SKILL.md` stops the prune. Re-registering a retired path forgets the record instead of deleting the directory. `relationships` also lists orphans and `--strict` treats them as non-clean.

Repair a registered Agent installation, or initialize an unregistered one into the Agent's unique native root, from a trusted manifest-v2 build. Diverged local content is preserved unless replacement is explicitly authorized; authorized replacement is still snapshotted first:

```bash
python scripts/agent_build.py codex --force
python skills/sync-skills/scripts/skill_sync.py repair-agent-install my-skill-id \
  --agent codex --discard-local-changes
```

## Sync Rules

- Always snapshot all existing linked copies before overwriting any target.
- Treat `SKILL.md` as required. A path without `SKILL.md` is not a valid source copy.
- Refuse to link two roles that resolve to the same filesystem location, or one role nested inside another, including case-only path aliases on case-insensitive filesystems. A symlinked or case-aliased local directory pointing at the repository copy is already identical to its target, so register only real copies; linking it as a separate role would make a later sync copy the directory onto itself and destroy it.
- Preserve each Skill as a directory tree. Copy `SKILL.md`, `agent-builds/`, `scripts/`, `references/`, `assets/`, `extensions.yaml`, `src/`, and `tests/` when present. Platform-specific materialized files belong in build artifacts, not the portable source tree.
- Discover supported AI Agent Builders from adapter manifests, never from a fixed Agent list or from whichever `dist/` directories happen to exist. Resolve local inventory roots from each adapter, plus explicit overrides.
- Compare a portable source to its manifest-v2 Agent build, then compare a local installation only to the build for the same Agent. Different Agents may legitimately have different output digests.
- Classify local roots per Agent: a root declared by one Builder is native; a root shared by several Builders is a compatibility fallback. Prefer the unique resolved native root for new installs, keep existing shared-root registrations valid, and require `link-location` when multiple native roots or only shared roots exist.
- Treat an Agent installation without `metadata.sync_id` as registered but incomplete only when the registry already identifies the path. Snapshot and reinstall the complete build; do not declare a hand-edited frontmatter field to be a repair.
- Reject repair or Agent snapshot rollback when the current installation declares a different non-empty sync ID, even when discarding local changes is authorized. All role registration and overwrite commands must check paths against every registered role and location before mutation.
- Treat missing adapter root information as a blocking error for installation protection; a read-only inventory may continue with diagnostics for other valid adapters.
- Attest generated execute bits in manifest-v2 `output_modes` and validate them before trusting a build. Compare installed file execute bits as well as manifest-v2 content digests. Permission-only differences need the same snapshot, authorized replacement, verification, and idempotency as content differences.
- Refuse ordinary portable repo sync into a registered or adapter-discovered Agent install directory. Use the Agent build/install flow instead.
- Rebuild from the selected current source before Agent installation. Repair checks the portable digest and a fingerprint of source, overrides, adapter files, builder code and execute bits before snapshots or registry writes, including `already-current`. Legacy builds without an input fingerprint must be rebuilt.
- Feature-branch, dirty, detached and unknown-origin builds require `repair-agent-install --allow-development` for an explicitly requested test installation; this flag does not authorize replacing local changes. Keep normal installs on clean default-branch builds. Record build and verified-source SHA, branch, default branch, URL, dirty state, channel and content digests in external registry provenance, never in portable Skill files. Preserve or restore that provenance on same-path registration and rollback.
- Do not bump a development version for each edit or treat a branch-only version as a published release. Keep pending changes under `[Unreleased]` and select the release version once when finalizing. Never renumber a published release.
- `link-location` refuses to change an existing location ID or to register a second same-path location ID unless `--replace` is explicit. Replacement revalidates the requested Agent root, rewrites same-Agent paths, and permits a same-path Agent identity migration only when the old path is not in a shared old Agent root. It retires duplicate same-path location IDs in the same group, preserves `derived_from`, and rewrites matching Agent-install snapshots so rollback still works. It moves a legacy `roles.local` entry only when no other Agent resolves the old or new path. An explicit local location suppresses a legacy role only when it is the same physical path or the legacy role is shared by another Agent; distinct candidates remain ambiguous and fail closed. It does not modify Skill files or change `kind`, `project_id`, or `source_id`. Do not retarget a 1.1.0 `workbuddy` install under `~/.agents/skills` to `codex`; keep shared-root registrations separate. After a path or identity change, repair with `--agent` matching the registered identity. A failed snapshot rewrite restores every manifest it changed, and retries that restore when the first attempt fails.
- Exclude transient directories and files such as `.git`, `node_modules`, `dist`, `.DS_Store`, `__pycache__`, and Python bytecode.
- Exclude `pr-review-loop.yml` beside a project or installed `pr-review-loop` Skill from copy, snapshot, digest, comparison, and relationship reporting; preserve an existing target policy during synchronization, Agent repair, and rollback. `upgrade-machine-policy` is the only command that reads those installed files: when every regular legacy copy has identical bytes and `$XDG_STATE_HOME/skill/pr-review-loop.yml` (or `$HOME/.local/state/skill/pr-review-loop.yml`) is absent, copy one legacy file there and leave the originals in place. Do not overwrite an existing shared file or merge differing legacy files.
- A higher `metadata.version` does not prove release status or newer content. On the configured default branch, differing versions and digests require an explicit `--source` after inspecting provenance and differences. Never choose an unresolved source by modification time.
- When the repository is on any other branch, do not synchronize only because versions differ unless the user explicitly requests synchronization or the branch work requires updating the target copy.
- If versions are equal but digests differ, use normal conflict handling and require an explicit source unless only one linked role changed since the previous snapshot.
- If two or more copies changed since the previous snapshot and no source was specified, stop and report the conflict instead of choosing silently.
- Keep the immutable sync-group identity in `metadata.sync_id` and the logical Skill version in `metadata.version` in `SKILL.md`. New Skills must define a stable sync ID that does not change with `metadata.name`; `rename --to` is reserved for migrating legacy name-keyed registry entries and cannot change an existing stable ID.
- Use this Skill's own sync ID as `sync-skills` and its version as `0.8.0`.
- Store registry and snapshot runtime state outside the repository. By default, use `$XDG_STATE_HOME/sync-skills/<checkout-id>/`, or `$HOME/.local/state/sync-skills/<checkout-id>/` when `XDG_STATE_HOME` is unset. Treat repository-local `.skill-sync/` as legacy migration input only.
- Legacy registries keyed by a Skill name remain readable; run `rename <old-reference> --to <sync-id> --name <new-name>` to migrate the group and its snapshots before linking a renamed Skill.
- Record Skill addresses in the registry: `skill_urls` for canonical repository/documentation/registry/source URLs, and `role_urls` for role-specific remote/source URLs.
- If a role URL is not provided, infer it from `git remote get-url origin` when available.
- Record audit times in the registry: group `created_at`, group `updated_at`, per-role `content_updated_at`, per-version `created_at` and `updated_at`, and operation records such as `last_sync`, `last_convert`, and `last_rollback`.
- When a creation/update time is missing, infer it from Git commit history for the Skill path. If Git has no usable record, fall back to file modification time, then current UTC time.
- Record changed file summaries in `last_sync.differences_by_role`; use `diff` when line-level text differences are needed.
- Use `versions` to inspect version history and `diff` to inspect the exact files that differ between snapshots, current copies, or explicit paths.
- Do not overwrite executable extensions from an untrusted remote or external source until the user has approved the source, version, digest, entrypoints, and permissions.
- When bumping `metadata.version`, update the Skill's `CHANGELOG.md` with the new version, the date, and a change summary. This is a project requirement (see AGENTS.md).

## Conversion Pattern

To convert a local, project, external, or repo copy into another location:

1. Validate the source has `SKILL.md` and a valid `name`.
2. Run `convert` with explicit source and target paths.
3. Refuse the conversion if either path is nested inside the other; clearing a parent target would otherwise delete a nested source before copying begins.
4. Run `status` and confirm all roles report the same digest.
5. Preserve or set `metadata.version` according to the source of truth chosen for the group.

## Output Shape

For sync work, report:

- group name and linked roles;
- canonical Skill URLs and role URLs;
- source role and source version;
- targets updated or skipped;
- group creation time;
- snapshot id created before mutation;
- per-version creation/update time;
- content update time, operation time, and available diff command;
- conflicts, trust concerns, or invalid paths;
- rollback command for the created snapshot.

For relationship inventory, write `skill-relationships.json`, `skill-relationships.md`, and `skill-relationships.html` only under the external state directory (or another validated repository-external output directory). Show dynamic Builder columns, complete absolute paths, related projects, unlinked local Skills, build/install derivation, all applicable statuses, and `report_status: stale` when a completed mutation could not refresh the previous report. HTML must escape inventory data as text, retain every same-Agent installation even when its build is missing, and use the same protected, private, transactional report writer. Completed mutations refresh all three default outputs; report-only retries do the same.

Report and lock writes must remain outside Skill inputs. Repeated local roots are deduplicated by filesystem identity. Conflicting external/project identities and duplicate sync IDs within a related project are reported without associating those copies. An installation without a trusted same-Agent build is `agent-build-missing`, never `synced`.

Inventory explicit local locations even when they are below the automatically scanned root's direct children. Apply the same identity and Agent ownership checks, and deduplicate them against automatically discovered copies.

## Exit Codes And Recovery

`link`, `link-location`, `unlink-location`, `convert`, `sync`, `rollback`, `rename`, and `repair-agent-install` return exit code **2** when the mutation succeeded but report refresh failed (`report_status: stale`). Run only the returned `report_retry_command`; do not repeat the mutation just because a shell reports nonzero. Exit code 0 means the command and refresh completed.

For the read-only `relationships --strict` command, exit code **2** instead means the freshly generated report contains findings or unlinked copies. Healthy `project-only` Skills pass, as do `synced` Skills. Without `--strict`, findings are reported in JSON without a nonzero exit code. Validation or execution errors fail separately with an error message.

Use `rollback <sync-id> --snapshot <repair-snapshot-id> --roles local` to restore an Agent repair snapshot, including installations registered only as locations. Only that installation is restored. A repeated rollback of identical content creates no new snapshot. If installation recovery fails, keep the reported staging directory and snapshot path for recovery.

The portable [contract validator](scripts/validate_skill_relationship_report.py) is the authoritative executable report contract and runs with Python's standard library. The [JSON Schema](references/skill-relationships.schema.json) is an informative interoperability document; runtime validation reads its shared status vocabulary but does not execute Draft 2020-12 constraints. The validator and schema ship inside the Skill so installed builds can generate reports independently of the repository CLI.
