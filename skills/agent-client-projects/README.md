# Agent Client Projects

Language: [简体中文](README.zh-CN.md)

Register local Git repositories and start requirements from an empty folder, a default parent or an existing project's repositories. New branches default to freshly fetched origin/main. Link the root and each worktree in Codex, Orca and WorkBuddy, audit and repair registrations, consolidate worktrees, and save or restore layouts.

## How To Use It

### Start from an empty folder

1. “Register Android and iOS from my existing local projects.” You can also give absolute checkout paths. The Skill saves their main working directories and optional local base branches in `repositories.json` beside the default parent settings.
2. Open an empty directory such as `~/requirements/glasses-health` and say “Start Glasses Health for Android and iOS. Use feature/glasses-health in each repository and link the project in Codex, Orca and WorkBuddy.”
3. The directory you opened becomes the requirement root. Its children include the two worktrees and `.agent-client-project.json`. You can ask for a read-only preview before creation.

An explicit path wins. Otherwise the Skill uses an empty current directory outside Git, then falls back to a named folder under the saved parent. Hidden files count as contents. Home, filesystem roots, the saved parent itself and folders inside a saved requirement are excluded from automatic selection. If you say “only use this empty folder”, the Skill stops when it is unsuitable.

Before creating new branches, the Skill fetches the latest `origin/main` for each repository, including those given by path. If a fetch fails, creation stops before adding any worktree. To override the default, specify a starting ref for this request or save a local base branch when registering an alias. A one-time choice takes precedence. Existing branches and saved layouts keep their own commits.

Ask to list, update or forget an alias at any time. A one-off path or branch overrides the saved preference for that request. Removing an alias keeps the repository and existing projects. See [registry commands](references/repository-registry.md).

### Start B while working in A

From A's root, a linked worktree or a folder inside it, say “Create requirement B.” By default the Skill uses all the main repositories recorded for A and keeps the same primary repository. B gets its own folder under the configured parent, or beside A if no parent is configured. Each new worktree starts on a new branch named after B's folder, using its repository's registered base or freshly fetched `origin/main`. A's feature commits and edits stay in A.

To select just one repository, say “Create B for Android only.” To use another base, say “Create B from the local develop branch.”

### Other requests

- “Check which of my local client projects are requirement projects and list suggested repairs. Keep the check read-only.”
- “Create a local project named Android for the Git repository at `~/repos/android`.”
- “Create a requirement project named Bluetooth reconnect under `~/requirements/bluetooth-reconnect`. Use the Android and backend repository projects and create a `fix/bluetooth-reconnect` worktree from `main` in each.”
- “Repair my existing project Glasses Notifications. Replace attached main checkouts with worktrees created from their main working trees and move scattered worktrees under the same requirement folder. Pause if any affected checkout has uncommitted changes.”
- “Save the current Git layout of Glasses Health so I can recover its sources later.”
- “Restore the missing worktrees and source folders for Glasses Health from its project config.”
- “Set my local default parent for requirement projects to `~/requirements`.”

A Git repository project opens the main working tree. A requirement project links its dedicated root and each Git worktree separately. Each worktree comes from its repository's main working tree. The requirement folder must stay outside any Git worktree. The first worktree in your request is the primary unless you name another. When the intended branch is occupied by the main checkout and you have left the new branch name open, the Skill can create a branch named after the requirement folder from the verified starting commit. Uncommitted changes in a main working tree are not carried into a new worktree, and the Skill reports the commit each worktree starts from.

By default, use `<requirement-root>/<repository-directory-name>`, such as `bluetooth-reconnect/android` and `settings-redesign/android`. Within one requirement, repositories with the same folder name can use an owner prefix such as `mobile--android` and `platform--android`. Supply a unique folder alias if the prefix is ambiguous or you need two worktrees from the same repository.

### Choose a client

- “Create Glasses Health for Android and iOS in Codex, Orca and WorkBuddy. Share the same requirement root and worktrees. Make Android primary.”
- “In Orca, create a project called Bluetooth reconnect from the Android and backend worktrees in `~/requirements/bluetooth-reconnect`. Use Android as primary.”
- “Register that saved layout in a WorkBuddy group of the same name. Keep Android as the primary folder and reuse both worktrees.”
- “Compare the Orca project and WorkBuddy group with the saved layout. Report missing links and missing checkouts separately without changing anything.”

For a requirement in `~/requirements/glasses-health`, verify all three paths in each requested client.

| Path | Codex source folders | [Orca](references/orca-projects.md) | [WorkBuddy](references/workbuddy-groups.md) group |
| --- | --- | --- | --- |
| `glasses-health/` | Requirement root | Folder workspace | Linked folder |
| `glasses-health/android/` | Primary worktree | Attached worktree | Primary folder |
| `glasses-health/ios/` | Worktree | Attached worktree | Linked folder |

To upgrade an existing project, ask the Skill to add the missing root while keeping the worktrees and primary. The root is derived from the snapshot's location. No snapshot conversion is needed. If a client combines or rejects the folders, the Skill reports which links are still missing. In Codex, start a **Local** chat to reuse the worktrees.

China WorkBuddy allows 16 linked folders per group, including the root and up to 15 worktrees. WorkBuddy AI is a separate product whose controls may differ.

To preview a saved layout, run the relevant command from the Skill directory with an absolute requirement path. These commands only inspect Git and print the intended registration. The Skill then uses supported client actions to make and verify requested changes. If the client is inaccessible, it lists the remaining steps.

```bash
python3 scripts/project_config.py plan "$HOME/requirements/glasses-health" --client codex
python3 scripts/project_config.py plan "$HOME/requirements/glasses-health" --client orca
python3 scripts/project_config.py plan "$HOME/requirements/glasses-health" --client workbuddy
```

To use a different WorkBuddy group name, add `--group-name "Mobile Health"` to the WorkBuddy command. This leaves the saved project name unchanged.

### Save, recover and repair

The Skill saves `.agent-client-project.json` in the requirement root when it creates a project or repairs a layout fully contained there. Ask it to capture an older project or refresh the record after branch or commit changes. The file records the primary source and each worktree's local main checkout, relative path, branch, full commit, upstream when available, and initialized submodules. During recovery, the Skill checks the complete layout, recreates missing worktrees, and verifies the original source registration. Recovery needs the recorded Git commits. Back up uncommitted changes separately.

During a repair, the Skill checks every attached checkout and any existing replacement worktrees before moving folders or updating project sources. It verifies required initialized submodules, including nested ones, before switching the source folders. Staged, unstaged, or untracked changes pause the repair. The Skill moves eligible clean worktrees by default. It prepares all missing destination parents before the first move, even when the requirement root is new. Say “do not move existing worktrees” to keep their paths. If the desktop cannot update the source folders, the Skill completes the Git repair and reports the paths to switch manually. A worktree shared with another project stays in place and the Skill creates a separate worktree for the current requirement.

When no eligible empty directory is selected, a configured default such as `~/requirements` puts the Glasses Notifications project under `~/requirements/Glasses Notifications`. It is applied without asking again, and a project path you supply overrides it for that operation. You can keep the project display name and use a directory alias such as `glasses-notifications`. If no destination is available, the Skill asks where to put the requirement before making changes. The setting is stored locally under `$XDG_CONFIG_HOME/agent-client-projects/config.json`, under `%APPDATA%\agent-client-projects\config.json` on Windows when `XDG_CONFIG_HOME` is unset, or under `~/.config/agent-client-projects/config.json` otherwise. Clear a saved default with `unset`; `set` rejects a filesystem root, the home directory itself, and any path inside a Git worktree. On Windows, use `python` or `py -3` in place of `python3`.

See the [Skill instructions](SKILL.md) for path and worktree validation. Name the target application to use it from another supported agent.

## When It Triggers

- Start a separate requirement from inside an existing requirement, even without naming repositories or branches.
- Manage local repository aliases and base branches, or start a requirement from an empty directory using registered repositories.
- Register, audit or restore the root and individual worktrees in Codex, Orca or WorkBuddy, including reusing a layout across clients.
- Audit existing local projects or plan a repair without changing source folders.
- Create a local AI agent client project for an existing Git repository.
- Create a local requirement project with linked worktrees from one or more Git repository projects.
- Replace main checkouts or consolidate scattered worktrees in an existing requirement project.
- Record or refresh a requirement project layout, or use it to recover missing worktrees and client source folders.
- Configure the local default parent directory for requirement projects.

## When It Does Not Trigger

- Standalone Git tasks such as creating only a repository, branch, or worktree.
- ChatGPT projects, remote projects, new chats, moving tasks between groups, or just sorting sidebar entries.
