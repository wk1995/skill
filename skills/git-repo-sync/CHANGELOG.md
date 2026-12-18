# Changelog

## [Unreleased]

## [0.1.0] - 2026-12-18

- Change-Type: initial
- Summary: Introduce a read-only-by-default audit for multi-device and team Git clones, branch classification for behind, ahead, diverged, rewritten, upstream-gone, unpublished, and foreign-upstream states, squash-merge detection through `git merge-tree --write-tree`, fast-forward sync with explicit rebase and rewrite reset paths, archive-first local and remote pruning, lease-checked remote deletion, open-pull-request blocking, and archive listing and restore.
- Compatibility: First release on the default branch, which previously had no git-repo-sync Skill. No migration is required. The default invocation of `sync` and `prune` is non-destructive; their mutations require `--apply`, while `restore` is an explicit branch-creation command. The tool never pushes commits, never force-pushes history, and refuses bare repositories, shallow-clone cleanup without `--allow-shallow`, unmerged deletion without explicit `--branch` names and `--allow-unmerged`, and operations in progress. Requires Python 3.10+ and Git 2.38+ for squash-merge detection; older Git falls back to ancestor-only detection and treats squash-merged branches as unmerged.

- Ignore replacement and graft history when checking commits. Require a verified online default before pruning and refuse custom tracking mappings before remote deletion.
- Report merged PR history during audit, including rewritten patches and commits added after review, without changing bulk prune eligibility.
- Show tracked changes, untracked entries, and ignored entries that block worktree directory removal in terminal and JSON prune previews.
- Limit fetches to the selected remote's branch tracking refs. Require one matching fetch and push URL before remote deletion, and bind PR checks to head refs of the selected GitHub repository.
- Identify the current branch by its full ref, hold duplicate checkouts, and revalidate worktree identity and state before mutation. Preserve ignored files and hold the matching remote branch when a requested checkout removal fails.
- Pin sync actions to the inspected upstream tip, refuse automatic rewrites of local-only merge commits, preserve colliding ignored files, and keep explicit archive recovery instead of performing a hard reset after a failed rebase verification.
- Verify archives against their encoded tips and create restored refs only if the requested branch is still absent.
- Hold branches in locked worktrees even when the checkout is temporarily unavailable. Confirm rewrite equivalence with exact merge tree equality, and reapply cherry-picks during rebase so whitespace-sensitive changes are not skipped.

- Delete the matching remote-tracking ref after a successful remote branch deletion, so the clone does not keep a stale ref for a branch removed in the same run.
- Keep the detected repository default branch protected when `--default-branch` supplies a different merge base; `audit` now reports both as `repo.detected_default_branch` and `repo.default_branch`.
- Protect the current branch from remote-target pruning as well, matching the documented rule that already applied to local deletion.
- Report a rebase that failed before starting as "nothing to abort" instead of asking the user to resolve a rebase that never began.
- Document the untracked-file rule precisely: an untracked file never blocks the `update-ref` fast-forward of a non-current branch, while on the current branch git refuses the fast-forward when it would overwrite that file, leaving the branch and the file untouched with exit 2.
- Classify a branch with no common ancestor with the default branch as `unrelated` instead of aborting the run, so one orphan branch such as `gh-pages`, or a depth-limited shallow clone, no longer makes every command fail with exit 1. `audit --json` gains that value in `merge_state`; consumers that enumerate the previous five states must treat an unknown state as unmerged. Such a branch is reported as unmerged, is never bulk-deleted, and still requires `--branch` with `--allow-unmerged`. This also makes the documented `--allow-shallow` override usable.
- Treat a branch checked out in a linked worktree as an ordinary branch unless that worktree has tracked changes or the repository holds a stash, in which case it is kept and reported as blocked, for every target. A clean checkout is detached at the archived tip before its local branch is deleted, so a worktree never keeps an unborn HEAD; untracked files neither block the branch nor are touched, `--target remote` leaves every checkout intact, and `sync` still skips a checked-out branch because moving its ref would desynchronize that checkout.
- Choose checkouts with `--keep-worktree <branch-or-path>` and `--delete-worktree <branch-or-path>`. An unmatched or ambiguous selector, or the same worktree named in both flags, is refused with exit 2. With `--remove-worktree-dir`, archive the branch tip and remove the checkout before deleting the branch.
- State the exit codes precisely: a bulk prune that only skips branches, including branches held by an open pull request, exits 0, and exit 2 for blocked branches is specific to `sync --apply`.
