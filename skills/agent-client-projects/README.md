# Agent Client Projects

Language: [简体中文](README.zh-CN.md)

Audit, create, and repair local AI agent client projects backed by Git repositories or linked worktrees. Check registered sources, replace attached main checkouts, consolidate worktrees, save and restore requirement project layouts, and configure the local default parent.

## How To Use It

- “Check which of my local client projects are requirement projects and list suggested repairs. Keep the check read-only.”
- “Create a local project named Android for the Git repository at `~/repos/android`.”
- “Create a requirement project named Bluetooth reconnect under `~/requirements/bluetooth-reconnect`. Use the Android and backend repository projects and create a `fix/bluetooth-reconnect` worktree from `main` in each.”
- “Repair my existing project Glasses Notifications. Replace attached main checkouts with worktrees created from their main working trees and move scattered worktrees under the same requirement folder. Pause if any affected checkout has uncommitted changes.”
- “Save the current Git layout of Glasses Health so I can recover its sources later.”
- “Restore the missing worktrees and source folders for Glasses Health from its project config.”
- “Set my local default parent for requirement projects to `~/requirements`.”

A Git repository project opens the main working tree. A requirement project attaches each linked worktree as a source folder; every source comes from a worktree created from the repository's main working tree, never from the main checkout itself. The requirement folder must stay outside any Git worktree. The first source in your request is the primary unless you name another. When the intended branch is occupied by the main checkout and you have left the new branch name open, the Skill can create a branch named after the requirement folder from the verified starting commit. Uncommitted changes in a main working tree are not carried into a new worktree, and the Skill reports the commit each worktree starts from.

By default, use `<requirement-root>/<repository-directory-name>`, such as `bluetooth-reconnect/android` and `settings-redesign/android`. Within one requirement, repositories with the same folder name can use an owner prefix such as `mobile--android` and `platform--android`. Supply a unique folder alias if the prefix is ambiguous or you need two worktrees from the same repository.

Start a chat in **Local** mode in the client to work in the requirement project's existing worktrees.

The Skill saves `.agent-client-project.json` in the requirement root when it creates a project or repairs a layout fully contained there. Ask it to capture an older project or refresh the record after branch or commit changes. The file records the primary source and each worktree's local main checkout, relative path, branch, full commit, upstream when available, and initialized submodules. During recovery, the Skill checks the complete layout, recreates missing worktrees, and verifies the original source registration. Recovery needs the recorded Git commits. Back up uncommitted changes separately.

During a repair, the Skill checks every attached checkout and any existing replacement worktrees before moving folders or updating project sources. It verifies required initialized submodules, including nested ones, before switching the source folders. Staged, unstaged, or untracked changes pause the repair. The Skill moves eligible clean worktrees by default. Say “do not move existing worktrees” to keep their paths. If the desktop cannot update the source folders, the Skill completes the Git repair and reports the paths to switch manually. A worktree shared with another project stays in place and the Skill creates a separate worktree for the current requirement.

A configured default such as `~/requirements` puts the Glasses Notifications project under `~/requirements/Glasses Notifications`. It is applied without asking again, and a project path you supply overrides it for that operation. You can keep the project display name and use a directory alias such as `glasses-notifications`. If neither a project path nor a saved default is available, the Skill asks where to put the requirement before making changes. The setting is stored locally under `$XDG_CONFIG_HOME/agent-client-projects/config.json`, under `%APPDATA%\agent-client-projects\config.json` on Windows when `XDG_CONFIG_HOME` is unset, or under `~/.config/agent-client-projects/config.json` otherwise. Clear a saved default with `unset`; `set` rejects a filesystem root, the home directory itself, and any path inside a Git worktree. On Windows, use `python` or `py -3` in place of `python3`.

See the [Skill instructions](SKILL.md) for path and worktree validation. Client-specific steps ship in each Agent build; the current build provides a Codex adapter.

## When It Triggers

- Audit existing local projects or plan a repair without changing source folders.
- Create a local AI agent client project for an existing Git repository.
- Create a local requirement project with linked worktrees from one or more Git repository projects.
- Replace main checkouts or consolidate scattered worktrees in an existing requirement project.
- Record or refresh a requirement project layout, or use it to recover missing worktrees and client source folders.
- Configure the local default parent directory for requirement projects.

## When It Does Not Trigger

- Standalone Git tasks such as creating only a repository, branch, or worktree.
- ChatGPT projects, remote projects, new chats, or just sorting sidebar entries.
