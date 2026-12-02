# Agent Client Projects

Language: [简体中文](README.zh-CN.md)

Create and repair local AI agent client projects backed by Git repositories or linked worktrees. Requirement projects attach worktrees created from each repository's main working tree, never a main checkout. Replace main checkouts, consolidate linked worktrees under one requirement folder, and configure the machine-local default parent directory.

## How To Use It

- “Create a local project named Android for the Git repository at `~/repos/android`.”
- “Create a requirement project named Bluetooth reconnect under `~/requirements/bluetooth-reconnect`. Use the Android and backend repository projects and create a `fix/bluetooth-reconnect` worktree from `main` in each.”
- “Repair my existing project Glasses Notifications. Replace attached main checkouts with worktrees created from their main working trees and move scattered worktrees under the same requirement folder. Pause if any affected checkout has uncommitted changes.”
- “Set my local default parent for requirement projects to `~/requirements`.”

A Git repository project opens the main working tree. A requirement project attaches each linked worktree as a source folder; every source comes from a worktree created from the repository's main working tree, never from the main checkout itself. The requirement folder keeps those worktrees together on disk, so parallel requirements can have separate worktrees for the same repository. You can supply an existing branch or a starting ref for each repository.

By default, use `<requirement-root>/<repository-directory-name>`, such as `bluetooth-reconnect/android` and `settings-redesign/android`. Within one requirement, repositories with the same folder name can use an owner prefix such as `mobile--android` and `platform--android`. Supply a unique folder alias if the prefix is ambiguous or you need two worktrees from the same repository.

Start a chat in **Local** mode in the client to work in the requirement project's existing worktrees.

During a repair, the Skill checks every attached checkout and any existing replacement worktrees before moving folders or updating project sources. Staged, unstaged, or untracked changes pause the repair. Clean linked worktrees can be moved with their Git registration, and the existing project is updated in place.

A configured default such as `~/requirements` puts the Glasses Notifications project under `~/requirements/Glasses Notifications`. It is applied without asking again, and a project path you supply overrides it for that operation. If neither a project path nor a saved default is available, the Skill asks where to put the requirement before making changes. The setting is stored locally under `$XDG_CONFIG_HOME/agent-client-projects/config.json` or `~/.config/agent-client-projects/config.json`. Clear a saved default with `unset`; `set` rejects a filesystem root or the home directory itself.

See the [Skill instructions](SKILL.md) for path and worktree validation. Client-specific steps ship in each Agent build; the current build covers Codex desktop.

## When It Triggers

- Create a local AI agent client project for an existing Git repository.
- Create a local requirement project with linked worktrees from one or more Git repository projects.
- Replace main checkouts or consolidate scattered worktrees in an existing requirement project.
- Configure the local default parent directory for requirement projects.

## When It Does Not Trigger

- Standalone Git tasks such as creating only a repository, branch, or worktree.
- ChatGPT projects, remote projects, new chats, or just sorting sidebar entries.
