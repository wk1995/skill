# Changelog

## [Unreleased]

- Define repository-based worktree folder names, owner prefixes for name collisions, and reuse of matching existing folders.
- Repair existing Codex requirement projects by replacing main checkouts, relocating clean worktrees, and updating sources in place. Pause before mutation when any affected checkout has uncommitted changes.
- Persist a machine-local default requirement parent outside Git worktrees. Require a project path when the user has supplied no default.
- Document the settings exit-code contract, add `unset`, and reject a filesystem root or the home directory as the stored default.
- Require case-alias detection through directory listings and full commit IDs for detached worktrees.

## [0.0.1] - 2026-12-02

- Change-Type: initial
- Summary: Add local Codex project creation for Git repositories and for requirements with linked worktrees under one folder.
- Compatibility: Introduces a provisional workflow for local projects. Existing Skills require no migration.
