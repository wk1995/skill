# Sync Skills

Language: **English** | [中文](README.zh-CN.md)

`sync-skills` manages equivalent copies of one Agent Skill across this repository, other projects, machine-wide Agent installations, generated Agent builds, and explicit external locations. It records stable identity, provenance, versions, digests, snapshots, and audit times; compares or synchronizes copies; reports Builder relationships in offline HTML, Markdown and JSON; and initializes native or repairs registered Agent installations from current builds with source provenance and explicit development-install intent.

## How To Use It

Run the bundled CLI from the skill-management repository:

```bash
python3 skills/sync-skills/scripts/skill_sync.py --help
```

Identify the Skill by the immutable `metadata.sync_id` in `SKILL.md`, not by its directory or display name. A managed group can contain these location roles:

| Role | Meaning |
| --- | --- |
| `repo` | Portable source in this Skill repository, usually `skills/<skill-name>` |
| `local` | A machine-wide user or Agent installation at an explicit path |
| `project` | A copy owned by another project workspace |
| `external` | Another explicit copy, such as a plugin checkout or staging directory |

Use absolute paths for locations outside this repository. Do not register a symlink, the same physical directory twice, or paths nested inside one another.

### Create or extend a sync group

Register the portable repository copy and any equivalent physical copies:

```bash
python3 skills/sync-skills/scripts/skill_sync.py link my-skill-id \
  --name my-skill \
  --repo skills/my-skill \
  --local /absolute/path/to/my-skill \
  --skill-url https://github.com/example/my-skill \
  --repo-url https://github.com/example/skills
```

Use `link --project /absolute/path/to/my-skill` or `link --external /absolute/path/to/my-skill` with the group ID to add portable copies that should participate in ordinary role-based synchronization.

Use `link-location` to register additional named project or external locations for relationship inventory, or local Agent installations for inventory and repair:

```bash
python3 skills/sync-skills/scripts/skill_sync.py link-location my-skill-id \
  --location-id project:app-a \
  --kind project \
  --project-id app-a \
  --path /projects/app-a/skills/my-skill
```

`link` and `link-location` register relationships; they do not make divergent copies equal. Use `status` to inspect roles registered by `link` or `convert` before selecting a synchronization source. Use `relationships` to inspect named locations registered by `link-location`: they are not included in ordinary `status`, `versions`, `sync`, role snapshots, current-role `diff`, or role rollback. Agent repair snapshots have their own local-install rollback path, described below.

A 1.1.0 China WorkBuddy install at `~/.agents/skills/<skill>` remains a valid `workbuddy` location. Do not retarget it to `codex`. After the Skill already exists at `~/.workbuddy/skills/<skill>`, optionally migrate the registered path with `--replace` while keeping `agent_id` as `workbuddy`. A stale same-path identity from a non-shared old root, such as an old `workbuddy` record under `~/.workbuddy-ai`, may also be migrated after the new Agent root is validated; shared-root retags remain rejected. Keep the other Agent on its own registration; the same path cannot gain a second location ID for a different Agent. A matching legacy `roles.local` entry moves only when no other Agent resolves the old or new path, so a shared `~/.agents/skills` role stays in place. An explicit local location suppresses a legacy role only when it is the same physical path or the legacy role is shared by another Agent; distinct candidates remain ambiguous. Skill files and `kind`/`project_id`/`source_id` stay unchanged. Registering a second location ID for the same group and filesystem path now requires `--replace`, which retires the earlier ID. Matching Agent-install snapshots are rewritten so rollback still works:

```bash
python3 skills/sync-skills/scripts/skill_sync.py link-location my-skill-id \
  --location-id local:workbuddy \
  --kind local \
  --agent-id workbuddy \
  --path ~/.workbuddy/skills/my-skill \
  --replace
python3 skills/sync-skills/scripts/skill_sync.py repair-agent-install my-skill-id \
  --agent workbuddy
```

Local roots are classified before installation. A root declared by one Builder is that Agent's native root; a root shared by several Builders, such as `~/.agents/skills`, is a compatibility fallback because one physical directory can hold only one Agent build variant. When `repair-agent-install` finds no registered local install for the Agent and exactly one resolved native root exists, it registers `local:<agent>` and installs to `<native-root>/<skill-name>`. Multiple native roots or shared-only roots fail closed until `link-location` selects a path. Existing shared-root registrations remain valid; migrate one to the native root with `link-location --replace` followed by `repair-agent-install --prune-retired`.

Use `unlink-location` to remove a named location from the registry when it blocks a new registration. This changes registry metadata only; it does not delete or modify the location's files:

```bash
python3 skills/sync-skills/scripts/skill_sync.py unlink-location my-skill-id \
  --location-id project:app-a
```

### Convert an existing copy

Use `convert` to materialize a validated source at a new location and register both locations:

```bash
python3 skills/sync-skills/scripts/skill_sync.py convert my-skill-id \
  --source-path /absolute/path/to/my-skill \
  --source-role local \
  --target-path skills/my-skill \
  --target-role repo
```

The source must contain a valid `SKILL.md`. The target may be absent, an empty directory, or an existing Skill; an existing target Skill is snapshotted before replacement. Verify the physical source and target paths before running the command: `convert` resolves symbolic links and can overwrite the directory a target link points to. It rejects overlapping source/target paths and paths that conflict with other registered locations. Follow the inspection and trust rules in [SKILL.md](SKILL.md) before copying.

### Inspect status, history, and differences

```bash
python3 skills/sync-skills/scripts/skill_sync.py status my-skill-id
python3 skills/sync-skills/scripts/skill_sync.py versions my-skill-id
python3 skills/sync-skills/scripts/skill_sync.py snapshots my-skill-id
python3 skills/sync-skills/scripts/skill_sync.py diff my-skill-id \
  --role local \
  --from-snapshot 20260720T120000Z \
  --to-current
```

- `status` shows registered roles, versions, digests, and divergence. A clean result covers only those roles; use `relationships` for named locations.
- `status.registered_agent_installs` exposes registered Agent location metadata and saved provenance; `clean` still describes only the role copies.
- `status.retired_installs` and `status.orphaned_installs` list install paths this group stopped managing, and `clean` is false while an abandoned copy still exists on disk. A retargeted `link-location` records the previous path instead of leaving a second discoverable copy behind; `--prune-retired` snapshots and deletes it only when its `SKILL.md` carries this group's `metadata.sync_id`.
- `versions` shows observed versions and their creation/update times.
- `snapshots` lists recovery points created before mutations.
- `diff` compares snapshots, current roles, or explicit paths and reports added, removed, modified text, and modified binary files.

### Synchronize and roll back

Prefer an explicit source when copies differ:

```bash
python3 skills/sync-skills/scripts/skill_sync.py sync my-skill-id --source repo
```

Every existing role copy is snapshotted before `sync` overwrites a role. Named locations registered only by `link-location` are not synchronized or included in these snapshots. If more than one copy changed and no source is specified, synchronization stops and reports the conflict. Version numbers alone do not establish release status or freshness. On the configured default branch, differing versions and content require an explicit `--source` after reviewing provenance and differences. Unresolved divergence never falls back to modification time.

The `pr-review-loop.yml` beside a project or installed Skill stays at that location. It is excluded from sync copies, snapshots, digests, and relationship reports; a target's own policy is preserved during sync, Agent repair, and rollback. To move identical legacy machine policies into the one file shared by every Agent, run:

```bash
python3 skills/sync-skills/scripts/skill_sync.py upgrade-machine-policy
```

The command writes `$XDG_STATE_HOME/skill/pr-review-loop.yml`, or `$HOME/.local/state/skill/pr-review-loop.yml` when unset. It does nothing when that file exists, and it stops without writing when legacy files differ.

Restore all existing registered roles, or only the selected roles, from a role snapshot:

```bash
python3 skills/sync-skills/scripts/skill_sync.py rollback my-skill-id \
  --snapshot 20260720T120000Z

python3 skills/sync-skills/scripts/skill_sync.py rollback my-skill-id \
  --snapshot 20260720T120000Z \
  --roles local project
```

Rollback keeps the selected snapshot and creates a new pre-rollback snapshot before replacing current content.

### Rename without changing identity

Migrate a legacy name-keyed registry by assigning its first stable sync ID:

```bash
python3 skills/sync-skills/scripts/skill_sync.py rename old-skill-name \
  --to my-skill-id \
  --name new-skill-name
```

For a group that already has a stable ID, `--to` must equal that current ID. Use `--name` to change only the display/trigger name; an existing stable sync ID cannot be replaced.

### Inventory Builder relationships

Generate the machine-local HTML, JSON, and Markdown reports:

```bash
python3 skills/sync-skills/scripts/skill_sync.py relationships
python3 skills/sync-skills/scripts/skill_sync.py relationships --format html
python3 skills/sync-skills/scripts/skill_sync.py relationships \
  --project app-a=/projects/app-a/skills \
  --strict
```

Supported Builders come from `platforms/*/adapter.json`; the report is not limited to a hard-coded Agent list. It follows the derivation chain `portable source -> same-Agent manifest-v2 build -> local install`, includes explicitly registered projects and nested local locations, deduplicates physical paths, and reports missing builds, incomplete identities, divergence, and conflicts.

Reports default to the checkout-specific external state directory. If `--output-dir` is supplied, it must remain outside the repository and every Skill input tree. `--strict` returns exit code 2 when the new report contains findings or unlinked copies; healthy `synced` and `project-only` entries pass.

The default `--format all` produces three files. Open `report_paths.html` from the
command result to view the offline dashboard: summary counts, dynamic Builder
columns, search by name/status/path, an abnormal-Skill filter, expandable build
and installation details, and all warnings. Search filters only the Skill table;
warnings remain visible. Every same-Agent install is shown even if its build is
missing. No remote resources are loaded; without JavaScript all records remain
readable, with search/filter controls inactive.

Use `--format html`, `--format json`, or `--format markdown` for one format.
`--format both` still means JSON + Markdown. Only selected files are refreshed;
previously generated formats may remain older. Run the default command to refresh
all three together. Successful mutations also refresh all three default reports.
The HTML view is a snapshot, not a live monitor. All outputs share the same private
permissions, path protection, and rollback on replacement failure.

### Synchronize all repository Skills to this machine

Ask: "Synchronize all current repository Skills to my local Agent installations,
and resolve incomplete build coverage." The workflow inventories current sources
and declared Builders, builds missing or stale outputs for all supported Builders
unless you limit the Agent scope, and installs only into the selected local targets.
An inventory command alone does not build anything; building all adapters does
not install into every discovered root.

Completion reports distinguish build coverage, selected installation results, and
machine-wide warnings. Zero version or content drift does not mean missing builds
or identities have been resolved. Old machine paths need verified registration
correction; removed or split Skills need a retirement decision with backup, not
automatic restoration or reassignment of their identity. Other local Skills keep
their metadata warnings until their own sources can be repaired. See the
[repository-to-machine workflow](references/sync-model.md#repository-to-machine-synchronization)
for the detailed procedure and recovery boundaries.

### Repair a registered Agent installation

Build the current adapter output, then repair the registered installation from its trusted manifest-v2 build:

```bash
python3 scripts/agent_build.py codex --force
python3 skills/sync-skills/scripts/skill_sync.py repair-agent-install my-skill-id \
  --agent codex
```

Repair preserves a divergent installation by default. Add `--discard-local-changes` only when replacing it is intended; the current install is still snapshotted first. Repair checks Skill identity, content, and executable file modes, refuses a different non-empty sync ID, and is idempotent when the trusted build is already installed. Use ordinary `sync` only for portable copies, never to copy portable source directly into an Agent installation.

Before repair, rebuild from the selected source. Current portable content, Agent overrides, adapter inputs, builder code and executable bits must match the build fingerprint, even when the installed files already match. Older manifest-v2 builds without this fingerprint remain readable for inventory but must be rebuilt before installation.

For an explicitly requested test install from a feature branch, dirty/detached checkout or unknown origin, add `--allow-development`. This is separate from `--discard-local-changes`, which authorizes replacing differing local files. Normal installs use clean default-branch builds. The external registry stores each installation's `provenance`: build and verified-source commit/branch/URL, dirty state, fingerprints and `test_install`. No development metadata is added to portable Skill files. Keep development edits under `[Unreleased]` and determine one release version when finalizing.

Legacy manifests missing input or mode evidence are marked `rebuild_required` and stale in strict reports. The report compares recorded and current input fingerprints and marks stale builds even when portable bytes are unchanged. Generated file execute bits are recorded in `output_modes`; artifacts with changed execute bits are rejected before installation. New Agent snapshots record `original_modes`, which rollback verifies before any restore; legacy snapshots remain readable.

### Migrate legacy repository state

Runtime registry, snapshots, reports, and locks belong outside the repository in a checkout-specific XDG state directory. Copy and verify legacy `.skill-sync/` state without deleting the source:

```bash
python3 skills/sync-skills/scripts/skill_sync.py migrate-state
```

The migration preserves file modes, rejects unsafe paths and differing destinations, and succeeds without changes when rerun against an identical destination. Keep `.skill-sync/` until every collaborator has migrated or backed it up and its removal is handled in a dedicated change.

See [SKILL.md](SKILL.md) for the complete operational and trust rules and [the sync model](references/sync-model.md) for identity, conflict, snapshot, version, and Agent-build policies.

## When It Triggers

Use this Skill when the request:

- links, converts, synchronizes, compares, audits, or rolls back Skill copies;
- involves repository, project, machine-wide, Agent-build, or explicit external copies of the same Skill;
- needs stable identity, provenance URLs, version history, digests, snapshots, audit times, or file differences;
- inventories local Skills, supported Builders, generated builds, Agent installations, or related projects;
- initializes an Agent installation in its unique native root or repairs an incomplete or diverged registered Agent installation;
- retargets a registered local Agent install to another supported root, or migrates a stale identity from a non-shared old root; or
- migrates legacy repository-local Skill synchronization state.

## When It Does Not Trigger

Do not use this Skill when the request:

- only uses a Skill for its domain workflow and does not manage its copies or installation;
- creates or updates the behavior of one Skill without any copy-management work; or
- is ordinary application or repository work unrelated to Skill synchronization, conversion, inventory, repair, or rollback; or
- changes a registered install's Agent identity without an explicit same-path migration from a non-shared old root.

## Exit Codes And Recovery

`link`, `link-location`, `unlink-location`, `convert`, `sync`, `rollback`, `rename`, and `repair-agent-install` return exit code **2** when the mutation succeeded but report refresh failed (`report_status: stale`). Run only the returned `report_retry_command`; do not repeat the mutation. Exit code 0 means both the requested operation and report refresh completed.

For read-only `relationships --strict`, exit code **2** instead means the newly generated report contains findings or unlinked copies. Without `--strict`, those findings remain in the report without changing the command's exit status.

For a repair snapshot, use `rollback <sync-id> --snapshot <snapshot-id> --roles local`. If installation recovery fails, keep the reported staging directory and snapshot path. The portable [relationship-report validator](scripts/validate_skill_relationship_report.py) is the authoritative executable report contract; the [JSON Schema](references/skill-relationships.schema.json) is an informative interoperability document. Runtime validation reads the shared status vocabulary but does not execute the Draft 2020-12 constraints.
