# Sync Model

## Stable Identity

Every managed Skill must declare an immutable `metadata.sync_id` in `SKILL.md`. It is the primary key for synchronization and must not change when `metadata.name`, the directory name, or the trigger wording changes. Use lowercase letters, digits, and hyphens. The Skill `name` remains the Agent-facing display and trigger name, not the synchronization key.

The registry stores groups by sync ID and keeps the current Skill name plus old names in `aliases`. New `link` and `convert` operations must use the declared sync ID. Runtime state belongs outside the repository in an XDG state directory isolated per checkout. Use `rename` to migrate a legacy name or change a Skill name while preserving the group, version history, and snapshots:

```bash
python skills/sync-skills/scripts/skill_sync.py rename old-skill-name --to stable-skill-id --name new-skill-name
```

Legacy registries keyed by Skill name remain readable. A migration should be explicit so old snapshots and local links are not silently split into a second group. Once a group has a `sync_id`, `rename --to` must keep that same value; use `--name` for display/trigger-name changes.

## Logical Group

A sync group maps one logical Skill to one or more physical copies. By default, the registry lives at `$XDG_STATE_HOME/sync-skills/<checkout-id>/registry.json`, falling back to `$HOME/.local/state/sync-skills/<checkout-id>/registry.json`; the checkout ID combines a readable directory name with a hash of its resolved path. The registry stores stable sync IDs, current Skill names, aliases, roles, absolute paths, canonical URLs, role-specific URLs, last known digests, versions, content update times, operation update times, and snapshot history. Snapshot directories use the stable sync ID.

Repository-local `.skill-sync/` data is legacy state. Migrate it with `skill_sync.py migrate-state`, which copies and verifies the complete tree without deleting the source. A matching destination makes the command succeed idempotently; a different existing destination, symlink, special file, or overlapping source/target path fails before the source is changed. Stop tracking the legacy directory only in a dedicated change after every collaborator has migrated or backed it up.

Use stable role names:

- `repo`: copy inside the current skill-management repository.
- `local`: machine-wide user copy at an explicitly resolved path.
- `project`: another workspace's project-level copy.
- `external`: arbitrary copy outside the previous categories.

Additional role names are allowed only when the user explicitly needs more than one location of the same category, such as `external-docs` or `project-client-a`.

New multi-location records use stable Location IDs such as `repo:current`, `local:codex`, and `project:app-a`. Related projects are registered one at a time; never register a parent directory for implicit project discovery. Legacy `roles` remain readable and are converted to an in-memory location view during reporting.

## Relationship And Agent Build Policy

Supported AI Agent Builders are the valid manifests under `platforms/*/adapter.json`. Each adapter declares one or more local Skill root resolvers. The relationship report scans their resolved union, the current project's portable Skills, and only explicitly registered related-project roots.

Use this comparison chain:

```text
portable source -> manifest-v2 Agent build -> same-Agent local install
```

An Agent build manifest records `sync_id`, core version, portable digest, adapter and artifact versions, output digest, and safe output path. Do not compare Codex and WorkBuddy output digests: their overlays intentionally differ. A local copy under a shared root is attributed before comparison: a registered copy belongs to its registered `agent_id`; an unregistered copy belongs to the declaring Agent(s) whose trusted build digest matches its content; when no build matches, all declaring Agents are kept so the modification is still reported as `agent-install-diverged`.

If a registered Agent install lacks `metadata.sync_id`, keep it visible as `registered-incomplete` and `missing-sync-id`. A trustworthy repair requires a matching same-Agent manifest-v2 build, a verified snapshot, staged installation, post-install identity/digest verification, registry provenance update, and report refresh. Preserve a divergent local copy unless the user explicitly authorizes replacement. A second repair of the same current build must not create another snapshot or change content.

Ordinary `sync --source repo` must stop before its first mutation when a target is an Agent installation. Portable sources are not installable Agent outputs.

`link-location` refuses to change an existing location ID or to register a second same-path location ID unless `--replace` is explicit. Replacement revalidates the requested Agent root, rewrites same-Agent paths, and permits a same-path identity migration only from a non-shared old Agent root. Shared-root retags remain rejected. It retires duplicate same-path location IDs in the same group, preserves `derived_from`, and rewrites matching Agent-install snapshots so rollback still works. It moves a legacy `roles.local` entry only when no other Agent resolves the old or new path. An Agent with an explicit local location is not also selected from `roles.local` unless that legacy path is a distinct unresolved candidate; distinct candidates fail closed as ambiguous. It does not modify Skill files or change `kind`, `project_id`, or `source_id`. Keep shared-root Agents on separate registrations. After a path or identity change, repair with `--agent` matching the registered identity. A 1.1.0 China WorkBuddy install under `~/.agents/skills` remains `workbuddy`; do not retarget it to `codex`. An international WorkBuddy AI path must use `workbuddy-ai`. A failed snapshot rewrite restores the manifests it changed and retries that restore when the first attempt fails.

Use `unlink-location` to explicitly remove a named location record when a stale project, local, or external registration blocks a new same-path registration. The command changes registry metadata only and never deletes the referenced files.

Role registration and overwrite commands check their paths against all registry roles and locations, including other groups. An incomplete adapter discovery blocks installation-protection decisions; read-only inventory can still report the adapter error and continue with valid Builders. Explicitly registered local locations are inventoried even below direct-child scan depth, with the same identity checks and physical-path deduplication.

Install equivalence includes file execute bits, checked separately from the unchanged manifest-v2 content digest. A permission mismatch is `agent-install-diverged` and requires authorized snapshot/replacement. Repair and rollback verify staged and installed execute bits; Agent snapshot rollback also checks the current target's non-empty sync ID before modifying it.

Local roots declared by one Builder are native to that Agent; a physical root declared by multiple Builders is a shared compatibility root that can hold only one Agent build variant. Prefer an Agent's unique resolved native root for new installs: `repair-agent-install` initializes an unregistered install there and fails closed when multiple native roots or only shared roots exist, requiring explicit `link-location`. Existing shared-root registrations stay valid; migrate them with `link-location --replace` to the native path followed by `repair-agent-install --prune-retired`.

## Repository-To-Machine Synchronization

For a request to synchronize all current repository Skills to this machine:

1. Run `relationships` to identify current portable sources, supported Builders,
   trusted builds, registered installs, and diagnostics. Select current repository
   Skills by their declared sync IDs; an old registry entry whose source is gone
   is not an additional current Skill.
2. Resolve installation targets from existing registrations, adapter roots, and
   the user's requested Agents. Building an adapter does not authorize installing
   into every discovered root. If Agents share a physical root, retain explicit
   same-Agent ownership rather than installing different outputs onto one path.
3. Check build coverage across the declared adapters. For an unrestricted request,
   generate missing or stale builds for all supported Builders using the repository
   builder (`python3 scripts/agent_build.py --list`, then
   `python3 scripts/agent_build.py <adapter-id> --force` for each affected adapter).
   Build all current Skills together; a sequence of `--skill` builds into one
   output can replace earlier coverage. Honor a request limited to one Agent and
   explain remaining coverage outside that scope. Read-only inventory never
   builds implicitly. If the builder is unavailable in an installed copy, locate
   the trusted source checkout or report the missing prerequisite.
4. Register selected sources with `link --repo` and non-default or ambiguous installations with
   `link-location --kind local --agent-id <adapter-id>`, then use
   `repair-agent-install` for each selected pair. Inspect differences and honor
   the user's source/replacement authorization before using
   `--discard-local-changes`; every existing replacement still needs its snapshot.
   Repeat repairs to verify `already-current` without another snapshot.
5. Refresh `relationships` after building and installing. Report current-project
   build coverage, selected-install results, and outstanding diagnostics separately.
   Zero version/content drift does not establish completeness when builds, copies,
   or identities are missing. A nonzero machine-wide strict result can remain
   after the requested project installs are current; identify the exact warnings.

Investigate diagnostics by their full message and path before attempting repair:

- For a missing legacy local path, verify whether it belongs to a previous
  machine and whether a current registered install already supersedes it. Back up
  the external registry before an authorized registration correction; preserve
  version history and snapshots. Do not create directories at obsolete paths just
  to satisfy the report, or drop a temporarily unavailable intended copy.
- For an installation whose portable source was removed, inspect repository
  history for a rename, split, or retirement. A replacement with a different sync
  ID is a separate Skill. Do not invent a build, add identity fields by hand, or
  revive removed source automatically. Retire the old install only within the
  user's authorization, retaining a verified external backup and its registry
  history for recovery; otherwise keep the finding visible.
- For other local Skills outside the selected repository, preserve their content
  and report the actual metadata problem. A warning labeled `missing-sync-id` may
  carry a message about an invalid or missing version. Do not assign invented
  identities/versions or suppress these findings to obtain a zero warning count.

## Build Freshness And Test Installs

New manifest-v2 builds add a top-level `source` record (Git URL, commit, branch,
default branch, dirty state and channel) and per-Skill `input_digest` plus generated-file `output_modes`. This
fingerprint includes portable files, Agent overrides, adapter files, builder code and execute
bits. Source metadata stays in the build manifest and external registry, outside
portable Skill inputs. `mainline` means a clean configured default-branch checkout;
it does not certify an official release. Missing Git or unavailable default-branch
metadata never proves mainline provenance.

Legacy manifests without input or mode evidence set `rebuild_required` and remain inventory-readable while failing strict freshness checks. The relationship report exposes optional `input_digest` and `current_input_digest` evidence and marks mismatches `agent-build-stale`, including in strict mode. Malformed input evidence or artifact execute bits differing from `output_modes` invalidate the Agent build before any partial records can be consumed. Recursive `.git`, `.DS_Store`, cache and distribution paths share one exclusion rule across copy, digest, fingerprint and mode checks.

Repair verifies generated modes and current portable and input digests before every mutation,
including an already-current registry update. Legacy builds without input or mode evidence remain readable for
inventory but must be rebuilt before repair. A stale build cannot be authorized
by `--discard-local-changes` or `--allow-development`. Switching branches requires
checking the selected current source and rebuilding when inputs differ.

Development, dirty, detached or unknown-origin installs require explicit
`--allow-development` test intent. Replacement still separately requires
`--discard-local-changes`. Registry location `provenance` records both build-time
and verified installation-time origins, fingerprints, and `test_install`.
Same-path same-Agent re-registration retains this evidence; rollback restores
prior evidence or clears it when the snapshot has no known provenance.

## URL Policy

Record addresses separately from local paths:

- `skill_urls`: canonical URLs for the logical Skill, such as a standalone Git repository, registry page, documentation page, package page, or upstream source.
- `role_urls`: role-specific URLs for each physical copy, such as the remote for `repo`, source page for `external`, or project repository for `project`.

Use explicit CLI values when provided:

```bash
python skills/sync-skills/scripts/skill_sync.py link my-skill-id --repo skills/my-skill --repo-url https://github.com/me/skills --skill-url https://github.com/me/my-skill
```

If a role URL is missing, infer it from `git remote get-url origin` for that role's path. Keep inferred URLs in member state and preserve explicit URLs in the registry.

Version history should include `skill_urls`, and digest records should include `role_urls` so a later audit can tell which version came from which repository or source address.

## Conversion Policy

Conversion means materializing a Skill copy from one role or path into another role or path, then registering both under the same logical group. Use conversion when moving a machine-wide Skill into this repository, exporting a repository Skill to a project, or adopting an external Skill into the managed set.

Before conversion:

1. Validate the source path has `SKILL.md` and a valid `metadata.sync_id`.
2. Refuse targets inside the source tree to avoid recursive self-copying.
3. If the target exists and contains a Skill, snapshot it before overwriting.
4. If the target exists but is not a Skill directory, stop and ask for a different target.

After conversion, run `status` and confirm matching digests.

## Version Policy

Each Skill keeps its own version in `metadata.version` inside `SKILL.md`. Prefer SemVer for normal Skills, but preserve an explicitly requested version string when the user provides one.

For this skill, use:

```yaml
metadata:
  version: "0.8.0"
```

When a group is synchronized, copy the selected source version to all targets. If target versions differ before sync, record them in the pre-sync snapshot and report the difference.

A version mismatch does not establish release provenance or content freshness. On the configured default branch, different versions and content require an explicit source after inspecting the differences. A branch development copy may have a higher number than the first mainline release. Do not choose an unresolved source by timestamps. Keep development changes under `[Unreleased]` and select one version at release finalization; published versions remain immutable.

## Conflict Policy

Use content digests, not timestamps alone, to detect divergence. A conflict exists when multiple roles have different current digests and no explicit source role is provided.

When conflict occurs:

1. Report every role, path, version, and digest prefix.
2. Ask for or infer a source only when there is clear evidence from the user's request.
3. Snapshot all copies before resolving.
4. Prefer a three-way merge only for plain documentation changes. For scripts, assets, extension declarations, or tests, choose one source and then apply explicit edits.

## Snapshot Policy

Create snapshots before every operation that may overwrite a linked copy. A snapshot id should be UTC time in `YYYYMMDDTHHMMSSZ` form.

Store snapshots as full directory copies:

```text
<external-state-directory>/
|-- registry.json
`-- snapshots/
    `-- <group>/
        `-- <snapshot-id>/
            |-- manifest.json
            |-- repo/
            |-- local/
            |-- project/
            `-- external/
```

The manifest records original paths, versions, digests, source role, operation, and created time. Snapshot manifests are the stable comparison points for answering "what changed between versions?"

## Update Time Policy

Record two kinds of update time:

- `content_updated_at`: per-role timestamp derived from the newest non-ignored file in that Skill copy.
- `version_history.<version>.created_at`: first time this version was observed in the sync group.
- `version_history.<version>.updated_at`: most recent time this version was observed or synchronized.
- Operation timestamps: group-level records for actions such as `created_at`, `updated_at`, `last_sync.at`, `last_convert.at`, and `last_rollback.at`.

Use UTC ISO 8601 timestamps. Do not treat timestamps as the source of truth for equality; use digests for equality and timestamps for auditability.

When an audit time is missing, infer it in this order:

1. Existing registry value, if present.
2. Git commit time for the Skill path:
   - first commit time for group or version `created_at`;
   - latest commit time for content or version `updated_at`.
3. File modification time for non-ignored Skill files.
4. Current UTC time.

Record `content_updated_at_source` as `git` or `filesystem` for each role so later audits know how the time was derived.

## Difference Policy

Use `diff` to compare versions by snapshot or path. Report:

- added files;
- removed files;
- modified text files with unified diffs;
- modified binary files by path only.

Prefer snapshot-to-snapshot comparisons for released or historical versions. Use snapshot-to-current comparisons when reviewing uncommitted local updates before deciding which copy should become the source.

For sync operations, also record a lightweight changed-file summary under `last_sync.differences_by_role`. This summary compares each target role's pre-sync snapshot with the selected source role and records added, removed, modified text, and modified binary paths. Use the `diff` command for full line-level text diffs.

## Rollback Policy

Rollback should restore from a named snapshot to all linked roles by default. If the user asks for a partial rollback, restore only the requested roles and leave the registry showing the resulting digests.

Never delete snapshots during rollback. If rollback itself overwrites current directories, create a new pre-rollback snapshot first.

## Trust Policy

Documentation-only Skills can be copied after validation. Skills with executable content require extra inspection before copying from remote or external sources:

- `scripts/`
- `src/`
- `agent-builds/`
- `extensions.yaml`
- runtime connector manifests
- package manager manifests
- binaries or archives in `assets/`

Before enabling or syncing executable content from an untrusted source, report the source path, version, digest, executable entrypoints, and permissions implied by extension metadata.

New Agent snapshots include `original_modes`; snapshot creation verifies copied modes and rollback rejects mode drift before writes. Legacy snapshots without this evidence retain their previous compatibility behavior.
