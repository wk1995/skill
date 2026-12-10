# Changelog

## [Unreleased]

- Save and refresh a machine-local Git layout in each requirement project root. Record the primary source, linked worktree paths, main checkouts, branches, commits, upstream refs, and initialized submodules.
- Recover missing worktrees and client source folders using a read-only preflight of the full saved layout, with safe handling of existing branches, detached commits, and stale registrations. Existing projects can capture a layout once their complete source set is verified.

## [0.0.1] - 2026-12-08

- Change-Type: initial
- Summary: Add client-neutral project audit, creation, and repair for local AI agent clients, covering read-only audits, Git repository projects, requirement projects built from main-working-tree worktrees, in-place repair, and a machine-local default parent.
- Compatibility: Introduces a provisional workflow for local projects. Existing Skills require no migration.
- Add read-only audits of registered source folders and proposed worktree migrations.
- Define repository-based worktree folder names, owner prefixes for name collisions, directory aliases independent of project display names, and reuse of matching existing folders.
- Repair existing requirement projects by replacing main checkouts, moving eligible clean worktrees by default unless the user opts out, preflighting locked worktrees and initialized or residual submodule metadata (`<worktree-gitdir>/modules`) before forward or recovery relocations, and updating sources in place. Pause before mutation when any affected checkout has uncommitted changes, and complete Git repair when desktop source editing is unavailable while reporting the pending manual switch.
- Verify initialized submodules, including nested ones, in replacement worktrees.
- Verify Codex source changes against the active desktop registration, including after a manual update.
- Persist a machine-local default requirement parent outside Git worktrees. Require a project path when the user has supplied no default.
- Document the settings exit-code contract, add `unset`, and reject a filesystem root, the home directory (including case-only aliases), non-directory ancestors, and dangling symlinks across `check`, `set`, `get`, and resolved settings directories.
- Require bidirectional non-nesting checks, case-alias detection through directory listings, null-delimited `git worktree list --porcelain -z` parsing, and full commit IDs for detached worktrees.
- Describe the Skill as client-neutral; client-specific registration steps stay in each Agent build.
- Require every requirement project source to be a linked worktree created from the main working tree, replacing any attached main checkout.
- Apply a saved default parent without asking again; a per-project path still overrides it.
- Add a `check` command and reject requirement roots, default parents (including stored values read by `get`), and settings directories inside Git worktrees.
- Keep worktree creation unblocked by a dirty main working tree, and report the starting commit.
- Default a new worktree branch to the requirement folder name when the requested branch is already checked out in the main working tree.
- Use the first source in request order as the primary source unless the user names one.
- Never move a worktree referenced by another client project registration; create a separate worktree instead.
- Support Windows settings under `%APPDATA%` and document the Python launcher.
