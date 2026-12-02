# Agent Client Projects

Language: [简体中文](README.zh-CN.md)

Create local AI agent client projects from a Git repository or from one or more linked Git worktrees under a shared requirement folder. Use it to set up single-repository or cross-repository projects in Codex desktop.

## How To Use It

- “Create a Codex project named Android for the Git repository at `~/repos/android`.”
- “Create a Codex requirement project named Bluetooth reconnect under `~/requirements/bluetooth-reconnect`. Use the Android and backend repository projects and create a `fix/bluetooth-reconnect` worktree branch from `main` in each.”

A Git repository project opens the main working tree. A requirement project attaches each linked worktree as a source folder. The requirement folder keeps those worktrees together on disk, so parallel requirements can have separate worktrees for the same repository. You can supply an existing branch or a starting ref for each repository.

By default, use `<requirement-root>/<repository-directory-name>`, such as `bluetooth-reconnect/android` and `settings-redesign/android`. Within one requirement, repositories with the same folder name can use an owner prefix such as `mobile--android` and `platform--android`. Supply a unique folder alias if the prefix is ambiguous or you need two worktrees from the same repository.

Start a Codex chat in **Local** mode to work in the requirement project's existing worktrees.

See the [Skill instructions](SKILL.md) for path and worktree validation. Codex-specific steps ship in the Codex build.

## When It Triggers

- Create a local Codex project for an existing Git repository.
- Create a local Codex requirement project with linked worktrees from one or more Git repository projects.

## When It Does Not Trigger

- Standalone Git tasks such as creating only a repository, branch, or worktree.
- ChatGPT projects, remote projects, new chats, or sidebar organization.
