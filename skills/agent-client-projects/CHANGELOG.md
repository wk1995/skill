# Changelog

## [Unreleased]

- Move eligible clean worktrees by default during repair unless the user opts out. Complete Git repair when desktop source editing is unavailable and report the pending manual switch.
- Add read-only audits of registered source folders and proposed worktree migrations.
- Verify Codex source changes against the active desktop registration, including after a manual update.
- Support directory aliases independently of project display names and document branch selection for repairs.
- Verify initialized submodules, including nested ones, in replacement worktrees. Keep the repair pause on uncommitted changes.

## [0.0.1] - 2026-12-03

- Change-Type: initial
- Summary: Add client-neutral project creation and repair for local AI agent clients, covering Git repository projects, requirement projects built from main-working-tree worktrees, in-place repair, and a machine-local default parent.
- Compatibility: Introduces a provisional workflow for local projects. Existing Skills require no migration.
- Define repository-based worktree folder names, owner prefixes for name collisions, and reuse of matching existing folders.
- Repair existing requirement projects by replacing main checkouts, relocating clean worktrees, and updating sources in place. Pause before mutation when any affected checkout has uncommitted changes.
- Persist a machine-local default requirement parent outside Git worktrees. Require a project path when the user has supplied no default.
- Document the settings exit-code contract, add `unset`, and reject a filesystem root or the home directory as the stored default.
- Require case-alias detection through directory listings and full commit IDs for detached worktrees.
- Describe the Skill as client-neutral; client-specific registration steps stay in each Agent build.
- Require every requirement project source to be a linked worktree created from the main working tree, replacing any attached main checkout.
- Apply a saved default parent without asking again; a per-project path still overrides it.
- Add a `check` command and reject requirement roots or default parents inside Git worktrees.
- Keep worktree creation unblocked by a dirty main working tree, and report the starting commit.
- Default a new worktree branch to the requirement folder name when the requested branch is already checked out in the main working tree.
- Use the first source in request order as the primary source unless the user names one.
- Never move a worktree referenced by another client project registration; create a separate worktree instead.
- Support Windows settings under `%APPDATA%` and document the Python launcher.
