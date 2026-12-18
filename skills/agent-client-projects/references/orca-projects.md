# Local Orca projects

Use this guide when Orca is the **target**, including when another agent runs the Skill. Resolve the CLI using the installed Orca CLI Skill when available. Load `ORCA skills get orca-cli` and check command help for the running version. In the examples, substitute the resolved executable for `ORCA`. Prefer `ORCA_CLI_COMMAND` when set. On Linux outside Orca use `orca-ide` to avoid launching the screen reader. If the CLI is unavailable, use equivalent supported desktop actions or report the pending steps.

## Identify the local project before writing

```text
ORCA repo list --environment local --json
ORCA worktree ps --environment local --json
ORCA worktree show --environment local --worktree "<exact-selector>" --json
```

- Match the local host, project kind, canonical path and identity. Keep `--environment local` on every client operation. Check `project list` and `project setups` for ambiguous project names or hosts. Repeat truncated inventories with a sufficient `--limit`. Use the exact local `address.worktree` selector from the verified row. Resolve missing addresses, duplicate paths or unknown parents before editing. Never substitute the active workspace.
- A repository project points to the canonical main checkout. Verify the Git repo registration and main worktree.
- A requirement uses a folder project rooted at the requirement directory and a **folder workspace** with each linked Git worktree attached. Verify the root once as the folder workspace and each worktree separately as an attached child. Never attach the root as its own child. Inspect the folder workspace in `worktree ps` (folder workspaces are absent from `worktree list`), the children's parents and **Attached worktrees**. A project row or a directory listing alone cannot establish membership.
- With a saved layout, run `python3 scripts/project_config.py plan "<root>" --client orca`. Compare `folder_root`, `workspace_name` and `attached_worktrees` with the complete registration. Keep `layout_primary` in the snapshot. If the client offers a task source, choose the corresponding repository when unambiguous. Report the task source and layout primary separately. Without a saved or explicitly selected primary for an existing multi-source layout, resolve it before capture.

For audits, report any discrepancies and stop before making changes.

## Register or restore the verified layout

Register a missing in-scope repository with `ORCA repo add --environment local --path "<main>" --kind git --json` after Git verification, then re-read it. Use supported project settings if a custom project name is requested. For a requirement, continue below.

1. Follow the shared Git checks before editing Orca. For fixed destinations use the Skill's exact Git paths and attach the resulting checkouts as external worktrees. Avoid `worktree create` for this flow because it allocates a new checkout. For a hidden external worktree use **Non-Orca worktrees → Show** for just that path. Leave global and repository-wide visibility settings alone.
2. Reuse the matching folder project and workspace. If project creation is in scope and the project is absent, run `ORCA repo add --environment local --path "<root>" --kind folder --json` once. Re-read the inventory. If the folder workspace is missing, use the project's **Create Folder Workspace** action where available, with the intended name and task source. Verify its path and exact `folder:<id>` selector. A repo ID cannot substitute for that selector. If necessary, set the verified workspace's display name with `worktree set --display-name`.
3. Match each Git workspace by local host, registered repository, full path, branch or commit and Git common directory. Re-resolve selectors after Git moves. Skip correct attachments. A child with a different parent is a conflict. Preserve that relationship unless the user explicitly requests reparenting. For each verified unparented child, run the following with values from the live inventory.

   ```text
   ORCA worktree set --environment local --worktree "<child-selector>" --parent-worktree "folder:<id>" --json
   ```

4. During repair, detach only a confirmed obsolete relationship from this folder after verifying replacements, using `worktree set --environment local --worktree "<old-selector>" --no-parent --json`. Never remove a checkout or project to detach it. Re-read the folder and children, verify exact membership in both directions, and report any missing, extra or unverified paths. On an interrupted write, re-read before retrying. Keep Git progress and report any unavailable client actions.

[Orca CLI guide](https://github.com/stablyai/orca/blob/main/skill-guides/orca-cli.md) · [Project groups, folder workspaces and external worktrees](https://github.com/stablyai/orca/blob/main/docs/site/content/docs/model/worktrees.mdx)
