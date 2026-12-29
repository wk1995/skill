# Changelog

All notable changes to this Skill are documented here. This file is required
per `AGENTS.md`: every `metadata.version` bump must add an entry with the
version, date, and a change summary.

## [Unreleased]

## [0.8.1] - 2026-12-29

- Change-Type: fix
- Summary: Prevent an unregistered Agent from inheriting a legacy `roles.local` path that is already explicitly owned in `group.locations`, validate both physical-path ownership (including missing targets under case-only parent aliases) and `location_id` slot ownership before `repair-agent-install` or `rollback` writes, and make portable-sync refusal preserve fail-closed protection for all local records while preferring a unique explicitly registered owner over alphabetical Agent sorting.
- Compatibility: Compatible bug fix preserving the documented one-owner-per-path invariant, native-root auto-initialization, legacy `roles.local` migration after an explicit owner moves away, and existing registry/report schemas.

## [0.8.0] - 2026-12-18

- Change-Type: feature
- Summary: Prefer each Agent's native root for new installs and treat shared roots such as `~/.agents/skills` as compatibility fallbacks: `repair-agent-install` initializes an unregistered install into the Agent's unique resolved native root, while shared-root copies in relationship reports are attributed to the Agent whose registration or trusted build matches before comparison.
- Compatibility: Existing report schema, status vocabulary, commands, and shared-root registrations remain valid. Multiple native roots or shared-only roots require an explicit `link-location`; a shared-root install can be migrated with `link-location --replace` plus `repair-agent-install --prune-retired`. Sibling Agents sharing a root are no longer reported as `agent-install-diverged`, while unmatched or permission-divergent copies still are. Preflight source identity, ownership, state separation and retirement scope before snapshot or registration changes.

## [0.7.0] - 2026-12-18

- Change-Type: feature
- Summary: Complete repository-to-machine sync instructions with declared-Builder coverage, selected install verification, and diagnosis of stale registrations, retired Skills, and unrelated local metadata warnings. Add an offline HTML relationship dashboard with search, abnormal-Skill filtering, dynamic Builder columns, full installation provenance, and warning details.
- Compatibility: Existing triggers, JSON report schema, Markdown output, explicit json/markdown/both selections, exit codes, state formats, replacement authorization, and snapshot contracts remain supported. Optional html/all format choices are added; default report paths add an html key and mutation-triggered refreshes generate all three formats. No migration or new dependency is required. HTML shares protected paths, private permissions, and transactional replacement/recovery with existing formats. Inventory stays read-only with respect to builds and installations.

## [0.6.0] - 2026-12-15

- Change-Type: feature
- Summary: Support optional safe relative `path` and `default_home` fallback fields in optional `env` adapter root resolvers, reject malformed `path`/`default_home` values consistently with the builder, and add OpenCode local-role sync guidance.
- Compatibility: Existing adapter manifests, sync workflows, and reports remain valid; the new resolver fields are optional and existing adapters do not declare them. A `default_home` fallback requires an absolute `HOME`, and malformed resolver fields fail closed before any state mutation.

## [0.5.0] - 2026-12-14

- Change-Type: feature
- Summary: Record an abandoned Agent install path when a local location starts managing another path, report it from `link-location`, `repair-agent-install`, `status`, and `relationships`, and add an explicit `--prune-retired` that snapshots and deletes only a copy carrying this group's `metadata.sync_id`.
- Compatibility: Existing registries and commands keep working; the new registry key is optional and new output fields are additive. `status` now reports a group as not clean while an abandoned install still exists, which is the behavior the previous release should have had. Nothing is deleted without `--prune-retired`.
- Tests: `tests/sync-skills-retired-installs.sh` covers retire-and-report, the `status` classification, identity refusal, re-registration, and the snapshotted prune.

### Retired installs

- Renaming a Skill and retargeting its location no longer leaves the previous directory discoverable under the old name without any report.
- `link-location` and `repair-agent-install` return `retired_paths` and `orphaned_installs`; `status` adds `retired_installs`, `retired_paths`, and `orphaned_installs`, and `clean` requires that no orphan remains.
- `relationships` lists orphans and `--strict` treats them as non-clean.
- Pruning refuses a symlink, a path without `SKILL.md`, and a copy whose `metadata.sync_id` belongs to another Skill; each removal is preceded by a verified snapshot under `snapshots/<sync-id>/`.

- Preserve the previous build artifact until publication succeeds; restore it after publication failure and retain both recovery paths if restoration also fails. Add publication and recovery fault regressions.

- Review fixes: compare recorded and current input fingerprints in relationship reports and their contract validator; attest generated file execute bits in manifests and original snapshot modes before trusting an artifact or restoring a snapshot; share recursive transient-path exclusions across builder, fingerprints, digests, snapshots and rollback. Test public repair from all four distributed adapters outside the checkout with Git removed from PATH.

- Require explicit source selection for mainline version/content divergence and unresolved copies; remove timestamp-based selection. Higher local development versions no longer silently win.
- Record build-time Git origin and per-Skill input fingerprints in build manifests, and installation-time provenance in external registry locations. Preserve provenance on same-path registration and restore it on Agent rollback.
- Reject stale/legacy builds before any installation mutation, including already-current registry updates. Rebuild to capture portable, override, adapter, builder-code and execute-bit evidence. Preflight fingerprints before creating build output, preserve prior output if inputs change mid-build, and keep explicitly selected builds from including later sibling Skills.
- Require `--allow-development` for feature-branch, dirty, detached or unknown-origin test installations. Local replacement remains separately authorized with `--discard-local-changes` and snapshotted.
- Release impact: pending breaking workflow change; select a MAJOR release at finalization rather than assigning a new development version. Previously `sync` could pick the highest version or newest timestamp and repair could use a stale or unknown-origin build. Now inspect differences and use `--source`; rebuild old artifacts; explicitly opt into test installs. Published versions and unrelated installed Skills are unchanged.

## [0.4.0] - 2026-09-30

- Change-Type: feature
- Summary: Exclude Skill-adjacent `pr-review-loop.yml` from copy, snapshot, digest, comparison, and relationship reporting, and add `upgrade-machine-policy` to copy identical legacy files into the single shared machine policy using private staging and atomic no-clobber publication.
- Compatibility: Existing synchronized Skill content and commands remain supported. Sync, repair, and rollback retain a target's policy instead of copying it between Skill trees. `upgrade-machine-policy` creates `$XDG_STATE_HOME/skill/pr-review-loop.yml` (or the `$HOME/.local/state` equivalent) only when that file is absent and every legacy file has identical bytes. An existing shared file and differing legacy files are left unchanged.

## [0.3.0] - 2026-09-17

- Change-Type: feature
- Summary: Add optional `link-location --replace` to migrate a same-Agent install path after that Agent root is validated.
- Compatibility: Existing first-time `link-location` usage remains valid. Registering a second location ID for the same group and filesystem path without `--replace` is now rejected; `--replace` retires the earlier same-path ID. Same-path Agent identity migration is allowed only from a non-shared old root; shared-root or moved-path retags remain rejected. `--replace` does not change `kind`, `project_id`, or `source_id`. `derived_from` is preserved for the same Agent. Matching Agent-install snapshots are rewritten so rollback remains possible. A rejected or failed rewrite leaves the registry and every snapshot unchanged, including when the first snapshot restore fails and the caller retries it. A matching legacy `roles.local` path moves with the install only when no other Agent still resolves that path. An explicit local location suppresses a legacy role only when it is the same physical path or the legacy role is shared by another Agent; distinct candidates fail closed as ambiguous. Skill files are not modified. Use `unlink-location` to remove a stale named location record without touching its files.

- Add `link-location --replace` to rewrite registry identity for an existing location ID or same-path registration after Agent-root validation.
- Add `unlink-location` to explicitly remove a stale named location record without deleting the referenced files.
- Reject a second same-group same-path location ID unless `--replace` is explicit; `--replace` retires the earlier ID instead of keeping both.
- Keep `kind`/`project_id`/`source_id` unchanged; keep Skill files unchanged; preserve a precise `derived_from` when retargeting the same Agent.
- Rewrite matching `repair-agent-install` snapshot manifests (and payload directory names) so later `rollback` still resolves the registered install. If that restore fails, keep the undo log and retry it; report `mutation rollback failed` only when the retry also fails.
- Move a matching legacy `roles.local` path only when no other Agent still resolves it. An explicit local location selects that Agent without also treating `roles.local` as a second install.
- Document the optional WorkBuddy 1.1.0 → product-root migration that stays on Agent `workbuddy`; do not retarget those installs to `codex`.
- Add stateful regressions covering rejection, successful retag, same-path retirement, derived-from preservation, snapshot rewrite, and post-replace rollback.

## [0.2.3] - 2026-09-08

- Apply registry-wide location identity and containment checks to ordinary role registration, conversion, synchronization, and rollback before mutation.
- Reject Agent snapshot rollback when the current installation declares another Skill identity, and fail installation protection closed when adapter discovery reports errors.
- Detect and restore permission-only installation damage, including staged/post-install verification and idempotent permission-aware rollback. Manifest-v2 content digests remain compatible.
- Inventory explicitly registered nested local installs through shared identity, Agent ownership, and deduplication checks.
- Add five stateful finding regressions and a staged/post-install permission-failure test. Trigger selection and adapter versions are unchanged.

## [0.2.2] - 2026-09-08

- Reject cross-group nested installation paths before repair or rollback, and conflicting non-empty install identities before repair can modify data.
- Report external/project identity conflicts and duplicate identities within related projects without linking ambiguous copies or aborting inventory.
- Deduplicate repeated local roots by filesystem identity and align portable digests with the builder's top-level Agent override boundary.
- Protect Skill inputs from report lock writes and report installs without trusted builds as `agent-build-missing`, never `synced`.
- Add eight stateful regressions covering rejection, correction, repeat execution, path aliases, and preservation of unselected copies. Triggers and adapter versions remain unchanged.

## [0.2.1] - 2026-09-08

- Package the report validator and informative schema with the portable Skill.
- Validate complete build manifests before accepting any entries; report malformed builds without aborting inventory.
- Reject conflicting registry identities, unsupported/cross-Agent local locations, symlink installs, and report output overlapping known Skill trees.
- Preserve recovery staging and report snapshot paths on installation recovery failure; support repair snapshot rollback with idempotency.
- Treat healthy project-only inventories as strict success and document exit code 2, report-only retries, and the authoritative runtime contract. Triggers remain unchanged.

- No unreleased changes.

## [0.2.0] - 2026-09-07

- Relationship reporting: generate canonical machine-local JSON and a single-table Markdown report across portable Skills, dynamic Agent Builders, local installs, and explicitly registered projects.
- Builder discovery: resolve local Skill inventory roots from declarative adapters and support future Builders without a fixed Agent list.
- Provenance: upgrade Agent build manifests to v2 with stable sync IDs, portable digests, output digests, core versions, and safe artifact paths.
- Registry: add explicit multi-project/local/external locations while retaining read compatibility with legacy `roles`.
- Safety: atomically write private reports outside the repository, preserve completed mutations when refresh becomes stale, and reject portable sync into Agent install roots before snapshot or overwrite.
- Repair: snapshot and atomically reinstall incomplete Agent installations from a trusted same-Agent build, preserve divergent local changes by default, and make repeated repair idempotent.
- Tests: cover dynamic coverage, version divergence, unlinked local Skills, explicit projects, stable rendering, output permissions, replacement failure recovery, stale refresh, sync rejection, repair success, conflict preservation, and idempotency.

## [0.1.0] - 2026-09-07

- State isolation: default registry and snapshot storage now uses an XDG state directory outside the repository, namespaced by checkout identity.
- Migration: add an idempotent `migrate-state` command that copies and verifies legacy `.skill-sync/` data without deleting its source or overwriting a different destination.
- Safety: reject symlinks, special files, same-path aliases, and both source/target nesting directions before migration mutates the destination.
- Compatibility: callers can continue to select an explicit location with `--state-dir`; legacy repository-local state remains available as migration input.
- Tests: cover successful migration, malformed state preservation, file-mode fidelity, repeat execution, destination conflicts, interrupted copies, path overlap, case aliases, symlinks, missing sources, file targets, and missing optional executables.

## [0.0.6] - 2026-09-07

- Safety: compare existing paths by filesystem identity as well as resolved spelling, preventing case-only aliases on case-insensitive filesystems from bypassing self-copy and role-path validation.
- Safety: apply filesystem-aware ancestor checks to paths that do not exist yet, so case-aliased nested targets are rejected before any directory is created or cleared.
- Tests: cover copy rejection, status reporting, content preservation, and nested-path detection for real or simulated case-insensitive path aliases.

## [0.0.5] - 2026-09-07

- Safety: reject copies when the source is nested inside the target, preventing target cleanup from deleting the source before iteration begins.
- Safety: validate all persisted role paths before `sync` creates snapshots or copies files, so malformed legacy registries fail without modifying either Skill.
- Safety: apply the same persisted-path validation before `rollback` creates a pre-rollback snapshot or restores any role, preventing a parent restore from overwriting an unselected nested role.
- Tests: exercise both the low-level reverse-nesting guard and a stateful `sync` against an unsafe persisted registry.
- Tests: cover a stateful single-role `rollback` against an unsafe persisted registry and verify that no content or snapshot is changed.

## [0.0.4] - 2026-09-04

- Safety: `link` and `convert` now validate the complete candidate registry,
  including roles saved by earlier commands and symlink-resolved paths.
- Status: unsafe same-path or nested role registrations now report
  `path_issues` and make the group non-clean.
- Data safety: documented that removal of legacy tracked `.skill-sync` state
  must be staged separately so merges cannot delete collaborators' snapshots.
- Docs: updated the version-policy example and changelog requirement.

## [0.0.3] - 2026-08-30

- Safety: `copy_skill_tree` now rejects same-source or nested targets across its
  four call sites, preventing a later `sync` from clearing a Skill directory onto
  itself.
- Safety: `command_link` refuses role paths that resolve to the same or nested
  location at registration time, instead of discovering the hazard during sync.
- Docs: `SKILL.md` Sync Rules document the symlink self-copy hazard.
- Bumped `metadata.version` to `0.0.3`.
