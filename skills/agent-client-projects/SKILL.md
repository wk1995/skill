---
name: agent-client-projects
description: Audit, create, and repair local AI agent client projects backed by Git repositories or linked worktrees. Check registered sources, replace attached main checkouts, consolidate worktrees, save and restore requirement project layouts, and configure the local default parent.
metadata:
  sync_id: "agent-client-projects"
  version: "0.0.1"
  triggering:
    include:
      - "Audit existing local projects, identify requirement projects, or plan source-folder repairs without changes."
      - "Create a local AI agent client project for an existing Git repository."
      - "Create a local AI agent client project for a requirement spanning one or more Git repository projects."
      - "Replace main checkouts or consolidate scattered worktrees in an existing requirement project."
      - "Save or refresh a requirement project's repository and worktree layout, or recover missing worktrees or client source folders from it."
      - "Configure the machine-local default parent directory for requirement projects."
    exclude:
      - "Create a repository, branch, or worktree as a standalone Git task."
      - "Create a ChatGPT or remote project, start a chat, or merely sort existing sidebar entries."
  urls:
    - type: repository
      value: https://github.com/wk1995/skill.git
---

# Agent Client Projects

Use the active client's supported local-project registration flow. A registration is complete once the target client's project on the intended host lists the intended source folders.

## Audit Local Projects

For a read-only project inventory, compliance check, or migration plan, follow [Audit local projects](references/audit-projects.md).

## Git Repository Project

Resolve the requested repository to the canonical path of its main working tree. Use `git worktree list --porcelain -z` to identify the main entry and verify that it is a working tree. Reuse a local client project with that exact source folder as its sole source, or register the folder under the requested project name.

## Requirement Project

A requirement project has a dedicated local folder containing one or more linked Git worktrees from Git repository projects. Attach the worktree roots as the project's source folders. Every source is a linked worktree created from that repository's main working tree; a main checkout is never a requirement source, so replace one instead of attaching it. Each worktree belongs to its own requirement so parallel requirements can use separate checkouts of the same repository.

For missing worktrees, lost client source folders, or a request to save or refresh an existing layout, follow [Save and recover a requirement project](references/recover-requirement-project.md). Look for `.agent-client-project.json` in the requirement root before inferring missing sources from the client or history. For healthy sources that need replacement or relocation, follow [Repair an existing requirement project](references/repair-requirement-project.md). Repair requests authorize moving eligible linked worktrees by default unless the user asks to keep their current paths. For a new project, use the steps below.

1. Resolve the requirement's name and absolute root on the client host using the directory settings below, then validate the root with `python3 scripts/requirements_root.py check "<root>"` before any mutation. For each source, identify the repository project, its main working tree, and the branch or starting ref from the request or established conventions. A dirty main working tree does not block creation. Choose the new worktree branch using the rules below. Resolve the target worktree path using the naming rules below. Identify missing repository projects and whether their creation is in scope.
2. Check the complete mapping before mutation. Resolve paths through existing ancestors, check for symlink and case aliases, and verify that the canonical worktree paths are distinct descendants of the canonical requirement root with no mutual nesting: across the complete final set (including reused and newly created worktrees), reject any pair where one canonical path equals or is an ancestor/descendant of another, comparing path components case-insensitively on case-insensitive volumes as well as via existing ancestor listings and `git worktree list --porcelain -z` (path resolution alone hides case aliases on case-insensitive volumes). Match existing worktrees by canonical path and Git common directory, using `git worktree list --porcelain -z` for registration and branch occupancy. Reuse a matching, accessible linked worktree only when its repository, path, and requested branch or detached commit match. Treat occupied paths, nested targets, checked-out branches elsewhere, or mismatched registrations as conflicts. Check the client's existing project registrations for the same name or source set when available.
3. Add each missing worktree with `git -C <main-tree> worktree add`. For an existing local branch, use `-- <path> <branch>`. For a new branch, use `-b <branch> -- <path> <resolved-start-commit>`. When a detached checkout was requested, resolve the revision with `git rev-parse --verify <rev>^{commit}` and require the full commit ID in `--detach -- <path> <full-commit-id>`. Worktrees start from the committed state of the main working tree; staged, unstaged, and untracked changes there are not carried over and do not block creation. Record and report the starting commit. Let Git enforce path and branch availability. If a step fails, inspect the actual paths and Git registrations before retrying. Keep valid checkouts available for a retry and report anything left incomplete.
4. Verify each worktree's canonical root, Git common directory, registration, and branch or detached commit. Apply the submodule checks below where relevant. Use the first source in request order as the primary unless the user names one. Save the complete verified layout using [the project config](references/recover-requirement-project.md#save-the-verified-layout). Ensure its repository projects exist, registering any missing ones whose creation is in scope. Then register the local requirement project with its verified source set. Reuse an exact matching registration on retry. Resolve conflicting project names or source sets before creating a duplicate or changing an existing project.
5. Verify the project on the correct client host and report its name, requirement root, config path, and per-repository worktree path and branch or commit. If registration is blocked, report the saved local layout and the pending client step.

### Worktree Branch Names

Honor an explicitly requested worktree branch. If the intended branch is occupied by the main checkout and no new branch was named, keep the main checkout on its branch and create the worktree branch from the resolved requirement commit. Use the requirement folder name when `git check-ref-format --branch` accepts it and the branch name is available in that repository. Reuse an existing matching worktree under the usual path and branch checks. Ask for a branch name when the default is invalid or occupied and the request and repository conventions provide no unambiguous alternative.

### Worktree Submodules

When a new worktree replaces an existing checkout, inventory its initialized submodules, including nested ones. Initialize the corresponding submodules present in the new revision. For each initialized submodule, compare its checkout with the commit recorded by its parent repository. Use Git's submodule operations, with the configured remote or a local source if available. When using a local source for initialization, preserve the submodule's intended remote configuration. If a required submodule cannot be initialized or verified, report which one and leave the source switch pending.

### Worktree Folder Names

- Honor a user-specified path inside the requirement root or a user-specified folder name, provided it does not nest inside or enclose another source worktree in the requirement. When the request leaves the path open, reuse a uniquely matching linked worktree already under that root, including on retries.
- For each new worktree, default to `<requirement-root>/<repository-directory-name>`, copying the basename of the repository's canonical main working tree verbatim. The requirement root supplies the requirement name. Keep the folder name independent of the branch or commit.
- When repositories have the same default name within a requirement, including case-only aliases, use `<owner>--<repository-directory-name>` when each repository's owner or namespace is unambiguous. For example, use `mobile--android` and `platform--android`. If this still collides, or several worktrees from the same repository need distinct folders, use unique user-supplied aliases. Each alias or generated name must be a single directory component. Preserve names of verified existing worktrees and check the full set of destinations for collisions before creating any new ones.

### Requirement Directory Settings

Use a requirement path the user has specified or already confirmed for this operation. Otherwise read the machine-local default parent with `python3 scripts/requirements_root.py get` from the Skill directory and use `<default-parent>/<requirement-folder-name>`. Use the project name as the folder name when it is a valid single component and meets the user's path preferences. A directory alias can preserve the client display name while using a different filesystem name. For example, a project displayed as `glasses 通知需求` can use `glasses-notifications` under the saved default parent when the user wants an English path. Follow the branch rules independently. Apply a saved default without asking again; confirm the path only when there is no saved default, the alias cannot be determined from the request or established conventions, or the inferred destination is already used by another project. A path supplied for the requested project overrides the saved default for that operation. Validate the chosen root with `python3 scripts/requirements_root.py check "<root>"`, which exits `0` for a usable root and `2` when the path is not a usable directory, is a filesystem root or the home directory, or is inside a Git worktree. Choose the path before creating directories, changing Git, or editing the client project. `get` exits `0` with the path, `1` when no default is saved, and `2` on a settings error. Treat `1` as unset and ask the user for a path; treat `2` as a blocker to using the default and surface it.

Commands in this Skill use `python3`; on Windows use `python` or `py -3`. When asked to set the default parent, run `python3 scripts/requirements_root.py set "<absolute-path>"` on the client host as the user's account. The path must be a directory that is neither a filesystem root, the home directory, nor inside a Git worktree. It stores the setting in `$XDG_CONFIG_HOME/agent-client-projects/config.json`, in `%APPDATA%\agent-client-projects\config.json` on Windows when `XDG_CONFIG_HOME` is unset, or in `~/.config/agent-client-projects/config.json` otherwise, always outside Git worktrees. Apply the saved default to future operations that need a path. When asked to clear the default parent, run `python3 scripts/requirements_root.py unset`; it exits `1` when no default was saved.
