---
name: agent-client-projects
description: Create local AI agent client projects from a Git repository or from one or more linked Git worktrees under a shared requirement folder. Use for Codex desktop project setup for single-repository or cross-repository work.
metadata:
  sync_id: "agent-client-projects"
  version: "0.0.1"
  triggering:
    include:
      - "Create a local Codex project for an existing Git repository."
      - "Create a local Codex project for a requirement spanning one or more Git repository projects."
    exclude:
      - "Create a repository, branch, or worktree as a standalone Git task."
      - "Create a ChatGPT or remote project, start a chat, or organize existing sidebar entries."
---

# Agent Client Projects

Use the active client's supported local-project registration flow. A project is complete when the client lists it with the intended source folders.

## Git Repository Project

Resolve the requested repository to the canonical path of its main working tree. Use `git worktree list --porcelain` to identify the main entry and verify that it is a working tree. Reuse a local client project with that exact source folder as its sole source, or register the folder under the requested project name.

## Requirement Project

A requirement project has a dedicated local folder containing one or more linked Git worktrees from Git repository projects. Attach the worktree roots as the project's source folders. Each worktree belongs to its own requirement so parallel requirements can use separate checkouts of the same repository.

1. Resolve the requirement's name and absolute root on the client host. For each source, identify the repository project, its main working tree, and the branch or starting ref from the request or established conventions. Resolve the target worktree path using the naming rules below. Identify missing repository projects and whether their creation is in scope.
2. Check the complete mapping before mutation. Resolve paths through existing ancestors, check for symlink and case aliases, and verify that the canonical worktree paths are distinct descendants of the canonical requirement root. Match existing worktrees by canonical path and Git common directory, using `git worktree list --porcelain` for registration and branch occupancy. Reuse a matching, accessible linked worktree only when its repository, path, and requested branch or detached commit match. Treat occupied paths, checked-out branches elsewhere, or mismatched registrations as conflicts. Check the client's existing project registrations for the same name or source set when available.
3. Add each missing worktree with `git -C <main-tree> worktree add`. For an existing local branch, use `-- <path> <branch>`. For a new branch, use `-b <branch> -- <path> <resolved-start-commit>`. Use `--detach -- <path> <resolved-commit>` when a detached checkout was requested. Let Git enforce path and branch availability. If a step fails, inspect the actual paths and Git registrations before retrying. Keep valid checkouts available for a retry and report anything left incomplete.
4. Verify each worktree's canonical root, Git common directory, registration, and branch or detached commit. Ensure its repository project exists, registering any missing ones whose creation is in scope. Then register the local requirement project with the verified worktree roots as its complete source set. Reuse an exact matching registration on retry. Resolve conflicting project names or source sets before creating a duplicate or changing an existing project.
5. Verify the project on the correct client host and report its name, requirement root, and per-repository worktree path and branch or commit. If registration is blocked, report the verified local preparation and the pending client step.

### Worktree Folder Names

- Honor a user-specified path inside the requirement root or a user-specified folder name. When the request leaves the path open, reuse a uniquely matching linked worktree already under that root, including on retries.
- For each new worktree, default to `<requirement-root>/<repository-directory-name>`, copying the basename of the repository's canonical main working tree verbatim. The requirement root supplies the requirement name. Keep the folder name independent of the branch or commit.
- When repositories have the same default name within a requirement, including case-only aliases, use `<owner>--<repository-directory-name>` when each repository's owner or namespace is unambiguous. For example, use `mobile--android` and `platform--android`. If this still collides, or several worktrees from the same repository need distinct folders, use unique user-supplied aliases. Each alias or generated name must be a single directory component. Preserve names of verified existing worktrees and check the full set of destinations for collisions before creating any new ones.
