---
name: agent-client-projects
description: Register local Git repositories and start requirements from an empty folder, a default parent or an existing project's repositories. New branches default to freshly fetched origin/main. Link the root and each worktree in Codex, Orca and WorkBuddy, audit and repair registrations, consolidate worktrees, and save or restore layouts.
metadata:
  sync_id: "agent-client-projects"
  version: "0.0.1"
  triggering:
    include:
      - "Register, list, resolve, update or forget local repository aliases and default base branches for requirement projects."
      - "Start a named feature or requirement with repository aliases from an empty local directory."
      - "Create a separate requirement from inside an existing one, even when no repositories or branches are named."
      - "Register or repair the requirement root and individual worktrees in Codex, Orca or WorkBuddy, including reusing a layout across clients."
      - "Audit existing local projects, identify requirement projects, or plan source-folder repairs without changes."
      - "Create a local AI agent client project for an existing Git repository."
      - "Create a local AI agent client project for a requirement spanning one or more Git repository projects."
      - "Replace main checkouts or consolidate scattered worktrees in an existing requirement project."
      - "Save or refresh a requirement project's repository and worktree layout, or recover missing worktrees or client source folders from it."
      - "Configure the machine-local default parent directory for requirement projects."
    exclude:
      - "Create a repository, branch, or worktree as a standalone Git task."
      - "Create a ChatGPT or remote project, start a chat, move tasks between groups, or merely sort existing sidebar entries."
  urls:
    - type: repository
      value: https://github.com/wk1995/skill.git
---

# Agent Client Projects

## Resolve local repositories

For alias management and repository lookup, follow [Find and register local repositories](references/repository-registry.md). A request to remember or forget repository locations alone ends there. Persist mappings only when requested. For new requirements, record the user's original working directory on the client host before changing directories or running helpers.

## Select the target client

Honor the requested client even when a different agent runs this Skill. Otherwise use the active local client, resolving ambiguity before writes. A project here includes a group with linked local folders. Load the target guide **before** auditing, creating, repairing or recovering a registration. Check all requested clients against the complete proposed layout before any mutation. Keep every audit or preview read-only within its scope. If the user asks to prepare Git and only preview client registration, complete the requested Git setup and print the plans without changing any client.

- For Codex local projects, include the requirement root and each worktree separately in the source folders. Verify the primary worktree.
- For [Orca projects](references/orca-projects.md), map the requirement root to a folder workspace and verify each attached worktree.
- For [WorkBuddy groups](references/workbuddy-groups.md), link the requirement root and each worktree individually and verify the primary.
- For other clients, use their supported local-project flow and any applicable build instructions.

For an existing layout requested in another client, verify the original sources and reuse the same checkouts. With a snapshot, follow [recovery preflight](references/recover-requirement-project.md#preflight-recovery) for each target. A registration-only request leaves Git, the snapshot and existing client registrations unchanged except for the requested target. Report missing checkouts for recovery. Before relocation, check for shared use across known clients. Preserve shared paths and resolve uncertain ownership first.

Report Git readiness and registration separately for each requested target. Confirm the intended host, identity, complete source set and primary where supported by reading back the client. If unavailable, report exact pending steps. Never edit private client databases or settings files.

## Audit Local Projects

For a read-only project inventory, compliance check, or migration plan, follow [Audit local projects](references/audit-projects.md).

## Git Repository Project

Resolve the requested repository to the canonical path of its main working tree. Use `git worktree list --porcelain -z` to identify the main entry and verify that it is a working tree. Reuse a local client project with that exact source folder as its sole source, or register the folder under the requested project name.

## Requirement Project

A requirement project has a dedicated local folder containing one or more linked Git worktrees from Git repository projects. For each requested client, verify **one requirement root plus every linked worktree**. Use the exact dedicated root, never the default parent that contains other requirements. A visible subdirectory does not prove an individual attachment. If a client rejects or collapses parent and child entries, report that registration as incomplete with the missing paths. Preserve the verified layout.

Keep the two roles separate throughout creation, audit, repair, capture and recovery.

- The workspace root is outside Git. Derive it from the verified requirement directory. Exclude it from worktree enumeration, Git status, branch selection, pairwise worktree nesting checks and snapshot entries.
- Each Git source must be a linked worktree derived from its repository's main working tree. Replace any attached main checkout. Worktrees must remain distinct and mutually non-nested. Keep the selected primary worktree even when the root is listed first. Default to the first requested worktree. When inferring repositories from an existing requirement, keep its primary repository unless the user selects another.

For a missing root association alone, follow the [in-place repair workflow](references/repair-requirement-project.md). For missing worktrees, lost worktree links, or a request to save or refresh an existing layout, follow [Save and recover a requirement project](references/recover-requirement-project.md). Look for `.agent-client-project.json` in the requirement root before inferring missing sources from the client or history. For healthy sources that need replacement or relocation, follow [Repair an existing requirement project](references/repair-requirement-project.md). Repair requests authorize moving eligible linked worktrees by default unless the user asks to keep their current paths. For a new project, use the steps below.

**Starting B while working in A** is new project creation. When no repositories were named, run [repository discovery for a new requirement](references/repository-registry.md#start-b-from-inside-a) with `python3 -B scripts/repositories.py from-current --cwd "<original-absolute-directory>"`. Use A's verified main repositories and primary, even from a subdirectory of just one worktree. Explicit repository selections win. Give B its own root, branches, linked worktrees, snapshot and client registration. Never use A's branch, HEAD, upstream or saved commit as an implicit base. Leave A's files, layout and client links in place.

1. Resolve the requirement's name and absolute root on the client host using the directory settings below, then validate the root with `python3 scripts/requirements_root.py check "<root>"` before any mutation. Resolve every requested repository using the registry guide. Explicit paths and starting refs take precedence over stored defaults. Identify the base for each new branch without fetching. Default to the latest `origin/main` unless the user or a saved alias specifies a base. A dirty main working tree does not block creation. Choose the new worktree branch using the rules below. Resolve the target worktree path using the naming rules below. Identify missing repository projects and whether their creation is in scope.
2. Check the complete mapping before mutation. Resolve paths through existing ancestors, check for symlink and case aliases, and verify that the canonical worktree paths are distinct descendants of the canonical requirement root with no mutual nesting: across the complete final set (including reused and newly created worktrees), reject any pair where one canonical path equals or is an ancestor/descendant of another, comparing path components case-insensitively on case-insensitive volumes as well as via existing ancestor listings and `git worktree list --porcelain -z` (path resolution alone hides case aliases on case-insensitive volumes). Match existing worktrees by canonical path and Git common directory, using `git worktree list --porcelain -z` for registration and branch occupancy. Reuse a matching, accessible linked worktree only when its repository, path, and requested branch or detached commit match. Treat occupied paths, nested targets, checked-out branches elsewhere, or mismatched registrations as conflicts. Check the client's existing project registrations for the same name or source set when available.
3. After preflight, [refresh the default bases](references/repository-registry.md#refresh-default-bases) together with `python3 -B scripts/repositories.py fetch-main "<main-tree>" ...` for new branches using `origin/main` only. Resolve all other requested starts separately. Require verified full commits for the entire set before creating any directory or worktree. Report the root, main checkouts, refs and commits.
4. Add each missing worktree with `git -C <main-tree> worktree add`. For an existing local branch, use `-- <path> <branch>`. For a new branch, use `-b <branch> -- <path> <resolved-start-commit>`. When a detached checkout was requested, resolve the revision with `git rev-parse --verify <rev>^{commit}` and require the full commit ID in `--detach -- <path> <full-commit-id>`. Leave the main checkout and its local branches untouched. Uncommitted changes there do not carry over or block creation. Record and report the starting commit. Let Git enforce path and branch availability. If a step fails, inspect the actual paths and Git registrations before retrying. Keep valid checkouts available for a retry and report anything left incomplete.
5. Verify each worktree's canonical root, Git common directory, registration, and branch or detached commit. Apply the submodule checks below where relevant. Use the selected primary, defaulting to the first requested worktree or the mapped primary for an inferred set. Save the complete verified layout using [the project config](references/recover-requirement-project.md#save-the-verified-layout). Where required by the target, verify repository registrations and add missing ones within scope. Then register the root and all verified worktrees in each requested client. Reuse an exact matching registration on retry. Resolve conflicting project names or source sets before creating a duplicate or changing an existing project.
6. Verify the project on the correct client host and report its name, requirement root, config path, and per-repository worktree path and branch or commit. If registration is blocked, report the saved local layout and the pending client step.

### Worktree Branch Names

Honor an explicitly requested worktree branch. When no branch was named, create a fresh branch in each repository from its resolved starting commit. Use the new requirement folder name when `git check-ref-format --branch` accepts it and the name is available. Leave the main checkout on its branch. Never silently check out an existing branch of the same name. Reuse an existing matching worktree under the usual path and branch checks. Ask for a branch name when the default is invalid or occupied and the request and repository conventions provide no unambiguous alternative.

### Worktree Submodules

When a new worktree replaces an existing checkout, inventory its initialized submodules, including nested ones. Initialize the corresponding submodules present in the new revision. For each initialized submodule, compare its checkout with the commit recorded by its parent repository. Use Git's submodule operations, with the configured remote or a local source if available. When using a local source for initialization, preserve the submodule's intended remote configuration. If a required submodule cannot be initialized or verified, report which one and leave the source switch pending.

### Worktree Folder Names

- Honor a user-specified path inside the requirement root or a user-specified folder name, provided it does not nest inside or enclose another source worktree in the requirement. When the request leaves the path open, reuse a uniquely matching linked worktree already under that root, including on retries.
- For each new worktree, default to `<requirement-root>/<repository-directory-name>`, copying the basename of the repository's canonical main working tree verbatim. The requirement root supplies the requirement name. Keep the folder name independent of the branch or commit.
- When repositories have the same default name within a requirement, including case-only aliases, use `<owner>--<repository-directory-name>` when each repository's owner or namespace is unambiguous. For example, use `mobile--android` and `platform--android`. If this still collides, or several worktrees from the same repository need distinct folders, use unique user-supplied aliases. Each alias or generated name must be a single directory component. Preserve names of verified existing worktrees and check the full set of destinations for collisions before creating any new ones.

### Requirement Directory Settings

For a **new** requirement, run `python3 scripts/requirements_root.py select --cwd "<original-absolute-directory>" --folder "<folder-name>"` from the Skill directory. Use the requested directory alias or a valid single-component project name as the fallback folder. The helper only previews the destination. Never substitute the Skill directory, a temporary tool directory or an unrelated host for the user's original workspace.

1. An explicit requirement path wins. Use `select --cwd "<original-absolute-directory>" --root "<absolute-path>"`. Keep the new root separate from the enclosing requirement, even for explicit paths. When the user requests the configured parent explicitly, resolve it with `get` and validate its intended child.
2. Otherwise use an eligible empty working directory **itself**, without appending the feature name. Hidden entries count. Exclude the filesystem root, home, Git worktrees, the configured parent and subdirectories of saved requirements. For an explicit request to start in the current empty folder add `--current` to prevent fallback.
3. Otherwise use the configured parent plus the folder name. If no parent is configured and a saved requirement contains the original directory, use a sibling of that requirement. Exit 0 returns JSON with `root` and `source` (`explicit`, `current`, `default` or `sibling`). Exit 1 means no destination was available. Ask for the missing location. Exit 2 means a validation or settings error. Resolve occupied paths or conflicting client ownership before writing.

Immediately before the first write, recheck the chosen path and client ownership. For a new requirement from A, repeat selection and any inferred repository lookup with the original directory. Require the same destination, sources and bases. For an automatically selected current directory repeat `select --cwd "<original-absolute-directory>" --current` and require the same root. If it changed, stop and reassess. On a retry, repair or recovery retain the known requirement root and validate it with `python3 scripts/requirements_root.py check "<root>"`. Never redirect an existing requirement based on the current directory. If no existing root is known, use a confirmed destination or the configured parent and a verified directory name. The `get` command returns 1 for unset and 2 on error.

Commands in this Skill use `python3`; on Windows use `python` or `py -3`. When asked to set the default parent, run `python3 scripts/requirements_root.py set "<absolute-path>"` on the client host as the user's account. The path must be a directory that is neither a filesystem root, the home directory, nor inside a Git worktree. It stores the setting in `$XDG_CONFIG_HOME/agent-client-projects/config.json`, in `%APPDATA%\agent-client-projects\config.json` on Windows when `XDG_CONFIG_HOME` is unset, or in `~/.config/agent-client-projects/config.json` otherwise, always outside Git worktrees. Apply the saved default to future operations that need a path. When asked to clear the default parent, run `python3 scripts/requirements_root.py unset`; it exits `1` when no default was saved.
